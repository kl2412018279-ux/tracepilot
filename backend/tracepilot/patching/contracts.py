from pydantic import Field

from tracepilot.investigation.contracts import Contract


class Edit(Contract):
    path: str = Field(max_length=300)
    search: str = Field(min_length=1, max_length=5000, description="Exact snippet, found once")
    replace: str = Field(max_length=10_000)


class RegressionTest(Contract):
    path: str = Field(max_length=300, description="New file named test_*.py in test_directory")
    content: str = Field(min_length=20, max_length=20_000)
    expected_failure: str = Field(min_length=8, max_length=300)


class PatchDraft(Contract):
    summary: str = Field(min_length=10, max_length=1000)
    rationale: str = Field(min_length=10, max_length=3000)
    edits: list[Edit] = Field(min_length=1, max_length=5)
    regression_test: RegressionTest
    limitations: list[str] = Field(max_length=10)


class PatchDecline(Contract):
    reason: str = Field(min_length=5, max_length=1000)
