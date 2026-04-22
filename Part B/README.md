# LLM Evaluation Harness

CLI for running short-answer QA test cases against an LLM endpoint, scoring each response with one or more evaluators, and writing a JSON report with pass/fail outcomes, failures, and anomaly breakdowns.

## Assumptions

- The harness is optimized for short-answer correctness, not open-ended generation benchmarks.
- The headline pass rate comes from one explicit `primary_evaluator`.
- Endpoint failures count as non-passing cases because they are production-relevant failures.
- Test case input stays in the existing JSONL format; provider adapters only change the outbound
  endpoint request and response handling.
- When `--endpoint-adapter ollama` is selected, the endpoint URL is assumed to accept an
  Ollama-like request body and return an Ollama-like response body.
- If the real endpoint differs from Ollama's request or response format, the adapter will need to
  be adjusted.

## Setup

This project targets Python 3.13 and `uv`.

```bash
uv sync
```

The default evaluator set only needs the base install. Optional semantic metrics can be added when needed.

If you want to opt into BERTScore:

```bash
uv sync --extra bertscore
```

If you also want `meteor`:

```bash
uv sync --all-extras
uv run python -m nltk.downloader wordnet omw-1.4
```

## Test

Run the full unit test suite:

```bash
uv run python -m unittest
```

Run the core CLI and endpoint unit tests while iterating:

```bash
uv run python -m unittest tests.test_cli tests.test_endpoint
```

## Run

Input is JSONL with `id`, `input`, and `expected` fields:

```jsonl
{"id":"q1","input":"What is the leave policy?","expected":"14 days annual leave"}
{"id":"q2","input":"Who approves travel claims?","expected":"Direct manager"}
```

List built-in evaluators:

```bash
uv run llm-eval-harness list-evaluators
```

Run with the default mock endpoint:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl
```

By default this runs `exact_match` and `token_f1`. Optional evaluators such as `bertscore`, `meteor`, and `llm_judge` must be selected explicitly.
The harness can record multiple evaluator scores, but one `primary_evaluator` decides whether each
test case passes and therefore drives the headline pass rate in the report. If you do not set
`--primary-evaluator`, it defaults to `exact_match`.
If you do not set `--endpoint-url`, the harness uses the built-in `mock://random` endpoint. Pass an
explicit `http(s)` URL when you want to hit a live endpoint instead.

Run against a model endpoint with the generic adapter:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url https://example.internal/generate
```

Run against an Ollama-compatible endpoint:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url http://localhost:11434/api/generate \
  --endpoint-adapter ollama \
  --endpoint-model gemma4
```

Use `--judge-endpoint-url` to run `llm_judge` against a separate model endpoint. If you do not
set `--judge-endpoint-adapter` or `--judge-endpoint-model`, the judge endpoint inherits the main
endpoint adapter and model configuration.

Run the most comprehensive built-in evaluation setup:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url http://localhost:11434/api/generate \
  --endpoint-adapter ollama \
  --endpoint-model gemma4 \
  --evaluators exact_match,token_f1,bertscore,meteor,llm_judge \
  --judge-endpoint-url http://localhost:11434/api/generate
```

This example exercises every built-in evaluator. It assumes you have already installed the optional
dependencies with `uv sync --all-extras` and downloaded the METEOR resources.

Run against a mock fixture:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url "mock://fixture?path=/abs/path/to/responses.json"
```

Use a continuous metric as the primary evaluator:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url https://example.internal/generate \
  --evaluators exact_match,token_f1 \
  --primary-evaluator token_f1 \
  --threshold token_f1=0.8
```

Use this when you want pass/fail to be based on `token_f1` instead of strict `exact_match`. A
threshold is required because continuous evaluators do not have an implicit pass/fail cutoff.

Opt into BERTScore after installing the extra dependency group:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url https://example.internal/generate \
  --evaluators exact_match,token_f1,bertscore
```

### Endpoint Adapters

If you do not set `--endpoint-url`, the harness uses the built-in `mock://random` endpoint.
If you pass an `http(s)` endpoint URL without `--endpoint-adapter`, the harness uses the built-in
`generic` adapter.

- Request: `POST` JSON to `--endpoint-url` with body `{"input": "<prompt>"}`.
- Accepted success responses:
  - plain text response body
  - JSON string response body
  - JSON object with one of `output`, `response`, `text`, `content`, `result`, or
    `choices[0].message.content` / `choices[0].text`
- Error handling: a JSON object with an `error` field is treated as an endpoint failure for that
  test case.

For Ollama-style `/api/generate` endpoints, use `--endpoint-adapter ollama` and provide
`--endpoint-model`.

- Request: `POST` JSON `{"model": "<model>", "prompt": "<prompt>", "stream": false}`.
- Accepted success response: JSON object with a string `response` field.
- Judge endpoints inherit the main adapter and model unless `--judge-endpoint-adapter` or
  `--judge-endpoint-model` is set explicitly.

### Adding a Built-In Adapter

Adapters are code-level extensions, not a runtime plugin system.

To add a new built-in HTTP adapter for another serving stack:

1. Extend `EndpointAdapterName` and `SUPPORTED_ENDPOINT_ADAPTERS` in
   `src/llm_eval_harness/endpoint.py`.
2. Add adapter-specific validation and request/response handling in
   `src/llm_eval_harness/endpoint.py`, primarily in `_validate_http_adapter`,
   `_build_request_payload`, and `_extract_output`.
3. Ensure the CLI exposes the adapter through `--endpoint-adapter` and
   `--judge-endpoint-adapter` in `src/llm_eval_harness/cli.py`.
4. Add unit coverage for the adapter request payload, response parsing, and any required config in
   `tests/test_endpoint.py` and `tests/test_cli.py`.
5. Update the README examples if the new adapter requires additional flags or a different wire
   contract.

Reports include per-case anomalies plus summary-level `anomaly_summaries` keyed by anomaly type,
with counts and affected case ids. The report `run` section also records the effective endpoint
configuration for the run, including adapter, model, timeout, retries, and judge-endpoint settings
when applicable.

## Scoring Methodology

This harness is aimed at short-answer QA where the expected answer is usually a short phrase or
sentence, and where operational reliability matters as much as semantic similarity. That is why the
default evaluator pair is `exact_match` plus `token_f1`.

`exact_match` is the strict gate. It lowercases, removes punctuation and articles, and then checks
whether the prediction and reference normalize to the same text. This is a good default for policy
and workflow answers because it is deterministic, cheap, and easy to explain to stakeholders. If a
model should answer `Direct manager`, a strict lexical check makes it obvious when it drifted into a
longer, hedged answer instead of returning the expected short answer. The downside is brittleness:
it will fail valid paraphrases that change wording but preserve meaning.

`token_f1` is the companion recall-oriented metric. It measures token overlap after the same
normalization step, so partial matches still get credit. This helps distinguish between a complete
miss and an answer that contains the core facts with extra wording or a minor omission. For
example, `manager approval required` should still score above zero against `Direct manager` even if
it fails exact match. The tradeoff is that token overlap is still lexical: it cannot reliably tell
the difference between a semantically equivalent paraphrase and a superficially similar but wrong
answer.

The harness separates `selected_evaluators` from the `primary_evaluator` for that reason. Multiple
evaluators can be recorded for diagnosis, while one explicit evaluator determines the headline pass
rate. When the primary evaluator is continuous, such as `token_f1`, a threshold is required because
the harness should not silently invent a pass/fail cutoff. That keeps the acceptance rule visible in
the CLI invocation and in the report.

The optional evaluators are there for cases where lexical metrics are not enough:

- `llm_judge` is useful when equivalent paraphrases are common and a rubric-following model can
  judge correctness better than token overlap. It is the most flexible option, but also the least
  deterministic and the most operationally expensive because it adds another model call.
- `bertscore` is useful when you want a semantic similarity signal without using a second judge
  model. It is still a continuous metric, so it works best as a diagnostic score or with an
  explicitly chosen threshold. It also pulls in heavier runtime dependencies.
- `meteor` is a lightweight lexical-semantic compromise that can reward stemming and synonymy better
  than pure token overlap, but it still depends on external NLTK resources and is less directly
  interpretable than exact match.

In practice, the intended operating model is:

- Use `exact_match` as the default production gate for tightly specified short answers.
- Keep `token_f1` alongside it to distinguish hard failures from near misses.
- Promote `token_f1` to the primary evaluator only when you are prepared to set and defend a
  threshold.
- Add `llm_judge` or `bertscore` when the task allows paraphrase-heavy answers and strict lexical
  metrics would undercount correct responses.

This setup favors determinism and debuggability first, while still leaving room to add more
semantic scoring when the task requires it.

## More Time

- Add parallel execution with rate limiting and retry policy controls.
- Add richer evaluator configuration for judge prompts and thresholds.
- Add report comparisons across runs for regression tracking.
- Add endpoint adapters for more serving stacks with stricter response validation.
