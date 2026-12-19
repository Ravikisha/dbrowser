# Parallel ("multi-cursor"), hierarchical, and cost-efficient browser-agent architectures

Notes on sources: search-tool summaries were checked against primary pages where possible (browser-use blog and docs, Browserbase blog, arXiv abstracts). Claims I took only from search snippets are marked "(snippet)". Research date: 2026-12-09.

## 1. Production frameworks: how they handle parallelism, speed and cost

### Takeaway
Production frameworks get speed and low cost from four techniques: (a) DOM-first, text-only state with screenshots only on demand; (b) small output-token budgets, either terse actions or several actions per LLM call; (c) prompt or KV caching of the history prefix; (d) caching actions or scripts so a repeat run needs no LLM. For parallelism, all of them run one agent per browser/context/session. None documented "multiple cursors" inside one page. Parallel runs multiply billing linearly.

### Cited Findings
**browser-use**
- BU 1.0 (Oct 9, 2025): 68 s per task on average on OnlineMind2Web, against Gemini 2.5 Computer Use 225 s, Claude Sonnet 4.5 285 s, Sonnet 4 295 s, and OpenAI CUA 330 s. That is about 3 s per step, with 65.7% accuracy. — [browser-use "speed matters"](https://browser-use.com/posts/speed-matters)
- Latency anatomy from the same post: each screenshot adds about 0.8 s to inference. 1,000 input tokens take about 29.1 ms, while 10 output tokens take about 62.6 ms ("~215x more time" per token for output). Most actions fit in 10–15 output tokens. Pricing for their model: $0.50/M input, $3.00/M output, $0.10/M cached. — [browser-use "speed matters"](https://browser-use.com/posts/speed-matters)
- Speed techniques in that post: agent history goes before browser state so the history prefix stays KV-cached; navigation is DOM-first with screenshots only when needed; an `extract` tool runs a separate LLM call on page markdown (20k+ token pages) and returns only the relevant text; the action space is terse; models are custom-trained. — [browser-use "speed matters"](https://browser-use.com/posts/speed-matters)
- `max_actions_per_step` (multiple actions per LLM call): the current default is 4, for example filling 4 form fields in one step. Actions run "until the page changes". Older versions defaulted to 10. `flash_mode` skips the evaluation, next-goal and thinking fields and keeps only memory, overriding `use_thinking`. Newer docs say some 0.x knobs (flash_mode, use_thinking) are now ignored with a warning. — [browser-use all-parameters (snippet)](https://docs.browser-use.com/open-source/customize/agent/all-parameters.md); [system prompt docs (snippet)](https://docs.browser-use.com/customize/system-prompt); [cloud legacy agent: flash_mode = "faster but less careful navigation"](https://docs.browser-use.com/cloud/legacy/agent)
- Parallelism: the official parallel-browser template gives each agent its own browser instance and is labelled experimental ("agents might conflict each other"). — [browser-use parallel template (snippet)](https://docs.browser-use.com/open-source/examples/templates/parallel-browser.md); [Run 4 browsers in parallel showcase](https://browser-use.com/showcase/run-parallel-browsers)
- Cost per task (snippets from pricing pages, which conflict): the "bu-ultrafast" preset has a $0.006 median task cost. Browser time is listed as $0.06/hr on one page and $0.02/hr on another. A typical Opus 4.7 task cost $0.70–$1.64 depending on API version. — [browser-use pricing](https://browser-use.com/pricing); [pricing.md](https://browser-use.com/pricing.md). I could not verify which page is current.
- Zero-token reruns: in "deterministic rerun", one full agent run produces a cached script that later runs execute with no LLM. The first call costs about $0.05–$1.00 in LLM spend, and reruns $0 (snippet). — [browser-use cloud docs (snippet)](https://docs.browser-use.com/cloud/agent/cache-script.md). The current cache-script page describes a workspace-based variant: the agent writes and tests a script, and on rerun the script must refetch live data. If the script fails, the agent inspects the live page and repairs it. In this version each rerun still starts a model, and no cost figures are given. — [browser-use cache-script](https://docs.browser-use.com/cloud/agent/cache-script.md)
- workflow-use: a recorded or demonstrated flow is compiled by an LLM into a deterministic script with variables. Runs go through `run_with_no_ai()`, and the agent falls back to browser-use when a step fails. — [workflow-use README](https://cdn.jsdelivr.net/gh/browser-use/workflow-use@main/README.md); [AlphaSignal coverage](https://alphasignal.ai/news/browser-use-ships-workflow-use-to-run-automations-a-million-times-without-ai)

**Stagehand (Browserbase)**
- v3 dropped the Playwright dependency and talks to Chrome over raw CDP to cut round-trip time. Actions run deterministically through CDP, and the LLM only identifies targets. — [Stagehand v3 launch blog](https://browserbase.com/blog/stagehand-v3); [v3 act docs](https://docs.stagehand.dev/v3/basics/act)
- Local caching: set `cacheDir`. The first run of an action is cached, and later runs reuse it without LLM calls. A cached `act()` replays deterministically with self-heal off. If the selector no longer resolves, Stagehand falls back to full inference. `selfHeal` is on by default. — [v3 deterministic-agent best practices](https://docs.stagehand.dev/v3/best-practices/deterministic-agent); [v3 Stagehand reference](https://docs.stagehand.dev/v3/references/stagehand.md)
- Server-side cache (Feb 24, 2026): the cache key is a SHA-256 of method + normalized URL + DOM hash + project scope + method-specific fields. Variables let one cached selector take different input values. Secrets are not cached. Entries live 48 h, scoped to a project. When the page has drifted, the request becomes a miss, runs live, and writes a new entry ("A wrong cached click is worse than a slow click"). Reported speedup is up to ~80% from the first run to the cached run, with no token or $ figures. Caching breaks on pages that render differently each load, randomized URLs, and changes not visible in the DOM. — [Browserbase: We built caching into Stagehand](https://browserbase.com/blog/stagehand-caching)
- A Browserbase page says Stagehand v4 moves the runtime into the browser and breaks v3 scripts (snippet, unverified). — [Browserbase Stagehand page](https://www.browserbase.com/stagehand)

**Amazon Nova Act**
- GA (Dec 2025). AWS claims over 90% task reliability at scale (vendor claim). Pricing is $4.75 per agent-hour of elapsed time. Each parallel agent is billed separately. — [AWS News Blog GA post](https://aws.amazon.com/blogs/aws/build-reliable-ai-agents-for-ui-workflow-automation-with-amazon-nova-act-now-generally-available); [Nova pricing](https://aws.amazon.com/nova/pricing); [What's New Dec 2025](https://aws.amazon.com/about-aws/whats-new/2025/12/build-automate-production-ui-workflows-nova-act)
- The `act()` call runs one agentic loop within a session. The model supports at most 100 sequential steps per task. — [Nova Act user guide](https://docs.aws.amazon.com/nova-act/latest/userguide/what-is-nova-act.html); [AWS AI Service Card](https://docs.aws.amazon.com/ai/responsible-ai/nova-act/overview.md)
- Amazon reported ScreenSpot Web Text scores of 94% for Nova Act, 88% for OpenAI CUA and 90% for Claude 3.7 Sonnet (internal test, vendor-reported). — [NBC News](https://www.nbcnews.com/business/business-news/amazons-nova-ai-agent-launch-puts-rivals-openai-anthropic-rcna198908)

**OpenAI Operator / CUA**
- An aggregator says the standalone Operator preview has been retired (folded into ChatGPT agent). This is unverified against OpenAI. — [aiagentstore comparison](https://aiagentstore.ai/compare-ai-agents/nova-act-vs-openai-operator)

### Inferences
- Output tokens dominate latency (~215x per token compared with input). So cutting output fields (flash mode) and batching actions in one output gives larger wall-clock gains than shrinking input. Input shrinkage still matters for cost.
- The usual production pattern is "LLM once, replay many": Stagehand cache, browser-use deterministic rerun, workflow-use. In each case, a guarded fallback to the live agent on cache miss or drift handles reliability.
- No framework showed true multi-cursor concurrency inside one page. "Parallel" means N isolated browsers, contexts or sessions, each with its own agent loop, so cost scales linearly with N.

### Gaps
- I did not research Skyvern, Steel, Notte, LaVague, Agent-E, Playwright MCP, Anthropic computer use or Browserbase session concurrency limits within the tool budget. I have no cited figures for them.
- I found no OpenAI CUA/Operator $-per-task or tokens-per-task figure.
- I could not verify the exact browser-use flash-mode speedup.

## 2. Research: planner–executor, speculation, memory/skills, caching, routing

### Takeaway
Planner–executor splits and learned workflows or skills raise success rates. Speculative execution and template fast paths cut latency and cost by about 1.3–2x with no reported accuracy loss. Small-to-large routing or cascades can cut cost by up to ~88% for a few points of accuracy. A 2026 budget-matched study is an important caveat: memory and skill modules (AWM, ASI, ReasoningBank) often do not pay for their tokens compared with simply giving the actor more steps.

### Cited Findings
**Planner–executor**
- Plan-and-Act (ICML 2025) splits the agent into a Planner (structured plan) and an Executor (environment actions), with replanning, and uses synthetic data to fine-tune both. It reports SOTA on WebArena-Lite, but the figure differs by version: 53.94% in the v3 PDF, ~54% in v2, and 57.58% in the alphaXiv abstract, which also gives 81.36% text-only on WebVoyager. — [arXiv 2503.09572](https://arxiv.org/abs/2503.09572); [v3 PDF](https://arxiv.org/pdf/2503.09572v3); [PMLR](https://proceedings.mlr.press/v267/erdogan25a.html)

**Workflow memory / skills**
- Agent Workflow Memory (ICML 2025) induces reusable workflows from trajectories, offline or online. It reports +24.6% relative success on Mind2Web and +51.1% on WebArena, +12.0 absolute points over the BrowserGym baseline, and +8.9 / +14.0 points on cross-website and cross-domain splits. — [arXiv 2409.07429](https://arxiv.org/abs/2409.07429v1); [PMLR](https://proceedings.mlr.press/v267/wang25bx.html)
- SkillWeaver: the agent proposes, synthesizes and hones skills into reusable APIs. It reports +31.8% relative success on WebArena and +39.8% on real sites. APIs from strong agents improve weak agents by up to 54.3% on WebArena. The full text gives slightly different ranges (25–38%, and 40–130% for weak agents). — [arXiv 2504.07079](https://arxiv.org/abs/2504.07079v1); [project page](https://osu-nlp-group.github.io/SkillWeaver)
- WebXSkill (Microsoft, 2026) reports up to +9.8 points on WebArena and +12.9 on WebVoyager over its baseline, with skill adoption "roughly doubling" WALT and SkillWeaver (snippet). — [arXiv 2604.13318](https://arxiv.org/pdf/2604.13318)
- Counterpoint (EMNLP 2026, ServiceNow): under a fixed token budget, a vanilla actor given the same tokens as extra steps matches or beats AWM, ASI and ReasoningBank in aggregate success, often with fewer total tokens. Gains from memory and skills "often disappear against a budget-matched actor". Setup: 4 WebArena domains with Gemini 3 Flash, GPT-5.4-mini and Qwen 3.6-27B, plus WorkArena-L1. Run-to-run variance is material. — [arXiv 2606.15017](https://arxiv.org/abs/2606.15017); [EMNLP 2026 PDF](https://aclanthology.org/2026.emnlp-main.1657.pdf)

**Speculation / macro actions / environment caching**
- Speculative Actions (Columbia, ICLR 2026 oral): a fast model predicts next actions, which run in parallel and are committed only if the main model agrees (lossless). It reports up to 55% next-action prediction accuracy. A multi-action variant speculates several actions per step, and the paper derives closed-form cost and latency results. — [arXiv 2510.04371](https://arxiv.org/abs/2510.04371); [ICLR 2026](https://www.iclr.cc/virtual/2026/oral/10009727)
- Skim (Wong, Hsieh, Nath, Netravali, 2026): offline profiling of site URL and answer templates. At runtime it matches the query to a template, builds the target URL directly, extracts the answer with a small model, and checks it with a verifier. If that fails, the full agent runs, warm-started from the fast-path URL. Results: 1.9x lower median per-task cost and 33.4% lower latency with no accuracy loss, on WebVoyager, AgentOccam and BrowserUse backbones. — [arXiv 2605.16565](https://arxiv.org/abs/2605.16565); [MSR page](https://www.microsoft.com/en-us/research/publication/skim-speculative-execution-for-fast-and-efficient-web-agents/)
- "What Limits Agentic Systems Efficiency?" (SpecCache): web environment latency can be up to 53.7% of total web-agent latency. The paper proposes caching plus speculative execution of environment calls. — [arXiv 2510.16276](https://arxiv.org/html/2510.16276v1)
- Speculative Macro Commit: mines recurring multi-action patterns from traces and commits them as single units. Reports −18.59% latency at baseline reward on a τ²-bench Telecom subset (tool agents, not browser). — [arXiv 2609.03236](https://arxiv.org/pdf/2609.03236)

**Routing / cascades**
- WebRouter: a query-level router for web agents using a cost-aware variational information bottleneck. It cuts operating cost by 87.8% for a 3.8% accuracy drop, compared with a GPT-4o browser-use baseline. — [arXiv 2510.11221](https://arxiv.org/pdf/2510.11221)
- Step-level Optimization for Efficient Computer-use Agents: per-step small-to-large escalation cascades stay close to standalone GPT-5.2 accuracy at lower cost and latency. The large model sets the accuracy ceiling, and the small model mostly determines cost. — [arXiv 2604.27151](https://arxiv.org/pdf/2604.27151)
- Timeout cascades (coding agents): small-model-first cascades can increase wall-clock time because tasks restart on the large model. Up-front difficulty routers avoid that. — [arXiv 2611.24324](https://arxiv.org/pdf/2611.24324)
- Planner-as-Router routes a model per subtask at plan time, and names FrugalGPT, AutoMix and MasRouter as prior art. — [arXiv 2609.32917](https://arxiv.org/pdf/2609.32917)

### Inferences
- A cheap stack could combine: planner (strong model, called rarely) → executor (small model, multi-action outputs) → step-level escalation to the large model on low confidence. Add a site-template fast path (Skim) and a selector/script cache (Stagehand, browser-use) with drift-checked fallback.
- Memory and skill modules should be judged against a budget-matched baseline (per 2606.15017). Deterministic replay caches avoid that problem because a cache hit uses zero tokens, which learned in-prompt workflows do not.
- Speculation pays off most where environment latency is large (up to 53.7%) and actions are predictable.

### Gaps
- I did not retrieve numbers for WebPilot, Agent S / S2, WebDreamer, ICAL or parallel-exploration multi-agent web systems within the tool budget.
- I found few standardized tokens-per-task or $-per-task numbers across papers. Most report relative success or relative cost.
- I could not confirm FrugalGPT's "up to 98% cost reduction" from the primary paper (secondary source only).

## 3. CDP / Playwright mechanics: isolated contexts, concurrent input, page stability

### Takeaway
Parallel agents inside one browser process should each get their own BrowserContext (incognito-like isolation: cookies, storage, cache) or their own page target. Background tabs are throttled by Chrome (timers, no rAF), so concurrent multi-tab automation needs throttling-disable flags or separate windows/contexts. For readiness checks, use a MutationObserver "DOM settled" quiet window with a hard timeout rather than `networkidle`.

### Cited Findings
- Playwright BrowserContexts are isolated sessions inside one browser process, which makes them the standard unit for parallel runs. Each test gets its own context. — [Playwright: Browser contexts](https://playwright.dev/docs/browser-contexts); [Browserbase: Understand Playwright's BrowserContexts and Pages (Aug 2024)](https://www.browserbase.com/blog/understand-playwright-s-browsercontexts-and-pages)
- A Playwright issue notes that CDP historically exposed only page/renderer targets. Focus and blur handling was shaped to keep automation deterministic. `document.hasFocus()`, `visibilityState` and focus/blur listeners are renderer-level signals, not authoritative tab-strip state. — [microsoft/playwright issue #41873](https://github.com/microsoft/playwright/issues/41873)
- Chrome background throttling:
  - Background timers have been capped at about 1 Hz and batched since Chrome 11.
  - Since Chrome 57, background tabs get a CPU budget for timers, starting after 10 s in the background.
  - Chrome 88 added intensive throttling.
  - requestAnimationFrame is not called in background pages.
  - Audible pages are exempt.
  - The flags `--disable-background-timer-throttling` and `--disable-renderer-backgrounding` exist for test suites.
  — [Chrome: Background tabs in Chrome 57](https://developer.chrome.com/blog/background_tabs); [Timer throttling in Chrome 88](https://developer.chrome.com/blog/timer-throttling-in-chrome-88?hl=en); [blink-dev Intent to Ship](https://groups.google.com/a/chromium.org/g/blink-dev/c/XRqy8mIOWps); [gist on flags](https://gist.github.com/fotinakis/474971a7e98ec358ba2c)
- `networkidle` means no network connections for 500 ms. Playwright discourages it for tests, and pages with polling, ads or analytics may never become idle. Playwright actions already auto-wait. Biome has a lint rule against `networkidle`. — [BrowserStack waitForLoadState guide](https://www.browserstack.com/guide/playwright-waitforloadstate); [Biome noPlaywrightNetworkidle](https://biomejs.dev/linter/rules/no-playwright-networkidle); [Checkly waits](https://checklyhq.com/learn/playwright/waits-and-timeouts)
- DOM-settle pattern: Intuned's `waitForDomSettled` waits until a MutationObserver sees no mutations for a settle duration. A Stagehand PR resets a 2 s timer on each mutation. Another agent uses a 0.1 s stable-DOM threshold with a 3 s maximum. — [Intuned waitForDomSettled](https://intunedhq.com/docs/automation-sdks/intuned-sdk/typescript/helpers/functions/waitForDomSettled); [stagehand-python PR #120](https://github.com/browserbase/stagehand-python/pull/120/files); [arche-browser wait.py](https://glama.ai/mcp/servers/@GizAI/arche-browser/blob/4a79493865b6b495df366fdbcb9216047e5ea1cc/arche_browser/wait.py)
- A MutationObserver misses layout-only or style changes that leave the DOM intact. Pair it with ResizeObserver. This is also a TOCTOU risk for browser agents, where the page changes between observation and action. — [Atomicity for Agents, arXiv 2603.00476](https://arxiv.org/pdf/2603.00476); [Chrome: detect DOM changes with mutation observers](https://developer.chrome.com/blog/detect-dom-changes-with-mutation-observers.md.txt)

### Inferences
- For "multi-cursor" in one browser: give each agent its own context, or a page in its own window, and drive each via its own CDP session concurrently. Launch with throttling-disable flags so non-focused tabs keep running timers and rendering. Readiness = DOM settled (~100–500 ms quiet, 2–3 s cap) plus the target element being actionable. This avoids `networkidle`.
- Stability waits are environment latency. Combining short settle windows with speculation (SpecCache, Skim) targets the up-to-53.7% environment share.

### Gaps
- I found no authoritative source on whether CDP `Input.dispatchMouseEvent` / `Input.dispatchKeyEvent` sent to a background (non-active) tab are processed correctly without `Page.bringToFront`. This needs empirical testing or Chromium source review.
- I did not verify how the throttling flags behave in new headless Chrome (`--headless=new`) or under Chrome 88+ intensive throttling.
- I found no documented framework that runs multiple simultaneous "cursors" in the same page. Native input events are serialized per renderer, but I found no source confirming this.
