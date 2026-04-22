"""Rubric-driven evaluator backed by a second model endpoint."""

import json
from typing import TypedDict

from llm_eval_harness.endpoint import EndpointClient
from llm_eval_harness.errors import EndpointInvocationError, EvaluatorError
from llm_eval_harness.evaluators.base import Evaluator
from llm_eval_harness.models import EvaluatorLabel, EvaluatorResult, TestCase

JUDGE_RUBRIC = """You are a strict correctness evaluator for short-answer question answering.

Evaluate whether the ACTUAL answer is correct with respect to the QUESTION and the EXPECTED answer.
Treat equivalent paraphrases as correct.
Do not reward extra words unless they preserve correctness.
Penalize contradictions, fabricated facts, and missing key facts.

Scoring rubric:
1 = incorrect or contradictory
2 = mostly incorrect
3 = partially correct, ambiguous, or uncertain enough that automated pass/fail would be unsafe
4 = correct with minor omissions or wording differences
5 = correct and complete

Return JSON only with this exact schema:
{"score": <integer 1-5>, "reason": "<short explanation>"}
"""


class JudgeOutput(TypedDict):
    """Describe the structured payload returned by the judge model."""

    score: int
    reason: str


class LLMJudgeEvaluator(Evaluator):
    """Score responses with a rubric-following judge model."""

    name = "llm_judge"
    intrinsically_labeled = True

    def __init__(self, judge_client: EndpointClient) -> None:
        """Store the endpoint client used for judge prompts."""
        self.judge_client = judge_client

    def evaluate(self, case: TestCase, response_text: str) -> EvaluatorResult:
        """Ask the judge model to score a response for a test case."""
        prompt = (
            f"{JUDGE_RUBRIC}\n\n"
            f"QUESTION:\n{case.input_text}\n\n"
            f"EXPECTED:\n{case.expected_text}\n\n"
            f"ACTUAL:\n{response_text}\n"
        )

        try:
            judge_response = self.judge_client.generate(prompt)
        except EndpointInvocationError as exc:
            raise EvaluatorError(f"Judge endpoint failed: {exc}") from exc
        raw_output = judge_response.output_text
        parsed = _parse_judge_output(raw_output)
        score = parsed["score"]
        label = _score_to_label(score)
        return EvaluatorResult(
            name=self.name,
            score=(score - 1) / 4,
            raw_score=score,
            label=label,
            reason=parsed["reason"],
            metadata={"judge_provider": judge_response.provider},
        )


def _parse_judge_output(raw_output: str) -> JudgeOutput:
    candidate = raw_output.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`").strip()
        if candidate.lower().startswith("json"):
            candidate = candidate[4:].strip()

    if not candidate.startswith("{"):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end != -1 and end > start:
            candidate = candidate[start : end + 1]

    try:
        payload: object = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise EvaluatorError(f"Judge output was not valid JSON: {raw_output!r}") from exc

    if not isinstance(payload, dict):
        raise EvaluatorError("Judge output JSON must be an object.")

    score = payload.get("score")
    reason = payload.get("reason")

    if not isinstance(score, int) or score < 1 or score > 5:
        raise EvaluatorError("Judge output must contain an integer 'score' between 1 and 5.")
    if not isinstance(reason, str) or not reason.strip():
        raise EvaluatorError("Judge output must contain a non-empty string 'reason'.")

    return {"score": score, "reason": reason.strip()}


def _score_to_label(score: int) -> EvaluatorLabel:
    if score <= 2:
        return "fail"
    if score == 3:
        return "abstain"
    return "pass"
