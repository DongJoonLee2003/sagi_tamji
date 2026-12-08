
FROM python:3.12-slim

WORKDIR /app

COPY . /build

RUN if [ -d /build/fraud-db-mcp ]; then \
    cp /build/fraud-db-mcp/requirements.txt /app/ && \
    cp /build/fraud-db-mcp/server.py /app/; \
    else \
    cp /build/requirements.txt /app/ && \
    cp /build/server.py /app/; \
    fi

RUN pip install --no-cache-dir -r requirements.txt \
    && rm -rf /build

ENV PORT=8000

EXPOSE 8000

CMD ["python", "server.py"]
