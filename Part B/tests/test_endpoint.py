import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from llm_eval_harness.endpoint import (
    EndpointRequestAdapter,
    HttpEndpointClient,
    MockEndpointClient,
)
from llm_eval_harness.errors import ConfigurationError, EndpointInvocationError


class _FakeHttpResponse:
    def __init__(self, body: str) -> None:
        self.body = body

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        del exc_type, exc, tb

    def read(self) -> bytes:
        return self.body.encode("utf-8")


def _write_fixture_rows(path: Path, rows: list[str]) -> None:
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


class EndpointClientTests(unittest.TestCase):
    def test_http_endpoint_client_accepts_http_and_https_urls(self) -> None:
        for url in ("http://example.com", "https://example.com"):
            with self.subTest(url=url):
                client = HttpEndpointClient(url=url, timeout=1.0, retries=0)
                self.assertEqual(client.url, url)

    def test_http_endpoint_client_rejects_non_http_url(self) -> None:
        with self.assertRaises(ConfigurationError):
            HttpEndpointClient(url="mock://echo", timeout=1.0, retries=0)

    def test_mock_fixture_rejects_invalid_json_during_initialization(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fixture_path = Path(tmp_dir) / "fixture.jsonl"
            fixture_path.write_text(
                '{"id":"q1","input":"leave","response":"14 days"\n',
                encoding="utf-8",
            )

            with self.assertRaisesRegex(
                ConfigurationError,
                "Mock fixture file contains invalid JSON on line 1",
            ):
                MockEndpointClient(
                    url=f"mock://fixture?path={fixture_path}",
                    timeout=1.0,
                    retries=0,
                )

    def test_mock_fixture_rejects_missing_response_field(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fixture_path = Path(tmp_dir) / "fixture.jsonl"
            _write_fixture_rows(
                fixture_path,
                ['{"id":"q1","input":"leave"}'],
            )

            with self.assertRaisesRegex(
                ConfigurationError,
                "missing required field 'response'",
            ):
                MockEndpointClient(
                    url=f"mock://fixture?path={fixture_path}",
                    timeout=1.0,
                    retries=0,
                )

    def test_mock_fixture_rejects_duplicate_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fixture_path = Path(tmp_dir) / "fixture.jsonl"
            _write_fixture_rows(
                fixture_path,
                [
                    '{"id":"q1","input":"leave","response":"14 days annual leave"}',
                    '{"id":"q1","input":"travel","response":"Direct manager"}',
                ],
            )

            with self.assertRaisesRegex(
                ConfigurationError,
                "duplicate id 'q1'",
            ):
                MockEndpointClient(
                    url=f"mock://fixture?path={fixture_path}",
                    timeout=1.0,
                    retries=0,
                )

    def test_mock_fixture_rejects_duplicate_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fixture_path = Path(tmp_dir) / "fixture.jsonl"
            _write_fixture_rows(
                fixture_path,
                [
                    '{"id":"q1","input":"leave","response":"14 days annual leave"}',
                    '{"id":"q2","input":"leave","response":"Direct manager"}',
                ],
            )

            with self.assertRaisesRegex(
                ConfigurationError,
                "duplicate input 'leave'",
            ):
                MockEndpointClient(
                    url=f"mock://fixture?path={fixture_path}",
                    timeout=1.0,
                    retries=0,
                )

    def test_mock_fixture_rejects_legacy_json_object(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fixture_path = Path(tmp_dir) / "fixture.jsonl"
            fixture_path.write_text('{"leave":"14 days annual leave"}\n', encoding="utf-8")

            with self.assertRaisesRegex(
                ConfigurationError,
                "prompt-to-response JSON objects are not supported",
            ):
                MockEndpointClient(
                    url=f"mock://fixture?path={fixture_path}",
                    timeout=1.0,
                    retries=0,
                )

    def test_mock_fixture_uses_default_for_unmapped_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fixture_path = Path(tmp_dir) / "fixture.jsonl"
            _write_fixture_rows(
                fixture_path,
                ['{"id":"q1","input":"leave","response":"14 days annual leave"}'],
            )

            client = MockEndpointClient(
                url=f"mock://fixture?path={fixture_path}&default=fallback",
                timeout=1.0,
                retries=0,
            )

        response = client.generate("travel")
        self.assertEqual(response.output_text, "fallback")

    def test_mock_fixture_errors_for_unmapped_prompt_without_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fixture_path = Path(tmp_dir) / "fixture.jsonl"
            _write_fixture_rows(
                fixture_path,
                ['{"id":"q1","input":"leave","response":"14 days annual leave"}'],
            )

            client = MockEndpointClient(
                url=f"mock://fixture?path={fixture_path}",
                timeout=1.0,
                retries=0,
            )

        with self.assertRaisesRegex(
            EndpointInvocationError,
            "No mock fixture response configured for input: 'travel'",
        ):
            client.generate("travel")

    def test_http_endpoint_client_uses_generic_request_payload_by_default(self) -> None:
        captured_requests: list[Request] = []

        def _fake_urlopen(request: Request, timeout: float) -> _FakeHttpResponse:
            del timeout
            captured_requests.append(request)
            return _FakeHttpResponse('{"output":"default response"}')

        with patch("llm_eval_harness.endpoint.urlopen", side_effect=_fake_urlopen):
            client = HttpEndpointClient(url="http://example.com", timeout=1.0, retries=0)
            response = client.generate("prompt text")

        request = captured_requests[0]
        request_body = request.data
        self.assertIsInstance(request_body, bytes)
        if not isinstance(request_body, bytes):
            self.fail("Request body should be encoded as bytes.")
        payload = json.loads(request_body.decode("utf-8"))
        self.assertEqual(payload, {"input": "prompt text"})
        self.assertEqual(response.output_text, "default response")

    def test_http_endpoint_client_retries_after_transient_url_errors(self) -> None:
        attempts = 0

        def _fake_urlopen(request: Request, timeout: float) -> _FakeHttpResponse:
            del request, timeout
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise URLError("temporarily unavailable")
            return _FakeHttpResponse('{"output":"recovered response"}')

        with patch("llm_eval_harness.endpoint.urlopen", side_effect=_fake_urlopen):
            client = HttpEndpointClient(url="http://example.com", timeout=1.0, retries=1)
            response = client.generate("prompt text")

        self.assertEqual(response.output_text, "recovered response")
        self.assertEqual(response.attempts, 2)

    def test_http_endpoint_client_reads_choice_message_content(self) -> None:
        def _fake_urlopen(request: Request, timeout: float) -> _FakeHttpResponse:
            del request, timeout
            return _FakeHttpResponse(
                '{"choices":[{"message":{"content":"assistant choice output"}}]}'
            )

        with patch("llm_eval_harness.endpoint.urlopen", side_effect=_fake_urlopen):
            client = HttpEndpointClient(url="http://example.com", timeout=1.0, retries=0)
            response = client.generate("prompt text")

        self.assertEqual(response.output_text, "assistant choice output")

    def test_http_endpoint_client_builds_ollama_payload_and_reads_response_field(self) -> None:
        captured_requests: list[Request] = []

        def _fake_urlopen(request: Request, timeout: float) -> _FakeHttpResponse:
            del timeout
            captured_requests.append(request)
            return _FakeHttpResponse('{"response":"Rayleigh scattering","done":true}')

        with patch("llm_eval_harness.endpoint.urlopen", side_effect=_fake_urlopen):
            client = HttpEndpointClient(
                url="http://localhost:11434/api/generate",
                timeout=1.0,
                retries=0,
                adapter=EndpointRequestAdapter(name="ollama", model="gemma4"),
            )
            response = client.generate("Why is the sky blue?")

        request = captured_requests[0]
        request_body = request.data
        self.assertIsInstance(request_body, bytes)
        if not isinstance(request_body, bytes):
            self.fail("Request body should be encoded as bytes.")
        payload = json.loads(request_body.decode("utf-8"))
        self.assertEqual(
            payload,
            {
                "model": "gemma4",
                "prompt": "Why is the sky blue?",
                "stream": False,
            },
        )
        self.assertEqual(response.output_text, "Rayleigh scattering")

    def test_http_endpoint_client_rejects_ollama_without_model(self) -> None:
        with self.assertRaises(ConfigurationError):
            HttpEndpointClient(
                url="http://localhost:11434/api/generate",
                timeout=1.0,
                retries=0,
                adapter=EndpointRequestAdapter(name="ollama"),
            )
