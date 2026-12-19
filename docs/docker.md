# Docker

The image runs the dbrowser backend and web UI with headless Chromium for the built-in browser.

```bash
cp .env.example .env        # set GEMINI_API_KEY and DB_API_TOKEN
docker compose up --build   # UI at http://127.0.0.1:8000/
```

Or without compose:

```bash
docker build -t dbrowser .
docker run --rm -p 127.0.0.1:8000:8000 --env-file .env -v dbrowser-data:/data dbrowser
```

## Required settings

| Variable | Why |
| --- | --- |
| `GEMINI_API_KEY` | Decision and fallback models. |
| `DB_API_TOKEN` | **Required.** The container listens on `0.0.0.0`, and `dbrowser serve` refuses to start on a non-local host without a token, because anyone who can reach the port could drive the connected browsers. |

Without the token the container exits at once with:

```
Refusing to serve on 0.0.0.0 without DB_API_TOKEN: ...
```

## What the image does

- Base `python:3.12-slim`, project installed with `pip install .`, Playwright Chromium with system dependencies.
- Runs as the unprivileged user `app` (uid 10001). Working directory and state live in the `/data` volume
  (`/data/state` for clients and workflows, `/data/traces` for traces and the replay cache).
- Entrypoint is `dbrowser`, default command `serve --host 0.0.0.0 --port 8000`. Any other command works too:
  `docker run --rm dbrowser doctor --skip-launch`.
- Healthcheck calls `GET /health` every 30 seconds.

## Ports and exposure

`docker-compose.yml` publishes `127.0.0.1:8000`, so only your machine can reach it. If you expose it to a network, keep
`DB_API_TOKEN` set, give each client its own token (`POST /admin/clients`) and put a TLS-terminating proxy in front.
The Chrome extension connects to `ws://HOST:8000/ext`, or `wss://` behind TLS.

## Published image

Tags `v*` publish `ghcr.io/ravikisha/dbrowser:<version>` and `:latest` through `.github/workflows/docker.yml`.
Pull requests only build the image and smoke-test it; nothing is pushed.

## Limits

The built-in headless browser cannot use your logged-in Chrome. For that, run the backend anywhere and connect the
Chrome extension to it.
