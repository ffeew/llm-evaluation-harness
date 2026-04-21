# ADR 010: VM-Based Container Deployment For V1

## Status

Accepted

## Context

The system serves about 2,000 internal documents with monthly updates and roughly 20 concurrent users. The environment is on-premises, the internal API gateway and GPU model-serving layer already exist, and the engineering team is small with no dedicated DevOps function. The team also needs explicit `dev`, `staging`, and `prod` lifecycle environments rather than a single deployment path.

The main deployment question is whether to introduce a cluster orchestrator such as Kubernetes or keep the service on a simpler host-based deployment model.

## Decision

Deploy the document QA application on a small number of on-premises virtual machines using Docker Engine and Docker Compose v2 on each host, supervised by `systemd` or the site's standard host service manager, across three lifecycle environments: `dev`, `staging`, and `prod`.

App-owned services and data stores are fully isolated per environment. The recommended v1 topology is:

- `dev`: one shared non-HA VM running a single Compose stack for the query service, ingestion and operations jobs, PostgreSQL, MinIO, and observability
- `staging`: one isolated pre-production stack with one query-service host, one ingestion and operations host, one PostgreSQL host, one MinIO host, and one observability host
- `prod`: two stateless query-service hosts behind the existing internal API gateway, plus one ingestion and operations host, one PostgreSQL host, one MinIO host, and one observability host
- the existing gateway and shared GPU serving layer remain external platform dependencies, but each environment uses separate routes or service accounts and quota or concurrency controls so lower environments cannot affect production traffic

The initial connection budget for `prod` is 12 PostgreSQL connections per query-service host, 4 for the ingestion and operations host, and at least 8 reserved for administration, autovacuum, and restore activity. If application worker counts grow beyond that budget, introduce a lightweight connection pooler before raising PostgreSQL's connection count.

Telemetry export from app-owned services is asynchronous. Losing the observability host reduces visibility, but it must not block request handling, ingestion, or corpus publish flows.

This is intentionally not a strict high-availability design. The v1 goal is low operational overhead, a clear pre-production gate, and fast recovery through backups, restore procedures, and corpus rollback rather than full continuity through any single infrastructure failure. The recovery target for `prod` is RPO of 1 hour and RTO of 4 hours for PostgreSQL and MinIO, backed by WAL-capable backups and quarterly restore drills.

## Why This Choice

At this scale, Kubernetes would add substantial operational surface area without solving the dominant problem. The system already depends on an existing gateway and shared GPU platform, the query service is stateless, ingestion is batch-oriented, and the team needs a deployment model they can operate directly.

Docker Compose on a small number of hosts is enough to package the services consistently, run the same containers across environments, and keep service configuration explicit without introducing a control plane the team must also own. Full app-owned isolation between `dev`, `staging`, and `prod` gives the team a safe pre-production path without forcing per-department stacks. Keeping `staging` near production catches release and operational problems earlier, while keeping `dev` compact avoids wasting scarce on-prem infrastructure on daily iteration. Running two query-service hosts only in `prod` gives modest resilience where it matters most for end-user traffic while preserving a simple operating model.

## Consequences

Positive:

- keeps the deployment model aligned with the team's operational capacity
- avoids introducing a Kubernetes control plane for a modest workload
- preserves consistent container packaging across `dev`, `staging`, and `prod`
- gives `staging` a production-like validation role without making `dev` unnecessarily heavy
- allows one `prod` query-service host to fail without fully taking down user traffic
- keeps the infrastructure boundaries clear between app-owned services and the existing gateway and GPU platform

Negative:

- PostgreSQL and MinIO remain service-affecting single-node dependencies in each environment
- duplicating app-owned stacks across environments increases infrastructure footprint
- deployments and failover are more manual than they would be on a mature orchestration platform
- host-level monitoring, backup discipline, and restore drills become more important because the design is not strict HA
- future scale-out will need a reevaluation of scheduling, service discovery, and rolling-update mechanics
- the observability host is also single-node, so outages reduce operational visibility until restored
- connection counts must stay explicitly budgeted because one PostgreSQL host backs both production query hosts

## Rejected Alternatives

### Shared app-owned backends across environments

- lower infrastructure footprint
- rejected because weaker isolation makes pre-production changes, bad data, or misrouted traffic too likely to affect production and complicates rollback and audit boundaries

### One production-shaped topology for every environment

- maximizes parity
- rejected because mirroring production host count and capacity in `dev` would consume too much infrastructure for too little day-to-day engineering benefit

### Kubernetes from day one

- offers stronger orchestration, scheduling, and rollout primitives
- rejected because the current workload and team size do not justify the extra operational surface unless a stable internal Kubernetes platform already exists

### Another orchestrator such as Nomad

- lighter than Kubernetes in some environments
- rejected because it still introduces another control plane and operating model without materially improving the main v1 constraints

## Revisit Triggers

Reevaluate this decision if any of the following become true:

- concurrency or department count grows enough that host-based operations become a bottleneck
- uptime requirements move from recovery-oriented to strict HA or near-zero-downtime expectations
- the organization provides a mature internal Kubernetes platform the team can consume rather than operate
- repeated drift between `staging` and `prod` causes deployment surprises despite the near-production topology
- the service splits into more independently scaled components than the current topology assumes
