# dbrowser backend. Clients connect their Chrome extension to ws://<host>:8000/ext with their token.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    DB_HEADLESS=1 DB_DATA_DIR=/data/state DB_TRACE_DIR=/data/traces \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app
COPY pyproject.toml README.md ./
COPY dbrowser ./dbrowser
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && pip install . && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 10001 app && mkdir -p /data && chown -R app /data
USER app
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
# Hosted mode: set DB_API_TOKEN (admin token). Clients get tokens via POST /admin/clients.
CMD ["python", "-m", "dbrowser.cli", "serve", "--host", "0.0.0.0", "--port", "8000"]
