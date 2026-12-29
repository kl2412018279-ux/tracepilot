# Product requirements

## Problem

During an incident, an engineer jumps between logs, metrics, traces and code to work out what
happened. Language models can help, but a fluent explanation that nobody can check costs more time
than it saves. TracePilot therefore treats the evidence, not the explanation, as the product.

## Users

| Role | Wants to | May |
| --- | --- | --- |
| Viewer | Follow an incident | Read everything in the project |
| Responder | Find the cause and prepare a fix | Also manage incidents, investigate, request patches, validations and reviews |
| Reviewer | Decide responsibly | Also approve or reject, but never their own request |

## Requirements

| # | Requirement | Status |
| --- | --- | --- |
| 1 | Report an incident by API or UI; repeated deliveries create one incident | Done |
| 2 | Investigate in the background and survive a worker crash | Done |
| 3 | Collect logs, metrics, traces, health and source with read-only tools | Done, for one demo application |
| 4 | Every claim quotes stored evidence; observation and inference are kept apart | Done |
| 5 | Abstain when the evidence is insufficient | Done |
| 6 | Show failures (provider, tools, budget, deadline) as such, with the evidence kept | Done |
| 7 | Propose a patch with a regression test; validate it in isolation or not at all | Done |
| 8 | A second person decides; everything is audited | Done |
| 9 | Measure quality on versioned cases, including against a baseline | Done; no AI baseline yet |
| 10 | Use a real AI provider | Ollama works in a small trial; Anthropic never run against the live API |
| 11 | Open a pull request for an approved patch | Not started |

## Not goals

Automatic merging, deploying or remediation. Multiple cooperating agents. Replacing a monitoring
system. Supporting arbitrary repositories and telemetry vendors; the demo proves the workflow on
one synthetic application.
