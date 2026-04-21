# ADR 003: PostgreSQL Hybrid Retrieval

## Status

Accepted

## Context

The initial corpus is around 2,000 documents with monthly updates. The team has no dedicated DevOps function, so operational simplicity is a primary constraint. The service must support both semantic and exact-match retrieval patterns.

## Decision

Use PostgreSQL 18.3 as the primary store for document metadata, corpus releases, the active searchable chunk set, compact audit references, vector embeddings via `pgvector` 0.8.2, and lexical search via built-in full-text search.

Only the currently published release participates in the hot ANN and full-text indexes. Superseded releases remain addressable by release identifier for rollback and audit reconstruction, but they are excluded from normal answer retrieval so monthly history does not accumulate inside the request-critical search path.

Retrieve candidates using a bounded hybrid lexical and vector strategy directly from the application service, then rerank the merged candidate set before answer generation.

Each query-service host uses a bounded database connection pool sized against one shared PostgreSQL host. Retrieval queries use explicit statement timeouts, and no request may hold a transaction open while waiting on model-serving calls.

### Why This Choice

At roughly 2,000 documents with monthly updates, the dominant constraint is operational simplicity rather than raw search scale. PostgreSQL already fits the need to store document metadata, release state, audit references, and feedback-adjacent records, so adding `pgvector` and built-in full-text search keeps the retrieval layer in the same governed datastore. Hybrid retrieval also matches the query mix better than dense retrieval alone because internal policy questions often depend on exact phrases, acronyms, identifiers, and section references as much as semantic similarity. PostgreSQL's own versioning guidance recommends running the current minor release for a supported major version, and `pgvector` 0.8.2 has an active upgrade reason because it fixes CVE-2026-3172 in parallel HNSW index builds.

## Consequences

Positive:

- one persistent data platform for the initial scale
- simpler backup, restore, access control, and maintenance
- hybrid retrieval improves recall for both policy language and acronym-heavy queries
- avoids running a separate search or vector cluster for a small corpus
- keeps the database hot path small enough that search is unlikely to be the first bottleneck at the stated load

Negative:

- less specialized than a dedicated vector database plus search engine
- may need reevaluation if corpus size, query complexity, or traffic grows significantly
- puts query tuning and index design pressure on a single datastore
- requires discipline around release retention, pool sizing, and timeout budgets so audit or rollback data does not become the retrieval bottleneck

## Rejected Alternatives

### Dedicated vector database plus search engine

- potentially more scalable and feature-rich
- rejected because it adds moving parts without strong justification at current scale

### Dedicated vector database only

- simplifies semantic search infrastructure compared with running both vector and lexical retrieval separately
- rejected because it weakens exact-match behavior for policy language, codes, citations, and acronym-heavy queries

### Dense-only retrieval

- simpler query path
- rejected because it performs worse on exact phrases, identifiers, citations, and acronyms
