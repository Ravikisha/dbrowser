// Init script (runs before page scripts). Counts in-flight fetch/XHR and pending short timers
// so settle() can wait for "nothing scheduled" instead of guessing with a fixed sleep.
(() => {
  if (window.__dbPending) return;
  const P = (window.__dbPending = { n: 0 });
  const st = window.setTimeout, ct = window.clearTimeout;
  window.__dbST = st;
  const live = new Set();
  window.setTimeout = function (fn, d, ...a) {
    d = Number(d) || 0;
    if (d > 1500 || typeof fn !== "function") return st(fn, d, ...a); // long timers: polling/ads, ignore
    const id = st(function () {
      if (live.delete(id)) P.n--;
      return fn.apply(this, arguments);
    }, d, ...a);
    live.add(id);
    P.n++;
    return id;
  };
  window.clearTimeout = function (id) {
    if (live.delete(id)) P.n--;
    return ct(id);
  };
  const of = window.fetch;
  if (of) window.fetch = function () {
    P.n++;
    return of.apply(this, arguments).finally(() => P.n--);
  };
  const send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    P.n++;
    this.addEventListener("loadend", () => P.n--, { once: true });
    return send.apply(this, arguments);
  };
})();
