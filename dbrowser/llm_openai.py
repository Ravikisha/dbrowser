"""OpenAI-compatible Chat Completions backend for the generative fallback.

Works with OpenAI, OpenRouter, Together, Groq and local servers (Ollama, LM Studio, llama.cpp, vLLM):

    DB_LLM_BACKEND=openai DB_LLM_BASE_URL=http://localhost:11434/v1 DB_LLM_MODEL=llama3.1

Capabilities: JSON output, tool calling (action choice), vision input. No Computer Use route: the agent
sees no `computer_use_action` and falls back to the element list + `next_action`.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import time

import httpx

from .actions import Action
from .config import Config
from .generative import SLOT_PROMPT_FEWSHOT, SYSTEM, TOOLS, JSONResult, LLMResult, call_to_action

JSON_SYSTEM = "Reply with a single valid JSON value and nothing else (no prose, no code fences)."
MAX_RETRY_AFTER_S = 20.0


def openai_tools() -> list[dict]:
    return [{"type": "function", "function": t} for t in TOOLS]


def extract_json(text: str):
    """Parse JSON from model text: plain, fenced, or embedded in prose. Returns {} when nothing parses."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            pass
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch in "{[":
            try:
                return dec.raw_decode(text[i:])[0]
            except json.JSONDecodeError:
                continue
    return {}


def _text_to_call(text: str) -> tuple[str, dict] | None:
    """Models without native tool calling sometimes answer with {"name": ..., "arguments": {...}} as text."""
    data = extract_json(text)
    if isinstance(data, dict):
        name = data.get("name") or data.get("tool") or data.get("function")
        args = data.get("arguments", data.get("args", data.get("parameters", {})))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        if isinstance(name, str) and name in {t["name"] for t in TOOLS} and isinstance(args, dict):
            return name, args
    return None


class OpenAILLM:
    capabilities = frozenset({"json", "tools", "vision"})  # no "computer_use"
    slot_prompt = SLOT_PROMPT_FEWSHOT  # small and local models need worked examples to extract form values

    def __init__(self, cfg: Config, client: httpx.AsyncClient | None = None):
        self.cfg = cfg
        self.model = cfg.llm_model
        self.base_url = (cfg.llm_base_url or "https://api.openai.com/v1").rstrip("/")
        self._key = cfg.llm_api_key or ""
        self._http = client or httpx.AsyncClient(timeout=cfg.llm_timeout_s)
        self._tool_choice: str = "required"  # downgraded to "auto" if the server rejects it
        self._json_mode = True  # switched off if the server rejects response_format

    # ------------------------------------------------------------------ plumbing
    def _scrub(self, s: str) -> str:
        return s.replace(self._key, "***") if self._key else s

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self._key:
            h["Authorization"] = f"Bearer {self._key}"
        return h

    async def _post(self, body: dict) -> httpx.Response:
        """POST /chat/completions. One retry on 429 (honours Retry-After). Errors never include the key."""
        url = f"{self.base_url}/chat/completions"
        for attempt in (0, 1):
            try:
                r = await self._http.post(url, json=body, headers=self._headers())
            except httpx.TimeoutException:
                raise RuntimeError(
                    f"LLM request to {self.base_url} timed out after {self.cfg.llm_timeout_s:.0f}s "
                    "(raise DB_LLM_TIMEOUT for slow local models)"
                ) from None
            except httpx.HTTPError as e:
                raise RuntimeError(
                    f"cannot reach LLM server at {self.base_url} ({type(e).__name__}); check DB_LLM_BASE_URL and that the server is running"
                ) from None
            if r.status_code == 429 and attempt == 0:
                ra = r.headers.get("retry-after", "")
                try:
                    delay = float(ra)
                except ValueError:
                    delay = 2.0
                await asyncio.sleep(min(max(delay, 0.0), MAX_RETRY_AFTER_S))
                continue
            return r
        return r  # pragma: no cover

    def _error(self, r: httpx.Response) -> RuntimeError:
        code = r.status_code
        detail = self._scrub(r.text[:300]).strip()
        if code in (401, 403):
            hint = "authentication failed: check DB_LLM_API_KEY (or OPENAI_API_KEY)"
        elif code == 404:
            hint = f"not found: check DB_LLM_BASE_URL ({self.base_url}) and DB_LLM_MODEL ({self.model})"
        elif code == 429:
            hint = "rate limited (retried once): slow down or use another model/provider"
        else:
            hint = "request failed"
        return RuntimeError(f"LLM chat completions {code}: {hint}. {detail}")

    async def _chat(self, body: dict) -> tuple[dict, float]:
        t0 = time.perf_counter()
        r = await self._post(body)
        if r.status_code == 400:
            low = r.text.lower()
            if "tool_choice" in body and ("tool_choice" in low or "required" in low) and body["tool_choice"] != "auto":
                self._tool_choice = "auto"
                body = {**body, "tool_choice": "auto"}
                r = await self._post(body)
            elif "response_format" in body and ("response_format" in low or "json" in low):
                self._json_mode = False
                body = {k: v for k, v in body.items() if k != "response_format"}
                r = await self._post(body)
        latency = (time.perf_counter() - t0) * 1000
        if r.status_code >= 400:
            raise self._error(r)
        try:
            return r.json(), latency
        except ValueError:
            raise RuntimeError(f"LLM server returned a non-JSON body: {self._scrub(r.text[:200])}") from None

    @staticmethod
    def _usage(data: dict) -> tuple[int, int, int]:
        u = data.get("usage") or {}
        cached = int((u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0)
        return int(u.get("prompt_tokens", 0) or 0), int(u.get("completion_tokens", 0) or 0), cached

    @staticmethod
    def _message(data: dict) -> dict:
        return ((data.get("choices") or [{}])[0].get("message")) or {}

    # ------------------------------------------------------------------ LLMBackend
    def build_body(self, prompt: str, screenshot: bytes | None) -> dict:
        content: list | str = prompt
        if screenshot:
            uri = "data:image/jpeg;base64," + base64.b64encode(screenshot).decode()
            content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": uri}}]
        return {
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
            "tools": openai_tools(),
            "tool_choice": self._tool_choice,
            "temperature": self.cfg.llm_temperature,
        }

    async def next_action(self, prompt: str, screenshot: bytes | None = None) -> LLMResult:
        data, latency = await self._chat(self.build_body(prompt, screenshot))
        msg = self._message(data)
        action = Action(kind="fail", answer="no function call returned", source="llm")
        calls = msg.get("tool_calls") or []
        parsed: tuple[str, dict] | None = None
        if calls:
            fn = calls[0].get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            parsed = (fn.get("name", ""), args if isinstance(args, dict) else {})
        else:
            parsed = _text_to_call(msg.get("content") or "")
        if parsed:
            try:
                action = call_to_action(*parsed)
            except (KeyError, ValueError, TypeError):
                action = Action(kind="fail", answer=f"malformed arguments for {parsed[0]!r}", source="llm")
        pin, pout, cached = self._usage(data)
        return LLMResult(
            action=action, input_tokens=pin, image_tokens=0, cached_tokens=cached, output_tokens=pout, latency_ms=latency
        )

    async def complete_json(self, prompt: str) -> JSONResult:
        body: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": JSON_SYSTEM}, {"role": "user", "content": prompt}],
            "temperature": self.cfg.llm_temperature,
        }
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        data, latency = await self._chat(body)
        parsed = extract_json(self._message(data).get("content") or "")
        pin, pout, cached = self._usage(data)
        return JSONResult(parsed, pin, pout, cached, latency)

    async def aclose(self) -> None:
        await self._http.aclose()
