# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com), and the project uses
[Semantic Versioning](https://semver.org) once it leaves alpha.

## [Unreleased]

### Added
- `claude` decision and LLM backends: Claude Code answers in place of the Gemini models, using the login it already has. Set `DB_DECISION_BACKEND=claude` and `DB_LLM_BACKEND=claude`. Calls run with no built-in tools, MCP servers or settings.

## [0.4.0] - 2026-12-19

### Security
- A page can no longer re-point an id after it was checked. Every click, type and select by id now carries the identity that was observed and approved (tag, role, accessible name, visible text behind an `aria-label`, link target, input type) and is refused with "page changed, re-observe" if the element holding the id no longer matches. Names compare case-insensitively with digit runs treated as equal, so counters such as "Cart (1)" keep working. Implemented for the built-in browser (verified element handle plus a click-time guard) and the extension (check and dispatch in one isolated-world call). See `docs/threat-model.md` section 4.5.

### Added
- `DB_LLM_TEMPERATURE` (default 0) for the `openai` backend, and a worked-examples prompt for extracting form values that small local models need.
- `dbrowser observe --json` prints the selected elements as a JSON list (thanks @Terru03, #9).
- `dbrowser run --max-cost USD` overrides the per-task spend cap for one run (thanks @Terru03, #21).
- Pluggable generative (fallback) model. `DB_LLM_BACKEND` selects the backend (default `gemini`, unchanged), with `register_llm_backend()`, `available_llm_backends()` and the `dbrowser.llm_backends` entry point group, mirroring the decision backends.
- `openai` LLM backend for any OpenAI-compatible Chat Completions API (OpenAI, OpenRouter, Together, Groq, Ollama, LM Studio, llama.cpp, vLLM): JSON mode with text fallback, tool calling for actions, image input, token accounting, one retry on 429. Configure with `DB_LLM_BASE_URL`, `DB_LLM_API_KEY` (or `OPENAI_API_KEY`), `DB_LLM_MODEL`, `DB_LLM_PRICE_IN` and `DB_LLM_PRICE_OUT` (cost defaults to $0 for non-Gemini models). It has no Computer Use route. See docs/pluggable-llm.md.
- `dbrowser doctor` checks the configured LLM backend (key present, and base URL reachable with `--online`).

### Fixed
- Server features that need an LLM (`/extract`, team runs, goal splitting) crashed with a NoneType error when no LLM was configured. They now return HTTP 503 with a message saying how to configure one.

## [0.3.1] - 2026-12-19

### Fixed
- The Docker image failed to build because the slim Python image lacks `libatomic1`, which Playwright's Node driver needs. The image is now built and smoke-tested (refuses to start without `DB_API_TOKEN`, runs as a non-root user, `/health` and `doctor` pass inside it). The `v0.3.0` release has no container image for this reason.

### Changed
- Dependabot now groups updates, opens at most two pull requests per ecosystem, and leaves major version bumps for manual review.

## [0.3.0] - 2026-12-19

First public release.

### Security
- `/ext` (the extension websocket) refused cross-site connections. Before, any web page could connect to `ws://127.0.0.1:8000/ext` in open mode and receive the agent's commands. In open mode the HTTP API now also needs a loopback `Host` (DNS rebinding) and a matching `Origin`.
- Approvals now check the element that is actually acted on, on every path. Before, a click chosen by the fallback model, the loop guard, the replay cache or Computer Use ("Buy now") skipped the check that only covered the element Decision 1 preferred.
- Auto mode stops on login, captcha and injection, and on payment unless `auto_payments` is set. Workflow replay in auto mode no longer approves recorded payments, and saved workflows no longer store typed passwords.
- A deterministic page-injection scan asks for approval once per page state, and page text sent to the model is labelled untrusted.
- `/browser/act` and the MCP `browser_act` tool refuse payment, send and delete steps unless `confirm=true`.
- Traces, `jobs.jsonl` and stored runs are redacted by default (`DB_REDACT`), with `DB_TRACE_RETENTION_DAYS` and `dbrowser traces prune|redact`. See `docs/threat-model.md`.

### Added
- Pluggable decision backends: `DB_DECISION_BACKEND`, `register_backend()`, the `dbrowser.decision_backends` entry point group, and an offline `heuristic` backend. See `docs/pluggable-decision.md`.
- Finish verification (`DB_OPT_VERIFY_DONE`, default on): goals that change something need evidence on the page before the run is reported as finished. See `docs/finish-verification.md`.
- A real `dbrowser` command (`run`, `serve`, `mcp`, `doctor`, ...) and `dbrowser --version`.
- `dbrowser doctor`: checks the API key, Chromium, the extension, ports and (with `--online`) the Decisions API. See `docs/doctor.md`.
- Docker image (non-root, healthcheck) and a compose file bound to localhost. See `docs/docker.md`.
- Release automation: tag-driven GitHub release with wheel, sdist and extension zip; manual PyPI publish workflow. See `docs/releasing.md`.
- `examples/recipes` (extract, fill a form, parallel agents, price watch), a styled `examples/demo-shop`, and a 12-task shop benchmark (`bench/shop_tasks.jsonl`, `bench --site`).
- Multi-agent demo videos, README screenshots, logo, social preview image; `DB_RECORD_VIDEO_DIR`.
- Per-command timeouts with clear messages, `ruff` config, pre-commit config, Dependabot, docs site config.
- MIT license, contributing guide, security policy, code of conduct, issue and pull request templates.

### Fixed
- The agent no longer scrolls when a confident, visible element exists or the page has nothing below. This removed a scroll step and an LLM escalation from the demo shop run.
- Extension: several agents of one team starting at once created several tab groups (two separate races). Group and tile calls are now serialised.
- A reconnecting extension fails in-flight calls immediately instead of waiting out their timeout.

### Changed
- README rewritten for the first public release.
- The extension test no longer writes screenshots to a hard-coded path. Set `DB_TEST_SHOTS_DIR` to keep them.
- The extension is shipped inside the wheel as the `dbrowser_extension` package.

## [0.2.0] - 2026-12

First feature-complete private build: decision-first agent loop, replay cache, Chrome extension with side panel, MCP bridge,
approvals, workflows, schedules, extraction, dashboard, per-client tokens and rules, Docker and Windows installers.
