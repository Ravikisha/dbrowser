# Evaluation Methodology and Open Research Gaps for Token-Efficient Hybrid (DOM + Vision) Web Agents

Research date: 2026-12-09. Items marked [verify] come from the researcher's background knowledge of well-known papers. The URL is the canonical paper, but this session did not re-fetch it. Leaderboard numbers change quickly, so re-check them before submission.

## Q1. Benchmarks: live vs sandboxed, reproducibility, cost, and current SOTA (including Gemini computer use)

### Takeaway
A credible 2026 efficiency paper needs at least one **sandboxed, reproducible** benchmark and one **live-web** benchmark. For the sandboxed side, use WebArena (or WebArena-Verified), WorkArena, or WebChoreArena via BrowserGym. For the live side, use Online-Mind2Web, preferred over WebVoyager. Sandboxed WebArena SOTA is about 71–72%, and OSWorld-Verified has passed the human baseline (top entries about 85–90% vs about 72% for humans). Tedious, memory-heavy tasks (WebChoreArena) and live-web tasks (Online-Mind2Web) still have headroom. Gemini 2.5 Computer Use leads published Online-Mind2Web numbers in a Google/Browserbase harness, but those numbers come from the vendor.

### Cited Findings
**Sandboxed / reproducible**
- WebArena: 812 tasks; human success 78.24%, versus 14.41% for the original GPT-4 baseline — [Emergent Mind summary](https://www.emergentmind.com/topics/webarena-benchmark); original paper [arXiv 2307.13854](https://arxiv.org/abs/2307.13854) [verify task count]
- WebArena SOTA: OpAgent (CodeFuse AI) reports 71.6%, a new SOTA, using a multi-agent pipeline with online RL. It was reportedly #1 in Jan 2026 — [OpAgent arXiv 2602.13559](https://arxiv.org/html/2602.13559). The Steel.dev leaderboard lists entries at 71.2% and 68.0% — [Steel leaderboard](https://leaderboard.steel.dev/leaderboards/webarena). The community Google Sheet leaderboard lists Claude Code + GBOX MCP at 68 (10/2025) and OpenAI Operator at 58.1 (01/2025) — [WebArena leaderboard sheet](https://docs.google.com/spreadsheets/d/1M801lEpBbKSNwP-vDBkC_pF7LdyGU1f_ufZb_NWNBZQ). The sources disagree on the current #1. A WebArena-Verified variant also exists — [llm-stats WebArena-Verified](https://llm-stats.com/benchmarks/webarena-verified)
- WebChoreArena: 532 tasks built on the WebArena environments. These are tedious tasks needing massive memory, calculation, and long-term memory. Reported scores (Table E): GPT-4o 3.4, Gemini 2.5 Pro 36.8, GPT-5 48.3. A scratchpad ablation takes Gemini 2.5 Pro from 35.5 to 38.5 — [WebChoreArena arXiv 2506.01952](https://arxiv.org/pdf/2506.01952); [project site](https://webchorearena.github.io)
- REAL: deterministic replicas of 11 real websites. Frontier models reach at most 41% — [REAL arXiv 2504.11543](https://arxiv.org/pdf/2504.11543v1). A secondary source gives Claude 3.7 Sonnet 41.07% and Gemini 2.5 Pro 38.39% — [alphaXiv overview](https://alphaxiv.org/overview/2504.11543v2) (secondary; not confirmed in primary text)
- WorkArena (ServiceNow enterprise tasks): in the BrowserGym ecosystem paper, Claude-3.5-Sonnet scores 39.1% on WorkArena L2 vs 8.5% for GPT-4o. The paper's Table 2 / Appendix F report total USD cost and average steps per episode — [BrowserGym ecosystem arXiv 2412.05467](https://arxiv.org/abs/2412.05467v4); [WorkArena arXiv 2403.07718](https://arxiv.org/html/2403.07718v5)
- BrowserGym and AgentLab: BrowserGym is a unified gym interface covering MiniWoB, WebArena, VisualWebArena, WorkArena, AssistantBench, WebLINX and others. AgentLab provides large-scale parallel experiment tooling and a leaderboard — [BrowserGym GitHub](https://github.com/ServiceNow/BrowserGym); [AgentLab GitHub](https://github.com/ServiceNow/AgentLab)
- VisualWebArena: 910 visually grounded tasks on Classifieds, Shopping and Reddit. This is the natural benchmark for proving that the vision channel is needed — [arXiv 2401.13649](https://arxiv.org/abs/2401.13649) [verify]
- OSWorld-Verified (desktop, not web-only): top entries range from 85% to 90.2% (e.g., Intelligence-Indeed Agent 90.2% per Yutori, Aug 2026; BenchLM lists Qwen3.8 Max 86.1% as of Oct 29, 2026). The human baseline is about 72.36%. Leaderboards disagree because entry rules and step limits differ — [Yutori OSWorld-Verified](https://yutori.com/leaderboards/osworld-verified.md); [BenchLM](https://www.benchlm.ai/benchmarks/osworld-verified); [xlang OSWorld-Verified blog](https://xlang.ai/blog/osworld-verified)
- OSWorld by model (The Decoder, June 25, 2026): Claude Opus 4.8 83.4, GPT-5.5 78.7, Gemini 3.5 Flash 78.4, Claude Sonnet 4.6 78.4, Gemini 3.1 Pro 76.2, GPT-5.4 mini 72.1, Gemini 3 Flash 65.1 — [The Decoder](https://the-decoder.com/google-bakes-computer-control-directly-into-gemini-3-5-flash-letting-the-model-see-and-operate-your-screen/)

**Live web**
- Online-Mind2Web: 300 tasks across 136 live websites. It ships with WebJudge, an LLM-as-judge. The authors argue that progress claimed on WebVoyager (about 90%) is overstated, since frontier agents scored roughly 30–61% under human evaluation. Tasks must start from the specified site, not Google Search, and stale tasks are replaced periodically — [arXiv 2504.01382](https://arxiv.org/abs/2504.01382); [GitHub](https://github.com/OSU-NLP-Group/Online-Mind2Web); [HAL Online-Mind2Web board](https://hal.cs.princeton.edu/online_mind2web)
- WebVoyager: 643 tasks on 15 live sites [verify] — [arXiv 2401.13919](https://arxiv.org/abs/2401.13919). It is considered near-saturated and inflated, per the Online-Mind2Web authors above.
- Gemini 2.5 Computer Use (Oct 2025; `gemini-2.5-computer-use-preview-10-2025`): reported scores are 65.7% on Online-Mind2Web, vs 61.0% for Claude Sonnet 4 and 44.3% for the OpenAI agent, and 79.9% on WebVoyager, all from Browserbase's harness. Google's chart claims the lowest latency at about 225 s and 70%+ accuracy — [Google blog](https://blog.google/technology/google-deepmind/gemini-computer-use-model/); [model docs](https://ai.google.dev/gemini-api/docs/models/gemini-2.5-computer-use-preview-10-2025). One outlet cites 88.9% on WebVoyager, which conflicts with the 79.9% figure.
- Browserbase harness details: Stagehand, 50-step cap for Online-Mind2Web, 75-step cap for WebVoyager, more than 200 runs, about 4,000 browser hours, and 3,772 human-verified evaluations released with traces. Caveats: live sites drift (e.g., a Booking.com task with 2023 dates), task pruning makes subsets incomparable, Browserbase partnered with Google DeepMind on this work, and the text gives no numbers behind the speed and cost claims — [Browserbase blog](https://www.browserbase.com/blog/evaluating-browser-agents)
- Gemini 3 Pro has built-in computer use, with no separate model needed. ScreenSpot-Pro scores: Gemini 3 Pro 72.7%, Claude Sonnet 4.5 36.2%, Gemini 2.5 Pro 11.4% — [Gemini 3 Pro vision blog](https://blog.google/technology/developers/gemini-3-pro-vision/); [Gemini API computer-use docs](https://ai.google.dev/gemini-api/docs/computer-use.md.txt)
- AssistantBench on HAL: the top entry is a Browser-Use agent with Claude Sonnet 4.5 at 62.2% accuracy and $68.33 total cost — [HAL](https://hal.cs.princeton.edu/)

### Inferences
- Recommended core suite for a low-token hybrid agent:
  1. WebArena or WebArena-Verified (text-friendly, reproducible)
  2. VisualWebArena (where the vision channel is required, the key test for a modality router)
  3. WorkArena L1/L2 (enterprise pages with huge DOMs, where compression matters most)
  4. Online-Mind2Web (live; compare to Gemini CU's 65.7%)
  5. Optionally WebChoreArena (long-horizon memory, which stresses history compression)
  
  All except Online-Mind2Web run under BrowserGym/AgentLab, which logs tokens and cost.
- WebVoyager should appear only as a secondary, comparability benchmark, because it is inflated and drifts.
- Gemini Computer Use is the natural "pure-vision, vendor-optimized" baseline. A hybrid agent that matches its Online-Mind2Web success at a fraction of the image tokens would be a clean headline.
- Cost to run: Browserbase's figures (about 4,000 browser hours for a multi-model study) and HAL's figures (about $40k for 21,730 rollouts) suggest a single-model full suite costs on the order of hundreds to low thousands of USD in API fees. This is an extrapolation, not a measured number.

### Gaps
- No verified Gemini 3 / 3.5 numbers on Online-Mind2Web, WebVoyager or WebArena were found. Only OSWorld and ScreenSpot-Pro numbers were found.
- The exact current #1 on WebArena as of Dec 2026 could not be confirmed, since leaderboards conflict.
- BrowseComp (OpenAI, 1,266 hard browsing questions [verify], [arXiv 2504.12516](https://arxiv.org/abs/2504.12516)) was not researched in depth. It tests search and research more than UI interaction, so it is less relevant to a DOM+vision efficiency paper.
- Per-task dollar costs from BrowserGym Appendix F were not extracted.

## Q2. Efficiency metrics and papers that study cost-efficiency of web agents

### Takeaway
Reviewers increasingly expect accuracy–cost Pareto plots rather than single-number success rates. This line runs from "AI Agents That Matter" (TMLR 2025) to HAL (ICLR 2026). GUI-agent papers still mostly report local savings (tokens, steps) without full accounting of parser, retriever or verifier overhead. Reporting that accounting honestly is itself a contribution.

### Cited Findings
- "AI Agents That Matter" (Kapoor, Stroebl, Siegel, Nadgir, Narayanan; arXiv Jul 2024; TMLR 2025):
  - argues for joint accuracy–cost evaluation on a 2D Pareto frontier
  - shows simple retry baselines match LATS and Reflexion on HumanEval at far lower cost
  - warns that accuracy-only leaderboards encourage extremely costly agents
  
  — [arXiv 2407.01502](https://arxiv.org/abs/2407.01502v1); [site](https://agents.cs.princeton.edu/)
- HAL (Holistic Agent Leaderboard, Princeton; ICLR 2026):
  - 21,730 rollouts across 9 models and 9 benchmarks (coding, web navigation, science, customer service), about $40k total
  - reports cost alongside accuracy
  - finds that higher reasoning effort reduced accuracy in the majority of runs
  - has since paused leaderboard updates to focus on reliability
  
  — [arXiv 2510.11977](https://arxiv.org/abs/2510.11977); [HAL site](https://hal.cs.princeton.edu/)
- Follow-up study using HAL data (arXiv 2611.21515): reported costs differ from standardized token-based estimates by up to 11.7×, and 27 of 35 steps along accuracy–cost Pareto frontiers are statistically unresolved across seven benchmarks. Implication: report confidence intervals on the Pareto frontier and standardize cost from tokens × list price — [arXiv 2611.21515](https://arxiv.org/pdf/2611.21515)
- "Efficient GUI Agents" survey (arXiv 2609.02309) recommends metrics in five groups:
  - latency: TTFT, TPOT, per-step and end-to-end
  - observation: perception calls, DOM/AxTree length, image crops
  - memory: history length, KV-cache size
  - action: step count, redundant steps, verifier calls (the survey notes these are rarely reported)
  - serving: GPU-hours, success-normalized cost
  
  It notes that benchmarks mostly stop at success rate, which makes cross-paper efficiency comparison hard — [arXiv 2609.02309](https://arxiv.org/html/2609.02309)
- Concrete efficiency numbers cited in that survey (self-reported, not comparable across settings):

  | Method | Reported efficiency result |
  |---|---|
  | Agent-E | raw DOM up to about 800k tokens; tasks take 150–220 s and about 25 LLM calls |
  | ActionEngine | cost $0.71 → $0.06; latency 237.5 s → 118.3 s; input tokens 62.3k → 8.1k; LLM calls 10.2 → 1.8 |
  | LineRetriever | observations cut 61–73% |
  | Aguvis | per-step input about 4–6k → 1,196 tokens |
  | OSWorld-Human | agents take 2.7–4.3× more steps than humans; reflection is 76–96% of latency |
  | RegionFocus | adds 66.8% trajectory overhead |
  
  — [arXiv 2609.02309](https://arxiv.org/html/2609.02309)
- FocusAgent: a lightweight LLM retriever reduces AxTree size by more than 50% on WorkArena and WebArena, often more than 80%, and also lowers prompt-injection success. The AxTree is about 10× smaller than the DOM but often exceeds tens of thousands of tokens — [arXiv 2510.03204](https://arxiv.org/abs/2510.03204)
- A raw a11y tree often runs 20k–80k tokens per step — [arXiv 2606.06708](https://arxiv.org/html/2606.06708v1)
- Browserbase/Google report latency per task (about 225 s for Gemini 2.5 CU, per a chart) as a first-class metric next to accuracy — [Google blog](https://blog.google/technology/google-deepmind/gemini-computer-use-model/)

### Inferences
- Minimum metric set for the paper:
  - success rate (with 95% CIs over seeds or tasks)
  - input and output tokens per task, with image tokens reported separately from text tokens
  - USD per task at list price, computed from tokens and not provider-reported
  - wall-clock latency per task and per step
  - steps per task
  - LLM calls per task
  - success per dollar and success per 1M tokens
  - Pareto plot with bootstrapped CIs
- Include all auxiliary calls (router, retriever, verifier, OCR/parser) in the totals, to answer the survey's "honest accounting" critique.

### Gaps
- No standard benchmark-level token or latency leaderboard exists for WebArena or VisualWebArena. HAL covers AssistantBench and Online-Mind2Web but has paused updates.
- No agreed accounting for prompt-cache discounts (cached input tokens), which matter greatly for repeated system prompts.

## Q3. Known open problems

### Takeaway
The live research questions are:
- how much to compress (the answer depends on model capability)
- when to invoke vision (no learned "when to screenshot" policy has been found as a main contribution)
- how to represent history cheaply (diffs)
- how to make caches and plans generalize
- how to honestly evaluate multi-agent and parallel overhead

### Cited Findings
- **Compression–accuracy trade-off is model-dependent.** "Read More, Think More" (Enomoto et al., Apr 2026) finds:
  - compact AxTrees suit weaker models
  - detailed HTML suits stronger models, and its advantage grows with thinking budget; the paper reports gains of up to about 17.5 pp over compact AxTree (from a search snippet)
  - observation history helps
  - diff-based history is a token-efficient alternative
  
  — [arXiv 2604.01535](https://arxiv.org/abs/2604.01535)
- **Adaptive modality is under-explored.**
  - Probe to Act (P2A, EMNLP Findings 2026) performs DOM–pixel alignment on demand inside the decision loop, deciding what, when and in which direction to align. It is the closest prior work to an adaptive router — [arXiv 2609.33646](https://arxiv.org/pdf/2609.33646)
  - "Building Browser Agents" uses the AxTree as primary context and calls a screenshot tool only when elements are not exposed or need visual understanding. This is a heuristic, not a learned policy — [arXiv 2511.19477](https://arxiv.org/pdf/2511.19477)
  - RunAgent SuperBrowser tiers vision by page type and escalates to a larger fallback vision model — [arXiv 2606.09399](https://arxiv.org/pdf/2606.09399)
  - Hybrid perception widens the attack surface, since there are multiple perception channels — [Mind the Web arXiv 2506.07153](https://arxiv.org/pdf/2506.07153)
- **Region-focused vision has overhead.** RegionFocus adds a 66.8% trajectory overhead and a 19.74% step increase, so naive coarse-to-fine cropping can cost more than it saves — [survey arXiv 2609.02309](https://arxiv.org/html/2609.02309)
- **DOM downsampling.** "Beyond Pixels" reduces the DOM to about 10³ tokens — [arXiv 2508.04412](https://arxiv.org/html/2508.04412v2)
- **Caching generalization.**
  - Agentic Plan Caching (task-level plan templates) reports 50.31% cost and 27.28% latency reduction at 96.61% of optimal accuracy across five workloads — [arXiv 2506.14852](https://arxiv.org/html/2506.14852v2)
  - TwinHash finds that reuse potential depends on the agent framework more than on the task, and that single-trajectory policies have near-zero LLM response repetition — [arXiv 2611.09254](https://arxiv.org/pdf/2611.09254)
  - Editing or reducing trajectories breaks prefix (KV/prompt) caching for all subsequent tokens — [arXiv 2509.23586](https://arxiv.org/pdf/2509.23586); [arXiv 2610.35496](https://arxiv.org/pdf/2610.35496)
- **Evaluation fragility.**
  - LLM-as-judge methods agreed poorly with humans, which motivated WebJudge — [Online-Mind2Web](https://arxiv.org/abs/2504.01382)
  - Live-site drift and task pruning hurt comparability — [Browserbase](https://www.browserbase.com/blog/evaluating-browser-agents)
  - Pareto steps are often statistically unresolved — [arXiv 2611.21515](https://arxiv.org/pdf/2611.21515)
- **Parallel and multi-agent evaluation.** The survey says there is no shared framework for pricing multi-agent orchestration or verifier overhead — [arXiv 2609.02309](https://arxiv.org/html/2609.02309). Browserbase compressed about 18 browser hours into 20 minutes via parallelism, but did not report how wall-clock vs total compute trade off — [Browserbase](https://www.browserbase.com/blog/evaluating-browser-agents)

### Inferences
- There is tension between observation diffs (which change the prompt each step) and prompt caching (which wants stable prefixes). A design that appends diffs while keeping the prefix stable is a concrete, under-studied systems problem.
- Because the best observation granularity depends on model strength (Read More, Think More), any compression method should be evaluated on at least two model tiers, for example Gemini Flash vs Pro.

### Gaps
- No paper was found whose main contribution is a learned or calibrated policy for when to take a screenshot, evaluated on a Pareto frontier.
- No standard metric was found for parallel-agent efficiency (e.g., wall-clock speedup vs total-token cost).

## Q4. Candidate novel contributions, ablation design and baselines

### Takeaway
The strongest framing is: **"Most steps don't need pixels: a calibrated modality router plus diff-based, cache-stable observations gives Pareto-dominant web agents."** Evaluate it on WebArena-Verified, VisualWebArena, WorkArena and Online-Mind2Web against Gemini Computer Use (pure vision), an AxTree-only agent, and an always-hybrid agent.

### Cited Findings (supporting each angle)
- Pure-vision vendor baseline exists with published live-web numbers: Gemini 2.5 CU, 65.7% on Online-Mind2Web — [Google blog](https://blog.google/technology/google-deepmind/gemini-computer-use-model/)
- Text-side compression baselines: FocusAgent [arXiv 2510.03204](https://arxiv.org/abs/2510.03204); LineRetriever / Beyond Pixels [arXiv 2508.04412](https://arxiv.org/html/2508.04412v2)
- On-demand alignment baseline: P2A — [arXiv 2609.33646](https://arxiv.org/pdf/2609.33646)
- Caching baseline: Agentic Plan Caching — [arXiv 2506.14852](https://arxiv.org/html/2506.14852v2)
- Action-abstraction baseline: ActionEngine ($0.71 → $0.06 per task) — [survey](https://arxiv.org/html/2609.02309)
- Standard harness: BrowserGym/AgentLab, which provides GenericAgent baselines and observation-type flags (AxTree, HTML, screenshot, set-of-marks) — [BrowserGym](https://github.com/ServiceNow/BrowserGym)

### Inferences (proposed contributions; these are the researcher's suggestions, not sourced facts)
1. **Calibrated adaptive modality router.**
   - The default observation is a compressed AxTree. Vision is escalated only when a cheap uncertainty signal fires, such as low action-logprob margin, unlabeled or canvas/iframe targets, an action that fails to change the DOM, or the task mentioning visual attributes.
   - Report the fraction of steps that used images and the router's precision and recall against an oracle, i.e., when vision would have changed the action.
   - Novelty: P2A is the closest prior work, but its alignment is decided by the agent in the loop rather than by a cheap pre-LLM router, and it has no Pareto reporting.
2. **Coarse-to-fine visual grounding.**
   - Use a low-res thumbnail first, then crop only around the candidate DOM nodes' bounding boxes, with the DOM bounding boxes acting as free region proposals.
   - This directly addresses RegionFocus-style overhead (66.8%) by using DOM geometry instead of extra model calls.
3. **Cache-stable diff observations.**
   - Keep the system prompt, task and initial snapshot as a fixed prefix, and append only DOM/AxTree diffs per step.
   - Measure the effective cost with provider prompt-cache discounts.
   - This resolves the diff-vs-prefix-cache tension (arXiv 2509.23586 / 2610.35496) and extends Read More, Think More's diff-history finding.
4. **Generalizing trajectory and plan cache with verified replay.**
   - Cache parameterized action programs keyed by (site, intent template), and replay them deterministically with DOM-selector checks, falling back to the LLM on mismatch.
   - Evaluate on held-out task instances from the same template (WebArena tasks are template-generated) vs unseen templates, to measure generalization honestly.
   - TwinHash suggests naive response caching gives near-zero hits for single-trajectory agents, so the contribution is template-level abstraction.
5. **Honest efficiency accounting and parallel-agent protocol.**
   - Release a BrowserGym/AgentLab wrapper that logs text vs image tokens, cached vs uncached tokens, auxiliary-model calls, wall-clock and USD.
   - Report bootstrapped Pareto frontiers (answering arXiv 2611.21515) and, for parallel agents, both wall-clock speedup and total-token multiplier.

**Ablation design (factorial on the BrowserGym suite + Online-Mind2Web, at least 3 seeds, 2 model tiers, e.g., Gemini Flash vs Pro):**

| Factor | Levels |
|---|---|
| A. Observation | AxTree-full / AxTree-compressed (FocusAgent-style) / HTML-pruned |
| B. Vision policy | never / always (screenshot + SoM) / heuristic router / learned router / oracle router (upper bound) |
| C. Visual granularity | full screenshot / thumbnail / thumbnail + DOM-guided crop |
| D. History | none / full / summary / diff (cache-stable) |
| E. Cache | off / plan-cache / verified replay |

Outcomes for each configuration:
- success ± CI
- text tokens and image tokens per task
- cached-token share
- USD per task
- latency per step and per task
- steps
- % steps with vision

**Baselines:**
- Gemini 2.5 Computer Use, or Gemini 3.x built-in computer use (pure vision)
- BrowserGym GenericAgent with AxTree-only, and with AxTree + screenshot always
- FocusAgent
- Browser-Use (HAL AssistantBench top entry)
- Agent-E (DOM-distillation)
- P2A, if code is available
- a plan-caching baseline (APC)

**Headline result format:** a Pareto plot of success vs USD per task (and vs latency), with CIs. Claim Pareto dominance only where the CIs separate.

### Gaps
- Code availability for P2A, ActionEngine and Agentic Plan Caching was not verified.
- Gemini image-token pricing per screenshot resolution was not researched. It is needed to convert image tokens to USD, so check the Gemini API pricing docs.
