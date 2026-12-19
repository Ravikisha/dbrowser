# Pluggable LLM backends

The decision model picks most steps. The generative model (the "fallback LLM") is called only when the decision layer is not
confident, when a step needs free text, when the router asks for vision, and for a few side jobs: extracting typed values
from your prompt, splitting a goal into parallel sub-tasks, merging their results, and `/extract`. It used to be Gemini only.
It is now a plain interface with a registry, the same design as [decision backends](pluggable-decision.md).

## Selecting a backend

```bash
DB_LLM_BACKEND=gemini   # default, needs GEMINI_API_KEY (no key = decision-only, as before)
DB_LLM_BACKEND=openai   # any OpenAI-compatible Chat Completions API
```

An unknown name fails fast and lists what is available. `DB_LLM_MODEL` names the model for whichever backend is selected.

| Variable | Meaning | Default |
| --- | --- | --- |
| `DB_LLM_BACKEND` | backend name | `gemini` |
| `DB_LLM_MODEL` | model name sent to the backend | `gemini-3.5-flash-lite` (set it for other backends) |
| `DB_LLM_BASE_URL` | openai backend: API root, without `/chat/completions` | `https://api.openai.com/v1` |
| `DB_LLM_API_KEY` | openai backend: bearer key. Falls back to `OPENAI_API_KEY`. May be empty for local servers | empty |
| `DB_LLM_TIMEOUT` | openai backend: request timeout in seconds | `120` |
| `DB_LLM_TEMPERATURE` | openai backend: sampling temperature (0 keeps extraction and action choice repeatable) | `0` |
| `DB_LLM_PRICE_IN`, `DB_LLM_PRICE_OUT` | USD per 1M input / output tokens for the cost ledger (`DB_LLM_PRICE_CACHED` for cached input, default = input price) | gemini list price for Gemini, `0` for every other backend |

Cost is `$0` for non-Gemini backends unless you set the prices, so a local or unknown model never shows a made-up number.
The per-task estimate of what a screenshot-only agent would have cost is also priced from these values.

## The openai backend

Works with OpenAI, OpenRouter, Together, Groq and local servers (Ollama, LM Studio, llama.cpp `llama-server`, vLLM).

```bash
# hosted
DB_LLM_BACKEND=openai DB_LLM_API_KEY=sk-... DB_LLM_MODEL=gpt-4o-mini dbrowser serve

# OpenRouter
DB_LLM_BACKEND=openai DB_LLM_BASE_URL=https://openrouter.ai/api/v1 DB_LLM_API_KEY=... DB_LLM_MODEL=openai/gpt-4o-mini dbrowser serve
```

### Worked example: Ollama, fully local

```bash
ollama pull llama3.1
DB_LLM_BACKEND=openai DB_LLM_BASE_URL=http://localhost:11434/v1 DB_LLM_MODEL=llama3.1 \
DB_DECISION_BACKEND=heuristic \
dbrowser run "search for laptop and add Laptop Pro 14 to cart" http://127.0.0.1:8080/index.html
```

PowerShell:

```powershell
$env:DB_LLM_BACKEND="openai"; $env:DB_LLM_BASE_URL="http://localhost:11434/v1"; $env:DB_LLM_MODEL="llama3.1"
$env:DB_DECISION_BACKEND="heuristic"
dbrowser run "..." https://example.com
```

No API key is needed anywhere in this setup. `dbrowser doctor --online` checks that the base URL answers.

### What it supports

| Need | How |
| --- | --- |
| Typed-value extraction, goal splitting, merging, `/extract` | JSON mode (`response_format: json_object`). If the server rejects it, the backend retries without it and remembers. Replies wrapped in prose, code fences or `<think>` blocks are still parsed. |
| Choosing the next action | Tool calling with the same eight tools as Gemini (`tool_choice: required`, downgraded to `auto` if the server rejects it). If a model answers with `{"name": ..., "arguments": ...}` as plain text, that is accepted too. |
| Vision | Screenshots go as `image_url` data URIs. Whether the model can read them depends on the model. |
| Token accounting | `usage.prompt_tokens`, `completion_tokens` and `prompt_tokens_details.cached_tokens` feed the ledger. Image tokens are included in the input count and not split out. |
| Errors | 429 is retried once, honouring `Retry-After` (capped at 20 s). Timeouts, connection failures, 401/403/404 and other errors become one-line messages naming the setting to check. The API key is never put in messages, traces or logs. |

### What it does not support

- **Computer Use.** That is a Gemini-only tool. The backend has no `computer_use_action`, `capabilities` does not list
  `computer_use`, and the agent skips that route and uses the element list plus the screenshot instead. This is automatic.
- Streaming, reasoning-effort knobs and provider-specific features. Requests are plain Chat Completions.

### Honest limits

- This was tested offline against a fake OpenAI-compatible server. It has not been run against real OpenAI, OpenRouter
  or Ollama in this repository's CI, and servers differ in small ways (tool-calling support especially).
- Small local models are much worse at the action-choosing fallback than a frontier model. Expect more wrong clicks, more
  `fail` actions (no tool call returned) and loops that end at `max_steps`. They are fine for JSON jobs such as slot extraction.
  The decision layer still does most steps, so a weak fallback hurts less than it would in a screenshot-only agent, but pick a
  model that supports tool calling (for Ollama: `llama3.1`, `qwen2.5`, `mistral-nemo`) and a larger one if you can.
- Local models are slow. Raise `DB_LLM_TIMEOUT` if you see timeouts.

## Without any LLM

If the selected backend is not configured (Gemini without a key), the agent runs decision-only and ends a low-confidence
step with an error that says so. Server features that need a generative model (`/extract`, `/teams`, `agents: "many"`,
goal splitting) return HTTP 503 with the variables to set. Multi-line goals with `agents: "auto"` run as one task
instead of a team.

## Writing a backend

An LLM backend is any object with a `model` name and two coroutines:

```python
from dbrowser.actions import Action
from dbrowser.generative import JSONResult, LLMResult, register_llm_backend

class MyLLM:
    model = "my-model"                       # shown in traces and the cost ledger

    async def next_action(self, prompt: str, screenshot: bytes | None = None) -> LLMResult:
        # choose ONE action. Refer to elements by the [id] numbers in the prompt.
        return LLMResult(action=Action(kind="click", ref=3, source="llm"), input_tokens=900, output_tokens=12)

    async def complete_json(self, prompt: str) -> JSONResult:
        return JSONResult({"query": "laptop"}, input_tokens=80, output_tokens=10)

register_llm_backend("mine", lambda cfg: MyLLM())    # factory(cfg) -> backend, or None for "not configured"
```

Select it with `DB_LLM_BACKEND=mine`. `dbrowser.generative.call_to_action(name, args)` maps the standard tool names
(`click`, `type_text`, `select_option`, `scroll`, `go_back`, `navigate`, `finish`, `ask_user`) to an `Action`, and
`dbrowser.generative.TOOLS` / `SYSTEM` hold the tool schemas and system prompt. Optional: `computer_use_action(prompt, screenshot)`
if your model can act by screen coordinates (0-999 grid); the agent uses it only when present.

To ship a backend as a package, advertise a factory through an entry point:

```toml
[project.entry-points."dbrowser.llm_backends"]
mine = "my_package:make_llm"       # make_llm(cfg) -> backend
```

Then `DB_LLM_BACKEND=mine` works once the package is installed, with no import in your code.

## Tested against a real server

The test suite uses a fake OpenAI-compatible server. On top of that, the backend was run once, by hand, against a real Ollama server on a
laptop CPU (8 cores, no GPU) with `qwen2.5:3b`, a 1.9 GB model. What that showed:

| What was tried | Result |
|---|---|
| Pull form values out of a sentence (`complete_json`), 4 goals | 4 of 4 right with the built-in worked examples, after 1 of 4 without them |
| The model chooses every click and type through tool calling (3 shop tasks) | 2 finished, 1 stopped to ask the user; about 2 minutes per task; cost $0 |
| Heuristic scorer picks the clicks, local model only extracts the values (2 form tasks) | values extracted correctly both times, but both runs ended asking the user, because neither the scorer nor the small model recognised the confirmation page as "done" |

Two things came out of it. The default prompt for extracting form values was written for large models and a 3B model usually answered `{}`,
so this backend now sends a version with three worked examples (the default Gemini prompt is unchanged), and requests use
`temperature` 0 (`DB_LLM_TEMPERATURE`) so extraction is repeatable. And a small local model works as the action chooser, but slowly and
unreliably: it often asks the user a question instead of finishing. Use a 7B or larger model, or a GPU, for anything you care about.

This is one model, one machine and a handful of tasks on an easy site. It shows the backend talks to a real server and a small local model
can drive a browser. It says nothing about OpenAI, OpenRouter, LM Studio, vLLM or llama.cpp, which have not been tried.
