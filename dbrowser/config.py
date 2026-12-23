"""Runtime configuration, read from environment variables (prefix DB_)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


async def post_with_retry(http, url: str, json: dict, headers: dict, attempts: int = 4):
    """POST that retries transient API errors (429 rate limit, 500/502/503/504 overload) with backoff."""
    import asyncio

    import httpx

    delay = 1.0
    for i in range(attempts):
        try:
            r = await http.post(url, json=json, headers=headers)
        except (httpx.TimeoutException, httpx.TransportError):
            if i == attempts - 1:
                raise
        else:
            if r.status_code not in (429, 500, 502, 503, 504) or i == attempts - 1:
                return r
            ra = r.headers.get("retry-after")
            if ra and ra.isdigit():
                delay = max(delay, min(float(ra), 20.0))
        await asyncio.sleep(delay)
        delay *= 2


def load_dotenv(path: str | Path = ".env") -> None:
    """Minimal .env loader (KEY=VALUE lines). Existing environment variables win."""
    p = Path(path)
    if not p.exists():
        p = Path(__file__).resolve().parent.parent / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv()


def _f(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _i(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


# (input, cached input, output) USD per 1M tokens, from AI Studio pricing (Dec 2026; 3.8-flash doubles Jan 1 2027).
LLM_PRICES = {
    "gemini-3.8-flash": (0.75, 0.075, 3.75),
    "gemini-3.5-flash-lite": (0.30, 0.03, 2.50),
}


@dataclass
class Prices:
    """USD per 1M tokens. Defaults are list prices noted in the research report (Dec 2026)."""

    decision_input: float = 0.10
    llm_input: float = 0.30
    llm_cached_input: float = 0.03
    llm_output: float = 2.50


@dataclass
class Config:
    api_key: str | None = field(default_factory=lambda: os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    api_base: str = field(
        default_factory=lambda: os.environ.get("DB_API_BASE", "https://generativelanguage.googleapis.com/v1beta")
    )
    decision_backend: str = field(default_factory=lambda: os.environ.get("DB_DECISION_BACKEND", "gemini"))
    decision_model: str = field(default_factory=lambda: os.environ.get("DB_DECISION_MODEL", "gemini-decision-1"))
    # Fallback/generative model: backend name (gemini, openai, or a registered one) and the model it should use.
    llm_backend: str = field(default_factory=lambda: os.environ.get("DB_LLM_BACKEND", "gemini"))
    llm_model: str = field(default_factory=lambda: os.environ.get("DB_LLM_MODEL", "gemini-3.5-flash-lite"))
    # OpenAI-compatible backend: base URL, key (may be empty for local servers), request timeout in seconds.
    llm_base_url: str = field(default_factory=lambda: os.environ.get("DB_LLM_BASE_URL", "https://api.openai.com/v1"))
    llm_api_key: str = field(default_factory=lambda: os.environ.get("DB_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or "")
    llm_timeout_s: float = field(default_factory=lambda: _f("DB_LLM_TIMEOUT", 120))
    # Sampling temperature for the openai backend. 0 keeps JSON extraction and action choice as repeatable as the server allows.
    llm_temperature: float = field(default_factory=lambda: _f("DB_LLM_TEMPERATURE", 0.0))

    # `claude` backends (Claude Code): model for the many small decisions, model for the harder fallback, time limit per call.
    claude_model: str = field(default_factory=lambda: os.environ.get("DB_CLAUDE_MODEL", "haiku"))
    claude_llm_model: str = field(default_factory=lambda: os.environ.get("DB_CLAUDE_LLM_MODEL", "sonnet"))
    claude_timeout_s: float = field(default_factory=lambda: _f("DB_CLAUDE_TIMEOUT", 90))

    # Gating thresholds (tune from calibration data).
    tau_target: float = field(default_factory=lambda: _f("DB_TAU_TARGET", 0.80))
    tau_done: float = field(default_factory=lambda: _f("DB_TAU_DONE", 0.85))
    tau_risk: float = field(default_factory=lambda: _f("DB_TAU_RISK", 0.60))

    top_k: int = field(default_factory=lambda: _i("DB_TOP_K", 30))
    top_k_first: int = field(default_factory=lambda: _i("DB_TOP_K_FIRST", 15))  # two-stage: ask about 15, then the next 15
    # Margin rule: act when p1 >= tau_margin_p1 and p1 - p2 >= tau_margin_gap, even below tau_target.
    tau_margin_p1: float = field(default_factory=lambda: _f("DB_TAU_MARGIN_P1", 0.55))
    tau_margin_gap: float = field(default_factory=lambda: _f("DB_TAU_MARGIN_GAP", 0.25))
    tau_answer: float = field(default_factory=lambda: _f("DB_TAU_ANSWER", 0.80))
    tau_scroll: float = field(default_factory=lambda: _f("DB_TAU_SCROLL", 0.50))
    # Token-saving switches. Each can be turned off (DB_OPT_<NAME>=0) to measure it in ablations.
    opt_dedupe: bool = field(default_factory=lambda: os.environ.get("DB_OPT_DEDUPE", "1") != "0")
    opt_answer_check: bool = field(default_factory=lambda: os.environ.get("DB_OPT_ANSWER_CHECK", "1") != "0")
    opt_short_lines: bool = field(default_factory=lambda: os.environ.get("DB_OPT_SHORT_LINES", "1") != "0")
    opt_two_stage: bool = field(default_factory=lambda: os.environ.get("DB_OPT_TWO_STAGE", "1") != "0")
    opt_margin: bool = field(default_factory=lambda: os.environ.get("DB_OPT_MARGIN", "1") != "0")
    opt_scroll_route: bool = field(default_factory=lambda: os.environ.get("DB_OPT_SCROLL_ROUTE", "1") != "0")
    opt_slim_fallback: bool = field(default_factory=lambda: os.environ.get("DB_OPT_SLIM_FALLBACK", "1") != "0")
    use_decision: bool = field(default_factory=lambda: os.environ.get("DB_USE_DECISION", "1") != "0")  # off = LLM-only baseline
    use_computer_use: bool = field(default_factory=lambda: os.environ.get("DB_COMPUTER_USE", "1") != "0")
    max_task_cost_usd: float = field(default_factory=lambda: _f("DB_MAX_TASK_COST", 0.25))
    opt_page_text: bool = field(default_factory=lambda: os.environ.get("DB_OPT_PAGE_TEXT", "1") != "0")
    opt_no_dup_list: bool = field(default_factory=lambda: os.environ.get("DB_OPT_NO_DUP_LIST", "1") != "0")
    opt_jump: bool = field(default_factory=lambda: os.environ.get("DB_OPT_JUMP", "1") != "0")
    opt_verify_done: bool = field(default_factory=lambda: os.environ.get("DB_OPT_VERIFY_DONE", "1") != "0")
    opt_cache: bool = field(default_factory=lambda: os.environ.get("DB_OPT_CACHE", "1") != "0")
    max_steps: int = field(default_factory=lambda: _i("DB_MAX_STEPS", 25))
    history_len: int = field(default_factory=lambda: _i("DB_HISTORY_LEN", 6))

    # Screenshot policy: only sent when the router asks for vision.
    screenshot_max_width: int = field(default_factory=lambda: _i("DB_SHOT_MAX_W", 1024))
    screenshot_resolution: str = field(default_factory=lambda: os.environ.get("DB_SHOT_RES", "low"))

    settle_quiet_ms: int = field(default_factory=lambda: _i("DB_SETTLE_QUIET_MS", 300))
    settle_cap_ms: int = field(default_factory=lambda: _i("DB_SETTLE_CAP_MS", 3000))

    headless: bool = field(default_factory=lambda: os.environ.get("DB_HEADLESS", "1") != "0")
    # Watch mode: outline + label the target element before each action, pause so a human can follow.
    show_actions: bool = field(default_factory=lambda: os.environ.get("DB_SHOW", "0") == "1")
    show_delay_ms: int = field(default_factory=lambda: _i("DB_SHOW_DELAY_MS", 700))
    # Persistent Chrome profile (keeps logins). Empty = isolated throwaway contexts per task.
    profile_dir: str = field(default_factory=lambda: os.environ.get("DB_PROFILE_DIR", ""))
    # Record a video of each isolated task context (for demos and bug reports): DB_RECORD_VIDEO_DIR=/some/dir
    record_video_dir: str | None = field(default_factory=lambda: os.environ.get("DB_RECORD_VIDEO_DIR") or None)
    viewport_w: int = 1280
    viewport_h: int = 800

    # Optional shared secret: required as x-db-token header (HTTP) and in the extension hello.
    api_token: str = field(default_factory=lambda: os.environ.get("DB_API_TOKEN", ""))
    data_dir: str = field(default_factory=lambda: os.environ.get("DB_DATA_DIR", "data"))  # clients, workflows, schedules
    approval_timeout_s: float = field(default_factory=lambda: _f("DB_APPROVAL_TIMEOUT_S", 600))
    trace_dir: str = field(default_factory=lambda: os.environ.get("DB_TRACE_DIR", "traces"))
    # Mask secrets / personal data in traces, the job log and stored runs (DB_REDACT=0 turns it off).
    redact: bool = field(
        default_factory=lambda: os.environ.get("DB_REDACT", "1").strip().lower() not in ("0", "false", "no", "off")
    )
    # Delete traces / job log entries / stored runs older than this many days at startup (0 = keep forever).
    trace_retention_days: float = field(default_factory=lambda: _f("DB_TRACE_RETENTION_DAYS", 0))
    prices: Prices | None = None

    def __post_init__(self) -> None:
        if self.prices is None:
            # Claude Code runs on a Claude login, not per-token billing here: show $0 instead of a wrong number.
            on_claude = (self.decision_backend or "").strip().lower() == "claude"
            self.prices = Prices(0.0 if on_claude else 0.10, *self._llm_prices())

    def _llm_prices(self) -> tuple[float, float, float]:
        """(input, cached input, output) USD per 1M tokens for the fallback model.
        DB_LLM_PRICE_IN / DB_LLM_PRICE_OUT override; other backends default to 0 (cost shows $0, never a wrong number)."""
        p_in, p_out = os.environ.get("DB_LLM_PRICE_IN"), os.environ.get("DB_LLM_PRICE_OUT")
        if p_in is not None or p_out is not None:
            i, o = _f("DB_LLM_PRICE_IN", 0.0), _f("DB_LLM_PRICE_OUT", 0.0)
            return (i, _f("DB_LLM_PRICE_CACHED", i), o)
        if (self.llm_backend or "gemini").strip().lower() != "gemini":
            return (0.0, 0.0, 0.0)
        return LLM_PRICES.get(self.llm_model, LLM_PRICES["gemini-3.8-flash"])
