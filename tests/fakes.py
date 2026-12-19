"""Offline stand-in for Decision 1: keyword-overlap heuristic over the question's options.
Good enough to drive the demo shop end-to-end without network access."""

from __future__ import annotations

import re

from dbrowser.decision import Answer, Question
from dbrowser.rank import _stem, tokens


def _goal_and_slots(inputs: list[dict]) -> tuple[str, dict[str, str]]:
    text = "\n".join(b.get("text", "") for b in inputs)
    goal = re.search(r"TASK: (.*)", text).group(1)
    slots = dict(re.findall(r"^- (\w+): (.*)$", text.split("HISTORY:")[0], re.M))
    return goal, slots


def heuristic_policy(inputs: list[dict], questions: dict[str, Question]) -> dict[str, Answer]:
    if "TASK:" not in inputs[0].get("text", ""):  # e.g. workflow re-find prompt: say "no match"
        return {k: Answer("choice", 0.9, choice="none") for k in questions}
    if set(questions) == {"verified"}:  # finish verifier: by default the page proves nothing
        return {"verified": Answer("noul", 0.95, yes=0.05)}
    goal, slots = _goal_and_slots(inputs)
    gt = {_stem(t) for t in tokens(goal)}
    out: dict[str, Answer] = {
        "done": Answer("noul", 0.95, yes=0.05),
        "risk": Answer("noul", 0.95, yes=0.05),
        "route": Answer("choice", 0.9, choice="act"),
    }
    opts = questions["target"].criteria
    best, best_s = "none", 0.0
    # Empty text field + known value available: fill it first.
    for k, desc in opts.items():
        if k != "none" and ("textbox" in desc or "searchbox" in desc) and "value=" not in desc and slots:
            best, best_s = k, 99.0
            break
    else:
        for k, desc in opts.items():
            if k == "none" or "value=" in desc:
                continue
            s = len({_stem(t) for t in tokens(desc.split('"')[1] if '"' in desc else desc)} & gt)
            if s and " button " in f" {desc} ":
                s += 0.5  # tie-break: actions over navigation
            if s > best_s:
                best, best_s = k, s
    out["target"] = Answer("choice", 0.9 if best_s > 0 else 0.3, choice=best)
    if "slot" in questions and slots:
        out["slot"] = Answer("choice", 0.9, choice=next(iter(slots)))
    return out


def option_policy(inputs, questions):
    """Answers the dropdown follow-up question by goal-token overlap."""
    goal, _ = _goal_and_slots(inputs)
    words = set(goal.lower().split())
    crit = questions["option"].criteria
    best = max(crit, key=lambda k: len(set(crit[k].lower().split()) & words))
    return {"option": Answer("choice", 0.9, choice=best)}


def field_policy(inputs, questions):
    """Parallel-fill questions (one per field): match the field label to a value key."""
    out = {}
    for k, q in questions.items():
        field = q.instructions.lower()
        best = "none"
        for key in q.criteria:
            if key != "none" and all(w in field for w in key.lower().split("_")):
                best = key
        out[k] = Answer("choice", 0.92, choice=best)
    return out


def route_policy(inputs, questions):
    text = inputs[0]["text"].lower()
    par = any(w in text for w in (" and ", ",")) and "compare" in text
    return {
        "route": Answer(
            "choice",
            0.9,
            choice="parallel" if par else "single",
            probabilities={"parallel": 0.9 if par else 0.1, "single": 0.1 if par else 0.9},
        )
    }


def with_overrides(**over):
    """heuristic_policy, but force some answers, e.g. risk_kind=Answer(...)."""

    def policy(inputs, questions):
        if set(questions) == {"verified"}:
            return {"verified": Answer("noul", 0.95, yes=0.05)}
        if "route" in questions and len(questions) == 1:
            return route_policy(inputs, questions)
        if questions and all(k.startswith("f") and k[1:].isdigit() for k in questions):
            return field_policy(inputs, questions)
        if "target" not in questions:
            return option_policy(inputs, questions)
        a = heuristic_policy(inputs, questions)
        for k, v in over.items():
            a[k] = v(inputs, questions) if callable(v) else v
        return a

    return policy
