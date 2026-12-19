"""Cost dashboard data and Decision 1 calibration export.

Every finished job is appended to  {trace_dir}/jobs.jsonl ; every agent step is in  {trace_dir}/<task>.jsonl.
Calibration label (proxy, documented in the paper): a decision-made step counts as correct when it
executed without error AND the next step did not have to fire the loop guard (page changed).
"""

from __future__ import annotations

import csv
import io
import json
import time
from collections import defaultdict
from pathlib import Path

from .redact import enabled as redact_enabled
from .redact import redact_obj


def job_record(job_id: str, client: str, goal: str, browser: str, kind: str, result: dict) -> dict:
    steps = result.get("steps") or []
    src = defaultdict(int)
    for s in steps:
        src[(s.get("action") or {}).get("source") or "?"] += 1
    return {
        "id": job_id,
        "client": client,
        "goal": goal[:200],
        "browser": browser,
        "kind": kind,
        "at": time.time(),
        "status": result.get("status"),
        "steps": len(steps),
        "by_source": dict(src),
        "usage": result.get("usage") or {},
        "wall_ms": result.get("wall_ms", 0),
    }


def append_job(trace_dir: str, rec: dict, redact: bool | None = None) -> None:
    """Append one finished job. Strings are masked (goal text may hold secrets) unless redaction is off."""
    if redact is None:
        redact = redact_enabled()
    if redact:
        rec = redact_obj(rec)
    p = Path(trace_dir) / "jobs.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def load_jobs(trace_dir: str, client: str | None = None) -> list[dict]:
    p = Path(trace_dir) / "jobs.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if client is None or r.get("client") == client:
            out.append(r)
    return out


def summarize_jobs(jobs: list[dict]) -> dict:
    per: dict[str, dict] = {}
    for j in jobs:
        c = per.setdefault(
            j.get("client", "local"),
            {
                "client": j.get("client", "local"),
                "tasks": 0,
                "succeeded": 0,
                "steps": 0,
                "decision_calls": 0,
                "llm_calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "image_tokens": 0,
                "cost_usd": 0.0,
                "steps_by_source": defaultdict(int),
            },
        )
        u = j.get("usage") or {}
        c["tasks"] += 1
        c["succeeded"] += j.get("status") in ("success", "finished")
        c["steps"] += j.get("steps", 0)
        for k in ("decision_calls", "llm_calls", "input_tokens", "output_tokens", "image_tokens"):
            c[k] += int(u.get(k, 0) or 0)
        c["cost_usd"] += float(u.get("cost_usd", 0) or 0)
        for k, v in (j.get("by_source") or {}).items():
            c["steps_by_source"][k] += v
    rows = []
    for c in per.values():
        c["steps_by_source"] = dict(c["steps_by_source"])
        c["success_rate"] = round(c["succeeded"] / c["tasks"], 3) if c["tasks"] else 0
        c["cost_per_task"] = round(c["cost_usd"] / c["tasks"], 6) if c["tasks"] else 0
        cheap = sum(v for k, v in c["steps_by_source"].items() if k in ("decision", "cache", "replay"))
        c["cheap_step_share"] = round(cheap / c["steps"], 3) if c["steps"] else 0
        c["cost_usd"] = round(c["cost_usd"], 6)
        rows.append(c)
    total = {
        k: sum(r[k] for r in rows)
        for k in ("tasks", "succeeded", "steps", "decision_calls", "llm_calls", "input_tokens", "output_tokens", "image_tokens")
    }
    total["cost_usd"] = round(sum(r["cost_usd"] for r in rows), 6)
    return {"clients": sorted(rows, key=lambda r: -r["tasks"]), "total": total}


def add_label(trace_dir: str, task_id: str, step: int, ok: bool, client: str) -> None:
    p = Path(trace_dir) / "labels.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"task_id": task_id, "step": step, "ok": bool(ok), "client": client, "at": time.time()}) + "\n")


def load_labels(trace_dir: str) -> dict[tuple[str, int], bool]:
    p = Path(trace_dir) / "labels.jsonl"
    out: dict[tuple[str, int], bool] = {}
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(line)
                out[(d["task_id"], int(d["step"]))] = bool(d["ok"])  # last label wins
            except (json.JSONDecodeError, KeyError, ValueError):
                pass
    return out


def calibration_rows(trace_dir: str, client: str | None = None) -> list[dict]:
    rows = []
    labels = load_labels(trace_dir)
    for p in sorted(Path(trace_dir).glob("*.jsonl")):
        if p.name in ("jobs.jsonl", "labels.jsonl"):
            continue
        steps = []
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                steps.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        if client is not None and steps and steps[0].get("client", "local") != client:
            continue
        for i, s in enumerate(steps):
            t = (s.get("decision") or {}).get("target")
            if not t or t.get("conf") is None:
                continue
            nxt = steps[i + 1] if i + 1 < len(steps) else None
            acted = (s.get("action") or {}).get("source") == "decision"
            ok = acted and not s.get("error") and not (nxt and nxt.get("escalated") == "loop_guard")
            human = labels.get((s.get("task_id"), s.get("step")))
            if human is not None:
                ok = human
            rows.append(
                {
                    "human_label": human is not None,
                    "task_id": s.get("task_id"),
                    "client": s.get("client", "local"),
                    "step": s.get("step"),
                    "target_conf": t["conf"],
                    "target_choice": t.get("choice"),
                    "acted": acted,
                    "escalated": s.get("escalated"),
                    "error": bool(s.get("error")),
                    "label_ok": ok,
                }
            )
    return rows


def reliability(rows: list[dict], bins: int = 10) -> list[dict]:
    acted = [r for r in rows if r["acted"]]
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = [r for r in acted if lo <= r["target_conf"] < hi or (b == bins - 1 and r["target_conf"] == 1.0)]
        if sel:
            out.append(
                {
                    "bin": f"{lo:.1f}-{hi:.1f}",
                    "n": len(sel),
                    "mean_conf": round(sum(r["target_conf"] for r in sel) / len(sel), 4),
                    "accuracy": round(sum(r["label_ok"] for r in sel) / len(sel), 4),
                }
            )
    return out


def ece(rel: list[dict]) -> float | None:
    n = sum(b["n"] for b in rel)
    if not n:
        return None
    return round(sum(b["n"] / n * abs(b["accuracy"] - b["mean_conf"]) for b in rel), 4)


def calibration_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    cols = ["task_id", "client", "step", "target_conf", "target_choice", "acted", "escalated", "error", "label_ok", "human_label"]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()
