# Contributing to dbrowser

Thanks for helping. Bug reports, test cases, docs fixes and new ideas are all welcome.

## Quick setup

```bash
git clone https://github.com/Ravikisha/dbrowser.git && cd dbrowser
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]" ruff pre-commit
python -m playwright install chromium
pre-commit install            # ruff + formatting on every commit
python -m pytest -q
dbrowser doctor               # checks your setup if something doesn't work
```

Lint with `ruff check .` and format with `ruff format .`. `mypy` is configured (`mypy.ini`) and runs in CI as an advisory job, so new
code should not add type errors, but old ones will not block your pull request.

The tests are offline: a local test shop plus fake Decision 1 / LLM clients. You do **not** need a Gemini key to run them.
The extension tests start a real Chromium with the extension loaded. On a headless Linux machine run them under `xvfb-run`.

## Where to start

- Issues labelled **good first issue** are small and self-contained.
- Adding a test case for a page layout that fooled the agent is one of the most useful contributions. See `tests/` and
  `bench/*.jsonl` for the format.
- To try a decision backend without an API key, set `DB_DECISION_BACKEND=heuristic`. See the
  [decision backend guide](docs/pluggable-decision.md) and [backend tests](tests/test_decision_backends.py).
  Before adding a backend, open an issue so we can agree on the interface.

## Pull requests

1. Open an issue for anything bigger than a small fix, so we agree on the direction before you spend time.
2. Keep a PR to one change. Add or update tests. `python -m pytest -q` must pass.
3. If you change the side panel (`extension-ui/`), run `npm run build` and commit the updated `extension/panel/`
   (Manifest V3 cannot load remote code).
4. If you touch anything that decides, approves or acts, say in the PR how it behaves when the model is wrong.
   Safe failure matters more than speed here.
5. Update the README or `docs/` when behaviour changes.

## Ground rules

- Never commit secrets, browser profiles (`.profile/`), traces from logged-in sessions, or `.env`.
- Traces and screenshots can contain private page content. Remove it before attaching them to an issue.
- Be kind. See the [Code of Conduct](CODE_OF_CONDUCT.md).

## Reporting a security problem

Do not open a public issue. See [SECURITY.md](SECURITY.md).
