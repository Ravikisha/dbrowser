"""Clients (tenants) of one hosted backend: one token each, own extension link, own tasks, rules, stats.

Modes:
  * open (DB_API_TOKEN unset): requests without a token act as the built-in admin client "local".
    Meant for a single user on localhost.
  * hosted (DB_API_TOKEN set): that token is the admin; every other caller needs a client token
    created through POST /admin/clients.
"""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .rules import SiteRules


@dataclass
class Client:
    id: str
    name: str
    token: str
    admin: bool = False
    rules: dict = field(default_factory=dict)
    created: float = field(default_factory=time.time)

    @property
    def site_rules(self) -> SiteRules:
        return SiteRules.from_dict(self.rules)

    def public(self) -> dict:
        d = asdict(self)
        d["token"] = self.token[:4] + "…"
        return d


class ClientRegistry:
    def __init__(self, path: str | Path, admin_token: str = ""):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._by_id: dict[str, Client] = {}
        if self.path.exists():
            for d in json.loads(self.path.read_text(encoding="utf-8")):
                c = Client(**d)
                self._by_id[c.id] = c
        self.open_mode = not admin_token
        self.local = Client(
            id="local",
            name="local",
            token=admin_token or "",
            admin=True,
            rules=self._by_id["local"].rules if "local" in self._by_id else {},
        )
        self._by_id.pop("local", None)

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rows = [asdict(c) for c in self._by_id.values()]
        if self.local.rules:
            rows.append({**asdict(self.local), "token": ""})
        self.path.write_text(json.dumps(rows, indent=1), encoding="utf-8")

    def resolve(self, token: str | None) -> Client | None:
        if not token:
            return self.local if self.open_mode else None
        if self.local.token and secrets.compare_digest(token, self.local.token):
            return self.local
        for c in self._by_id.values():
            if secrets.compare_digest(token, c.token):
                return c
        return None

    def create(self, name: str, admin: bool = False, rules: dict | None = None) -> Client:
        c = Client(id=secrets.token_hex(4), name=name, token="dbc_" + secrets.token_urlsafe(24), admin=admin, rules=rules or {})
        with self._lock:
            self._by_id[c.id] = c
            self._save()
        return c

    def get(self, cid: str) -> Client | None:
        return self.local if cid == "local" else self._by_id.get(cid)

    def set_rules(self, cid: str, rules: dict) -> Client | None:
        c = self.get(cid)
        if c is None:
            return None
        c.rules = SiteRules.from_dict(rules).to_dict()
        with self._lock:
            self._save()
        return c

    def delete(self, cid: str) -> bool:
        with self._lock:
            ok = self._by_id.pop(cid, None) is not None
            self._save()
        return ok

    def list(self) -> list[Client]:
        return [self.local] + list(self._by_id.values())
