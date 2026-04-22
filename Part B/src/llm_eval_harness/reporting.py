"""Report serialization and summary helpers."""

import json
from collections.abc import Iterator
from pathlib import Path
from statistics import mean

from llm_eval_harness.models import (
    AnomalySummary,
    CaseReportPayload,
    EvaluatorLabel,
    EvaluatorPayload,
    EvaluatorSummary,
    ReportPayload,
)


def write_report(path: str | Path, payload: ReportPayload) -> None:
    """Write the JSON report payload to disk."""
    report_path = Path(path)
    report_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )


def summarize_scores(
    case_reports: list[CaseReportPayload],
    selected_evaluators: list[str],
) -> dict[str, EvaluatorSummary]:
    """Aggregate evaluator scores across all case reports."""
    return {
        evaluator_name: _summarize_evaluator(
            _matching_evaluator_payloads(case_reports, evaluator_name)
        )
        for evaluator_name in selected_evaluators
    }


def summarize_anomalies(case_reports: list[CaseReportPayload]) -> dict[str, AnomalySummary]:
    """Aggregate anomaly counts and affected case ids."""
    anomaly_summaries: dict[str, AnomalySummary] = {}
    for case_report in case_reports:
        case_id = case_report["id"]
        for anomaly in case_report["anomalies"]:
            summary = anomaly_summaries.setdefault(
                anomaly,
                {"count": 0, "case_ids": []},
            )
            summary["count"] += 1
            summary["case_ids"].append(case_id)
    return anomaly_summaries


def terminal_summary(report: ReportPayload) -> str:
    """Render a short terminal summary for a completed run."""
    summary = report["summary"]
    lines = [
        "LLM Evaluation Harness",
        f"Primary evaluator: {summary['primary_evaluator']}",
        f"Pass rate: {summary['pass_rate']:.2%} ({summary['passes']}/{summary['total_cases']})",
        f"Endpoint failures: {summary['endpoint_failures']}",
        f"Anomalies: {summary['anomaly_count']}",
    ]
    anomaly_summaries = summary["anomaly_summaries"]
    if anomaly_summaries:
        lines.append("Anomaly details:")
        for anomaly_name, anomaly_summary in anomaly_summaries.items():
            lines.append(f"- {anomaly_name}: {anomaly_summary['count']}")
    if summary["failures"]:
        lines.append("Failures:")
        for failure in summary["failures"]:
            lines.append(f"- {failure['id']}: {failure['reason']}")
    return "\n".join(lines)


def _matching_evaluator_payloads(
    case_reports: list[CaseReportPayload],
    evaluator_name: str,
) -> Iterator[EvaluatorPayload]:
    for case_report in case_reports:
        for evaluator in case_report["evaluators"]:
            if evaluator["name"] == evaluator_name:
                yield evaluator


def _summarize_evaluator(evaluator_payloads: Iterator[EvaluatorPayload]) -> EvaluatorSummary:
    scores: list[float] = []
    labels = _empty_label_counts()
    errors = 0

    for evaluator in evaluator_payloads:
        score = evaluator["score"]
        if score is not None:
            scores.append(score)

        label = evaluator["label"]
        if label is not None:
            labels[label] += 1

        if evaluator.get("error", False):
            errors += 1

    return {
        "count": len(scores),
        "average_score": mean(scores) if scores else None,
        "labels": labels,
        "errors": errors,
    }


def _empty_label_counts() -> dict[EvaluatorLabel, int]:
    return {"pass": 0, "fail": 0, "abstain": 0}
