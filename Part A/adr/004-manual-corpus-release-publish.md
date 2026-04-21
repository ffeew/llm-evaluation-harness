# ADR 004: Manual Corpus Release Publish

## Status

Accepted

## Context

Documents are updated monthly, and incorrect metadata, incomplete batches, or bad OCR can create both quality and security problems. The system needs a safe operational model, explicit `dev` to `staging` to `prod` promotion, and fast rollback. Because the serving layer has no internet access, parser packages, model artifacts, and container images must come from approved internal mirrors or preloaded artifacts.

## Decision

Build ingestion around immutable staged corpus releases stored in environment-local MinIO.

Use Python 3.13 ingestion workers to pull staged files, route PDFs and image-heavy documents through Docling, route `DOCX`, `PPTX`, `XLSX`, and legacy Office formats through Apache Tika, retain PaddleOCR 3.x as the OCR fallback and validation path for scanned or parser-ambiguous material, normalize all parser output into one extraction schema, generate chunks and embeddings, and write a validated release into the current environment's PostgreSQL. Each release carries `deployment_environment` metadata. Publish does not rewrite data in place; it flips a small `active_release_id` pointer only after the new release has been fully indexed and validated. A release is only exposed to end users after that explicit publish action within the environment. `dev` uses representative non-production data for feature work. `staging` holds production-like staged releases and is the manual validation gate for release, security, and rollback checks. `prod` is updated only by explicit promotion of a validated `staging` release. Each environment keeps its previously published release online for rollback, while older superseded releases can be archived to MinIO-backed cold storage with their metadata retained for auditability.

Any staged document missing valid department or classification metadata is quarantined and excluded from publication until corrected.

### Why This Choice

MinIO gives the team an on-prem, S3-compatible object store for raw documents, staged batches, and release artifacts without introducing a cloud dependency. That fits the release-based operating model better than a filesystem-only convention because batches and published artifacts can be addressed and versioned consistently. Keeping the release staging area local to each environment preserves clear promotion and rollback boundaries while keeping the lifecycle flow easy to follow. Python workers are sufficient because ingestion happens on a controlled cadence, so the team can keep layout-aware extraction, Office parsing, OCR fallback, chunking, and embedding generation in one simple toolchain instead of operating a heavier workflow platform. A tiered Docling, Tika, and PaddleOCR path is more robust than betting on one parser or OCR engine for every source type, and the normalized extraction schema keeps chunking and citation logic insulated from parser-specific output shapes. Requiring approved internal mirrors or preloaded artifacts also keeps the pipeline compatible with an internet-restricted environment without weakening provenance controls.

## Consequences

Positive:

- reduces risk of exposing incomplete or incorrect data
- creates a clear pre-production gate before `prod` is updated
- makes validation and rollback straightforward
- improves auditability of what corpus version answered a question
- keeps the ingestion toolchain lightweight for monthly updates
- turns missing security metadata into an explicit quarantine state instead of a latent leakage risk
- keeps release history from silently inflating the online retrieval indexes

Negative:

- content freshness is slower than fully automatic indexing
- requires a lightweight human publish workflow
- duplicates release storage and metadata management across environments
- leaves some scheduling and retry logic to application-owned jobs
- requires parser-routing regression tests as document mixes change
- requires maintaining one normalization contract across multiple extraction paths
- requires an operational path for quarantine review and metadata correction
- requires an explicit cold-storage retention policy for superseded releases

## Rejected Alternatives

### Automatic publish on ingest completion

- more current data
- rejected because it increases the chance of bad parses, incorrect security tags, or partial batches becoming visible immediately

### Event-driven ingestion platform with Kafka or Airflow

- gives more scheduling and workflow features
- rejected because it adds substantial operational overhead without strong justification at monthly update cadence

### Shared release staging store across environments

- can reduce duplicate storage
- rejected because it weakens environment boundaries and makes accidental cross-environment publish or rollback harder to reason about
