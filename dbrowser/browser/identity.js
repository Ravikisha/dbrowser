// Shared by extractor.js and the action scripts (click / type / select by id).
// Defines DBI: how an element is described (role, accessible name, visible text, href) and how an element found
// by its data-dbid at action time is checked against what was observed (and approved) earlier.
// In the extension this file runs in the isolated world (page script cannot replace it); the built-in browser
// inlines it into each evaluate call. Keep it free of anything that needs more than the DOM.
var DBI = (() => {
  const clean = (s, n = 80) => (s || "").replace(/\s+/g, " ").trim().slice(0, n);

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

  // What identifies an element to the agent: tag, role, accessible name, the visible text when an aria-label hides it
  // (the approval backstop reads both), the link target and the input type.
  function identOf(el) {
    const tag = el.tagName.toLowerCase();
    const name = clean(accName(el));
    let vis = "";
    if (el.getAttribute("aria-label") || el.getAttribute("aria-labelledby")) {
      const v = clean(el.innerText, 60);
      if (v && v.toLowerCase() !== name.toLowerCase()) vis = v;
    }
    return {
      tag, role: role(el), name, vis,
      href: tag === "a" ? clean(el.getAttribute("href"), 100) : "",
      type: tag === "input" || tag === "textarea" ? (el.type || "text").toLowerCase() : "",
    };
  }

  // Normalisation used only when comparing: case and spacing ignored, every run of digits counts as the same
  // number, so "Cart (1)" -> "Cart (2)" or "3 comments" -> "4 comments" is the same element. Letters must match.
  const nz = (s) => clean(s, 200).toLowerCase().replace(/\d+/g, "#");
  const hz = (s) => clean(s, 200).split("#")[0]; // fragment ignored, query and path compared exactly

  // null when el still is what was observed; otherwise a short reason.
  function mismatch(el, exp) {
    if (!exp) return null;
    const now = identOf(el);
    for (const f of ["tag", "role", "type"]) {
      if ((now[f] || "") !== (exp[f] || "")) return `${f} is "${now[f]}", was "${exp[f] || ""}"`;
    }
    for (const f of ["name", "vis"]) {
      if (nz(now[f]) !== nz(exp[f])) return `${f} is "${now[f]}", was "${exp[f] || ""}"`;
    }
    if (hz(now.href) !== hz(exp.href)) return `link is "${now.href}", was "${exp.href || ""}"`;
    return null;
  }

  // The element carrying this id, in the page or a same-origin frame.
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

  // find + check in one step; returns the element or {__error}.
  function resolve(ref, exp, what) {
    const el = find(ref);
    if (!el) return { __error: `${what || "element"} ${ref} not found (stale id?)` };
    const why = mismatch(el, exp);
    if (why) return { __error: `page changed: element ${ref} no longer matches what was checked (${why}); re-observe` };
    return el;
  }

  return { clean, accName, role, identOf, mismatch, find, resolve };
})();
