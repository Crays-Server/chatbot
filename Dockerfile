FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 JSON_LOGS=true
WORKDIR /app
COPY requirements.txt requirements-aws.txt constraints.txt ./
RUN pip install --no-cache-dir -c constraints.txt -r requirements-aws.txt \
    && useradd --create-home --uid 10001 calendar
COPY calendar_chat ./calendar_chat
COPY calendar_db ./calendar_db
COPY migrations ./migrations
COPY scripts ./scripts
COPY alembic.ini ./
RUN mkdir -p /app/.local/documents && chown -R calendar:calendar /app/.local
USER calendar
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=30s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"
CMD ["python", "-m", "uvicorn", "calendar_chat.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]
