"""Sandbox entry point: unpack a tar from stdin into /work, run pytest, report counts as JSON."""

import json
import re
import subprocess
import sys
import tarfile

ALLOWED_TARGET = re.compile(r"^tests(/[A-Za-z0-9_]+)*(\.py)?$")


def main() -> int:
    targets = sys.argv[1:]
    if not targets or not all(ALLOWED_TARGET.match(t) for t in targets):
        print("refusing unexpected target")
        return 2
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as archive:
        archive.extractall("/work", filter="data")
    command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "--tb=short", "-rA"]
    result = subprocess.run(  # noqa: S603
        [*command, *targets], cwd="/work", capture_output=True, text=True, check=False
    )
    print(result.stdout[-100_000:])
    print(result.stderr[-10_000:])
    summary = result.stdout.rstrip().rpartition("\n")[2]
    counts = {word: int(n) for n, word in re.findall(r"(\d+) (passed|failed|error)", summary)}
    report = {
        "passed": counts.get("passed", 0),
        "failed": counts.get("failed", 0),
        "errors": counts.get("error", 0),
    }
    print(json.dumps(report))
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
