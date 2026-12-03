# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim-bookworm AS runtime

RUN groupadd -r mewhelp && useradd -r -g mewhelp mewhelp
WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY app ./app
COPY mcp_servers ./mcp_servers
COPY sql ./sql

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    ENV=production \
    AUTH_ENABLED=true

RUN mkdir -p /app/log /app/data && chown -R mewhelp:mewhelp /app
USER mewhelp

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
