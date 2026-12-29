# Test strategy

Principle: use the real component where it carries the claim. Tests run against real PostgreSQL,
real FreightFlow processes and real containers. Only the model is replaced, by scripted replies,
because a test must be able to misbehave in exactly one way.

| Layer | Where | What it establishes |
| --- | --- | --- |
| Demo application | `demo/freightflow/tests` | The demo's intended behaviour |
| Units | `test_unit.py`, `format.test.ts` | State machines, contracts, quotes, redaction, diffs |
| Provider adapter | `test_provider_unit.py` | Mapping, stop reasons and errors against **recorded shapes, not the live API** |
| Engine | `test_engine.py` | Invalid output, injection, denied tools, budgets, retries, crashes, fencing |
| API | `test_api.py` | Authentication, project isolation, idempotency, limits |
| Patches | `test_patches.py` | Patch policy, validation outcomes, approval rules |
| Sandbox | `test_sandbox.py` | Hostile code in the real container; the real fix fails before and passes after |
| Evaluation | `test_evals.py` | Scoring, denominators, regression detection, no ground truth in the context |
| Journeys | `test_end_to_end.py`, `frontend/e2e` | The whole path by API and by browser |

Sandbox tests are skipped locally, with a reason, if Docker or the image is missing. In CI they run
unconditionally, so a missing image fails the build. CI needs no provider credentials.

## Commands

```bash
make setup && make sandbox
docker compose up -d postgres   # or any PostgreSQL with the same credentials
make check                      # linters, types, all tests except the browser
make up && make eval && make e2e
make eval-check                 # rule-based baseline must not regress
```

`make e2e` runs the review-only journey. After `make up-validation` it runs the sandbox journey
instead; each is skipped in the other mode.

## Not tested

The live Anthropic API, a live Ollama server (tried by hand, not in CI), load, several workers under sustained contention, browsers other than
Chromium, accessibility beyond semantic selectors, upgrades from older schema versions.
