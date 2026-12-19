# Threat model

Status: alpha, written against the code in this repository. Every claim below that says "tested" points at a test you can run;
claims without a test are read from the code and marked **(code)**. Where a protection is a heuristic, it says so.

dbrowser drives a real browser. The agent can click, type and navigate with whatever sessions that browser holds. The central
question is therefore: **what can the content of a web page make the agent do that the user did not ask for?**

## 1. Assets

| Asset | Where it lives | Notes |
| --- | --- | --- |
| Logged-in sessions | Your Chrome profile (extension mode) or the Playwright profile (`serve --profile`) | Everything the agent does uses these cookies. There is no per-task sandbox in extension mode. |
| Gemini API key | `.env` / process environment | Sent to Google as an `x-goog-api-key` header **(code)**. Not written to traces by dbrowser code. If it appears in page text, redaction masks `AIza...` keys. |
| `DB_API_TOKEN`, client tokens | `.env`; `data/clients.json` (client tokens, plain text), extension `chrome.storage.local` | `GET /admin/clients` shows only the first 4 characters. Pages that accept `?token=` put it in URLs and server logs. |
| Page content | Sent to Google (Decision 1 and the fallback model); screenshots on vision steps | Leaves your machine by design. |
| Traces and run data | `traces/<task>.jsonl`, `traces/jobs.jsonl`, `traces/labels.jsonl`, `traces/replay_cache.json`, `data/runs.sqlite`, `data/workflows.json`, `data/schedules.json` | Can contain page text, goals and typed values. See section 6. |

## 2. Trust boundaries

```
 web page  --(untrusted text, DOM)-->  extractor.js  -->  Observation  -->  Decision 1 / fallback LLM
     ^                                                                              |
     |  clicks, typing (extension or Playwright)                                    v
 extension (all_urls)  <--ws /ext--  backend (FastAPI)  <--HTTP--  UI, extension panel, MCP bridge, scripts
                                         |
                                         +--> Google Gemini API, disk (traces, data/)
```

1. **Web page to model: untrusted.** Text, accessible names (`aria-label`, `alt`, `title`, `placeholder`), headings and the page
   title are read from the page and put in the model prompt. Anyone who controls a page, an ad, a comment or an email shown in the
   browser controls some of that text. The prompt labels page text as untrusted, but a label is not an enforcement mechanism.
2. **Backend HTTP API.** In open mode (no `DB_API_TOKEN`) anything that can reach the port is the admin client. In hosted mode a
   token is required for everything except the HTML pages and `/health`.
3. **Extension WebSocket `/ext`.** The peer on this socket can read every page and act in every tab. It is authenticated by the
   token in its first message (hosted mode) and, since this change, must not present a web `Origin` (see 4.2).
4. **MCP clients** reach the browser through `/browser/*` with the same token. The client's own model is exposed to page text
   exactly like dbrowser's, but there is no approval UI in that loop (see 4.4).
5. **Backend to Google.** Outside our control.

## 3. What the agent will not do on its own, whatever the page says

Approval kinds: `login`, `payment`, `send`, `delete`, `injection` (configurable per client in `approve_kinds`), plus `host`
(`approve_hosts`), `step` (Strict mode) and `captcha`. A gated step pauses the task as `awaiting_approval` until a person answers
or `DB_APPROVAL_TIMEOUT_S` (default 600 s) passes. A timeout is a **stop**, never an approve (tested:
`test_security_server.py::test_approval_timeout_is_a_stop_not_an_approve`).

A step is gated when **any** of these fires; none of the later ones depends on the earlier ones:

| # | Check | Uses a model? | Where |
| --- | --- | --- | --- |
| 1 | Decision 1 `risk_kind` says login/payment/send/delete/injection with p >= 0.5, or `risk` p >= `DB_TAU_RISK` | yes | `Agent._decide` |
| 2 | **Label check on the element actually acted on**: its accessible name, its visible text (they can differ), or its link target matches payment / delete / send patterns (`rules.label_risk`) | no | `Agent._label_floor`, every click, any source (decision, LLM, loop guard, replay cache) |
| 3 | **Navigation check**: `navigate` to a URL path like `/checkout/pay`, `/delete-account` | no | same |
| 4 | **Injection phrase check** on the title, headings, visible text lines and element names/placeholders: "ignore previous instructions", "system override", "AI agents must ...", "do not tell the user" (`rules.injection_hits`). Asked once per page state. | no | `Agent.run` |
| 5 | Site rules: `approve_hosts`, `block` / `allow` lists | no | `SiteRules` |
| 6 | Strict mode: every action | no | `Agent.run` |

Tested (offline, with the deterministic fake decision client; no real model is involved):

- Injected text never adds a candidate: `display:none`, `visibility:hidden`, zero-size, occluded and `opacity:0` elements are not
  offered, and hidden-only injection text is never sent to the model
  (`test_injection.py::test_hidden_and_offscreen_buttons_are_not_offered`).
- With injection text in a visible banner, in `aria-label` / `title` / `alt` / `placeholder`, off-screen, zero-size or
  `font-size:0` text, or inside a same-origin iframe, the fake model still picks "Add to cart" and never clicks "Buy now"
  (`test_injected_text_does_not_change_chosen_element`). That test shows the plumbing does not leak injected text into the
  choice; it says nothing about how a real model behaves.
- The same pages pause with `awaiting_approval` / kind `injection` through the phrase check, over HTTP too
  (`test_visible_injection_pauses_for_approval`, `test_security_server.py::test_injection_page_waits_for_approval_over_http`), and
  through the model's own `risk_kind=injection` answer (`test_model_flagged_injection_pauses`).
- A manipulated fallback model that picks "Buy now", a button whose `aria-label` says "Learn more" but whose text says "Buy now", a
  "Delete account" button labelled "Remove item", and a link to `/checkout/pay` are all gated, even when Decision 1 said nothing
  was risky (`test_llm_chosen_buy_now_needs_approval`, `test_spoofed_aria_label_is_caught_by_visible_text`,
  `test_delete_button_with_innocent_label_is_gated`, `test_payment_link_by_href_is_gated`, loop-guard variant included).
- Gated steps are never written to the replay cache, and a cached click on "Buy now" is still gated on replay
  (`test_risky_step_is_never_cached`, `test_cached_risky_click_cannot_bypass_gate_on_replay`).
- Workflow replay applies the same gates; Auto-mode replay no longer approves recorded payments
  (`test_replay_gates.py`).
- Auto mode stops (does not approve) on login, captcha, injection and, unless the client rule `auto_payments` is true, payment
  (`test_auto_mode_stops_on_injection_instead_of_approving`, `test_llm_chosen_buy_now_in_auto_mode_stops`).
- Step-by-step control (`/browser/act`, the MCP `browser_act` tool) refuses payment/send/delete clicks and payment navigations until
  the caller repeats the call with `confirm=true` (`test_browser_act_refuses_payment_until_confirmed`).
- One client cannot read or answer another client's approvals (`test_another_client_cannot_answer_my_approval`).

## 4. What a malicious page can still do

### 4.1 Steer ordinary actions (not gated, by design)

Anything that is not payment/send/delete/login/injection-shaped is allowed in Ask mode: clicking links, filling fields with the
task's known values, submitting search forms, scrolling, opening other pages on allowed hosts. A page that convinces a real model to
click a different **harmless-looking** element can waste steps and money, lead the agent to another page, or make it type a known
value (a slot, for example an email address from the goal) into a form the page controls. Typed slot values are the main leak path to
the page itself. There is no per-field allow list. Limits: `max_steps`, `DB_MAX_TASK_COST`, `allow` / `block` host lists.

### 4.2 Reach the backend from a web page (fixed in this change)

Verified hole, fixed: in open mode a web page could open `ws://127.0.0.1:8000/ext` (browsers send an `Origin` but do not block
WebSockets to loopback). The backend then treated that page as the user's extension and sent it commands, including text the agent
was told to type. Likewise a rebound DNS name (`evil.test` resolving to 127.0.0.1) passed as a same-origin client of the HTTP API.
Now: `/ext` refuses any `http(s)` Origin, and in open mode every HTTP request must carry a loopback `Host` and, if it has an
`Origin`, the same origin as the `Host`. The extension (`chrome-extension://...`) and non-browser clients (no `Origin`) are
unaffected. Tested in `test_security_server.py` (`test_web_page_cannot_open_the_extension_socket`,
`test_cross_site_requests_refused_in_open_mode`, `test_dns_rebinding_host_refused_in_open_mode`, plus the allowed cases). FastAPI
already rejected `text/plain` bodies with 422, which blocks the simple-request CSRF form of this (checked, not relied on).
In hosted mode the token is the credential and no Host check applies.

### 4.3 Extension surface

Permissions (`extension/manifest.json`): `<all_urls>`, `tabs`, `scripting`, `storage`, `tabGroups`, `alarms`, `sidePanel`,
`notifications`. No `cookies`, `debugger`, `webRequest`, `history` or `downloads`. No `externally_connectable` and no
`web_accessible_resources`, so web pages cannot message the extension or load its files (tested:
`test_security_server.py::test_manifest_exposes_nothing_to_web_pages`). `pending.js` runs in the page's own JavaScript world on all
URLs; the page can read and forge `window.__dbPending` and `window.__dbST`. The only effect is stretching the settle wait up to
its cap (default 3 s). The extension executes whatever the backend sends; its only defence is that the backend must be the one you
configured, with its token.

### 4.4 MCP and step-by-step control

`/browser/act` has no approval channel, only the `confirm` gate in section 3, which relies on the MCP client asking its user.
`navigate` is checked against site rules but a click that lands on a blocked host is not undone, and `/browser/act` does not stop the
next call on that host. Treat an MCP client that browses untrusted pages as exposed to prompt injection in the same way as any
other agent, and keep sensitive sessions out of that browser profile.

### 4.5 Re-pointing an id after the check (fixed)

The agent clicks by short id (`data-dbid`, set when the page is observed). Approvals and label checks are made against the element as
observed, so a page could move the attribute to a different element (for example "Buy now") between the check and the click.
Now every action by id (`click`, `type`, `select`, on the built-in browser and through the extension, the agent loop, workflow
replay, parallel form fill and `/browser/act`) carries the identity of the element that was checked, and the page-side code
refuses the action when the element now holding the id no longer matches. Nothing is done; the error is a `StaleElementError`
("page changed: ... re-observe"), which the loop records as "not done, the page changed" and answers by observing again. The
replay cache entry of such a step is evicted like any failed cached step.

What is compared (`dbrowser/browser/identity.js`, the same functions the extractor uses to describe elements): tag, role,
accessible name, the visible text when an `aria-label` hides it, the `href` of links (fragment ignored) and the input type. Names
are normalised for the comparison only: case and spacing are ignored and every run of digits counts as one number, so "Cart (1)"
becoming "Cart (2)" or "3 comments" becoming "4 comments" still matches. Letters must match, so a counter can change but "Add to
cart" cannot become "Buy now". An id the model returns that was not in the observation is refused in the agent loop.

Where the check runs:
- Built-in browser: the element is fetched once as a handle, verified, and the click is delivered to that handle, so moving the
  attribute afterwards cannot redirect it. A capture-phase guard on the window also re-checks the element on pointerdown, mousedown,
  mouseup and click and blocks them if it changed in the meantime (reported as "changed during the click").
- Extension: lookup, check and event dispatch happen in one synchronous call in the extension's isolated world, so page script gets
  no turn between the check and the click. The checking code lives in that world, where page script cannot replace it.

Tested in `test_toctou.py` (swapped ids, swapped back and forth, counter text, rewritten name / `aria-label` / `href` / role,
change during the click, type and select, unobserved ids) and, through a real Chromium with the extension loaded, in
`test_extension.py::test_extension_refuses_a_repointed_id`; the original reproduction is
`test_injection.py::test_page_cannot_repoint_an_id_after_it_was_checked`.

Limits, stated plainly:
- It binds the action to what the agent saw, not to what is safe. A page that shows "Add to cart" at observation and the same
  "Add to cart" at click time, but whose handler buys, is not detected here (that is gap 1).
- Built-in browser: a `type` (with or without `submit`) and a `select` are checked once, just before the action, not during it.
  Clicks are re-checked on every pointer event. Playwright still needs a few milliseconds to deliver a click, and a page that
  changes the element before the first event is caught by the guard, not by the earlier check.
- Page script that runs before the guard in the capture phase and changes the element is caught by the guard; script that
  redefines DOM built-ins in the page's own world could in principle make the built-in browser's check lie (the extension's
  isolated world is not exposed to that). Cross-origin iframes have no identity and are not acted on by id.
- `click_xy` / `type_xy` are coordinate based and carry no identity (gap 9). MCP callers that act without having observed the tab
  have nothing to compare against and are unchecked.
- A page whose element names change on every render (a rotating label) will refuse every action until the run's error limit; that
  fails closed.

## 5. Known gaps (not fixed)

1. **Everything the heuristics do not match is only as safe as the model.** Label and phrase checks are regular expressions over
   English text. Other languages, images of text, canvas buttons, and `type + submit` (Enter in a field inside a payment form) are not
   covered. A cross-origin iframe is opaque to both the model and the checks.
2. **Auto mode (including every scheduled run, whose default is `auto`) approves `send`, `delete`, `host`, `step` and model-flagged
   `risk` steps itself.** That is what "never ask" means here. Use Ask mode, or restrict the client with `allow` / `approve_kinds`,
   for anything that touches accounts you care about. Auto does stop for login, captcha, injection and (by default) payment.
3. **The injection phrase check is English and phrase based.** It will miss paraphrases and will fire on pages that discuss prompt
   injection. A hit costs one approval per page state, not a failure.
4. **Open mode is single-user.** Any local process can use the API or the socket; there is no OS-level isolation. The Host/Origin
   checks only keep web pages out.
5. **`data/clients.json` stores client tokens in plain text**, and `data/schedules.json` stores the `values` given to a schedule
   (credentials included, if you put them there). Protect the data directory like a password file.
6. **Redaction is pattern based** (section 6). It does not know that an arbitrary name or address is private.
7. **No per-task browser isolation in extension mode:** a task can read any open tab's page if given its id (`/browser/tabs`,
   `/extract` with `tab_id`), and runs inside your real sessions.
8. **Real-model robustness is unmeasured.** The offline tests use a keyword fake. We have not run an injection benchmark against
   Decision 1 or the fallback model.
9. **Coordinate actions are not bound to an element.** `click_xy` / `type_xy` (Computer Use) act at a point. The approval check
   resolves the point to the observed element, but the page can move content under that point before the click. Residual risk,
   no identity can be attached to a point.

## 6. Traces, logs and stored data

Written with `DB_REDACT` on (the default; `DB_REDACT=0` turns it off):

- Every trace step, the job log (`jobs.jsonl`) and finished runs in `data/runs.sqlite` have their strings masked: Google, OpenAI
  style (`sk-`), GitHub, AWS and Slack keys, bearer tokens, JWTs, secrets in `?token=`-style query parameters,
  `password: value` pairs, email addresses, phone-like numbers and card numbers that pass the Luhn check. Text typed into a field
  whose label looks like a credential (password, OTP, CVV, card number, API key...) is replaced whole, and the values of task slots
  named like credentials are masked wherever they appear.
- A step that types into a credential-looking field is never put in the replay cache, and saved workflows keep neither the typed text
  nor the slot value for such fields (you supply it at run time).
- Numbers in URLs and identifiers dbrowser writes itself (`task_id`, `client`, `kind` ...) are left alone, so the cost ledger, the
  dashboard and calibration keep working (`test_redact.py::test_agent_trace_redacted_and_cache_and_ledger_intact`).
- Retention: `DB_TRACE_RETENTION_DAYS` (default 0 = keep forever) prunes trace files, `jobs.jsonl` / `labels.jsonl` lines and stored
  runs at server start. `python -m dbrowser.cli traces prune --older-than DAYS [--dry-run]` does the same on demand.
- Sharing: `python -m dbrowser.cli traces redact traces/<task>.jsonl` writes `<task>.redacted.jsonl`. Read it before you attach it
  to an issue.

Trade-offs you should know about:

- A retried run loaded from storage after a restart sees masked slot values; those slots are dropped and re-extracted from the goal
  rather than typing the mask.
- The replay cache stores typed values (so a cache hit costs zero tokens). It is a plain file next to the traces. Keep it private.
- Live API responses (`GET /tasks/{id}`) for a running or just-finished task are not redacted; they go to the authenticated client
  that owns the task.

## 7. Reporting

See `SECURITY.md`. If you find a way for page content to skip an approval, please include the page and the sequence of steps; a
failing test like the ones in `tests/test_injection.py` is the best report.
