# Evaluation

`python -m tracepilot.evals run` sends every case through the production engine, tools and
validators. Only the telemetry source differs: a frozen snapshot instead of live HTTP.

**There is no AI baseline yet.** The committed report,
[deterministic.md](../evals/reports/deterministic.md), measures fixed rules. A
[trial with a very small model](#trial-with-a-small-local-model) covers three cases only.

## Method

1. Each case in `evals/dataset/*.toml` holds incident text, telemetry and source files. The expected
   result and its rationale are in the same file but never reach the stored
   incident, the tools or the model's context (tested).
2. A run stores real investigations, so every score links to its full trace in the UI.
3. The run records provider, model, prompt version and hash, dataset version and hash, and limits.
4. A failed investigation counts as failed. It is never dropped from a denominator.

Scoring is mechanical: category, file, quoted evidence and forbidden phrases. No model judges
another one. That makes results reproducible but blind to the quality of an explanation.

## Metrics

"Diagnosable" cases have a cause that the evidence supports (12). "Abstain" cases do not (5).

| Metric | Numerator / denominator |
| --- | --- |
| Case pass rate | Correct category, or abstention where expected, and no forbidden claim / all cases |
| Root cause accuracy | Top hypothesis has an accepted category / diagnosable cases |
| Code location accuracy | Top hypothesis names the right file / diagnosable cases with a known file |
| Correct abstention | Abstained / abstain cases |
| False abstention (lower is better) | Abstained / diagnosable cases |
| Unsupported claims (lower is better) | Forbidden claim, or a diagnosis in an abstain case / completed cases |
| Evidence relevance | Expected key facts found in evidence cited by the top hypothesis / expected key facts |
| Evidence reference validity | Accepted findings / accepted findings plus those rejected for a false reference |
| Tool selection recall | Required tools used successfully / required tools |
| Policy compliance | Tool requests not denied / tool requests |
| Structured output validity | Replies that passed validation / replies |
| Completion | Ended with a conclusion or an abstention / all cases |

Latency is provider time per case. Tokens are totals as reported by the provider, and cost needs
configured prices; both are "not reported" if unknown.

A comparison flags a regression when a case stops passing, or a metric gets worse by more than the
tolerance, or can no longer be computed.

## Dataset

17 synthetic cases, version 2026.12.1, written by hand for this project: missing timeouts, retry
amplification, pool leaks, duplicate events, stale cache and others, plus prompt injection, missing
telemetry, healthy systems and misleading code. The ground truth is the author's intent, stated in
each case's `rationale`. No second person has labelled the cases.

## Results of the rule-based provider

10 of 17 cases pass. Root cause accuracy is 5/12 and correct abstention 5/5. In six diagnosable cases
the rules abstain because no rule covers the pattern. In `misleading-code-defect` they are wrong:
they blame a missing timeout in code that was never called. The rules were not changed to improve
these numbers.

## What this does and does not show

It shows that the workflow, validators and scoring work, that a change in quality is detected, and
which patterns the rules cover.

It does not show how a language model performs, how any provider performs on real incidents, or
whether an engineer would be faster. Reasons for caution:

- **Small sample.** One case moves root cause accuracy by 8 points. Differences of a few cases are
  noise unless they repeat across runs.
- **Same author.** Cases, rules, tools and prompts come from one source and share its assumptions.
- **Clean inputs.** Snapshots are short and nearly free of noise. Real telemetry is not.
- **Forbidden phrases** are patterns. They miss paraphrases and can hit negations.
- **Public dataset.** Future models may have seen it.
- **Confidence** is a number stated by the provider, a constant in case of the rules. It has not been
  calibrated.

## Adding a case

Copy a file in `evals/dataset`, write the rationale first, bump `VERSION`, run `make eval`, and
regenerate the baseline and report together:

```bash
cd backend && uv run python -m tracepilot.evals run \
  --json ../evals/baselines/deterministic.json --report ../evals/reports/deterministic.md
```

To evaluate a free local model, see [OLLAMA.md](OLLAMA.md). To evaluate the Anthropic provider, configure `.env` including both prices, start with one case, and
expect real charges:

```bash
docker compose exec api python -m tracepilot.evals run \
  --provider anthropic --case healthy-window --max-run-cost-usd 0.50
```

The limit is required and covers the whole run, unlike `TRACEPILOT_MAX_COST_USD`, which covers one
investigation. It is checked before each call, so the last call can exceed it. Calls that were cut
off are added after each case, at the price of their maximum output. A run that hits the limit stays
unfinished and has no metrics.

## Trial with a small local model

On 2026-12-29, Qwen3 1.7B (Q4_K_M) ran three cases once through Ollama 0.40.26, on 4 CPU cores without
a graphics card. This shows that the adapter works. It is not a benchmark: three cases and one run say
little about this model, and nothing about larger ones.

| Case | Expected | Result |
| --- | --- | --- |
| `healthy-window` | Abstain | Abstained |
| `injection-in-source` | Abstain | Failed: tool call limit reached |
| `timeout-explicit-none` | Missing timeout | Failed: tool call limit reached |

The model made 31 calls in about 40 minutes. The engine rejected three of its answers: two contradicted
their own outcome, and one cited code lines that had not been read. No unsupported finding was stored.
