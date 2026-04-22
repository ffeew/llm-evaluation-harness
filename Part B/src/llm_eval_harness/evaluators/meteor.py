"""METEOR evaluator integration."""

from collections.abc import Callable

from llm_eval_harness.errors import ConfigurationError, EvaluatorError
from llm_eval_harness.evaluators.base import Evaluator
from llm_eval_harness.models import EvaluatorResult, TestCase


class MeteorEvaluator(Evaluator):
    """Score responses with the METEOR metric."""

    name = "meteor"

    def __init__(
        self,
        scorer: Callable[[list[str], list[str]], float] | None = None,
    ) -> None:
        """Configure the evaluator with an optional injected scorer."""
        self._scorer = scorer

    def validate(self) -> None:
        """Initialize the scorer dependency if needed."""
        if self._scorer is None:
            try:
                from nltk.translate.meteor_score import single_meteor_score
            except ImportError as exc:
                raise ConfigurationError(
                    "The 'meteor' evaluator requires nltk. Install the optional dependency "
                    "group with 'uv sync --extra meteor'."
                ) from exc

            self._scorer = lambda reference, prediction: float(
                single_meteor_score(reference, prediction)
            )

            try:
                self._scorer(["car"], ["automobile"])
            except LookupError as exc:
                raise ConfigurationError(
                    "The 'meteor' evaluator requires NLTK WordNet data. "
                    "Install nltk and download the 'wordnet' and 'omw-1.4' corpora "
                    "in the target environment."
                ) from exc

    def evaluate(self, case: TestCase, response_text: str) -> EvaluatorResult:
        """Score a response with METEOR."""
        scorer = self._scorer
        if scorer is None:
            raise EvaluatorError("METEOR evaluator was used before validation.")
        try:
            score = scorer(case.expected_text.split(), response_text.split())
        except LookupError as exc:
            raise EvaluatorError(
                "METEOR could not run because required NLTK corpora are unavailable."
            ) from exc
        return EvaluatorResult(
            name=self.name,
            score=score,
            raw_score=score,
            reason="METEOR segment-level score.",
        )
