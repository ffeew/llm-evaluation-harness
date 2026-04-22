"""Token-overlap F1 evaluator."""

from llm_eval_harness.evaluators.base import Evaluator
from llm_eval_harness.models import EvaluatorResult, TestCase
from llm_eval_harness.normalize import token_f1_score


class TokenF1Evaluator(Evaluator):
    """Score responses with SQuAD-style token F1."""

    name = "token_f1"

    def evaluate(self, case: TestCase, response_text: str) -> EvaluatorResult:
        """Compute token-overlap F1 for a response."""
        score = token_f1_score(response_text, case.expected_text)
        return EvaluatorResult(
            name=self.name,
            score=score,
            raw_score=score,
            reason="SQuAD-style token overlap F1.",
        )
