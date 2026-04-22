"""Normalization helpers for lexical evaluators."""

import re
import string
from collections import Counter

_ARTICLES_RE = re.compile(r"\b(a|an|the)\b")


def normalize_answer(text: str) -> str:
    """Normalize answer text for lexical comparison."""
    lowered = text.lower()
    no_punctuation = "".join(ch for ch in lowered if ch not in set(string.punctuation))
    no_articles = _ARTICLES_RE.sub(" ", no_punctuation)
    return " ".join(no_articles.split())


def normalized_tokens(text: str) -> list[str]:
    """Split normalized text into tokens."""
    normalized = normalize_answer(text)
    return normalized.split() if normalized else []


def token_f1_score(prediction: str, reference: str) -> float:
    """Compute SQuAD-style token-overlap F1."""
    prediction_tokens = normalized_tokens(prediction)
    reference_tokens = normalized_tokens(reference)

    if not prediction_tokens and not reference_tokens:
        return 1.0
    if not prediction_tokens or not reference_tokens:
        return 0.0

    overlap = Counter(prediction_tokens) & Counter(reference_tokens)
    overlap_count = sum(overlap.values())
    if overlap_count == 0:
        return 0.0

    precision = overlap_count / len(prediction_tokens)
    recall = overlap_count / len(reference_tokens)
    return 2 * precision * recall / (precision + recall)
