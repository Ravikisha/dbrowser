# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com), and the project uses
[Semantic Versioning](https://semver.org) once it leaves alpha.

## [Unreleased]

### Fixed
- The agent no longer scrolls when a confident, visible element exists or the page has nothing below. This removed a scroll step and an LLM escalation from the demo shop run.
- Extension: starting several agents of one team at once could create several tab groups. Group calls are now serialised per run.

### Changed
- README rewritten for the first public release.
- The extension test no longer writes screenshots to a hard-coded path. Set `DB_TEST_SHOTS_DIR` to keep them.

### Added
- Pluggable decision backends: `DB_DECISION_BACKEND`, `register_backend()`, the `dbrowser.decision_backends` entry point group, and an offline `heuristic` backend. See `docs/pluggable-decision.md`.
- Finish verification (`DB_OPT_VERIFY_DONE`, default on): goals that change something need evidence on the page before the run is reported as finished. See `docs/finish-verification.md`.
- Multi-agent demo videos (`docs/assets/team.*`, `tabs.*`) and `scripts/record_tabs_demo.py` to regenerate the tabs clip.
- Logo and social preview image (`docs/assets/`); the extension icons now use the new mark.
- `examples/demo-shop`, a styled static shop to try the agent on, and README demo GIF and screenshots.
- `DB_RECORD_VIDEO_DIR` records a video of each isolated task context.
- MIT license, contributing guide, security policy, code of conduct, issue and pull request templates, CI workflow.

## [0.2.0] - 2026-12

First feature-complete private build: decision-first agent loop, replay cache, Chrome extension with side panel, MCP bridge,
approvals, workflows, schedules, extraction, dashboard, per-client tokens and rules, Docker and Windows installers.
