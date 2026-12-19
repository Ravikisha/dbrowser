"""Token / latency / cost ledger. Every model call is recorded here so cost can be reported per task."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .config import Prices


@dataclass
class CallRecord:
    kind: str  # "decision" | "llm"
    model: str
    input_tokens: int = 0
    image_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    step: int = -1


@dataclass
class Ledger:
    prices: Prices = field(default_factory=Prices)
    calls: list[CallRecord] = field(default_factory=list)

    def record(self, rec: CallRecord) -> CallRecord:
        p = self.prices
        if rec.kind == "decision":
            rec.cost_usd = rec.input_tokens * p.decision_input / 1e6
        else:
            uncached = max(rec.input_tokens - rec.cached_tokens, 0)
            rec.cost_usd = (
                uncached * p.llm_input + rec.cached_tokens * p.llm_cached_input + rec.output_tokens * p.llm_output
            ) / 1e6
        self.calls.append(rec)
        return rec

    def summary(self) -> dict:
        def tot(attr: str, kind: str | None = None) -> float:
            return sum(getattr(c, attr) for c in self.calls if kind is None or c.kind == kind)

        return {
            "calls": len(self.calls),
            "decision_calls": sum(1 for c in self.calls if c.kind == "decision"),
            "llm_calls": sum(1 for c in self.calls if c.kind == "llm"),
            "input_tokens": int(tot("input_tokens")),
            "image_tokens": int(tot("image_tokens")),
            "cached_tokens": int(tot("cached_tokens")),
            "output_tokens": int(tot("output_tokens")),
            "decision_cost_usd": round(tot("cost_usd", "decision"), 6),
            "llm_cost_usd": round(tot("cost_usd", "llm"), 6),
            "cost_usd": round(tot("cost_usd"), 6),
            "model_latency_ms": round(tot("latency_ms"), 1),
        }

    def to_list(self) -> list[dict]:
        return [asdict(c) for c in self.calls]


def screenshot_agent_estimate(steps: int, prices: Prices) -> float:
    """Rough cost of the same number of steps with a screenshot-only agent: per step ~1,500 text tokens +
    3 screenshots at the default image setting (1,120 tokens each, last three kept) + ~150 output tokens,
    at the fallback model's list price. An estimate for comparison, not a measurement."""
    per_step = (1500 + 3 * 1120) * prices.llm_input / 1e6 + 150 * prices.llm_output / 1e6
    return round(steps * per_step, 6)
