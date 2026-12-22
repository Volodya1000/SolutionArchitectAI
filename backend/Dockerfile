FROM python:3.13.9-slim@sha256:326df678c20c78d465db501563f3492d17c42a4afe33a1f2bf5406a1d56b0e86 AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d /uv /bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 PYTHONUNBUFFERED=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/.python-version backend/alembic.ini ./
RUN --mount=type=secret,id=proxy_ca \
    if [ -s /run/secrets/proxy_ca ]; then export SSL_CERT_FILE=/run/secrets/proxy_ca; fi; \
    uv sync --locked --no-dev --no-install-project \
    && mkdir -p /data/git /data/files && chmod -R g=u /data /app \
    && install -d -m 0700 -o 10001 -g 0 /data/providers /data/provider-keys
COPY backend/src ./src
COPY tools/__init__.py tools/diagram_demo.py tools/diagram_demo_model.py tools/design_demo.py tools/design_demo_model.py tools/llm_smoke.py /app/tools/
COPY tools/design_demo_data /app/tools/design_demo_data
RUN --mount=type=secret,id=proxy_ca \
    if [ -s /run/secrets/proxy_ca ]; then export SSL_CERT_FILE=/run/secrets/proxy_ca; fi; \
    uv sync --locked --no-dev && chmod -R g=u /app
ENV PATH="/app/backend/.venv/bin:$PATH" SAA_CONFIG_ROOT=/app
USER 10001:0
CMD ["python", "-m", "solution_architect_ai.di.container"]

FROM base AS test
USER 0
RUN --mount=type=secret,id=proxy_ca \
    if [ -s /run/secrets/proxy_ca ]; then export SSL_CERT_FILE=/run/secrets/proxy_ca; fi; \
    uv sync --locked
COPY backend/tests ./tests
COPY backend/test_helpers ./test_helpers
COPY backend/.importlinter backend/.flake8 ./
COPY tools /app/tools
WORKDIR /app
USER 10001:0
