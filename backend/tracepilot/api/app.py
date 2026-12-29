import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from tracepilot import db
from tracepilot.api import metrics
from tracepilot.api.routes import evaluations, incidents, investigations, patches, system
from tracepilot.api.schemas import ErrorResponse, HealthOut
from tracepilot.config import get_settings
from tracepilot.errors import AppError
from tracepilot.logs import configure_logging, correlation_id

logger = logging.getLogger("tracepilot.api")
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _error(status: int, code: str, message: str) -> JSONResponse:
    body = {"code": code, "message": message, "correlation_id": correlation_id.get()}
    return JSONResponse({"error": body}, status)


def create_app() -> FastAPI:
    configure_logging(get_settings().log_level)
    errors: dict[int | str, dict[str, Any]] = {
        status: {"model": ErrorResponse} for status in (400, 401, 403, 404, 409, 422)
    }
    app = FastAPI(title="TracePilot API", version="0.1.0", responses=errors)

    @app.middleware("http")
    async def observe(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        supplied = request.headers.get("x-correlation-id", "")
        request_id = supplied if _VALID_ID.match(supplied) else uuid.uuid4().hex
        correlation_id.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled error")
            response = _error(500, "internal_error", "an unexpected error occurred")
        elapsed = time.perf_counter() - started
        route = getattr(request.scope.get("route"), "path", "unmatched")
        metrics.http_requests.labels(request.method, route, response.status_code).observe(elapsed)
        logger.info(
            "request",
            extra={
                "method": request.method,
                "route": route,
                "status": response.status_code,
                "duration_ms": round(elapsed * 1000, 1),
            },
        )
        response.headers["x-correlation-id"] = request_id
        return response

    @app.exception_handler(AppError)
    def app_error(_: Request, exc: AppError) -> JSONResponse:
        return _error(exc.status, exc.code, exc.message)

    @app.exception_handler(HTTPException)
    def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        problems = [f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in exc.errors()]
        return _error(422, "validation_error", "; ".join(problems))

    @app.get("/health", tags=["system"])
    def health() -> HealthOut:
        """The process is alive."""
        return HealthOut(status="ok")

    @app.get("/ready", tags=["system"], response_model=HealthOut)
    def ready() -> HealthOut | JSONResponse:
        """The database is reachable and migrated."""
        try:
            with db.transaction() as session:
                session.execute(text("SELECT version_num FROM alembic_version")).one()
        except SQLAlchemyError:
            return _error(503, "not_ready", "the database is not reachable or not migrated")
        return HealthOut(status="ready")

    @app.get("/metrics", include_in_schema=False)
    def prometheus() -> Response:
        return Response(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    for module in (system, incidents, investigations, patches, evaluations):
        app.include_router(module.router, prefix="/api/v1")
    return app
