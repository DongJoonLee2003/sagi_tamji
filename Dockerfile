FROM python:3.12-slim

WORKDIR /app

COPY fraud-db-mcp/requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY fraud-db-mcp/server.py .

ENV PORT=8000

EXPOSE 8000

CMD ["python", "server.py"]
