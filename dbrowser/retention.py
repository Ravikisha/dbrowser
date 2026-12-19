"""Retention: delete old traces, job-log lines, labels and stored runs.

Used by `python -m dbrowser.cli traces prune` and, when DB_TRACE_RETENTION_DAYS > 0, once at server start.
Files are judged by modification time; jsonl logs with an "at" timestamp are filtered line by line.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

LOG_FILES = ("jobs.jsonl", "labels.jsonl")  # one record per line, each with an "at" epoch timestamp
KEEP_FILES = ("replay_cache.json",)


@dataclass
class PruneReport:
    files: list[str] = field(default_factory=list)  # trace files deleted (or that would be)
    log_lines: int = 0  # job-log / label lines dropped
    runs: int = 0  # stored runs deleted
    dry_run: bool = False

    def summary(self) -> str:
        verb = "would delete" if self.dry_run else "deleted"
        return f"{verb} {len(self.files)} trace file(s), {self.log_lines} log line(s), {self.runs} stored run(s)"


def _filter_log(path: Path, cutoff: float, dry_run: bool) -> int:
    kept, dropped = [], 0
    for ln in path.read_text(encoding="utf-8").splitlines():
        try:
            at = float(json.loads(ln).get("at", cutoff))
        except (json.JSONDecodeError, ValueError, AttributeError, TypeError):
            kept.append(ln)
            continue
        if at < cutoff:
            dropped += 1
        else:
            kept.append(ln)
    if dropped and not dry_run:
        tmp = path.with_suffix(".jsonl.tmp")
        tmp.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
        os.replace(tmp, path)
    return dropped


def prune(trace_dir: str | Path, days: float, dry_run: bool = False, data_dir: str | Path | None = None,
          now: float | None = None) -> PruneReport:
    """Delete everything older than `days` days. days <= 0 does nothing."""
    rep = PruneReport(dry_run=dry_run)
    if days <= 0:
        return rep
    cutoff = (now if now is not None else time.time()) - days * 86400
    root = Path(trace_dir)
    if root.is_dir():
        for p in sorted(root.glob("*.jsonl")):
            if p.name in LOG_FILES:
                rep.log_lines += _filter_log(p, cutoff, dry_run)
            elif p.stat().st_mtime < cutoff:
                rep.files.append(p.name)
                if not dry_run:
                    p.unlink()
    db = Path(data_dir) / "runs.sqlite" if data_dir else None
    if db is not None and db.exists():
        con = sqlite3.connect(str(db))
        try:
            n = con.execute("SELECT COUNT(*) FROM runs WHERE created < ?", (cutoff,)).fetchone()[0]
            if n and not dry_run:
                con.execute("DELETE FROM runs WHERE created < ?", (cutoff,))
                con.commit()
            rep.runs = n
        finally:
            con.close()
    return rep
