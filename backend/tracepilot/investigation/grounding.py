"""Checks that a model's claims refer to evidence that exists and says what is quoted.

This proves that a quote is real. It cannot prove that the interpretation of it is right.
"""

import json
import re
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass

from tracepilot.investigation.contracts import Findings, Observation
from tracepilot.models import Evidence


@dataclass(frozen=True)
class Violation:
    code: str
    detail: str


def _normalize(text: str) -> str:
    # Drop the line-number gutter of source evidence so that multi-line quotes can match.
    without_gutter = re.sub(r"(?m)^\s*\d+ \| ?", "", text)
    return " ".join(without_gutter.split())


def quote_in(quote: str, content: str) -> bool:
    haystack = _normalize(content)
    candidates = [quote]
    with suppress(ValueError):
        # Evidence reaches the model inside JSON, so it may copy the escaped form.
        candidates.append(json.loads(f'"{quote}"'))
    return any(len(q) >= 8 and q in haystack for q in map(_normalize, candidates))


def check_grounding(findings: Findings, evidence: Iterable[Evidence]) -> list[Violation]:
    by_ref: Mapping[str, Evidence] = {e.ref: e for e in evidence}
    violations: list[Violation] = []

    def check(observation: Observation) -> None:
        item = by_ref.get(observation.evidence_id)
        if item is None:
            violations.append(Violation("unknown_evidence", f"{observation.evidence_id} not found"))
        elif not quote_in(observation.quote, item.content):
            violations.append(
                Violation(
                    "quote_not_found",
                    f"quote is not present in {item.ref}: {observation.quote[:80]!r}",
                )
            )

    for hypothesis in findings.hypotheses:
        for observation in (*hypothesis.supporting, *hypothesis.contradicting):
            check(observation)
        location = hypothesis.code_location
        if location is None:
            continue
        item = by_ref.get(location.evidence_id)
        if item is None:
            violations.append(Violation("unknown_evidence", f"{location.evidence_id} not found"))
        elif (
            item.locator.get("path") != location.path
            or not item.locator["start_line"]
            <= location.start_line
            <= location.end_line
            <= item.locator["end_line"]
        ):
            violations.append(
                Violation(
                    "code_location_not_read",
                    f"{location.path}:{location.start_line}-{location.end_line} is not covered by"
                    f" {item.ref}",
                )
            )
    return violations
