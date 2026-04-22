import sys
import unittest
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from llm_eval_harness.endpoint import EndpointClient
from llm_eval_harness.evaluators.bertscore import BERTScoreEvaluator
from llm_eval_harness.evaluators.exact_match import ExactMatchEvaluator
from llm_eval_harness.evaluators.llm_judge import LLMJudgeEvaluator
from llm_eval_harness.evaluators.meteor import MeteorEvaluator
from llm_eval_harness.evaluators.token_f1 import TokenF1Evaluator
from llm_eval_harness.models import EndpointResponse, TestCase


class _FakeJudgeClient(EndpointClient):
    def __init__(self, output_text: str) -> None:
        super().__init__(url="mock://judge", timeout=1.0, retries=0)
        self.output_text = output_text

    def generate(self, prompt: str) -> EndpointResponse:
        del prompt
        return EndpointResponse(
            output_text=self.output_text,
            attempts=1,
            latency_ms=1.0,
            provider=self.url,
        )


class _FakeBERTScorer:
    def score(
        self,
        predictions: Sequence[str],
        references: Sequence[str],
    ) -> tuple[object, object, list[float]]:
        del predictions, references
        return None, None, [0.875]


class EvaluatorTests(unittest.TestCase):
    case: TestCase

    def setUp(self) -> None:
        self.case = TestCase(
            case_id="q1",
            input_text="What is the leave policy?",
            expected_text="14 days annual leave",
        )

    def test_exact_match_normalizes_articles_and_case(self) -> None:
        result = ExactMatchEvaluator().evaluate(self.case, "The 14 days annual leave")
        self.assertEqual(result.label, "pass")
        self.assertEqual(result.score, 1.0)

    def test_token_f1_partial_credit(self) -> None:
        result = TokenF1Evaluator().evaluate(self.case, "14 days leave")
        score = result.score
        self.assertIsNotNone(score)
        if score is None:
            self.fail("TokenF1Evaluator should always return a numeric score.")
        self.assertGreater(score, 0.0)
        self.assertLess(score, 1.0)

    def test_meteor_uses_injected_scorer(self) -> None:
        evaluator = MeteorEvaluator(scorer=lambda ref, pred: 0.42)
        evaluator.validate()
        result = evaluator.evaluate(self.case, "14 days annual leave")
        self.assertEqual(result.score, 0.42)

    def test_bertscore_uses_injected_scorer(self) -> None:
        evaluator = BERTScoreEvaluator(scorer=_FakeBERTScorer())
        evaluator.validate()
        result = evaluator.evaluate(self.case, "14 days annual leave")
        self.assertAlmostEqual(result.score or 0.0, 0.875)

    def test_llm_judge_maps_score_three_to_abstain(self) -> None:
        evaluator = LLMJudgeEvaluator(
            judge_client=_FakeJudgeClient('{"score": 3, "reason": "Borderline."}')
        )
        result = evaluator.evaluate(self.case, "Maybe 14 days")
        self.assertEqual(result.label, "abstain")

    def test_llm_judge_accepts_fenced_json_output(self) -> None:
        evaluator = LLMJudgeEvaluator(
            judge_client=_FakeJudgeClient(
                '```json\n{"score": 5, "reason": "Matches the expected answer."}\n```'
            )
        )
        result = evaluator.evaluate(self.case, "14 days annual leave")
        self.assertEqual(result.label, "pass")
        self.assertEqual(result.score, 1.0)
