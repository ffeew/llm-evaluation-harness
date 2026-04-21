# ADR 008: Shared GPU Model Serving Behind The Internal Gateway

## Status

Accepted

## Context

The brief states that the environment is on-premises, there is no cloud or internet access from the serving layer, and a GPU cluster already exists behind an API gateway. Multiple departments share the same endpoint, and the engineering team is small. Assume the initial corpus and query workload is English-first, the shared GPU cluster is mid-range rather than oversized, and approved internal mirrors or preloaded artifacts exist for model weights, container images, and packages.

The design therefore needs a model-serving approach that uses the existing GPU footprint efficiently, supports multiple model functions such as generation, embeddings, and reranking, and does not force each application service to own GPU-bound model processes.

## Decision

Serve the local models through a shared internal inference layer on the GPU cluster behind the existing API gateway.

Use vLLM 0.19.1 for answer-generation endpoints and Hugging Face Text Embeddings Inference (TEI) 1.9.3 for embedding and reranking endpoints.

The default model set is:

- generation: `Qwen/Qwen3-8B`
- embeddings: `Qwen/Qwen3-Embedding-0.6B`
- reranking: `Alibaba-NLP/gte-reranker-modernbert-base`

The runtime policy is:

- `traditional` mode uses the generation model with thinking disabled for predictable latency
- `agentic` mode may enable thinking, but only inside strict step, token, and wall-clock budgets
- request admission is mode-aware, with a default per-environment ceiling of 24 in-flight `traditional` requests and 2 in-flight `agentic` requests
- overload protection sheds new `agentic` traffic first and then excess `traditional` traffic instead of allowing unbounded queue growth
- `dev`, `staging`, and `prod` use separate routes or service accounts with independent quotas so lower environments cannot consume production capacity

This serving layer exposes internal endpoints for:

- generation
- embeddings
- reranking

The document QA service remains stateless and calls these internal model endpoints rather than hosting model runtimes in-process.

### Why This Choice

Generation and encoder workloads have different performance shapes, so using one runtime for everything is not the most practical choice. vLLM remains the strongest operational fit for decoder-style answer generation because it is designed for efficient GPU-backed text generation under concurrent load. TEI remains the cleaner fit for embeddings and reranking because those workloads are encoder-oriented and benefit from a serving layer built around structured inference rather than long-form generation. `Qwen/Qwen3-8B` is a good current default for a shared mid-range cluster because it is a current open-weight model, works well with vLLM, and supports both thinking and non-thinking modes without forcing a larger model onto the default traffic path. `Qwen/Qwen3-Embedding-0.6B` is listed in TEI's supported embedding models and offers a good quality-throughput balance. `Alibaba-NLP/gte-reranker-modernbert-base` is listed in TEI's supported rerankers and is explicitly English-primary, which matches the documented corpus assumption. These defaults are starting baselines, not permanent winners, and should be changed if internal evals show a clearer fit.

## Consequences

Positive:

- uses the infrastructure already described in the brief
- pools GPU capacity across departments and workloads
- keeps the query service simpler to deploy and scale
- centralizes model versioning, quotas, and serving-side observability
- lets generation and encoder workloads use serving runtimes that fit each workload shape
- gives the default `traditional` path a protected latency lane at the stated v1 load

Negative:

- introduces a shared dependency for all requests
- creates noisy-neighbor risk if one workload saturates the model-serving queue
- requires concurrency controls, queue management, and strong monitoring
- requires operating two serving runtimes instead of one
- requires regular internal bakeoffs because open-weight model rankings move quickly
- requires periodic retuning of mode ceilings as real user traffic mixes change

## Rejected Alternatives

### Application-embedded model runtimes

- reduces one network hop
- rejected because it couples the QA service tightly to GPU scheduling, complicates deployment, and wastes resources when scaled out

### Single serving runtime for generation, embeddings, and reranking

- simplifies the serving estate to one operational tool
- rejected because one runtime is unlikely to be equally strong for decoder generation and encoder-heavy embedding or reranking workloads

### Larger generation model as the default

- could improve answer quality on some benchmarks
- rejected because the shared mid-range cluster and snappy-latency requirement make concurrency and predictable queue depth more important than chasing the heaviest default model

### Per-department model-serving stacks

- improves isolation
- rejected because it duplicates operations and fragments GPU utilization across a relatively modest workload
