# ADR 001: Shared Service With RBAC-Based Multitenancy

## Status

Accepted

## Context

Multiple departments share the same serving endpoint. The engineering team is small and owns operations as well as development. The system must prevent cross-department document leakage while remaining straightforward to run. The brief also states that an internal API gateway already exists in front of the serving layer. Document security metadata is therefore part of the security boundary, not just an ingestion convenience.

## Decision

Use one shared document QA service per lifecycle environment with deny-by-default RBAC enforcement based on trusted claims from the existing internal API gateway and document security metadata.

The gateway remains the authentication boundary and forwards enterprise OIDC/JWT-style identity, department, and role claims to the environment-specific query service.

Access control is applied before retrieval and is enforced at chunk level for all query modes.

Documents or chunks missing valid department or classification metadata are quarantined from published releases by default rather than exposed with best-effort filtering.

Lifecycle environment separation is for software delivery only; each environment remains shared across departments rather than creating per-department stacks.

### Why This Choice

Reusing the existing gateway fits the brief directly and avoids inventing a second authentication control plane for one application. The gateway is already the natural place for enterprise identity integration, coarse entitlement checks, and request admission, so the document QA service can stay focused on retrieval, grounding, and fine-grained authorization. Passing trusted claims into one shared service per environment keeps multitenant enforcement explicit and auditable instead of scattering access checks across multiple deployments or per-department stacks.

## Consequences

Positive:

- one shared service shape per environment, one ingestion design, one monitoring model
- lower operational overhead than duplicated stacks
- simpler release management for the small team
- reuses the existing gateway instead of introducing a second auth boundary

Negative:

- metadata quality becomes publish-blocking and security-critical
- authorization logic must be tested aggressively
- auditability must be strong enough to prove correct filtering
- the service must trust and validate a fixed claim contract from the gateway
- environment-specific routes and credentials must be kept aligned with the RBAC contract

## Rejected Alternatives

### Per-department deployments

- improves isolation boundaries
- rejected because it multiplies infrastructure, deployment work, model serving complexity, and support burden

### Shared corpus with weak segmentation

- simplest to build
- rejected because it creates unacceptable leakage risk

### New service-specific gateway or custom auth tier

- gives the application more direct control over auth behavior
- rejected because it duplicates a platform capability that already exists and adds avoidable operational complexity
