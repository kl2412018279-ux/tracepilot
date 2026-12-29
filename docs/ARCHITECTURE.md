# Architecture

One Python code base runs as an API and as workers, with PostgreSQL as the only stateful service
([ADR 0001](adr/0001-modular-monolith.md)).

```mermaid
flowchart LR
  browser[Browser] -->|session cookie| web[Next.js server]
  web -->|bearer token| api[FastAPI]
  api --> db[(PostgreSQL:<br/>state, evidence, jobs, audit)]
  worker[Worker] --> db
  worker -->|rules, Ollama or Anthropic| provider[Model provider]
  worker -->|read-only tools| demo[FreightFlow telemetry and source]
  validator[Validator, opt-in] --> db
  validator --> sandbox[Disposable containers<br/>without network]
```

## Modules (`backend/tracepilot`)

| Module | Responsibility |
| --- | --- |
| `api` | HTTP, authentication, response shapes. No business rules |
| `services` | Incidents, membership checks, audit log |
| `jobs` | Queue in PostgreSQL and the worker process |
| `investigation` | The loop, findings contract, grounding check, lifecycle |
| `tools` | What a model can request, and where the data comes from |
| `providers` | Vendor-neutral interface, Anthropic and Ollama adapters, rule-based provider, retries and budgets |
| `patching` | Patch contract and policy, sandbox, validation, approval |
| `evals` | Dataset, runner, scoring, reports |
| `demo` | Synthetic users and scenarios |

## An investigation

1. The API stores the investigation and its job in one transaction.
2. A worker claims the job. A lease with a new token per claim keeps an old worker from writing
   after another one took over ([ADR 0002](adr/0002-postgres-job-queue.md)).
3. Each turn, the engine builds the complete model context from the database and sends one request.
   No transaction stays open while a model or tool runs.
4. The reply is either tool calls or findings. Code checks each call against the granted
   permissions, the argument schema, the project's services, repetition and the budget. Results are
   redacted, truncated and stored as evidence `E1`, `E2` and so on.
5. Findings are accepted only if they match the schema, every quote occurs in the evidence it
   names, and every code location was actually read. Otherwise the model gets the list of problems
   and another try, up to a limit.

Because the context is rebuilt from stored state, a worker that takes over continues after the last
completed step.

## State machines

`states.py` lists every allowed transition; anything else is an error.

```mermaid
stateDiagram-v2
  [*] --> received
  received --> collecting_evidence
  collecting_evidence --> analyzing
  analyzing --> collecting_evidence
  analyzing --> hypothesis_formed
  analyzing --> insufficient_evidence
  hypothesis_formed --> [*]
  insufficient_evidence --> [*]
```

`failed`, `timed_out` and `cancelled` can be reached from each active state.

- Patch: `queued → generating → proposed | declined | generation_failed`, then
  `proposed → awaiting_review → approved | rejected`
- Validation: `queued → running → passed | failed | error`
- Incident: `open`, `acknowledged`, `resolved`; changed by people only

These are separate on purpose: a finished investigation says nothing about a patch, and a passed
validation says nothing about an approval.

## A patch

The model names exact snippets to replace and writes one new test file. `patching/build.py` applies
this in memory, enforces the policy (only files read as evidence, no existing tests, at most 60
changed lines) and computes the diff, so the reviewed diff is exactly what gets tested. Validation
runs the new test without the fix (it must fail with the predicted message), with the fix (it must
pass), and then the whole suite. An approval is bound to the SHA-256 of the content.

## API

Interactive documentation: <http://localhost:8000/docs>. The committed schema is
`frontend/openapi.json`; the frontend's types are generated from it and CI fails on drift.
Errors have the form `{"error": {"code", "message", "correlation_id"}}`.

## Observability

JSON logs with a correlation ID that follows a request into its background job; `/health`, `/ready`
and Prometheus metrics at `/metrics`. Every provider attempt and tool call is stored and shown in
the UI. There is no OpenTelemetry export.
