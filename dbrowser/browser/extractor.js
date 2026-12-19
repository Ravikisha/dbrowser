// Injected into the page. Returns a compact list of visible, interactive elements.
// Each element gets a short stable id stored in the data-dbid attribute; ids survive
// across steps on the same document (so diffs are meaningful) and reset on navigation.
// Same-origin iframes are walked too (ids shared with the top page); cross-origin
// iframes are reported as a single non-interactive "iframe" line.
(() => {
  const W = window;
  if (typeof W.__dbidNext !== "number") W.__dbidNext = 1;

  const SEL = [
    "a[href]", "button", "input:not([type=hidden])", "select", "textarea", "summary",
    "[role=button]", "[role=link]", "[role=checkbox]", "[role=radio]", "[role=tab]",
    "[role=menuitem]", "[role=option]", "[role=combobox]", "[role=textbox]",
    "[role=searchbox]", "[role=switch]", "[contenteditable='']", "[contenteditable=true]",
    "[onclick]", "[tabindex]:not([tabindex='-1'])",
  ].join(",");
  const ROW = "tr,li,article,[role=row],[role=listitem],[role=article]";
  const GENERIC = /^(\d[\d,.]*\s*\w*|more|details|view|edit|delete|remove|reply|share|buy|add|open|select|read more|learn more|see more|show more|comments?|\d+\s+comments?|go|ok|download|link|here|click here)$/i;

  const topVw = W.innerWidth, topVh = W.innerHeight;
  const clean = (s, n = 80) => (s || "").replace(/\s+/g, " ").trim().slice(0, n);

  function collect(root, acc) {
    root.querySelectorAll(SEL).forEach((el) => acc.push(el));
    root.querySelectorAll("*").forEach((el) => { if (el.shadowRoot) collect(el.shadowRoot, acc); });
    return acc;
  }

  function isVisible(el, r) {
    if (r.width < 1 || r.height < 1) return false;
    const s = el.ownerDocument.defaultView.getComputedStyle(el);
    return !(s.visibility === "hidden" || s.display === "none" || parseFloat(s.opacity) === 0);
  }

  function isOccluded(el, r, vw, vh) {
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x >= vw || y >= vh) return false; // off-screen: can't test, keep
    const root = el.getRootNode();
    const top = (root && root.elementFromPoint ? root : el.ownerDocument).elementFromPoint(x, y);
    if (!top) return false;
    return !(top === el || el.contains(top) || top.contains(el) || (top.closest && top.closest("label") && top.closest("label").control === el));
  }

  function accName(el) {
    const doc = el.ownerDocument;
    const al = el.getAttribute("aria-label");
    if (al) return al;
    const lb = el.getAttribute("aria-labelledby");
    if (lb) {
      const t = lb.split(/\s+/).map((id) => doc.getElementById(id)).filter(Boolean).map((n) => n.innerText).join(" ");
      if (t.trim()) return t;
    }
    if (el.labels && el.labels.length) return el.labels[0].innerText;
    const txt = el.innerText;
    if (txt && txt.trim()) return txt;
    const img = el.querySelector && el.querySelector("img[alt]");
    return el.getAttribute("placeholder") || el.getAttribute("title") || (img && img.alt) ||
      (el.tagName === "INPUT" && ["submit", "button", "reset"].includes(el.type) ? el.value : "") ||
      el.getAttribute("name") || "";
  }

  function role(el) {
    const r = el.getAttribute("role");
    if (r) return r;
    const t = el.tagName.toLowerCase();
    if (t === "a") return "link";
    if (t === "button" || t === "summary") return "button";
    if (t === "select") return "combobox";
    if (t === "textarea") return "textbox";
    if (t === "input") {
      const ty = (el.type || "text").toLowerCase();
      if (["submit", "button", "reset", "image"].includes(ty)) return "button";
      if (ty === "checkbox") return "checkbox";
      if (ty === "radio") return "radio";
      if (ty === "search") return "searchbox";
      return "textbox";
    }
    if (el.isContentEditable) return "textbox";
    return "generic";
  }

  // Text of the surrounding row/card, so "32 comments" or "Add to cart" can be told apart.
  function rowContext(el, name) {
    const row = el.closest(ROW);
    if (row) {
      const hasTitle = Array.from(row.querySelectorAll("a,h1,h2,h3,h4,[role=heading]"))
        .some((n) => n !== el && clean(n.innerText, 200).length >= 15);
      let t = clean(row.innerText, 300).replace(name, "").trim();
      // Table "subtext" rows (title in the row above, e.g. Hacker News) borrow the previous row's text.
      if (((row.tagName === "TR" && !hasTitle) || t.length < 8) && row.previousElementSibling) {
        t = clean(row.previousElementSibling.innerText, 300);
      }
      return clean(t, 60);
    }
    let p = el.parentElement;
    for (let i = 0; i < 5 && p; i++, p = p.parentElement) {
      const tx = clean(p.innerText, 400);
      if (tx.length > name.length + 15) return tx.length < 300 ? clean(tx.replace(name, ""), 60) : "";
    }
    return "";
  }

  const out = [];
  const nodes = [];
  const seen = new Set();

  function walk(doc, offX, offY, vw, vh, depth) {
    for (const el of collect(doc, [])) {
      if (seen.has(el) || (el.classList && el.classList.contains("__db_hl"))) continue;
      seen.add(el);
      const r = el.getBoundingClientRect();
      if (!isVisible(el, r) || isOccluded(el, r, vw, vh)) continue;
      let id = el.getAttribute("data-dbid");
      if (!id) { id = String(W.__dbidNext++); el.setAttribute("data-dbid", id); }
      const tag = el.tagName.toLowerCase();
      const left = r.left + offX, top = r.top + offY;
      const item = {
        id: Number(id), tag, role: role(el), name: clean(accName(el)),
        bbox: [Math.round(left), Math.round(top + W.scrollY), Math.round(r.width), Math.round(r.height)],
        inViewport: top + r.height > 0 && left + r.width > 0 && top < topVh && left < topVw,
      };
      if (depth > 0) item.frame = depth;
      // aria-label wins over visible text in the name; keep what the user sees too (approval backstop checks both).
      if (el.getAttribute("aria-label") || el.getAttribute("aria-labelledby")) {
        const vis = clean(el.innerText, 60);
        if (vis && vis.toLowerCase() !== item.name.toLowerCase()) item.vis = vis;
      }
      if (tag === "a") item.href = clean(el.getAttribute("href"), 100);
      if (tag === "input" || tag === "textarea") {
        item.inputType = (el.type || "text").toLowerCase();
        if (!["password"].includes(item.inputType) && el.value) item.value = clean(el.value, 60);
        if (el.placeholder) item.placeholder = clean(el.placeholder, 60);
      }
      if (tag === "select") {
        item.options = Array.from(el.options).slice(0, 60).map((o) => clean(o.text, 40));
        item.value = clean(el.options[el.selectedIndex] ? el.options[el.selectedIndex].text : "", 40);
      }
      if (el.checked) item.checked = true;
      if (el.disabled || el.getAttribute("aria-disabled") === "true") item.disabled = true;
      out.push(item);
      nodes.push(el);
    }
    if (depth >= 3) return;
    for (const fr of doc.querySelectorAll("iframe,frame")) {
      const r = fr.getBoundingClientRect();
      if (r.width < 20 || r.height < 20 || !isVisible(fr, r)) continue;
      let inner = null;
      try { inner = fr.contentDocument; } catch (e) { inner = null; }
      if (inner && inner.documentElement) {
        walk(inner, offX + r.left, offY + r.top, fr.contentWindow.innerWidth, fr.contentWindow.innerHeight, depth + 1);
      } else {
        let id = fr.getAttribute("data-dbid");
        if (!id) { id = String(W.__dbidNext++); fr.setAttribute("data-dbid", id); }
        let host = "";
        try { host = new URL(fr.src, location.href).host; } catch (e) {}
        out.push({ id: Number(id), tag: "iframe", role: "iframe", name: clean(fr.title || host || "embedded frame"),
          bbox: [Math.round(r.left + offX), Math.round(r.top + offY + W.scrollY), Math.round(r.width), Math.round(r.height)],
          inViewport: true, crossOrigin: true });
        nodes.push(fr);
      }
    }
  }
  walk(document, 0, 0, topVw, topVh, 0);

  // Context only where the name alone is ambiguous: duplicates and generic labels.
  const counts = {};
  for (const it of out) counts[it.name] = (counts[it.name] || 0) + 1;
  out.forEach((it, i) => {
    if (it.role === "iframe" || !it.name) return;
    if (counts[it.name] > 1 || GENERIC.test(it.name)) {
      const c = rowContext(nodes[i], it.name);
      if (c && c !== it.name) it.ctx = c;
    }
  });

  // Visible text lines: never sent whole, only diffed (status messages, errors, results).
  const textLines = [];
  const tl = new Set();
  for (const raw of (document.body ? document.body.innerText : "").split("\n")) {
    const t = clean(raw, 120);
    if (t && !tl.has(t)) { tl.add(t); textLines.push(t); if (textLines.length >= 400) break; }
  }

  const heads = Array.from(document.querySelectorAll("h1,h2,h3")).slice(0, 8).map((h) => clean(h.innerText, 80)).filter(Boolean);
  return {
    url: location.href, title: document.title, headings: heads,
    viewport: [topVw, topVh], scrollY: Math.round(W.scrollY),
    scrollHeight: document.documentElement.scrollHeight,
    elements: out, textLines,
  };
})()
