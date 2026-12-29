# Build from the repository root: docker build -f backend/Dockerfile .
FROM python:3.12-slim AS deps
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim AS app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/backend PATH=/app/backend/.venv/bin:$PATH
WORKDIR /app/backend
COPY --from=deps /app/backend/.venv .venv
COPY backend/alembic.ini ./
COPY backend/migrations migrations
COPY backend/tracepilot tracepilot
COPY demo/freightflow /app/demo/freightflow
COPY evals /app/evals
USER 65534:65534
CMD ["uvicorn", "--factory", "tracepilot.api.app:create_app", "--host", "0.0.0.0", "--port", "8000"]

# The only image with a Docker client. It needs the Docker socket, which is equivalent to root on
# the host, so it runs nothing but patch validation and gets no provider credentials.
FROM app AS validator
COPY --from=docker:28-cli /usr/local/bin/docker /usr/local/bin/docker
USER root
CMD ["python", "-m", "tracepilot.jobs.worker", "--kinds", "validation"]
