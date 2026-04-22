"""BERTScore evaluator integration."""

from collections.abc import Sequence
from typing import Protocol

from llm_eval_harness.errors import ConfigurationError, EvaluatorError
from llm_eval_harness.evaluators.base import Evaluator
from llm_eval_harness.models import EvaluatorResult, TestCase


class SupportsToList(Protocol):
    """Describe score containers that can be converted with ``tolist``."""

    def tolist(self) -> float | list[float]:
        """Return the score payload as a float or float list."""
        ...


type ScoreValue = SupportsToList | Sequence[float] | float


class BERTScorerProtocol(Protocol):
    """Describe the subset of the BERTScorer API used by the harness."""

    def score(
        self,
        predictions: Sequence[str],
        references: Sequence[str],
    ) -> tuple[object, object, ScoreValue]:
        """Return precision, recall, and F1-style score payloads."""
        ...


class BERTScoreEvaluator(Evaluator):
    """Score responses with BERTScore F1."""

    name = "bertscore"

    def __init__(
        self,
        model_type: str = "microsoft/deberta-xlarge-mnli",
        scorer: BERTScorerProtocol | None = None,
    ) -> None:
        """Configure the evaluator with a model name or injected scorer."""
        self.model_type = model_type
        self._scorer = scorer

    def validate(self) -> None:
        """Initialize the scorer dependency if needed."""
        if self._scorer is not None:
            return
        try:
            from bert_score import BERTScorer
        except ImportError as exc:
            raise ConfigurationError(
                "The 'bertscore' evaluator requires bert-score and torch. "
                "Install the optional dependency group with 'uv sync --extra bertscore'."
            ) from exc

        try:
            self._scorer = BERTScorer(
                model_type=self.model_type,
                lang="en",
                rescale_with_baseline=False,
            )
        except Exception as exc:  # pragma: no cover - depends on local model/runtime availability
            raise ConfigurationError(
                "BERTScore could not initialize. Ensure the model is available in the "
                f"runtime environment: {self.model_type}."
            ) from exc

    def evaluate(self, case: TestCase, response_text: str) -> EvaluatorResult:
        """Score a response with BERTScore."""
        scorer = self._scorer
        if scorer is None:
            raise EvaluatorError("BERTScore evaluator was used before validation.")
        try:
            _, _, f1_scores = scorer.score([response_text], [case.expected_text])
        except Exception as exc:  # pragma: no cover - external runtime dependency
            raise EvaluatorError(f"BERTScore failed during scoring: {exc}") from exc

        score = _scalarize(f1_scores)
        return EvaluatorResult(
            name=self.name,
            score=score,
            raw_score=score,
            reason=f"BERTScore F1 using model '{self.model_type}'.",
            metadata={"model_type": self.model_type},
        )


def _scalarize(value: ScoreValue) -> float:
    if hasattr(value, "tolist"):
        return _scalarize_tolist(value.tolist())
    if isinstance(value, Sequence):
        if not value:
            raise EvaluatorError("BERTScore returned an empty score sequence.")
        return float(value[0])
    return float(value)


def _scalarize_tolist(value: float | list[float]) -> float:
    if isinstance(value, list):
        if not value:
            raise EvaluatorError("BERTScore returned an empty score sequence.")
        return float(value[0])
    return float(value)
