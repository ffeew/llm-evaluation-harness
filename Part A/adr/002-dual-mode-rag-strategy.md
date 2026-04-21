# ADR 002: Dual-Mode RAG Strategy

## Status

Accepted

## Context

There are two relevant serving patterns for this problem:

- traditional RAG with a fixed retrieve-rerank-answer flow
- agentic RAG with iterative planning and retrieval

Traditional RAG is easier to govern and audit. Agentic RAG can answer a harder class of questions but is more expensive and less predictable.

## Decision

Support both modes in one Python 3.13 service built with FastAPI 0.136.0 and Pydantic 2.13.2:

- `traditional` is the default mode for production traffic
- `agentic` is available only by explicit toggle and entitlement
- no silent automatic fallback from traditional to agentic in v1

The `traditional` path is implemented as deterministic in-process retrieval, reranking, and answer-generation modules with thinking disabled on the default generation path for predictable latency. Its serving contract is:

- one query-embedding call
- `top_k_vector = 40`
- `top_k_lexical = 40`
- merge and deduplicate to at most 60 candidates before reranking
- rerank to the best 12 chunks
- answer from at most 6 chunks or 4,500 source tokens, whichever limit is hit first
- fail the request if the service exceeds a 5-second wall-clock budget

The `agentic` path is implemented with PydanticAI 1.84.1 and bounded by strict budgets on steps, retrieval actions, tokens, and wall-clock time. Its serving contract is:

- at most 3 retrieval actions
- at most 4 model turns including the final answer
- the same per-retrieval candidate ceilings as `traditional`
- final answer context capped at 8 chunks or 6,000 source tokens
- total generated-token budget capped at 1,500 tokens
- fail the request if the service exceeds a 12-second wall-clock budget

Agentic access is granted only when trusted gateway claims or equivalent environment-scoped policy explicitly entitle the caller to use it. Requests that are not entitled or exceed budgets fail closed rather than silently switching modes.

### Why This Choice

Keeping both modes in one FastAPI service avoids another deployment boundary for a workload that is modest in scale but sensitive to latency and auditability. The traditional path stays as plain deterministic application code because it is the default serving mode and should be as simple as possible to reason about. PydanticAI remains the better fit than a graph-first framework for this bounded path because it keeps tool inputs and outputs strongly typed, stays inside the Pydantic ecosystem used by the API layer, and reached v1 in September 2025, which materially reduces its earlier maturity risk. Python 3.13 is the runtime target because it stays inside vLLM's documented Python 3.10-3.13 support window while still moving off 3.12.

## Consequences

Positive:

- preserves a predictable default path
- supports harder multi-hop and ambiguous queries when needed
- avoids forcing every request through the most expensive orchestration path
- keeps both query modes in one service boundary with typed request validation

Negative:

- increases product surface area and test scope
- requires mode-aware capacity controls and observability
- complicates support documentation and operational tuning
- introduces a framework dependency for the bounded `agentic` path
- still requires careful budget enforcement and periodic retuning of candidate ceilings to stop agentic fan-out under load

## Rejected Alternatives

### Traditional only

- simplest design
- rejected because it under-serves harder cross-document and decomposition-heavy questions

### Agentic only

- most flexible behavior
- rejected because it would increase latency variance, load amplification, debugging difficulty, and audit complexity for all users

### LangGraph

- provides explicit graph modeling for complex multi-step flows
- rejected because this design only needs a bounded agentic path, and a graph-centric abstraction adds more orchestration surface than necessary

### Handwritten agent orchestration code

- removes a framework dependency and can be highly tailored
- rejected because it would force the team to build and maintain its own typed tool, retry, and structured-result patterns around the agentic path

### Separate agent orchestration service or generic agent framework

- can isolate the experimental path from the default request flow
- rejected because it adds another deployment boundary and makes debugging harder for a modest workload
