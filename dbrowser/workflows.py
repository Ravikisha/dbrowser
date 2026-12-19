"""Record & replay: a finished task becomes a saved workflow that replays with (almost) no model calls.

Each recorded step stores the target element's *signature* (role + name + row context), never its id.
Replay finds the element by exact signature (0 tokens). If the page drifted, one small Decision 1
choice re-finds it; if that fails too, the normal agent takes over from the current page with the
workflow's goal. Steps that needed approval when recorded need approval again on every replay.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .actions import Action
from .agent import Agent, StepLog, Task, TaskResult, execute_action
from .config import Config
from .decision import DecisionBackend, Question, text_block
from .generative import LLMBackend
from .ledger import CallRecord, Ledger
from .observe import Observation
from .rank import top_k
from .redact import looks_secret_field
from .rules import APPROVAL_TEXT, SiteRules, label_risk

REPLAYABLE = {"click", "type", "select", "scroll", "back", "navigate"}


@dataclass
class WorkflowStep:
    kind: str
    sig: str | None = None
    role: str | None = None
    name: str | None = None
    ctx: str | None = None
    text: str | None = None
    submit: bool = False
    option: str | None = None
    url: str | None = None
    direction: str = "down"
    slot_key: str | None = None
    approval: str | None = None  # kind if this step needed approval when recorded

    def describe(self) -> str:
        tgt = f' {self.role} "{self.name}"' if self.name is not None else ""
        extra = f' "{self.text}"' if self.text else (f' "{self.option}"' if self.option else "")
        return f"{self.kind}{tgt}{extra}" + (f" ({self.ctx})" if self.ctx else "")


@dataclass
class Workflow:
    name: str
    goal: str
    start_url: str | None
    steps: list[WorkflowStep]
    slots: dict[str, str] = field(default_factory=dict)  # default values; override per run
    extract: str | None = None  # optional data-extraction instruction run at the end
    client: str = "local"
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    created: float = field(default_factory=time.time)
    runs: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Workflow:
        d = dict(d)
        d["steps"] = [WorkflowStep(**s) for s in d.get("steps", [])]
        return cls(**d)

    @classmethod
    def from_result(cls, name: str, goal: str, result: dict, client: str = "local", extract: str | None = None) -> Workflow:
        steps = []
        flat = []
        for s in result.get("steps", []):
            a = s.get("action", {})
            if a.get("kind") == "fill_many" and not s.get("error"):
                for f in a.get("fields", []):
                    flat.append({**s, "action": f, "target": f.get("target"), "slot_key": f.get("slot_key")})
            else:
                flat.append(s)
        secret_keys = set()  # credentials are never stored in a workflow: they are supplied when it runs
        for s in flat:
            a = s.get("action", {})
            if a.get("kind") not in REPLAYABLE or s.get("error"):
                continue
            if s.get("approval") and not str(s["approval"]).endswith((":approve", ":auto")):
                continue
            t = s.get("target") or {}
            secret = a["kind"] == "type" and looks_secret_field(
                t.get("name"), t.get("ctx"), t.get("sig"), (s.get("slot_key") or "").replace("_", " ")
            )
            if secret and s.get("slot_key"):
                secret_keys.add(s["slot_key"])
            steps.append(
                WorkflowStep(
                    kind=a["kind"],
                    sig=t.get("sig"),
                    role=t.get("role"),
                    name=t.get("name"),
                    ctx=t.get("ctx"),
                    text=None if secret else a.get("text"),
                    submit=bool(a.get("submit")),
                    option=a.get("option"),
                    url=a.get("url"),
                    direction=a.get("direction", "down"),
                    slot_key=s.get("slot_key"),
                    approval=str(s["approval"]).split(":")[0] if s.get("approval") else None,
                )
            )
        if not steps:
            raise ValueError("task has no replayable steps")
        first_url = next((s.get("url") for s in result.get("steps", []) if s.get("url")), None)
        slots = {
            k: ("" if k in secret_keys or looks_secret_field(str(k).replace("_", " ")) else v)
            for k, v in (result.get("slots") or {}).items()
        }
        return cls(
            name=name,
            goal=goal,
            start_url=result.get("start_url") or first_url,
            steps=steps,
            slots=slots,
            client=client,
            extract=extract,
        )


class WorkflowStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._d: dict[str, Workflow] = {}
        if self.path.exists():
            self._d = {k: Workflow.from_dict(v) for k, v in json.loads(self.path.read_text(encoding="utf-8")).items()}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({k: v.to_dict() for k, v in self._d.items()}, indent=1), encoding="utf-8")

    def put(self, wf: Workflow) -> Workflow:
        with self._lock:
            self._d[wf.id] = wf
            self._save()
        return wf

    def get(self, wid: str) -> Workflow | None:
        return self._d.get(wid)

    def delete(self, wid: str) -> bool:
        with self._lock:
            ok = self._d.pop(wid, None) is not None
            self._save()
        return ok

    def list(self, client: str | None = None) -> list[Workflow]:
        return [w for w in self._d.values() if client is None or w.client == client]

    def bump(self, wid: str) -> None:
        with self._lock:
            if wid in self._d:
                self._d[wid].runs += 1
                self._save()


class Replayer:
    def __init__(
        self,
        driver,
        decision: DecisionBackend,
        llm: LLMBackend | None,
        cfg: Config,
        ledger: Ledger,
        rules: SiteRules | None = None,
        approver=None,
        on_step=None,
        mode: str = "ask",
    ):
        self.mode = mode
        self.d, self.decision, self.llm, self.cfg, self.ledger = driver, decision, llm, cfg, ledger
        self.rules = rules or SiteRules()
        self.approver = approver
        self.on_step = on_step

    async def _find(self, step: WorkflowStep, obs: Observation, idx: int) -> tuple[int | None, str]:
        exact = [e for e in obs.elements if e.signature == step.sig]
        if len(exact) == 1:
            return exact[0].id, "replay"
        loose = [e for e in obs.elements if e.role == step.role and e.name == step.name]
        if len(loose) == 1:
            return loose[0].id, "replay"
        cands = top_k(obs.elements, f"{step.name} {step.ctx or ''}", 30)
        if len(cands) < 2:
            return None, "drift"
        opts = {f"e{e.id}": e.line() for e in cands}
        opts["none"] = "No listed element matches."
        try:
            resp = await self.decision.decide(
                [text_block(f"Recorded step: {step.describe()}\n{obs.serialize(cands)}")],
                {"target": Question("choice", "Which element is the same as the recorded step's target?", opts)},
            )
        except Exception:
            return None, "drift"
        self.ledger.record(
            CallRecord(
                "decision", self.decision.model, resp.input_tokens, resp.image_tokens, latency_ms=resp.latency_ms, step=idx
            )
        )
        a = resp.answers.get("target")
        if a and a.choice and a.choice != "none" and a.confidence >= self.cfg.tau_target:
            return int(a.choice.lstrip("e")), "decision"
        return None, "drift"

    async def run(
        self, wf: Workflow, values: dict[str, str] | None = None, task_id: str | None = None, start_url: str | None = None
    ) -> TaskResult:
        t0 = time.perf_counter()
        values = {**wf.slots, **(values or {})}
        steps: list[StepLog] = []
        status, answer = "finished", None
        url = start_url if start_url is not None else wf.start_url
        tid = task_id or uuid.uuid4().hex[:10]
        if url:
            blocked = self.rules.check_url(url)
            if blocked:
                return TaskResult(tid, "blocked", blocked, [], self.ledger.summary(), 0.0, values, url)
            await self.d.goto(url)
        for i, st in enumerate(wf.steps):
            ts = time.perf_counter()
            await self.d.settle()
            obs = await self.d.observe()
            blocked = self.rules.check_url(obs.url)
            if blocked:
                status, answer = "blocked", blocked
                break
            ref, source = None, "replay"
            if st.kind in ("click", "type", "select"):
                ref, source = await self._find(st, obs, i)
                if ref is None:
                    return await self._fallback(wf, values, steps, tid, t0, i)
            text = values.get(st.slot_key, st.text) if st.slot_key else st.text
            option = values.get(st.slot_key, st.option) if st.slot_key else st.option
            action = Action(
                st.kind, ref=ref, text=text, submit=st.submit, option=option, url=st.url, direction=st.direction, source=source
            )
            log = StepLog(
                i,
                obs.url,
                len(obs.elements),
                0,
                action.to_dict(),
                target={"sig": st.sig, "role": st.role, "name": st.name, "ctx": st.ctx},
                slot_key=st.slot_key,
            )
            floor = (
                label_risk(st.name, visible=None)
                if st.kind == "click"
                else (label_risk(None, href=st.url) if st.kind == "navigate" else None)
            )
            if floor not in self.rules.approve_kinds:
                floor = None
            needs = (
                st.approval
                or floor
                or ("host" if self.rules.host_needs_approval(obs.url) else None)
                or ("step" if self.mode == "strict" else None)
            )
            if needs:
                kind = needs
                if self.mode == "auto":  # same rule as Agent._ask: unattended runs cannot wave these through
                    verdict = (
                        "timeout"
                        if kind in ("login", "captcha", "injection") or (kind == "payment" and not self.rules.auto_payments)
                        else "auto"
                    )
                else:
                    verdict = (
                        "timeout"
                        if self.approver is None
                        else await self.approver(
                            {
                                "kind": kind,
                                "title": APPROVAL_TEXT.get(kind, "Approval needed"),
                                "detail": st.describe(),
                                "step": i,
                                "url": obs.url,
                                "action": action.to_dict(),
                                "options": ["approve", "reject"],
                            }
                        )
                    )
                log.approval = f"{kind}:{verdict}"
                if verdict not in ("approve", "auto"):
                    status = "rejected" if verdict == "reject" else "needs_user"
                    answer = f"{APPROVAL_TEXT.get(kind, 'Approval needed')}: {st.describe()}"
                    log.ms = (time.perf_counter() - ts) * 1000
                    steps.append(log)
                    break
            if self.cfg.show_actions:
                await self.d.highlight(ref, action.human(st.name or ""), self.cfg.show_delay_ms, kind=st.kind)
            try:
                await execute_action(self.d, action, obs.by_id.get(ref) if ref is not None else None, require_observed=True)
            except Exception as e:
                log.error = f"{type(e).__name__}: {str(e)[:200]}"
                log.ms = (time.perf_counter() - ts) * 1000
                steps.append(log)
                if self.on_step:
                    self.on_step(log)
                return await self._fallback(wf, values, steps, tid, t0, i + 1)
            log.ms = (time.perf_counter() - ts) * 1000
            steps.append(log)
            if self.on_step:
                self.on_step(log)
        await self.d.settle()
        return TaskResult(tid, status, answer, steps, self.ledger.summary(), (time.perf_counter() - t0) * 1000, values, url)

    async def _fallback(self, wf: Workflow, values: dict, steps: list[StepLog], tid: str, t0: float, at: int) -> TaskResult:
        """Page changed too much: the regular agent continues from here with the workflow's goal."""
        agent = Agent(
            self.d,
            self.decision,
            self.llm,
            self.cfg,
            self.ledger,
            None,
            on_step=self.on_step,
            rules=self.rules,
            approver=self.approver,
        )
        sub = await agent.run(Task(goal=wf.goal, start_url=None, slots=values, auto_slots=False, id=tid, mode=self.mode))
        for s in sub.steps:
            s.step += len(steps)
            s.escalated = f"replay_drift@{at}" + (f"/{s.escalated}" if s.escalated else "")
        return TaskResult(
            tid,
            sub.status,
            sub.answer,
            steps + sub.steps,
            self.ledger.summary(),
            (time.perf_counter() - t0) * 1000,
            values,
            wf.start_url,
        )
