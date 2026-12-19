"""Finished runs (tasks and teams) saved to SQLite so they survive a server restart."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path


class RunStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, client TEXT, kind TEXT, "
                         "created REAL, data TEXT)")
        self._db.execute("CREATE INDEX IF NOT EXISTS runs_client ON runs(client, created)")
        self._db.commit()

    def put(self, rid: str, client: str, kind: str, data: dict) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)",
                             (rid, client, kind, data.get("created") or time.time(), json.dumps(data, default=str)))
            self._db.commit()

    def get(self, rid: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT data FROM runs WHERE id=?", (rid,)).fetchone()
        return json.loads(row[0]) if row else None

    def recent(self, client: str | None, kind: str | None = None, limit: int = 50) -> list[dict]:
        q, args = "SELECT data FROM runs WHERE 1=1", []
        if client is not None:
            q += " AND client=?"
            args.append(client)
        if kind is not None:
            q += " AND kind=?"
            args.append(kind)
        q += " ORDER BY created DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            return [json.loads(r[0]) for r in self._db.execute(q, args).fetchall()]

    def close(self) -> None:
        with self._lock:
            self._db.close()
