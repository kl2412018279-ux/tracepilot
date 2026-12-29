"""Command line: run an evaluation, write reports, and compare against a baseline."""

import argparse
import json
import sys
from pathlib import Path

from tracepilot import db
from tracepilot.config import get_settings
from tracepilot.errors import Conflict
from tracepilot.evals.dataset import load_dataset
from tracepilot.evals.report import render, render_comparison
from tracepilot.evals.runner import CostLimitReached, export, run_evaluation
from tracepilot.evals.scoring import compare, has_regression
from tracepilot.logs import configure_logging
from tracepilot.models import EvaluationRun
from tracepilot.providers.factory import build_provider

PROVIDERS = ["deterministic", "anthropic", "ollama"]


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m tracepilot.evals", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the dataset and store the results")
    run.add_argument("--provider", choices=PROVIDERS, default="deterministic")
    run.add_argument("--case", action="append", help="run only this case (repeatable)")
    run.add_argument(
        "--max-run-cost-usd",
        type=float,
        help="cost limit of the whole run; required for paid AI",
    )
    run.add_argument("--json", type=Path, help="write machine-readable results")
    run.add_argument("--report", type=Path, help="write a Markdown report")
    run.add_argument("--baseline", type=Path, help="fail if results are worse than this file")
    run.add_argument("--tolerance", type=float, default=0.0)
    diff = commands.add_parser("compare", help="compare two result files")
    diff.add_argument("baseline", type=Path)
    diff.add_argument("candidate", type=Path)
    diff.add_argument("--tolerance", type=float, default=0.0)
    arguments = parser.parse_args()

    if arguments.command == "compare":
        candidate = json.loads(arguments.candidate.read_text())
        return _compare(arguments.baseline, candidate, arguments.tolerance)

    settings = get_settings()
    configure_logging("WARNING")
    dataset = load_dataset()
    if arguments.case:
        dataset.cases = [c for c in dataset.cases if c.id in arguments.case]
        if len(dataset.cases) != len(set(arguments.case)):
            parser.error("unknown case id")
        if arguments.baseline:
            parser.error("--baseline needs the full dataset")
    limit = arguments.max_run_cost_usd
    try:
        provider = build_provider(arguments.provider, settings)
    except Conflict as exc:
        parser.error(exc.message)
    if provider.billed and limit is None:
        parser.error("this provider costs money: --max-run-cost-usd is required")
    if limit is not None and not provider.billed:
        parser.error("this provider is free; leave out --max-run-cost-usd")
    if limit is not None and (limit <= 0 or settings.pricing() is None):
        parser.error("--max-run-cost-usd must be positive and needs both price settings")
    try:
        run_id = run_evaluation(dataset, provider, settings, limit)
    except CostLimitReached as exc:
        print(exc)
        return 1
    with db.transaction() as session:
        result = export(session.get_one(EvaluationRun, run_id))
    report = render(result)
    if arguments.json:
        text = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False)
        arguments.json.write_text(text + "\n")
    if arguments.report:
        arguments.report.write_text(report)
    print(report)
    print(f"Stored as evaluation run {run_id}")
    if arguments.baseline:
        return _compare(arguments.baseline, result, arguments.tolerance)
    return 0


def _compare(baseline: Path, candidate: dict[str, object], tolerance: float) -> int:
    comparison = compare(json.loads(baseline.read_text()), candidate, tolerance)
    print(render_comparison(comparison))
    return 1 if has_regression(comparison) else 0


if __name__ == "__main__":
    sys.exit(main())
