// dbrowser agent: service worker. Holds the WebSocket to the backend and executes its commands
// in the user's real tabs. All page access goes through chrome.scripting (no debugger banner).
const DEFAULT_SERVER = "ws://127.0.0.1:8000/ext";
const GROUP_TITLE = "dbrowser";

let ws = null;
let connecting = false; // guards the await below: two quick connect() calls must not open two sockets
let state = { status: "disconnected", server: DEFAULT_SERVER, error: "" };
let retryMs = 1000;
let retryTimer = null;

chrome.sidePanel?.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});

async function settings() {
  const s = await chrome.storage.local.get(["server", "token"]);
  return { server: s.server || DEFAULT_SERVER, token: s.token || "" };
}

function setState(patch) {
  state = { ...state, ...patch };
  chrome.runtime.sendMessage({ type: "state", state }).catch(() => {});
  chrome.action.setBadgeText({ text: state.status === "connected" ? "" : "!" }).catch(() => {});
  chrome.action.setBadgeBackgroundColor({ color: "#b91c1c" }).catch(() => {});
}

async function connect() {
  clearTimeout(retryTimer);
  if (connecting) return;
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
    if (ws.readyState === WebSocket.OPEN && state.status !== "connected" && state.status !== "rejected") setState({ status: "connected" });
    return;
  }
  connecting = true;
  let sock;
  try {
    const { server, token } = await settings();
    setState({ status: "connecting", server, error: "" });
    sock = new WebSocket(server);
    sock.__token = token;
  } catch (e) {
    setState({ status: "disconnected", error: String(e) });
    return scheduleRetry();
  } finally {
    connecting = false;
  }
  ws = sock;
  const token = sock.__token;
  sock.onopen = () =>
    sock.send(JSON.stringify({ type: "hello", token, version: chrome.runtime.getManifest().version, ua: navigator.userAgent }));
  sock.onmessage = async (ev) => {
    let m;
    try { m = JSON.parse(ev.data); } catch { return; }
    if (sock !== ws) return; // stale socket: ignore
    if (m.type === "welcome") { retryMs = 1000; return setState({ status: "connected" }); }
    if (m.type === "rejected") return setState({ status: "rejected", error: m.reason });
    if (m.type === "pong") return;
    if (m.type === "event") return onEvent(m);
    if (m.id == null) return;
    try {
      const args = m.args || {};
      const result = await withTimeout(m.op, handle(m.op, args), m.op === "settle" ? (args.cap || 3000) * 4 + 5000 : undefined);
      sock.send(JSON.stringify({ id: m.id, ok: true, result: result === undefined ? null : result }));
    } catch (e) {
      sock.send(JSON.stringify({ id: m.id, ok: false, error: String((e && e.message) || e) }));
    }
  };
  sock.onclose = () => {
    if (ws !== sock) return; // an older/replaced socket closing must not flip the status
    ws = null;
    if (state.status !== "rejected") setState({ status: "disconnected" });
    scheduleRetry();
  };
  sock.onerror = () => {};
}

function scheduleRetry() {
  clearTimeout(retryTimer);
  retryTimer = setTimeout(connect, retryMs);
  retryMs = Math.min(retryMs * 2, 15000);
}

function onEvent(ev) {
  const id = `${ev.kind}-${ev.task_id || Date.now()}`;
  const title = ev.kind === "approval" ? `Approval needed: ${ev.title}` : ev.title || "dbrowser";
  const message = (ev.kind === "approval" ? `${ev.detail}\nOpen the dbrowser panel to approve.` : ev.text || "").slice(0, 400);
  chrome.notifications.create(id, { type: "basic", iconUrl: "icon128.png", title, message,
    requireInteraction: ev.kind === "approval", priority: ev.kind === "approval" ? 2 : 0 }).catch(() => {});
  chrome.runtime.sendMessage({ type: "event", event: ev }).catch(() => {});
}

// Keep-alive: WebSocket traffic keeps an MV3 worker alive; the alarm revives a killed one.
setInterval(() => { if (ws && ws.readyState === WebSocket.OPEN) ws.send('{"type":"ping"}'); }, 20000);
chrome.alarms.create("dbrowser-keepalive", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(() => connect());
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.storage.onChanged.addListener((ch) => {
  if (ch.server || ch.token) { try { ws && ws.close(); } catch {} ws = null; retryMs = 500; connect(); }
});
chrome.runtime.onMessage.addListener((msg, _s, reply) => {
  if (msg.type === "getState") { reply(state); return; }
  if (msg.type === "reconnect") { try { ws && ws.close(); } catch {} ws = null; connect(); reply(true); }
});
connect();

// Every command gets a deadline: a frozen tab or a page stuck in a dialog must come back as an error the agent can
// act on, not as a promise that never settles. (The backend has its own, slightly longer, timeout per call.)
const OP_TIMEOUT_MS = { open: 55000, navigate: 50000, back: 25000, settle: 40000, screenshot: 18000, highlight: 9000 };
function withTimeout(op, p, ms = OP_TIMEOUT_MS[op] || 28000) {
  p = Promise.resolve(p);
  let t;
  const limit = new Promise((_, rej) => { t = setTimeout(() => rej(new Error(`'${op}' did not finish within ${ms / 1000}s (tab frozen, page busy or a dialog is open)`)), ms); });
  return Promise.race([p, limit]).finally(() => clearTimeout(t));
}

// ------------------------------------------------------------------ run groups
// Each run (task or team) gets its own tab group; the title prefix + colour show its status at a glance.
const GROUP_STATUS = {
  running: { p: "⏳", c: "purple" },
  awaiting_approval: { p: "✋", c: "yellow" },
  finished: { p: "✓", c: "green" },
  success: { p: "✓", c: "green" },
  error: { p: "✕", c: "red" },
  blocked: { p: "✕", c: "red" },
  rejected: { p: "■", c: "grey" },
  cancelled: { p: "■", c: "grey" },
  needs_user: { p: "✋", c: "orange" },
  max_steps: { p: "…", c: "orange" },
};
const runGroups = new Map(); // key -> { title, status, gids: Map(windowId -> groupId) }

// Calls for the same run are serialised: a team starts several agents at once, and without this each one
// would find no group yet and create its own (two groups for one team).
const groupLocks = new Map();
function groupRun(key, tabIds, title, status) {
  const prev = groupLocks.get(key) || Promise.resolve();
  const run = prev.then(() => groupRunNow(key, tabIds, title, status));
  groupLocks.set(key, run.catch(() => {}));
  return run;
}

// group_status goes through the same chain, so it can never paint half-way through a group being built.
function groupStatus(key, status) {
  const prev = groupLocks.get(key) || Promise.resolve();
  const run = prev.then(() => {
    let g = runGroups.get(key);
    if (!g) { g = { title: "dbrowser", status, gids: new Map(), early: true }; runGroups.set(key, g); }
    g.status = status;
    return paintGroup(key);
  });
  groupLocks.set(key, run.catch(() => {}));
  return run;
}

async function groupRunNow(key, tabIds, title, status) {
  let g = runGroups.get(key);
  if (!g) { g = { title: (title || "dbrowser").slice(0, 28), status: status || "running", gids: new Map() }; runGroups.set(key, g); }
  else if (g.early && title) { g.title = title.slice(0, 28); g.early = false; } // status arrived before the group
  for (const tabId of tabIds) {
    const tab = await chrome.tabs.get(tabId);
    let gid = g.gids.get(tab.windowId);
    if (gid != null) { try { await chrome.tabGroups.get(gid); } catch { gid = null; } }
    // tabs.group with a group from another window would MOVE the tab, so groups are per window
    gid = gid != null
      ? await chrome.tabs.group({ tabIds: [tabId], groupId: gid })
      : await chrome.tabs.group({ tabIds: [tabId], createProperties: { windowId: tab.windowId } });
    g.gids.set(tab.windowId, gid);
  }
  await paintGroup(key);
  return true;
}

async function paintGroup(key) {
  const g = runGroups.get(key);
  if (!g) return false;
  const st = GROUP_STATUS[g.status] || GROUP_STATUS.running;
  for (const [win, gid] of g.gids) {
    try { await chrome.tabGroups.update(gid, { title: `${st.p} ${g.title}`, color: st.c }); }
    catch { g.gids.delete(win); }
  }
  return true;
}

// ------------------------------------------------------------------ helpers
// One cursor colour per tab, so parallel runs are told apart at a glance.
const CURSOR_COLORS = ["#6a4ce2", "#2f6feb", "#0e9f9a", "#c026d3", "#d97706"];
const tabColor = (tabId) => CURSOR_COLORS[Math.abs(tabId) % CURSOR_COLORS.length];
const cursorPos = new Map();
let tileBounds = null; // remembered per team burst so all agents tile over the same area
let tileAt = 0;
let tilePending = null; // in-flight measurement: agents opening at once must share ONE reading
async function tileBase() {
  if (tileBounds && Date.now() - tileAt < 15000) { tileAt = Date.now(); return tileBounds; }
  // Without this, a second agent measured while the first one's new (focused, tiled) window already existed and
  // tiled over that small window instead of the user's.
  if (!tilePending) {
    tilePending = (async () => {
      let w;
      try { w = await chrome.windows.getLastFocused({ windowTypes: ["normal"] }); } catch { w = null; }
      tileBounds = { left: w?.left ?? 0, top: w?.top ?? 0, width: Math.max(w?.width ?? 1280, 960), height: Math.max(w?.height ?? 800, 640) };
      tileAt = Date.now();
      return tileBounds;
    })().finally(() => { tilePending = null; });
  }
  return tilePending;
}
chrome.tabs.onRemoved.addListener((id) => { for (const k of cursorPos.keys()) if (k.startsWith(`${id}:`)) cursorPos.delete(k); });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitComplete(tabId, capMs) {
  const end = Date.now() + capMs;
  while (Date.now() < end) {
    const t = await chrome.tabs.get(tabId);
    if (t.status === "complete") return true;
    await sleep(100);
  }
  return false;
}

function waitNavigation(tabId, capMs) {
  return new Promise((resolve) => {
    let seenLoading = false;
    const done = (v) => { chrome.tabs.onUpdated.removeListener(l); clearTimeout(t); resolve(v); };
    const l = (id, info) => {
      if (id !== tabId) return;
      if (info.status === "loading") seenLoading = true;
      if (info.status === "complete" && seenLoading) done(true);
    };
    const t = setTimeout(() => done(false), capMs);
    chrome.tabs.onUpdated.addListener(l);
  });
}

// Query-then-create is a read-modify-write across awaits: tabs opened at the same moment (a team) each found no
// "dbrowser" group and made their own. One chain per window keeps it to a single group.
const addLocks = new Map();
function addToGroup(tab) {
  const prev = addLocks.get(tab.windowId) || Promise.resolve();
  const run = prev.then(() => addToGroupNow(tab));
  addLocks.set(tab.windowId, run.catch(() => {}));
  return run;
}
async function addToGroupNow(tab) {
  try {
    const groups = await chrome.tabGroups.query({ title: GROUP_TITLE, windowId: tab.windowId });
    if (groups.length) await chrome.tabs.group({ tabIds: [tab.id], groupId: groups[0].id });
    else {
      const gid = await chrome.tabs.group({ tabIds: [tab.id], createProperties: { windowId: tab.windowId } });
      await chrome.tabGroups.update(gid, { title: GROUP_TITLE, color: "purple" });
    }
  } catch {}
}

async function run(tabId, func, args = [], world = "ISOLATED") {
  const [r] = await chrome.scripting.executeScript({ target: { tabId }, func, args, world });
  if (!r) throw new Error("script did not run (restricted page?)");
  if (r.result && r.result.__error) throw new Error(r.result.__error);
  return r.result;
}

// ------------------------------------------------------------------ in-page functions
function settleInPage(quiet, cap) {
  return new Promise((resolve) => {
    const P = window.__dbPending || { n: 0 };
    const st = window.__dbST || setTimeout;
    const start = performance.now(); let last = start;
    const bump = () => { last = performance.now(); };
    const mo = new MutationObserver(bump);
    const ro = new ResizeObserver(bump);
    mo.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
    if (document.body) ro.observe(document.body);
    const tick = () => {
      const now = performance.now();
      if ((now - last >= quiet && P.n <= 0) || now - start >= cap) { mo.disconnect(); ro.disconnect(); resolve(P.n); }
      else st(tick, 50);
    };
    tick();
  });
}

function clickInPage(ref) {
  const find = (ref) => {
    const sel = `[data-dbid="${ref}"]`;
    const walk = (doc, d) => {
      const el = doc.querySelector(sel);
      if (el || d >= 3) return el;
      for (const f of doc.querySelectorAll("iframe,frame")) {
        let inner = null;
        try { inner = f.contentDocument; } catch (e) { inner = null; }
        const r = inner && walk(inner, d + 1);
        if (r) return r;
      }
      return null;
    };
    return walk(document, 0);
  };
  const el = find(ref);
  if (!el) return { __error: `element ${ref} not found (stale id?)` };
  el.scrollIntoView({ block: "center", inline: "nearest" });
  const r = el.getBoundingClientRect();
  const o = { bubbles: true, cancelable: true, composed: true, view: el.ownerDocument.defaultView, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, button: 0 };
  el.dispatchEvent(new PointerEvent("pointerover", o));
  el.dispatchEvent(new MouseEvent("mouseover", o));
  el.dispatchEvent(new PointerEvent("pointerdown", { ...o, buttons: 1 }));
  el.dispatchEvent(new MouseEvent("mousedown", { ...o, buttons: 1 }));
  if (typeof el.focus === "function") el.focus({ preventScroll: true });
  el.dispatchEvent(new PointerEvent("pointerup", o));
  el.dispatchEvent(new MouseEvent("mouseup", o));
  el.click();
  return true;
}

function typeInPage(ref, text, submit) {
  const find = (ref) => {
    const sel = `[data-dbid="${ref}"]`;
    const walk = (doc, d) => {
      const el = doc.querySelector(sel);
      if (el || d >= 3) return el;
      for (const f of doc.querySelectorAll("iframe,frame")) {
        let inner = null;
        try { inner = f.contentDocument; } catch (e) { inner = null; }
        const r = inner && walk(inner, d + 1);
        if (r) return r;
      }
      return null;
    };
    return walk(document, 0);
  };
  const el = find(ref);
  if (!el) return { __error: `element ${ref} not found (stale id?)` };
  el.scrollIntoView({ block: "center" });
  el.focus();
  const doc = el.ownerDocument;
  let ok = false;
  if (el.isContentEditable) {
    doc.execCommand("selectAll", false, null);
    ok = doc.execCommand("insertText", false, text);
    if (!ok) { el.textContent = text; el.dispatchEvent(new InputEvent("input", { bubbles: true, data: text })); ok = true; }
  } else {
    if (typeof el.select === "function") el.select();
    ok = doc.execCommand("insertText", false, text) && el.value === text;
    if (!ok) {
      const win = doc.defaultView;
      const proto = el instanceof win.HTMLTextAreaElement ? win.HTMLTextAreaElement.prototype : win.HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, text);
      el.dispatchEvent(new Event("input", { bubbles: true }));
    }
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }
  if (submit) {
    const k = { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true };
    const down = new KeyboardEvent("keydown", k);
    el.dispatchEvent(down);
    el.dispatchEvent(new KeyboardEvent("keypress", k));
    el.dispatchEvent(new KeyboardEvent("keyup", k));
    if (!down.defaultPrevented && el.form) {
      if (typeof el.form.requestSubmit === "function") el.form.requestSubmit(); else el.form.submit();
    }
  }
  return true;
}

function selectInPage(ref, option) {
  const find = (ref) => {
    const sel = `[data-dbid="${ref}"]`;
    const walk = (doc, d) => {
      const el = doc.querySelector(sel);
      if (el || d >= 3) return el;
      for (const f of doc.querySelectorAll("iframe,frame")) {
        let inner = null;
        try { inner = f.contentDocument; } catch (e) { inner = null; }
        const r = inner && walk(inner, d + 1);
        if (r) return r;
      }
      return null;
    };
    return walk(document, 0);
  };
  const el = find(ref);
  if (!el || el.tagName !== "SELECT") return { __error: `select ${ref} not found` };
  const want = String(option).trim().toLowerCase();
  const opt = Array.from(el.options).find((o) => o.text.trim().toLowerCase() === want || o.value.toLowerCase() === want)
    || Array.from(el.options).find((o) => o.text.trim().toLowerCase().includes(want));
  if (!opt) return { __error: `option "${option}" not found` };
  el.value = opt.value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  return true;
}

// ------------------------------------------------------------------ command handler
async function handle(op, a) {
  switch (op) {
    case "tabs": {
      const tabs = await chrome.tabs.query({});
      return tabs.map((t) => ({ id: t.id, url: t.url, title: t.title, active: t.active, windowId: t.windowId }));
    }
    case "open": {
      let tab;
      if (a.tile && a.tile.count > 1 && a.tile.layout !== "windows") {
        // Team run in tabs: all agents work at the same time; the first tab is shown, the rest run in background.
        tab = await chrome.tabs.create({ url: a.url || "about:blank", active: a.tile.index === 0 });
        await addToGroup(tab);
      } else if (a.tile && a.tile.count > 1) {
        // Team run: one visible window per agent, tiled over the user's window so every cursor can be watched.
        const base = await tileBase();
        const n = a.tile.count, i = a.tile.index;
        const cols = n <= 3 ? n : 2, rows = Math.ceil(n / cols);
        const w = Math.floor(base.width / cols), h = Math.floor(base.height / rows);
        const url = a.url || "about:blank";
        let win;
        try {
          win = await chrome.windows.create({
            url, focused: true, type: "normal",
            left: base.left + (i % cols) * w, top: base.top + Math.floor(i / cols) * h, width: w, height: h,
          });
        } catch {
          // bounds rejected (small / off-screen display): a plain window still gives the agent its own cursor
          win = await chrome.windows.create({ url, focused: true, type: "normal" });
        }
        tab = win.tabs[0];
        await addToGroup(tab);
      } else {
        tab = await chrome.tabs.create({ url: a.url || "about:blank", active: a.active !== false });
        await addToGroup(tab);
      }
      await waitComplete(tab.id, 30000);
      return { tabId: tab.id };
    }
    case "close": await chrome.tabs.remove(a.tabId); return true;
    case "group": return groupRun(a.key, a.tabIds || [], a.title, a.status);
    case "group_status": return groupStatus(a.key, a.status);
    case "activate": {
      const t = await chrome.tabs.update(a.tabId, { active: true });
      await chrome.windows.update(t.windowId, { focused: true });
      return true;
    }
    case "navigate": {
      const nav = waitNavigation(a.tabId, 45000);
      await chrome.tabs.update(a.tabId, { url: a.url });
      await nav;
      return true;
    }
    case "back": {
      const nav = waitNavigation(a.tabId, 20000);
      await chrome.tabs.goBack(a.tabId);
      await nav;
      return true;
    }
    case "settle": {
      await waitComplete(a.tabId, (a.cap || 3000) * 3);
      try { return await run(a.tabId, settleInPage, [a.quiet || 300, a.cap || 3000], "MAIN"); }
      catch { return -1; }
    }
    case "observe": {
      const tab = await chrome.tabs.get(a.tabId);
      if (!/^(https?|file):/.test(tab.url || "")) {
        // about:blank, chrome://, Web Store...: not scriptable; report an empty page instead of failing
        return { url: tab.url || "", title: tab.title || "", headings: [], viewport: [0, 0], scrollY: 0,
                 scrollHeight: 0, elements: [], textLines: [] };
      }
      const [r] = await chrome.scripting.executeScript({ target: { tabId: a.tabId }, files: ["extractor.js"] });
      if (!r || !r.result) throw new Error("cannot read this page (restricted page?)");
      return r.result;
    }
    case "text":
      return run(a.tabId, () => (document.body ? document.body.innerText.slice(0, 200000) : ""));
    case "screenshot": {
      const cur = await chrome.tabs.get(a.tabId);
      if (!/^(https?|file):/.test(cur.url || "")) throw new Error(`cannot screenshot ${cur.url || "this page"} (browser page)`);
      const t = await chrome.tabs.update(a.tabId, { active: true });
      await sleep(150);
      return chrome.tabs.captureVisibleTab(t.windowId, { format: "jpeg", quality: 70 });
    }
    case "highlight": {
      await chrome.scripting.executeScript({ target: { tabId: a.tabId }, files: ["cursor.js"] });
      const cid = a.cid || "main";
      const n = /^c\d+$/.test(cid) ? parseInt(cid.slice(1), 10) : 0;
      const key = `${a.tabId}:${cid}`;
      const pos = await run(a.tabId, (o) => window.__dbCursor(o), [{
        ref: a.ref ?? null, label: a.label || "", kind: a.kind || "click", travel_ms: a.ms || 650, cid,
        color: CURSOR_COLORS[(Math.abs(a.tabId) + n) % CURSOR_COLORS.length], from: cursorPos.get(key) || null,
      }]);
      if (pos) cursorPos.set(key, pos);
      return true;
    }
    case "click": return run(a.tabId, clickInPage, [a.ref]);
    case "type": return run(a.tabId, typeInPage, [a.ref, a.text || "", !!a.submit]);
    case "select": return run(a.tabId, selectInPage, [a.ref, a.option || ""]);
    case "click_xy":
      return run(a.tabId, (x, y) => {
        const px = x / 1000 * innerWidth, py = y / 1000 * innerHeight;
        const el = document.elementFromPoint(px, py);
        if (!el) return { __error: "nothing at that point" };
        const o = { bubbles: true, cancelable: true, composed: true, view: window, clientX: px, clientY: py, button: 0 };
        for (const t of ["pointerdown", "mousedown"]) el.dispatchEvent(new (t.startsWith("pointer") ? PointerEvent : MouseEvent)(t, { ...o, buttons: 1 }));
        if (el.focus) el.focus({ preventScroll: true });
        for (const t of ["pointerup", "mouseup"]) el.dispatchEvent(new (t.startsWith("pointer") ? PointerEvent : MouseEvent)(t, o));
        el.click();
        return true;
      }, [a.x, a.y]);
    case "type_xy":
      return run(a.tabId, (x, y, text, submit) => {
        let el = document.activeElement;
        if (x != null && y != null) { el = document.elementFromPoint(x / 1000 * innerWidth, y / 1000 * innerHeight) || el; el.focus && el.focus(); }
        if (!el) return { __error: "no field to type into" };
        if (el.select) el.select();
        if (!document.execCommand("insertText", false, text) && "value" in el) {
          el.value = text; el.dispatchEvent(new Event("input", { bubbles: true }));
        }
        el.dispatchEvent(new Event("change", { bubbles: true }));
        if (submit) {
          const k = { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true };
          const down = new KeyboardEvent("keydown", k); el.dispatchEvent(down); el.dispatchEvent(new KeyboardEvent("keyup", k));
          if (!down.defaultPrevented && el.form) el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit();
        }
        return true;
      }, [a.x ?? null, a.y ?? null, a.text || "", !!a.submit]);
    case "scroll":
      return run(a.tabId, (d) => { window.scrollBy(0, (d === "up" ? -1 : 1) * window.innerHeight * 0.8); return true; }, [a.direction || "down"]);
    default:
      throw new Error(`unknown op ${op}`);
  }
}
