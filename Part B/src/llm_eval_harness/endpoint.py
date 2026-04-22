"""Endpoint clients for live and mock model responses."""

import json
import secrets
import string
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from json import JSONDecodeError
from pathlib import Path
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

from llm_eval_harness.errors import ConfigurationError, EndpointInvocationError
from llm_eval_harness.models import EndpointResponse

type JsonObject = dict[str, object]
type FixtureMapping = dict[str, str]
type EndpointAdapterName = Literal["generic", "ollama"]
HTTP_SCHEMES = {"http", "https"}
SUPPORTED_ENDPOINT_ADAPTERS: tuple[EndpointAdapterName, ...] = ("generic", "ollama")
FIXTURE_REQUIRED_FIELDS = ("id", "input", "response")


@dataclass(frozen=True, slots=True)
class EndpointRequestAdapter:
    """Describe how an HTTP endpoint expects requests and returns output."""

    name: EndpointAdapterName = "generic"
    model: str | None = None


class EndpointClient(ABC):
    """Define the interface for endpoint-backed text generation."""

    def __init__(self, url: str, timeout: float, retries: int) -> None:
        """Store the shared connection settings for an endpoint client."""
        self.url = url
        self.timeout = timeout
        self.retries = retries

    @abstractmethod
    def generate(self, prompt: str) -> EndpointResponse:
        """Return a model response for the supplied prompt."""
        raise NotImplementedError


class HttpEndpointClient(EndpointClient):
    """Call an HTTP endpoint that accepts JSON input payloads."""

    def __init__(
        self,
        url: str,
        timeout: float,
        retries: int,
        adapter: EndpointRequestAdapter | None = None,
    ) -> None:
        """Validate and store an HTTP or HTTPS endpoint configuration."""
        super().__init__(url, timeout, retries)
        scheme = urlparse(url).scheme
        if scheme not in HTTP_SCHEMES:
            raise ConfigurationError("HttpEndpointClient requires an http:// or https:// URL.")
        self.adapter = adapter or EndpointRequestAdapter()
        _validate_http_adapter(self.adapter)

    def generate(self, prompt: str) -> EndpointResponse:
        """POST the prompt to the configured endpoint and parse the response."""
        last_error: Exception | None = None

        for attempt in range(1, self.retries + 2):
            start = time.perf_counter()
            payload = json.dumps(_build_request_payload(prompt, self.adapter)).encode("utf-8")
            request = Request(  # noqa: S310 - URL scheme validated as http/https in __init__.
                self.url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )

            try:
                with urlopen(  # noqa: S310 - URL scheme validated as http/https in __init__.
                    request,
                    timeout=self.timeout,
                ) as response:
                    body = response.read().decode("utf-8")
                output_text = _extract_output(body, self.adapter)
                latency_ms = (time.perf_counter() - start) * 1000
                return EndpointResponse(
                    output_text=output_text,
                    attempts=attempt,
                    latency_ms=latency_ms,
                    provider=self.url,
                )
            except HTTPError as exc:
                last_error = EndpointInvocationError(
                    f"HTTP endpoint returned status {exc.code}: {exc.reason}."
                )
            except URLError as exc:
                last_error = EndpointInvocationError(f"Unable to reach endpoint: {exc.reason}.")
            except TimeoutError:
                last_error = EndpointInvocationError("Endpoint request timed out.")
            except ValueError as exc:
                last_error = EndpointInvocationError(str(exc))

        if last_error is None:
            raise ConfigurationError("Endpoint retries must be zero or greater.")
        raise last_error


class MockEndpointClient(EndpointClient):
    """Serve deterministic or synthetic responses for local testing."""

    def __init__(self, url: str, timeout: float, retries: int) -> None:
        """Parse and store the selected mock endpoint mode."""
        super().__init__(url, timeout, retries)
        parsed = urlparse(url)
        self.mode = parsed.netloc or parsed.path.lstrip("/")
        self.query = parse_qs(parsed.query)
        self.fixture_mapping: FixtureMapping | None = None

        if self.mode == "fixture":
            self.fixture_mapping = _load_mock_fixture(self.query)

    def generate(self, prompt: str) -> EndpointResponse:
        """Return a mock response for the supplied prompt."""
        start = time.perf_counter()
        output_text = self._resolve_output(prompt)
        latency_ms = (time.perf_counter() - start) * 1000
        return EndpointResponse(
            output_text=output_text,
            attempts=1,
            latency_ms=latency_ms,
            provider=self.url,
        )

    def _resolve_output(self, prompt: str) -> str:
        if self.mode == "fixed":
            return self.query.get("text", ["mock response"])[0]
        if self.mode == "echo":
            return prompt
        if self.mode == "random":
            size = _parse_mock_size(self.query)
            alphabet = string.ascii_lowercase + " "
            return "".join(secrets.choice(alphabet) for _ in range(size)).strip()
        if self.mode == "error":
            raise EndpointInvocationError(self.query.get("message", ["mock endpoint failure"])[0])
        if self.mode == "fixture":
            mapping = _require_fixture_mapping(self.fixture_mapping)
            mapped_response = mapping.get(prompt)
            if isinstance(mapped_response, str):
                return mapped_response
            default_text = self.query.get("default", [])
            if default_text:
                return default_text[0]
            raise EndpointInvocationError(
                f"No mock fixture response configured for input: {prompt!r}"
            )

        raise ConfigurationError(
            "Unsupported mock endpoint mode. Supported mock URLs are "
            "mock://fixed, mock://echo, mock://random, mock://error, and mock://fixture."
        )


def build_endpoint_client(
    url: str,
    timeout: float,
    retries: int,
    adapter: EndpointRequestAdapter | None = None,
) -> EndpointClient:
    """Build an endpoint client for a supported URL scheme."""
    scheme = urlparse(url).scheme
    if scheme in HTTP_SCHEMES:
        return HttpEndpointClient(url=url, timeout=timeout, retries=retries, adapter=adapter)
    if scheme == "mock":
        return MockEndpointClient(url=url, timeout=timeout, retries=retries)
    raise ConfigurationError(
        f"Unsupported endpoint scheme '{scheme}'. Use http(s):// or mock:// URLs."
    )


def _validate_http_adapter(adapter: EndpointRequestAdapter) -> None:
    if adapter.name != "ollama":
        return
    if adapter.model is not None and adapter.model.strip():
        return
    raise ConfigurationError("The ollama endpoint adapter requires a non-empty model name.")


def _build_request_payload(prompt: str, adapter: EndpointRequestAdapter) -> JsonObject:
    if adapter.name == "generic":
        return {"input": prompt}
    return {
        "model": _ollama_model_name(adapter),
        "prompt": prompt,
        "stream": False,
    }


def _extract_output(body: str, adapter: EndpointRequestAdapter) -> str:
    if adapter.name == "ollama":
        return _extract_ollama_output(body)
    return _extract_generic_output(body)


def _extract_generic_output(body: str) -> str:
    try:
        payload: object = json.loads(body)
    except json.JSONDecodeError:
        if body.strip():
            return body.strip()
        raise ValueError("Endpoint returned an empty response body.")

    if isinstance(payload, str):
        return payload.strip()
    if not isinstance(payload, dict):
        raise ValueError("Endpoint response must be a JSON object or plain string.")
    _raise_for_error_payload(payload)

    direct_output = _extract_direct_output(payload)
    if direct_output is not None:
        return direct_output

    choice_output = _extract_choice_output(payload.get("choices"))
    if choice_output is not None:
        return choice_output

    raise ValueError(_missing_output_error())


def _extract_ollama_output(body: str) -> str:
    try:
        payload: object = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValueError(
            "Ollama adapter expected a JSON response with a string 'response' field."
        ) from exc

    if not isinstance(payload, dict):
        raise ValueError("Ollama adapter expected a JSON object response.")
    _raise_for_error_payload(payload)

    response = payload.get("response")
    if isinstance(response, str):
        return response.strip()
    raise ValueError("Ollama adapter expected a string 'response' field in the response body.")


def _parse_mock_size(query: dict[str, list[str]]) -> int:
    raw_size = query.get("size", ["12"])[0]
    try:
        size = int(raw_size)
    except ValueError as exc:
        raise ConfigurationError(f"mock://random size must be an integer: {raw_size}") from exc
    if size < 0:
        raise ConfigurationError("mock://random size must be zero or greater.")
    return size


def _load_mock_fixture(query: dict[str, list[str]]) -> FixtureMapping:
    path_value = query.get("path", [])
    if not path_value:
        raise ConfigurationError("mock://fixture requires a 'path' query parameter.")

    mapping_path = Path(path_value[0])
    if not mapping_path.exists():
        raise ConfigurationError(f"Mock fixture path does not exist: {mapping_path}")

    try:
        fixture_content = mapping_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigurationError(f"Unable to read mock fixture file: {mapping_path}.") from exc

    return _parse_mock_fixture_jsonl(fixture_content, mapping_path)


def _parse_mock_fixture_jsonl(content: str, mapping_path: Path) -> FixtureMapping:
    if not content.strip():
        raise ConfigurationError(f"Mock fixture file did not contain any rows: {mapping_path}")

    _reject_legacy_fixture_mapping(content, mapping_path)

    mapping: FixtureMapping = {}
    seen_ids: set[str] = set()
    for line_number, raw_line in enumerate(content.splitlines(), start=1):
        record = _parse_fixture_record(raw_line, line_number, mapping_path)
        fixture_id = _require_fixture_field(record, "id", line_number, mapping_path)
        fixture_input = _require_fixture_field(record, "input", line_number, mapping_path)
        fixture_response = _require_fixture_field(record, "response", line_number, mapping_path)

        if fixture_id in seen_ids:
            raise ConfigurationError(
                f"Mock fixture file line {line_number} has a duplicate id {fixture_id!r}: "
                f"{mapping_path}"
            )
        if fixture_input in mapping:
            raise ConfigurationError(
                f"Mock fixture file line {line_number} has a duplicate input {fixture_input!r}: "
                f"{mapping_path}"
            )

        seen_ids.add(fixture_id)
        mapping[fixture_input] = fixture_response

    return mapping


def _reject_legacy_fixture_mapping(content: str, mapping_path: Path) -> None:
    try:
        parsed_content: object = json.loads(content)
    except JSONDecodeError:
        return

    if not _looks_like_legacy_fixture_mapping(parsed_content):
        return

    raise ConfigurationError(
        "Mock fixture file must be JSONL with id, input, and response fields; "
        f"prompt-to-response JSON objects are not supported: {mapping_path}"
    )


def _looks_like_legacy_fixture_mapping(parsed_content: object) -> bool:
    if not isinstance(parsed_content, dict) or not parsed_content:
        return False
    if any(field_name in parsed_content for field_name in FIXTURE_REQUIRED_FIELDS):
        return False
    return all(isinstance(value, str) for value in parsed_content.values())


def _parse_fixture_record(raw_line: str, line_number: int, mapping_path: Path) -> JsonObject:
    line = raw_line.strip()
    if not line:
        raise ConfigurationError(
            f"Mock fixture file line {line_number} is blank; blank lines are not allowed: "
            f"{mapping_path}"
        )

    try:
        record: object = json.loads(line)
    except JSONDecodeError as exc:
        raise ConfigurationError(
            f"Mock fixture file contains invalid JSON on line {line_number}: "
            f"{mapping_path}: {exc.msg}."
        ) from exc

    if not isinstance(record, dict):
        raise ConfigurationError(
            f"Mock fixture file line {line_number} must be a JSON object: {mapping_path}"
        )
    if _looks_like_legacy_fixture_mapping(record):
        raise ConfigurationError(
            "Mock fixture file must use JSONL rows with id, input, and response fields; "
            f"prompt-to-response JSON objects are not supported: {mapping_path}"
        )
    return record


def _require_fixture_field(
    record: JsonObject,
    field_name: str,
    line_number: int,
    mapping_path: Path,
) -> str:
    if field_name not in record:
        raise ConfigurationError(
            f"Mock fixture file line {line_number} is missing required field "
            f"{field_name!r}: {mapping_path}"
        )

    value = record[field_name]
    if not isinstance(value, str):
        raise ConfigurationError(
            f"Mock fixture file line {line_number} field {field_name!r} must be a string: "
            f"{mapping_path}"
        )

    normalized_value = value.strip()
    if not normalized_value:
        raise ConfigurationError(
            f"Mock fixture file line {line_number} field {field_name!r} must not be empty: "
            f"{mapping_path}"
        )
    return normalized_value


def _require_fixture_mapping(mapping: FixtureMapping | None) -> FixtureMapping:
    if mapping is None:
        raise ConfigurationError("mock://fixture requires a loaded fixture mapping.")
    return mapping


def _raise_for_error_payload(payload: JsonObject) -> None:
    error_payload = payload.get("error")
    if error_payload:
        raise ValueError(f"Endpoint returned an error payload: {error_payload}")


def _extract_direct_output(payload: JsonObject) -> str | None:
    for key in ("output", "response", "text", "content", "result"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _extract_choice_output(choices: object) -> str | None:
    if not isinstance(choices, list) or not choices:
        return None

    first_choice = choices[0]
    if not isinstance(first_choice, dict):
        return None

    message = first_choice.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()

    text = first_choice.get("text")
    if isinstance(text, str) and text.strip():
        return text.strip()
    return None


def _missing_output_error() -> str:
    return (
        "Endpoint response JSON did not include a supported output field. "
        "Expected one of: output, response, text, content, result, or choices[]."
    )


def _ollama_model_name(adapter: EndpointRequestAdapter) -> str:
    model = adapter.model
    if model is not None and model.strip():
        return model.strip()
    raise ConfigurationError("The ollama endpoint adapter requires a non-empty model name.")
