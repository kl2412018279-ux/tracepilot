"""Loads and checks the version-controlled evaluation cases."""

import hashlib
import json
import re
import tomllib
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from tracepilot.config import REPO_ROOT
from tracepilot.enums import Severity
from tracepilot.investigation.contracts import RootCauseCategory
from tracepilot.tools.registry import TOOLS

DATASET_DIR = REPO_ROOT / "evals" / "dataset"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Expected(Strict):
    outcome: Literal["diagnose", "abstain"]
    category: RootCauseCategory | None = None
    acceptable_categories: list[RootCauseCategory] = []
    code_path: str | None = None
    # Text that the evidence cited by a good answer contains.
    key_evidence: list[str] = []
    required_tools: list[str] = Field(min_length=1)
    # Regular expressions that no summary, title or explanation may match.
    forbidden_claims: list[str] = []
    rationale: str = Field(min_length=20)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.outcome == "diagnose") != (self.category is not None):
            raise ValueError("a category is required for diagnose cases, and only for those")
        if unknown := set(self.required_tools) - set(TOOLS):
            raise ValueError(f"unknown tools: {unknown}")
        for pattern in self.forbidden_claims:
            re.compile(pattern)
        return self


class Log(Strict):
    id: str
    timestamp: str
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"]
    service: str
    message: str
    trace_id: str | None = None
    attributes: dict[str, Any] = {}


class Span(Strict):
    id: str
    trace_id: str
    service: str
    name: str
    kind: str
    status: str = "ok"
    duration_ms: float
    error_type: str | None = None
    attributes: dict[str, Any] = {}


class Operation(Strict):
    kind: str
    operation: str
    count: int
    errors: int
    p50_ms: float
    max_ms: float


class Case(Strict):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    title: str
    description: str
    severity: Severity
    service: str
    services: list[str]
    tags: list[str] = []
    unavailable: list[str] = []
    health: dict[str, str] = {}
    logs: list[Log] = []
    spans: list[Span] = []
    metrics: dict[str, list[Operation]] = {}
    files: dict[str, str] = {}
    expected: Expected

    @model_validator(mode="after")
    def evidence_exists(self) -> Self:
        """Ground truth must be answerable from the inputs."""
        inputs = json.dumps(self.snapshot(), ensure_ascii=False)
        for fragment in self.expected.key_evidence:
            if json.dumps(fragment, ensure_ascii=False)[1:-1] not in inputs:
                raise ValueError(f"key evidence is not in the inputs: {fragment!r}")
        if self.expected.code_path and self.expected.code_path not in self.files:
            raise ValueError("code_path is not one of the files")
        return self

    def snapshot(self) -> dict[str, Any]:
        """What the investigation may see. Excludes the ground truth."""
        fields = {"services", "unavailable", "health", "logs", "spans", "metrics", "files"}
        return self.model_dump(mode="json", include=fields)


class Dataset(BaseModel):
    version: str
    sha256: str
    cases: list[Case]


def load_dataset(directory: Path = DATASET_DIR) -> Dataset:
    digest = hashlib.sha256()
    cases = []
    for path in sorted(directory.glob("*.toml")):
        content = path.read_bytes()
        digest.update(path.name.encode() + b"\0" + content + b"\0")
        case = Case.model_validate(tomllib.loads(content.decode()))
        if case.id != path.stem:
            raise ValueError(f"{path.name}: the id must equal the file name")
        cases.append(case)
    if not cases:
        raise ValueError(f"no cases in {directory}")
    version = (directory / "VERSION").read_text().strip()
    return Dataset(version=version, sha256=digest.hexdigest(), cases=cases)
