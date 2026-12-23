# Pluggable decision backends

dbrowser asks a small decision model one cheap question per step ("which element next?", "is the task done?",
"is this risky?") and only calls a large generative model when the answer is not confident. The decision model is
a plain interface, so you can swap Gemini Decision 1 for a local model, another provider, or a rule engine.

## The interface

```python
class DecisionBackend(Protocol):
    model: str                                   # name shown in traces and the cost ledger

    async def decide(self, inputs: list[dict], questions: dict[str, Question]) -> DecisionResponse: ...
```

- `inputs`: content blocks. `{"type": "text", "text": ...}` always, `{"type": "image", ...}` only when vision is used.
  The first text block holds the task, known values, history, the change since the last step and the page.
- `questions`: name -> `Question(type, instructions, criteria)`. Types:
  - `choice`: `criteria` maps option keys to descriptions. Answer with `choice` (a key), `confidence` (probability of the
    winner) and `probabilities` (key -> probability). The agent also uses the gap between the top two probabilities.
  - `noul` (yes/no): answer with `yes` = P(yes) and `confidence`.
  - `score`: answer with `score`.
- Return a `DecisionResponse(answers={name: Answer}, input_tokens=..., image_tokens=..., latency_ms=...)`.
  Token counts feed the cost ledger (priced at `Prices.decision_input`); report 0 for free local backends.

Questions the agent sends today: `target` (which element), `done`, `risk`, `risk_kind`, `route`, `slot` (which known
value to type), `answer`, plus follow-ups `option` (dropdown) and `f<id>` (one per field when filling a form).
A backend may skip any question it cannot answer. Missing answers are treated as "not confident" and the agent
escalates to the generative model instead of guessing.

## Selecting a backend

```bash
DB_DECISION_BACKEND=gemini      # default, needs GEMINI_API_KEY
DB_DECISION_BACKEND=claude      # built in, uses Claude Code and its login
DB_DECISION_BACKEND=heuristic   # built in, pure Python, no API key, no network
```

An unknown name fails fast and lists what is available. Without `GEMINI_API_KEY` there is no generative fallback
either, so low-confidence steps end the run with an error that says so.

## Registering your own

In code:

```python
from dbrowser.decision import register_backend
register_backend("mine", lambda cfg: MyBackend(cfg))
```

As a plugin package, through an entry point (the value is a factory `cfg -> backend`):

```toml
[project.entry-points."dbrowser.decision_backends"]
mine = "my_package.backend:make_backend"
```

## Example: a tiny custom backend

```python
from dbrowser.decision import Answer, DecisionResponse, register_backend


class FirstButton:
    """Always picks the first button, says 'not done', never risky. A toy, but a complete backend."""

    model = "first-button"

    async def decide(self, inputs, questions):
        answers = {}
        for name, q in questions.items():
            if q.type == "noul":
                answers[name] = Answer("noul", 0.9, yes=0.0)
            elif name == "target":
                buttons = [k for k, v in q.criteria.items() if " button " in f" {v} "]
                pick = buttons[0] if buttons else "none"
                answers[name] = Answer("choice", 0.9, choice=pick, probabilities={pick: 0.9})
            elif name == "route":
                answers[name] = Answer("choice", 0.9, choice="act", probabilities={"act": 0.9})
        return DecisionResponse(answers=answers, input_tokens=0)


register_backend("first-button", lambda cfg: FirstButton())
```

Run it with `DB_DECISION_BACKEND=first-button python -m dbrowser.cli run "..." https://example.com` after importing
the module that registers it (or ship it as an entry point so it is found automatically).

## The built-in `claude` backend

`DB_DECISION_BACKEND=claude` answers the questions with Claude Code (the `claude` command and the login it already has), so no
Gemini key is needed. `DB_LLM_BACKEND=claude` does the same for the fallback model. The two are independent, so you can mix them
with Gemini. `DB_CLAUDE_MODEL` (default `haiku`) is used for decisions, `DB_CLAUDE_LLM_MODEL` (default `sonnet`) for the fallback,
`DB_CLAUDE_TIMEOUT` (default 90) is the limit per call in seconds, and `DB_CLAUDE_BIN` points at the program when it is not on PATH.

Every call runs without built-in tools, MCP servers, settings or hooks, in an empty folder, because page text is untrusted. Its confidence is the
model's own estimate, not a calibrated probability like Decision 1's. A call takes a few seconds and counts against your Claude
allowance; the cost ledger shows $0.

## The built-in `heuristic` backend

`dbrowser/heuristic.py` scores each candidate by lexical overlap between the goal, the known values and the element
text, using the same stemming as `dbrowser/rank.py`. It prefers empty text fields while there is a value left to
type, the submit button right after typing, and avoids repeating a click. It flags payment, delete and send buttons
as risky and calls a task done when the page shows a confirmation that shares words with the goal. It is weaker than a
trained model, so expect more mistakes on unfamiliar sites, but it is free, deterministic and a good starting point for
writing your own.
