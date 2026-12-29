# Image for executing candidate patches against FreightFlow. It contains the demo's dependencies
# and nothing else: no TracePilot code, no credentials.
FROM python:3.12-slim AS deps
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /deps
COPY demo/freightflow/pyproject.toml demo/freightflow/uv.lock ./
RUN uv sync --frozen --no-install-project

FROM python:3.12-slim
COPY --from=deps /deps/.venv /deps/.venv
COPY sandbox/run_tests.py /usr/local/lib/run_tests.py
ENV PYTHONDONTWRITEBYTECODE=1 PATH=/deps/.venv/bin:$PATH
USER 65534:65534
WORKDIR /work
ENTRYPOINT ["/deps/.venv/bin/python", "-B", "/usr/local/lib/run_tests.py"]
