"""Data extraction: turn what is on the page into rows (CSV / JSON) with one small JSON model call.

Only the page's visible text is sent (capped), not HTML or screenshots.
"""

from __future__ import annotations

import csv
import io

from .generative import JSONResult, LLMBackend

EXTRACT_PROMPT = """You extract structured data from a web page's visible text.
INSTRUCTION: {instruction}
{columns}Return ONLY JSON: {{"columns": [column names], "rows": [{{column: value, ...}}, ...]}}.
Use exactly the text on the page (no invented values); use "" when a value is missing. Keep page order.

PAGE URL: {url}
PAGE TITLE: {title}
PAGE TEXT:
{text}"""


def _normalize(data, columns: list[str] | None) -> tuple[list[str], list[dict]]:
    if isinstance(data, list):
        data = {"rows": data}
    rows = data.get("rows") or data.get("data") or data.get("items") or []
    rows = [r for r in rows if isinstance(r, dict)]
    cols = columns or data.get("columns") or []
    if not cols:
        seen: dict[str, None] = {}
        for r in rows:
            for k in r:
                seen.setdefault(k, None)
        cols = list(seen)
    return [str(c) for c in cols], [{c: "" if r.get(c) is None else str(r.get(c)) for c in cols} for r in rows]


async def extract_rows(driver, llm: LLMBackend, instruction: str, columns: list[str] | None = None,
                       max_chars: int = 24000) -> tuple[dict, JSONResult]:
    obs = await driver.observe()
    text = (await driver.page_text())[:max_chars]
    prompt = EXTRACT_PROMPT.format(
        instruction=instruction,
        columns=f"COLUMNS (use exactly these): {', '.join(columns)}\n" if columns else "",
        url=obs.url, title=obs.title, text=text,
    )
    res = await llm.complete_json(prompt)
    cols, rows = _normalize(res.data, columns)
    return {"url": obs.url, "columns": cols, "rows": rows, "truncated": len(text) >= max_chars}, res


def to_csv(columns: list[str], rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()
