# Document QA system

## Context

You are joining a small AI/ML team embedded within a government organisation. The team deploys and maintains language models for users to use in their day to day tasks.
The environment is on-premises so there is no cloud or internet access from the serving layer. You have a GPU cluster behind an API gateway. Multiple departments share the same endpoint.
The team is small and generalist with no dedicated DevOps role. So the engineers own what they build.
Note on stating assumptions: wherever the brief is underspecified, state your assumption explicitly and move on. Candidates who document their assumptions are not penalised. If anything, it helps us appreciate the solution better.

## System Design

An internal department has approached your team with this brief:
"We need an LLM-based system that can answer questions about our internal documents. We have roughly 2,000 documents updated monthly. Peak load is around 20 concurrent users. Response time should feel snappy."

Design the system. Your writeup should cover:

- Architecture overview – components and how they connect
- Key decisions and explicit tradeoffs (include what you chose not to do, and why)
- What you would monitor post-deployment
- One failure mode that would only surface in production

Limit: one page equivalent. Diagrams optional.
