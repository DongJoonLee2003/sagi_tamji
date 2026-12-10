FROM python:3.12-slim AS base
WORKDIR /app

FROM base AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-python-downloads --no-cache

FROM base AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SAFETALK_HOST=0.0.0.0 \
    SAFETALK_PORT=8000

COPY --from=dependencies /app/.venv /app/.venv
COPY budget.py config.py schemas.py server.py ./
COPY providers/ ./providers/
COPY services/ ./services/
COPY tools/ ./tools/

USER 10001:10001
EXPOSE 8000
CMD ["/app/.venv/bin/python", "-m", "server"]
