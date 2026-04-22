"""Deterministic normalized exact-match evaluator."""

from llm_eval_harness.evaluators.base import Evaluator
from llm_eval_harness.models import EvaluatorResult, TestCase
from llm_eval_harness.normalize import normalize_answer


class ExactMatchEvaluator(Evaluator):
    """Label responses using normalized exact match."""

    name = "exact_match"
    intrinsically_labeled = True

    def evaluate(self, case: TestCase, response_text: str) -> EvaluatorResult:
        """Compare normalized prediction and reference strings."""
        normalized_prediction = normalize_answer(response_text)
        normalized_reference = normalize_answer(case.expected_text)
        matched = normalized_prediction == normalized_reference
        return EvaluatorResult(
            name=self.name,
            score=1.0 if matched else 0.0,
            raw_score=matched,
            label="pass" if matched else "fail",
            reason=(
                "Normalized prediction matched the normalized reference."
                if matched
                else "Normalized prediction did not match the normalized reference."
            ),
            metadata={
                "normalized_prediction": normalized_prediction,
                "normalized_reference": normalized_reference,
            },
        )
