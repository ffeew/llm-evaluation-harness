## Architecture Overview

Assuming an English-first corpus of roughly 2,000 mostly PDF and Office documents refreshed monthly, files land in environment-local object storage with department and classification metadata.
Batch ingestion workers parse digital documents directly and use OCR only for scanned or parser-ambiguous pages, then normalize the output, chunk it, generate embeddings, and write document metadata plus searchable chunks into PostgreSQL. New content is indexed as an immutable release; publish is a manual step that flips an `active_release_id` only after validation, so incomplete batches, bad OCR, or incorrect security labels do not leak into the live system. This matches the brief's scale while keeping rollback simple.

Users access the system through the existing internal API gateway, which authenticates them and forwards trusted identity, department, and role claims to a stateless query service. The query service applies deny-by-default RBAC before retrieval, runs hybrid vector and keyword search over the active release in PostgreSQL, reranks the candidates, and asks a shared GPU-backed model service to answer only from the retrieved evidence with citations. The default `traditional` path is optimized for snappy latency; an `agentic` path is available only by explicit entitlement for harder multi-step questions and is bounded by strict step, token, and wall-clock limits so it cannot starve normal traffic. Compact audit records are written synchronously, while larger traces are flushed asynchronously by `trace_id`, preserving governance without making observability the latency bottleneck.

## Key Decisions And Tradeoffs

- Shared multi-tenant service with gateway-issued claims, not separate department stacks. This keeps operations realistic for a small team, but it makes metadata quality and authorization correctness security-critical.
- PostgreSQL for hybrid retrieval, not a separate vector database plus search cluster. At this scale it is simpler to run and good enough for semantic and exact-match search, but it leaves less headroom if corpus size or traffic grows sharply.
- Manual publish of immutable corpus releases, not automatic live indexing. This reduces the risk of exposing partial batches or incorrectly classified content, but it slows document freshness and adds an operational approval step.
- Dual-mode RAG with shared GPU serving, where `traditional` is the default and `agentic` is explicitly gated. This preserves a fast path for most users while still supporting harder questions, but it introduces noisy-neighbor and capacity-management risk.
- VM-based container deployment, not Kubernetes in v1. Docker Compose on a small number of VMs fits the team's operating model, but PostgreSQL and object storage remain service-affecting dependencies that must be protected by backups, restore drills, and rollback procedures rather than full HA.

## What I Would Monitor Post-Deployment

- User experience: request volume, P50/P95 latency, timeout rate, overload-shed rate, and the split between answered and abstained responses by mode.
- Retrieval quality: evaluation-set recall, reranker lift, citation coverage, and whether cited chunks actually support the answer.
- Security and governance: authorization denials, attempted cross-department access, missing or quarantined metadata, and audit-write failures.
- Platform and release health: ingest success rate, OCR fallback rate, publish duration, rollback time, shared model-serving queue depth, and PostgreSQL query latency or pool wait time.

## One Production-Only Failure Mode

The failure mode I would expect only in production is mixed-workload amplification: normal `traditional` traffic, occasional `agentic` requests, and accumulated operational data combine to create queueing and tail-latency spikes even though each part looks acceptable in isolation in lower environments. Test environments often miss this because they do not reproduce real concurrency, noisy-neighbor effects on shared GPUs, or months of retained release and audit data. I would mitigate it by keeping `traditional` as the default path, hard-capping `agentic` budgets, limiting hot retrieval to the active release, separating compact synchronous audit writes from bulky asynchronous traces, and alerting on queue depth, timeout rate, and abnormal `agentic` fan-out before the issue becomes user-visible.
