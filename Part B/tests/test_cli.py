import argparse
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from llm_eval_harness.cli import (
    DEFAULT_ENDPOINT_URL,
    _evaluate_case,
    build_parser,
    main,
    run_harness,
)
from llm_eval_harness.endpoint import EndpointClient, EndpointRequestAdapter
from llm_eval_harness.errors import ConfigurationError
from llm_eval_harness.evaluators.exact_match import ExactMatchEvaluator
from llm_eval_harness.models import EndpointResponse, TestCase


def _make_args(**overrides: object) -> argparse.Namespace:
    defaults: dict[str, object] = {
        "input": "",
        "endpoint_url": DEFAULT_ENDPOINT_URL,
        "evaluators": "exact_match",
        "primary_evaluator": "exact_match",
        "threshold": [],
        "report": "",
        "timeout": 1.0,
        "retries": 0,
        "endpoint_adapter": "generic",
        "endpoint_model": None,
        "judge_endpoint_url": None,
        "judge_endpoint_adapter": None,
        "judge_endpoint_model": None,
        "bertscore_model": "unused",
    }
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


def _write_single_case(path: Path) -> None:
    path.write_text(
        '{"id":"q1","input":"leave","expected":"14 days annual leave"}\n',
        encoding="utf-8",
    )


def _write_fixture_rows(path: Path, rows: list[str]) -> None:
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


class _ExplodingEndpointClient(EndpointClient):
    def __init__(self) -> None:
        super().__init__(url="mock://explode", timeout=1.0, retries=0)

    def generate(self, prompt: str) -> EndpointResponse:
        del prompt
        raise RuntimeError("unexpected internal failure")


class _StaticEndpointClient(EndpointClient):
    def __init__(self, url: str, output_text: str) -> None:
        super().__init__(url=url, timeout=1.0, retries=0)
        self.output_text = output_text

    def generate(self, prompt: str) -> EndpointResponse:
        del prompt
        return EndpointResponse(
            output_text=self.output_text,
            attempts=1,
            latency_ms=1.0,
            provider=self.url,
        )


class CliRunTests(unittest.TestCase):
    def test_default_run_uses_mock_endpoint_and_lightweight_evaluators(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            report_path = temp_path / "report.json"
            _write_single_case(input_path)

            args = build_parser().parse_args(
                [
                    "run",
                    "--input",
                    str(input_path),
                    "--report",
                    str(report_path),
                ]
            )

            report = run_harness(args)
            self.assertEqual(args.endpoint_url, DEFAULT_ENDPOINT_URL)
            self.assertEqual(report["run"]["endpoint_url"], DEFAULT_ENDPOINT_URL)
            self.assertEqual(report["run"]["selected_evaluators"], ["exact_match", "token_f1"])
            self.assertEqual(report["run"]["timeout_seconds"], 60.0)
            self.assertEqual(report["run"]["retries"], 1)
            self.assertTrue(report_path.exists())

    def test_parser_defaults_endpoint_url_to_builtin_mock_endpoint(self) -> None:
        args = build_parser().parse_args(["run", "--input", "cases.jsonl"])
        self.assertEqual(args.endpoint_url, DEFAULT_ENDPOINT_URL)

    def test_run_with_mock_fixture_and_primary_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            fixture_path = temp_path / "fixture.jsonl"
            report_path = temp_path / "report.json"

            input_path.write_text(
                "\n".join(
                    [
                        '{"id":"q1","input":"leave","expected":"14 days annual leave"}',
                        '{"id":"q2","input":"travel","expected":"Direct manager"}',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            _write_fixture_rows(
                fixture_path,
                [
                    '{"id":"fixture-1","input":"leave","response":"14 days annual leave"}',
                    '{"id":"fixture-2","input":"travel","response":"manager approval required"}',
                ],
            )

            args = _make_args(
                input=str(input_path),
                endpoint_url=f"mock://fixture?path={fixture_path}",
                evaluators="exact_match,token_f1",
                report=str(report_path),
            )

            report = run_harness(args)
            self.assertEqual(report["summary"]["passes"], 1)
            self.assertEqual(report["summary"]["total_cases"], 2)
            self.assertTrue(report_path.exists())

    def test_main_exits_cleanly_for_harness_configuration_errors(self) -> None:
        stderr = io.StringIO()
        with (
            patch(
                "llm_eval_harness.cli.run_harness",
                side_effect=ConfigurationError("invalid harness configuration"),
            ),
            self.assertRaises(SystemExit) as exc_info,
            redirect_stderr(stderr),
        ):
            main(
                [
                    "run",
                    "--input",
                    "cases.jsonl",
                    "--endpoint-url",
                    "mock://echo",
                ]
            )

        self.assertEqual(exc_info.exception.code, 2)
        self.assertIn("error: invalid harness configuration", stderr.getvalue())

    def test_endpoint_error_does_not_abort_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            report_path = temp_path / "report.json"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://error?message=boom",
                report=str(report_path),
            )

            report = run_harness(args)
            self.assertEqual(report["summary"]["endpoint_failures"], 1)
            self.assertEqual(report["summary"]["passes"], 0)

    def test_summary_includes_anomaly_breakdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            report_path = temp_path / "report.json"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://error?message=boom",
                report=str(report_path),
            )

            report = run_harness(args)
            self.assertEqual(report["summary"]["anomaly_count"], 1)
            self.assertEqual(
                report["summary"]["anomaly_summaries"],
                {"endpoint_error": {"count": 1, "case_ids": ["q1"]}},
            )

    def test_judge_endpoint_error_is_reported_without_aborting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            report_path = temp_path / "report.json"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://echo",
                evaluators="exact_match,llm_judge",
                judge_endpoint_url="mock://error?message=judgeboom",
                report=str(report_path),
            )

            report = run_harness(args)
            case_report = report["cases"][0]
            self.assertIn("llm_judge_error", case_report["anomalies"])
            self.assertEqual(case_report["evaluators"][1]["name"], "llm_judge")
            self.assertTrue(case_report["evaluators"][1]["error"])
            self.assertEqual(
                case_report["evaluators"][1]["reason"],
                "Judge endpoint failed: judgeboom",
            )

    def test_continuous_primary_evaluator_requires_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://echo",
                evaluators="token_f1",
                primary_evaluator="token_f1",
            )

            with self.assertRaises(ConfigurationError):
                run_harness(args)

    def test_rejects_negative_retries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://echo",
                retries=-1,
            )

            with self.assertRaises(ConfigurationError):
                run_harness(args)

    def test_rejects_ollama_adapter_without_endpoint_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://echo",
                endpoint_adapter="ollama",
            )

            with self.assertRaises(ConfigurationError):
                run_harness(args)

    def test_rejects_non_positive_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://echo",
                timeout=0.0,
            )

            with self.assertRaises(ConfigurationError):
                run_harness(args)

    def test_judge_endpoint_inherits_endpoint_adapter_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            report_path = temp_path / "report.json"
            _write_single_case(input_path)

            captured_calls: list[tuple[str, EndpointRequestAdapter | None]] = []

            def _fake_build_endpoint_client(
                url: str,
                timeout: float,
                retries: int,
                adapter: EndpointRequestAdapter | None = None,
            ) -> EndpointClient:
                del timeout, retries
                captured_calls.append((url, adapter))
                if "judge" in url:
                    return _StaticEndpointClient(
                        url,
                        '{"score": 5, "reason": "Expected answer was matched."}',
                    )
                return _StaticEndpointClient(url, "14 days annual leave")

            args = _make_args(
                input=str(input_path),
                endpoint_url="http://localhost:11434/api/generate",
                endpoint_adapter="ollama",
                endpoint_model="gemma4",
                judge_endpoint_url="http://localhost:11434/api/generate/judge",
                evaluators="exact_match,llm_judge",
                report=str(report_path),
            )

            with patch(
                "llm_eval_harness.cli.build_endpoint_client",
                side_effect=_fake_build_endpoint_client,
            ):
                report = run_harness(args)

            self.assertEqual(report["summary"]["passes"], 1)
            self.assertEqual(report["run"]["endpoint_adapter"], "ollama")
            self.assertEqual(report["run"]["endpoint_model"], "gemma4")
            self.assertEqual(
                report["run"]["judge_endpoint_url"],
                "http://localhost:11434/api/generate/judge",
            )
            self.assertEqual(report["run"]["judge_endpoint_adapter"], "ollama")
            self.assertEqual(report["run"]["judge_endpoint_model"], "gemma4")
            self.assertEqual(
                captured_calls,
                [
                    (
                        "http://localhost:11434/api/generate",
                        EndpointRequestAdapter(name="ollama", model="gemma4"),
                    ),
                    (
                        "http://localhost:11434/api/generate/judge",
                        EndpointRequestAdapter(name="ollama", model="gemma4"),
                    ),
                ],
            )

    def test_rejects_duplicate_evaluators(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://echo",
                evaluators="exact_match,exact_match",
            )

            with self.assertRaises(ConfigurationError):
                run_harness(args)

    def test_rejects_threshold_for_unselected_evaluator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://echo",
                threshold=["token_f1=0.8"],
            )

            with self.assertRaises(ConfigurationError):
                run_harness(args)

    def test_rejects_out_of_range_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            _write_single_case(input_path)

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://echo",
                evaluators="exact_match,token_f1",
                primary_evaluator="token_f1",
                threshold=["token_f1=1.5"],
            )

            with self.assertRaises(ConfigurationError):
                run_harness(args)

    def test_judge_abstention_and_evaluator_disagreement_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_path = Path(tmp_dir)
            input_path = temp_path / "cases.jsonl"
            report_path = temp_path / "report.json"
            _write_single_case(input_path)

            def _fake_build_endpoint_client(
                url: str,
                timeout: float,
                retries: int,
                adapter: EndpointRequestAdapter | None = None,
            ) -> EndpointClient:
                del timeout, retries, adapter
                if "judge" in url:
                    return _StaticEndpointClient(
                        url,
                        '{"score": 3, "reason": "Borderline correctness."}',
                    )
                return _StaticEndpointClient(url, "14 days annual leave")

            args = _make_args(
                input=str(input_path),
                endpoint_url="mock://sut",
                evaluators="exact_match,llm_judge",
                judge_endpoint_url="mock://judge",
                report=str(report_path),
            )

            with patch(
                "llm_eval_harness.cli.build_endpoint_client",
                side_effect=_fake_build_endpoint_client,
            ):
                report = run_harness(args)

            self.assertCountEqual(
                report["cases"][0]["anomalies"],
                ["judge_abstention", "evaluator_disagreement"],
            )

    def test_unexpected_endpoint_errors_are_not_swallowed(self) -> None:
        case = TestCase(
            case_id="q1",
            input_text="leave",
            expected_text="14 days annual leave",
        )

        with self.assertRaises(RuntimeError):
            _evaluate_case(
                case=case,
                sut_client=_ExplodingEndpointClient(),
                evaluators={"exact_match": ExactMatchEvaluator()},
                primary_evaluator="exact_match",
                thresholds={},
            )
