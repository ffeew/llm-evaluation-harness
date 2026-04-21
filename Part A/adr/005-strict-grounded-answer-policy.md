# ADR 005: Strict Grounded Answer Policy

## Status

Accepted

## Context

The system will answer questions about internal documents in a government environment. In this setting, unsupported answers are more harmful than abstentions, especially for policy or operational guidance.

## Decision

Require answers to be grounded only in retrieved evidence. If evidence is weak, missing, or conflicting, the system abstains rather than guessing. Every answered response must include citations. This policy applies to both `traditional` and `agentic` modes and is enforced through the answer-generation contract rather than user discretion.

## Consequences

Positive:

- lowers hallucination risk
- aligns better with governance and compliance expectations
- makes audit review more defensible

Negative:

- users will receive more non-answers
- prompt and UX design must clearly communicate abstention behavior

## Rejected Alternatives

### Helpful synthesis with limited unsupported reasoning

- can feel more useful in ambiguous cases
- rejected because it increases ambiguity, governance risk, and review difficulty
