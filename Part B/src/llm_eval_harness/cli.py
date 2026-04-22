"""Command-line interface for running the evaluation harness."""

import argparse
import math
from collections.abc import Callable
from datetime import UTC, datetime

from llm_eval_harness.dataset import load_test_cases
from llm_eval_harness.endpoint import (
    SUPPORTED_ENDPOINT_ADAPTERS,
    EndpointAdapterName,
    EndpointClient,
    EndpointRequestAdapter,
    build_endpoint_client,
)
from llm_eval_harness.errors import (
    ConfigurationError,
    EndpointInvocationError,
    EvaluatorError,
    HarnessError,
)
from llm_eval_harness.evaluators import (
    BERTScoreEvaluator,
    ExactMatchEvaluator,
    LLMJudgeEvaluator,
    MeteorEvaluator,
    TokenF1Evaluator,
)
from llm_eval_harness.evaluators.base import Evaluator
from llm_eval_harness.models import (
    CaseReport,
    CaseReportPayload,
    EndpointErrorPayload,
    EndpointPayload,
    EndpointResponse,
    EndpointSuccessPayload,
    EvaluatorLabel,
    EvaluatorPayload,
    EvaluatorResult,
    FailurePayload,
    ReportPayload,
    TestCase,
)
from llm_eval_harness.reporting import (
    summarize_anomalies,
    summarize_scores,
    terminal_summary,
    write_report,
)

DEFAULT_REPORT_PATH = "llm_eval_report.json"
DEFAULT_ENDPOINT_URL = "mock://random"
DEFAULT_EVALUATORS = ["exact_match", "token_f1"]
MAX_RESPONSE_CHARS = 5000
type EvaluatorFactory = Callable[[], Evaluator]


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser for harness commands."""
    parser = argparse.ArgumentParser(description="Run a multi-evaluator LLM evaluation harness.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run the evaluation harness.")
    run_parser.add_argument("--input", required=True, help="Path to the JSONL test file.")
    run_parser.add_argument(
        "--endpoint-url",
        default=DEFAULT_ENDPOINT_URL,
        help=(
            "Model endpoint URL (http(s):// or mock://). Defaults to the built-in mock endpoint."
        ),
    )
    run_parser.add_argument(
        "--endpoint-adapter",
        choices=SUPPORTED_ENDPOINT_ADAPTERS,
        default="generic",
        help="HTTP endpoint adapter. Use 'ollama' for /api/generate style endpoints.",
    )
    run_parser.add_argument(
        "--endpoint-model",
        help="Model identifier for endpoint adapters that require it, such as 'ollama'.",
    )
    run_parser.add_argument(
        "--evaluators",
        default=",".join(DEFAULT_EVALUATORS),
        help="Comma-separated list of evaluators to run.",
    )
    run_parser.add_argument(
        "--primary-evaluator",
        default="exact_match",
        help="Evaluator used to compute the headline pass rate.",
    )
    run_parser.add_argument(
        "--threshold",
        action="append",
        default=[],
        help=("Optional threshold in the form evaluator_name=value for continuous evaluators."),
    )
    run_parser.add_argument(
        "--report",
        default=DEFAULT_REPORT_PATH,
        help="Path to the JSON report.",
    )
    run_parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Endpoint timeout in seconds.",
    )
    run_parser.add_argument(
        "--retries",
        type=int,
        default=1,
        help="Number of endpoint retries after the first attempt.",
    )
    run_parser.add_argument(
        "--judge-endpoint-url",
        help=(
            "Separate endpoint URL for the llm_judge evaluator. "
            "Required when llm_judge is selected."
        ),
    )
    run_parser.add_argument(
        "--judge-endpoint-adapter",
        choices=SUPPORTED_ENDPOINT_ADAPTERS,
        help="HTTP endpoint adapter for the judge endpoint. Defaults to --endpoint-adapter.",
    )
    run_parser.add_argument(
        "--judge-endpoint-model",
        help=(
            "Model identifier for judge endpoint adapters that require it. "
            "Defaults to --endpoint-model."
        ),
    )
    run_parser.add_argument(
        "--bertscore-model",
        default="microsoft/deberta-xlarge-mnli",
        help="Model identifier to use for BERTScore.",
    )

    subparsers.add_parser("list-evaluators", help="List built-in evaluators.")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI entry point and return an exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "list-evaluators":
            _print_evaluator_listing()
            return 0
        if args.command == "run":
            report = run_harness(args)
            print(terminal_summary(report))
            return 0
    except HarnessError as exc:
        parser.exit(status=2, message=f"error: {exc}\n")

    return 1


def run_harness(args: argparse.Namespace) -> ReportPayload:
    """Run the selected evaluators and return the report payload."""
    _validate_runtime_options(timeout=args.timeout, retries=args.retries)
    cases = load_test_cases(args.input)
    selected_evaluators = _parse_evaluator_names(args.evaluators)
    thresholds = _parse_thresholds(args.threshold)

    if args.primary_evaluator not in selected_evaluators:
        raise ConfigurationError("The primary evaluator must be included in --evaluators.")

    sut_adapter = _build_http_adapter(
        adapter_name=args.endpoint_adapter,
        model=args.endpoint_model,
        adapter_option="--endpoint-adapter",
        model_option="--endpoint-model",
    )
    sut_client = build_endpoint_client(
        args.endpoint_url,
        timeout=args.timeout,
        retries=args.retries,
        adapter=sut_adapter,
    )
    judge_client: EndpointClient | None = None
    if "llm_judge" in selected_evaluators:
        if not args.judge_endpoint_url:
            raise ConfigurationError("--judge-endpoint-url is required when llm_judge is selected.")
        judge_adapter = _build_http_adapter(
            adapter_name=args.judge_endpoint_adapter or args.endpoint_adapter,
            model=args.judge_endpoint_model or args.endpoint_model,
            adapter_option="--judge-endpoint-adapter",
            model_option="--judge-endpoint-model",
        )
        judge_client = build_endpoint_client(
            args.judge_endpoint_url,
            timeout=args.timeout,
            retries=args.retries,
            adapter=judge_adapter,
        )

    evaluators = _build_evaluators(selected_evaluators, args.bertscore_model, judge_client)
    for evaluator in evaluators.values():
        evaluator.validate()
    _validate_thresholds(thresholds, evaluators)

    primary_evaluator = evaluators[args.primary_evaluator]
    if not primary_evaluator.intrinsically_labeled and args.primary_evaluator not in thresholds:
        raise ConfigurationError(
            "Continuous primary evaluators require a threshold. "
            f"Provide --threshold {args.primary_evaluator}=VALUE."
        )

    judge_endpoint_adapter: str | None = None
    judge_endpoint_model: str | None = None
    if args.judge_endpoint_url:
        judge_endpoint_adapter = args.judge_endpoint_adapter or args.endpoint_adapter
        judge_endpoint_model = args.judge_endpoint_model or args.endpoint_model

    case_reports: list[CaseReportPayload] = []
    failures: list[FailurePayload] = []
    passes = 0
    endpoint_failures = 0

    for case in cases:
        case_report, did_pass, endpoint_failed = _evaluate_case(
            case=case,
            sut_client=sut_client,
            evaluators=evaluators,
            primary_evaluator=args.primary_evaluator,
            thresholds=thresholds,
        )
        case_reports.append(case_report)
        if did_pass:
            passes += 1
        else:
            failures.append(
                {
                    "id": case.case_id,
                    "reason": _failure_reason(case_report, args.primary_evaluator),
                }
            )
        if endpoint_failed:
            endpoint_failures += 1

    report: ReportPayload = {
        "run": {
            "generated_at": datetime.now(UTC).isoformat(),
            "input_path": args.input,
            "endpoint_url": args.endpoint_url,
            "endpoint_adapter": args.endpoint_adapter,
            "endpoint_model": args.endpoint_model,
            "timeout_seconds": args.timeout,
            "retries": args.retries,
            "judge_endpoint_url": args.judge_endpoint_url,
            "judge_endpoint_adapter": judge_endpoint_adapter,
            "judge_endpoint_model": judge_endpoint_model,
            "report_path": args.report,
            "selected_evaluators": selected_evaluators,
            "thresholds": thresholds,
        },
        "summary": {
            "total_cases": len(cases),
            "passes": passes,
            "pass_rate": passes / len(cases),
            "endpoint_failures": endpoint_failures,
            "primary_evaluator": args.primary_evaluator,
            "failures": failures,
            "evaluator_summaries": summarize_scores(case_reports, selected_evaluators),
            "anomaly_count": sum(len(case["anomalies"]) for case in case_reports),
            "anomaly_summaries": summarize_anomalies(case_reports),
        },
        "cases": case_reports,
    }
    write_report(args.report, report)
    return report


def _evaluate_case(
    case: TestCase,
    sut_client: EndpointClient,
    evaluators: dict[str, Evaluator],
    primary_evaluator: str,
    thresholds: dict[str, float],
) -> tuple[CaseReportPayload, bool, bool]:
    anomalies: list[str] = []
    evaluator_payloads: list[EvaluatorPayload] = []

    try:
        endpoint_response = sut_client.generate(case.input_text)
    except EndpointInvocationError as exc:
        anomalies.append("endpoint_error")
        return (
            _build_case_report(
                case=case,
                endpoint_payload=_endpoint_error_payload(str(exc)),
                response_text=None,
                evaluator_payloads=evaluator_payloads,
                anomalies=anomalies,
            ),
            False,
            True,
        )

    response_text = endpoint_response.output_text
    endpoint_payload = _endpoint_success_payload(endpoint_response)

    if not response_text.strip():
        anomalies.append("blank_response")
    if len(response_text) > MAX_RESPONSE_CHARS:
        anomalies.append("oversized_response")

    primary_label: EvaluatorLabel | None = None
    labels_for_disagreement: set[EvaluatorLabel] = set()

    for evaluator_name, evaluator in evaluators.items():
        payload = _evaluate_case_with_evaluator(
            case=case,
            response_text=response_text,
            evaluator_name=evaluator_name,
            evaluator=evaluator,
            threshold=thresholds.get(evaluator_name),
            anomalies=anomalies,
        )
        evaluator_payloads.append(payload)
        label = payload["label"]
        if label is not None:
            labels_for_disagreement.add(label)
        if evaluator_name == primary_evaluator:
            primary_label = label
            if primary_label is None and payload["score"] is not None:
                primary_label = "fail"

    if "abstain" in labels_for_disagreement:
        anomalies.append("judge_abstention")
    if len(labels_for_disagreement) > 1:
        anomalies.append("evaluator_disagreement")

    passed = primary_label == "pass"

    return (
        _build_case_report(
            case=case,
            endpoint_payload=endpoint_payload,
            response_text=response_text,
            evaluator_payloads=evaluator_payloads,
            anomalies=anomalies,
        ),
        passed,
        False,
    )


def _build_evaluators(
    selected_names: list[str],
    bertscore_model: str,
    judge_client: EndpointClient | None,
) -> dict[str, Evaluator]:
    factories = _evaluator_factories(bertscore_model, judge_client)
    evaluators: dict[str, Evaluator] = {}
    for name in selected_names:
        factory = factories.get(name)
        if factory is None:
            raise ConfigurationError(f"Unknown evaluator '{name}'.")
        evaluators[name] = factory()
    return evaluators


def _parse_evaluator_names(raw_value: str) -> list[str]:
    names = [item.strip() for item in raw_value.split(",") if item.strip()]
    if not names:
        raise ConfigurationError("At least one evaluator must be selected.")
    duplicates = _duplicate_items(names)
    if duplicates:
        duplicate_names = ", ".join(duplicates)
        raise ConfigurationError(f"Duplicate evaluators are not allowed: {duplicate_names}.")
    return names


def _parse_thresholds(raw_thresholds: list[str]) -> dict[str, float]:
    thresholds: dict[str, float] = {}
    for raw in raw_thresholds:
        if "=" not in raw:
            raise ConfigurationError(f"Invalid threshold '{raw}'. Expected evaluator=value.")
        name, value = raw.split("=", 1)
        threshold_name = name.strip()
        if not threshold_name:
            raise ConfigurationError(f"Invalid threshold '{raw}'. Evaluator name is required.")
        if threshold_name in thresholds:
            raise ConfigurationError(f"Duplicate threshold provided for '{threshold_name}'.")
        try:
            thresholds[threshold_name] = float(value)
        except ValueError as exc:
            raise ConfigurationError(f"Invalid threshold value in '{raw}'.") from exc
    return thresholds


def _apply_threshold_if_needed(result: EvaluatorResult, threshold: float | None) -> EvaluatorResult:
    if result.label is not None or threshold is None or result.score is None:
        return result
    label: EvaluatorLabel = "pass" if result.score >= threshold else "fail"
    threshold_reason = _threshold_reason(result.score, threshold, label)
    reason = threshold_reason if result.reason is None else f"{result.reason} {threshold_reason}"
    return EvaluatorResult(
        name=result.name,
        score=result.score,
        raw_score=result.raw_score,
        label=label,
        reason=reason,
        metadata={**result.metadata, "threshold": threshold},
    )


def _threshold_reason(score: float, threshold: float, label: EvaluatorLabel) -> str:
    comparison = "met" if label == "pass" else "fell below"
    return f"Score {score:.3f} {comparison} threshold {threshold:.3f}."


def _failure_reason(case_report: CaseReportPayload, primary_evaluator: str) -> str:
    endpoint_payload = case_report["endpoint"]
    if endpoint_payload["status"] == "error":
        return endpoint_payload["reason"]
    for evaluator in case_report["evaluators"]:
        if evaluator["name"] != primary_evaluator:
            continue
        if evaluator["label"] == "abstain":
            return "Primary evaluator abstained."
        evaluator_reason = evaluator["reason"]
        if evaluator_reason:
            return evaluator_reason
    return "Primary evaluator did not pass."


def _print_evaluator_listing() -> None:
    print("Available evaluators:")
    print("- exact_match: deterministic normalized exact match, binary")
    print("- token_f1: SQuAD-style token overlap F1, continuous")
    print("- bertscore: semantic similarity via contextual embeddings, continuous")
    print("- meteor: optional segment-level lexical metric, continuous")
    print("- llm_judge: optional rubric-based evaluator, labeled pass/fail/abstain")


def _validate_runtime_options(timeout: float, retries: int) -> None:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ConfigurationError("--timeout must be a finite value greater than 0.")
    if retries < 0:
        raise ConfigurationError("--retries must be zero or greater.")


def _build_http_adapter(
    adapter_name: str,
    model: str | None,
    adapter_option: str,
    model_option: str,
) -> EndpointRequestAdapter:
    normalized_name = _parse_http_adapter_name(adapter_name, adapter_option)
    normalized_model = model.strip() if model is not None else None
    if normalized_name == "ollama" and not normalized_model:
        raise ConfigurationError(
            f"{adapter_option} ollama requires a non-empty {model_option} value."
        )
    return EndpointRequestAdapter(name=normalized_name, model=normalized_model)


def _parse_http_adapter_name(raw_value: str, option_name: str) -> EndpointAdapterName:
    if raw_value in SUPPORTED_ENDPOINT_ADAPTERS:
        return raw_value
    supported_values = ", ".join(SUPPORTED_ENDPOINT_ADAPTERS)
    raise ConfigurationError(f"{option_name} must be one of: {supported_values}.")


def _validate_thresholds(
    thresholds: dict[str, float],
    evaluators: dict[str, Evaluator],
) -> None:
    for evaluator_name, threshold in thresholds.items():
        evaluator = evaluators.get(evaluator_name)
        if evaluator is None:
            raise ConfigurationError(
                f"Threshold provided for unknown or unselected evaluator '{evaluator_name}'."
            )
        if evaluator.intrinsically_labeled:
            raise ConfigurationError(f"Evaluator '{evaluator_name}' does not accept thresholds.")
        if not math.isfinite(threshold) or threshold < 0 or threshold > 1:
            raise ConfigurationError(
                f"Threshold for '{evaluator_name}' must be a finite value between 0 and 1."
            )


def _evaluate_case_with_evaluator(
    case: TestCase,
    response_text: str,
    evaluator_name: str,
    evaluator: Evaluator,
    threshold: float | None,
    anomalies: list[str],
) -> EvaluatorPayload:
    try:
        result = evaluator.evaluate(case, response_text)
        result = _apply_threshold_if_needed(result, threshold)
        return result.to_dict()
    except EvaluatorError as exc:
        anomalies.append(f"{evaluator_name}_error")
        payload: EvaluatorPayload = {
            "name": evaluator_name,
            "score": None,
            "raw_score": None,
            "label": None,
            "reason": str(exc),
            "metadata": {},
            "error": True,
        }
        return payload


def _build_case_report(
    case: TestCase,
    endpoint_payload: EndpointPayload,
    response_text: str | None,
    evaluator_payloads: list[EvaluatorPayload],
    anomalies: list[str],
) -> CaseReportPayload:
    return CaseReport(
        case_id=case.case_id,
        input_text=case.input_text,
        expected_text=case.expected_text,
        endpoint=endpoint_payload,
        response_text=response_text,
        evaluators=evaluator_payloads,
        anomalies=list(anomalies),
    ).to_dict()


def _endpoint_error_payload(reason: str) -> EndpointErrorPayload:
    payload: EndpointErrorPayload = {"status": "error", "reason": reason}
    return payload


def _endpoint_success_payload(response: EndpointResponse) -> EndpointSuccessPayload:
    payload = response.to_dict()
    success_payload: EndpointSuccessPayload = {
        "status": "ok",
        "output_text": payload["output_text"],
        "attempts": payload["attempts"],
        "latency_ms": payload["latency_ms"],
        "provider": payload["provider"],
    }
    return success_payload


def _evaluator_factories(
    bertscore_model: str,
    judge_client: EndpointClient | None,
) -> dict[str, EvaluatorFactory]:
    return {
        "exact_match": ExactMatchEvaluator,
        "token_f1": TokenF1Evaluator,
        "meteor": MeteorEvaluator,
        "bertscore": lambda: BERTScoreEvaluator(model_type=bertscore_model),
        "llm_judge": lambda: _build_llm_judge_evaluator(judge_client),
    }


def _build_llm_judge_evaluator(judge_client: EndpointClient | None) -> Evaluator:
    if judge_client is None:
        raise ConfigurationError("--judge-endpoint-url is required when llm_judge is selected.")
    return LLMJudgeEvaluator(judge_client=judge_client)


def _duplicate_items(values: list[str]) -> list[str]:
    seen: set[str] = set()
    duplicates: list[str] = []
    for value in values:
        if value in seen and value not in duplicates:
            duplicates.append(value)
            continue
        seen.add(value)
    return duplicates
