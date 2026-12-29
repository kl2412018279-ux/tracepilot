"""Patch proposal, validation and approval. Statuses must never imply each other."""

import pytest
from sqlalchemy import func, select, update

from tests.fakes import READ_PAYMENTS, FakeSandbox, ScriptedProvider, findings, reply, result
from tests.test_end_to_end import investigate, live  # noqa: F401
from tracepilot import db
from tracepilot.enums import JobKind, PatchStatus
from tracepilot.jobs import queue
from tracepilot.models import ApprovalRequest, AuditEvent, Job, PatchProposal
from tracepilot.patching.sandbox import SandboxError

MESSAGE = "outbound call was not bounded by a timeout"
GOOD = (result("failed", MESSAGE), result("passed"), result("passed"))


@pytest.fixture
def diagnosed(responder, run_jobs):
    """An investigation with a hypothesis, made without the live demo services."""
    from tests.conftest import incident_body

    incident = responder.post("/incidents", incident_body(), status=201)
    row = responder.post(f"/incidents/{incident['id']}/investigations", {}, status=202)
    config = ("read_source_file", {**READ_PAYMENTS[1], "path": "freightflow/config.py"})
    run_jobs(provider=ScriptedProvider(reply(READ_PAYMENTS, config), reply(findings())))
    return row["id"]


@pytest.fixture
def patch(responder, run_jobs, diagnosed):
    created = responder.post(f"/investigations/{diagnosed}/patches", status=202)
    assert created["status"] == "queued"
    assert created["facts"]["generated"] is False
    run_jobs()
    proposed = responder.get(f"/patches/{created['id']}")
    assert proposed["status"] == "proposed", proposed["failure_detail"]
    return proposed


@pytest.fixture
def validated(responder, run_jobs, settings, patch):
    """Validate with prepared sandbox results and return the patch."""
    settings.validation_mode = "docker"

    def run(*results):
        responder.post(f"/patches/{patch['id']}/validations", status=202)
        sandbox = FakeSandbox(*results)
        run_jobs(sandbox=sandbox)
        return responder.get(f"/patches/{patch['id']}"), sandbox

    return run


def request_approval(api, patch, status=201):
    return api.post(f"/patches/{patch['id']}/approval-requests", status=status)


def decide(api, approval, decision, status=200, **body):
    return api.post(f"/approvals/{approval['id']}/decision", {"decision": decision, **body}, status)


# --- Generation ---


def test_generated_patch_is_only_generated(patch):
    assert patch["facts"] == {
        "generated": True,
        "applied_in_sandbox": False,
        "tests_executed": False,
        "tests_passed": False,
        "human_approved": False,
        "external_action_completed": False,
    }
    source, test = patch["files"]
    assert source["role"] == "source"
    assert "-                timeout=None," in source["diff"]
    assert "+                timeout=self._settings.gateway_timeout_seconds," in source["diff"]
    assert test["role"] == "regression_test"
    assert test["diff"].startswith("--- /dev/null")
    assert patch["limitations"]


def test_patch_needs_a_hypothesis(live, responder, run_jobs):  # noqa: F811
    trace = investigate(responder, run_jobs, "unexplained-slowness")
    responder.post(f"/investigations/{trace['id']}/patches", status=409)


def test_provider_can_decline(live, responder, run_jobs):  # noqa: F811
    trace = investigate(responder, run_jobs, "duplicate-settlement")
    patch = responder.post(f"/investigations/{trace['id']}/patches", status=202)
    run_jobs()
    patch = responder.get(f"/patches/{patch['id']}")
    assert patch["status"] == "declined"
    assert patch["facts"]["generated"] is False
    request_approval(responder, patch, status=409)


def draft(**changes):
    return {
        "summary": "Bound the call.",
        "rationale": "It was unbounded.",
        "edits": [
            {"path": "freightflow/payments.py", "search": "timeout=None", "replace": "timeout=1.0"}
        ],
        "regression_test": {
            "path": "tests/regression/test_x.py",
            "content": "def test_x():\n    assert True\n",
            "expected_failure": "something fails",
        },
        "limitations": [],
        **changes,
    }


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"edits": [{"path": "freightflow/app.py", "search": "a", "replace": "b"}]}, "not read"),
        (
            {"edits": [{"path": "freightflow/payments.py", "search": "nope", "replace": "b"}]},
            "exactly once",
        ),
        (
            {"edits": [{"path": "freightflow/payments.py", "search": "=None", "replace": "=None"}]},
            "not change anything",
        ),
        (
            {
                "edits": [
                    {
                        "path": "freightflow/payments.py",
                        "search": "timeout=None",
                        "replace": "timeout=(",
                    }
                ]
            },
            "not valid Python",
        ),
        (
            {
                "edits": [
                    {
                        "path": "freightflow/payments.py",
                        "search": "timeout=None",
                        "replace": "timeout=None" + "\n" * 80,
                    }
                ]
            },
            "exceed",
        ),
        *(
            (
                {
                    "regression_test": {
                        "path": path,
                        "content": "def test_x():\n    assert True\n",
                        "expected_failure": "something",
                    }
                },
                "regression test must be",
            )
            for path in ("tests/test_api.py", "tests/regression/../../x.py", "conftest.py")
        ),
        ({"approved": True}, "Extra inputs"),
    ],
)
def test_patch_policy(responder, run_jobs, diagnosed, changes, problem):
    created = responder.post(f"/investigations/{diagnosed}/patches", status=202)
    provider = ScriptedProvider(reply(("submit_patch", draft(**changes))), repeat_last=True)
    run_jobs(provider=provider)
    patch = responder.get(f"/patches/{created['id']}")
    assert patch["status"] == "generation_failed"
    assert problem in patch["failure_detail"]
    assert patch["files"] == []
    assert len(provider.requests) == 3


# --- Validation ---


def test_review_only_mode_never_executes(responder, patch):
    error = responder.post(f"/patches/{patch['id']}/validations", status=409)
    assert error["error"]["code"] == "validation_disabled"
    with db.transaction() as session:
        kinds = session.scalars(select(Job.kind)).all()
    assert JobKind.VALIDATION not in kinds


def test_validation_runs_the_test_without_and_with_the_fix(validated):
    patch, sandbox = validated(*GOOD)
    [run] = patch["validations"]
    assert run["status"] == "passed"
    assert [t["phase"] for t in run["test_runs"]] == [
        "regression_without_fix",
        "regression_with_fix",
        "full_suite_with_fix",
    ]
    without, with_fix, _ = sandbox.workspaces
    assert "timeout=None" in without["freightflow/payments.py"]
    assert "timeout=None" not in with_fix["freightflow/payments.py"]
    # Passing tests change neither the review status nor the approval.
    assert patch["status"] == "proposed"
    assert patch["facts"]["tests_passed"] is True
    assert patch["facts"]["human_approved"] is False


@pytest.mark.parametrize(
    ("results", "applied"),
    [
        ((result("passed"),), False),  # the test does not reproduce the defect
        ((result("failed", "ImportError: nope"),), False),  # it fails for another reason
        ((result("error"),), False),
        ((GOOD[0], result("failed", MESSAGE)), True),  # the fix does not work
        ((GOOD[0], result("timeout")), True),
        ((GOOD[0], GOOD[1], result("failed")), True),  # the fix breaks something else
    ],
)
def test_failed_validation_blocks_approval(validated, responder, results, applied):
    patch, _ = validated(*results)
    [run] = patch["validations"]
    assert run["status"] == "failed"
    assert run["test_runs"][-1]["met_expectation"] is False
    assert patch["facts"]["tests_executed"] is True
    assert patch["facts"]["tests_passed"] is False
    assert patch["facts"]["applied_in_sandbox"] is applied
    error = request_approval(responder, patch, status=409)
    assert error["error"]["code"] == "validation_not_passed"


def test_cleanup_failure_is_an_error_even_if_tests_passed(validated, responder):
    patch, _ = validated(GOOD[0], GOOD[1], result("passed", cleanup_ok=False))
    [run] = patch["validations"]
    assert run["status"] == "error"
    assert run["cleanup_ok"] is False
    assert len(run["test_runs"]) == 3
    assert patch["facts"]["tests_passed"] is False
    request_approval(responder, patch, status=409)


def test_sandbox_failure_records_no_test_run(validated):
    patch, _ = validated(SandboxError("docker is not available"))
    [run] = patch["validations"]
    assert run["status"] == "error"
    assert run["test_runs"] == []
    assert patch["facts"]["tests_executed"] is False


def test_changed_base_source_is_detected(validated, patch):
    with db.transaction() as session:
        session.get_one(PatchProposal, patch["id"]).files[0].base_sha256 = "0" * 64
    result_patch, sandbox = validated()
    assert "changed since" in result_patch["validations"][0]["detail"]
    assert sandbox.workspaces == []


def test_interrupted_validation_is_not_continued(responder, settings, patch, run_jobs):
    settings.validation_mode = "docker"
    responder.post(f"/patches/{patch['id']}/validations", status=202)

    class Killed(BaseException):
        """Like SIGKILL: not handled by the worker."""

    class DyingSandbox:
        def run(self, files, targets):
            raise Killed

    with pytest.raises(Killed):
        run_jobs(sandbox=DyingSandbox())
    with db.transaction() as session:
        session.execute(update(Job).values(lease_expires_at=func.now()))
    run_jobs(sandbox=FakeSandbox())
    [run] = responder.get(f"/patches/{patch['id']}")["validations"]
    assert run["status"] == "error"
    assert "interrupted" in run["detail"]


# --- Approval ---


def test_validated_patch_can_be_approved_by_someone_else(validated, responder, reviewer):
    patch, _ = validated(*GOOD)
    approval = request_approval(responder, patch)
    assert approval["validated"] is True
    decided = decide(reviewer, approval, "approve")
    assert decided["status"] == "approved"
    assert decided["decided_by"] == "Riley (demo reviewer)"
    final = responder.get(f"/patches/{patch['id']}")
    assert final["status"] == "approved"
    assert final["facts"]["human_approved"] is True
    # Approval triggers nothing.
    assert final["facts"]["external_action_completed"] is False
    actions = [e["action"] for e in responder.get("/audit-events", subject_id=patch["id"])]
    assert actions == [
        "approval.approved",
        "approval.requested",
        "validation.passed",
        "validation.requested",
        "patch.proposed",
        "patch.requested",
    ]


def test_unvalidated_patch_needs_explicit_acknowledgement(responder, reviewer, patch):
    approval = request_approval(responder, patch)
    assert approval["validated"] is False
    error = decide(reviewer, approval, "approve", status=409)
    assert error["error"]["code"] == "unvalidated_not_acknowledged"
    decided = decide(reviewer, approval, "approve", acknowledge_unvalidated=True)
    assert decided["acknowledged_unvalidated"] is True
    assert responder.get(f"/patches/{patch['id']}")["facts"]["tests_passed"] is False


def test_approval_cannot_be_bypassed(responder, reviewer, viewer, patch):
    own = request_approval(reviewer, patch)
    acknowledge = {"acknowledge_unvalidated": True}
    # Neither without the role, nor for one's own request.
    decide(viewer, own, "approve", status=403, **acknowledge)
    decide(responder, own, "approve", status=403, **acknowledge)
    error = decide(reviewer, own, "approve", status=403, **acknowledge)
    assert error["error"]["code"] == "self_approval"
    # The patch can't be validated, sent again or changed while it is under review.
    request_approval(responder, patch, status=409)
    assert responder.get(f"/patches/{patch['id']}")["status"] == PatchStatus.AWAITING_REVIEW


def test_rejection_needs_a_reason_and_is_final(responder, reviewer, patch):
    approval = request_approval(responder, patch)
    decide(reviewer, approval, "reject", status=400)
    assert decide(reviewer, approval, "reject", reason="Too risky")["reason"] == "Too risky"
    decide(reviewer, approval, "approve", status=409, acknowledge_unvalidated=True)
    request_approval(responder, patch, status=409)
    assert responder.get(f"/patches/{patch['id']}")["status"] == "rejected"


def test_approval_is_bound_to_the_reviewed_content(responder, reviewer, patch):
    approval = request_approval(responder, patch)
    with db.transaction() as session:
        session.get_one(PatchProposal, patch["id"]).content_sha256 = "f" * 64
    error = decide(reviewer, approval, "approve", status=409, acknowledge_unvalidated=True)
    assert error["error"]["code"] == "patch_changed"


def test_database_refuses_self_approval_too(responder, patch):
    from sqlalchemy.exc import IntegrityError

    approval = request_approval(responder, patch)

    def decide_own_request():
        with db.transaction() as session:
            row = session.get_one(ApprovalRequest, approval["id"])
            row.decided_by = row.requested_by

    with pytest.raises(IntegrityError, match="separate_reviewer"):
        decide_own_request()


def test_generation_is_fenced_and_survives_a_crash(responder, run_jobs, diagnosed):
    created = responder.post(f"/investigations/{diagnosed}/patches", status=202)
    responder.post(f"/investigations/{diagnosed}/patches", status=409)
    run_jobs(provider=ScriptedProvider(RuntimeError("crash")))
    with db.transaction() as session:
        session.execute(update(Job).values(run_after=func.now()))
    run_jobs()
    assert responder.get(f"/patches/{created['id']}")["status"] == "proposed"
    with db.transaction() as session:
        assert queue.claim(session, list(JobKind)) is None
        proposed = select(func.count()).where(AuditEvent.action == "patch.proposed")
        assert session.scalar(proposed) == 1
