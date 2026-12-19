# Finish verification

A model can say "done" too early: a decision model that sees a product page may answer "the task is complete" for
"add it to the cart" before the button was clicked. dbrowser checks such claims before it reports a task as finished.

## When it applies

Only to goals that ask for something to change on the site (add, submit, send, book, buy, save, delete, sign up and
similar verbs). "Find the price of X" style goals are not checked.

## What counts as evidence

1. Free: the page changed after the last committing action (click, select, navigate, Enter in a field):
   new text, changed elements, or a new page that itself reads like a confirmation ("added", "thank you", "saved").
   Only typing into a field is not evidence. Scrolling does not erase earlier evidence.
2. Otherwise one cheap Decision question ("does the page show that the last action took effect?"), with no screenshot.

If neither holds, the "finished" claim is ignored and the agent keeps working. A generative model that answers
`finish` is handled the same way (the step is logged as `verify_rejected`). To avoid endless loops a claim is
accepted after two rejections in one run.

The outcome is written to the trace: `decision.verify` holds `by` (`page_changed`, `decision`, `cap`, `error`), and
`rejected: true` when a claim was turned down.

## Switch

`DB_OPT_VERIFY_DONE=0` disables the check (default `1`). The common case costs nothing: when the click that finishes the
task changes the page, no extra model call or step is made.
