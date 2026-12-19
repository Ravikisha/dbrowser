"""End-to-end: backend server + real Chromium with the dbrowser extension loaded + MCP tools."""

import asyncio
import os
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from playwright.async_api import async_playwright

from dbrowser.decision import FakeDecisionClient
from dbrowser.server import create_app

from .fakes import with_overrides

EXT = Path(__file__).resolve().parent.parent / "extension"
SRC = Path(__file__).resolve().parent.parent / "dbrowser" / "browser"


def test_extension_scripts_in_sync():
    for name in ("identity.js", "extractor.js", "pending.js", "cursor.js"):
        assert (EXT / name).read_text(encoding="utf-8") == (SRC / name).read_text(encoding="utf-8"), (
            f"extension/{name} differs from dbrowser/browser/{name}: run `python -m dbrowser.cli sync-extension`"
        )


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture
def server(cfg):
    cfg.api_token = "secret"
    cfg.show_actions = False
    from .test_platform import fake_llm

    app = create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm())
    port = _free_port()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    while not srv.started:
        time.sleep(0.05)
    yield f"127.0.0.1:{port}"
    srv.should_exit = True
    t.join(10)


@pytest.fixture
async def ext_browser(server, tmp_path):
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            str(tmp_path / "profile"),
            headless=True,
            channel="chromium",
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"],
        )
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
        await sw.evaluate(f"chrome.storage.local.set({{server: 'ws://{server}/ext', token: 'secret'}})")
        yield ctx
        await ctx.close()


async def test_extension_end_to_end(server, ext_browser, site_url):
    H = {"x-db-token": "secret"}
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=60) as c:
        # auth enforced
        assert (await c.get("/tasks")).status_code == 401

        # extension connects
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)
        assert (await c.get("/health", headers=H)).json()["extension"], "extension never connected"

        # ---- manual control through the user's browser
        tab = (await c.post("/browser/open", json={"url": f"{site_url}/index.html"}, headers=H)).json()
        assert tab["source"] == "extension"
        tid = tab["tab_id"]
        obs = (await c.post("/browser/observe", json={"tab_id": tid, "goal": "search"}, headers=H)).json()
        assert "text" in obs, obs
        assert 'searchbox "Search products"' in obs["text"]
        assert "Hidden button" not in obs["text"] and "Shadow newsletter" in obs["text"]
        ref = int(obs["text"].split('searchbox "Search products"')[0].rsplit("[", 1)[1].split("]")[0])

        r = (
            await c.post(
                "/browser/act", json={"tab_id": tid, "kind": "type", "ref": ref, "text": "laptop", "submit": True}, headers=H
            )
        ).json()
        assert r["ok"], r
        assert "results.html?q=laptop" in r["url"]
        assert "Laptop Pro 14" in r["text"]  # late-rendered list waited for (pending.js in MAIN world)

        shot = (await c.post("/browser/screenshot", json={"tab_id": tid}, headers=H)).json()
        assert len(shot["jpeg_base64"]) > 1000

        tabs = (await c.get("/browser/tabs", headers=H)).json()
        assert any(t["id"] == tid for t in tabs)

        # ---- full agent task in a new extension tab
        body = {
            "goal": "Search for laptop and add Laptop Pro 14 to cart",
            "start_url": f"{site_url}/index.html",
            "slots": {"query": "laptop"},
            "max_steps": 4,
            "browser": "extension",
        }
        jid = (await c.post("/tasks", json=body, headers=H)).json()["id"]
        for _ in range(300):
            j = (await c.get(f"/tasks/{jid}", headers=H)).json()
            if j["status"] != "running":
                break
            await asyncio.sleep(0.2)
        kinds = [s["action"]["kind"] for s in j["result"]["steps"]]
        assert kinds == ["type", "click", "click", "click"], j
        assert j["browser"] == "extension" and j["tab_id"] is not None
        page = next(p for p in ext_browser.pages if "product.html" in p.url)
        assert "Added to cart: Laptop Pro 14" in await page.inner_text("body")

        # ---- cancel
        body2 = dict(body, max_steps=50, goal="keep browsing forever")
        jid2 = (await c.post("/tasks", json=body2, headers=H)).json()["id"]
        await asyncio.sleep(0.5)
        await c.post(f"/tasks/{jid2}/cancel", headers=H)
        for _ in range(100):
            j2 = (await c.get(f"/tasks/{jid2}", headers=H)).json()
            if j2["status"] != "running":
                break
            await asyncio.sleep(0.1)
        assert j2["status"] in ("cancelled", "finished", "max_steps", "error")

    # ---- MCP tools against the same backend
    from mcp import Client

    import dbrowser.mcp_server as ms

    ms.SERVER, ms.TOKEN = f"http://{server}", "secret"
    async with Client(ms.mcp) as m:
        names = {t.name for t in (await m.list_tools()).tools}
        assert {"run_task", "browser_observe", "browser_act", "browser_open", "browser_screenshot"} <= names
        status = (await m.call_tool("browser_status", {})).content[0].text
        assert "extension connected" in status
        opened = (await m.call_tool("browser_open", {"url": f"{site_url}/product.html?name=Phone%20X"})).content[0].text
        mtid = int(opened.split("tab_id: ")[1].split("\n")[0])
        assert 'button "Add to cart"' in opened
        btn = int(opened.split('button "Add to cart"')[0].rsplit("[", 1)[1].split("]")[0])
        acted = (await m.call_tool("browser_act", {"tab_id": mtid, "kind": "click", "ref": btn})).content[0].text
        assert acted.startswith("OK") and "new text: Added to cart: Phone X" in acted
        res = (
            (
                await m.call_tool(
                    "run_task",
                    {
                        "goal": "Search for laptop and add Laptop Pro 14 to cart",
                        "start_url": f"{site_url}/index.html",
                        "values": {"query": "laptop"},
                    },
                )
            )
            .content[0]
            .text
        )
        assert "decision calls" in res and "type" in res
        img = (await m.call_tool("browser_screenshot", {"tab_id": mtid})).content[0]
        assert img.type == "image" and img.mime_type == "image/jpeg"


async def test_extension_iframe_extract_workflow(server, ext_browser, site_url):
    H = {"x-db-token": "secret"}
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=60) as c:
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)

        # same-origin iframe: read + type through the extension
        tid = (await c.post("/browser/open", json={"url": f"{site_url}/frame.html"}, headers=H)).json()["tab_id"]
        obs = (await c.post("/browser/observe", json={"tab_id": tid}, headers=H)).json()
        assert 'searchbox "Search products"' in obs["text"]
        ref = int(obs["text"].split('searchbox "Search products"')[0].rsplit("[", 1)[1].split("]")[0])
        r = (await c.post("/browser/act", json={"tab_id": tid, "kind": "type", "ref": ref, "text": "phone"}, headers=H)).json()
        assert r["ok"], r
        page = next(p for p in ext_browser.pages if p.url.endswith("frame.html"))
        frame = next(f for f in page.frames if f.url.endswith("index.html"))
        assert await frame.eval_on_selector("#q", "e => e.value") == "phone"

        # extraction from an open tab of the user's browser
        t2 = (await c.post("/browser/open", json={"url": f"{site_url}/results.html?q=laptop"}, headers=H)).json()["tab_id"]
        d = (await c.post("/extract", json={"tab_id": t2, "instruction": "products and prices"}, headers=H)).json()
        assert [r["product"] for r in d["rows"]] == ["Laptop Pro 14", "Laptop Air 13"]

        # record in the extension, replay in the extension with zero model calls
        body = {
            "goal": "Search for laptop and add Laptop Pro 14 to cart",
            "start_url": f"{site_url}/index.html",
            "max_steps": 4,
            "browser": "extension",
            "show": False,
        }
        jid = (await c.post("/tasks", json=body, headers=H)).json()["id"]
        for _ in range(300):
            j = (await c.get(f"/tasks/{jid}", headers=H)).json()
            if j["status"] != "running":
                break
            await asyncio.sleep(0.2)
        wf = (await c.post(f"/tasks/{jid}/save_workflow", json={"name": "ext buy"}, headers=H)).json()
        rid = (await c.post(f"/workflows/{wf['id']}/run", json={"browser": "extension", "show": False}, headers=H)).json()["id"]
        for _ in range(300):
            r = (await c.get(f"/tasks/{rid}", headers=H)).json()
            if r["status"] != "running":
                break
            await asyncio.sleep(0.2)
        assert r["status"] == "finished", (r["result"] or {}).get("answer")
        assert [s["action"]["source"] for s in r["result"]["steps"]] == ["replay"] * 4
        assert r["usage"].get("calls", 0) == 0
        carts = [p for p in ext_browser.pages if "product.html" in p.url]
        texts = [await p.inner_text("body") for p in carts]
        assert len(carts) >= 2 and all("Added to cart: Laptop Pro 14" in t for t in texts)


async def test_extension_status_matches_server(server, ext_browser):
    """Regression: two quick connect() calls opened two sockets; the replaced one's close flipped the
    panel to "disconnected" while the server still had a live connection."""
    H = {"x-db-token": "secret"}
    sw = ext_browser.service_workers[0]
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=30) as c:
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)
        for _ in range(3):
            await sw.evaluate("Promise.all([connect(), connect(), connect()])")
            await asyncio.sleep(1.0)
            assert await sw.evaluate("state.status") == "connected"
            assert (await c.get("/health", headers=H)).json()["extension"]
        # settings change => deliberate reconnect; must end connected, not stuck "disconnected"
        srv = await sw.evaluate("chrome.storage.local.get('server').then(s => s.server)")
        await sw.evaluate(f"chrome.storage.local.set({{server: '{srv}', token: 'secret', bump: Date.now()}})")
        await sw.evaluate("(() => { try { ws && ws.close(); } catch (e) {} ws = null; return connect(); })()")
        for _ in range(50):
            if await sw.evaluate("state.status") == "connected":
                break
            await asyncio.sleep(0.1)
        assert await sw.evaluate("state.status") == "connected"
        assert (await c.get("/health", headers=H)).json()["extension"]


async def test_panel_ui_runs_task_and_cursor_shows(server, ext_browser, site_url, tmp_path):
    """The built React side panel: connects, runs a task from the composer, renders the trace rail;
    the agent cursor overlay appears in the page."""
    sw = ext_browser.service_workers[0]
    ext_id = sw.url.split("/")[2]
    await sw.evaluate("chrome.storage.local.set({jobs: []})")
    panel = await ext_browser.new_page()
    await panel.set_viewport_size({"width": 420, "height": 760})
    await panel.goto(f"chrome-extension://{ext_id}/panel/index.html")
    await panel.get_by_text("connected", exact=True).wait_for(timeout=15000)
    await panel.screenshot(path=str(tmp_path / "panel_empty.png"))

    await panel.get_by_role("switch", name="New tab").click()
    await panel.get_by_role("button", name="Start URL").click()
    await panel.get_by_role("textbox", name="Start URL").fill(f"{site_url}/index.html")
    await panel.get_by_role("textbox", name="Task", exact=True).fill("Search for laptop and add Laptop Pro 14 to cart")
    await panel.get_by_role("button", name="Run task").click()

    # trace rail fills in; cursor overlay shows up in the agent's tab
    await panel.get_by_text("Type “laptop”", exact=False).wait_for(timeout=30000)
    site, cursor_seen = None, False
    for _ in range(100):
        site = next((p for p in ext_browser.pages if p.url.startswith(site_url)), None)
        try:
            seen = site and await site.evaluate(
                "!!document.querySelector('.__db_hl') && !!document.querySelector('.__db_hl').shadowRoot.querySelector('.cur')"
            )
        except Exception:  # page navigating between agent steps
            seen = False
        if seen:
            cursor_seen = True
            break
        await asyncio.sleep(0.1)
    assert site is not None and cursor_seen
    await panel.get_by_text("Click “Laptop Pro 14”").wait_for(timeout=30000)
    await panel.screenshot(path=str(tmp_path / "panel_run.png"))
    shot = tmp_path / "page_cursor.png"
    await site.screenshot(path=str(shot))
    # Optional: keep the screenshots for a visual check (DB_TEST_SHOTS_DIR=/some/dir pytest ...)
    shots_dir = os.environ.get("DB_TEST_SHOTS_DIR")
    if shots_dir:
        import shutil

        os.makedirs(shots_dir, exist_ok=True)
        for n in ("panel_empty.png", "panel_run.png", "page_cursor.png"):
            shutil.copy(tmp_path / n, os.path.join(shots_dir, n))


async def test_team_opens_tiled_windows_with_own_cursors(server, ext_browser, site_url):
    H = {"x-db-token": "secret"}
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=60) as c:
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)
        goal = (
            f"Open {site_url}/product.html?name=Laptop%20Pro%2014 and add Laptop Pro 14 to cart\n"
            f"Open {site_url}/product.html?name=Phone%20X and add Phone X to cart"
        )
        # one-per-line split; start urls come from navigation by the fallback; give explicit starts instead:
        tid = (
            await c.post(
                "/teams",
                headers=H,
                json={"goal": goal, "browser": "extension", "show": True, "layout": "windows", "mode": "auto"},
            )
        ).json()["id"]
        t = None
        for _ in range(400):
            t = (await c.get(f"/teams/{tid}", headers=H)).json()
            if not t["live"]:
                break
            await asyncio.sleep(0.25)
        assert len(t["members"]) == 2, t
        tabs = (await c.get("/browser/tabs", headers=H)).json()
        member_tabs = {m["tab_id"] for m in t["members"]}
        wins = {x["windowId"] for x in tabs if x["id"] in member_tabs}
        assert len(wins) == 2, (member_tabs, [(x["id"], x["windowId"], x["url"][-40:]) for x in tabs])  # own windows
        colors = await ext_browser.service_workers[0].evaluate(f"{list(member_tabs)}.map(tabColor)")
        assert len(set(colors)) == 2 or list(member_tabs)[0] % 5 == list(member_tabs)[1] % 5


async def test_selected_tabs_work_at_the_same_time(server, ext_browser, site_url):
    """Two already-open tabs, one goal each, run concurrently: their step time ranges overlap."""
    H = {"x-db-token": "secret"}
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=60) as c:
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)
        t1 = (await c.post("/browser/open", headers=H, json={"url": f"{site_url}/index.html"})).json()["tab_id"]
        t2 = (await c.post("/browser/open", headers=H, json={"url": f"{site_url}/index.html"})).json()["tab_id"]
        goal = "Search for laptop and add Laptop Pro 14 to cart\nSearch for phone and add Phone X to cart"
        r = (
            await c.post(
                "/tasks",
                headers=H,
                json={"goal": goal, "browser": "extension", "tab_ids": [t1, t2], "mode": "auto", "show": True},
            )
        ).json()
        assert r["kind"] == "team"
        for _ in range(400):
            t = (await c.get(f"/teams/{r['id']}", headers=H)).json()
            if not t["live"]:
                break
            await asyncio.sleep(0.25)
        assert {m["tab_id"] for m in t["members"]} == {t1, t2}
        runs = [(await c.get(f"/tasks/{m['id']}", headers=H)).json() for m in t["members"]]
        spans = []
        for j in runs:
            st = (j["result"] or {}).get("steps") or []
            assert st, j
            spans.append((min(s["t_start"] for s in st), max(s["t_start"] + s["ms"] / 1000 for s in st)))
        (a0, a1), (b0, b1) = spans
        assert max(a0, b0) < min(a1, b1), spans  # the two tabs were working at the same time
        texts = {}
        for p in ext_browser.pages:
            if "product.html" in p.url:
                texts[p.url] = await p.inner_text("body")
        assert any("Added to cart: Laptop Pro 14" in x for x in texts.values())
        assert any("Added to cart: Phone X" in x for x in texts.values())


async def test_parallel_fill_through_extension(server, ext_browser, site_url):
    H = {"x-db-token": "secret"}
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=60) as c:
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)
        r = (
            await c.post(
                "/tasks",
                headers=H,
                json={
                    "goal": "Create an account",
                    "start_url": f"{site_url}/form.html",
                    "browser": "extension",
                    "max_steps": 1,
                    "auto_slots": False,
                    "show": True,
                    "slots": {"first_name": "Ravi", "last_name": "K", "email": "r@example.com", "city": "Pune"},
                },
            )
        ).json()
        for _ in range(200):
            j = (await c.get(f"/tasks/{r['id']}", headers=H)).json()
            if j["status"] != "running":
                break
            await asyncio.sleep(0.2)
        step = j["result"]["steps"][0]
        assert step["action"]["kind"] == "fill_many" and len(step["action"]["fields"]) == 4, step
        page = next(p for p in ext_browser.pages if p.url.endswith("form.html"))
        assert await page.evaluate("() => [fn.value, ln.value, em.value, city.value]") == ["Ravi", "K", "r@example.com", "Pune"]


async def _groups(sw):
    return await sw.evaluate("chrome.tabGroups.query({}).then(gs => gs.map(g => ({title: g.title, color: g.color})))")


async def test_tab_group_shows_run_status(server, ext_browser, site_url):
    """A run's tab group is titled ⏳ while working and turns ✓ green when done."""
    H = {"x-db-token": "secret"}
    sw = ext_browser.service_workers[0]
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=60) as c:
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)
        r = (
            await c.post(
                "/tasks",
                headers=H,
                json={
                    "goal": "Search for laptop and add Laptop Pro 14 to cart",
                    "start_url": f"{site_url}/index.html",
                    "browser": "extension",
                    "max_steps": 4,
                    "show": True,
                },
            )
        ).json()
        seen_running = False
        for _ in range(300):
            gs = await _groups(sw)
            if any(g["title"].startswith("⏳ Search for laptop") and g["color"] == "purple" for g in gs):
                seen_running = True
            j = (await c.get(f"/tasks/{r['id']}", headers=H)).json()
            if j["status"] != "running":
                break
            await asyncio.sleep(0.15)
        assert seen_running
        expect = {"finished": ("✓", "green"), "success": ("✓", "green"), "max_steps": ("…", "orange"), "error": ("✕", "red")}[
            j["status"]
        ]
        for _ in range(40):
            gs = await _groups(sw)
            if any(g["title"].startswith(expect[0] + " Search for laptop") for g in gs):
                break
            await asyncio.sleep(0.1)
        assert any(g["title"].startswith(expect[0] + " Search for laptop") and g["color"] == expect[1] for g in gs), (
            j["status"],
            gs,
        )


async def test_team_group_turns_green_only_when_all_done(server, ext_browser, site_url):
    H = {"x-db-token": "secret"}
    sw = ext_browser.service_workers[0]
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=60) as c:
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)
        goal = (
            f"Open {site_url}/product.html?name=Laptop%20Pro%2014 and add Laptop Pro 14 to cart\n"
            f"Open {site_url}/product.html?name=Phone%20X and add Phone X to cart"
        )
        tid = (await c.post("/teams", headers=H, json={"goal": goal, "browser": "extension", "mode": "auto"})).json()["id"]
        statuses = set()
        for _ in range(400):
            t = (await c.get(f"/teams/{tid}", headers=H)).json()
            gs = [g for g in await _groups(sw) if "Open " in g["title"]]
            statuses |= {g["title"][0] for g in gs}
            if not t["live"]:
                break
            await asyncio.sleep(0.2)
        for _ in range(40):
            gs = [g for g in await _groups(sw) if "Open " in g["title"]]
            if gs and all(g["title"].startswith(("✓", "✋", "✕")) for g in gs):
                break
            await asyncio.sleep(0.1)
        assert "⏳" in statuses
        assert len(gs) == 1  # one group for the whole team (tabs layout, same window)
        assert gs[0]["title"][0] in "✓✋✕" and gs[0]["color"] in ("green", "orange", "red")


async def test_coordinate_click_and_team_tabs_close(server, ext_browser, site_url):
    H = {"x-db-token": "secret"}
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=60) as c:
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)
        tid = (await c.post("/browser/open", headers=H, json={"url": f"{site_url}/product.html?name=Phone%20X"})).json()["tab_id"]
        page = next(p for p in ext_browser.pages if "product.html?name=Phone" in p.url)
        box = await page.get_by_role("button", name="Add to cart").bounding_box()
        vp = await page.evaluate("[innerWidth, innerHeight]")
        x, y = int((box["x"] + box["width"] / 2) / vp[0] * 1000), int((box["y"] + box["height"] / 2) / vp[1] * 1000)
        r = (await c.post("/browser/act", headers=H, json={"tab_id": tid, "kind": "click_xy", "x": x, "y": y})).json()
        assert r["ok"], r
        assert "Added to cart: Phone X" in await page.inner_text("body")

        goal = (
            f"Open {site_url}/product.html?name=Laptop%20Pro%2014 and add Laptop Pro 14 to cart\n"
            f"Open {site_url}/product.html?name=Phone%20X and add Phone X to cart"
        )
        before = len(ext_browser.pages)
        t = (
            await c.post(
                "/tasks",
                headers=H,
                json={"goal": goal, "browser": "extension", "agents": "many", "mode": "auto", "close_when_done": True},
            )
        ).json()
        team = None
        for _ in range(400):
            team = (await c.get(f"/teams/{t['id']}", headers=H)).json()
            if not team["live"]:
                break
            await asyncio.sleep(0.25)
        if team["status"] == "finished" and all(m["status"] in ("finished", "success") for m in team["members"]):
            for _ in range(40):
                if len(ext_browser.pages) <= before:
                    break
                await asyncio.sleep(0.1)
            assert len(ext_browser.pages) <= before  # the agents' tabs were closed


# ---------------------------------------------------------------- races (regression tests for the flake hunt)
async def _wait_ext(c, H):
    for _ in range(100):
        if (await c.get("/health", headers=H)).json()["extension"]:
            return
        await asyncio.sleep(0.1)
    raise AssertionError("extension never connected")


async def test_concurrent_team_tabs_share_one_group(server, ext_browser):
    """addToGroup was query-then-create across awaits: tabs opened at the same moment each made their own group."""
    sw = ext_browser.service_workers[0]
    n = await sw.evaluate("""async () => {
        await Promise.all([0, 1, 2, 3, 4].map((i) => handle("open", {url: "about:blank", tile: {count: 5, index: i, layout: "tabs"}})));
        return (await chrome.tabGroups.query({title: GROUP_TITLE})).length;
    }""")
    assert n == 1, f"{n} 'dbrowser' groups for one team"


async def test_concurrent_tile_windows_share_one_measurement(server, ext_browser):
    """tileBase() cached after its await: agents opening together measured each other's new tiled windows."""
    sw = ext_browser.service_workers[0]
    sizes = await sw.evaluate("""async () => {
        tileBounds = null; tileAt = 0;
        const r = await Promise.all([0, 1, 2].map((i) => handle("open", {url: "about:blank", tile: {count: 3, index: i, layout: "windows"}})));
        const tabs = await Promise.all(r.map((x) => chrome.tabs.get(x.tabId)));
        const wins = await Promise.all(tabs.map((t) => chrome.windows.get(t.windowId)));
        return {base: tileBounds, w: wins.map((w) => w.width)};
    }""")
    assert sizes["base"]["width"] >= 960
    assert len(set(sizes["w"])) == 1, sizes  # same column width for everyone: one shared base


async def test_group_status_and_group_arrive_in_any_order(server, ext_browser):
    """group_status racing group creation must end with the status painted on the finished group."""
    sw = ext_browser.service_workers[0]
    title = await sw.evaluate("""async () => {
        const t = await chrome.tabs.create({url: "about:blank"});
        const key = "race-" + Date.now();
        await Promise.all([groupStatus(key, "finished"), groupRun(key, [t.id], "race title", "running"), groupStatus(key, "finished")]);
        const g = (await chrome.tabGroups.query({})).find((x) => x.title.includes("race title"));
        return g ? g.title : null;
    }""")
    assert title == "✓ race title", title


async def test_extension_commands_have_deadlines(server, ext_browser):
    sw = ext_browser.service_workers[0]
    msg = await sw.evaluate("""withTimeout("click", new Promise(() => {}), 50).then(() => "resolved", (e) => e.message)""")
    assert "'click' did not finish within 0.05s" in msg and "frozen" in msg
    ok = await sw.evaluate("""withTimeout("tabs", Promise.resolve(7), 50)""")
    assert ok == 7


async def test_extension_refuses_a_repointed_id(server, ext_browser, site_url):
    """The id of 'Add to cart' is moved onto 'Buy now' after the observation: the click is refused, nothing happens."""
    H = {"x-db-token": "secret"}
    swap = """() => {
      const a = document.getElementById('add'), b = document.getElementById('buy');
      const t = a.getAttribute('data-dbid'); a.setAttribute('data-dbid', b.getAttribute('data-dbid')); b.setAttribute('data-dbid', t);
    }"""
    async with httpx.AsyncClient(base_url=f"http://{server}", timeout=60) as c:
        for _ in range(100):
            if (await c.get("/health", headers=H)).json()["extension"]:
                break
            await asyncio.sleep(0.1)

        async def act(tid, kind, ref, **kw):
            return (await c.post("/browser/act", json={"tab_id": tid, "kind": kind, "ref": ref, **kw}, headers=H)).json()

        def ref_of(text, label):
            return int(text.split(label)[0].rsplit("[", 1)[1].split("]")[0])

        tid = (await c.post("/browser/open", json={"url": f"{site_url}/toctou.html"}, headers=H)).json()["tab_id"]
        page = next(p for p in ext_browser.pages if p.url.endswith("toctou.html"))
        text = (await c.post("/browser/observe", json={"tab_id": tid}, headers=H)).json()["text"]
        add, cart, note = (
            ref_of(text, 'button "Add to cart"'),
            ref_of(text, 'link "Cart (1)"'),
            ref_of(text, 'textbox "Gift note"'),
        )

        await page.evaluate(swap)
        r = await act(tid, "click", add)
        assert not r["ok"] and "page changed" in r["error"], r
        assert await page.inner_text("#msg") == ""  # nothing was clicked

        await page.evaluate(swap)  # moved back: matches again (the refused act re-observed the swapped page: look again)
        await c.post("/browser/observe", json={"tab_id": tid}, headers=H)
        r = await act(tid, "click", add)
        assert r["ok"], r
        assert await page.inner_text("#msg") == "Added to cart"

        # a counter that legitimately changed does not block the action
        await page.evaluate("document.getElementById('cart').textContent = 'Cart (7)'")
        r = await act(tid, "click", cart)
        assert r["ok"], r
        assert await page.inner_text("#msg") == "Opened cart"

        # typing into a different field than the one that was checked is refused too
        await page.evaluate(
            """() => { const a = document.getElementById('note'), b = document.getElementById('coupon');
              const t = a.getAttribute('data-dbid'); a.setAttribute('data-dbid', b.getAttribute('data-dbid')); b.setAttribute('data-dbid', t); }"""
        )
        r = await act(tid, "type", note, text="hello")
        assert not r["ok"] and "page changed" in r["error"], r
        assert await page.eval_on_selector("#coupon", "e => e.value") == ""

        # renamed in place after the observation
        text = (await c.post("/browser/observe", json={"tab_id": tid}, headers=H)).json()["text"]
        add = ref_of(text, 'button "Add to cart"')
        await page.evaluate("document.getElementById('add').textContent = 'Buy now'")
        r = await act(tid, "click", add)
        assert not r["ok"] and "page changed" in r["error"], r
