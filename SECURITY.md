# Security policy

dbrowser drives a real browser, can act inside logged-in sessions, and runs a local server. Please treat security reports seriously.

## Reporting a vulnerability

Use GitHub's private reporting: **Security** tab of this repository, then **Report a vulnerability**.
Please do not open a public issue for anything that could be exploited.

Include what you did, what you expected, what happened, and the version (see `pyproject.toml`). We aim to reply within a week.

## What is in scope

- The backend server (`dbrowser/server.py`): authentication, client isolation, anything reachable without a token
- The browser extension: permissions, message handling, anything a web page could use to control the agent
- Prompt injection that makes the agent skip an approval or leave the allowed hosts
- Secrets or private page content leaking into traces, logs or the dashboard

## Things to know when you run it

- Set `DB_API_TOKEN` if the server is reachable by anyone but you. `serve` refuses non-localhost hosts without one.
- The extension has the `<all_urls>` permission so it can operate any page you ask it to. Load it only in a browser profile you are happy to automate.
- Traces in `traces/` can contain page text. Keep them private and do not attach them to public issues unredacted.
- Payments are off unless a client's rules set `auto_payments: true`. Leave that off unless you understand the risk.
- Keep your `GEMINI_API_KEY` in `.env` (ignored by git), never in code or issues.

This is alpha software. There is no bug bounty.
