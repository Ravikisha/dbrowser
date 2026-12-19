"""Replay cache: (goal, page fingerprint) -> action stored by element *signature* (role+name),
not by id, so it survives id renumbering. A hit costs zero model tokens. Entries that fail
on replay are evicted ("a wrong cached click is worse than a slow click")."""

from __future__ import annotations

import json
import threading
from dataclasses import asdict
from pathlib import Path

from .actions import Action
from .observe import Observation


class ReplayCache:
    def __init__(self, path: str | None = None):
        self.path = Path(path) if path else None
        self._d: dict[str, dict] = {}
        self._lock = threading.Lock()
        if self.path and self.path.exists():
            self._d = json.loads(self.path.read_text(encoding="utf-8"))

    @staticmethod
    def _key(goal: str, obs: Observation, prev_sig: str = "") -> str:
        # prev_sig = signature of the action that led here: distinguishes states whose visible
        # elements are identical but which sit at different points of the trajectory.
        return f"{goal.strip().lower()}|{obs.fingerprint()}|{prev_sig}"

    def get(self, goal: str, obs: Observation, prev_sig: str = "") -> Action | None:
        entry = self._d.get(self._key(goal, obs, prev_sig))
        if not entry:
            return None
        act = Action(**entry["action"])
        if act.ref is not None:
            sig = entry.get("sig")
            match = [e for e in obs.elements if e.signature == sig]
            if len(match) != 1:
                return None  # ambiguous or gone: don't guess
            act.ref = match[0].id
        act.source = "cache"
        return act

    def put(self, goal: str, obs: Observation, action: Action, prev_sig: str = "") -> None:
        if action.kind in ("finish", "ask_user", "fail"):
            return
        sig = None
        if action.ref is not None:
            el = obs.by_id.get(action.ref)
            if not el:
                return
            sig = el.signature
        stored = asdict(action)
        stored["source"] = ""
        with self._lock:
            self._d[self._key(goal, obs, prev_sig)] = {"action": stored, "sig": sig}

    def evict(self, goal: str, obs: Observation, prev_sig: str = "") -> None:
        with self._lock:
            self._d.pop(self._key(goal, obs, prev_sig), None)

    def save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                self.path.write_text(json.dumps(self._d, indent=1), encoding="utf-8")

    def __len__(self) -> int:
        return len(self._d)


def action_sig(action: Action, obs: Observation) -> str:
    el = obs.by_id.get(action.ref) if action.ref is not None else None
    tgt = el.signature if el else ""
    return f"{action.kind}|{tgt}|{action.text or action.option or action.url or action.direction}"
