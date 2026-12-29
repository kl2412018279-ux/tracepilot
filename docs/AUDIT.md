# Critical review

2026-12-29. Written by the AI coding agent that also wrote the code, in the role of a sceptical
principal engineer. That is a self-review: useful for finding defects, no substitute for an
independent one. Method: reading the code behind each claim, writing a failing test for each suspected
defect, and running everything again.

## 1. Critical findings

None open. None found.

## 2. High findings

| Finding | State |
| --- | --- |
| Incident titles and descriptions went to the provider without redaction, although secrets in evidence were removed | **Fixed.** `test_secrets_in_the_incident_report_are_not_sent` |
| If the configured model changed between request and execution, the worker called the new model while the investigation showed the old one | **Fixed.** The run fails instead. `test_a_run_never_uses_another_model_than_the_recorded_one` |
| An empty API key in `.env` counted as configured | **Fixed.** `test_empty_credentials_do_not_count_as_configured` |
| No AI model had ever run in this system. "AI-powered" was a design, not an observation | **Partly closed** after the review: a very small local model ran three cases and solved one. A baseline is still missing. Stated at the top of the README |

## 3. Medium findings

| Finding | State |
| --- | --- |
| The patch page showed an outdated audit trail after validation | **Fixed.** Checked in the browser test |
| Code under test shares a container with pytest and could fake a pass | Open, documented. A fix needs a separate process that observes the behaviour from outside |
| The validator's Docker socket is equivalent to root on the host | Open, documented, off by default |
| A validation waits for ever if the server allows it but no validator runs, and this blocks the review | Open, in troubleshooting |
| The cost limit applied per investigation, so an evaluation of 17 cases could cost 17 times as much | **Fixed** after the review. `test_a_run_stops_at_its_own_cost_limit` |
| Limits are checked before a call, so one call can overshoot; calls that time out report no usage | Open, documented |
| Cases, rules and prompts have the same author, and there are only 17 cases | Open, documented |
| Tokens never expire, and there is no Content-Security-Policy or rate limit | Open; acceptable only for local use |

## 4. Low findings

- The limit of active investigations per project can be exceeded by simultaneous requests for
  different incidents.
- `expected_failure` is matched as a substring, so a vague text accepts an unrelated failure.
- The telemetry sources are fixed in settings and not tied to a project.
- The API container receives the provider key although it only needs to know that it exists.
- The confidence of the rule-based provider is a constant.
- Images and actions are pinned by tag, not by digest.
- The audit log can be changed by anyone with database access.

## 5. Verified features

Run on the date above; details in [PROJECT_STATUS.md](PROJECT_STATUS.md).

- Incident to hypothesis through real services, database and worker, by API and by browser
- Abstention, and visible failure for provider, tool, budget and deadline problems
- Rejection of invented quotes, references and code locations
- Denial and audit of forbidden tools; injected instructions gain no capability
- Crash recovery and fencing of a worker that lost its lease
- Patch policy, and the real timeout fix failing before and passing after, in the real sandbox
- Sandbox limits against hostile code; review-only as the default
- Second-person approval, bound to content, in code and in the database
- Evaluation runs, reports and regression detection
- Quick start from a fresh clone
- The CI workflow [on GitHub](https://github.com/kl2412018279-ux/tracepilot/actions/runs/52455683518)

## 6. Partially implemented

- **Anthropic provider:** complete in code, tested only against simulated HTTP.
- **Ollama provider:** ran against a real server with one very small model, on three cases.
- **Observability:** logs, correlation IDs, metrics and stored traces, but no OpenTelemetry.
- **Investigating any system:** the interface exists, but only FreightFlow is connected.
- **Accessibility:** semantic HTML and keyboard use were considered, not audited.

## 7. Unverified

- Everything about the live Anthropic API: schema acceptance, quality, cost, latency
- Behaviour under load, on Windows or macOS, or in browsers other than Chromium
- Whether TracePilot saves an engineer any time

## 8. Claims that must not appear in the README

- "AI finds the root cause in X % of incidents", or any quality figure for AI
- "Production-ready", "secure", "enterprise-grade", "used by"
- "Prevents hallucinations". It rejects invented quotes, not wrong conclusions
- "Safely executes untrusted code" without the limits named in [SECURITY.md](SECURITY.md)
- "Automatically fixes incidents"
- Rule-based results without the note that they are not AI

## 9. Smallest changes before a public release

1. Choose a licence. **Done:** MIT.
2. Let CI run once on GitHub and fix what differs. **Done:** it passed without changes.
3. Get a private contact for security reports, or enable private vulnerability reporting. **Open.**

A first measured AI baseline is not required for a release as long as the README keeps saying that
there is none. It is required before calling the project "AI-powered" without qualification.
