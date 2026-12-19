<div align="center">

<img src="docs/assets/logo.svg" alt="dbrowser logo: a cursor above three score bars, the middle one highlighted" width="120">

# dbrowser

**Browser automation that spends tokens like a miser.**

A small, fast "decision" model picks the next click. A big generative model is only called when it has to be.
Works from your own Chrome (extension), from a CLI, from a REST API, or as an MCP server for Claude, Cursor and other AI tools.

[![CI](https://github.com/Ravikisha/dbrowser/actions/workflows/ci.yml/badge.svg)](https://github.com/Ravikisha/dbrowser/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![Status: alpha](https://img.shields.io/badge/status-alpha-orange)

<img src="docs/assets/demo.gif" alt="dbrowser typing a search, opening a product and adding it to the cart, with a cursor and caption before each action" width="860">

<sub>Real run, real Gemini models, about $0.001: type a search, open the product, add it to the cart. The cursor and caption show what it is about to do.</sub>

</div>

---

## Why

Most browser agents send a screenshot or a pile of HTML to a large model on every step. That is slow and expensive.

dbrowser does it the other way round:

- **Decision first.** Each step is one cheap request to Gemini *Decision 1*, a scoring model that returns calibrated
  probabilities and **zero output tokens**. When it is confident, dbrowser clicks the element directly.
- **Generative model as a fallback.** Typing free text, picking from odd widgets, or a low-confidence step escalates to a
  normal Gemini model (with a low-resolution screenshot only if vision is needed).
- **Replay cache.** A page you have seen before costs almost nothing the second time.
- **Short observations.** The model sees `[12] button "Search"` lines, not HTML.

In the measured runs below, a multi-step task cost about **$0.0004** and the replay of the same task about **$0.00007**.

## Measured

Real models, 9-10 December 2026, auto mode. Small samples: treat them as a starting point, not a benchmark.

| Run | Steps | Decision 1 calls | LLM calls | Output tokens | Cost | Wall time |
|---|---|---|---|---|---|---|
| Local shop: search + add to cart | 5 | 5 | 0 | 0 | $0.00037 | 7.0 s |
| Same task, replay cache | 5 | 1 | 0 | 0 | $0.000073 | 4.5 s |
| Wikipedia: search + open article | 3 | 3 | 1 (typing) | 98 | $0.0018 | 12.6 s |

| Suite (5 local multi-step tasks) | Variant | Success | Steps / task | $ / task | s / task |
|---|---|---|---|---|---|
| local | **full** | **100%** | 2.2 | $0.00038 | 5.7 |
| local | no savings | 80% | 3.2 | $0.00080 | 6.5 |
| local | LLM only (no Decision 1) | 80% | 3.0 | $0.00104 | 16.7 |

Decision-first wins on multi-step work. On one-step lookups the generative model's URL shortcut can be cheaper.
Reproduce with `python -m dbrowser.cli bench bench/local_tasks.jsonl --variants full,none,llm_only`.

## Screenshots

<table>
<tr>
<td width="34%"><img src="docs/assets/panel_run.png" alt="The side panel in Chrome: a running task with each step, who decided it and the live cost"></td>
<td width="66%"><img src="docs/assets/dashboard.png" alt="The dashboard: tasks, success rate, cost per task, share of cheap steps and the Decision 1 calibration chart"></td>
</tr>
<tr>
<td align="center"><sub>Side panel in your own Chrome: each step, who decided it, live cost</sub></td>
<td align="center"><sub>Dashboard: cost per task, cheap-step share, Decision 1 calibration</sub></td>
</tr>
</table>

The demo above and the dashboard come from three real runs on the [demo shop](examples/demo-shop): 100% finished, $0.0006 per task,
90% of steps decided without the large model. That is a tiny sample on an easy site. It shows the tool works, not how it fares on the open web.

## How a step works

```
settle (DOM quiet, no pending timers/fetch)  ->  extract visible interactive elements   [12] button "Search"
  -> diff vs last step -> pre-rank top-K (no model) -> replay cache hit? -> act (0 tokens)
  -> ONE Decision 1 request: target / done / risk / route / slot
  -> confident: act by element id (0 output tokens)
     route = vision / think, low confidence, <select> or free text: escalate to the generative model
     risk: stop and ask the user (status needs_user)
```

Parallel tasks ("multiple cursors") are one isolated browser context per task inside one Chromium, bounded by `--contexts`.

## Quick start

You need Python 3.11+ and a free [Google AI Studio](https://aistudio.google.com/) key.

```bash
git clone https://github.com/Ravikisha/dbrowser.git
cd dbrowser

python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m playwright install chromium

cp .env.example .env                 # then put your key in GEMINI_API_KEY
python -m dbrowser.cli probe-decision     # first run: checks the Decisions API wire format
```

Try it without any key (no model calls):

```bash
python -m dbrowser.cli observe https://news.ycombinator.com --goal "open the top story"
```

Want something safe to try it on? There is a [demo shop](examples/demo-shop) in the repo:

```bash
python -m http.server 8080 --directory examples/demo-shop &
python -m dbrowser.cli run "Type 'mouse' into the search box, search, open the Wireless Mouse and add it to the cart" http://127.0.0.1:8080/index.html --headed
```

Run a task:

```bash
python -m dbrowser.cli run "Search for laptop" https://example.com --slot query=laptop --headed
```

Start the backend (REST API + web console on http://127.0.0.1:8000):

```bash
python -m dbrowser.cli serve --show          # --show: visible Chrome, target outlined before each action
```

### Use your own Chrome (recommended)

1. Start the backend as above.
2. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and pick the `extension/` folder.
3. Click the extension icon. The side panel opens (green dot = connected). Type a task and press **Run**.

It runs in your current tab (or a new tab in a "dbrowser" tab group) with your logins. Actions are outlined in red, steps, tokens
and cost stream into the panel, and **Stop** cancels. For a backend on another machine, set `ws://host:8000/ext` and a token in
the panel settings (`DB_API_TOKEN` on the server).

## Use it from Claude, Cursor and other AI tools (MCP)

`python -m dbrowser.cli mcp` is a stdio MCP server that talks to a running backend (`DB_SERVER`, default `http://127.0.0.1:8000`).

```bash
claude mcp add dbrowser -- /path/to/dbrowser/.venv/bin/python -m dbrowser.cli mcp
```

For Claude Desktop, Cursor and others, use the same command and arguments in their MCP config. See
[`.mcp.json.example`](.mcp.json.example).

Tools include `run_task`, `get_task`, `cancel_task`, `approve_task`, `browser_status`, `browser_tabs`, `browser_open`,
`browser_observe`, `browser_act`, `browser_screenshot`, `extract_data` and `schedule`.
`browser_observe` returns short element lines (hundreds of tokens) instead of HTML or screenshots, so the calling AI saves tokens too.

## Features

| Feature | What it does |
|---|---|
| **Approvals** | Risky steps (login, payment, send, delete, prompt injection on the page, or hosts you list) pause with `awaiting_approval`. Approve in the panel, console, API or MCP. Approved steps are never cached. |
| **Auto values** | Leave values empty and one small JSON call pulls typed values out of your prompt. |
| **Workflows** | Save a finished task and replay it. Elements are found by role, name and row context, so replays make 0 model calls unless the page drifted. |
| **Schedules** | Run a goal or workflow every N minutes or daily at a time, with `notify: always / on_change / never` and a webhook. |
| **Extraction** | Turn a page into rows plus CSV/JSON (`POST /extract`, `extract_data`). Sends visible text only. |
| **Frames and dropdowns** | Same-origin iframes are read and acted in. Cross-origin frames go to the vision fallback. `<select>` is handled cheaply. |
| **Site rules** | Per-client allow / block lists and which action kinds need approval. |
| **Dashboard** | `/dashboard`: tasks, success, cost, cheap-step share, and a Decision 1 reliability diagram with ECE. |
| **Clients** | Per-client tokens, tasks, workflows, schedules, rules and stats (`python -m dbrowser.cli client add NAME`). |
| **Packaging** | `install.ps1` (Windows), `Dockerfile` + `docker-compose.yml`, `package-extension` for the Chrome Web Store. |

### Token-saving switches

Every one can be turned off for ablations with `DB_OPT_<NAME>=0`.

| Switch | What it does |
|---|---|
| `DEDUPE` | merge links/buttons that lead to the same place so Decision 1 does not split its vote |
| `ANSWER_CHECK` | ask "is the answer on screen?" first; if yes, one small read and the run ends |
| `PAGE_TEXT` | add only the few page text lines relevant to the goal (prices, dates) |
| `SHORT_LINES` | trim link URLs to path + short query |
| `NO_DUP_LIST` | send each element once |
| `TWO_STAGE` | ask about the 15 most relevant elements first, then the next 15 |
| `MARGIN` | act on a clear winner (p1 >= 0.55 and 0.25 ahead) below the 0.80 threshold |
| `SCROLL_ROUTE` | scroll when that is the likely next step instead of escalating |
| `SLIM_FALLBACK` | the fallback model gets the same 30 candidates, not 60 |
| `JUMP` | when a direct URL is obvious, one fallback call navigates there |

## Configuration

Environment variables (put them in `.env`, see [`.env.example`](.env.example)):

| Variable | Meaning |
|---|---|
| `GEMINI_API_KEY` | your Google AI Studio key |
| `DB_API_TOKEN` | admin token. **Required if the server is reachable by anyone else.** `serve` refuses non-localhost hosts without it |
| `DB_DECISION_MODEL`, `DB_LLM_MODEL` | model names (defaults `gemini-decision-1` and `gemini-3.5-flash-lite`) |
| `DB_TAU_TARGET`, `DB_TAU_DONE`, `DB_TAU_RISK` | confidence thresholds |
| `DB_TOP_K`, `DB_SHOT_RES`, `DB_THINKING_LEVEL` | candidates per step, screenshot resolution, thinking level |
| `DB_MAX_TASK_COST` | per-task spend cap (default $0.25) |
| `DB_HEADLESS=0` | show the browser |
| `DB_TRACE_DIR` | where step traces go |
| `DB_RECORD_VIDEO_DIR` | record a `.webm` of each isolated task (handy for demos and bug reports) |
| `DB_SHOW=1` | outline the target and show a caption before each action |

Every step is written to `traces/<task>.jsonl` with the Decision 1 probabilities and the action taken. That is the data you use to
pick good thresholds.

## Safety

- Runs never pay unless the client's rules set `auto_payments: true`.
- Captcha and bot-check pages pause for you (or stop, in auto mode).
- Login and credential pages stop with `needs_user`. Log in by hand once with `--profile <dir>`; cookies persist.
- A per-task cost cap and an optional per-client daily budget (HTTP 402 when reached).
- The browser extension asks for `<all_urls>` because it operates pages for your own tasks. It injects no library into websites.

This is alpha software that clicks things on real websites on your behalf. Read the [security policy](SECURITY.md), start with
approvals on, and do not point it at accounts you cannot afford to lose.

## Project layout

| Path | Role |
|---|---|
| `dbrowser/browser/` | page extractor, settle logic, actions by element id, Chromium pool, in-page cursor |
| `dbrowser/observe.py`, `rank.py` | serialisation, diffs, fingerprint, pre-ranker |
| `dbrowser/decision.py`, `generative.py` | Decision 1 client and the generative fallback (each has a fake for tests) |
| `dbrowser/agent.py` | the loop, gating, loop guard, JSONL traces |
| `dbrowser/cache.py`, `ledger.py` | replay cache; tokens, cost and latency per call |
| `dbrowser/server.py`, `cli.py` | FastAPI backend, CLI, MCP bridge |
| `extension/`, `extension-ui/` | Chrome extension (MV3) and its React + Vite + Tailwind side panel source |
| `tests/` | offline tests: a local test shop plus fake models, and real-Chromium extension tests |
| `examples/demo-shop/` | a small static shop to try the agent on safely |
| `bench/` | task files and result CSVs for the ablations |
| `docs/research/` | the research notes behind the design |

Rebuild the side panel after editing it: `cd extension-ui && npm install && npm run build`. The built output is committed in
`extension/panel/` because Manifest V3 forbids remote code.

## Development

```bash
pip install -e ".[dev]"
python -m playwright install chromium
python -m pytest -q          # offline; the extension tests start a real Chromium (use xvfb-run on a headless Linux box)
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Known gaps

- The Decisions API has no official reference page yet. The wire format was checked against the live API on 9 December 2026
  and `probe-decision` re-checks it on your machine.
- Free text that is not in your prompt (for example composing a message) still escalates to the LLM.
- Cross-origin iframes (payment widgets, embeds) are not readable as elements and go to the vision fallback.
- Gemini's Computer Use (coordinate) tool is not wired in yet. The vision fallback uses ref-based tools plus a screenshot.
- The calibration label is a proxy (no error and the page changed). Human labels from the console override it.

## Roadmap

- Computer Use fallback for canvas-style pages
- More models behind the same decision interface (so it is not Gemini-only)
- Published benchmark on a standard web-agent task set
- Chrome Web Store listing

Ideas and pull requests are welcome.

## Research background

The design, the sources and the open questions are in [`docs/research/`](docs/research/), starting with
[`Gemini browser agent token efficiency.md`](docs/research/Gemini%20browser%20agent%20token%20efficiency.md).

## License

[MIT](LICENSE) (c) 2026 Ravi Kishan
