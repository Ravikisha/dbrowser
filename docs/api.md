# REST API

dbrowser ships a REST API (FastAPI) that exposes the same engine as the CLI:
background tasks, agent teams, structured extraction, schedules, and
workflows. This page shows how to call every endpoint with `curl`.

## Starting the server

```bash
dbrowser serve            # binds 127.0.0.1:8000
dbrowser serve --port 9000
```

The examples below use a `BASE_URL` variable so they work unchanged against
any host or port:

```bash
export BASE_URL=http://127.0.0.1:8000
```

## Authentication

If the `DB_API_TOKEN` environment variable is set when the server starts,
every request must send that token in the `x-db-token` header:

```bash
export DB_API_TOKEN=change-me   # set before `dbrowser serve`
curl -H "x-db-token: $DB_API_TOKEN" "$BASE_URL/health"
```

Requests with a missing or wrong token are rejected with `401`.

If `DB_API_TOKEN` is not set, the server runs in open mode: no header is
required. Open mode is convenient for local development, but anyone who can
reach the port can drive the browser, so set a token before exposing the
server beyond your own machine.

To keep the examples short, they define an `AUTH` array once and reuse it.
In open mode, set `AUTH=()` instead.

```bash
AUTH=(-H "x-db-token: $DB_API_TOKEN")
```

## Health

`GET /health` reports whether the server is up and which optional pieces are
configured:

```bash
curl "${AUTH[@]}" "$BASE_URL/health"
```

The response includes fields such as:

- `ok` — the server is accepting requests.
- `engine` / `model` — the decision engine and model in use.
- `api_key_configured` — whether the model API key is set. Without it,
  endpoints that need the model return `503`.
- `extension_bridge` — whether the Chrome extension bridge is connected.
- `tasks` — how many task records the server currently holds.

## Tasks

A task runs one natural-language goal in the background. Creating a task
returns immediately; poll the task until its `status` is no longer
`running`.

### Create a task

```bash
curl -X POST "${AUTH[@]}" -H "Content-Type: application/json" \
  -d '{"goal": "Find the price of the cheapest flight to Cairo", "start_url": "https://example.com", "max_steps": 25}' \
  "$BASE_URL/tasks"
```

Only `goal` is required. `start_url` and `max_steps` are optional. The
response is the task record, including its `id` and `status`. If no model
API key is configured, creation fails with `503`.

### List tasks

```bash
curl "${AUTH[@]}" "$BASE_URL/tasks"
```

Returns a JSON array of task records.

### Get a task

```bash
curl "${AUTH[@]}" "$BASE_URL/tasks/$TASK_ID"
```

The record carries the task `status` and, once finished, its `result`. An
unknown id returns `404`.

### Cancel a task

```bash
curl -X POST "${AUTH[@]}" "$BASE_URL/tasks/$TASK_ID/cancel"
```

Cancellation is cooperative: a running task stops at its next step boundary.

## Teams

A team run splits a goal across several sub-agents working in parallel and
merges their findings.

### Create a team run

```bash
curl -X POST "${AUTH[@]}" -H "Content-Type: application/json" \
  -d '{"goal": "Compare prices for the same laptop across three stores", "max_agents": 3}' \
  "$BASE_URL/teams"
```

`goal` is required. `max_agents` caps how many sub-agents may run (default
4, maximum 6). Like tasks, team creation returns `503` when no model API
key is configured, because there is no model to plan or run the sub-agents.

### Get a team run

```bash
curl "${AUTH[@]}" "$BASE_URL/teams/$TEAM_ID"
```

Poll until `status` is no longer `running`; the merged answer is in the
record's `result`.

### Cancel a team run

```bash
curl -X POST "${AUTH[@]}" "$BASE_URL/teams/$TEAM_ID/cancel"
```

## Extraction

`POST /extract` pulls structured rows out of a page. Give it an
`instruction` describing what to extract, the `columns` you want back, and
either a `url` to open or a `tab_id` for a tab the extension bridge already
controls:

```bash
curl -X POST "${AUTH[@]}" -H "Content-Type: application/json" \
  -d '{"instruction": "List every product with its price", "url": "https://example.com/products", "columns": ["name", "price"]}' \
  "$BASE_URL/extract"
```

```bash
curl -X POST "${AUTH[@]}" -H "Content-Type: application/json" \
  -d '{"instruction": "List every product with its price", "tab_id": 123, "columns": ["name", "price"]}' \
  "$BASE_URL/extract"
```

The response contains the extracted rows, keyed by the requested `columns`.
Extraction needs the model to read the page, so it returns `503` when no
model API key is configured.

## Schedules

A schedule runs a goal repeatedly, every `every_minutes` minutes (or daily
at an `at_time`).

### Create a schedule

```bash
curl -X POST "${AUTH[@]}" -H "Content-Type: application/json" \
  -d '{"name": "morning prices", "goal": "Check the price of X", "every_minutes": 60}' \
  "$BASE_URL/schedules"
```

The response includes the schedule `id`, whether it is `enabled`, and
`next_run` as a Unix timestamp (seconds) for the next automatic run.

### List schedules

```bash
curl "${AUTH[@]}" "$BASE_URL/schedules"
```

### Run a schedule now

```bash
curl -X POST "${AUTH[@]}" "$BASE_URL/schedules/$SCHEDULE_ID/run_now"
```

`run_now` waits for the run to finish before responding, so this call can
take as long as the underlying task. The response is the updated schedule
record, including the recomputed `next_run` timestamp.

### Enable or disable a schedule

```bash
curl -X POST "${AUTH[@]}" -H "Content-Type: application/json" \
  -d '{"enabled": false}' \
  "$BASE_URL/schedules/$SCHEDULE_ID/enable"
```

Send `{"enabled": true}` to re-enable it. A disabled schedule keeps its
record but does not fire automatically.

### Delete a schedule

```bash
curl -X DELETE "${AUTH[@]}" "$BASE_URL/schedules/$SCHEDULE_ID"
```

## Workflows

Workflows are saved, parameterised task templates. List and inspect the
ones available on the server, then run one with concrete `values`.

### List workflows

```bash
curl "${AUTH[@]}" "$BASE_URL/workflows"
```

### Get a workflow

```bash
curl "${AUTH[@]}" "$BASE_URL/workflows/$WORKFLOW_ID"
```

The record describes the workflow and the parameters it accepts.

### Run a workflow

```bash
curl -X POST "${AUTH[@]}" -H "Content-Type: application/json" \
  -d '{"values": {"city": "Cairo", "max_price": "300"}}' \
  "$BASE_URL/workflows/$WORKFLOW_ID/run"
```

`values` fills the workflow's parameters by name.

### Delete a workflow

```bash
curl -X DELETE "${AUTH[@]}" "$BASE_URL/workflows/$WORKFLOW_ID"
```

## Errors

- `401` — a token is configured and the `x-db-token` header is missing or
  wrong.
- `404` — the task, team, schedule, or workflow id does not exist.
- `503` — the endpoint needs the decision model but no API key is
  configured (task and team creation, extraction).

Error bodies follow the FastAPI convention: `{"detail": "..."}`.
