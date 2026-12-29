"""In-memory telemetry: structured logs, spans and request metrics.

Bounded ring buffers keep the service self-contained; records are also written to stdout as JSON.
"""

import json
import sys
import time
import uuid
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from itertools import count
from typing import Any

current_trace_id: ContextVar[str | None] = ContextVar("current_trace_id", default=None)

LEVELS = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Telemetry:
    def __init__(self, service: str, capacity: int = 5000) -> None:
        self.service = service
        self._boot = uuid.uuid4().hex[:6]
        self._ids = count(1)
        self.logs: deque[dict[str, Any]] = deque(maxlen=capacity)
        self.spans: deque[dict[str, Any]] = deque(maxlen=capacity)

    def log(self, level: str, message: str, **attributes: Any) -> None:
        record = {
            "id": f"log-{self._boot}-{next(self._ids):05d}",
            "timestamp": _now(),
            "level": level,
            "service": self.service,
            "message": message,
            "trace_id": current_trace_id.get(),
            "attributes": attributes,
        }
        self.logs.append(record)
        print(json.dumps(record), file=sys.stdout, flush=True)

    @contextmanager
    def span(self, name: str, kind: str, **attributes: Any) -> Iterator[dict[str, Any]]:
        span: dict[str, Any] = {
            "id": f"span-{self._boot}-{next(self._ids):05d}",
            "trace_id": current_trace_id.get(),
            "service": self.service,
            "name": name,
            "kind": kind,
            "started_at": _now(),
            "status": "ok",
            "attributes": attributes,
        }
        start = time.perf_counter()
        try:
            yield span
        except BaseException as exc:
            span["status"] = "error"
            span["error_type"] = type(exc).__name__
            raise
        finally:
            span["duration_ms"] = round((time.perf_counter() - start) * 1000, 1)
            self.spans.append(span)

    def search_logs(
        self, since: str, until: str, min_level: str = "DEBUG", query: str = "", limit: int = 50
    ) -> list[dict[str, Any]]:
        needle = query.lower()
        found = [
            r
            for r in self.logs
            if since <= r["timestamp"] <= until
            and LEVELS[r["level"]] >= LEVELS[min_level]
            and needle in json.dumps(r).lower()
        ]
        return found[-limit:]

    def trace(self, trace_id: str) -> list[dict[str, Any]]:
        return [s for s in self.spans if s["trace_id"] == trace_id]

    def metrics(self, since: str, until: str) -> dict[str, Any]:
        """Aggregate server and client spans that started inside the window."""
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for span in self.spans:
            if since <= span["started_at"] <= until:
                groups.setdefault((span["kind"], span["name"]), []).append(span)
        series = []
        for (kind, name), spans in sorted(groups.items()):
            durations = sorted(s["duration_ms"] for s in spans)
            series.append(
                {
                    "kind": kind,
                    "operation": name,
                    "count": len(spans),
                    "errors": sum(s["status"] == "error" for s in spans),
                    "p50_ms": durations[len(durations) // 2],
                    "max_ms": durations[-1],
                }
            )
        return {"service": self.service, "since": since, "until": until, "operations": series}
