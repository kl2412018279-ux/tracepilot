"""Turns a model's draft into files and diffs, enforcing what a patch may touch.

The model never writes a diff or a file. It names exact snippets; this module applies them in
memory and computes the diff itself, so the diff always matches the content that gets validated.
"""

import ast
import difflib
import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass

from tracepilot.patching.contracts import PatchDraft

TEST_DIRECTORY = "tests/regression"
MAX_CHANGED_SOURCE_LINES = 60
_TEST_PATH = re.compile(rf"^{TEST_DIRECTORY}/test_[a-z0-9_]{{1,80}}\.py$")


class PatchRejected(Exception):
    """The draft violates the patch policy."""


@dataclass(frozen=True)
class BuiltFile:
    path: str
    role: str
    base_sha256: str | None
    new_content: str
    diff: str
    additions: int
    deletions: int


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _build(path: str, role: str, old: str | None, new: str) -> BuiltFile:
    try:
        ast.parse(new)
    except (SyntaxError, ValueError) as exc:
        raise PatchRejected(f"{path} is not valid Python after the change: {exc}") from exc
    if not new.endswith("\n"):
        new += "\n"
    lines = list(
        difflib.unified_diff(
            (old or "").splitlines(keepends=True),
            new.splitlines(keepends=True),
            f"a/{path}" if old is not None else "/dev/null",
            f"b/{path}",
        )
    )
    diff = "".join(line if line.endswith("\n") else f"{line}\n" for line in lines)
    body = lines[2:]
    return BuiltFile(
        path,
        role,
        None if old is None else sha256(old),
        new,
        diff,
        sum(line.startswith("+") for line in body),
        sum(line.startswith("-") for line in body),
    )


def build_patch(
    draft: PatchDraft, readable: Mapping[str, str], existing_paths: set[str]
) -> list[BuiltFile]:
    """`readable` holds the only files that may be edited: source read as evidence."""
    updated: dict[str, str] = {}
    for edit in draft.edits:
        if edit.path not in readable:
            raise PatchRejected(f"{edit.path} was not read as evidence, so it may not be edited")
        if edit.path.startswith("tests/") or not edit.path.endswith(".py"):
            raise PatchRejected(f"{edit.path} is not application source code")
        content = updated.get(edit.path, readable[edit.path])
        occurrences = content.count(edit.search)
        if occurrences != 1:
            raise PatchRejected(
                f"search text must occur exactly once in {edit.path}, found {occurrences}"
            )
        updated[edit.path] = content.replace(edit.search, edit.replace)

    test = draft.regression_test
    if not _TEST_PATH.match(test.path):
        raise PatchRejected(f"the regression test must be a new {TEST_DIRECTORY}/test_*.py file")
    if test.path in existing_paths:
        raise PatchRejected(f"{test.path} already exists; existing tests may not be changed")

    files = [_build(path, "source", readable[path], new) for path, new in sorted(updated.items())]
    if any(f.additions + f.deletions == 0 for f in files):
        raise PatchRejected("the edits do not change anything")
    changed = sum(f.additions + f.deletions for f in files)
    if changed > MAX_CHANGED_SOURCE_LINES:
        raise PatchRejected(f"{changed} changed source lines exceed {MAX_CHANGED_SOURCE_LINES}")
    return [*files, _build(test.path, "regression_test", None, test.content)]


def patch_digest(files: list[BuiltFile]) -> str:
    parts = [
        f"{f.path}\0{f.base_sha256 or '-'}\0{sha256(f.new_content)}"
        for f in sorted(files, key=lambda f: f.path)
    ]
    return sha256("\n".join(parts))
