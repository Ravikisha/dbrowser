# dbrowser backend image. Clients connect their Chrome extension to ws://<host>:8000/ext with their token.
#   docker build -t dbrowser .
#   docker run --rm -p 127.0.0.1:8000:8000 --env-file .env -v dbrowser-data:/data dbrowser
# The container listens on 0.0.0.0, so DB_API_TOKEN is REQUIRED (the server refuses to start without it).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DB_HEADLESS=1 DB_DATA_DIR=/data/state DB_TRACE_DIR=/data/traces \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app
# Install the project (the wheel bundles the Chrome extension as the dbrowser_extension package).
COPY pyproject.toml README.md LICENSE ./
COPY dbrowser ./dbrowser
COPY extension ./extension
# libatomic1: the Node driver Playwright ships with does not start without it on the slim image.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
RUN pip install . \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* /app/dbrowser /app/extension /app/build

# Run as an unprivileged user; /data holds state, traces and the replay cache.
RUN useradd --create-home --uid 10001 app && mkdir -p /data/state /data/traces && chown -R app:app /data
USER app
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

# Needs DB_API_TOKEN (admin token) and GEMINI_API_KEY in the environment. Clients get tokens via POST /admin/clients.
ENTRYPOINT ["dbrowser"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
