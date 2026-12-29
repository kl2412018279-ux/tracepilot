"""Executes a workspace's tests in a disposable, locked-down container.

The workspace is streamed over stdin into a size-limited tmpfs. Nothing from the host is mounted,
no environment variables are passed and there is no network. See ADR 0006 for what this does not
protect against.
"""

import io
import json
import subprocess
import tarfile
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

MAX_OUTPUT_CHARS = 20_000

ISOLATION: dict[str, Any] = {
    "mechanism": "docker",
    "network": "none",
    "root_filesystem": "read-only",
    "user": "65534:65534",
    "capabilities": "all dropped",
    "no_new_privileges": True,
    "memory": "256m",
    "cpus": 1,
    "pids": 64,
    "workspace": "tmpfs 32m",
    "host_mounts": "none",
}


class SandboxError(Exception):
    """The sandbox itself failed, so nothing can be concluded about the code under test."""


@dataclass(frozen=True)
class SandboxResult:
    outcome: Literal["passed", "failed", "error", "timeout"]
    exit_code: int | None
    tests_passed: int
    tests_failed: int
    output: str
    duration_ms: int
    cleanup_ok: bool


class Sandbox(Protocol):
    def run(self, files: Mapping[str, str], targets: Sequence[str]) -> SandboxResult: ...


def _archive(files: Mapping[str, str]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for path, content in sorted(files.items()):
            data = content.encode()
            info = tarfile.TarInfo(path)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


class DockerSandbox:
    def __init__(self, image: str, timeout_seconds: int) -> None:
        self._image = image
        self._timeout = timeout_seconds

    def _docker(
        self, *arguments: str, timeout: float = 20, stdin: bytes | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(  # noqa: S603 - fixed executable, no shell
            ["docker", *arguments],  # noqa: S607
            input=stdin,
            capture_output=True,
            timeout=timeout,
            check=False,
        )

    def run(self, files: Mapping[str, str], targets: Sequence[str]) -> SandboxResult:
        name = f"tracepilot-sandbox-{uuid.uuid4().hex}"
        started = time.perf_counter()
        process: subprocess.CompletedProcess[bytes] | None = None
        try:
            process = self._docker(
                "run",
                "--interactive",
                f"--name={name}",
                "--label=tracepilot.sandbox=1",
                "--pull=never",
                "--network=none",
                "--read-only",
                "--user=65534:65534",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--memory=256m",
                "--memory-swap=256m",
                "--cpus=1",
                "--pids-limit=64",
                "--ulimit=nofile=256:256",
                "--ipc=none",
                "--log-driver=none",
                "--tmpfs=/work:rw,nosuid,nodev,noexec,size=32m,mode=1777",
                "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=16m,mode=1777",
                self._image,
                *targets,
                timeout=self._timeout,
                stdin=_archive(files),
            )
        except subprocess.TimeoutExpired:
            pass
        except OSError as exc:
            raise SandboxError(f"docker is not available: {type(exc).__name__}") from exc
        duration = round((time.perf_counter() - started) * 1000)
        cleanup_ok = self._remove(name)
        if process is None:
            text = f"Stopped after the {self._timeout}s limit."
            return SandboxResult("timeout", None, 0, 0, text, duration, cleanup_ok)
        # 125-127 come from docker itself: the test command never started.
        if process.returncode in (125, 126, 127):
            reason = process.stderr.decode(errors="replace").strip()[-300:]
            raise SandboxError(f"container did not start: {reason}")
        return self._parse(process, duration, cleanup_ok)

    def _remove(self, name: str) -> bool:
        """Remove the container and confirm that it is gone."""
        try:
            self._docker("rm", "--force", "--volumes", name)
            listed = self._docker("ps", "--all", "--quiet", f"--filter=name={name}")
        except (OSError, subprocess.TimeoutExpired):
            return False
        return listed.returncode == 0 and not listed.stdout.strip()

    @staticmethod
    def _parse(
        process: subprocess.CompletedProcess[bytes], duration: int, cleanup_ok: bool
    ) -> SandboxResult:
        text = process.stdout.decode(errors="replace").replace("\0", "")
        output, _, last = text.rstrip().rpartition("\n")
        try:
            report = json.loads(last)
            passed, failed, errors = (int(report[k]) for k in ("passed", "failed", "errors"))
        except (ValueError, KeyError, TypeError):
            # Killed by a resource limit, or the runner's report was tampered with.
            return SandboxResult(
                "error", process.returncode, 0, 0, text[-MAX_OUTPUT_CHARS:], duration, cleanup_ok
            )
        outcome: Literal["passed", "failed", "error"]
        if process.returncode == 0 and passed > 0 and failed == errors == 0:
            outcome = "passed"
        elif process.returncode == 1 and failed > 0 and errors == 0:
            outcome = "failed"
        else:
            outcome = "error"
        return SandboxResult(
            outcome,
            process.returncode,
            passed,
            failed,
            output[-MAX_OUTPUT_CHARS:],
            duration,
            cleanup_ok,
        )
