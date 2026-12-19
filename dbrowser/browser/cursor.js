// Agent cursor overlay. Installs window.__dbCursor(opts) -> Promise<{x, y}>.
// opts: { ref, label, kind: click|type|select|scroll|approve|other, color, from: {x,y}|null, travel_ms, cid }
// Several cursors can live on one page at once (cid = cursor id), each with its own colour, label and ring.
// Lives in a shadow root (page CSS can't touch it), pointer-events: none, Web Animations API only.
(() => {
  if (window.__dbCursor) return true;
  const reduce = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let host, root;
  const cursors = new Map(); // cid -> { el, cur, pill, ring, caret, pos, idle }

  function ensureHost() {
    if (host && host.isConnected) return;
    cursors.clear();
    host = document.createElement("div");
    host.className = "__db_hl";
    host.style.cssText = "position:fixed;inset:0;pointer-events:none;z-index:2147483647;";
    root = host.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { all: initial; }
        .cur { position: fixed; left: 0; top: 0; will-change: transform; filter: drop-shadow(0 3px 6px rgba(25,23,51,.35)); transition: opacity .4s; }
        .cur svg { display: block; transform-origin: 3px 2px; }
        .pill { position: absolute; left: 18px; top: 18px; max-width: 280px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
                font: 500 12px/1.35 "Instrument Sans", ui-sans-serif, system-ui, sans-serif; color: #fff; background: var(--c);
                padding: 3px 8px; border-radius: 7px 7px 7px 2px; box-shadow: 0 4px 14px -4px rgba(25,23,51,.45); }
        .ring { position: fixed; left: 0; top: 0; border: 2px solid var(--c); border-radius: 8px; opacity: 0;
                box-shadow: 0 0 0 4px color-mix(in srgb, var(--c) 18%, transparent); }
        .ring.ask { border-color: #e8a317; box-shadow: 0 0 0 5px rgba(232,163,23,.25); }
        .ripple { position: fixed; width: 14px; height: 14px; margin: -7px 0 0 -7px; border-radius: 50%; border: 2px solid var(--c); }
        .caret { position: absolute; left: 14px; top: -2px; width: 2px; height: 15px; background: var(--c); opacity: 0; }
      </style>`;
    (document.body || document.documentElement).appendChild(host);
  }

  function cursorFor(cid, color) {
    ensureHost();
    let c = cursors.get(cid);
    if (!c) {
      const el = document.createElement("div");
      el.innerHTML = `<div class="ring"></div>
        <div class="cur"><svg width="20" height="20" viewBox="0 0 16 16"><path d="M2 1.5 L14 7.2 L8.6 8.6 L6.6 14.2 Z" fill="var(--c)" stroke="white" stroke-width="1.2" stroke-linejoin="round"/></svg><span class="caret"></span><span class="pill"></span></div>`;
      root.appendChild(el);
      c = { el, cur: el.querySelector(".cur"), pill: el.querySelector(".pill"), ring: el.querySelector(".ring"),
            caret: el.querySelector(".caret"), pos: null, idle: 0 };
      cursors.set(cid, c);
    }
    c.el.style.setProperty("--c", color);
    return c;
  }

  function find(ref) {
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
  }

  function rectInTop(el) {
    const r = el.getBoundingClientRect();
    let x = r.left, y = r.top, w = el.ownerDocument.defaultView;
    while (w && w !== window && w.frameElement) {
      const fr = w.frameElement.getBoundingClientRect();
      x += fr.left; y += fr.top; w = w.parent;
    }
    return { x, y, w: r.width, h: r.height };
  }

  window.__dbCursor = async (o) => {
    o = o || {};
    const color = o.color || "#6a4ce2";
    const c = cursorFor(o.cid || "main", color);
    const { cur, pill, ring, caret } = c;
    clearTimeout(c.idle);
    cur.style.opacity = "1";
    pill.textContent = o.label || "";
    pill.style.background = o.kind === "approve" ? "#e8a317" : color;

    const el = o.ref == null ? null : find(o.ref);
    let target;
    if (el) {
      el.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
      const r = rectInTop(el);
      target = { x: r.x + Math.min(r.w * 0.5, 40), y: r.y + Math.min(r.h * 0.6, 30), r };
    } else {
      target = { x: innerWidth * 0.5, y: o.kind === "scroll" ? innerHeight * 0.75 : innerHeight * 0.4, r: null };
    }
    const from = c.pos || o.from || { x: innerWidth - 60, y: innerHeight - 60 };
    const dist = Math.hypot(target.x - from.x, target.y - from.y);
    const travel = reduce() ? 0 : Math.max(240, Math.min(o.travel_ms || 650, 180 + dist * 0.7));

    ring.classList.toggle("ask", o.kind === "approve");
    ring.getAnimations().forEach((a) => a.cancel());
    ring.style.opacity = "0";
    if (target.r) {
      Object.assign(ring.style, { width: target.r.w + 8 + "px", height: target.r.h + 8 + "px",
        transform: `translate(${target.r.x - 4}px, ${target.r.y - 4}px)` });
    }

    if (travel) {
      // slight arc: pass through a control point offset sideways from the straight line
      const mx = (from.x + target.x) / 2 + (target.y - from.y) * 0.12, my = (from.y + target.y) / 2 - (target.x - from.x) * 0.12;
      await cur.animate([
        { transform: `translate(${from.x}px, ${from.y}px)` },
        { transform: `translate(${mx}px, ${my}px)`, offset: 0.55 },
        { transform: `translate(${target.x}px, ${target.y}px)` },
      ], { duration: travel, easing: "cubic-bezier(.22,1,.36,1)", fill: "forwards" }).finished.catch(() => {});
    }
    cur.style.transform = `translate(${target.x}px, ${target.y}px)`;
    c.pos = { x: target.x, y: target.y };

    if (target.r) {
      ring.animate(o.kind === "approve"
        ? [{ opacity: 0 }, { opacity: 1 }, { opacity: 0.55 }, { opacity: 1 }]
        : [{ opacity: 0, transform: ring.style.transform + " scale(1.06)" }, { opacity: 1, transform: ring.style.transform }],
      { duration: o.kind === "approve" ? 1400 : 220, easing: "ease-out", fill: "forwards", iterations: o.kind === "approve" ? Infinity : 1 });
    }
    if (!reduce()) {
      if (o.kind === "click" || o.kind === "select") {
        cur.querySelector("svg").animate([{ transform: "scale(1)" }, { transform: "scale(.82)" }, { transform: "scale(1)" }], { duration: 220, easing: "ease-in-out" });
        const rp = document.createElement("div"); rp.className = "ripple";
        rp.style.left = target.x + "px"; rp.style.top = target.y + "px";
        root.appendChild(rp);
        rp.animate([{ transform: "scale(.4)", opacity: 0.9 }, { transform: "scale(3.2)", opacity: 0 }], { duration: 520, easing: "cubic-bezier(.22,1,.36,1)" })
          .finished.then(() => rp.remove(), () => rp.remove());
      }
      if (o.kind === "type") {
        caret.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 500, iterations: 4, easing: "steps(1, end)" });
      }
    }
    await new Promise((r) => setTimeout(r, reduce() ? 60 : 140));
    c.idle = setTimeout(() => {
      cur.style.opacity = "0.35"; ring.getAnimations().forEach((a) => a.cancel()); ring.style.opacity = "0";
      if ((o.cid || "main") !== "main") setTimeout(() => { c.el.remove(); cursors.delete(o.cid); }, 2500); // helpers leave
    }, 4000);
    return c.pos;
  };
  return true;
})()
