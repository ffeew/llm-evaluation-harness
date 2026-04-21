# ADR 009: Human Feedback Quality Monitoring

## Status

Accepted

## Context

Audit traces and offline evaluation sets are necessary for answer-quality debugging, but they do not capture whether real users found an answer useful or whether abstentions were perceived as justified. The system needs a lightweight human-feedback loop that fits a governed on-prem environment, preserves traceability, and does not let noisy user input directly change live behavior.

## Decision

Capture lightweight authenticated end-user feedback for every answered or abstained response.

Each response returns a stable `trace_id`. The query service exposes `PUT /v1/answers/{trace_id}/feedback` so a user can submit:

- `rating`: `helpful` or `not_helpful`
- `reason_code`: required for `not_helpful`
- `comment`: optional free text

Initial `reason_code` values are:

- `incorrect`
- `insufficient_evidence`
- `missing_or_bad_citation`
- `incomplete`
- `unclear`
- `unexpected_abstention`

Store feedback as append-only events in PostgreSQL with:

- submitting user identity
- `trace_id`
- `deployment_environment`
- response outcome type
- timestamp
- rating
- reason code
- optional comment

The product may expose only one current feedback state per user and answer, but the full event history is retained internally for auditability.

Join feedback to the existing audit trace so reviewers can inspect the exact evidence, citations, selected mode, model version, filters, corpus release, and deployment environment behind a rating.

Use this signal for:

- dashboards and trend monitoring by environment
- error analysis and trace review
- evaluation-set curation and regression testing

Do not use feedback as an automatic online control input for prompts, retrieval, routing, or answer gating.

### Why This Choice

Using the existing query service and PostgreSQL-backed trace model keeps feedback tied to the exact answer evidence, model version, deployment environment, and corpus release that produced a user-visible outcome. A lightweight helpful or not-helpful interaction gives broader coverage than a complex rubric would, which matters more at this stage than collecting perfect labels from a small subset of users. Keeping feedback offline-only is also deliberate: it preserves governance and makes quality improvement a reviewable engineering process instead of a hard-to-debug live adaptation loop.

## Consequences

Positive:

- adds a direct user-perceived quality signal instead of relying only on offline benchmarks
- makes repeated failure patterns easier to detect by environment, mode, model version, and corpus release
- preserves governance by tying ratings to the same append-only trace model used for audit review
- supports targeted evaluation-set growth from real production failures

Negative:

- end-user feedback is noisy and should not be treated as ground truth without review
- optional comments can contain sensitive material and need the same retention and access controls as audit records
- feedback coverage may be uneven across environments, departments, or query types
- improvement remains a human-in-the-loop process rather than an automatic optimization loop

## Rejected Alternatives

### No production feedback capture

- simplest operationally
- rejected because it leaves a gap between offline evaluation and actual user experience

### Reviewer-only or SME-only scoring

- yields cleaner labels
- rejected because it reduces coverage and misses broad day-to-day user pain signals

### Rich multi-dimension rubric on every response

- can produce more diagnostic labels
- rejected because it adds too much user friction for routine production traffic

### Automatic online adaptation from feedback

- could shorten the optimization loop
- rejected because it creates governance, debugging, and stability risks in a high-stakes internal document system

### Separate analytics or event pipeline for feedback capture

- can decouple product telemetry from the transactional system
- rejected because it adds another store and integration path without enough scale pressure to justify the extra operational complexity
