"""Integration fixtures: a real Postgres database and real FreightFlow processes."""

import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text

BACKEND = Path(__file__).resolve().parents[1]
DEMO = BACKEND.parent / "demo"

# Set before tracepilot is imported, and never inherited: tests truncate every table.
for name in [n for n in os.environ if n.startswith("TRACEPILOT_") and "TEST" not in n]:
    del os.environ[name]
_BASE_URL = make_url(
    os.environ.get(
        "TRACEPILOT_TEST_DATABASE_URL",
        "postgresql+psycopg://tracepilot:tracepilot@localhost:5432/tracepilot_test",
    )
)
if not str(_BASE_URL.database).endswith("_test"):
    raise RuntimeError("refusing to run: the test database name must end in _test")
# Every parallel worker gets its own database.
_WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
_URL = _BASE_URL.set(database=f"{_BASE_URL.database}_{_WORKER}")
os.environ["TRACEPILOT_DATABASE_URL"] = _URL.render_as_string(hide_password=False)
os.environ["TRACEPILOT_DEMO_MODE"] = "true"

from tracepilot import db  # noqa: E402
from tracepilot.api.app import create_app  # noqa: E402
from tracepilot.config import Settings, get_settings  # noqa: E402
from tracepilot.demo.seed import seed  # noqa: E402
from tracepilot.enums import JobKind  # noqa: E402
from tracepilot.jobs.worker import Worker  # noqa: E402
from tracepilot.models import Base  # noqa: E402


@pytest.fixture(scope="session")
def _schema() -> None:
    server = create_engine(_BASE_URL.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{_URL.database}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{_URL.database}"'))
    server.dispose()
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")


@pytest.fixture(autouse=True)
def database(request: pytest.FixtureRequest) -> None:
    if "unit" in request.path.name:
        return
    request.getfixturevalue("_schema")
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with db.transaction() as session:
        session.execute(text(f"TRUNCATE {tables} CASCADE"))
        seed(session, get_settings())


@pytest.fixture(scope="session")
def freightflow() -> Iterator[dict[str, Any]]:
    """The faulty demo app and its gateway, as separate processes on free ports."""
    ports = []
    for _ in range(2):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            ports.append(s.getsockname()[1])
    api, gateway = (f"http://127.0.0.1:{p}" for p in ports)
    env = {**os.environ, "FREIGHTFLOW_GATEWAY_URL": gateway}
    processes = [
        subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "--factory", target, "--port", str(port)],
            cwd=DEMO / directory,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for target, directory, port in (
            ("freightflow.app:create_app", "freightflow", ports[0]),
            ("gateway:create_app", "mock_gateway", ports[1]),
        )
    ]
    try:
        for url in (api, gateway):
            _wait_until_healthy(url)
        yield {"freightflow_url": api, "gateway_url": gateway}
    finally:
        for process in processes:
            process.terminate()
            process.wait(timeout=10)


def _wait_until_healthy(url: str) -> None:
    give_up = time.monotonic() + 20
    while True:
        try:
            httpx.get(f"{url}/internal/health", timeout=1).raise_for_status()
            return
        except httpx.HTTPError:
            if time.monotonic() > give_up:
                raise
            time.sleep(0.1)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        demo_mode=True,
        provider_backoff_seconds=0,
        freightflow_url="http://127.0.0.1:9",
        gateway_url="http://127.0.0.1:9",
    )


class Api:
    """HTTP client signed in as one of the demo users."""

    def __init__(self, client: TestClient, token: str) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {token}"}

    def get(self, path: str, status: int = 200, **params: Any) -> Any:
        return self._check(
            self._client.get(f"/api/v1{path}", headers=self._headers, params=params), status
        )

    def post(self, path: str, body: Any = None, status: int = 200) -> Any:
        return self._check(
            self._client.post(f"/api/v1{path}", headers=self._headers, json=body), status
        )

    def patch(self, path: str, body: Any, status: int = 200) -> Any:
        return self._check(
            self._client.patch(f"/api/v1{path}", headers=self._headers, json=body), status
        )

    @staticmethod
    def _check(response: Any, status: int) -> Any:
        assert response.status_code == status, response.text
        return response.json()


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def responder(client: TestClient) -> Api:
    return Api(client, "demo-responder-token")


@pytest.fixture
def reviewer(client: TestClient) -> Api:
    return Api(client, "demo-reviewer-token")


@pytest.fixture
def viewer(client: TestClient) -> Api:
    return Api(client, "demo-viewer-token")


def incident_body(**overrides: Any) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "project": "freightflow",
        "service": "shipment-api",
        "title": "Bookings time out",
        "severity": "high",
        "window_start": (now - timedelta(minutes=5)).isoformat(),
        "window_end": now.isoformat(),
        **overrides,
    }


@pytest.fixture
def run_jobs(settings: Settings) -> Callable[..., int]:
    """Process queued jobs in this process until none is due."""

    def run(**kwargs: Any) -> int:
        worker = Worker(list(JobKind), settings, **kwargs)
        count = 0
        while worker.run_once():
            count += 1
        return count

    return run
