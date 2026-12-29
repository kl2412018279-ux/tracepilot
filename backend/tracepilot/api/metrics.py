"""Prometheus metrics. Domain gauges are read from the database when scraped.

API and workers are separate processes, so counting in memory would show only a part of the
picture. The database already holds the truth.
"""

from collections.abc import Iterator

from prometheus_client import CollectorRegistry, Histogram
from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector
from sqlalchemy import func, select

from tracepilot import db
from tracepilot.models import Investigation, Job, ModelCall, ToolExecution, ValidationRun

_GROUPS = (
    ("tracepilot_jobs", "Jobs by kind and status", (Job.kind, Job.status)),
    ("tracepilot_investigations", "Investigations by status", (Investigation.status,)),
    (
        "tracepilot_tool_executions",
        "Tool executions by tool and status",
        (ToolExecution.tool, ToolExecution.status),
    ),
    (
        "tracepilot_model_calls",
        "Provider attempts by provider and status",
        (ModelCall.provider, ModelCall.status),
    ),
    ("tracepilot_validations", "Validation runs by status", (ValidationRun.status,)),
)


class DatabaseCollector(Collector):
    def describe(self) -> list[Metric]:
        """Without this, registering would run `collect`, and so need a database, at import."""
        return []

    def collect(self) -> Iterator[Metric]:
        with db.transaction() as session:
            for name, description, columns in _GROUPS:
                gauge = GaugeMetricFamily(name, description, labels=[c.key for c in columns])
                for *labels, count in session.execute(
                    select(*columns, func.count()).group_by(*columns)
                ):
                    gauge.add_metric([str(v) for v in labels], count)
                yield gauge
            tokens = GaugeMetricFamily(
                "tracepilot_model_tokens", "Reported tokens", labels=["direction"]
            )
            total_in, total_out = session.execute(
                select(
                    func.coalesce(func.sum(ModelCall.input_tokens), 0),
                    func.coalesce(func.sum(ModelCall.output_tokens), 0),
                )
            ).one()
            tokens.add_metric(["input"], total_in)
            tokens.add_metric(["output"], total_out)
            yield tokens


registry = CollectorRegistry()
registry.register(DatabaseCollector())
http_requests = Histogram(
    "tracepilot_http_request_seconds",
    "API request duration",
    ["method", "route", "status"],
    registry=registry,
)
