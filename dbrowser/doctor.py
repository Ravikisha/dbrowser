"""`dbrowser doctor`: diagnose the most common setup problems. Offline by default."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
REQUIRED_MODULES = {
    "playwright": "playwright",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "httpx": "httpx",
    "pydantic": "pydantic",
    "PIL": "Pillow",
    "mcp": "mcp",
}


@dataclass
class Result:
    name: str
    status: str
    detail: str
    hint: str = ""


def check_python() -> Result:
    v = sys.version_info
    ver = f"{v[0]}.{v[1]}.{v[2]}"
    if (v[0], v[1]) >= (3, 11):
        return Result("python", PASS, f"Python {ver}")
    return Result("python", FAIL, f"Python {ver} is too old", "Install Python 3.11 or newer.")


def check_packages() -> Result:
    missing = [pip for mod, pip in REQUIRED_MODULES.items() if importlib.util.find_spec(mod) is None]
    if not missing:
        return Result("packages", PASS, "all required packages import")
    return Result("packages", FAIL, "missing: " + ", ".join(missing), "Run: pip install -U dbrowser")


def _llm_backend_name() -> str:
    return (os.environ.get("DB_LLM_BACKEND") or "gemini").strip().lower()


def check_llm_backend(online: bool = False) -> Result:
    """The configured generative (fallback) backend: known name, key present when it needs one, and with
    --online the OpenAI-compatible base URL answers."""
    from .config import Config
    from .generative import available_llm_backends

    name = _llm_backend_name()
    if name not in available_llm_backends():
        return Result(
            "llm backend",
            FAIL,
            f"unknown DB_LLM_BACKEND {name!r}",
            "Available: " + ", ".join(available_llm_backends()) + ". See docs/pluggable-llm.md.",
        )
    if name == "gemini":
        r = check_api_key()
        return Result("llm backend", r.status, "gemini: " + r.detail, r.hint)
    if name == "openai":
        cfg = Config()
        local = _is_local_url(cfg.llm_base_url)
        base = f"openai-compatible at {cfg.llm_base_url}, model {cfg.llm_model}"
        if not cfg.llm_api_key and not local:
            return Result(
                "llm backend",
                FAIL,
                f"{base}: no API key",
                "Set DB_LLM_API_KEY (or OPENAI_API_KEY). Local servers (Ollama, LM Studio) do not need one.",
            )
        key_note = "key set" if cfg.llm_api_key else "no key (local server)"
        if online:
            err = _probe_openai(cfg)
            if err:
                return Result(
                    "llm backend", FAIL, f"{base}: {err}", "Check DB_LLM_BASE_URL, DB_LLM_API_KEY and that the server is running."
                )
            return Result("llm backend", PASS, f"{base}, {key_note}, reachable")
        return Result("llm backend", PASS, f"{base}, {key_note} (reachability not tested, use --online)")
    if name == "claude":
        from .claude_code import find_claude

        if not find_claude():
            return Result("llm backend", FAIL, "the `claude` command was not found", "Install Claude Code or set DB_CLAUDE_BIN.")
        return Result("llm backend", PASS, "Claude Code found (sign-in not tested)")
    return Result("llm backend", PASS, f"custom backend {name!r} (not checked)")


def _is_local_url(url: str) -> bool:
    from urllib.parse import urlparse

    host = (urlparse(url).hostname or "").lower()
    return host in LOCAL_HOSTS or host == "host.docker.internal"


def _probe_openai(cfg, timeout: float = 5.0) -> str:
    """GET {base}/models. Returns "" when the server answers, else a short error (never includes the key)."""
    req = urllib.request.Request(cfg.llm_base_url.rstrip("/") + "/models")
    if cfg.llm_api_key:
        req.add_header("Authorization", f"Bearer {cfg.llm_api_key}")
    try:
        urllib.request.urlopen(req, timeout=timeout).close()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return f"server answered HTTP {e.code} (key rejected)"
        return "" if e.code == 404 else f"server answered HTTP {e.code}"  # 404: no /models route, but it is up
    except Exception as e:
        return f"not reachable ({type(e).__name__})"
    return ""


def check_api_key() -> Result:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    if key:
        return Result("api key", PASS, f"set ({len(key)} chars)")
    return Result(
        "api key",
        FAIL,
        "GEMINI_API_KEY is not set",
        "Get a key at https://aistudio.google.com/apikey and put GEMINI_API_KEY=... in .env",
    )


def _launch_chromium() -> str:
    """Start headless Chromium once and return its version. Raises on failure."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, timeout=20_000)
        try:
            return b.version
        finally:
            b.close()


def check_chromium(launch: bool = True) -> Result:
    hint = "Run: python -m playwright install chromium"
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            exe = Path(p.chromium.executable_path)
    except Exception as e:
        return Result("chromium", FAIL, f"Playwright unavailable: {type(e).__name__}", hint)
    if not exe.exists():
        return Result("chromium", FAIL, "Playwright Chromium is not installed", hint)
    if not launch:
        return Result("chromium", PASS, "installed (launch test skipped)")
    try:
        return Result("chromium", PASS, f"installed, headless launch ok (v{_launch_chromium()})")
    except Exception as e:
        return Result(
            "chromium",
            FAIL,
            f"installed but cannot launch: {type(e).__name__}",
            "Run: python -m playwright install --with-deps chromium",
        )


def check_extension() -> Result:
    from .paths import extension_dir

    d = extension_dir()
    mf = d / "manifest.json"
    hint = "Reinstall dbrowser, or use the extension/ folder from the repository."
    if not mf.is_file():
        return Result("extension", FAIL, f"manifest.json not found in {d}", hint)
    try:
        m = json.loads(mf.read_text(encoding="utf-8"))
        sw = m["background"]["service_worker"]
        problems = []
        if m.get("manifest_version") != 3:
            problems.append("manifest_version is not 3")
        if not m.get("version"):
            problems.append("no version")
        if not (d / sw).is_file():
            problems.append(f"missing {sw}")
    except (ValueError, KeyError, TypeError) as e:
        return Result("extension", FAIL, f"manifest invalid ({type(e).__name__})", hint)
    if problems:
        return Result("extension", FAIL, "; ".join(problems), hint)
    return Result("extension", PASS, f"v{m['version']} at {d}")


def _http_get(url: str, timeout: float = 2.0) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def check_port(port: int = 8000, host: str = "127.0.0.1") -> Result:
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "") else host
    with socket.socket(socket.AF_INET6 if ":" in probe_host else socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.0)
        busy = s.connect_ex((probe_host, port)) == 0
    if not busy:
        return Result("port", PASS, f"port {port} is free")
    h = _http_get(f"http://{probe_host}:{port}/health")
    if h and h.get("ok"):
        return Result("port", PASS, f"dbrowser backend is running on port {port}")
    return Result("port", WARN, f"port {port} is in use by another program", "Stop it, or start dbrowser with --port <other>.")


def check_env_file() -> Result:
    for p in (Path(".env"), Path(__file__).resolve().parent.parent / ".env"):
        if p.is_file():
            return Result(".env", PASS, f"found {p.resolve()}")
    return Result(".env", WARN, "no .env file found", "Copy .env.example to .env and fill it in (or export the variables).")


def check_token(host: str = "127.0.0.1") -> Result:
    token = os.environ.get("DB_API_TOKEN", "")
    if host in LOCAL_HOSTS:
        state = f"set ({len(token)} chars)" if token else "not set (optional on localhost)"
        return Result("api token", PASS, state)
    if token:
        return Result("api token", PASS, f"set ({len(token)} chars), host {host}")
    return Result(
        "api token",
        FAIL,
        f"DB_API_TOKEN is not set but host is {host}",
        "Set DB_API_TOKEN in .env, or serve on 127.0.0.1. `serve` refuses to start without it.",
    )


async def probe_decision(cfg):
    """One real Decisions API call (shared with `probe-decision`). Returns the DecisionResponse."""
    from .decision import GeminiDecisionClient, Question, text_block

    c = GeminiDecisionClient(cfg)
    try:
        return await c.decide(
            [text_block('TASK: search for laptops\nElements:\n[1] link "Home"\n[2] searchbox "Search"\n[3] button "Go"')],
            {
                "target": Question(
                    "choice",
                    "Which element should be used next?",
                    {"e1": "link Home", "e2": "searchbox Search", "e3": "button Go"},
                ),
                "done": Question("noul", "Is the task complete?"),
            },
        )
    finally:
        await c.aclose()


def check_decisions_api() -> Result:
    from .config import Config

    cfg = Config()
    if not cfg.api_key:
        return Result("decisions api", FAIL, "cannot test without an API key", "Set GEMINI_API_KEY first.")
    try:
        resp = asyncio.run(probe_decision(cfg))
    except Exception as e:
        return Result(
            "decisions api",
            FAIL,
            f"call failed: {str(e)[:160]}",
            "Check the key, DB_API_BASE and that your account has access to the Decisions API.",
        )
    if "target" not in resp.answers:
        return Result("decisions api", FAIL, "response had no answers", "Check DB_DECISION_MODEL.")
    return Result("decisions api", PASS, f"ok, {resp.latency_ms:.0f} ms, {resp.input_tokens} input tokens")


def run_checks(online: bool = False, launch: bool = True, host: str = "127.0.0.1", port: int = 8000) -> list[Result]:
    """Run every check in order and return the results."""
    out = [
        check_python(),
        check_packages(),
        check_llm_backend(online),
        check_chromium(launch),
        check_extension(),
        check_port(port, host),
        check_env_file(),
        check_token(host),
    ]
    if online:
        if (os.environ.get("DB_DECISION_BACKEND") or "gemini").strip().lower() == "gemini":
            out.append(check_decisions_api())
        else:
            out.append(Result("decisions api", PASS, "skipped (decision backend is not gemini)"))
    return out


def format_text(results: list[Result]) -> str:
    lines = []
    for r in results:
        lines.append(f"[{r.status}] {r.name}: {r.detail}")
        if r.hint and r.status != PASS:
            lines.append(f"       fix: {r.hint}")
    fails = sum(r.status == FAIL for r in results)
    warns = sum(r.status == WARN for r in results)
    lines.append(f"\n{len(results) - fails - warns} passed, {warns} warnings, {fails} failed")
    return "\n".join(lines)


def main(online: bool = False, as_json: bool = False, launch: bool = True, host: str = "127.0.0.1", port: int = 8000) -> int:
    """Print the report and return the process exit code (1 if any check failed)."""
    results = run_checks(online, launch, host, port)
    failed = any(r.status == FAIL for r in results)
    if as_json:
        print(json.dumps({"ok": not failed, "checks": [asdict(r) for r in results]}, indent=2))
    else:
        print(format_text(results))
    return 1 if failed else 0
