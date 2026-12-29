# 0010: Ollama for free models

**Status:** accepted

**Context.** Measuring an AI model should not require spending money.

**Decision.** A second AI provider talks to Ollama's native `/api/chat`. It is not billed, so configured
prices never apply to it and no cost limit is needed. A context that does not fit is an error instead
of being shortened, because missing evidence would falsify a result. Evaluations record a digest of the
model weights.

**Alternatives.** Ollama's OpenAI-compatible endpoint would cover more servers, but it cannot set the
context size per request. Free tiers of hosted services need an account, change their terms, and may
use the data for training.

**Consequences.** Anyone with a capable computer can run an AI provider. Small models are slow and weak,
so their results do not stand for what larger models can do. Ollama only constrains tool calls through
the model's template, so malformed replies are more likely than with a strict schema.
