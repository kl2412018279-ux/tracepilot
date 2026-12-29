# TracePilot

**Investigate production failures with evidence, not guesswork.**

TracePilot investigates an incident with read-only tools and proposes a root cause only if it can
quote the logs, traces and code behind it. If the evidence is not enough, it says so. It can then
prepare a patch, test it in an isolated container, and hand it to a second person for a decision.

![An investigation with quoted evidence](docs/images/investigation.png)

> **Status:** a portfolio project that runs locally on synthetic data. The default provider follows
> fixed rules and **is not AI**. Free local models [through Ollama](docs/OLLAMA.md) work technically,
> but only a very small one was tried, on three cases, and it solved one. The Anthropic adapter has
> only been tested against simulated responses. See [project status](docs/PROJECT_STATUS.md).

## Quick start

Needs Docker with Compose. No account, key or cost.

```bash
cp .env.example .env
docker compose up --build --detach --wait
```

Open <http://localhost:3000>, continue as Dana, and trigger "Shipment bookings fail with 504". The
[demo walkthrough](docs/DEMO.md) takes about five minutes. If something fails, see
[troubleshooting](docs/TROUBLESHOOTING.md).

## What it does

- **Real failures, synthetic application.** The demo sends traffic to FreightFlow, a small fictional
  logistics API with planted defects, and investigates the telemetry this produces.
- **Checked claims.** Every quote and code location is compared with the stored evidence. Findings
  with a false reference are rejected. This proves that a quote is real, not that it is understood.
- **Code decides, not the prompt.** Permissions, project scope, budgets and deadlines are enforced
  outside the model. Text in logs and code is treated as untrusted.
- **Survives crashes.** State is stored after every step, and another worker can take over.
- **Separate facts.** Generated, applied, tested, passed, approved and deployed are shown one by one.
- **Measured.** 17 versioned cases run through the same engine and are compared with a baseline.

![A patch whose tests passed but which nobody has approved yet](docs/images/patch.png)

## Evaluation

The only results so far come from the **rule-based provider**. They check the workflow and say
nothing about AI quality:

| Metric | Result |
| --- | --- |
| Cases passed | 10 of 17 |
| Root cause found | 5 of 12 |
| Correctly abstained | 5 of 5 |
| Unsupported claims | 1 of 17 |

[Full report](evals/reports/deterministic.md) ·
[Method, definitions and limitations](docs/EVALUATION.md)

## How it is built

FastAPI, SQLAlchemy and PostgreSQL; Next.js and TypeScript. The job queue is a PostgreSQL table, and
the investigation loop is about 500 lines without an agent framework.
[Architecture](docs/ARCHITECTURE.md) · [Decisions](docs/DECISIONS.md) ·
[Security](docs/SECURITY.md) · [Tests](docs/TEST_STRATEGY.md) · [Roadmap](docs/ROADMAP.md) ·
[Critical review of this project](docs/AUDIT.md)

## Limitations

- Local use only: demo tokens are public, and there is no user management or rate limiting.
- One monitored application, configured in settings.
- Executing patches is off by default. Enabling it gives one worker the Docker socket, which is
  equivalent to root on the host.
- Nothing is pushed, merged or deployed. There is no GitHub integration.

## Development

Needs Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), Node 22, Docker and Make.

```bash
make setup && make sandbox
docker compose up --detach postgres
make check
```

`make help` lists all commands. Contributors and coding agents start with [CLAUDE.md](CLAUDE.md).

## Licence

[MIT](LICENSE)
