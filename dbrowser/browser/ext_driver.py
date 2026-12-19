"""Driver that acts in the user's own Chrome through the extension (same interface as PageDriver)."""

from __future__ import annotations

import asyncio
import base64
import io

from PIL import Image

from ..config import Config
from ..ext_hub import ExtensionHub
from ..observe import Observation
from .page import ActionError, StaleElementError


class ExtensionDriver:
    def __init__(self, hub: ExtensionHub, tab_id: int, cfg: Config):
        self.hub = hub
        self.tab_id = int(tab_id)
        self.cfg = cfg

    async def _call(self, op: str, timeout: float = 30, **args):
        try:
            return await self.hub.call(op, timeout=timeout, tabId=self.tab_id, **args)
        except Exception as e:  # surface as ActionError so the agent records + recovers
            if StaleElementError.PREFIX in str(e):
                raise StaleElementError(str(e)) from e
            raise ActionError(str(e)) from e

    async def wait(self, ms: int) -> None:
        await asyncio.sleep(ms / 1000)

    async def goto(self, url: str) -> None:
        await self._call("navigate", url=url, timeout=60)

    async def navigate(self, url: str) -> None:
        await self.goto(url)

    async def back(self) -> None:
        await self._call("back", timeout=30)

    async def settle(self) -> None:
        try:
            await self._call(
                "settle",
                quiet=self.cfg.settle_quiet_ms,
                cap=self.cfg.settle_cap_ms,
                timeout=self.cfg.settle_cap_ms / 1000 * 4 + 10,
            )
        except ActionError:
            pass  # navigation in progress etc.; observe() retries

    async def observe(self) -> Observation:
        last = None
        for _ in range(3):
            try:
                return Observation.from_raw(await self._call("observe"))
            except ActionError as e:
                last = e
                await self.settle()
        raise ActionError(f"could not extract page state: {last}")

    async def page_text(self) -> str:
        try:
            return await self._call("text") or ""
        except ActionError:
            return ""

    async def screenshot(self, clip=None) -> bytes:
        data_url = await self._call("screenshot", timeout=20)
        raw = base64.b64decode(data_url.split(",", 1)[1])
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        if clip:
            x, y, w, h = clip
            img = img.crop((x, y, x + w, y + h))
        if img.width > self.cfg.screenshot_max_width:
            img = img.resize(
                (self.cfg.screenshot_max_width, round(img.height * self.cfg.screenshot_max_width / img.width)), Image.LANCZOS
            )
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=60, optimize=True)
        return buf.getvalue()

    async def highlight(self, ref, label: str, ms: int, kind: str = "click", cid: str | None = None) -> None:
        try:
            await self._call("highlight", ref=ref, label=label, ms=ms, kind=kind, cid=cid, timeout=10)
        except ActionError:
            pass

    async def click(self, ref: int, expect: dict | None = None) -> None:
        await self._call("click", ref=int(ref), expect=expect)

    async def type(self, ref: int, text: str, submit: bool = False, expect: dict | None = None) -> None:
        await self._call("type", ref=int(ref), text=text, submit=submit, expect=expect)

    async def select(self, ref: int, option: str, expect: dict | None = None) -> None:
        await self._call("select", ref=int(ref), option=option, expect=expect)

    async def click_xy(self, x: int, y: int) -> None:
        await self._call("click_xy", x=int(x), y=int(y))

    async def type_xy(self, x, y, text: str, submit: bool = False) -> None:
        await self._call("type_xy", x=x, y=y, text=text, submit=submit)

    async def scroll(self, direction: str = "down") -> None:
        await self._call("scroll", direction=direction)
