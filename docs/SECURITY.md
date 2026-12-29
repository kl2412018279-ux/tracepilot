# Security

TracePilot is a local demo. It has not been reviewed by a third party and must not be exposed to a
network as it is.

## Assets and trust

Trusted: operators, the database, TracePilot's code. **Not trusted**: incident text, logs, traces,
source code, model output, generated patches. The model is treated like an anonymous user who can
only submit forms.

## Threats and controls

| Threat | Control | What remains |
| --- | --- | --- |
| Instructions hidden in logs or code | The model has seven read-only tools; permissions, scope and budgets are checked in code; data is sent as escaped JSON | A model can still be misled into a wrong diagnosis. The evidence view flags instruction-like text, but patterns can be evaded |
| Invented evidence | Quotes and references are checked against stored evidence | A real quote can be interpreted wrongly. People have to judge that |
| Secrets sent to a provider or shown | Pattern-based redaction of evidence and incident text; files with detected secrets are not patched | Unknown formats pass. **Do not connect systems with real secrets** |
| Reading files outside the repository | Only listed source files can be read; no symlinks or hidden files | None known |
| Harmful generated code | Never executed by default. If enabled: containers without network, capabilities, mounts, credentials or a writable root, with limits on time, memory, processes and disk | Containers share the host's kernel |
| Code under test forges its result | Unexpected output counts as an error, and a person still reviews | The test runs in the same container as pytest and could fake a pass. A passed validation is evidence, not proof |
| Approving one's own request | Refused by code and by a database constraint; approval is bound to the content's hash | Two cooperating people can approve anything |
| Access to other projects | Every resource is loaded through membership; others get 404 | — |
| Cross-site requests, stolen tokens | Token in an HttpOnly, SameSite=Strict cookie that scripts cannot read; Origin check on writes | Tokens do not expire. There is no Content-Security-Policy |
| Runaway cost | Limits on calls, tokens, tools, time and cost, checked before each call | One call can overshoot a limit. Calls that time out report no usage and are not counted |

## The validator holds the Docker socket

`make up-validation` starts a separate worker with access to `/var/run/docker.sock`. This access is
**equivalent to root on the host**. The worker executes no generated code itself, gets no provider
credentials, and handles nothing but validation jobs. A bug in it would still be serious. Enable it
only on a machine where you accept that; use a dedicated virtual machine otherwise. See
[ADR 0006](adr/0006-sandboxed-validation.md).

## Known gaps

- Demo tokens are public. Compose binds every port to 127.0.0.1 for this reason.
- No rate limiting, request size limit, token expiry or user management.
- `/metrics` and FreightFlow's `/internal/*` endpoints need no authentication.
- The API container also receives the provider key, although it only checks that one is set.
- The audit log is append-only by convention, not enforced by database permissions.
- GitHub Actions and base images are pinned by tag, not by digest.

## Reporting

Please open an issue without exploit details and ask for a private contact.
