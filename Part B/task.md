# LLM Evaluation Harness

## Context

You are joining a small AI/ML team embedded within a government organisation. The team deploys and maintains language models for users to use in their day to day tasks.
The environment is on-premises so there is no cloud or internet access from the serving layer. You have a GPU cluster behind an API gateway. Multiple departments share the same endpoint.
The team is small and generalist with no dedicated DevOps role. So the engineers own what they build.
Note on stating assumptions: wherever the brief is underspecified, state your assumption explicitly and move on. Candidates who document their assumptions are not penalised. If anything, it helps us appreciate the solution better.

## Objective: Build a lightweight LLM evaluation harness.

You are given a model endpoint (you can use a dummy or mock endpoint – return a fixed or randomised string) and a JSONL test file in this format:

```jsonl
{"id": "q1", "input": "What is the leave policy?", "expected": "14 days annual leave"}
{"id": "q2", "input": "Who approves travel claims?", "expected": "Direct manager"}
```

Build a CLI tool or small service that:

- Runs each test case against the endpoint
- Scores each response (justify scoring mechanisms, given that they can vary)
- Outputs a structured summary (pass rate, failures with reasons, any anomalies)
- Handles endpoint errors gracefully

Requirements:

- The tests should run successfully
- At least one unit test
- Clear error handling for malformed input and endpoint failures
- README: what it does, how to run it, what you’d add with more time
