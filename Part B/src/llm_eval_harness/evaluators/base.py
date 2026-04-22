"""Base interfaces shared by evaluator implementations."""

from abc import ABC, abstractmethod

from llm_eval_harness.models import EvaluatorResult, TestCase


class Evaluator(ABC):
    """Define the shared evaluator interface."""

    name: str
    intrinsically_labeled = False

    def validate(self) -> None:
        """Perform any startup validation required by the evaluator."""

    @abstractmethod
    def evaluate(self, case: TestCase, response_text: str) -> EvaluatorResult:
        """Score a model response against a test case."""
        raise NotImplementedError
