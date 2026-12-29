# Build from the repository root: docker build -f demo/Dockerfile .
FROM python:3.12-slim
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
COPY demo/freightflow/pyproject.toml demo/freightflow/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY demo/freightflow/freightflow freightflow
COPY demo/mock_gateway/gateway.py ./
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH=/app/.venv/bin:$PATH
USER 65534:65534
CMD ["uvicorn", "--factory", "freightflow.app:create_app", "--host", "0.0.0.0", "--port", "8100"]
