# Roadmap

| Milestone | State |
| --- | --- |
| 1. Vertical slice: incident to evidence-backed hypothesis | Done |
| 2. Provider interface, Anthropic adapter, budgets, recovery | Done; live API not yet used |
| 3. Patch proposal, sandbox validation, approval | Done |
| 4. Evaluation framework | Done; only the rule-based provider has results |
| 5. Audit and hardening | Done, see [the audit](AUDIT.md) |
| **6. First measured AI baseline** | **Prepared; needs a computer that can run a capable model, or a budget** |
| 7. GitHub: draft pull request for an approved patch | Planned |
| 8. A second monitored application | Planned |

## Next: first measured AI baseline

The free way is a local model through [Ollama](OLLAMA.md); the adapter works, but the 1.7B model tried so
far is too weak and slow. The paid way is an API, which needs a key and a spending limit from the
project owner.

1. Configure the provider. For a paid one, also set both prices and choose `--max-run-cost-usd`.
2. Run two or three cases (`--case`) and fix whatever the provider rejects.
3. Run the full dataset several times, because results vary between runs, and commit the reports.
4. Compare with the rule-based baseline and look into every unsupported claim.

## Later

- GitHub: an installation token limited to one repository, draft pull requests only, a separate
  confirmation, and its own state machine.
- A second application, with telemetry sources configured per project instead of in settings.
- Token expiry and rotation, rate limiting, OpenTelemetry traces, retention rules for evidence.
