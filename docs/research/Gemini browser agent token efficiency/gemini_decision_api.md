# Gemini Decision 1 / Gemini Decisions API, and related Google computer-use APIs (as of Dec 9, 2026)

Main finding: **"Gemini Decision 1" (`gemini-decision-1`) exists and is verified.** It is **not** a computer-use or browser-action model. It is a closed-set scoring/classification model behind a new **Gemini Decisions API** endpoint, announced Nov 11, 2026. It returns calibrated probabilities with 0 output tokens. It cannot emit `click(x,y)` or other UI actions. Browser control in the Gemini API comes from the separate **Computer Use tool**, now built into Gemini 4 / 3.x models. The standalone `gemini-2.5-computer-use-preview-10-2025` model was shut down on July 28, 2026.

## 1. Does "Gemini Decision 1" exist, and what does the official doc page say?

### Takeaway
Yes. The cited URL resolves. Model ID: `gemini-decision-1`. It takes multimodal input and returns calibrated yes/no, choice and rubric-score probabilities, with 0 output tokens, a 262,144-token input limit and up to 1,000 questions per request. Its official capability table marks **Computer use, function calling, structured outputs, thinking, Batch API and caching as "not supported."**

### Cited Findings
- Model page: model code `gemini-decision-1`, "Latest update: November 2026". Inputs: Text, Image, Video, Audio, PDF. Output: "Calibrated probabilities (yes/no, choice, and score, with 0 output tokens)" — [AI Studio model page](https://aistudio.google.com/docs/models/gemini-decision-1)
- Limits: input token limit 262,144; output token limit 0 — [AI Studio model page](https://aistudio.google.com/docs/models/gemini-decision-1)
- Capabilities: "Calibrated decisions" supported. **Not supported**: audio generation, Batch API, caching, code execution, **computer use**, file search, flex/priority inference, **function calling**, Maps grounding, image generation, Live API, search grounding, **structured outputs**, text generation, **thinking**, URL context — [AI Studio model page](https://aistudio.google.com/docs/models/gemini-decision-1)
- Question types on the model page: yes/no (probability 0.01–0.99 plus confidence), single-select (2–255 options), rubric rating (2–255 ordered levels); up to 1,000 questions per request — [AI Studio model page](https://aistudio.google.com/docs/models/gemini-decision-1)
- Announced Nov 11, 2026 by Min Choi (PM, Google DeepMind) and Felix Yu (Principal Scientist, Google DeepMind) as "a new endpoint for fast, closed-set decisions". It "scores candidate options in a single forward pass rather than generating answer text". Target uses: tool selection, policy checks, model routing, context grading — [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)
- API type names in the blog: `noul` (yes/no), `choice` (2–255 choices, returns winner plus normalized probabilities), `score` (ordered rubric graded from 0, returns continuous weighted score plus per-level probabilities). Every answer carries a 0–1 confidence for fallback or human routing — [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)
- Input: one shared multimodal input per request, "up to 256K tokens". "Image and video resolution can be tuned to control visual detail and token cost" — [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)
- SDK shape: `genai.Client(http_options={"api_version": "v1beta"})` then `client.decisions.create(model=..., input=[...content blocks in Interactions API format...], questions={name: {type, instructions, criteria?}})` — [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)
- REST endpoint `POST https://generativelanguage.googleapis.com/v1beta/decisions` with header `x-goog-api-key`. Response: `answers` keyed by question name, each with `type` and `confidence`. `noul` answers give a yes probability; `choice` answers give the winner plus `probabilities`; `score` answers give `score` (weighted average of level indexes, can be fractional), `probabilities` and `legend`. `usage` shows `total_output_tokens` = 0. Image inputs take `resolution` of low/medium/high/ultra_high. **(Third-party source; no official reference page found)** — [flaviocopes.com](https://flaviocopes.com/gemini-decisions-api.md)
- Customer examples: Gemini Notebook (routing to model tier and thinking level, "up to 40% lower latency"), Stitch, Google Labs CC (emoji picked from more than 200 options), and Google Search (safety layer for MCP tools that detects adversarial behavior). **The post does not mention browser or computer use** — [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)
- Availability: Gemini API and AI Studio (Python, JS, REST), with integrations rolling out to OpenRouter, LangChain, Vercel, LiteLLM, Pydantic AI, Pipecat, LiveKit and OpenCode. Gemini in Google Cloud is "coming soon"; Vertex AI is not named — [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)

### Inferences
- The model page and the API use different names for the same three types: "yes/no / single-select / rubric" vs `noul` / `choice` / `score`. Use the API names in code.
- "256K" (blog) and 262,144 (model page) are the same number (256 × 1024).
- Decision 1 cannot drive a browser by itself. It has no action output, no coordinates, no function calling and no text generation. It can, however, serve as a cheap **decision layer inside** a browser agent. Possible uses:
  - pick among N candidate DOM elements or actions (`choice`, up to 255 options)
  - check "is the task complete?" or "did the last action succeed?" (`noul`)
  - classify the page state or route to a cheap vs. expensive model or thinking level (`choice`)
  - flag risk or prompt injection before acting (`noul`)
  - batch many such checks on one screenshot in a single call (≤1,000 questions, shared input billed once)
  These are design inferences, not Google-documented browser-agent patterns.

### Gaps
- No official Decisions API reference page found: `https://aistudio.google.com/docs/decisions` returned 404. The exact field schema comes from the blog snippet and a third-party guide.
- Benchmark names and scores in the blog are in chart images only. Text says "leads across the suite, with the lowest calibration error" and is "nearly 5x cheaper" than Gemini 3.5 Flash-Lite via the Interactions API. No independent benchmarks found.
- No release of model weights or architecture details was found.

## 2. Relation to the Gemini Computer Use tool and browser control loop

### Takeaway
Browser automation uses the **Computer Use tool**. You send a prompt and screenshot; the model returns function calls (`click`, `type`, `scroll`, `navigate`… on a 0–999 normalized grid); the client executes them and returns a `function_result` with URL JSON and a new PNG screenshot. As of Dec 2026 this runs on Gemini 4 / 3.x models. The preview model `gemini-2.5-computer-use-preview-10-2025` is shut down. Decision 1 explicitly does not support computer use.

### Cited Findings
- Computer Use supported model IDs: `gemini-4-carbon`, `gemini-4-argon`, `gemini-4-neon`, `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-3-flash-preview`. Environments: `ENVIRONMENT_BROWSER`, `ENVIRONMENT_MOBILE`, `ENVIRONMENT_DESKTOP` — [AI Studio Computer Use docs](https://aistudio.google.com/docs/computer-use) (ai.google.dev/gemini-api/docs/computer-use 301-redirects here)
- Browser actions (20): click, double_click, triple_click, middle_click, right_click, mouse_down, mouse_up, move, type, drag_and_drop, wait, press_key, key_down, key_up, hotkey, take_screenshot, scroll, go_back, navigate, go_forward. Mobile has 10 actions (incl. open_app, list_apps, long_press); desktop has 17 — [Computer Use docs](https://aistudio.google.com/docs/computer-use)
- Parameters:
  - click-type actions: `x`, `y` (int 0–999), `intent` (str)
  - `type`: `text`, `press_enter` (default false)
  - `scroll`: `direction`, `magnitude_in_pixels` (default 300)
  - `wait`: `seconds` (default 1)
  - `navigate`: `url`
  - `hotkey`: `keys` (list)
  Gemini 4 / 3.x responses include an `intent` field explaining each action — [Computer Use docs](https://aistudio.google.com/docs/computer-use)
- Coordinates: denormalize with `pixel = value / 1000 * screen_dimension`; examples use 1440x900. **The page conflicts with itself**: it also says "the model predicts pixel coordinates scaled to the height and width of the screen" — [Computer Use docs](https://aistudio.google.com/docs/computer-use)
- Loop: the first turn is a text prompt plus an optional PNG screenshot. After each action, the client returns a `function_result` with a text item (JSON containing `url` plus any result) and a base64 PNG screenshot. Parallel calls need one `function_result` per call — [Computer Use docs](https://aistudio.google.com/docs/computer-use)
- Safety:
  - Function call arguments may include `safety_decision` {`explanation`, `decision`}, classed as allowed, `require_confirmation`, or blocked.
  - On confirmation, the client sets `safety_acknowledgement` in `function_result`.
  - Policy categories: FINANCIAL_TRANSACTIONS, SENSITIVE_DATA_MODIFICATION, COMMUNICATION_TOOL, ACCOUNT_CREATION, DATA_MODIFICATION, USER_CONSENT_MANAGEMENT, LEGAL_TERMS_AND_AGREEMENTS. Individual policies can be turned off with `disabled_safety_policies`, but these are preferences only: the model "may still return... `require_confirmation`".
  — [Computer Use docs](https://aistudio.google.com/docs/computer-use)
- `excluded_predefined_functions` removes built-in actions. Custom functions are added as standard function tools (example: `yield_to_user` for human handoff). `enable_prompt_injection_detection` is opt-in (default false) for Gemini 3.5 Flash-Lite or later; it scans screenshots and blocks execution when it detects injected instructions — [Computer Use docs](https://aistudio.google.com/docs/computer-use)
- Legacy model `gemini-2.5-computer-use-preview-10-2025`: 128,000 input / 64,000 output tokens, image+text in, text out, **shut down July 28, 2026**; migrate to Gemini 3 models with built-in computer use — [model page](https://aistudio.google.com/docs/models/gemini-2.5-computer-use-preview-10-2025)
- Legacy action names (`click_at`, `type_text_at`, `scroll_document`, `key_combination`) are still recognized in the reference repo as `LEGACY_PREDEFINED_COMPUTER_USE_FUNCTIONS`, next to the new names — [agent.py](https://raw.githubusercontent.com/google-gemini/computer-use-preview/main/agent.py)

### Inferences
- If the user expected Decision 1 to be a "decide-the-next-click" model, that is a misreading. A hybrid could still work: a Computer-Use-capable Gemini model produces actions, and Decision 1 handles cheap per-step verification, routing or completion checks.
- Action names changed between the 2.5 preview (`click_at`, `type_text_at`) and the current tool (`click`, `type`). Code written for 2.5 needs migration.

### Gaps
- No pricing or rate limits specific to computer use. The pricing page says computer use is "Not available" on the free tier and "Charged as regular tokens per model pricing" on paid — [Pricing](https://aistudio.google.com/docs/pricing)
- No published latency for computer-use steps was found.

## 3. Token accounting and token-saving levers (images, media_resolution, caching, batch, thinking)

### Takeaway
On Gemini 4 / 3 models, each image costs a fixed token count by resolution: low 280, medium 560, high 1120 (the default), ultra_high 2240. Google suggests ultra_high for computer use, which is the most expensive setting. Implicit caching (95% off on Gemini 4, ≥4,096-token prefix) and Batch/Flex (about 50% off) are the main cost levers. Decision 1 itself bills only input, at $0.10/M.

### Cited Findings
- Image tokens on Gemini 4 / Gemini 3: unspecified (default) 1120, `low` 280, `medium` 560, `high` 1120, `ultra_high` 2240 (ultra_high is per content item only). Resolution is set per media item and can be mixed in one request; supported only on Gemini 4 / 3. "`ultra_high`… recommended for use cases such as computer use"; `high` is recommended for most image analysis — [Media resolution docs](https://aistudio.google.com/docs/media-resolution)
- Pricing per 1M tokens, Standard tier (output includes thinking tokens):

  | Model | Input | Output | Cache |
  |---|---|---|---|
  | gemini-4-carbon | $4.00 | $20.00 | $0.20 |
  | gemini-4-neon | $3.00 | $15.00 | $0.15 |
  | gemini-4-hydrogen | $1.50 | $7.50 | $0.075 |
  | gemini-3.8-flash (through Dec 31, 2026) | $0.75 | $3.75 | $0.075 |
  | gemini-3.5-flash-lite | $0.30 | $2.50 | $0.03 |
  | gemini-3-flash-preview | $0.50 | $3.00 | $0.05 |

  - gemini-4-hydrogen is free on the free tier.
  - gemini-3.8-flash doubles from Jan 1, 2027: $1.50 / $7.50.
  - Batch and Flex are about 50% of Standard; Priority is about 1.8x.
  - gemini-4-argon is deprecated and routes to carbon from Dec 15, 2026.
  — [Pricing](https://aistudio.google.com/docs/pricing)
- gemini-decision-1: $0.10 per 1M input tokens (text/image/video/audio/PDF); output "Not applicable (0 output tokens)"; context caching "Not available"; "Batch API isn't supported"; free tier available (data used to improve products) — [Pricing](https://aistudio.google.com/docs/pricing). Shared input is billed once per request regardless of question count, with no thinking-token or OCR/transcription charges — [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)
- Caching:
  - Implicit caching is on by default for Gemini 2.5 and newer, with no storage fees.
  - Gemini 4 and the Interactions API support implicit caching only; explicit caches remain for Gemini 3 / 2.5 via GenerateContent.
  - Minimum prefix: 4,096 tokens on Gemini 4/3, 2,048 on 2.5.
  - Discount: 95% off on Gemini 4, up to 90% off on Gemini 3/2.5.
  - TTL: best effort, up to 24h in memory; Gemini 4 may also keep prefixes on SSD for up to 12h.
  - Changing `thinking_level` mid-session invalidates the whole prefix; changing tools invalidates the system instruction and history. Put static content first and volatile content (timestamps, current screenshot) last.
  — [Caching docs](https://aistudio.google.com/docs/caching)
- Reference agent pruning: `MAX_RECENT_TURN_WITH_SCREENSHOTS = 3`. Older turns keep the function response but drop the image (`part.function_response.parts = None`). It also uses `ThinkingConfig(include_thoughts=True)` — [agent.py](https://raw.githubusercontent.com/google-gemini/computer-use-preview/main/agent.py)

### Inferences
- Illustrative cost per screenshot at Standard input price: gemini-3.5-flash-lite at `low` is 280 × $0.30/M ≈ $0.000084; at `ultra_high` it is 2240 tokens ≈ $0.00067. On Decision 1 at `low` it is ≈ $0.000028. This is arithmetic from the cited rates, not a Google figure.
- Pruning old screenshots (as the reference repo does) breaks nothing in the cache prefix, as long as older turns' content stays stable once pruned. The pruning point moves every turn, though, so the cached prefix may shrink. This is untested; measure cache hit rates in practice.
- Thinking tokens are billed as output on generative models, so a lower `thinking_level` is a direct lever. Exact thinking-level values for Computer Use are not specified on the CU page.

### Gaps
- No official image token counts for pre-Gemini-3 models; the docs only say they "vary significantly".
- The Computer Use page mentions thinking levels but gives no specifics. No official guidance found on the best media_resolution trade-off for click accuracy vs. tokens.

## 4. Decision-API features that help (structured output, function calling, parallel calls, excluded/custom functions)

### Takeaway
On generative Gemini models with Computer Use, the useful levers are: parallel function calls (one `function_result` each), `excluded_predefined_functions`, custom function tools (for example DOM-based actions or `yield_to_user`), safety policy toggles, and prompt-injection detection. Decision 1 replaces structured output with fixed-schema calibrated answers and supports none of these features itself.

### Cited Findings
- Decision 1 does not support function calling, structured outputs, thinking or computer use — [model page](https://aistudio.google.com/docs/models/gemini-decision-1)
- Computer Use supports parallel function calls (one `function_result` per call), `excluded_predefined_functions`, custom functions with JSON Schema parameters, `disabled_safety_policies`, and `enable_prompt_injection_detection` — [Computer Use docs](https://aistudio.google.com/docs/computer-use)
- The reference repo ships `excluded_predefined_functions = []` with a comment inviting additions — [agent.py](https://raw.githubusercontent.com/google-gemini/computer-use-preview/main/agent.py)
- Decisions `choice` questions support up to 255 options with normalized probabilities. Confidence scores let you route ambiguous cases to a fallback — [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)

### Inferences
- A token-efficient agent could put most per-step choices (for example "which of these 40 numbered elements matches the goal?") on Decision 1 at $0.10/M input with no output cost, and call a Computer Use model only when free-form actions or coordinates are needed, or when Decision 1's confidence is low. This is a design hypothesis to benchmark, not a documented Google pattern.

### Gaps
- I did not verify current docs on structured output / JSON schema limits or parallel function calling for Gemini 4 models within this scope's call budget.

## 5. Rate limits, latency, benchmarks

### Takeaway
Decision 1 has published rate limits (Free tier: 200 RPM / 50K TPM / 10K RPD) and a vendor-claimed latency of 150–250 ms. Computer Use benchmarks published by Google cover only the Oct 2025 Gemini 2.5 model, and secondary sources report conflicting numbers.

### Cited Findings
- gemini-decision-1 rate limits:

  | Tier | RPM | TPM | RPD |
  |---|---|---|---|
  | Free | 200 | 50,000 | 10,000 |
  | Tier 1 | 4,500 | 3,000,000 | 150,000 |
  | Tier 2 | 15,000 | 12,000,000 | Unlimited |
  | Tier 3 | 90,000 | 60,000,000 | Unlimited |

  Per-model RPM/TPM for Gemini 4 text models and 3.x Flash are not shown in page text; only batch-enqueued token limits appear (e.g., 3.5 Flash-Lite Tier 1: 10M) — [Rate limits](https://aistudio.google.com/docs/rate-limits)
- Decision 1 latency: 150–250 ms end to end, with a median of 50–100 ms model compute, "nearly flat" from 1 to 100 questions. Latency figures cover contexts up to 16K tokens — [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/)
- Gemini 2.5 Computer Use (Oct 2025):
  - Online-Mind2Web 65.7% (Browserbase eval) vs Claude Sonnet 4 61.0% and OpenAI Agent 44.3%
  - WebVoyager 79.9%
  - AndroidWorld 69.7%
  - Google said it was "not yet optimized for desktop OS-level control". Results mix self-reported, Browserbase and Google-run evals.
  — [Google blog (2025)](https://blog.google/technology/google-deepmind/gemini-computer-use-model/), via secondary summaries. **Conflict**: InfoQ reports Online-Mind2Web as about 70% ([InfoQ](https://www.infoq.com/news/2025/10/gemini-computer-use)), and Beebom reports WebVoyager at 88.9% ([Beebom](https://beebom.com/google-unveils-gemini-2-5-computer-use-that-clicks-types-scrolls-like-humans))

### Inferences
- With Decision 1's free tier at 50K TPM, about 178 `low`-resolution screenshots (280 tokens each) per minute fit. That is enough for prototyping per-step checks.

### Gaps
- No Google-published Online-Mind2Web / WebVoyager / AndroidWorld numbers found for Gemini 4 / 3.x computer use within this scope. Not verified; treat as unknown.
- I did not fetch the 2025 blog directly to settle the benchmark conflicts.

## 6. Reference implementations

### Takeaway
Google's reference agent is `google-gemini/computer-use-preview` (Apache-2.0; `google/computer-use-preview` redirects there). It is a Python agent with Playwright (local Chrome) or Browserbase backends, a default model of `gemini-3.6-flash`, and pruning that keeps only the last 3 screenshot turns.

### Cited Findings
- `--env playwright|browserbase`, `--query` (required), `--initial_url` (default google.com), `--highlight_mouse`, `--model` (default `gemini-3.6-flash`; other options include gemini-3.5-flash-lite, gemini-3.5-flash, gemini-2.5-computer-use-preview-10-2025, gemini-3-flash-preview). Env vars: `GEMINI_API_KEY`, `BROWSERBASE_API_KEY`, `BROWSERBASE_PROJECT_ID`, plus Vertex env vars. Known issue: Playwright can't capture OS-rendered `<select>` dropdowns — [GitHub repo](https://github.com/google/computer-use-preview)
- Screen size is read from the browser at runtime. Coordinates are denormalized from the 0–1000 scale. Safety confirmations prompt in the terminal; a "no" terminates — [agent.py](https://raw.githubusercontent.com/google-gemini/computer-use-preview/main/agent.py)
- The Computer Use docs link the reference repo and a Browserbase demo at http://gemini.browserbase.com, and require `google-genai` ≥ 2.7.0 — [Computer Use docs](https://aistudio.google.com/docs/computer-use)

### Inferences
- The repo's default `gemini-3.6-flash` is not in the Computer Use docs' supported-model list, which names 3.8-flash, 3.5-flash-lite and 3-flash-preview. The repo and docs may be out of sync; verify before relying on either.

### Gaps
- The repo's last commit date was not visible. Google has published no Decision 1 integration in the reference agent.
