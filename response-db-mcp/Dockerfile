FROM python:3.12-slim AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-python-downloads --no-cache

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    SAFETALK_HOST=0.0.0.0 SAFETALK_PORT=8002 \
    RESPONSE_DB_PATH=/app/data/db.xlsx \
    RESPONSE_SUMMARY_PATH=/app/cache/action_summary.json
COPY --from=dependencies /app/.venv /app/.venv
COPY budget.py server.py repository.py schemas.py ./
COPY data/ /app/data/
RUN mv /app/data/SafeTalk_*_DB_87.xlsx /app/data/db.xlsx
RUN mkdir /app/cache && chown 10001:10001 /app/cache
USER 10001:10001
EXPOSE 8002
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD ["python", "-c", "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['SAFETALK_PORT']+'/health', timeout=3).close()"]
CMD ["/app/.venv/bin/python", "-m", "server"]
