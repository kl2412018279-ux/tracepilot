# Project status

Last verified: 2026-12-29, on Linux with Docker. Update this file with every change of substance.

## State

Milestones 1 to 5 of the [roadmap](ROADMAP.md) are done. Next: a first measured AI baseline, which
needs an API key and a budget.

## Verified results

| Check | Command | Result |
| --- | --- | --- |
| Backend tests, including the real sandbox | `make test-backend` | 162 passed, 0 skipped |
| Demo application tests | `make test-demo` | 6 passed |
| Frontend unit tests | `make test-frontend` | 4 passed |
| Lint, format and types | `make lint` | No findings |
| Migration up, down, up, and drift against the models | `alembic upgrade`, `check`, `downgrade` | No difference |
| Quick start from a fresh clone | `make up` | All services healthy |
| Browser journeys, review-only | `make e2e` | 6 passed, 1 skipped (sandbox mode) |
| Browser journey, sandbox | `make up-validation`, then `--grep sandbox:` | 1 passed |
| Rule-based evaluation against its baseline | `make eval-check` | 10/17 cases, no regression |
| Known vulnerabilities | `pip-audit`, `npm audit` | None reported |
| CI on GitHub | [first run](https://github.com/kl2412018279-ux/tracepilot/actions/runs/52455683518) of all three jobs | Passed |

The images were built behind a corporate-style proxy, using copies of the public base images that
additionally trust its certificate. The Dockerfiles themselves were not changed for this.

## Partial or unverified

- The Anthropic adapter has never called the live API. No AI quality, cost or latency is known.
- Not tested: load, macOS, Windows, browsers other than Chromium.

## Known limitations

See [SECURITY.md](SECURITY.md#known-gaps) for security, [EVALUATION.md](EVALUATION.md) for the
benchmark, and [AUDIT.md](AUDIT.md) for ranked open findings. The most important ones:

- A passed validation can in principle be faked by the code under test.
- Validation needs a worker with the Docker socket, which is equivalent to root on the host.
- Without a running validator, a requested validation stays queued.
- One monitored application; no token expiry, user management or rate limits.
