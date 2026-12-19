"""Scheduled tasks / workflow runs with notifications ("check the price every morning, tell me if it changed").

Notifications go to: the client's browser extension (desktop notification), an optional webhook
(Slack/Teams/Discord-compatible JSON {"text": ...}), and the /notifications list.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx


@dataclass
class Schedule:
    name: str
    client: str = "local"
    goal: str | None = None  # either a goal ...
    workflow_id: str | None = None  # ... or a saved workflow
    start_url: str | None = None
    values: dict[str, str] = field(default_factory=dict)
    extract: str | None = None
    browser: str = "auto"
    mode: str = "auto"  # nobody is watching a scheduled run: never ask by default
    every_minutes: float | None = None
    daily_at: str | None = None  # "HH:MM" local time
    notify: str = "on_change"  # always | on_change | never
    webhook: str | None = None
    enabled: bool = True
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    next_run: float = 0.0
    last_run: float | None = None
    last_digest: str | None = None
    history: list[dict] = field(default_factory=list)

    def compute_next(self, now: float | None = None) -> float:
        now = now or time.time()
        if self.every_minutes:
            return now + self.every_minutes * 60
        if self.daily_at:
            hh, mm = (int(x) for x in self.daily_at.split(":"))
            today = dt.datetime.fromtimestamp(now).replace(hour=hh, minute=mm, second=0, microsecond=0)
            nxt = today if today.timestamp() > now else today + dt.timedelta(days=1)
            return nxt.timestamp()
        return float("inf")


def digest(result: dict) -> str:
    data = result.get("data") or {}
    key = json.dumps({"answer": result.get("answer"), "rows": data.get("rows")}, sort_keys=True, default=str)
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def summarize(s: Schedule, result: dict, changed: bool) -> str:
    data = result.get("data") or {}
    head = f"[dbrowser] {s.name}: {result.get('status')}" + (" (changed)" if changed else "")
    body = []
    if result.get("answer"):
        body.append(str(result["answer"])[:300])
    rows = data.get("rows") or []
    for r in rows[:5]:
        body.append(" | ".join(f"{k}: {v}" for k, v in r.items())[:200])
    if len(rows) > 5:
        body.append(f"... {len(rows) - 5} more rows")
    return head + ("\n" + "\n".join(body) if body else "")


RunFn = Callable[[Schedule], Awaitable[dict]]  # runs the schedule, returns the finished job dict
NotifyFn = Callable[[Schedule, str, dict], Awaitable[None]]


class Scheduler:
    def __init__(self, path: str | Path, run: RunFn, notify: NotifyFn, tick_s: float = 15.0):
        self.path = Path(path)
        self.run_fn, self.notify_fn, self.tick_s = run, notify, tick_s
        self._lock = threading.Lock()
        self._d: dict[str, Schedule] = {}
        if self.path.exists():
            self._d = {k: Schedule(**v) for k, v in json.loads(self.path.read_text(encoding="utf-8")).items()}
        self._task: asyncio.Task | None = None
        self._running: set[str] = set()
        self.notifications: list[dict] = []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self.path.write_text(json.dumps({k: asdict(v) for k, v in self._d.items()}, indent=1), encoding="utf-8")

    def add(self, s: Schedule) -> Schedule:
        if not (s.goal or s.workflow_id):
            raise ValueError("schedule needs a goal or a workflow_id")
        if not (s.every_minutes or s.daily_at):
            raise ValueError("schedule needs every_minutes or daily_at")
        if s.daily_at:
            hh, mm = s.daily_at.split(":")
            assert 0 <= int(hh) < 24 and 0 <= int(mm) < 60, "daily_at must be HH:MM"
        s.next_run = s.compute_next()
        self._d[s.id] = s
        self._save()
        return s

    def get(self, sid: str) -> Schedule | None:
        return self._d.get(sid)

    def list(self, client: str | None = None) -> list[Schedule]:
        return [s for s in self._d.values() if client is None or s.client == client]

    def delete(self, sid: str) -> bool:
        ok = self._d.pop(sid, None) is not None
        self._save()
        return ok

    def set_enabled(self, sid: str, enabled: bool) -> Schedule | None:
        s = self._d.get(sid)
        if s:
            s.enabled = enabled
            s.next_run = s.compute_next()
            self._save()
        return s

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    async def _loop(self) -> None:
        while True:
            now = time.time()
            for s in list(self._d.values()):
                if s.enabled and s.next_run <= now and s.id not in self._running:
                    asyncio.create_task(self.run_now(s.id))
            await asyncio.sleep(self.tick_s)

    async def run_now(self, sid: str) -> dict | None:
        s = self._d.get(sid)
        if s is None or sid in self._running:
            return None
        self._running.add(sid)
        try:
            s.next_run = s.compute_next()
            job = await self.run_fn(s)
            result = job.get("result") or {}
            d = digest(result)
            changed = s.last_digest is not None and d != s.last_digest
            first = s.last_digest is None
            s.last_digest, s.last_run = d, time.time()
            s.history = (
                s.history
                + [
                    {
                        "at": s.last_run,
                        "job": job.get("id"),
                        "status": result.get("status"),
                        "changed": changed,
                        "cost_usd": (result.get("usage") or {}).get("cost_usd"),
                    }
                ]
            )[-20:]
            self._save()
            if s.notify == "always" or (s.notify == "on_change" and (changed or first)):
                text = summarize(s, result, changed)
                note = {
                    "at": time.time(),
                    "schedule": s.id,
                    "client": s.client,
                    "text": text,
                    "job": job.get("id"),
                    "changed": changed,
                }
                self.notifications = (self.notifications + [note])[-200:]
                await self.notify_fn(s, text, note)
                if s.webhook:
                    try:
                        async with httpx.AsyncClient(timeout=10) as c:
                            await c.post(s.webhook, json={"text": text, **note})
                    except Exception:
                        pass
            return job
        finally:
            self._running.discard(sid)
