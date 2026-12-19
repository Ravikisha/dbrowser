"""Page driver: settle-wait, structured observation, compressed screenshot, execution by element id."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path

from PIL import Image
from playwright.async_api import Page
from playwright.async_api import TimeoutError as PWTimeout

from ..config import Config
from ..observe import Observation

_IDENTITY = (Path(__file__).parent / "identity.js").read_text(encoding="utf-8")
# identity.js is inlined (not a page global) so page script cannot replace the functions that check it.
_EXTRACTOR = (
    "(() => {\n"
    + _IDENTITY
    + "\nreturn (\n"
    + (Path(__file__).parent / "extractor.js").read_text(encoding="utf-8")
    + "\n);\n})()"
)

PENDING_JS = (Path(__file__).parent / "pending.js").read_text(encoding="utf-8")
CURSOR_JS = (Path(__file__).parent / "cursor.js").read_text(encoding="utf-8")
CURSOR_COLORS = ["#6a4ce2", "#2f6feb", "#0e9f9a", "#c026d3", "#d97706"]

# Resolves once the DOM has been quiet for `quiet` ms AND no short timers / fetch / XHR are
# pending (counted by pending.js), or after `cap` ms. Returns the pending count at exit.
_SETTLE_JS = """
([quiet, cap]) => new Promise((resolve) => {
  const P = window.__dbPending || {n: 0};
  const st = window.__dbST || setTimeout;
  const start = performance.now(); let last = start;
  const bump = () => { last = performance.now(); };
  const mo = new MutationObserver(bump);
  const ro = new ResizeObserver(bump);
  mo.observe(document, {subtree: true, childList: true, attributes: true, characterData: true});
  if (document.body) ro.observe(document.body);
  const tick = () => {
    const now = performance.now();
    if ((now - last >= quiet && P.n <= 0) || now - start >= cap) {
      mo.disconnect(); ro.disconnect(); resolve(P.n);
    } else st(tick, 50);
  };
  tick();
})
"""


class ActionError(Exception):
    pass


class StaleElementError(ActionError):
    """The element carrying the id is not the one that was observed and checked: nothing was done, re-observe."""

    PREFIX = "page changed:"


# Checks the element an id points to against the identity it had when it was observed (see identity.js).
_VERIFY_JS = (
    _IDENTITY
    + """
return DBI.mismatch(el, exp);
"""
)
# Runs on the element handle: verify, then guard the real mouse events of the click that follows. The guard sits in the
# capture phase on the window and swallows pointerdown/mousedown/mouseup/click if the element stopped matching in the
# meantime. Returns a function that removes it and says whether it had to block anything.
_GUARD_JS = (
    "(el, exp) => {\n"
    + _IDENTITY
    + """
const why = DBI.mismatch(el, exp);
if (why) return { why };
const w = el.ownerDocument.defaultView;
let blocked = null;
const guard = (ev) => {
  const path = ev.composedPath ? ev.composedPath() : [];
  if (!path.includes(el)) return;
  const m = DBI.mismatch(el, exp);
  if (m) { blocked = m; ev.stopImmediatePropagation(); ev.preventDefault(); }
};
const types = ["pointerdown", "mousedown", "mouseup", "click"];
for (const t of types) w.addEventListener(t, guard, true);
return { done: () => { for (const t of types) w.removeEventListener(t, guard, true); return blocked; } };
}"""
)


async def bounded(aw, seconds: float, what: str):
    """Await with a deadline and a message that says what hung (page.evaluate has no timeout of its own)."""
    try:
        return await asyncio.wait_for(aw, seconds)
    except TimeoutError:
        raise ActionError(f"{what} did not finish within {seconds:g}s (page busy, hung script or a blocking dialog)") from None


class PageDriver:
    def __init__(self, page: Page, cfg: Config):
        self.page = page
        self.cfg = cfg
        self._cursor_pos = None
        # Parallel cursors: movement is concurrent, but focus-based writes (fill/select/click) must not interleave.
        self._write_lock = asyncio.Lock()

    async def wait(self, ms: int) -> None:
        await self.page.wait_for_timeout(ms)

    async def page_text(self) -> str:
        try:
            return await self.page.inner_text("body")
        except Exception:
            return ""

    async def goto(self, url: str) -> None:
        await self.page.goto(url, wait_until="domcontentloaded")

    async def settle(self) -> None:
        try:
            await self.page.wait_for_load_state("domcontentloaded", timeout=self.cfg.settle_cap_ms * 3)
            await bounded(
                self.page.evaluate(_SETTLE_JS, [self.cfg.settle_quiet_ms, self.cfg.settle_cap_ms]),
                self.cfg.settle_cap_ms / 1000 * 3 + 5,
                "waiting for the page to settle",
            )
        except Exception:
            # Navigation mid-evaluate destroys the context; one more short wait is enough.
            try:
                await self.page.wait_for_load_state("domcontentloaded", timeout=self.cfg.settle_cap_ms)
            except PWTimeout:
                pass

    async def observe(self) -> Observation:
        last: Exception | None = None
        for _ in range(3):
            try:
                raw = await bounded(self.page.evaluate(_EXTRACTOR), 20, "reading the page")
                return Observation.from_raw(raw)
            except Exception as e:
                last = e
                await self.settle()
        raise ActionError(f"could not extract page state: {last}")

    async def screenshot(self, clip: tuple[int, int, int, int] | None = None) -> bytes:
        """JPEG screenshot, downscaled. Note: on Gemini, image *token* cost is set by the
        `resolution` / media_resolution parameter, not by file size; downscaling only saves bandwidth."""
        kw = {"type": "png"}
        if clip:
            x, y, w, h = clip
            kw["clip"] = {"x": x, "y": y, "width": max(w, 1), "height": max(h, 1)}
            kw["full_page"] = True
        png = await self.page.screenshot(**kw)
        img = Image.open(io.BytesIO(png)).convert("RGB")
        if img.width > self.cfg.screenshot_max_width:
            h = round(img.height * self.cfg.screenshot_max_width / img.width)
            img = img.resize((self.cfg.screenshot_max_width, h), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=60, optimize=True)
        return buf.getvalue()

    async def highlight(self, ref: int | None, label: str, ms: int, kind: str = "click", cid: str | None = None) -> None:
        """Watch mode: a cursor glides to the target and shows what it is about to do.
        cid names extra cursors working on the same page at the same time (helpers get the next colours)."""
        try:
            await bounded(self.page.evaluate(CURSOR_JS), 10, "drawing the cursor")
            n = int(cid[1:]) if cid and cid[1:].isdigit() else 0
            pos = await bounded(
                self.page.evaluate(
                    "o => window.__dbCursor(o)",
                    {
                        "ref": ref,
                        "label": label,
                        "kind": kind,
                        "travel_ms": ms,
                        "cid": cid or "main",
                        "from": None if cid else self._cursor_pos,
                        "color": CURSOR_COLORS[(id(self.page) + n) % len(CURSOR_COLORS)],
                    },
                ),
                10 + ms / 1000,
                "moving the cursor",
            )
            if not cid:
                self._cursor_pos = pos
        except Exception:
            pass  # cosmetic only

    # ---- actions -------------------------------------------------------------------------
    async def _handle(self, ref: int):
        """The element carrying the id, in the page or any (same-origin) frame, as a handle that pins that node."""
        sel = f'[data-dbid="{int(ref)}"]'
        for frame in [self.page.main_frame] + [f for f in self.page.frames if f != self.page.main_frame]:
            try:
                h = await frame.query_selector(sel)
                if h:
                    return h
            except Exception:
                continue
        raise ActionError(f"element {ref} not found (stale id?)")

    async def _verified(self, ref: int, expect: dict | None):
        """Handle of the element, after checking it still is what was observed. The handle pins the node itself, so
        page script moving the data-dbid attribute afterwards cannot redirect the action to another element."""
        h = await self._handle(ref)
        if expect:
            why = await bounded(h.evaluate(f"(el, exp) => {{ {_VERIFY_JS} }}", expect), 10, "checking the element")
            if why:
                raise StaleElementError(
                    f"{StaleElementError.PREFIX} element {ref} no longer matches what was checked ({why}); re-observe"
                )
        return h

    async def click(self, ref: int, expect: dict | None = None) -> None:
        async with self._write_lock:
            h = await self._handle(ref)
            guard = None
            if expect:  # verifies and arms the guard in one evaluate
                g = await h.evaluate_handle(_GUARD_JS, expect)
                if why := await g.evaluate("g => g.why || null"):  # changed between the check above and now
                    raise StaleElementError(
                        f"{StaleElementError.PREFIX} element {ref} no longer matches what was checked ({why}); re-observe"
                    )
                guard = await g.evaluate_handle("g => g.done")
            try:
                await h.scroll_into_view_if_needed(timeout=3000)
                await h.click(timeout=5000)
            finally:
                blocked = None
                if guard is not None:
                    try:
                        blocked = await guard.evaluate("done => done()")
                    except Exception:
                        pass  # navigation destroyed the context: the click went through
            if blocked:
                raise StaleElementError(
                    f"{StaleElementError.PREFIX} element {ref} changed during the click, click blocked ({blocked}); re-observe"
                )

    async def type(self, ref: int, text: str, submit: bool = False, expect: dict | None = None) -> None:
        async with self._write_lock:
            h = await self._verified(ref, expect)
            await h.fill(text, timeout=5000)
            if submit:
                await h.press("Enter")

    async def select(self, ref: int, option: str, expect: dict | None = None) -> None:
        async with self._write_lock:
            h = await self._verified(ref, expect)
            await self._select(h, option)

    async def _select(self, h, option: str) -> None:
        try:
            await h.select_option(label=option, timeout=5000)
        except Exception:
            labels = await h.evaluate("el => Array.from(el.options).map(o => o.text.trim())")
            match = next((lb for lb in labels if option.strip().lower() in lb.lower()), None)
            if match is None:
                await h.select_option(value=option, timeout=5000)
            else:
                await h.select_option(label=match, timeout=5000)

    async def click_xy(self, x: int, y: int) -> None:
        vw, vh = self.page.viewport_size["width"], self.page.viewport_size["height"]
        async with self._write_lock:
            await self.page.mouse.click(x / 1000 * vw, y / 1000 * vh)

    async def type_xy(self, x: int | None, y: int | None, text: str, submit: bool = False) -> None:
        async with self._write_lock:
            if x is not None and y is not None:
                vw, vh = self.page.viewport_size["width"], self.page.viewport_size["height"]
                await self.page.mouse.click(x / 1000 * vw, y / 1000 * vh)
            await self.page.keyboard.press("Control+A")
            await self.page.keyboard.insert_text(text)
            if submit:
                await self.page.keyboard.press("Enter")

    async def scroll(self, direction: str = "down") -> None:
        dy = self.cfg.viewport_h * 0.8 * (1 if direction == "down" else -1)
        await self.page.mouse.wheel(0, dy)

    async def back(self) -> None:
        await self.page.go_back(wait_until="domcontentloaded")

    async def navigate(self, url: str) -> None:
        await self.goto(url)
