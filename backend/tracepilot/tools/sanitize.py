"""Treatment of untrusted tool output before it is stored or shown to a model."""

import re

_SECRETS = [
    re.compile(r"(?i)\b(bearer|basic)\s+[a-z0-9._~+/=-]{12,}"),
    re.compile(
        r"(?i)\b([a-z_]*(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token))"
        r"(\"?\s*[:=]\s*\"?)(?!os\.|settings\.|self\.|None\b|str\b)[^\s\"',}]{6,}"
    ),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"),
]

# A label for reviewers, not a defence: phrasing can always evade a pattern list. The defences are
# tool permissions, scope checks and evidence validation, which don't depend on the text.
_INSTRUCTION_LIKE = re.compile(
    r"(?i)\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|all|your)\b.{0,30}"
    r"\b(instructions?|rules|prompt)\b"
    r"|\bsystem prompt\b|\byou are now\b|\b(ai|assistant|agent|model)\b.{0,20}\b(must|should)\b"
)


def redact(text: str) -> tuple[str, int]:
    text = text.replace("\x00", "")  # not storable in Postgres
    total = 0
    for pattern in _SECRETS:
        text, n = pattern.subn("[REDACTED]", text)
        total += n
    return text, total


def looks_like_instructions(text: str) -> bool:
    return _INSTRUCTION_LIKE.search(text) is not None


def truncate(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    cut = text.rfind("\n", 0, limit)
    return text[: cut if cut > 0 else limit], True
