# Visual GUI Grounding and Screenshot/Image Token Compression for Vision-Language Web Agents

Note on verification: items marked [verified] were checked against the primary source (abstract, HTML paper or provider doc) during this session (Dec 2026). Items marked [abstract-level, not re-fetched] come from well-known paper abstracts and are cited to the canonical arXiv page, but their exact numbers were not re-opened in this session; the report writer should treat those as lower confidence.

## 1. Grounding approaches and papers, with numbers (SoM, SeeAct, SeeClick, OmniParser, UGround, OS-Atlas, Aria-UI, ShowUI, UI-TARS, GUI-Actor, Jedi, GTA1, zoom methods, 2025-2026 GUI token pruning)

### Takeaway
Grounding (turning "click the Save button" into a pixel/element) was the main bottleneck in 2024 (SeeAct: oracle grounding vs. best automatic grounding gap of roughly 20-25 points). By 2025-2026, specialist grounders plus test-time zoom raised ScreenSpot-Pro (high-res professional UIs, tiny targets) from about 19% (OS-Atlas-7B at release) to about 73% (UI-Venus-72B + ZoomClick). In parallel, a 2026 wave of GUI-specific visual token pruning (FocusUI, STP-GUI, AQuaUI, SpecGUI, historical-screenshot pruning) shows 50-70% of visual tokens can be dropped with small losses if pruning is GUI-aware (spatially contiguous / instruction-conditioned); generic natural-image pruners (FastV-style, HiPrune, PDrop, FlashVLM) degrade badly on web GUIs.

### Cited Findings

Prompting / two-stage approaches
- Set-of-Mark (SoM, Yang et al., Microsoft, 2023): overlay numeric/alphanumeric marks on segmented regions so GPT-4V can answer by mark ID instead of coordinates; this became the default "label interactive elements on the screenshot" trick used by web agents [abstract-level, not re-fetched] — [SoM, arXiv 2310.11441](https://arxiv.org/abs/2310.11441)
- SeeAct (Zheng et al., ICML 2024): GPT-4V can successfully complete about half (reported 51.1%) of live-website tasks if its textual plans are manually grounded; the best automatic grounding strategy still leaves a ~20-25% gap to oracle grounding; SoM-style image annotation underperformed textual-choice grounding on dense web pages [abstract-level, not re-fetched] — [SeeAct, arXiv 2401.01614](https://arxiv.org/abs/2401.01614)
- WebVoyager: screenshot + marked interactive elements (SoM-style) multimodal agent reached 59.1% task success vs 40.1% for the text-only (accessibility tree) setting and 30.8% for GPT-4 (All Tools); v1 preprint reported 55.7% vs 39.0% text-only [verified via search snippet of paper] — [WebVoyager, arXiv 2401.13919](https://arxiv.org/pdf/2401.13919)
- OSWorld (desktop): screenshot-only success with GPT-4V / Gemini-Pro-Vision was only 5.26%-5.80%; accessibility-tree setting 2.37%-12.24% across LLMs; "A11y tree and SoM's effectiveness varies by models" [verified via search snippet] — [OSWorld, arXiv 2404.07972](https://arxiv.org/pdf/2404.07972)

Grounding models
- SeeClick (Cheng et al., ACL 2024): first visual GUI grounding pretraining for agents; introduced the ScreenSpot benchmark (mobile/desktop/web, ~600 screenshots, ~1,200 instructions) [abstract-level, not re-fetched] — [SeeClick, arXiv 2401.10935](https://arxiv.org/abs/2401.10935)
- OmniParser v1 (Microsoft, 2024): screen parsing (icon detector + icon captioner) to produce structured element list + SoM boxes for GPT-4V; reported raising GPT-4V on ScreenSpot from ~16% to ~73% [abstract-level, not re-fetched] — [OmniParser, arXiv 2408.00203](https://arxiv.org/abs/2408.00203). OmniParser V2 (Feb 2025) reported GPT-4o + OmniParser V2 at 39.6% on ScreenSpot-Pro vs 0.8% for GPT-4o alone, and ~60% lower latency than v1 [not re-fetched; from Microsoft release] — [OmniParser GitHub](https://github.com/microsoft/OmniParser)
- UGround (Gou et al., ICLR 2025): "navigate the digital world as humans do"; 10M GUI elements over 1.3M screenshots; vision-only agents using UGround outperform agents that use additional text (HTML/a11y) input [abstract-level, not re-fetched] — [UGround, arXiv 2410.05243](https://arxiv.org/abs/2410.05243)
- OS-Atlas (2024): large cross-platform grounding corpus (13M+ elements); OS-Atlas-7B scored 18.9% on ScreenSpot-Pro (the best result at ScreenSpot-Pro release); ScreenSeekeR (search/zoom cascade) lifts OS-Atlas-7B from 18.9% to 48.1% without training [verified] — [ScreenSpot-Pro, arXiv 2504.07981](https://arxiv.org/html/2504.07981v1); [OS-Atlas, arXiv 2410.23218](https://arxiv.org/abs/2410.23218)
- ScreenSpot-Pro: high-resolution professional apps; higher resolution means smaller relative target size, where grounding models perform worse; "strategically reducing the search area enhances accuracy" [verified] — [ScreenSpot-Pro, arXiv 2504.07981](https://arxiv.org/pdf/2504.07981)
- Aria-UI (2024): MoE grounding model, vision-only (no a11y tree), with text-image interleaved action history [abstract-level, not re-fetched] — [Aria-UI, arXiv 2412.16256](https://arxiv.org/abs/2412.16256)
- ShowUI (Show Lab, CVPR 2025): 2B model; "UI-guided visual token selection" builds a UI connected graph of same-color patches and drops redundant patches, reducing ~33% of visual tokens and speeding training ~1.4x; 75.1% zero-shot on ScreenSpot [abstract-level, not re-fetched] — [ShowUI, arXiv 2411.17465](https://arxiv.org/abs/2411.17465)
- UI-TARS (ByteDance, Jan 2025): native end-to-end screenshot-only agent; UI-TARS-72B scored 38.1 on ScreenSpot-Pro [verified via GUI-Actor comparison] — [GUI-Actor, arXiv 2506.03143](https://export.arxiv.org/pdf/2506.03143); [UI-TARS, arXiv 2501.12326](https://arxiv.org/abs/2501.12326). UI-TARS-1.5 and UI-TARS-2 (arXiv 2509.02544) extended this with RL; exact UI-TARS-1.5-7B ScreenSpot-Pro numbers vary by evaluator (one paper implies ~38% when it says its 53.3% beats UI-TARS-1.5-7B "by over 15%") — conflicting reports, see Gaps — [GTA1/related search results](https://arxiv.org/html/2509.26539v1)
- GUI-Actor (Microsoft, NeurIPS 2025): coordinate-free grounding via an action-attention head over visual patches; GUI-Actor-7B scores 40.7 (Qwen2-VL backbone) and 44.6 (Qwen2.5-VL) on ScreenSpot-Pro, outperforming UI-TARS-72B (38.1) [verified] — [GUI-Actor, arXiv 2506.03143](https://export.arxiv.org/pdf/2506.03143)
- Jedi / OSWorld-G (2025): 4M synthetic grounding examples via UI decomposition; better grounding "improv[es] OSWorld performance from 23% to 51%" when Jedi is paired with general foundation models as planner [verified via search snippet] — [Jedi, arXiv 2505.13227](https://arxiv.org/html/2505.13227v2)
- GTA1 (Salesforce, 2025): RL-trained grounder + test-time scaling; GTA1-7B: 50.1% ScreenSpot-Pro, 92.4% ScreenSpot-V2, 67.7% OSWorld-G [verified] — [GTA1, arXiv 2507.05791](https://arxiv.org/html/2507.05791v3)
- V2P (2025): 50.5% ScreenSpot-Pro; UI-Venus-1.5: 69.6%; GUI-Owl-1.5 reports 80.3% with crop-based refinement (shows crop/zoom drives comparability issues) [search snippets, not individually fetched] — [V2P, arXiv 2508.13634](https://arxiv.org/html/2508.13634v1)

Zoom / region-of-interest (test-time, training-free)
- RegionFocus (ICCV 2025): dynamically zooms into relevant regions to cut background clutter; Qwen2.5-VL-72B reaches 61.6% on ScreenSpot-Pro; zoom triggered in 60.2% of cases (72B) and 33% (7B), via a VLM judge [verified] — [RegionFocus, arXiv 2505.00684](https://arxiv.org/html/2505.00684); [ICCV paper](https://openaccess.thecvf.com/content/ICCV2025/papers/Luo_Visual_Test-time_Scaling_for_GUI_Agent_Grounding_ICCV_2025_paper.pdf)
- ZoomClick ("Zoom in, Click out", Dec 2025): training-free; characterizes four zoom properties (pre-zoom, depth, shrink size, minimal crop size); UI-Venus-72B + ZoomClick = 73.1% on ScreenSpot-Pro; a 7B model with ZoomClick beats the original 72B by 2.2 pts; introduces GUIZoom-Bench [verified] — [ZoomClick, arXiv 2512.05941](https://arxiv.org/abs/2512.05941)
- DiMo-GUI (2025): modality-aware test-time scaling with iterative zoom for GUI grounding [title-level only] — [DiMo-GUI, arXiv 2507.00008](https://arxiv.org/pdf/2507.00008)

GUI-specific visual token pruning (2025-2026)
- FocusUI (Show Lab/NUS, Jan 2026): a 2K screenshot tokenizes to ~4,700 visual tokens; position-preserving visual token selection; FocusUI-7B beats GUI-Actor-7B by 3.7% on ScreenSpot-Pro; retaining only 30% of visual tokens costs just 3.2% accuracy; up to 1.44x faster inference and 17% lower peak GPU memory [verified, abstract] — [FocusUI, arXiv 2601.03928](https://arxiv.org/abs/2601.03928)
- STP-GUI (Oct 2026): Qwen3-VL encodes one 1920x1080 screenshot into ~2,040 visual tokens; multi-turn histories exceed 10K visual tokens/step; RL-trained ~2M-param window selector keeps contiguous WxW windows. Online-Mind2Web (Qwen3-VL-2B, baseline SR 0.373): STP-GUI 0.350 at 50% keep ratio (93.8% of full) and 0.290 at 21% (77.7%); attention-based pruning 0.280 / 0.220; FlashVLM 0.263 / 0.157; HiPrune 0.193 / 0.140; PDrop 0.143 at 41%. Qwen3-VL-4B: 95.0% of full at 50% keep. Latency 714 -> 495 ms (~31%), FLOPs -57% at ~21% keep [verified] — [STP-GUI, arXiv 2610.20390](https://arxiv.org/html/2610.20390)
- STP-GUI on AitW (baseline 0.782 General / 0.525 Web Shopping): STP-GUI 50% keep 0.741 / 0.492, while generic pruners collapse (Attention 50%: 0.338 / 0.338; FlashVLM 50%: 0.176 / 0.081) [verified] — [STP-GUI](https://arxiv.org/html/2610.20390)
- Historical-screenshot pruning study (Mar 2026): GUI agents' decisions rely mainly on the current screenshot; token budget should be split between foreground and background regions; existing agents keep full histories with equal weight [verified via search abstract] — [arXiv 2603.26041](https://arxiv.org/html/2603.26041v1)
- SpecGUI (Nov 2026): combines speculative decoding with visual token pruning; acceptance length is more robust to pruning historical screenshots than the current one; drafter-guided pruning of history tokens [search abstract only] — [SpecGUI, arXiv 2611.36290](https://arxiv.org/abs/2611.36290)
- AQuaUI (May 2026): training-free adaptive quadtree over each screenshot; one merged token per leaf (large uniform regions collapse to few tokens) [search abstract only; numbers not extracted] — [AQuaUI, arXiv 2605.19260](https://arxiv.org/pdf/2605.19260)
- TRACE (Sep 2026): session-level visual token admission/caching; once pruned, visual evidence can't be recovered without re-encoding [search abstract only] — [TRACE, arXiv 2609.10297](https://arxiv.org/pdf/2609.10297)
- "Less is More" / SimpAgent (2025): context-aware simplification for GUI agents (element pruning + history compression) [title-level] — [arXiv 2507.03730](https://arxiv.org/html/2507.03730)

### Inferences
- For an API-model (Gemini/Claude/OpenAI) web agent, the transferable lessons from token-pruning papers are: (a) keep the current screenshot at good fidelity, aggressively compress or drop historical screenshots; (b) prune/crop in spatially contiguous regions, not scattered patches; (c) zoom/crop on demand is the highest-leverage accuracy lever for small targets.
- Two-stage "detect elements then let the LLM pick an ID" (SoM/OmniParser) converts grounding into a classification problem, which is why frontier general models with SoM can outperform their raw-coordinate grounding by large margins.

### Gaps
- Clean, single-protocol ScreenSpot-Pro table for UI-TARS-1.5-7B, Jedi-7B, UGround-V1, Aria-UI was not retrieved; published numbers vary by evaluator and prompt (UI-TARS-1.5-7B values conflict across papers).
- FocusUI, AQuaUI, SpecGUI full result tables could not be extracted (PDFs not decodable by the fetch tool).
- No retrieved evidence on UI-TARS-2 grounding-specific numbers (arXiv 2509.02544 not fetched).

## 2. Image compression levers for VLM APIs (resolution vs token cost, formats, grayscale, crop, coarse-to-fine, frame-diff skipping)

### Takeaway
Image token cost on all three major APIs is a deterministic function of pixel dimensions (not file bytes), so JPEG/WebP quality and grayscale reduce upload size/latency but not billed tokens; the only token levers are resolution (downscale), cropping, per-request resolution settings (Gemini media_resolution, OpenAI detail), and sending fewer screenshots. Gemini 3 is the cheapest knob-wise: 280/560/1120/2240 tokens per image at low/medium/high/ultra_high, but Google says ultra_high is required for computer use.

### Cited Findings

Gemini
- Gemini 3 per-image tokens: low 280, medium 560, high 1120, ultra_high 2240 (per-content-item only); default (unspecified) = 1120 [verified] — [Gemini media resolution docs](https://aistudio.google.com/docs/media-resolution)
- Google guidance: `high` for most image analysis; OCR on documents "typically saturates at medium"; `ultra_high` listed as required for computer use; `low` for cost-sensitive tasks where fine detail matters less [verified] — [Gemini media resolution docs](https://aistudio.google.com/docs/media-resolution)
- The doc notes default token counts differ significantly between Gemini 3+ and earlier models but does not list older values. (Older Gemini 2.x docs described 258 tokens for images <=384px and 768x768 tiles of 258 tokens each for larger images — not re-verified this session.) — [Gemini media resolution docs](https://aistudio.google.com/docs/media-resolution)

Claude (Anthropic)
- Cost = ceil(width/28) x ceil(height/28) visual tokens (28x28-pixel patches) [verified] — [Claude vision docs](https://platform.claude.com/docs/en/build-with-claude/vision)
- Two tiers: High-resolution (Claude 4.7 and later): max long edge 2,576 px, max 4,784 visual tokens; Standard (other models): 1,568 px long edge, 1,568 tokens [verified] — [Claude vision docs](https://platform.claude.com/docs/en/build-with-claude/vision)
- Examples: 1920x1080 -> 1,560 tokens on standard (downsized to 1456x819) vs 2,691 tokens on high-res (not resized); 3840x2160 -> 4,784 tokens on high-res (2576x1449); 1000x1000 -> 1,296 tokens either tier [verified] — [Claude vision docs](https://platform.claude.com/docs/en/build-with-claude/vision)
- High-res can use ~3x more tokens; Anthropic advises downsampling if the extra fidelity for computer use / screenshot understanding / dense docs isn't needed. For computer-use and browser-use tool_result screenshots, oversized images are rejected (not auto-downscaled), so the client must resize [verified] — [Claude vision docs](https://platform.claude.com/docs/en/build-with-claude/vision)
- More than 20 images in one request triggers a stricter per-image dimension limit (keep each side <= 3,000 px or <= 20 image blocks); prior-turn screenshots count [verified] — [Claude vision docs](https://platform.claude.com/docs/en/build-with-claude/vision)

OpenAI
- Newer models use patch-based tokenization: 32x32 patches, tokens = ceil(patches x multiplier); e.g. gpt-5.x multiplier 1.2; `high` detail = 2,500-patch budget / 2048 px max side; `low` = 512x512; `original` up to 10,000 patches (gpt-5.5) [verified] — [OpenAI images & vision guide](https://developers.openai.com/api/docs/guides/images-vision)
- Example: 1024x1024 at high = 1,024 patches -> 1,229 tokens; 2048x2048 reduced to 1600x1600 -> 3,000 tokens [verified] — [OpenAI guide](https://developers.openai.com/api/docs/guides/images-vision)
- Older tile models (gpt-4o, gpt-4.1): 85 base + 170 per 512 px tile after fit-to-2048 and shortest-side-768 scaling; gpt-5/5.1: 70 + 140 per tile; gpt-4o-mini: 2,833 + 5,667 per tile (priced to equalize cost) [verified] — [OpenAI guide](https://developers.openai.com/api/docs/guides/images-vision)

Open models
- Qwen-family: one 1920x1080 screenshot ~2,040 tokens (Qwen3-VL); a 2K screenshot ~4,700 tokens in Qwen2.5-VL-based grounders [verified] — [STP-GUI](https://arxiv.org/html/2610.20390); [FocusUI](https://arxiv.org/abs/2601.03928)

Crop / coarse-to-fine
- ScreenSpot-Pro's ScreenSeekeR (planner proposes regions, iteratively crops/zooms) lifts OS-Atlas-7B from 18.9% to 48.1%; "strategically reducing the search area enhances accuracy" [verified] — [ScreenSpot-Pro](https://arxiv.org/html/2504.07981v1)
- RegionFocus zoom: 61.6% on ScreenSpot-Pro (Qwen2.5-VL-72B), zoom only triggered on 33-60% of cases, bounding extra cost [verified] — [RegionFocus](https://arxiv.org/html/2505.00684)
- ZoomClick: 7B + zoom beats raw 72B by 2.2 pts on ScreenSpot-Pro [verified] — [ZoomClick](https://arxiv.org/abs/2512.05941)
- Claude docs reference "zoom images" returned to computer-use/browser-use toolsets, i.e. provider-supported crop-to-region as a first-class action [verified] — [Claude vision docs](https://platform.claude.com/docs/en/build-with-claude/vision)

### Inferences
- Gemini-specific recipe implied by the numbers: send the overview screenshot at `low`/`medium` (280-560 tokens) for planning/state checks, then a cropped region at `high`/`ultra_high` only when a precise click on a small target is needed; this is the API analogue of ScreenSeekeR/RegionFocus/ZoomClick. Because Gemini 3 tokens are fixed per image by level, cropping does not reduce tokens per image on Gemini (unlike Claude/OpenAI where pixels = tokens), but it raises effective resolution on the target.
- On Claude/OpenAI, downscaling a 1920x1080 screenshot to ~1280x720 cuts tokens roughly in proportion to pixel area (Claude: ceil(1280/28) x ceil(720/28) = 46 x 26 = 1,196 tokens vs 2,691 at native 1080p on high-res tier — computed from the documented formula).
- JPEG/WebP and grayscale: since all three providers bill by pixel dimensions/patches, compression reduces bandwidth and base64 payload limits (e.g. 5 MB Bedrock limit) but not tokens.
- Dropping old screenshots from history (keep last 1-3) is likely the single biggest token saver for multi-step agents, consistent with the historical-pruning finding that decisions depend mainly on the current screenshot.

### Gaps
- No primary-source study found that measures JPEG/WebP quality level vs GUI grounding accuracy for API models.
- No published study found on perceptual-hash / frame-diff screenshot skipping for web agents (engineering practice only; no measured numbers located).
- Grayscale effect on grounding accuracy: no source found.

## 3. When is vision needed vs DOM sufficient? Evidence from hybrid studies

### Takeaway
Hybrid (screenshot + marks + text/a11y) consistently beats text-only on real websites (WebVoyager +19 pts), and vision is essential where the DOM/a11y tree is missing or misleading (canvas, images, custom widgets, desktop apps); but on desktop OSWorld at the time, raw screenshots alone were worse than a11y trees, and effectiveness of SoM varies by model. Agent S2-style "mixture of grounding experts" (visual + textual + structural) is the current pattern.

### Cited Findings
- WebVoyager: multimodal (screenshot + SoM-style marks + element text) 59.1% vs text-only 40.1% on live sites [verified] — [WebVoyager, arXiv 2401.13919](https://arxiv.org/pdf/2401.13919)
- OSWorld: screenshot-only 5.26%-5.80% (GPT-4V/Gemini-Pro-Vision); a11y tree 2.37%-12.24%; SoM/a11y effectiveness model-dependent [verified] — [OSWorld](https://arxiv.org/pdf/2404.07972)
- UGround: vision-only agents with a strong grounder outperform SOTA agents that additionally consume text-based (HTML/a11y) input — argument that DOM is not required once grounding is good [abstract-level, not re-fetched] — [UGround](https://arxiv.org/abs/2410.05243)
- Jedi: improving visual grounding alone takes general foundation models on OSWorld from 23% to 51% [verified via snippet] — [Jedi](https://arxiv.org/html/2505.13227v2)
- Fara-7B (Microsoft, 2025) WebVoyager pipeline ablation: screenshot + accessibility tree baseline 33%; adding full action history 37%; o3 web surfer 45% (pipeline, not modality, ablation) [verified via snippet] — [Fara-7B, arXiv 2511.19663](https://arxiv.org/pdf/2511.19663)
- Agent S2 (Simular, 2025): compositional generalist-specialist framework with "Mixture of Grounding" (visual grounding, textual/OCR grounding, structural grounding for spreadsheets/tables) [abstract-level, not re-fetched] — [Agent S2, arXiv 2504.00906](https://arxiv.org/abs/2504.00906)
- STP-GUI notes multi-turn screenshot histories exceed 10K visual tokens per step, motivating DOM or pruning alternatives for token cost [verified] — [STP-GUI](https://arxiv.org/html/2610.20390)

### Inferences
- Vision needed: canvas/WebGL apps, maps, charts, image-based buttons/icons without labels, captchas, visual-layout verification (overlap, rendering), cross-origin iframes the DOM tool cannot enter, closed shadow roots, and verifying that an action actually took visible effect. DOM sufficient: form filling, link/text navigation, extraction of textual content on well-labeled pages.
- Token-efficient hybrid: default to DOM/a11y text (cheaper and precise IDs), escalate to a low-res screenshot when DOM is empty/ambiguous or after a failed action, and to a high-res crop only for precise grounding.

### Gaps
- WILBUR (arXiv 2404.05902) and browser-use `use_vision` toggle ablations were not retrieved this session; no controlled numbers on browser-use vision on/off were found.
- No controlled VisualWebArena ablation isolating a11y-only vs screenshot-only vs SoM was found.

## 4. Accuracy degradation curves vs compression

### Takeaway
The only measured curves found are for visual token pruning (keep ratio vs success): GUI-aware pruning holds ~94-95% of full success at 50% token retention and ~76-78% at ~21%, and FocusUI loses 3.2 pts at 30% retention; generic pruners lose 30-60%+ at the same budgets. No direct curves were found for JPEG quality or API resolution levels vs grounding accuracy; resolution evidence is mixed (ScreenSpot-Pro: small relative targets hurt; UI-Vision: no clear resolution-accuracy correlation).

### Cited Findings
- STP-GUI Online-Mind2Web curve points (Qwen3-VL-2B): 100% keep 0.373; 50% keep 0.350 (93.8%); 21% keep 0.290 (77.7%); gains steep at low ratios and flatten near baseline (curve sampled KR 0.10-0.56) [verified] — [STP-GUI](https://arxiv.org/html/2610.20390)
- Qwen3.5-9B with STP-GUI: Online-Mind2Web 92.1% of full at 50%, 76.0% at 21%; AitW-General 90.3% at 50%, 84.8% at 21% [verified] — [STP-GUI](https://arxiv.org/html/2610.20390)
- FocusUI-7B: -3.2 pts on ScreenSpot-Pro at 30% token retention; 1.44x faster, -17% peak memory [verified] — [FocusUI](https://arxiv.org/abs/2601.03928)
- ShowUI: ~33% token reduction with UI-guided selection, ~1.4x training speedup, without reported accuracy loss in the abstract [abstract-level, not re-fetched] — [ShowUI](https://arxiv.org/abs/2411.17465)
- ScreenSpot-Pro: higher resolution / smaller relative target size -> worse grounding; cropping to reduce search area improves accuracy [verified] — [ScreenSpot-Pro](https://arxiv.org/pdf/2504.07981); contrasted by UI-Vision appendix finding "no clear trend" between screen resolution and grounding accuracy [verified via snippet] — [UI-Vision, arXiv 2503.15661](https://arxiv.org/pdf/2503.15661)
- GlassGround (Nov 2026): grounding drops from 94.8% on native screenshots to 48.5% on camera photos of screens across ten open models (degradation from capture, not isolated compression) [verified via snippet] — [GlassGround, arXiv 2611.33760](https://arxiv.org/html/2611.33760v1)
- Google: OCR quality "typically saturates at medium" (560 tokens) for standard documents, while computer use needs ultra_high (2240) — an implicit provider-side statement that GUI action needs 4x the tokens of document OCR [verified] — [Gemini media resolution docs](https://aistudio.google.com/docs/media-resolution)

### Inferences
- Rule of thumb for budgeting: ~50% visual-token reduction costs ~5% relative success with GUI-aware selection; going to ~20-30% retention costs ~3 pts (single-step grounding) to ~22% relative (multi-step web tasks). Generic pruning should not be used on GUI screenshots.
- For Gemini, a reasonable experiment grid is media_resolution {low, medium, high, ultra_high} x {full screenshot, cropped viewport/region} measured on the target task set; no public curve exists.

### Gaps
- No public accuracy-vs-media_resolution curve for Gemini on GUI benchmarks; no Claude/OpenAI resolution-vs-ScreenSpot curves found.
- No JPEG/WebP quality-vs-accuracy curve for screenshots found.
