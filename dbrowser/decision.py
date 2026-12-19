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
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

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
        r = await post_with_retry(self._http, 
            f"{self.cfg.api_base}/decisions", json=body, headers={"x-goog-api-key": self.cfg.api_key}
        )
        latency = (time.perf_counter() - t0) * 1000
        if r.status_code >= 400:
            raise RuntimeError(f"Decisions API {r.status_code}: {r.text[:500]}")
        data = r.json()
        usage = data.get("usage", {})
        img = sum(m.get("tokens", 0) for m in usage.get("input_tokens_by_modality", []) if m.get("modality", "").lower() == "image")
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
