"""Program pre-ranker (Prune4Web-style, no model call): keep the top-K elements most relevant
to the goal so the decision call sees ~20-40 candidates instead of the whole page."""

from __future__ import annotations

import re

from .observe import Element, href_key

_STOP = set(
    "a an the to of and or in on for with from by at is are be this that it as into then go page click open find "
    "please me my i you your".split()
)
_TOKEN = re.compile(r"[a-z0-9]+")

ROLE_PRIOR = {
    "textbox": 0.6,
    "searchbox": 0.8,
    "combobox": 0.5,
    "button": 0.4,
    "link": 0.2,
    "checkbox": 0.3,
    "radio": 0.3,
    "tab": 0.3,
    "menuitem": 0.3,
    "option": 0.2,
}


def tokens(text: str) -> set[str]:
    return {t for t in _TOKEN.findall((text or "").lower()) if t not in _STOP and len(t) > 1}


def _stem(t: str) -> str:
    for suf in ("ing", "es", "ed", "s"):
        if len(t) > len(suf) + 2 and t.endswith(suf):
            return t[: -len(suf)]
    return t


def score(el: Element, goal_toks: set[str]) -> float:
    goal_st = {_stem(t) for t in goal_toks}
    name_st = {_stem(t) for t in tokens(el.name)}
    aux_st = {_stem(t) for t in tokens(" ".join(filter(None, [el.href, el.placeholder, " ".join(el.options or [])])))}
    s = 3.0 * len(name_st & goal_st) + 1.0 * len(aux_st & goal_st)
    s += ROLE_PRIOR.get(el.role, 0.0)
    if el.in_viewport:
        s += 0.5
    if el.disabled:
        s -= 2.0
    if not el.name and not el.placeholder:
        s -= 0.5
    return s


def top_k(elements: list[Element], goal: str, k: int, keep_ids: set[int] | None = None) -> list[Element]:
    """Rank by score; ties keep document order. `keep_ids` are always retained (e.g. recently changed)."""
    gt = tokens(goal)
    ranked = sorted(enumerate(elements), key=lambda p: (-score(p[1], gt), p[0]))
    chosen = [e for _, e in ranked[:k]]
    if keep_ids:
        have = {e.id for e in chosen}
        chosen += [e for e in elements if e.id in keep_ids and e.id not in have]
    # Present in document order: easier for the model to read as a page.
    order = {e.id: i for i, e in enumerate(elements)}
    return sorted(chosen, key=lambda e: order[e.id])


def dedupe(elements: list[Element]) -> list[Element]:
    """Merge elements that lead to the same place (image link + title link to one product, repeated buttons in
    one card). Otherwise Decision 1 splits its probability between twins and looks unsure.
    Keeps the most descriptive element of each group, in the original order."""
    best: dict[tuple, Element] = {}
    order: list[tuple] = []
    for e in elements:
        if e.role == "link" and e.href and not e.href.startswith(("javascript", "#")):
            key = ("href", href_key(e.href))
        elif e.role in ("button", "link") and e.name:
            key = ("named", e.role, e.name, e.ctx or "")
        else:
            key = ("id", e.id)
        if key not in best:
            best[key] = e
            order.append(key)
        elif len(e.name or "") > len(best[key].name or ""):
            best[key] = e
    return [best[k] for k in order]


def split_by_score(elements: list[Element], goal: str, k1: int, k2: int) -> tuple[list[Element], list[Element]]:
    """Two-stage asking: the k1 most relevant elements first, then the next k2 (each shown in page order)."""
    gt = tokens(goal)
    ranked = sorted(enumerate(elements), key=lambda p: (-score(p[1], gt), p[0]))
    order = {e.id: i for i, e in enumerate(elements)}
    first = sorted((e for _, e in ranked[:k1]), key=lambda e: order[e.id])
    rest = sorted((e for _, e in ranked[k1 : k1 + k2]), key=lambda e: order[e.id])
    return first, rest


def relevant_lines(lines: list[str], goal: str, names: set[str], max_lines: int = 8, max_chars: int = 420) -> list[str]:
    """Plain page text (not buttons/links) that shares words with the goal: lets the models see answers such as
    prices or dates without sending the whole page. Ordered as on the page."""
    gt = {_stem(t) for t in tokens(goal)}
    scored = []
    for i, ln in enumerate(lines):
        if ln in names or len(ln) < 3:
            continue
        lt = {_stem(t) for t in tokens(ln)}
        s = len(lt & gt) + (0.5 if any(c.isdigit() for c in ln) and lt & gt else 0)
        if s > 0:
            scored.append((-s, i, ln))
    picked = sorted(sorted(scored)[:max_lines], key=lambda x: x[1])
    out, total = [], 0
    for _, _, ln in picked:
        if total + len(ln) > max_chars:
            break
        out.append(ln)
        total += len(ln)
    return out
