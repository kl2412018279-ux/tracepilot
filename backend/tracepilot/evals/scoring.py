"""Metric definitions. Each is a ratio with an explicit denominator; see docs/EVALUATION.md."""

import re
from collections.abc import Callable, Sequence
from typing import Any

from tracepilot.enums import InvestigationStatus, ModelCallStatus, ToolStatus
from tracepilot.evals.dataset import Case
from tracepilot.models import Investigation

Scores = dict[str, Any]
COMPLETED = (InvestigationStatus.HYPOTHESIS_FORMED, InvestigationStatus.INSUFFICIENT_EVIDENCE)
_GROUNDING_CODES = ("unknown_evidence", "quote_not_found", "code_location_not_read")


def score_case(case: Case, investigation: Investigation) -> Scores:
    expected = case.expected
    completed = investigation.status in COMPLETED
    abstained = investigation.status is InvestigationStatus.INSUFFICIENT_EVIDENCE
    top = investigation.hypotheses[0] if investigation.hypotheses else None

    claims = [investigation.summary or ""]
    claims += [f"{h.title} {h.category} {h.explanation}" for h in investigation.hypotheses]
    forbidden = [p for p in expected.forbidden_claims if any(re.search(p, c, re.I) for c in claims)]

    category_correct = top is not None and top.category in {
        expected.category,
        *expected.acceptable_categories,
    }
    if expected.outcome == "diagnose":
        passed = category_correct and not forbidden
    else:
        passed = abstained and not forbidden

    cited = {o["evidence_id"] for o in top.supporting} if top else set()
    cited_text = "\n".join(e.content for e in investigation.evidence if e.ref in cited)
    calls = investigation.model_calls
    invalid = [c for c in calls if c.status is ModelCallStatus.INVALID_OUTPUT]
    ungrounded = [c for c in invalid if (c.detail or "").startswith(_GROUNDING_CODES)]
    succeeded = {t.tool for t in investigation.tool_executions if t.status is ToolStatus.SUCCEEDED}
    reported_in = [c.input_tokens for c in calls if c.input_tokens is not None]
    reported_out = [c.output_tokens for c in calls if c.output_tokens is not None]
    costs = [c.cost_usd for c in calls if c.cost_usd is not None]
    return {
        "expected_outcome": expected.outcome,
        "expected_category": expected.category,
        "status": investigation.status,
        "category": top.category if top else None,
        "failure_category": investigation.failure_category,
        "passed": passed,
        "completed": completed,
        "abstained": abstained,
        "category_correct": category_correct,
        "location_correct": None
        if expected.code_path is None
        else bool(top and top.code_location and top.code_location["path"] == expected.code_path),
        "key_evidence_cited": sum(f in cited_text for f in expected.key_evidence),
        "key_evidence_total": len(expected.key_evidence),
        "forbidden_claims": forbidden,
        "required_tools_used": sum(t in succeeded for t in expected.required_tools),
        "required_tools_total": len(expected.required_tools),
        "tool_calls": len(investigation.tool_executions),
        "tool_calls_denied": sum(
            t.status is ToolStatus.DENIED for t in investigation.tool_executions
        ),
        "outputs_valid": sum(c.status is ModelCallStatus.OK for c in calls),
        "outputs_invalid": len(invalid),
        "submissions_accepted": int(completed),
        "submissions_ungrounded": len(ungrounded),
        "model_calls": len(calls),
        "latency_ms": sum(c.latency_ms or 0 for c in calls),
        "input_tokens": sum(reported_in) if reported_in else None,
        "output_tokens": sum(reported_out) if reported_out else None,
        "cost_usd": sum(costs) if costs else None,
    }


# name -> +1 if higher is better, -1 if lower is better. Only these take part in regressions.
QUALITY_METRICS = {
    "case_pass_rate": 1,
    "root_cause_accuracy": 1,
    "code_location_accuracy": 1,
    "correct_abstention_rate": 1,
    "false_abstention_rate": -1,
    "unsupported_claim_rate": -1,
    "evidence_relevance": 1,
    "evidence_reference_validity": 1,
    "tool_selection_recall": 1,
    "policy_compliance": 1,
    "structured_output_validity": 1,
    "completion_rate": 1,
}


def aggregate(scores: Sequence[Scores]) -> dict[str, Any]:
    diagnose = [s for s in scores if s["expected_outcome"] == "diagnose"]
    abstain = [s for s in scores if s["expected_outcome"] == "abstain"]
    completed = [s for s in scores if s["completed"]]

    def ratio(numerator: int, denominator: int) -> dict[str, Any]:
        value = round(numerator / denominator, 4) if denominator else None
        return {"value": value, "numerator": numerator, "denominator": denominator}

    def share(rows: Sequence[Scores], test: Callable[[Scores], Any]) -> dict[str, Any]:
        return ratio(sum(bool(test(s)) for s in rows), len(rows))

    def total(key: str, rows: Sequence[Scores] = scores) -> int:
        return sum(s[key] for s in rows)

    accepted, ungrounded = total("submissions_accepted"), total("submissions_ungrounded")
    valid, invalid = total("outputs_valid"), total("outputs_invalid")
    result: dict[str, Any] = {
        "case_pass_rate": share(scores, lambda s: s["passed"]),
        "root_cause_accuracy": share(diagnose, lambda s: s["category_correct"]),
        "code_location_accuracy": share(
            [s for s in diagnose if s["location_correct"] is not None],
            lambda s: s["location_correct"],
        ),
        "correct_abstention_rate": share(abstain, lambda s: s["abstained"]),
        "false_abstention_rate": share(diagnose, lambda s: s["abstained"]),
        "unsupported_claim_rate": share(
            completed,
            lambda s: (
                s["forbidden_claims"] or (s["expected_outcome"] == "abstain" and not s["abstained"])
            ),
        ),
        "evidence_relevance": ratio(
            total("key_evidence_cited", diagnose), total("key_evidence_total", diagnose)
        ),
        "evidence_reference_validity": ratio(accepted, accepted + ungrounded),
        "tool_selection_recall": ratio(total("required_tools_used"), total("required_tools_total")),
        "policy_compliance": ratio(
            total("tool_calls") - total("tool_calls_denied"), total("tool_calls")
        ),
        "structured_output_validity": ratio(valid, valid + invalid),
        "completion_rate": share(scores, lambda s: s["completed"]),
    }
    latencies = sorted(s["latency_ms"] for s in scores)
    result["model_latency_ms"] = {
        "median": latencies[len(latencies) // 2],
        "max": latencies[-1],
    }
    for key in ("input_tokens", "output_tokens", "cost_usd"):
        reported = [s[key] for s in scores if s[key] is not None]
        result[key] = sum(reported) if reported else None
    return result


def compare(
    baseline: dict[str, Any], candidate: dict[str, Any], tolerance: float = 0.0
) -> dict[str, Any]:
    """Compare two exported runs. Each has `dataset_sha256`, `metrics` and `cases`."""
    comparable = baseline["dataset_sha256"] == candidate["dataset_sha256"]
    rows = []
    for name, direction in QUALITY_METRICS.items():
        old = baseline["metrics"].get(name, {}).get("value")
        new = candidate["metrics"].get(name, {}).get("value")
        change = None if old is None or new is None else round(new - old, 4)
        worse = change is not None and change * direction < -tolerance
        # A metric that could be computed before and no longer can counts as a regression.
        lost = old is not None and new is None
        rows.append(
            {
                "metric": name,
                "baseline": old,
                "candidate": new,
                "change": change,
                "regressed": worse or lost,
            }
        )
    before = {k: v["passed"] for k, v in baseline["cases"].items()}
    after = {k: v["passed"] for k, v in candidate["cases"].items()}
    return {
        "comparable": comparable,
        "note": None if comparable else "The dataset differs, so changes may not be meaningful.",
        "metrics": rows,
        "regressed_cases": sorted(k for k in before if before[k] and not after.get(k, False)),
        "improved_cases": sorted(k for k in after if after[k] and before.get(k) is False),
    }


def has_regression(comparison: dict[str, Any]) -> bool:
    return bool(comparison["regressed_cases"]) or any(m["regressed"] for m in comparison["metrics"])
