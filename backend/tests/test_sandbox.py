"""The real sandbox. Skipped, visibly, where Docker or the image is missing."""

import os
import subprocess

import pytest

from tests.test_end_to_end import investigate, live  # noqa: F401
from tracepilot.patching.sandbox import DockerSandbox, SandboxError

IMAGE = "tracepilot-sandbox:latest"


def _image_available() -> bool:
    try:
        command = ["docker", "image", "inspect", IMAGE]
        return subprocess.run(command, capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


pytestmark = [
    pytest.mark.docker,
    # In CI the image must exist, so a missing one fails instead of being skipped.
    pytest.mark.skipif(
        not os.getenv("CI") and not _image_available(), reason="needs Docker and `make sandbox`"
    ),
]


def run(code: str, timeout: int = 30):
    return DockerSandbox(IMAGE, timeout).run({"tests/test_probe.py": code}, ["tests/test_probe.py"])


def containers() -> str:
    command = ["docker", "ps", "-aq", "--filter", "label=tracepilot.sandbox=1"]
    return subprocess.run(command, capture_output=True, text=True).stdout


def test_boundaries_hold_for_hostile_code():
    result = run(
        """
import os, socket, subprocess, pathlib, pytest

def test_no_network():
    with pytest.raises(OSError):
        socket.create_connection(("1.1.1.1", 443), timeout=2)

def test_interfaces():
    assert [name for _, name in socket.if_nameindex()] == ["lo"]

def test_unprivileged():
    assert os.getuid() == 65534
    status = pathlib.Path("/proc/self/status").read_text()
    assert "CapEff:\\t0000000000000000" in status
    assert "NoNewPrivs:\\t1" in status

def test_read_only_root():
    for target in ("/etc/x", "/usr/x", "/deps/x"):
        with pytest.raises(OSError):
            open(target, "w")

def test_workspace_is_not_executable():
    pathlib.Path("/work/run.sh").write_text("#!/bin/sh\\necho hi\\n")
    os.chmod("/work/run.sh", 0o755)
    with pytest.raises(PermissionError):
        subprocess.run(["/work/run.sh"])

def test_nothing_leaks_in():
    assert not [k for k in os.environ if "TRACEPILOT" in k or "TOKEN" in k or "API_KEY" in k]
    assert not os.path.exists("/var/run/docker.sock")

def test_disk_is_limited():
    with pytest.raises(OSError):
        with open("/work/big", "wb") as f:
            for _ in range(64):
                f.write(b"0" * 1024 * 1024)
    os.remove("/work/big")

def test_processes_are_limited():
    children = []
    try:
        with pytest.raises(OSError):
            for _ in range(200):
                children.append(subprocess.Popen(["sleep", "5"]))
    finally:
        for c in children:
            c.kill()
"""
    )
    assert result.outcome == "passed", result.output
    assert result.tests_passed == 8
    assert result.cleanup_ok


def test_memory_is_limited():
    result = run("def test_x():\n    x = b'1' * (600 * 1024 * 1024)\n    assert x")
    assert result.outcome != "passed"
    assert result.cleanup_ok


def test_endless_code_is_stopped_and_removed():
    result = run("def test_x():\n    while True: pass\n", timeout=3)
    assert result.outcome == "timeout"
    assert result.cleanup_ok


def test_forged_success_without_tests_is_not_a_pass():
    code = 'import os\nprint(\'{"passed": 0, "failed": 0, "errors": 0}\')\nos._exit(0)\n'
    assert run(code).outcome == "error"


def test_missing_image_is_a_sandbox_error():
    with pytest.raises(SandboxError):
        DockerSandbox("tracepilot-no-such-image", 10).run({}, ["tests"])


def test_timeout_fix_is_validated_for_real(live, settings, responder, run_jobs):  # noqa: F811
    settings.validation_mode = "docker"
    trace = investigate(responder, run_jobs, "payment-timeout")
    patch = responder.post(f"/investigations/{trace['id']}/patches", status=202)
    run_jobs()
    responder.post(f"/patches/{patch['id']}/validations", status=202)
    run_jobs()
    patch = responder.get(f"/patches/{patch['id']}")
    [run_] = patch["validations"]
    assert run_["status"] == "passed", run_
    without, with_fix, suite = run_["test_runs"]
    assert without["outcome"] == "failed"
    assert "outbound call was not bounded by a timeout" in without["output"]
    assert (with_fix["outcome"], with_fix["tests_passed"]) == ("passed", 1)
    assert (suite["outcome"], suite["tests_passed"]) == ("passed", 7)
    assert run_["cleanup_ok"] is True
