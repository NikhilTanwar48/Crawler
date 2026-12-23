FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CONFIG_PATH=/app/config.yaml \
    WORKFLOW_DB=/data/workflow.db \
    TRACE_PATH=/data/traces.jsonl

COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt

COPY config.yaml .
COPY src ./src
COPY api ./api

EXPOSE 8000
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
