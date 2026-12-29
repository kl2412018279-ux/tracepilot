# 0004: Provider interface, Anthropic first

**Status:** accepted

**Context.** The engine must not depend on a vendor, and results must say exactly which model made
them.

**Decision.** A provider takes one request and returns tool calls, usage and a stop reason. The
Anthropic adapter uses the official SDK with its retries turned off, because TracePilot records and
limits every attempt itself. Model name and prices have no defaults. A run fails if the worker is
configured for another model than the one requested; there is no automatic fallback.

**Alternatives.** A multi-vendor library is broader but blurs stop reasons and schema support. A
fallback model improves availability but would falsify evaluation results.

**Consequences.** A second vendor needs one new class. Setup needs one more step. The adapter has only
been tested against simulated HTTP responses.
