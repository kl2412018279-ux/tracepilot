"""Where tools read from: live FreightFlow systems, or a frozen snapshot for evaluation.

Both sides implement `Environment`, so the engine and the tools are identical in either case.
"""

from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Protocol

import httpx

from tracepilot.config import Settings
from tracepilot.models import Incident

LEVELS = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}
SOURCE_SUFFIXES = {".py", ".toml", ".yaml", ".yml", ".json"}
MAX_SOURCE_BYTES = 200_000


class ToolError(Exception):
    """The request was understood but cannot be satisfied. Retrying will not help."""


class TransientToolError(ToolError):
    """A dependency was unreachable. A retry may help."""


class Environment(Protocol):
    def search_logs(
        self, service: str, query: str, min_level: str, limit: int
    ) -> list[dict[str, Any]]: ...
    def metrics(self, service: str) -> dict[str, Any]: ...
    def trace(self, trace_id: str) -> list[dict[str, Any]]: ...
    def health(self, service: str) -> dict[str, Any]: ...
    def list_files(self) -> list[str]: ...
    def read_file(self, path: str) -> str: ...


class SourceRepository:
    """Read-only view of a repository, confined to its root directory."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def list_files(self) -> list[str]:
        files = []
        for path in self._root.rglob("*"):
            relative = path.relative_to(self._root)
            hidden = any(p.startswith((".", "__pycache__")) for p in relative.parts)
            if hidden or path.is_symlink() or not path.is_file():
                continue
            if path.suffix in SOURCE_SUFFIXES:
                files.append(relative.as_posix())
        return sorted(files)

    def read_file(self, path: str) -> str:
        # Membership in the listing rules out traversal, symlinks, hidden and binary files at once.
        if path not in self.list_files():
            raise ToolError(f"no such source file: {path}")
        target = self._root / PurePosixPath(path)
        if target.stat().st_size > MAX_SOURCE_BYTES:
            raise ToolError(f"file is too large to read: {path}")
        return target.read_text(encoding="utf-8")


class LiveEnvironment:
    """Telemetry over HTTP and source from disk. The time window is fixed by the incident."""

    def __init__(
        self,
        service_urls: dict[str, str],
        repository: SourceRepository,
        window: tuple[datetime, datetime],
        timeout_seconds: float = 5.0,
    ) -> None:
        self._urls = service_urls
        self._repository = repository
        self._window = {"since": window[0].isoformat(), "until": window[1].isoformat()}
        self._timeout = timeout_seconds

    def _get(self, service: str, path: str, **params: Any) -> Any:
        base_url = self._urls.get(service)
        if base_url is None:
            raise ToolError(f"no telemetry source is configured for service '{service}'")
        try:
            response = httpx.get(f"{base_url}/internal{path}", params=params, timeout=self._timeout)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            error = TransientToolError if status >= 500 else ToolError
            raise error(f"telemetry source for '{service}' returned HTTP {status}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise TransientToolError(
                f"telemetry source for '{service}' failed: {type(exc).__name__}"
            ) from exc

    def search_logs(
        self, service: str, query: str, min_level: str, limit: int
    ) -> list[dict[str, Any]]:
        params = {**self._window, "query": query, "min_level": min_level, "limit": limit}
        result: list[dict[str, Any]] = self._get(service, "/logs", **params)
        return result

    def metrics(self, service: str) -> dict[str, Any]:
        result: dict[str, Any] = self._get(service, "/metrics", **self._window)
        return result

    def trace(self, trace_id: str) -> list[dict[str, Any]]:
        spans = [s for name in self._urls for s in self._get(name, f"/traces/{trace_id}")]
        return sorted(spans, key=lambda s: str(s["started_at"]))

    def health(self, service: str) -> dict[str, Any]:
        result: dict[str, Any] = self._get(service, "/health")
        return result

    def list_files(self) -> list[str]:
        return self._repository.list_files()

    def read_file(self, path: str) -> str:
        return self._repository.read_file(path)


class SnapshotEnvironment:
    """Frozen inputs of an evaluation case."""

    def __init__(self, snapshot: dict[str, Any]) -> None:
        self._data = snapshot

    def _check(self, service: str) -> None:
        if service in self._data.get("unavailable", []):
            raise TransientToolError(f"telemetry source for '{service}' is unavailable")

    def search_logs(
        self, service: str, query: str, min_level: str, limit: int
    ) -> list[dict[str, Any]]:
        self._check(service)
        matches = [
            r
            for r in self._data.get("logs", [])
            if r["service"] == service
            and LEVELS[r["level"]] >= LEVELS[min_level]
            and query.lower() in str(r).lower()
        ]
        return matches[-limit:]

    def metrics(self, service: str) -> dict[str, Any]:
        self._check(service)
        operations = self._data.get("metrics", {}).get(service, [])
        return {"service": service, "operations": operations}

    def trace(self, trace_id: str) -> list[dict[str, Any]]:
        return [s for s in self._data.get("spans", []) if s["trace_id"] == trace_id]

    def health(self, service: str) -> dict[str, Any]:
        self._check(service)
        status = self._data.get("health", {}).get(service, "unknown")
        return {"service": service, "status": status}

    def list_files(self) -> list[str]:
        return sorted(self._data.get("files", {}))

    def read_file(self, path: str) -> str:
        try:
            return str(self._data.get("files", {})[path])
        except KeyError:
            raise ToolError(f"no such source file: {path}") from None


def environment_for(incident: Incident, settings: Settings) -> Environment:
    if incident.snapshot is not None:
        return SnapshotEnvironment(incident.snapshot)
    return LiveEnvironment(
        {"shipment-api": settings.freightflow_url, "payment-gateway": settings.gateway_url},
        SourceRepository(settings.freightflow_repo),
        (incident.window_start, incident.window_end),
    )
