"""The complete set of actions a model can request. All of them are read-only."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from tracepilot.tools.environment import Environment, ToolError


class ToolPermission(StrEnum):
    READ_TELEMETRY = "read_telemetry"
    READ_SOURCE = "read_source"


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchLogs(Arguments):
    service: str = Field(description="Service whose logs to search")
    query: str = Field(max_length=200, description="Case-insensitive substring; empty matches all")
    min_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"]
    limit: int = Field(ge=1, le=100, description="Most recent matches to return, 1 to 100")


class ServiceOnly(Arguments):
    service: str


class GetTrace(Arguments):
    trace_id: str = Field(pattern=r"^[A-Za-z0-9_-]{4,64}$")


class ListFiles(Arguments):
    pass


class ReadFile(Arguments):
    path: str = Field(max_length=300)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1, description="Inclusive; at most 300 lines after start_line")


class SearchSource(Arguments):
    query: str = Field(min_length=2, max_length=200, description="Case-insensitive substring")


@dataclass(frozen=True)
class ToolOutput:
    kind: Literal["logs", "metrics", "trace", "health", "source"]
    title: str
    content: str
    locator: dict[str, Any]


@dataclass(frozen=True)
class Tool[A: Arguments]:
    name: str
    description: str
    permission: ToolPermission
    arguments: type[A]
    run: Callable[[Environment, A], ToolOutput]


def _search_logs(env: Environment, a: SearchLogs) -> ToolOutput:
    records = env.search_logs(a.service, a.query, a.min_level, a.limit)
    lines = [
        f"{r['id']} {r['timestamp']} {r['level']} {r['service']} {r['message']}"
        f" trace={r.get('trace_id') or '-'} {json.dumps(r.get('attributes', {}), sort_keys=True)}"
        for r in records
    ]
    title = f"{len(records)} log records from {a.service} ({a.min_level}+"
    title += f", matching '{a.query}')" if a.query else ")"
    locator = {"service": a.service, "log_ids": [r["id"] for r in records]}
    return ToolOutput("logs", title, "\n".join(lines) or "(no matching log records)", locator)


def _get_metrics(env: Environment, a: ServiceOnly) -> ToolOutput:
    data = env.metrics(a.service)
    lines = [
        f"{o['kind']} {o['operation']} count={o['count']} errors={o['errors']}"
        f" p50_ms={o['p50_ms']} max_ms={o['max_ms']}"
        for o in data["operations"]
    ]
    locator = {k: v for k, v in data.items() if k != "operations"}
    content = "\n".join(lines) or "(no requests recorded in the incident window)"
    return ToolOutput("metrics", f"Request metrics for {a.service}", content, locator)


def _get_trace(env: Environment, a: GetTrace) -> ToolOutput:
    spans = env.trace(a.trace_id)
    if not spans:
        raise ToolError(f"no spans found for trace {a.trace_id}")
    lines = [
        f"{s['id']} {s['kind']} {s['service']} {s['name']} status={s['status']}"
        f" duration_ms={s['duration_ms']}"
        + (f" error={s['error_type']}" if s.get("error_type") else "")
        + f" {json.dumps(s.get('attributes', {}), sort_keys=True)}"
        for s in spans
    ]
    locator = {"trace_id": a.trace_id, "span_ids": [s["id"] for s in spans]}
    return ToolOutput("trace", f"Trace {a.trace_id[:12]}", "\n".join(lines), locator)


def _health(env: Environment, a: ServiceOnly) -> ToolOutput:
    data = env.health(a.service)
    content = f"{data['service']} status={data['status']} (current, not at incident time)"
    return ToolOutput("health", f"Health of {a.service}", content, {"service": a.service})


def _list_files(env: Environment, _: ListFiles) -> ToolOutput:
    files = env.list_files()
    return ToolOutput("source", f"{len(files)} source files", "\n".join(files) or "(none)", {})


def _read_file(env: Environment, a: ReadFile) -> ToolOutput:
    lines = env.read_file(a.path).splitlines()
    if a.start_line > len(lines) or a.end_line < a.start_line:
        raise ToolError(f"{a.path} has {len(lines)} lines; requested {a.start_line}-{a.end_line}")
    end = min(a.end_line, len(lines), a.start_line + 299)
    numbered = [f"{n:>4} | {lines[n - 1]}" for n in range(a.start_line, end + 1)]
    locator = {"path": a.path, "start_line": a.start_line, "end_line": end}
    return ToolOutput("source", f"{a.path}:{a.start_line}-{end}", "\n".join(numbered), locator)


def _search_source(env: Environment, a: SearchSource) -> ToolOutput:
    needle = a.query.lower()
    hits = [
        f"{path}:{n}: {line.strip()}"
        for path in env.list_files()
        for n, line in enumerate(env.read_file(path).splitlines(), 1)
        if needle in line.lower()
    ][:100]
    title = f"{len(hits)} source matches for '{a.query}'"
    return ToolOutput("source", title, "\n".join(hits) or "(no matches)", {"query": a.query})


_T, _S = ToolPermission.READ_TELEMETRY, ToolPermission.READ_SOURCE

TOOLS: dict[str, Tool[Any]] = {
    tool.name: tool
    for tool in (
        Tool(
            "search_logs",
            "Search a service's structured logs inside the incident window.",
            _T,
            SearchLogs,
            _search_logs,
        ),
        Tool(
            "get_service_metrics",
            "Request counts, errors and latency per operation inside the incident window.",
            _T,
            ServiceOnly,
            _get_metrics,
        ),
        Tool("get_trace", "All spans of one trace across services.", _T, GetTrace, _get_trace),
        Tool(
            "inspect_service_health",
            "Current health status of a service.",
            _T,
            ServiceOnly,
            _health,
        ),
        Tool(
            "list_repository_files",
            "List the source files of the affected service.",
            _S,
            ListFiles,
            _list_files,
        ),
        Tool(
            "read_source_file",
            "Read a line range of one source file, with line numbers.",
            _S,
            ReadFile,
            _read_file,
        ),
        Tool(
            "search_source_code",
            "Find source lines containing a substring.",
            _S,
            SearchSource,
            _search_source,
        ),
    )
}
