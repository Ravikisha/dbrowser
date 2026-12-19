"""Tiny helper shared by the recipes: talks to a running `dbrowser serve` over HTTP, standard library only."""

from __future__ import annotations

import json
import os
import time
import urllib.request

BASE = os.environ.get("DB_SERVER", "http://127.0.0.1:8000").rstrip("/")
TOKEN = os.environ.get("DB_API_TOKEN", "")


def call(method: str, path: str, body: dict | None = None) -> dict:
    headers = {"content-type": "application/json"}
    if TOKEN:
        headers["x-db-token"] = TOKEN
    req = urllib.request.Request(BASE + path, method=method, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def wait(kind: str, ident: str, timeout: float = 180) -> dict:
    """Poll /tasks/<id> or /teams/<id> until it is no longer running."""
    end = time.time() + timeout
    while time.time() < end:
        t = call("GET", f"/{kind}/{ident}")
        if kind == "teams" and not t.get("live"):
            return t
        if kind == "tasks" and t.get("status") not in ("queued", "running", "awaiting_approval"):
            return t
        time.sleep(1)
    raise TimeoutError(f"{kind}/{ident} still running after {timeout}s")
