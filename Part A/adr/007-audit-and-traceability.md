# ADR 007: Audit And Traceability Layer

## Status

Accepted

## Context

The service must be strongly auditable. This matters for security review, incident response, answer-quality debugging, and governance. Agentic mode especially adds more internal decision points that need to be reconstructable.

## Decision

Implement an append-only audit layer with compact request-summary records stored synchronously in PostgreSQL, detailed trace artifacts written asynchronously by `trace_id`, instrument services with OpenTelemetry, export metrics to Prometheus, visualize dashboards in Grafana, and collect logs in Loki. All traces, metrics, logs, and audit records must carry `deployment_environment`.

The synchronous PostgreSQL record is the request-critical audit envelope and contains the data needed for governance joins and basic reconstruction under load. Bulky artifacts such as agentic step transcripts, full prompt or response payloads, and extended retrieval detail are flushed asynchronously as compressed objects in environment-local MinIO with PostgreSQL references by `trace_id`.

Telemetry export must be asynchronous and fail open. Loss of Prometheus, Grafana, Loki, or downstream collectors reduces visibility but must not block answer serving, ingestion, or corpus publish flows.

The synchronous audit-summary and feedback tables are time-partitioned monthly with explicit retention review so append-only governance data does not share one ever-growing hot table with answer serving.

The audit layer records:

- identity and claims snapshot
- deployment environment
- selected query mode
- effective filters
- corpus release identifier
- retrieved and reranked chunk identifiers and scores in compact form
- model and prompt versions
- references to agentic planning and retrieval steps
- final outcome, citations, and latency

The trace format must support full request reconstruction after the fact and make cross-environment comparisons possible without mixing `dev`, `staging`, and `prod` data.

### Why This Choice

Keeping the compact audit envelope in PostgreSQL keeps the searchable governance keys in the same governed datastore as corpus and release state, which makes joins by `trace_id`, `deployment_environment`, `corpus_release_id`, and model version straightforward during investigations. Offloading bulky trace artifacts to MinIO reduces synchronous write amplification and keeps append-only agentic detail from competing directly with the retrieval hot path. OpenTelemetry plus Prometheus, Grafana, and Loki is a standard open-source stack that the team can run on-prem without depending on SaaS observability products. This combination also separates concerns cleanly: compact audit metadata for governance joins, object-backed trace artifacts for deep reconstruction, traces for distributed request flow, metrics for alerting, and logs for operational detail.

## Consequences

Positive:

- enables compliance review and incident investigation
- makes answer-quality regressions diagnosable
- supports comparison of behavior across `dev`, `staging`, and `prod` without mixing signals
- allows comparison of traditional and agentic behavior using the same evidence trail
- uses a standard open-source observability stack instead of introducing vendor-specific tooling
- keeps governance writes from dominating hot-path database latency

Negative:

- adds storage, indexing, and retention considerations
- environment labels increase observability cardinality and need disciplined use
- requires careful handling of sensitive trace contents
- requires disciplined trace naming, retention, and sampling policies to stay useful
- observability outages become an operational blind spot rather than a serving outage, so degraded-visibility procedures are still required
- audit investigation now spans PostgreSQL and MinIO rather than one store

## Rejected Alternatives

### Minimal request logging

- cheaper and simpler
- rejected because it is insufficient for security review, agent-step reconstruction, and grounded-answer debugging

### Logs and metrics without distributed tracing

- simpler to operate than a full trace stack
- rejected because cross-service latency and agentic fan-out issues are harder to reconstruct without end-to-end request traces

### SaaS observability platform

- can reduce self-hosted tooling burden
- rejected because the environment is on-prem and internet-restricted, and operational telemetry may itself be sensitive
