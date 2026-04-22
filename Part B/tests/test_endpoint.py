import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from llm_eval_harness.endpoint import (
    EndpointRequestAdapter,
    HttpEndpointClient,
    MockEndpointClient,
)
from llm_eval_harness.errors import ConfigurationError


class _FakeHttpResponse:
    def __init__(self, body: str) -> None:
        self.body = body

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        del exc_type, exc, tb

    def read(self) -> bytes:
        return self.body.encode("utf-8")


class EndpointClientTests(unittest.TestCase):
    def test_http_endpoint_client_accepts_http_and_https_urls(self) -> None:
        for url in ("http://example.com", "https://example.com"):
            with self.subTest(url=url):
                client = HttpEndpointClient(url=url, timeout=1.0, retries=0)
                self.assertEqual(client.url, url)

    def test_http_endpoint_client_rejects_non_http_url(self) -> None:
        with self.assertRaises(ConfigurationError):
            HttpEndpointClient(url="mock://echo", timeout=1.0, retries=0)

    def test_mock_random_endpoint_uses_secrets_choice(self) -> None:
        client = MockEndpointClient(url="mock://random?size=5", timeout=1.0, retries=0)

        with patch("llm_eval_harness.endpoint.secrets.choice", return_value="x") as choice:
            response = client.generate("prompt")

        self.assertEqual(response.output_text, "xxxxx")
        self.assertEqual(response.attempts, 1)
        self.assertEqual(choice.call_count, 5)

    def test_mock_fixture_rejects_invalid_json_during_initialization(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            fixture_path = Path(tmp_dir) / "fixture.json"
            fixture_path.write_text("{bad json\n", encoding="utf-8")

            with self.assertRaisesRegex(
                ConfigurationError,
                "Mock fixture file contains invalid JSON",
            ):
                MockEndpointClient(
                    url=f"mock://fixture?path={fixture_path}",
                    timeout=1.0,
                    retries=0,
                )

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
