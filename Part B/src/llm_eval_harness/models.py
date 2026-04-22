"""Shared payload and domain models for harness reports."""

from dataclasses import dataclass, field
from typing import Literal, TypedDict

type EvaluatorLabel = Literal["pass", "fail", "abstain"]
type RawScore = bool | int | float | str | None
type MetadataValue = bool | int | float | str | None
type EvaluatorMetadata = dict[str, MetadataValue]


class EndpointResponsePayload(TypedDict):
    """Describe a serialized endpoint response."""

    output_text: str
    attempts: int
    latency_ms: float
    provider: str


class EndpointSuccessPayload(EndpointResponsePayload):
    """Describe a successful endpoint response payload."""

    status: Literal["ok"]


class EndpointErrorPayload(TypedDict):
    """Describe a failed endpoint response payload."""

    status: Literal["error"]
    reason: str


type EndpointPayload = EndpointSuccessPayload | EndpointErrorPayload


class EvaluatorPayloadBase(TypedDict):
    """Describe the shared fields for serialized evaluator results."""

    name: str
    score: float | None
    raw_score: RawScore
    label: EvaluatorLabel | None
    reason: str | None
    metadata: EvaluatorMetadata


class EvaluatorPayload(EvaluatorPayloadBase, total=False):
    """Describe a serialized evaluator result payload."""

    error: bool


class CaseReportPayload(TypedDict):
    """Describe a serialized per-case report payload."""

    id: str
    input: str
    expected: str
    endpoint: EndpointPayload
    response: str | None
    evaluators: list[EvaluatorPayload]
    anomalies: list[str]


class FailurePayload(TypedDict):
    """Describe a summarized failed case entry."""

    id: str
    reason: str


class EvaluatorSummary(TypedDict):
    """Describe aggregated results for one evaluator."""

    count: int
    average_score: float | None
    labels: dict[EvaluatorLabel, int]
    errors: int


class AnomalySummary(TypedDict):
    """Describe aggregated results for one anomaly type."""

    count: int
    case_ids: list[str]


class RunPayload(TypedDict):
    """Describe run-level metadata in the final report."""

    generated_at: str
    input_path: str
    endpoint_url: str
    endpoint_adapter: str
    endpoint_model: str | None
    timeout_seconds: float
    retries: int
    judge_endpoint_url: str | None
    judge_endpoint_adapter: str | None
    judge_endpoint_model: str | None
    report_path: str
    selected_evaluators: list[str]
    thresholds: dict[str, float]


class SummaryPayload(TypedDict):
    """Describe aggregate report metrics."""

    total_cases: int
    passes: int
    pass_rate: float
    endpoint_failures: int
    primary_evaluator: str
    failures: list[FailurePayload]
    evaluator_summaries: dict[str, EvaluatorSummary]
    anomaly_count: int
    anomaly_summaries: dict[str, AnomalySummary]


class ReportPayload(TypedDict):
    """Describe the top-level harness report structure."""

    run: RunPayload
    summary: SummaryPayload
    cases: list[CaseReportPayload]


@dataclass(frozen=True, slots=True)
class TestCase:
    """Store a single evaluation test case."""

    case_id: str
    input_text: str
    expected_text: str


@dataclass(slots=True)
class EndpointResponse:
    """Store a normalized endpoint response."""

    output_text: str
    attempts: int
    latency_ms: float
    provider: str

    def to_dict(self) -> EndpointResponsePayload:
        """Return the serialized payload for this endpoint response."""
        payload: EndpointResponsePayload = {
            "output_text": self.output_text,
            "attempts": self.attempts,
            "latency_ms": round(self.latency_ms, 3),
            "provider": self.provider,
        }
        return payload


@dataclass(slots=True)
class EvaluatorResult:
    """Store an evaluator result before report serialization."""

    name: str
    score: float | None
    raw_score: RawScore = None
    label: EvaluatorLabel | None = None
    reason: str | None = None
    metadata: EvaluatorMetadata = field(default_factory=dict)

    def to_dict(self) -> EvaluatorPayload:
        """Return the serialized payload for this evaluator result."""
        payload: EvaluatorPayload = {
            "name": self.name,
            "score": self.score,
            "raw_score": self.raw_score,
            "label": self.label,
            "reason": self.reason,
            "metadata": self.metadata,
        }
        return payload


@dataclass(slots=True)
class CaseReport:
    """Store the report payload for one evaluated case."""

    case_id: str
    input_text: str
    expected_text: str
    endpoint: EndpointPayload
    response_text: str | None
    evaluators: list[EvaluatorPayload]
    anomalies: list[str]

    def to_dict(self) -> CaseReportPayload:
        """Return the serialized payload for this case report."""
        payload: CaseReportPayload = {
            "id": self.case_id,
            "input": self.input_text,
            "expected": self.expected_text,
            "endpoint": self.endpoint,
            "response": self.response_text,
            "evaluators": self.evaluators,
            "anomalies": self.anomalies,
        }
        return payload
