# Benchmarks

This page says what was measured, how, and what it does not show.

## What this is not

It is not WebVoyager, WebArena or any other public web-agent benchmark. Those need live websites or large Docker environments, and a
fair run on them has not been done yet (it is on the roadmap). The numbers below come from a small suite on a local demo shop, so they
are reproducible and cost almost nothing, but they say little about how the agent does on the open web.

## Method

- **Tasks.** `bench/shop_tasks.jsonl`: 12 tasks on `examples/demo-shop` (search, open a product, add to cart, read a price, fill a
  form, a two-step cart flow). Each has a success check (URL contains, or page text contains). Price questions have no check and
  count as success when the run finishes.
- **Variants.**
  - `full`: dbrowser with every token-saving switch on.
  - `none`: the same decision-first loop with all the savings off.
  - `llm_only`: the large model decides every step (no Decision 1).
- **Runs.** 3 repeats of each task per variant, 108 runs, real models (Gemini Decision 1 and `gemini-3.5-flash-lite`), 19 December 2026.
  Each run starts a fresh headless browser and an empty replay cache.
- **Reproduce.**
  ```bash
  dbrowser bench bench/shop_tasks.jsonl --site examples/demo-shop --variants full,none,llm_only --repeat 3 --out results.csv
  ```
  The raw rows are in `bench/results/shop_final.csv`.

## Results

| Variant | Runs ok | Steps per task | Steps decided cheaply | Input tokens | Output tokens | Cost per task | Seconds per task |
|---|---|---|---|---|---|---|---|
| `full` | 36 / 36 | 2.0 | 86% | 2,441 | 45 | $0.00043 | 6.6 |
| `none` | 36 / 36 | 2.3 | 72% | 3,163 | 84 | $0.00064 | 6.1 |
| `llm_only` | 27 / 36 (9 quota errors) | 2.4 | 0% | 1,349 | 158 | $0.00080 | 12.8 (8.3 without the error runs) |

Per task, `full` costs about 33% less than `none` and about 46% less than `llm_only`. Both gaps come from asking the large model
for fewer decisions and fewer output tokens.

## How to read it

- **The `llm_only` success rate is not an accuracy number.** All 9 of its failures have status `error` and took 24 to 32 seconds.
  Re-running one of them (the sign-up task) afterwards reproduced the cause: the Gemini API answered `HTTP 429, You exceeded your
  current quota`, and after three failed calls in a row the agent gives up. The baseline makes by far the most large-model calls, so it
  hit the quota first. All 9 failed rows have the same signature (status `error`, three failed actions), but the per-row error text
  was not saved, so applying that cause to every row is an inference. Read the `llm_only` cost and speed as indicative, its success rate as invalid, and
  re-run it once the quota allows.
- **Time per task is noisy.** The `full` variant ran at 4.1 s per task in an earlier identical run and 6.6 s here, with the same
  success and similar cost. Cost and steps were stable between the runs; wall time depends on API latency and on what else the machine
  was doing.
- **Small and easy.** 12 tasks, one site, a layout the agent has seen in its own tests. A 100% pass rate here means "no regressions on
  this suite", not "reliable on the web".

## History

| Run | Variant | Success | Cost per task | Note |
|---|---|---|---|---|
| Before the core changes (`shop_before_core_changes.csv`, 2 repeats) | `full` | 24 / 24 | $0.00050 | 83% of steps decided cheaply |
| After the core changes, before the navigation fix (`shop_run1_before_nav_fix.csv`) | `full` | 35 / 36 | $0.00046 | one "open the Laptop Stand" run said finished on the wrong page |
| Final (`shop_final.csv`) | `full` | 36 / 36 | $0.00043 | the finish check now also covers "open X" goals |

The one failure in the middle row is why finish verification covers navigation goals as well as state-changing ones. After the fix,
15 of 15 repeats of the navigation tasks passed. That is a small sample, so it is evidence and not proof.

## Next

A WebVoyager or WebArena-subset run, with success rate and cost, published next to these numbers. Until then, treat the cost figures as
what the design can reach on easy pages.
