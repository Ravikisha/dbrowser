"""Browser pool.

Default: one Chromium process, one isolated BrowserContext per task ("multiple cursors").
Profile mode (cfg.profile_dir / DB_PROFILE_DIR): one persistent context that keeps cookies and
logins between runs; each task gets its own tab in it. Log in once by hand in the visible window.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from ..config import Config
from .page import PENDING_JS

# Background tabs/windows get throttled timers and no rAF; parallel workers need these off.
CHROME_ARGS = [
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
]


class BrowserPool:
    def __init__(self, cfg: Config, max_contexts: int = 4):
        self.cfg = cfg
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._persistent: BrowserContext | None = None
        self._sem = asyncio.Semaphore(max_contexts)
        self._start_lock = asyncio.Lock()
        self._manual: BrowserContext | None = None

    @property
    def started(self) -> bool:
        return self._pw is not None

    async def ensure_started(self) -> None:
        async with self._start_lock:
            if not self.started:
                await self.start()

    async def manual_page(self) -> Page:
        """Long-lived page for step-by-step control (MCP tools) when no extension is connected."""
        await self.ensure_started()
        if self._persistent:
            return await self._persistent.new_page()
        if self._manual is None:
            self._manual = await self._browser.new_context(viewport={"width": self.cfg.viewport_w, "height": self.cfg.viewport_h})
            await self._manual.add_init_script(PENDING_JS)
        return await self._manual.new_page()

    async def start(self) -> BrowserPool:
        self._pw = await async_playwright().start()
        if self.cfg.profile_dir:
            self._persistent = await self._pw.chromium.launch_persistent_context(
                self.cfg.profile_dir,
                headless=self.cfg.headless,
                args=CHROME_ARGS,
                viewport={"width": self.cfg.viewport_w, "height": self.cfg.viewport_h},
            )
            await self._persistent.add_init_script(PENDING_JS)
        else:
            self._browser = await self._pw.chromium.launch(headless=self.cfg.headless, args=CHROME_ARGS)
        return self

    async def stop(self) -> None:
        if self._manual:
            await self._manual.close()
            self._manual = None
        if self._persistent:
            await self._persistent.close()
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()
        self._browser = self._persistent = self._pw = None

    async def __aenter__(self) -> BrowserPool:
        return await self.start()

    async def __aexit__(self, *exc) -> None:
        await self.stop()

    @asynccontextmanager
    async def context(self) -> AsyncIterator[BrowserContext]:
        """Lease a context. Isolated per task by default; the shared logged-in one in profile mode
        (callers should open their own page and close it). Blocks when max_contexts are in use."""
        await self.ensure_started()
        async with self._sem:
            if self._persistent:
                shared = _SharedContext(self._persistent)
                try:
                    yield shared
                finally:
                    for p in shared._pages:
                        if not p.is_closed():
                            await p.close()
                return
            assert self._browser, "pool not started"
            opts: dict = {"viewport": {"width": self.cfg.viewport_w, "height": self.cfg.viewport_h}}
            if self.cfg.record_video_dir:
                opts["record_video_dir"] = self.cfg.record_video_dir
                opts["record_video_size"] = {"width": self.cfg.viewport_w, "height": self.cfg.viewport_h}
            ctx = await self._browser.new_context(**opts)
            await ctx.add_init_script(PENDING_JS)
            try:
                yield ctx
            finally:
                await ctx.close()


class _SharedContext:
    """Wraps the persistent context: new_page() works, pages opened through it close on exit."""

    def __init__(self, ctx: BrowserContext):
        self._ctx = ctx
        self._pages: list[Page] = []

    async def new_page(self) -> Page:
        page = await self._ctx.new_page()
        self._pages.append(page)
        return page

    def __getattr__(self, name):
        return getattr(self._ctx, name)
