# Structured (Text) Page Representations and Token Compression for LLM Web Agents

Scope note: about 17 tool calls. Primary sources fetched: Read More Think More (2604.01535), FocusAgent (2510.03204), Prune4Web (2511.21398), D2Snap (2508.04412v2), Playwright MCP snapshot docs, the Browserbase Stagehand caching blog. Everything else comes from search snippets and abstracts and is marked as such. Numbers marked "[unverified]" should not go into the final report without checking.

## Q1. Key papers and their measured numbers (token reduction vs accuracy)

### Takeaway
The literature uses three main approaches:
- **Filter or rank candidates:** MindAct, WebLINX, Prune4Web, FocusAgent.
- **Rewrite or downsample the page:** AgentOccam, D2Snap, LCoW, AutoWebGLM, Agent-E.
- **Compress history:** diff-based history.

With a good filter, the observation shrinks by roughly 2-50x and task success drops only a few points; in some cases, especially for small models, success goes up. However, a 2026 study finds that frontier reasoning models (GPT-5.1, Claude Sonnet 4.6) gain up to +17.5 pp from full HTML over a compact AX tree. So whether compression is the right choice now depends on the model.

### Cited Findings

**Mind2Web / MindAct (Deng et al., NeurIPS 2023, arXiv 2306.06070)**
- Benchmark size: more than 2,000 open-ended tasks on 137 websites across 31 domains. — [arXiv 2306.06070](https://arxiv.org/abs/2306.06070)
- The abstract says the raw HTML of real-world websites is often too large to feed to an LLM, and that "first filtering it with a small LM significantly improves the effectiveness and efficiency of LLMs." — [arXiv 2306.06070](https://arxiv.org/abs/2306.06070)
- How the filter works: a cross-encoder scores HTML elements and the top-k go to the LLM. — [Read More Think More, related work](https://arxiv.org/html/2604.01535)
- MindAct Flan-T5XL scores (Element Acc / Op F1 / Step SR), as reproduced in Prune4Web Table 1:
  - Cross-Task: 55.1 / 75.7 / 52.0
  - Cross-Website: 42.0 / 65.2 / 38.9
  - Cross-Domain: 42.1 / 66.5 / 39.6
  - Same table, GPT-4 Cross-Task: 40.8 / 63.1 / 32.3
  - — [Prune4Web](https://arxiv.org/html/2511.21398v1)
- [unverified, from memory] The ranker is DeBERTa-based, top-50 candidates are passed on, and recall@50 is about 85-89%. The fetched abstract did not include these details.

**WebArena accessibility-tree observations**
- The WebArena AX tree is the standard text observation for BrowserGym and AgentLab.
- Size data points:
  - WebArena cluster-0 AX trees average about 2,170 tokens (FocusAgent Table 7). — [FocusAgent](https://arxiv.org/html/2510.03204v1)
  - Another paper says raw AX trees are "often 20,000 to 80,000 tokens" on long-horizon pages. — [Signal-Driven Observation, arXiv 2606.06708](https://arxiv.org/pdf/2606.06708) (search snippet only)
  - The two figures conflict; real sizes vary widely by site.

**AgentOccam (Yang et al., ICLR 2025, arXiv 2410.13825)**
- Observation changes: drops redundant and irrelevant elements and converts page elements to a Markdown-like compact form.
- Action changes: removes scroll, press, and hover.
- Results on WebArena's 812 tasks:
  - +26.6 absolute points (+161%) over a vanilla agent with the same LLM.
  - +9.8 points over the previous state of the art.
  - +5.9 points over concurrent work.
  - — [arXiv 2410.13825](https://arxiv.org/html/2410.13825v2) (search snippet)
- Follow-up: Region4Web (arXiv 2605.07134) argues that element-level granularity, as in AgentOccam, is suboptimal and proposes region-level observations. — [Region4Web](https://arxiv.org/pdf/2605.07134) (not fetched)

**Agent-E (Abuelsaad et al., Emergence AI, arXiv 2407.13032, Jul 2024)**
- DOM distillation offers three modes, chosen per sub-task by the navigator: `text_only`, `input_fields`, and `all_fields`.
- Each element gets a custom `mmid` attribute as a stable ID for actions.
- Result: 73.2% on WebVoyager, 10-30% above prior text and multimodal agents in most categories.
- — [arXiv 2407.13032](https://arxiv.org/abs/2407.13032v1); [emergentmind summary](https://www.emergentmind.com/topics/dom-distillation-and-denoising) (secondary; the per-mode token sizes were not found)

**Prune4Web (Zhang et al., Beihang; AAAI 2026; arXiv 2511.21398)** — [arXiv](https://arxiv.org/html/2511.21398v1)
- Problem: page DOMs run about 10k-100k tokens.
- Method: an LLM writes a `keyword_weights` dict, and a fixed Python scoring template runs it outside the LLM to keep the top-20 elements.
- Pipeline details:
  - Rule-based preprocessing keeps interactive elements and attaches nearby text to them.
  - Matches are tiered by attribute: visible text, then trusted attributes (aria-label, placeholder), then class and id.
- Effect: 25-50x fewer candidate elements.
- Grounding accuracy (1,101 test steps):

  | Setup | Grounding acc. | Recall@20 |
  |---|---|---|
  | Qwen2.5VL-3B FT, no pruning | 46.8% | – |
  | Qwen2.5VL-3B FT with Prune4Web | 88.28% | 97.5% |
  | Qwen2.5-0.5B FT with Prune4Web | 88.28% | – |
  | GPT-4o, end-to-end LLM pruning | 70.84% | – |
  | GPT-4o, Prune4Web filter | 80.65% | – |
  | GPT-4o-mini, end-to-end LLM pruning | 67.57% | – |
  | GPT-4o-mini, Prune4Web filter | 73.75% | – |

- Multimodal-Mind2Web, Prune4Web-3B unified (Element Acc / Op F1 / Step SR):
  - Cross-Task: 58.4 / 84.1 / 52.4
  - Cross-Website: 50.2 / 81.2 / 44.9
  - Cross-Domain: 49.2 / 84.4 / 46.1
- 30 online tasks, GPT-4o-mini: LLM top-N filtering 26.3% vs Prune4Web 31.6%. GPT-4o: 42.1% with either filter.

**D2Snap — "Beyond Pixels: DOM Downsampling" (Schiepanski & Piël, Surfly; arXiv 2508.04412)** — [arXiv v2](https://arxiv.org/html/2508.04412v2), [GitHub](https://github.com/surfly/D2Snap)
- Algorithm: a post-order traversal whose output is still a valid DOM.
  - Container elements are merged into their parents by depth ratio k.
  - Content elements become Markdown.
  - Interactive elements are kept intact.
  - script, style, and meta are removed.
  - Text is pruned by TextRank (ratio l).
  - Attributes are pruned by an LLM-derived semantic score (threshold m).
- AdaptiveD2Snap searches parameters, using a Halton sequence, until the output fits a token budget.
- Results (GPT-4o, Online-Mind2Web subset, 52 records from 18 tasks), mean tokens per snapshot:

  | Snapshot | Success | Tokens |
  |---|---|---|
  | Raw DOM (cut to 8k) | 38% | 8,121 |
  | Grounded GUI screenshot (browser-use style) | 65% | 3,754 |
  | Same, text only without image | 63% | 1,461 |
  | D2Snap∞ linearised | 67% | 7,178 |
  | Best D2Snap configs | 73% | about 17-24k |
  | D2Snap 3,.6,.9 | 71% | 11,487 |
  | Adaptive, 32k budget | 70% | 13,360 |
  | Adaptive, 8k budget | 42% (53% errors) | 5,667 |
  | Adaptive, 4k budget | 29% | 2,838 |

- Accuracy falls off a cliff at tight budgets.
- The authors find hierarchy is a significant feature: aggressive container merging (k=0.9) hurts.
- Caveat: small sample.

**WebLINX (Lù et al., ICML 2024, arXiv 2402.05930)**
- Benchmark: 100K interactions, 2,300 demonstrations, more than 150 sites.
- A retrieval-inspired model "prunes HTML pages by ranking relevant elements"; a dual-encoder ranks DOM elements against action history.
- Smaller fine-tuned decoders beat zero-shot GPT-4V, but all fine-tuned models struggle on unseen websites.
- — [arXiv 2402.05930](https://arxiv.org/abs/2402.05930); [2604.01535 related work](https://arxiv.org/html/2604.01535)

**FocusAgent (Kerboua et al., ServiceNow/Mila; arXiv 2510.03204, Oct 2025)** — [arXiv](https://arxiv.org/html/2510.03204v1)
- Method: GPT-4.1-mini, as a retriever, gets the numbered AX-tree lines plus the goal and returns line ranges to keep. Removed lines become a placeholder. A "soft" prompt that favors recall works best.
- Pruning and success (SR, %):

  | Backbone | Benchmark | Full tree | FocusAgent | Pruned |
  |---|---|---|---|---|
  | GPT-4.1 | WorkArena L1 | 53.0 | 51.5 | 51% |
  | GPT-4.1 | WebArena | 36.5 | 32.3 | 59% |
  | Claude 3.7 | WorkArena L1 | 56.7 | 52.7 | 50% |
  | Claude 3.7 | WebArena | 44.6 | 39.9 | 51% |

- Baselines:
  - Naive truncation to 5k tokens: 41.8% SR on WorkArena (−11 pp).
  - Embedding and BM25 chunk retrieval: about 40% SR at a similar pruning rate. An LLM retriever clearly beats lexical or embedding retrieval.
- Cost: with GPT-4.1-mini at $0.4/M and GPT-4.1 at $2/M, pruning must exceed about 20% to break even.
- Security bonus: under a WebArena Reddit popup injection, attack success fell from 90.4% to 1.0%.

**LCoW (KAIST/Oxford, ICLR 2025, arXiv 2503.10689)**
- A separately trained contextualization module rewrites the page observation for a decision LLM.
- The module is trained by checking whether the rewrite lets agents predict the correct action.
- Results:
  - +15.6% average success for closed LLMs and +23.7% for open LLMs on WorkArena.
  - With Gemini-1.5-flash, beats human experts on WebShop.
- — [arXiv 2503.10689](https://arxiv.org/abs/2503.10689v2) (abstract and snippet; token ratios not retrieved)

**AutoWebGLM (Lai et al., KDD 2024, arXiv 2404.03648)**
- Uses an HTML simplification algorithm, and stores action logs plus local HTML snippets as history. — [2604.01535 related work](https://arxiv.org/html/2604.01535)
- Specific token numbers were not retrieved.

**Read More, Think More (Enomoto et al., NEC; arXiv 2604.01535, Apr 2026)** — [arXiv](https://arxiv.org/html/2604.01535)
- Setup: WorkArena L1, 330 tasks.
- Per-step tokens (GPT-5.1 high):
  - AX tree: 6,720
  - HTML: 56,653 (8.4x)
  - AX tree + screenshot: 7,446
- HTML vs AX-tree success:
  - GPT-5.1 (high): 55.8 → 73.3 (+17.5)
  - Claude Sonnet 4.6: 52.4 → 67.0 (+14.6)
  - gemini-2.5-flash, thinking budget 16k: 45.5 → 56.7 (+11.2)
- HTML hurts weaker or open models:
  - gpt-oss-20b (high): −18.8
  - Llama-3.1-70B: −14.6
  - Qwen3-VL-235B: −5.2
- HTML helps on filter, sort, and dashboard tasks. It hurts on form, knowledge, and catalog tasks.
- It reduces intercepted-click errors, which the authors attribute to z-index and CSS information.
- Diff-based history:
  - Keeping 9 past observations as diffs costs 13,670 tokens vs 39,011 for full history, about 65% fewer.
  - The gain over no history is similar (for example GPT-5.1 low: +4.2 diff vs +1.8 full; o3-mini: +6.4 vs +3.6).
  - It is worse than full history for gemini-2.5-flash with budget 128 (+4.8 vs +10.9).

**Other 2025-2026 work found (snippets only, not fetched)**
- **A11y-Compressor (arXiv 2605.00551):** reformats the linearized AX tree; reports higher success and fewer input tokens for local MLLM GUI agents. — [arXiv 2605.00551](https://arxiv.org/pdf/2605.00551)
- **Signal-Driven Observation (arXiv 2606.06708):** treats over-ingestion of observations as a failure mode for long-horizon tasks; cites LineRetriever and ACON as other compressors. — [arXiv 2606.06708](https://arxiv.org/pdf/2606.06708)
- **"Are Online Skill and Memory Modules Always Worth Their Tokens?" (arXiv 2606.15017):** a budget-constrained web-agent study. — [arXiv 2606.15017](https://arxiv.org/pdf/2606.15017)
- **ScribeAgent (arXiv 2411.15004):** fine-tunes on production workflow data with pruned HTML. — [arXiv 2411.15004](https://arxiv.org/pdf/2411.15004)

### Inferences
- An LLM or small-model retriever that is recall-tuned and runs in front of the main model is the most reliable compressor:
  - About 50% pruning for at most about 4 pp loss (FocusAgent).
  - 25-50x candidate reduction with *higher* grounding accuracy (Prune4Web).
  - Naive truncation and BM25/embedding chunking lose about 11-13 pp.
- Keep the hierarchy and interactive elements intact. Pruning attributes and text is safe; flattening structure is not (D2Snap's k=0.9 result).
- Compression helps weak or small models most. Frontier reasoning models can use richer HTML. A sensible design is adaptive: a compact AX tree by default, with full HTML or a subtree fetched on demand for filter, sort, or dashboard work or after a failed click.
- Diff-based history is close to a free lunch: about 65% fewer history tokens with equal or better success for most models.

### Gaps
- Exact MindAct ranker details (DeBERTa, top-50, recall@50) were not confirmed from a fetched primary source.
- No fetched token numbers for Agent-E's three modes, AutoWebGLM's simplification ratio, or LCoW's compression ratio.
- Steward (an LLM web automation system with caching) was not researched within budget; no citable numbers.
- No head-to-head benchmark across Prune4Web, FocusAgent, D2Snap, and AgentOccam on the same tasks exists in the sources found.

## Q2. How production tools serialize pages, and typical tokens per step

### Takeaway
Production tools converge on an accessibility-tree-like text listing where each interactive or exposed node gets a short ID:
- browser-use: `[index]`
- Playwright MCP: `ref=e12`
- Agent-E: `mmid`
- Stagehand: a hybrid AX-plus-DOM snapshot

Every one of these IDs goes stale when the page changes. Reported per-step costs range from about 1-4k tokens for viewport-filtered interactive lists to 8-22k (sometimes far more) for full Playwright MCP snapshots of real pages. Repeat runs get much cheaper through caching or replaying selectors.

### Cited Findings

**Playwright MCP** — [playwright.dev/mcp/snapshots](https://playwright.dev/mcp/snapshots)
- Format: an indented accessibility tree, one node per line, as role + name + `[ref=eN]`. Elements in iframes get refs like `f2e7`.
- Refs are given to every exposed node, not only interactive ones. They are unique within a snapshot and valid until the page changes; a stale ref errors with "Try capturing new snapshot".
- Most action tools return a fresh snapshot after each action.
- Size controls:
  - `--snapshot-mode=none` turns off snapshots attached to responses.
  - `browser_snapshot` accepts `target` (subtree only), `depth` (cap tree depth), `boxes` (bounding boxes), and `filename` (write to file instead of the response).
  - `browser_find` with text or regex returns only matching nodes plus context.
- Measured sizes (community, secondary):
  - 8,331-22,279 tokens per full snapshot on real pages. — [dev.to measurement](https://dev.to/nitai_aharoni_1006318cb51/what-a-browser-mcp-snapshot-actually-costs-i-measured-it-46if)
  - 16,044 tokens for a Wikipedia AX tree, with 51-79% savings from leaner formatting. — [dev.to formatting](https://dev.to/kuroko1t/how-accessibility-tree-formatting-affects-token-cost-in-browser-mcps-n2a)
  - "114K tokens" is widely quoted. It appears to be per *task*, though Provar calls it per-page on Salesforce. — [Provar](https://provar.com/blog/thought-leadership/the-114k-token-problem-why-playwright-mcp-burns-your-ai-coding-agents-control-on-salesforce/), [testdino](https://testdino.com/blog/playwright-mcp-token-cost)
  - These sources conflict, and the same tester says newer releases return as little as 79 tokens on page load.

**browser-use**
- Interactive elements get numeric indices. Indices are assigned only to elements that are both visible and interactive, and they are valid only for the DOM extraction they came from. — [tessl browser-use DOM docs](https://tessl.io/registry/tessl/pypi-browser-use/0.7.0/files/docs/dom-processing.md)
- The data model includes paint order and stacking contexts and a bbox-filter field, which point to occlusion filtering. — [browser-use views.py mirror](https://glama.ai/mcp/servers/@dsouza-anush/browser-use-heroku/blob/430d35aa1e00a656b3bcf1f2292d05e41a40f657/browser_use/dom/views.py)
- Third-party descriptions of its filtering: viewport intersection with a buffer, CSS display/visibility/opacity checks, and zero-size checks. — [RoxyBrowser token guide](https://glama.ai/mcp/servers/@willhamlam/roxybrowser-playwright-mcp/blob/e30ce3697b3e5665a99f37997a7567d18523024d/TOKEN_OPTIMIZATION_GUIDE.md)
- A browser-use-style grounded snapshot measured 1,461 tokens as text only and 3,754 tokens with the screenshot. — [D2Snap](https://arxiv.org/html/2508.04412v2)

**Stagehand (Browserbase)**
- The hybrid snapshot combines AX-tree semantics with interactive DOM elements, pierces shadow DOM, and merges all iframes' AX trees by default. — [Stagehand docs mirror](https://www.mintlify.com/browserbase/stagehand/concepts/how-stagehand-works), [docs v4 act](https://docs.stagehand.dev/v4/basics/act)
- `observe()` results can be saved and replayed through `act()` without further LLM calls. — [observe docs](https://www.mintlify.com/browserbase/stagehand/methods/observe)
- Server-side cache: — [Browserbase blog](https://browserbase.com/blog/stagehand-caching)
  - The key is a sha256 of method + normalized URL + DOM hash + project + method fields.
  - Variables (such as `%email%`) let one entry serve many values.
  - The cached selector is reused only if the page fingerprint matches above a safety threshold; drift causes a miss and a fresh run.
  - Entries last 48 hours, and secrets are not cached.
  - Speedup is up to about 80% on the second run.
- Scoping a call with a locator limits the snapshot and the cache key to that container. With `selfHeal`, a stale selector is re-inferred and retried once. — [docs v3 caching](https://docs.stagehand.dev/v3/best-practices/caching), [docs v4 act](https://docs.stagehand.dev/v4/basics/act)
- One third-party post reports that a page with 300+ interactive elements can serialize to 30-50k tokens without relevance filtering. — [dev.to](https://dev.to/name_ara_1bda5ded839304/cutting-llm-tokens-10x-for-ai-browser-automation-1195) (secondary, unverified)

**Agent-E:** `mmid` IDs plus three DOM-distillation modes (see Q1). — [arXiv 2407.13032](https://arxiv.org/abs/2407.13032v1)

**Diff mode in tooling:** the eoka-agent Rust library sends only newly added elements on later steps. — [docs.rs eoka-agent](https://docs.rs/eoka-agent/0.1.0/src/eoka_agent/lib.rs.html)

### Inferences
- The common serialization pattern is `[id] role "name" key-attrs`, keeping only visible, interactive elements in or near the viewport and attaching nearby text to the nearest interactive element (Prune4Web and browser-use do this).
- Short IDs (`e12`, `[42]`) are far cheaper than CSS or XPath selectors. The tool maps the ID to a real selector on the client side.
- Full AX-tree dumps after every action (Playwright MCP default) are the main source of token bloat. Scoped snapshots, `find`, and snapshot-off modes are the production fixes.

### Gaps
- No official per-step token figures from browser-use, Skyvern, or Stagehand docs were found. Skyvern was not researched within budget.
- The exact Stagehand fingerprint threshold and the exact contents of the DOM hash were not documented.

## Q3. Techniques, and quantified tokens-vs-success tradeoffs

### Takeaway
The best-supported techniques are:
- task-aware relevance pruning by a cheap model or program;
- interactive-plus-visible filtering with short IDs;
- keeping hierarchy and Markdown-ifying content;
- diff-only history;
- deterministic selector caching and replay.

Hard token caps or naive truncation sharply hurt success.

### Cited Findings
- **Relevance pruning with a small model:**
  - FocusAgent: −50-59% tokens for −1.5 to −4.7 pp success. — [FocusAgent](https://arxiv.org/html/2510.03204v1)
  - Prune4Web: 25-50x fewer candidates and +41 pp grounding accuracy (46.8 → 88.3) with a fine-tuned 0.5B-3B model. — [Prune4Web](https://arxiv.org/html/2511.21398v1)
- **Program-based scoring vs LLM top-N selection:** the program wins (GPT-4o grounding 80.65% vs 70.84%), and the scoring runs outside the LLM at zero token cost. — [Prune4Web](https://arxiv.org/html/2511.21398v1)
- **Naive truncation:** a 5k-token cap costs −11.2 pp on WorkArena with GPT-4.1. — [FocusAgent](https://arxiv.org/html/2510.03204v1)
- **Raw DOM cut at 8k tokens:** 38% vs 67-73% for downsampled DOM. — [D2Snap](https://arxiv.org/html/2508.04412v2)
- **Hard budgets on structural downsampling:** D2Snap adaptive success is 70% at a 32k budget, 42% at 8k, and 29% at 4k. — [D2Snap](https://arxiv.org/html/2508.04412v2)
- **Attribute whitelisting and text ranking:** D2Snap prunes attributes by semantic score and text by TextRank. Prune4Web ranks visible text first, then aria-label and placeholder, then class and id. — [D2Snap](https://arxiv.org/html/2508.04412v2), [Prune4Web](https://arxiv.org/html/2511.21398v1)
- **Observation and action-space simplification:** +26.6 pp on WebArena (AgentOccam). — [arXiv 2410.13825](https://arxiv.org/html/2410.13825v2)
- **Learned rewriting:** +15.6 / +23.7 pp on WorkArena (LCoW). — [arXiv 2503.10689](https://arxiv.org/abs/2503.10689v2)
- **Diff-only history:** −65% history tokens with similar gains. — [2604.01535](https://arxiv.org/html/2604.01535)
- **Visibility, viewport, and occlusion filtering:** browser-use (paint order, bbox, CSS visibility); Playwright `boxes` option. — [views.py](https://glama.ai/mcp/servers/@dsouza-anush/browser-use-heroku/blob/430d35aa1e00a656b3bcf1f2292d05e41a40f657/browser_use/dom/views.py), [Playwright](https://playwright.dev/mcp/snapshots)
- **Selector caching and deterministic replay:** Stagehand reports up to about 80% speedup on repeat runs, with zero LLM calls on a cache hit. — [Browserbase](https://browserbase.com/blog/stagehand-caching)
- **The counterpoint (more detail can help):**
  - Full HTML (8.4x the tokens) gives +14.6 to +17.5 pp for frontier models, but −5 to −19 pp for smaller or open models. — [2604.01535](https://arxiv.org/html/2604.01535)
  - Screenshots added to the AX tree give only +1 to +7 pp. — [2604.01535](https://arxiv.org/html/2604.01535)
  - A grounded image added to text gave only +2 pp (63 → 65%). — [D2Snap](https://arxiv.org/html/2508.04412v2)
- **Security side benefit:** pruning cuts popup prompt-injection attack success from 90% to 1%. — [FocusAgent](https://arxiv.org/html/2510.03204v1)

### Inferences
- A cost-efficient stack:
  1. A rule-based interactive-and-visible extraction with short IDs.
  2. A cheap relevance pre-ranker (lexical program or small model) that is recall-tuned (top-20, recall above 95%).
  3. A compact hierarchical text tree for the main LLM.
  4. Diff-only updates between steps.
  5. Cache selectors for repeat flows and replay them deterministically, using a page fingerprint check to fall back to the LLM.
  6. Escalate to the full subtree or HTML only when an action fails or the task category needs it.
- Screenshots add small accuracy gains per token compared with good text; text-first with optional vision is supported.

### Gaps
- No published study cleanly measures viewport-only vs full-page extraction in tokens and success.
- "Page state caching" across sessions (beyond Stagehand's action cache) has no academic numbers in the sources found.
- No Skyvern or Steward figures were collected.
