from collections.abc import Callable, Mapping, Sequence
from typing import Any

from tracepilot.patching.sandbox import SandboxResult
from tracepilot.providers.base import ModelRequest, ModelResponse, ToolCall, Usage

Step = ModelResponse | Exception | Callable[[ModelRequest], ModelResponse]


class ScriptedProvider:
    """Plays back fixed replies, so that a test can misbehave in exactly one way."""

    name = "scripted"
    model = "scripted-1"
    billed = True

    def __init__(self, *steps: Step, repeat_last: bool = False) -> None:
        self._steps = list(steps)
        self._repeat_last = repeat_last
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        last = self._repeat_last and len(self._steps) == 1
        step = self._steps[0] if last else self._steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step(request) if callable(step) else step


def reply(*calls: tuple[str, dict[str, Any]], usage: Usage | None = None) -> ModelResponse:
    return ModelResponse([ToolCall(n, a) for n, a in calls], usage or Usage(100, 20))


READ_PAYMENTS = (
    "read_source_file",
    {"path": "freightflow/payments.py", "start_line": 1, "end_line": 60},
)


def findings(**hypothesis: Any) -> tuple[str, dict[str, Any]]:
    """Valid findings, given that E1 is `freightflow/payments.py`."""
    return (
        "submit_findings",
        {
            "outcome": "likely_root_cause",
            "summary": "The gateway call is unbounded.",
            "hypotheses": [
                {
                    "title": "No timeout on the gateway call",
                    "category": "missing_timeout",
                    "explanation": "The client waits for as long as the gateway takes.",
                    "confidence_estimate": 0.7,
                    "supporting": [
                        {
                            "evidence_id": "E1",
                            "quote": "timeout=None",
                            "interpretation": "The client never gives up.",
                        }
                    ],
                    "contradicting": [],
                    "missing_information": [],
                    "code_location": None,
                    **hypothesis,
                }
            ],
            "missing_information": [],
            "recommended_next_steps": [],
        },
    )


ABSTAIN = (
    "submit_findings",
    {
        "outcome": "insufficient_evidence",
        "summary": "Nothing explains the report.",
        "hypotheses": [],
        "missing_information": ["Telemetry for the affected customer"],
        "recommended_next_steps": [],
    },
)


def result(outcome: str, output: str = "", cleanup_ok: bool = True) -> SandboxResult:
    passed, failed = int(outcome == "passed"), int(outcome == "failed")
    code = {"passed": 0, "failed": 1}.get(outcome)
    return SandboxResult(outcome, code, passed, failed, output, 5, cleanup_ok)  # type: ignore[arg-type]


class FakeSandbox:
    """Returns prepared results. For failure handling only; see test_sandbox.py for the real one."""

    def __init__(self, *results: SandboxResult | Exception) -> None:
        self._results = list(results)
        self.workspaces: list[dict[str, str]] = []

    def run(self, files: Mapping[str, str], targets: Sequence[str]) -> SandboxResult:
        self.workspaces.append(dict(files))
        next_result = self._results.pop(0)
        if isinstance(next_result, Exception):
            raise next_result
        return next_result
