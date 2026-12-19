# dbrowser doctor

`dbrowser doctor` checks your setup and prints one line per check with a fix hint.

```bash
dbrowser doctor                 # offline, costs nothing
dbrowser doctor --online        # also makes one real Decisions API call
dbrowser doctor --json          # machine-readable
dbrowser doctor --skip-launch   # do not start Chromium
dbrowser doctor --host 0.0.0.0  # check the token rule for the host you plan to serve on
```

Exit code is 1 if any check is FAIL, otherwise 0. WARN does not fail the run.

| Check | PASS when | Fix when it fails |
| --- | --- | --- |
| python | 3.11 or newer | Install a newer Python. |
| packages | playwright, fastapi, uvicorn, httpx, pydantic, Pillow, mcp import | `pip install -U dbrowser` |
| llm backend | `DB_LLM_BACKEND` names a known backend. gemini: `GEMINI_API_KEY` or `GOOGLE_API_KEY` is set (only the length is shown, never the key). openai: a key is set unless `DB_LLM_BASE_URL` points at localhost; with `--online` the base URL must answer `GET /models` | Put the key in `.env`, or fix `DB_LLM_BASE_URL`. See [pluggable LLM](pluggable-llm.md). |
| chromium | Playwright Chromium is installed and launches headless | `python -m playwright install --with-deps chromium` |
| extension | `manifest.json` is valid MV3 and the service worker file exists | Reinstall, or use the repo's `extension/` folder. |
| port | port 8000 is free, or a dbrowser backend answers `/health` there (WARN if another program holds it) | Use `--port`. |
| .env | a `.env` file is found (WARN if not) | Copy `.env.example`. |
| api token | `DB_API_TOKEN` is set when the host is not localhost | Set it in `.env`. |
| decisions api | only with `--online` and the gemini decision backend: one call returns answers | Check the key, `DB_API_BASE`, and API access. |

Sample JSON:

```json
{"ok": false, "checks": [{"name": "api key", "status": "FAIL", "detail": "GEMINI_API_KEY is not set", "hint": "..."}]}
```
