# Recipes

Small, copy-paste scripts that drive a running backend over HTTP. They use only the standard library.

| Script | What it shows |
|---|---|
| `extract_prices.py` | turn a page into CSV rows |
| `fill_form.py` | fill and submit a form with values you pass in |
| `parallel_cart.py` | three agents working at the same time (a team) |
| `watch_price.py` | a schedule that pings a webhook when a value changes |

Start the demo shop and the backend first:

```bash
python -m http.server 8080 --directory examples/demo-shop &
python -m dbrowser.cli serve &
python examples/recipes/parallel_cart.py
```

If the backend needs a token, set `DB_API_TOKEN` in the environment. Use `DB_SERVER` to point at another host.

## Pages that stop and ask

Try `checkout.html` in the demo shop instead of `signup.html`. The agent fills the form, then pauses on "Place order": the risk
check treats it as a payment, and unattended runs never pay. The run ends with status `needs_user` (or `awaiting_approval` in `ask`
mode, where you can approve it from the side panel, the console, or `POST /tasks/<id>/approval`). That is intended.
