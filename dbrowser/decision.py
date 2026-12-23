"""Gemini Decisions API client (model gemini-decision-1).

Request/response shape follows Google's launch blog (Nov 2026) plus a third-party guide; there is
no official API reference page yet, so the wire format is isolated here. Verify with
`python -m dbrowser.cli probe-decision` once GEMINI_API_KEY is set.

    POST {base}/decisions   header x-goog-api-key
    {"model": ..., "input": [content blocks], "questions": {name: {type, instructions, criteria?}}}
    -> {"answers": {name: {type, confidence, noul|choice|score, probabilities?}}, "usage": {...}}
"""

from __future__ import annotations

import base64
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from .config import Config, post_with_retry


@dataclass
class Question:
    type: str  # "noul" | "choice" | "score"
    instructions: str
    criteria: dict[str, str] | list[str] | None = None

    def to_wire(self) -> dict:
        d: dict[str, Any] = {"type": self.type, "instructions": self.instructions}
        if self.criteria is not None:
            d["criteria"] = self.criteria
        return d


@dataclass
class Answer:
    type: str
    confidence: float
    choice: str | None = None  # choice: winning option key
    yes: float | None = None  # noul: P(yes)
    score: float | None = None
    probabilities: dict[str, float] = field(default_factory=dict)


@dataclass
class DecisionResponse:
    answers: dict[str, Answer]
    input_tokens: int = 0
    image_tokens: int = 0
    latency_ms: float = 0.0
    raw: dict | None = None


def text_block(text: str) -> dict:
    return {"type": "text", "text": text}


def image_block(jpeg: bytes, resolution: str = "low") -> dict:
    return {"type": "image", "data": base64.b64encode(jpeg).decode(), "mime_type": "image/jpeg", "resolution": resolution}


class DecisionBackend(Protocol):
    """What the agent needs from a decision model.

    `inputs` are content blocks (`text_block` / `image_block`); `questions` maps a name to a `Question`
    (choice / noul / score). Return one `Answer` per question: for "choice" set `choice`, `probabilities`
    (option key -> probability) and `confidence` (probability of the winner); for "noul" set `yes` (P(yes)).
    Usage accounting goes in `input_tokens`, `image_tokens` and `latency_ms` of the `DecisionResponse`; the
    ledger prices the call from there. See docs/pluggable-decision.md.
    """

    model: str

    async def decide(self, inputs: list[dict], questions: dict[str, Question]) -> DecisionResponse: ...


def parse_answer(d: dict) -> Answer:
    t = d.get("type", "")
    a = Answer(type=t, confidence=float(d.get("confidence", 0.0)), probabilities=d.get("probabilities") or {})
    if t == "noul":
        a.yes = float(d.get("noul", 0.0))
    elif t == "choice":
        a.choice = d.get("choice")
    elif t == "score":
        a.score = float(d.get("score", 0.0))
    return a


class GeminiDecisionClient:
    def __init__(self, cfg: Config, client: httpx.AsyncClient | None = None):
        if not cfg.api_key:
            raise RuntimeError("GEMINI_API_KEY not set")
        self.cfg = cfg
        self.model = cfg.decision_model
        self._http = client or httpx.AsyncClient(timeout=30)

    async def decide(self, inputs: list[dict], questions: dict[str, Question]) -> DecisionResponse:
        body = {"model": self.model, "input": inputs, "questions": {k: q.to_wire() for k, q in questions.items()}}
        t0 = time.perf_counter()
        r = await post_with_retry(
            self._http, f"{self.cfg.api_base}/decisions", json=body, headers={"x-goog-api-key": self.cfg.api_key}
        )
        latency = (time.perf_counter() - t0) * 1000
        if r.status_code >= 400:
            raise RuntimeError(f"Decisions API {r.status_code}: {r.text[:500]}")
        data = r.json()
        usage = data.get("usage", {})
        img = sum(
            m.get("tokens", 0) for m in usage.get("input_tokens_by_modality", []) if m.get("modality", "").lower() == "image"
        )
        return DecisionResponse(
            answers={k: parse_answer(v) for k, v in data.get("answers", {}).items()},
            input_tokens=int(usage.get("total_input_tokens", usage.get("total_tokens", 0))),
            image_tokens=int(img),
            latency_ms=latency,
            raw=data,
        )

    async def aclose(self) -> None:
        await self._http.aclose()


class FakeDecisionClient:
    """Offline backend for tests and dry runs. `policy(inputs, questions) -> {name: Answer}`.
    Token counts are estimated at ~4 chars/token so the ledger still shows realistic numbers."""

    model = "fake-decision"

    def __init__(self, policy: Callable[[list[dict], dict[str, Question]], dict[str, Answer]]):
        self.policy = policy
        self.requests: list[tuple[list[dict], dict[str, Question]]] = []

    async def decide(self, inputs: list[dict], questions: dict[str, Question]) -> DecisionResponse:
        self.requests.append((inputs, questions))
        chars = sum(len(b.get("text", "")) for b in inputs) + sum(
            len(q.instructions) + len(str(q.criteria or "")) for q in questions.values()
        )
        imgs = sum(280 for b in inputs if b.get("type") == "image")
        return DecisionResponse(answers=self.policy(inputs, questions), input_tokens=chars // 4 + imgs, image_tokens=imgs)


# ---------------------------------------------------------------------------- backend registry
BackendFactory = Callable[[Config], DecisionBackend]
ENTRY_POINT_GROUP = "dbrowser.decision_backends"
_REGISTRY: dict[str, BackendFactory] = {}


def register_backend(name: str, factory: BackendFactory) -> None:
    """Register a decision backend under `name`. `factory(cfg)` returns an object with `model` and
    `async decide(inputs, questions)`. Select it with DB_DECISION_BACKEND=<name>."""
    if not name or not name.strip():
        raise ValueError("backend name must be a non-empty string")
    _REGISTRY[name.strip().lower()] = factory


def _builtin_heuristic(cfg: Config) -> DecisionBackend:
    from .heuristic import HeuristicDecisionClient

    return HeuristicDecisionClient(cfg)


def _builtin_claude(cfg: Config) -> DecisionBackend:
    from .claude_code import ClaudeDecisionClient

    return ClaudeDecisionClient(cfg)


register_backend("claude", _builtin_claude)
register_backend("gemini", lambda cfg: GeminiDecisionClient(cfg))
register_backend("heuristic", _builtin_heuristic)


def _entry_points() -> dict[str, Any]:
    from importlib.metadata import entry_points

    try:
        return {ep.name.lower(): ep for ep in entry_points(group=ENTRY_POINT_GROUP)}
    except Exception:
        return {}


def available_backends() -> list[str]:
    """Names of registered backends plus those advertised by installed packages (entry points)."""
    return sorted(set(_REGISTRY) | set(_entry_points()))


def create_backend(cfg: Config | None = None, name: str | None = None) -> DecisionBackend:
    """Build the decision backend `name` (default: cfg.decision_backend, i.e. DB_DECISION_BACKEND)."""
    cfg = cfg or Config()
    key = (name or cfg.decision_backend or "gemini").strip().lower()
    factory = _REGISTRY.get(key)
    if factory is None and key in (eps := _entry_points()):
        factory = eps[key].load()  # the entry point names the factory callable
    if factory is None:
        raise ValueError(
            f"Unknown decision backend {key!r}. Available: {', '.join(available_backends())}. "
            "Set DB_DECISION_BACKEND, or register one with dbrowser.decision.register_backend()."
        )
    backend = factory(cfg)
    if not hasattr(backend, "decide") or not hasattr(backend, "model"):
        raise TypeError(f"Decision backend {key!r} must provide `model` and `async decide(inputs, questions)`")
    return backend
