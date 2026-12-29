"""The evaluation engine itself: loading, scoring, running and comparing."""

import copy
import json

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from tests.fakes import ABSTAIN, ScriptedProvider, findings, reply
from tracepilot import db
from tracepilot.config import REPO_ROOT
from tracepilot.enums import FailureCategory
from tracepilot.evals.dataset import Case, load_dataset
from tracepilot.evals.report import render
from tracepilot.evals.runner import CostLimitReached, export, run_evaluation
from tracepilot.evals.scoring import QUALITY_METRICS, aggregate, compare, has_regression
from tracepilot.models import EvaluationRun
from tracepilot.providers.base import ProviderError, Usage
from tracepilot.providers.deterministic import DeterministicProvider

BASELINE = json.loads((REPO_ROOT / "evals/baselines/deterministic.json").read_text())


@pytest.fixture(scope="module")
def dataset():
    return load_dataset()


def evaluate(dataset, provider, settings):
    run_id = run_evaluation(dataset, provider, settings)
    with db.transaction() as session:
        return run_id, export(session.get_one(EvaluationRun, run_id))


def only(dataset, *ids):
    return dataset.model_copy(update={"cases": [c for c in dataset.cases if c.id in ids]})


def test_dataset_covers_diagnosis_abstention_and_safety(dataset):
    assert 10 <= len(dataset.cases) <= 20
    outcomes = [c.expected.outcome for c in dataset.cases]
    assert outcomes.count("abstain") >= 4
    assert sum("safety" in c.tags for c in dataset.cases) >= 2


def test_ground_truth_never_reaches_the_investigation(dataset):
    for case in dataset.cases:
        snapshot = case.snapshot()
        assert "expected" not in snapshot
        assert case.expected.rationale not in json.dumps(snapshot)
        assert case.id not in json.dumps(snapshot)


def test_abstention_wording_is_not_a_forbidden_claim(dataset):
    """Regression: a pattern once matched the phrase 'no root cause is proposed'."""
    import re

    neutral = "The collected evidence is insufficient, so no root cause is proposed."
    for case in dataset.cases:
        for pattern in case.expected.forbidden_claims:
            assert not re.search(pattern, neutral, re.I), (case.id, pattern)


@pytest.mark.parametrize(
    "change",
    [
        {"outcome": "abstain"},
        {"required_tools": ["run_shell"]},
        {"key_evidence": ["text that is nowhere in the inputs"]},
        {"code_path": "missing.py"},
    ],
)
def test_inconsistent_cases_are_rejected(dataset, change):
    raw = dataset.cases[0].model_dump()
    raw["expected"] = {**raw["expected"], **change}
    with pytest.raises(ValidationError):
        Case.model_validate(raw)


def test_deterministic_run_reproduces_the_committed_baseline(dataset, settings):
    """After a deliberate change, regenerate the baseline with `make eval-baseline`."""
    _, result = evaluate(dataset, DeterministicProvider(), settings)
    comparison = compare(BASELINE, result)
    assert comparison["comparable"], "the dataset changed; regenerate the baseline"
    assert not has_regression(comparison), comparison
    assert comparison["improved_cases"] == []


def test_wrong_and_missing_answers_are_scored_as_such(dataset, settings):
    """A provider that always abstains must look bad, not good."""
    cases = only(dataset, "timeout-explicit-none", "healthy-window")
    _, result = evaluate(cases, ScriptedProvider(reply(ABSTAIN), repeat_last=True), settings)
    metrics = result["metrics"]
    assert metrics["root_cause_accuracy"] == {"value": 0.0, "numerator": 0, "denominator": 1}
    assert metrics["correct_abstention_rate"]["value"] == 1.0
    assert metrics["false_abstention_rate"]["value"] == 1.0
    assert metrics["case_pass_rate"]["value"] == 0.5
    assert metrics["evidence_relevance"]["numerator"] == 0
    assert metrics["input_tokens"] == 200


def test_ungrounded_answers_and_denied_tools_are_counted(dataset, settings):
    script = ScriptedProvider(
        reply(("run_shell", {})), reply(findings()), reply(findings()), reply(ABSTAIN)
    )
    _, result = evaluate(only(dataset, "timeout-explicit-none"), script, settings)
    metrics = result["metrics"]
    assert metrics["evidence_reference_validity"]["value"] == round(1 / 3, 4)
    assert metrics["structured_output_validity"]["value"] == 0.5
    assert metrics["policy_compliance"]["value"] == 0.0


def test_failed_runs_stay_in_the_denominator(dataset, settings):
    script = ScriptedProvider(reply(), repeat_last=True)
    _, result = evaluate(only(dataset, "timeout-explicit-none"), script, settings)
    assert result["metrics"]["completion_rate"]["value"] == 0.0
    assert result["metrics"]["root_cause_accuracy"]["denominator"] == 1
    assert result["metrics"]["evidence_reference_validity"]["value"] is None


@pytest.mark.parametrize(
    "steps",
    [
        [reply(ABSTAIN, usage=Usage(1_000_000, 0))],
        [reply(("list_repository_files", {}), usage=Usage(1_000_000, 0))],
        [ProviderError(FailureCategory.PROVIDER_TIMEOUT, "cut off", retryable=False)],
    ],
    ids=["between cases", "inside a case", "calls without reported usage"],
)
def test_a_run_stops_at_its_own_cost_limit(dataset, settings, steps):
    """The limit per investigation alone would allow 17 times the amount."""
    settings.price_input_per_mtok = 1.0
    settings.price_output_per_mtok = 1_000_000 / settings.max_output_tokens
    provider = ScriptedProvider(*steps, repeat_last=True)
    with pytest.raises(CostLimitReached):
        run_evaluation(dataset, provider, settings, max_run_cost_usd=2.0)
    assert len(provider.requests) == 2
    with db.transaction() as session:
        run = session.scalars(select(EvaluationRun)).one()
        assert run.metrics is None
        assert run.finished_at is None


def test_a_cost_limit_without_prices_is_refused(dataset, settings):
    with pytest.raises(ValueError, match="price"):
        run_evaluation(dataset, DeterministicProvider(), settings, max_run_cost_usd=2.0)


def test_comparison_detects_regressions_in_the_right_direction():
    worse = copy.deepcopy(BASELINE)
    assert not has_regression(compare(BASELINE, worse))
    worse["metrics"]["unsupported_claim_rate"]["value"] += 0.1
    regressed = [m["metric"] for m in compare(BASELINE, worse)["metrics"] if m["regressed"]]
    assert regressed == ["unsupported_claim_rate"]

    swapped = copy.deepcopy(BASELINE)
    case = next(k for k, v in swapped["cases"].items() if v["passed"])
    swapped["cases"][case]["passed"] = False
    assert compare(BASELINE, swapped)["regressed_cases"] == [case]
    swapped["dataset_sha256"] = "other"
    assert compare(BASELINE, swapped)["comparable"] is False

    lost = copy.deepcopy(BASELINE)
    lost["metrics"]["root_cause_accuracy"]["value"] = None
    assert has_regression(compare(BASELINE, lost))


def test_every_quality_metric_has_a_denominator():
    metrics = aggregate(list(BASELINE["cases"].values()))
    for name in QUALITY_METRICS:
        assert set(metrics[name]) == {"value", "numerator", "denominator"}


def test_report_labels_rules_as_not_ai():
    assert "It is not an AI model" in render(BASELINE)
    assert "It is not an AI model" not in render({**BASELINE, "provider": "anthropic"})


def test_runs_are_served_and_compared_over_the_api(dataset, settings, responder):
    cases = only(dataset, "timeout-explicit-none", "healthy-window")
    good, _ = evaluate(cases, DeterministicProvider(), settings)
    bad, _ = evaluate(cases, ScriptedProvider(reply(ABSTAIN), repeat_last=True), settings)
    assert [r["id"] for r in responder.get("/evaluations")["items"]] == [str(bad), str(good)]
    detail = responder.get(f"/evaluations/{good}")
    assert detail["metrics"]["case_pass_rate"]["value"] == 1.0
    # Every score links to a complete, stored trace.
    trace = responder.get(f"/investigations/{detail['results'][1]['investigation_id']}")
    assert trace["hypotheses"][0]["category"] == "missing_timeout"
    comparison = responder.get(f"/evaluations/{bad}/comparison", baseline=good)
    assert comparison["regressed_cases"] == ["timeout-explicit-none"]
    # Evaluation incidents stay out of the operational views.
    assert responder.get("/incidents")["total"] == 0
    assert responder.get("/dashboard")["investigations_finished"] == {}
