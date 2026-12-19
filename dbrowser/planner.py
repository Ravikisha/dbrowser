"""Team runs ("multiple cursors"): split one request into independent sub-tasks that run in parallel,
each in its own browser window, then merge their results into one answer / table."""

from __future__ import annotations

import re

from .generative import JSONResult, LLMBackend

SPLIT_PROMPT = """Split the user's request into independent browser sub-tasks that can run AT THE SAME TIME in
separate windows (e.g. one per website, product, city or person). Each sub-task must be complete on its own.
If the request cannot be parallelised, return a single sub-task.
Return ONLY JSON: {{"tasks": [{{"goal": "...", "start_url": "https://... or empty", "collect": "what to report back, or empty"}}]}}
At most {n} tasks. Prefer the site's own URL as start_url when a site is named.
REQUEST: {goal}"""

MERGE_PROMPT = """Several browser agents worked in parallel on parts of one request. Combine their results.
REQUEST: {goal}
RESULTS:
{results}
Return ONLY JSON: {{"answer": "2-4 sentence answer to the request", "columns": [..], "rows": [{{..}}]}}
Use a table (columns/rows) when comparing things; otherwise empty lists. Use only facts from RESULTS."""


def split_lines(goal: str) -> list[dict] | None:
    """One task per non-empty line (no model call) when the user typed several lines."""
    lines = [ln.strip(" -•\t") for ln in goal.splitlines() if ln.strip(" -•\t")]
    if len(lines) < 2:
        return None
    out = []
    for ln in lines:
        m = re.search(r"https?://\S+", ln)
        out.append({"goal": ln, "start_url": m.group(0).rstrip(".,;)") if m else None, "collect": None})
    return out


async def split_goal(llm: LLMBackend, goal: str, max_agents: int = 4) -> tuple[list[dict], JSONResult | None]:
    by_line = split_lines(goal)
    if by_line:
        return by_line[:max_agents], None
    res = await llm.complete_json(SPLIT_PROMPT.format(goal=goal, n=max_agents))
    data = res.data if isinstance(res.data, dict) else {"tasks": res.data if isinstance(res.data, list) else []}
    tasks = []
    for t in data.get("tasks", [])[:max_agents]:
        if isinstance(t, dict) and str(t.get("goal", "")).strip():
            url = str(t.get("start_url") or "").strip()
            tasks.append(
                {
                    "goal": str(t["goal"]).strip(),
                    "start_url": url if url.startswith("http") else None,
                    "collect": str(t.get("collect") or "").strip() or None,
                }
            )
    return (tasks or [{"goal": goal, "start_url": None, "collect": None}]), res


async def merge_results(llm: LLMBackend, goal: str, members: list[dict]) -> tuple[dict, JSONResult]:
    parts = []
    for i, m in enumerate(members, 1):
        r = m.get("result") or {}
        data = r.get("data") or {}
        rows = data.get("rows") or []
        parts.append(
            f"[{i}] {m['goal']}\nstatus: {m.get('status')}\nanswer: {r.get('answer') or '-'}\n"
            + (f"data: {rows[:20]}" if rows else "")
        )
    res = await llm.complete_json(MERGE_PROMPT.format(goal=goal, results="\n\n".join(parts)[:20000]))
    d = res.data if isinstance(res.data, dict) else {}
    cols = [str(c) for c in d.get("columns") or []]
    rows = [{c: "" if r.get(c) is None else str(r.get(c)) for c in cols} for r in d.get("rows") or [] if isinstance(r, dict)]
    return {"answer": str(d.get("answer") or ""), "columns": cols, "rows": rows}, res


ROUTE_OPTIONS = {
    "single": "One agent should do it: a single site or a sequence where later steps depend on earlier ones.",
    "parallel": "Independent parts that can run at the same time in separate tabs (several sites, products, "
    "people, cities or searches whose results are only combined at the end).",
}


async def route_parallel(decision, goal: str) -> tuple[bool, float, object]:
    """Decision 1 decides whether to fan out: one cheap closed-set question, no text generation."""
    from .decision import Question, text_block

    resp = await decision.decide(
        [text_block(f"REQUEST: {goal}")],
        {"route": Question("choice", "How should this browser request be carried out?", ROUTE_OPTIONS)},
    )
    a = resp.answers.get("route")
    p_par = (a.probabilities or {}).get("parallel", a.confidence if a and a.choice == "parallel" else 0.0) if a else 0.0
    return bool(a and a.choice == "parallel" and p_par >= 0.6), float(p_par), resp
