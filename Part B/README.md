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

Run against a model endpoint:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url https://example.internal/generate
```

By default this runs `exact_match` and `token_f1`. Optional evaluators such as `bertscore`, `meteor`, and `llm_judge` must be selected explicitly.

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

Opt into BERTScore after installing the extra dependency group:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url https://example.internal/generate \
  --evaluators exact_match,token_f1,bertscore
```

The `generic` adapter sends `{"input": "..."}` over `POST` and accepts plain text or JSON with one
of `output`, `response`, `text`, `content`, `result`, or `choices[0].message.content` /
`choices[0].text`. The `ollama` adapter sends `{"model": "...", "prompt": "...", "stream":
false}` and expects the generated text in the JSON `response` field.

Reports include per-case anomalies plus summary-level `anomaly_summaries` keyed by anomaly type,
with counts and affected case ids. The report `run` section also records the effective endpoint
configuration for the run, including adapter, model, timeout, retries, and judge-endpoint settings
when applicable.

## More Time

- Add parallel execution with rate limiting and retry policy controls.
- Add richer evaluator configuration for judge prompts and thresholds.
- Add report comparisons across runs for regression tracking.
- Add endpoint adapters for more serving stacks with stricter response validation.
