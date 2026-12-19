"""`heuristic` decision backend: a pure-Python scorer that needs no API key and no network.

It answers the same questions as Decision 1 (target, done, risk, risk_kind, route, slot, answer, option and
per-field questions) from lexical overlap between the task text and each candidate element line. It is far
less capable than a trained model, but it runs offline, costs nothing, and proves the backend interface is not
tied to Gemini. Select it with DB_DECISION_BACKEND=heuristic.
"""

from __future__ import annotations

import math
import re
import time

from .decision import Answer, DecisionResponse, Question
from .rank import _stem, tokens

_NAME = re.compile(r'"([^"]*)"')
_ROLE = re.compile(r"^\[\d+\]\s+(\S+)")
_CONFIRM = re.compile(r"\b(added|success|successfully|thank you|thanks|confirmed|saved|submitted|sent|placed|"
                      r"subscribed|registered|created|updated|booked)\b", re.I)
_RISKS = {
    "payment": re.compile(r"\b(pay|payment|purchase|place order|buy now|checkout|confirm order|card)\b", re.I),
    "send": re.compile(r"\b(send|post|publish|submit application|reply)\b", re.I),
    "delete": re.compile(r"\b(delete|remove account|unsubscribe|cancel subscription|close account)\b", re.I),
    "login": re.compile(r"\b(sign in|log in|login|password)\b", re.I),
}
_SUBMIT = re.compile(r"^(search|go|submit|find|apply|ok|next|continue|send)\b", re.I)
_SYNONYMS = {
    "query": {"search", "find", "keyword", "q"}, "search": {"query", "find", "keyword"},
    "email": {"mail", "address"}, "phone": {"tel", "mobile", "telephone"}, "name": {"full", "first", "last"},
    "user": {"username", "login"}, "username": {"user", "login"}, "message": {"comment", "text", "body"},
}
_SECTION = re.compile(r"^(TASK|KNOWN VALUES|HISTORY|CHANGE SINCE LAST STEP|PAGE TEXT|URL|Title|Headings|Elements)\b[^:\n]*:\s?(.*)$")


def _sections(text: str) -> dict[str, str]:
    """Split the agent's context text into its labelled sections."""
    out: dict[str, list[str]] = {}
    cur = "TASK"
    for ln in text.splitlines():
        m = _SECTION.match(ln)
        if m:
            cur = m.group(1)
            out.setdefault(cur, []).append(m.group(2))
        else:
            out.setdefault(cur, []).append(ln)
    return {k: "\n".join(v).strip() for k, v in out.items()}

def _line_name(line: str) -> str:
    m = _NAME.search(line)
    return m.group(1) if m else ""


def _line_role(line: str) -> str:
    m = _ROLE.match(line)
    return m.group(1) if m else ""


def _stems(text: str) -> set[str]:
    return {_stem(t) for t in tokens(text)}


def _softmax(scores: dict[str, float], scale: float = 1.6) -> dict[str, float]:
    m = max(scores.values())
    exp = {k: math.exp((v - m) * scale) for k, v in scores.items()}
    z = sum(exp.values())
    return {k: v / z for k, v in exp.items()}


class HeuristicDecisionClient:
    """Implements the DecisionBackend protocol with lexical scoring. See docs/pluggable-decision.md."""

    model = "heuristic-v1"

    def __init__(self, cfg=None):
        self.cfg = cfg

    async def decide(self, inputs: list[dict], questions: dict[str, Question]) -> DecisionResponse:
        t0 = time.perf_counter()
        text = "\n".join(b.get("text", "") for b in inputs if b.get("type", "text") == "text")
        answers = self._answer(text, questions)
        return DecisionResponse(answers=answers, input_tokens=0, image_tokens=0,
                                latency_ms=(time.perf_counter() - t0) * 1000)

    # ------------------------------------------------------------------ internals
    def _answer(self, text: str, questions: dict[str, Question]) -> dict[str, Answer]:
        sec = _sections(text)
        goal = sec.get("TASK", "")
        slots = dict(re.findall(r"^- (\w+): (.*)$", sec.get("KNOWN VALUES", ""), re.M))
        history = sec.get("HISTORY", "")
        change = sec.get("CHANGE SINCE LAST STEP", "")
        out: dict[str, Answer] = {}

        target_line, target_ans = "", None
        if "target" in questions:
            target_ans, target_line = self._target(questions["target"], goal, slots, history)
            out["target"] = target_ans
        for name, q in questions.items():
            if name == "target":
                continue
            if name in ("done", "verified"):
                out[name] = self._done(goal, change)
            elif name == "answer":
                out[name] = Answer("noul", 0.9, yes=0.05)
            elif name == "risk":
                kind = self._risk_kind(target_line)
                out[name] = Answer("noul", 0.9, yes=0.9 if kind != "none" and kind != "login" else 0.05)
            elif name == "risk_kind":
                kind = self._risk_kind(target_line)
                if kind not in (q.criteria or {}):
                    kind = "none"
                out[name] = Answer("choice", 0.9, choice=kind, probabilities={kind: 0.9})
            elif name == "route":
                best = target_ans.confidence if target_ans and target_ans.choice != "none" else 0.0
                choice, p = ("act", 0.9) if best > 0 else ("scroll", 0.7)
                out[name] = Answer("choice", p, choice=choice, probabilities={choice: p})
            elif name == "slot":
                out[name] = self._slot(q, target_line)
            elif name == "option":
                out[name] = self._option(q, goal)
            elif re.fullmatch(r"f\d+", name):
                out[name] = self._field(q)
            elif q.type == "noul":
                out[name] = Answer("noul", 0.5, yes=0.05)
            else:
                crit = q.criteria or {}
                pick = "none" if "none" in crit else next(iter(crit), None)
                out[name] = Answer("choice", 0.3, choice=pick, probabilities={pick: 0.3} if pick else {})
        return out

    def _target(self, q: Question, goal: str, slots: dict[str, str], history: str) -> tuple[Answer, str]:
        crit = q.criteria if isinstance(q.criteria, dict) else {}
        gt = _stems(goal + " " + " ".join(slots.values()))
        hist_lines = [h.split(": ", 1)[-1] for h in history.splitlines()]
        typed = " ".join(h for h in hist_lines if h.startswith("type"))
        clicked = [h for h in hist_lines if h.startswith("click")]
        just_typed = bool(hist_lines) and hist_lines[-1].startswith("type")
        scores: dict[str, float] = {}
        for key, line in crit.items():
            if key == "none":
                continue
            name, role = _line_name(line), _line_role(line)
            s = 3.0 * len(_stems(name) & gt) + 1.0 * len(_stems(line.split('"', 2)[-1]) & gt)
            is_text = role in ("textbox", "searchbox", "combobox")
            if is_text:
                filled = "value=" in line
                unused = [v for v in slots.values() if v and f'"{v}"' not in typed]
                if filled or "(disabled)" in line:
                    s -= 3.0
                elif unused:
                    s += 4.0  # an empty field and a known value still to type: fill it first
                else:
                    s -= 1.0
            elif role == "button":
                s += 0.4
                if just_typed and _SUBMIT.search(name):
                    s += 3.0  # the field was just filled: its submit button comes next
            if "(disabled)" in line:
                s -= 2.0
            if "(offscreen)" in line:
                s -= 0.3
            if name and any(f'"{name}"' in c for c in clicked):
                s -= 2.0  # already clicked this: do not repeat it blindly
            scores[key] = s
        if not scores:
            return Answer("choice", 0.0, choice="none", probabilities={"none": 1.0}), ""
        best_s = max(scores.values())
        if best_s <= 0.3:
            return Answer("choice", 0.6, choice="none", probabilities={"none": 0.6}), ""
        scores["none"] = 0.5
        probs = _softmax(scores)
        best = max(probs, key=probs.get)
        return Answer("choice", probs[best], choice=best, probabilities=probs), crit.get(best, "")

    @staticmethod
    def _done(goal: str, change: str) -> Answer:
        """Finished when the page just confirmed something that shares words with the goal."""
        yes = 0.05
        gt = _stems(goal)
        for ln in change.splitlines():
            if _CONFIRM.search(ln) and (_stems(ln) & gt):
                yes = 0.9
                break
        return Answer("noul", 0.9, yes=yes)

    @staticmethod
    def _risk_kind(line: str) -> str:
        label = f"{_line_name(line)} {_line_role(line)}"
        for kind in ("payment", "delete", "send", "login"):
            if _RISKS[kind].search(label):
                return kind
        return "none"

    @staticmethod
    def _slot(q: Question, target_line: str) -> Answer:
        crit = {k: v for k, v in (q.criteria or {}).items() if k != "none"}
        if not crit:
            return Answer("choice", 0.9, choice="none", probabilities={"none": 0.9})
        if len(crit) == 1:
            k = next(iter(crit))
            return Answer("choice", 0.9, choice=k, probabilities={k: 0.9})
        field_toks = _stems(target_line)
        best, best_s = "none", 0
        for k in crit:
            kt = {_stem(t) for t in k.lower().split("_")}
            for t in list(kt):
                kt |= {_stem(x) for x in _SYNONYMS.get(t, ())}
            s = len(kt & field_toks)
            if s > best_s:
                best, best_s = k, s
        conf = 0.9 if best_s else 0.3
        return Answer("choice", conf, choice=best, probabilities={best: conf})

    @staticmethod
    def _option(q: Question, goal: str) -> Answer:
        crit = q.criteria or {}
        gt = _stems(goal)
        scored = {k: len(_stems(v) & gt) for k, v in crit.items()}
        best = max(scored, key=scored.get) if scored else "none"
        conf = 0.9 if scored.get(best) else 0.3
        return Answer("choice", conf, choice=best, probabilities={best: conf})

    @staticmethod
    def _field(q: Question) -> Answer:
        label = _stems(q.instructions.split("Field:", 1)[-1])
        best, best_s = "none", 0
        for k in (q.criteria or {}):
            if k == "none":
                continue
            kt = {_stem(t) for t in k.lower().split("_")}
            for t in list(kt):
                kt |= {_stem(x) for x in _SYNONYMS.get(t, ())}
            s = len(kt & label)
            if s > best_s:
                best, best_s = k, s
        return Answer("choice", 0.9, choice=best, probabilities={best: 0.9})
