# On-Prem Document QA System Design

For an on-prem government environment with a shared endpoint, about 2,000 internal documents, monthly updates, and roughly 20 concurrent users, I would build one shared document QA service per lifecycle environment, optimized for grounded answers, strong access control, and low operational overhead.

## Assumptions

- The corpus and user queries are English-first in v1.
- The corpus is mainly PDFs plus Office documents until the first corpus inventory proves otherwise.
- Documents missing valid department or classification metadata are quarantined and cannot be published.
- The existing internal gateway can forward trusted identity, department, and role claims to the service.
- An approved internal mirror or preloaded artifact path exists for model weights, container images, and packages because the serving layer has no internet access.
- The shared GPU cluster is mid-range, so predictable latency and concurrency matter more than maximizing single-query quality.

## Architecture Overview

Documents are staged in environment-local object storage with department and classification metadata. Python batch ingestion workers use a layout-aware parser for PDFs and image-heavy documents, a broad Office parser for `DOCX`, `PPTX`, `XLSX`, and legacy formats, and OCR only as the fallback for scanned or parser-ambiguous files. Parser outputs are normalized into one extraction schema before chunking and embedding. Environment-local PostgreSQL stores document metadata, the current searchable chunk set, compact audit rows, and feedback events using hybrid vector and full-text retrieval. Publish is an explicit step that flips an `active_release_id` only after the new release has been fully validated and indexed. The previously published release remains available for rollback, but inactive releases stay out of the hot retrieval indexes so monthly release history does not quietly become the online search surface.

Users call the existing internal API gateway, which authenticates them and passes trusted identity, department, and role claims to a stateless query service. The service applies deny-by-default RBAC filters before retrieval and enforces them at chunk level. The default `traditional` path performs one query-optimization call, one query-embedding call, bounded hybrid retrieval, one reranking pass, and one answer-generation pass under fixed candidate, context, and wall-clock budgets for predictable latency. Query-service instances use bounded database connection pools and fail-fast retrieval timeouts, and they never hold a database transaction open while waiting on model-serving calls. A separate `agentic` path is available only by explicit toggle and entitlement for harder multi-step questions, with no silent fallback from `traditional`; it is bounded by strict step, retrieval-action, token, wall-clock, and concurrency budgets so it cannot starve the default path. Both paths call shared GPU-backed model services for generation, embeddings, and reranking, and gateway-level admission control sheds excess load instead of letting queues grow without bound. Answers must use only retrieved evidence, include citations, and abstain when evidence is weak or conflicting. Every answered or abstained response returns a stable `trace_id` for later review. The request path writes a compact audit envelope synchronously; larger trace detail is flushed asynchronously by `trace_id` so governance does not become the latency bottleneck. Audit records, traces, metrics, and logs all carry `deployment_environment`, but telemetry export must be non-blocking so observability outages reduce visibility rather than stopping serving.

## Key Decisions And Tradeoffs

- Shared multi-tenant service with gateway-issued claims, not per-department stacks. This keeps operations manageable, but it makes metadata quality and authorization correctness security-critical.
- PostgreSQL hybrid retrieval, not a dedicated vector database plus search cluster. At this scale it is simpler to run and still covers semantic and exact-match retrieval, provided the hot search surface is limited to the active release and append-only audit growth is kept off the request-critical path; it still leaves less headroom if corpus size or traffic grows sharply.
- Manual publish of immutable corpus releases, not automatic live indexing. This reduces the chance of exposing partial batches, bad OCR, or incorrect security tags, but it slows freshness and adds a human validation step.
- Dual-mode RAG in one service, with `traditional` as the default and `agentic` explicitly gated. This preserves a predictable fast path while still supporting harder queries, but it increases testing and capacity-management complexity.
- Shared GPU model serving, not application-embedded runtimes or per-department model stacks. This uses the existing platform efficiently, but it introduces noisy-neighbor and queue-saturation risk.
- VM-based container deployment, not Kubernetes in v1. Docker Compose on a small number of VMs fits the team and workload better, but PostgreSQL and MinIO remain single-node service-affecting dependencies and recovery depends on backups, restore drills, and rollback rather than full HA.

## What I Would Monitor Post-Deployment

- User experience: request volume, P50/P95 latency, timeout rate, overload-shed rate, and answer rate versus abstention rate by environment and mode.
- Retrieval and grounding quality: retrieval recall on evaluation sets, reranker lift, citation coverage, whether cited chunks support the answer, and active-release chunk count versus retained cold-release count.
- Security and governance: authorization denials, attempted cross-department access, missing or quarantined security metadata, audit-write failures, and any lower-environment traffic touching production routes or quotas.
- Ingestion and release health: ingest success rate, parser route mix, OCR fallback rate, low-confidence extraction rate, publish duration, rollback time, cold-release archive age, and corpus age since last successful publish.
- Shared model-serving health: queue depth, per-model latency and timeout rate, reserved-capacity utilization, and `agentic` step-count distribution so fan-out is visible before it becomes a user-facing incident.
- PostgreSQL health: retrieval query latency, pool wait time, statement-timeout rate, autovacuum lag, index bloat, and audit-partition growth.
- Human feedback: helpful versus not-helpful rate, dissatisfaction with abstentions, and breakdowns by reason code, department, model version, and corpus release.

## One Production-Only Failure Mode

The production-only failure mode I would expect is mixed-workload amplification once real traffic combines fast `traditional` requests, occasional `agentic` requests, and months of retained operational data. Lower environments can miss this because a single agentic query or one fresh release can look acceptable in isolation, while production exposes the combined effect of concurrency, noisy neighbors, queueing, and hot-index drift if inactive releases or bulky audit writes leak into the online request path. I would mitigate this by keeping `traditional` as the default, gating `agentic` by entitlement, enforcing hard budgets, limiting hot retrieval to the active release, separating compact synchronous audit writes from bulky asynchronous trace detail, and alerting on queue depth, timeout rate, abnormal agentic fan-out, audit backlog, and lower-environment traffic hitting production-serving capacity.
