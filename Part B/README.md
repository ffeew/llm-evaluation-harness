# LLM Evaluation Harness

CLI for running short-answer QA test cases against an LLM endpoint, scoring each response with one or more evaluators, and producing both a terminal summary and a structured JSON report.

## What It Does

- Runs each JSONL test case against a model endpoint.
- Scores each response with one or more evaluators.
- Computes a headline pass rate from one explicit `primary_evaluator`.
- Writes a JSON report with per-case results, failures, evaluator summaries, and anomalies.
- Handles malformed input, endpoint failures, and evaluator failures with explicit errors or report entries.

## Assumptions

- The harness is aimed at short-answer correctness, not open-ended generation benchmarks.
- The headline pass rate should come from one clearly chosen evaluator instead of implicitly mixing metrics.
- Endpoint failures are production-relevant failures, so they count as non-passing cases.

## Setup

This project targets Python 3.13 and `uv`.

```bash
uv sync
```

The default evaluator set is `exact_match` plus `token_f1`, so the base install is enough for the main assignment workflow.

If you want to run optional evaluators such as `bertscore`, `meteor`, or `llm_judge`, see
[Optional Evaluators](#optional-evaluators) below for prerequisites and example commands.

## Test

The repository includes unit tests for dataset validation, CLI behavior, endpoint handling, and evaluator behavior.

```bash
uv run python -m unittest
```

## Input Format

Input is JSONL with one object per line and these required string fields:

- `id`
- `input`
- `expected`

Example:

```jsonl
{"id":"q1","input":"What is the leave policy?","expected":"14 days annual leave"}
{"id":"q2","input":"Who approves travel claims?","expected":"Direct manager"}
```

## Run

List built-in evaluators:

```bash
uv run llm-eval-harness list-evaluators
```

Run a deterministic local example with a fixture-backed mock endpoint:

```bash
cat > fixture.json <<'EOF'
{
  "What is the leave policy?": "14 days annual leave",
  "Who approves travel claims?": "Direct manager"
}
EOF

uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url "mock://fixture?path=fixture.json"
```

Use this when you want a stable local run with meaningful scores. The fixture keys must match the
`input` field values exactly. The fixture `path` can be relative to your current working directory or absolute.

Run a smoke test with the built-in default endpoint:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl
```

If you do not set `--endpoint-url`, the harness uses `mock://random`. That is useful for checking the
execution path end to end, but not for measuring model quality because the responses are random.

Run against a live HTTP endpoint with the generic adapter:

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

## Scoring Methodology

The default evaluator pair is `exact_match` plus `token_f1`.

- `exact_match` is the default production gate. It lowercases text, removes punctuation and articles, and then checks normalized equality. It is deterministic, cheap, and easy to explain, which makes it a good default for short policy or workflow answers.
- `token_f1` is the companion diagnostic score. It uses token overlap after the same normalization step, so near misses get partial credit even when strict exact match fails.

The optional evaluators are there for cases where pure lexical overlap is not enough:

- `llm_judge` is the most flexible option. It uses a second model with a short-answer correctness rubric, so it can treat equivalent paraphrases as correct and can distinguish between correct, incorrect, and ambiguous answers. The tradeoff is that it is the least deterministic option, adds another model call, and depends on the quality and stability of the judge model.
- `bertscore` is a semantic-similarity signal based on contextual embeddings. It is useful when wording varies more than exact-match or token-overlap metrics can tolerate, but it is heavier to run, depends on extra packages and model availability, and still produces a continuous score that needs interpretation or an explicit threshold.
- `meteor` sits between lexical and semantic matching. It can reward stemming and some synonymy better than raw token overlap, but it depends on NLTK resources and is less directly explainable to non-technical stakeholders than exact match.

The harness separates `selected_evaluators` from the `primary_evaluator`.

- Multiple evaluators can be recorded for diagnosis.
- One explicit primary evaluator decides whether a case passes.
- If the primary evaluator is continuous, such as `token_f1`, you must provide a threshold.

In practice, the intended operating model is:

- Use `exact_match` as the default production gate for tightly specified short answers.
- Keep `token_f1` alongside it to distinguish hard failures from near misses.
- Add `llm_judge` when paraphrase-heavy answers are common and you want a rubric-based correctness signal.
- Add `bertscore` when you want a semantic similarity score without using a second judge endpoint.
- Add `meteor` when you want a lighter lexical-semantic compromise and are comfortable with the NLTK dependency.

Example:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url https://example.internal/generate \
  --evaluators exact_match,token_f1 \
  --primary-evaluator token_f1 \
  --threshold token_f1=0.8
```

## Output

Every run prints a short terminal summary and writes a JSON report. The report path defaults to
`llm_eval_report.json`, or you can override it with `--report`.

The terminal summary includes:

- the primary evaluator
- pass rate and pass count
- endpoint failure count
- anomaly count
- failure reasons

The JSON report has this top-level shape:

```json
{
  "run": {},
  "summary": {},
  "cases": []
}
```

`summary` includes the assignment-critical outputs:

- `passes`
- `pass_rate`
- `endpoint_failures`
- `failures`
- `evaluator_summaries`
- `anomaly_count`
- `anomaly_summaries`

Each case entry includes the original input, expected answer, endpoint result, model response,
evaluator outputs, and any anomalies recorded for that case.

## Error Handling

### Malformed Input

The harness validates the JSONL file before running any cases. It fails fast with a clear CLI error if the input file:

- does not exist
- is empty
- contains blank lines
- contains invalid JSON
- contains non-object entries
- is missing `id`, `input`, or `expected`
- uses non-string or empty values for those fields
- repeats a case id

### Endpoint Failures

Endpoint failures do not abort the whole run. Instead, the harness:

- marks the affected case as failed
- records the failure reason in `summary.failures`
- increments `summary.endpoint_failures`
- records an `endpoint_error` anomaly for the case
- continues with the remaining cases

You can simulate that behavior locally:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url "mock://error?message=boom"
```

### Configuration and Evaluator Errors

Misconfiguration fails early with a clear error. Examples include:

- selecting `llm_judge` without `--judge-endpoint-url`
- selecting the Ollama adapter without `--endpoint-model`
- using a continuous primary evaluator without `--threshold`
- requesting optional evaluators without the required dependencies

Per-case evaluator runtime failures are captured in the report instead of crashing the run. For
example, a judge endpoint failure becomes an evaluator error entry and anomaly for that case.

## What I Would Add With More Time

These are the next improvements I would make beyond the lightweight harness required for this task:

- Parallel execution with rate limiting and clearer retry-policy controls, so larger test sets run faster without overwhelming a shared endpoint.
- Richer evaluator configuration, especially for judge prompts and thresholds, so teams can tune acceptance criteria per use case instead of hard-coding them in the CLI invocation.
- Run-to-run report comparisons for regression tracking, so the harness can show whether a model or prompt change improved or degraded results over time.
- More built-in adapters with stricter contract validation for specific serving stacks, so integrating real internal endpoints requires less custom code and produces clearer failures when the wire format drifts.

## Advanced Usage

### Optional Evaluators

`bertscore`, `meteor`, and `llm_judge` are optional advanced evaluators.

- `llm_judge` is useful when equivalent paraphrases are common and a rubric-following model can judge correctness better than lexical overlap.
- `bertscore` adds a semantic similarity signal without a second judge model, but it requires heavier dependencies and the selected model to be available in the runtime environment.
- `meteor` is a lighter lexical-semantic compromise that can reward stemming and synonymy better than pure token overlap.

Install optional dependencies only when needed. The quick setup commands are listed above in `Setup`; they are repeated here for convenience.

For BERTScore:

```bash
uv sync --extra bertscore
```

For METEOR:

```bash
uv sync --extra meteor
uv run python -m nltk.downloader wordnet omw-1.4
```

For the full optional stack:

```bash
uv sync --all-extras
uv run python -m nltk.downloader wordnet omw-1.4
```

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

This exercises every built-in evaluator in one run. It assumes you have already installed the full
optional stack above, downloaded the METEOR corpora, and have an endpoint/model that can serve both
the main generation call and the `llm_judge` rubric prompt.

Run `llm_judge` against a separate endpoint:

```bash
uv run llm-eval-harness run \
  --input test_cases.jsonl \
  --endpoint-url http://localhost:11434/api/generate \
  --endpoint-adapter ollama \
  --endpoint-model gemma4 \
  --evaluators exact_match,token_f1,llm_judge \
  --judge-endpoint-url http://localhost:11434/api/generate
```

If you omit `--judge-endpoint-adapter` or `--judge-endpoint-model`, the judge endpoint inherits the
main endpoint adapter and model settings.

### Endpoint Adapters

If you pass an `http(s)` endpoint URL without `--endpoint-adapter`, the harness uses the built-in
`generic` adapter.

`generic` adapter behavior:

- sends `POST` JSON to the endpoint with body `{"input": "<prompt>"}`
- accepts plain text responses
- accepts JSON string responses
- accepts JSON object responses with `output`, `response`, `text`, `content`, `result`, or common `choices` content fields
- treats a JSON object with an `error` field as an endpoint failure for that case

`ollama` adapter behavior:

- requires `--endpoint-model`
- sends `POST` JSON `{"model": "<model>", "prompt": "<prompt>", "stream": false}`
- expects a JSON object with a string `response` field

### Mock Endpoints

The harness includes built-in mock endpoints for local testing:

- `mock://random` returns random text and is the default when no endpoint URL is provided
- `mock://echo` returns the prompt unchanged
- `mock://fixed?text=...` returns one fixed response for every case
- `mock://error?message=...` raises a mock endpoint failure
- `mock://fixture?path=...` loads prompt-to-response mappings from a JSON object

`mock://fixture` also accepts an optional `default` query parameter to use when a prompt is not found.
Without `default`, an unmapped prompt becomes an endpoint failure for that case.

### Adding Another Built-In Adapter

Adapters are code-level extensions, not a runtime plugin system.

To add another built-in HTTP adapter:

1. Extend the supported adapter names and adapter validation in [src/llm_eval_harness/endpoint.py](src/llm_eval_harness/endpoint.py).
2. Implement the adapter's request payload and response parsing rules in the endpoint client.
3. Expose the adapter through the CLI in [src/llm_eval_harness/cli.py](src/llm_eval_harness/cli.py).
4. Add unit coverage for payload construction, response parsing, and CLI validation.
5. Update this README if the new adapter changes required flags or wire expectations.
