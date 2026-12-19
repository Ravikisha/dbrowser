"""Benchmark + ablation harness (for the paper).

    python -m dbrowser.cli bench bench/local_tasks.jsonl --variants full,no_dedupe,llm_only --repeat 2 --out results.csv

Task file: one JSON object per line
    {"id", "goal", "start_url", "slots"?, "max_steps"?, "success_url_contains"?, "success_text_contains"?}
"{site}" in start_url is replaced by a local server for tests/site, or for the folder given with --site
(for example examples/demo-shop). The server is started automatically.
Each run uses the built-in headless browser, a fresh replay cache (so caching never inflates results unless the
variant asks for it) and records success, steps, model calls, tokens, cost and wall time.
"""

from __future__ import annotations

import asyncio
import csv
import dataclasses
import functools
import http.server
import json
import statistics
import threading
import time
from pathlib import Path

from .agent import Agent, Task
from .browser import BrowserPool, PageDriver
from .cache import ReplayCache
from .config import Config
from .decision import create_backend
from .generative import make_llm
from .ledger import Ledger

OPTS = [
    "opt_dedupe",
    "opt_answer_check",
    "opt_short_lines",
    "opt_two_stage",
    "opt_margin",
    "opt_scroll_route",
    "opt_slim_fallback",
    "opt_page_text",
    "opt_no_dup_list",
    "opt_jump",
]

# name -> config overrides
VARIANTS: dict[str, dict] = {
    "full": {},
    "none": {o: False for o in OPTS},  # decision-first loop without any of the token savings
    "llm_only": {"use_decision": False},  # baseline: the generative model decides every step
    **{f"no_{o[4:]}": {o: False} for o in OPTS},
    "replay": {"_replay": True},  # second run of each task served from the replay cache
}


def _serve_site(site_dir: str | None = None) -> tuple[str, http.server.ThreadingHTTPServer]:
    site = Path(site_dir) if site_dir else Path(__file__).resolve().parent.parent / "tests" / "site"

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}", srv


async def run_bench(
    task_file: str,
    variants: list[str],
    repeat: int = 1,
    out: str = "bench_results.csv",
    decision=None,
    llm=None,
    cfg: Config | None = None,
    site_dir: str | None = None,
) -> list[dict]:
    base_cfg = cfg or Config()
    base_cfg.show_actions = False
    tasks = [json.loads(ln) for ln in Path(task_file).read_text(encoding="utf-8").splitlines() if ln.strip()]  # noqa: ASYNC240
    site, srv = _serve_site(site_dir)
    decision = decision or create_backend(base_cfg)
    llm = llm or make_llm(base_cfg)
    if llm is None:
        raise RuntimeError("bench needs a generative model: set GEMINI_API_KEY, or DB_LLM_BACKEND=openai with DB_LLM_BASE_URL")
    rows: list[dict] = []
    try:
        async with BrowserPool(base_cfg, 1) as pool:
            for v in variants:
                over = dict(VARIANTS[v])
                replay = over.pop("_replay", False)
                vcfg = dataclasses.replace(base_cfg, **over)
                for t in tasks:
                    cache = ReplayCache(None) if replay else None
                    for r in range(repeat):
                        for attempt in range(2 if replay else 1):  # replay: warm the cache, measure the 2nd run
                            async with pool.context() as ctx:
                                page = await ctx.new_page()
                                agent = Agent(PageDriver(page, vcfg), decision, llm, vcfg, Ledger(vcfg.prices), cache)
                                task = Task(
                                    goal=t["goal"],
                                    start_url=t["start_url"].replace("{site}", site),
                                    slots=dict(t.get("slots") or {}),
                                    max_steps=t.get("max_steps", 10),
                                    success_url_contains=t.get("success_url_contains"),
                                    success_text_contains=t.get("success_text_contains"),
                                    auto_slots=t.get("auto_slots", not t.get("slots")),
                                    mode="auto",
                                )
                                t0 = time.perf_counter()
                                try:
                                    res = await agent.run(task)
                                    status, usage, steps = res.status, res.usage, res.steps
                                except Exception as e:
                                    status, usage, steps = f"crash:{type(e).__name__}", agent.ledger.summary(), []
                                wall = time.perf_counter() - t0
                            if replay and attempt == 0:
                                continue
                            ok = (
                                status == "success"
                                if (t.get("success_url_contains") or t.get("success_text_contains"))
                                else status == "finished"
                            )
                            src = {}
                            for s in steps:
                                k = s.action.get("source", "?")
                                src[k] = src.get(k, 0) + 1
                            rows.append(
                                {
                                    "variant": v,
                                    "task": t["id"],
                                    "repeat": r,
                                    "status": status,
                                    "success": int(ok),
                                    "steps": len(steps),
                                    "decision_calls": usage.get("decision_calls", 0),
                                    "llm_calls": usage.get("llm_calls", 0),
                                    "input_tokens": usage.get("input_tokens", 0),
                                    "output_tokens": usage.get("output_tokens", 0),
                                    "image_tokens": usage.get("image_tokens", 0),
                                    "cost_usd": usage.get("cost_usd", 0.0),
                                    "wall_s": round(wall, 2),
                                    "cheap_steps": sum(v2 for k2, v2 in src.items() if k2 in ("decision", "cache", "replay")),
                                }
                            )
                            print(
                                f"{v:18} {t['id']:22} {status:10} steps={len(steps):2} "
                                f"in={rows[-1]['input_tokens']:6} out={rows[-1]['output_tokens']:4} "
                                f"${rows[-1]['cost_usd']:.5f} {wall:5.1f}s",
                                flush=True,
                            )
    finally:
        srv.shutdown()
    if rows:
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return rows


def summarize(rows: list[dict]) -> str:
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["variant"], []).append(r)
    lines = [f"{'variant':18} {'success':>8} {'steps':>6} {'cheap%':>7} {'in tok':>8} {'out tok':>8} {'$/task':>9} {'s/task':>7}"]
    for v, rs in by.items():
        n = len(rs)
        steps = sum(r["steps"] for r in rs)
        lines.append(
            f"{v:18} {sum(r['success'] for r in rs) / n:8.0%} {steps / n:6.1f} "
            f"{(sum(r['cheap_steps'] for r in rs) / steps if steps else 0):7.0%} "
            f"{statistics.mean(r['input_tokens'] for r in rs):8.0f} {statistics.mean(r['output_tokens'] for r in rs):8.0f} "
            f"{statistics.mean(r['cost_usd'] for r in rs):9.5f} {statistics.mean(r['wall_s'] for r in rs):7.1f}"
        )
    return "\n".join(lines)


def main(task_file: str, variants: str, repeat: int, out: str, site_dir: str | None = None) -> None:
    import sys

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    vs = [v.strip() for v in variants.split(",") if v.strip()]
    unknown = [v for v in vs if v not in VARIANTS]
    if unknown:
        raise SystemExit(f"unknown variants {unknown}; choose from {sorted(VARIANTS)}")
    rows = asyncio.run(run_bench(task_file, vs, repeat, out, site_dir=site_dir))
    print("\n" + summarize(rows) + f"\n\nrows written to {out}")
