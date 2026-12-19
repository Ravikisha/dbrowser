"""Runs tasks and workflow replays, in parallel, either in the backend's own Chromium (one isolated
context per task) or in a client's real Chrome through their extension (one tab per task)."""

from __future__ import annotations

import asyncio
import dataclasses
from pathlib import Path

from .agent import Agent, Task, TaskResult
from .browser import BrowserPool, PageDriver
from .browser.ext_driver import ExtensionDriver
from .cache import ReplayCache
from .config import Config
from .decision import DecisionBackend
from .ext_hub import ExtensionHub
from .extract import extract_rows, to_csv
from .generative import LLMBackend
from .ledger import CallRecord, Ledger
from .rules import SiteRules
from .workflows import Replayer, Workflow


class Orchestrator:
    def __init__(
        self,
        cfg: Config,
        pool: BrowserPool,
        decision: DecisionBackend,
        llm: LLMBackend | None,
        cache: ReplayCache | None = None,
        hub: ExtensionHub | None = None,
        max_ext_tasks: int = 4,
    ):
        self.cfg, self.pool, self.decision, self.llm, self.cache, self.hub = cfg, pool, decision, llm, cache, hub
        self._ext_sems: dict[int, asyncio.Semaphore] = {}
        self._max_ext = max_ext_tasks

    def resolve_browser(self, browser: str, hub: ExtensionHub | None = None) -> str:
        hub = hub or self.hub
        if browser == "auto":
            return "extension" if hub is not None and hub.connected else "playwright"
        return browser

    async def run_task(
        self,
        task: Task,
        trace: bool = True,
        on_step=None,
        browser: str = "playwright",
        tab_id: int | None = None,
        on_tab=None,
        hub: ExtensionHub | None = None,
        rules: SiteRules | None = None,
        approver=None,
        extract: str | None = None,
        workflow: Workflow | None = None,
        values: dict | None = None,
        tile: dict | None = None,
    ) -> TaskResult:
        """Agent run (or workflow replay when `workflow` is given), then optional data extraction.
        on_step(step_log, usage) after every step; on_tab(tab_id) once the extension tab is known."""
        hub = hub or self.hub
        cfg = dataclasses.replace(self.cfg, show_actions=task.show) if task.show is not None else self.cfg
        browser = self.resolve_browser(browser, hub)
        start = workflow.start_url if workflow is not None and not task.start_url else task.start_url
        original_start = start
        if browser == "extension":
            if hub is None or not hub.connected:
                return TaskResult(task.id, "error", "no browser extension connected", [], {}, 0.0)
            sem = self._ext_sems.setdefault(id(hub), asyncio.Semaphore(self._max_ext))
            async with sem:
                if tab_id is None:
                    tab_id = (await hub.call("open", url=start or "about:blank", tile=tile, timeout=60))["tabId"]
                    start = None  # already opened there
                if on_tab:
                    on_tab(tab_id)
                driver = ExtensionDriver(hub, tab_id, cfg)
                res = await self._run(driver, task, start, cfg, trace, on_step, rules, approver, extract, workflow, values)
                res.start_url = res.start_url or original_start
                return res
        async with self.pool.context() as ctx:
            page = await ctx.new_page()
            return await self._run(
                PageDriver(page, cfg), task, start, cfg, trace, on_step, rules, approver, extract, workflow, values
            )

    async def _run(
        self, driver, task: Task, start: str | None, cfg: Config, trace: bool, on_step, rules, approver, extract, workflow, values
    ) -> TaskResult:
        ledger = Ledger(cfg.prices)
        step_cb = (lambda log: on_step(log, ledger.summary())) if on_step else None
        try:
            if workflow is not None:
                res = await Replayer(driver, self.decision, self.llm, cfg, ledger, rules, approver, step_cb, task.mode).run(
                    workflow, values, task_id=task.id, start_url=start
                )
            else:
                agent = Agent(
                    driver,
                    self.decision,
                    self.llm,
                    cfg,
                    ledger,
                    self.cache,
                    trace_path=Path(cfg.trace_dir) / f"{task.id}.jsonl" if trace else None,
                    on_step=step_cb,
                    rules=rules,
                    approver=approver,
                )
                res = await agent.run(dataclasses.replace(task, start_url=start))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            return TaskResult(task.id, "error", f"{type(e).__name__}: {e}", [], ledger.summary(), 0.0)
        if extract and self.llm is not None and res.status in ("finished", "success", "max_steps"):
            try:
                data, jr = await extract_rows(driver, self.llm, extract)
                ledger.record(
                    CallRecord(
                        "llm", self.llm.model, jr.input_tokens, 0, jr.cached_tokens, jr.output_tokens, jr.latency_ms, step=-2
                    )
                )
                data["csv"] = to_csv(data["columns"], data["rows"])
                res.data = data
            except Exception as e:
                res.data = {"error": f"{type(e).__name__}: {e}"}
            res.usage = ledger.summary()
        return res

    async def run_many(self, tasks: list[Task], trace: bool = True, browser: str = "playwright") -> list[TaskResult]:
        return await asyncio.gather(*(self.run_task(t, trace, browser=browser) for t in tasks))
