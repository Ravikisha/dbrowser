"""Guard for the "finished" claim: before a task that should change something is reported as done, look for
evidence that the last action actually took effect (new page, new text, changed elements)."""

from __future__ import annotations

import re

from .actions import Action

# Goals that ask for a state change (as opposed to "find / read / compare" goals).
_STATE_GOAL = re.compile(
    r"\b(add|adds|added|submit|send|post|book|buy|order|purchase|pay|subscribe|sign\s?up|register|save|delete|remove|"
    r"create|apply|check\s?out|checkout|upload|publish|reply|comment|fill|enter|update|change|install|cancel|"
    r"reserve|schedule|log\s?in|sign\s?in|set|select|choose|confirm)\b",
    re.I,
)

# "Open X / go to X" goals: finished only once the browser actually moved to a new page.
_NAV_GOAL = re.compile(r"\b(open|go\s+to|navigate\s+to|visit|take\s+me\s+to|head\s+to|load)\b", re.I)

# Actions that can commit a change. A plain `type` (no Enter) only fills a field, so it proves nothing.
_COMMITTING = {"click", "select", "navigate", "click_xy", "fill_many"}
_NON_ACTIONS = {"scroll", "wait", "wait_user", "back", "finish", "ask_user", "fail", "none"}


def implies_state_change(goal: str) -> bool:
    """True when the goal asks for something to be done on the site, so 'finished' needs evidence."""
    return bool(_STATE_GOAL.search(goal or ""))


def implies_navigation(goal: str) -> bool:
    """True for "open / go to / visit" goals that are not already state-changing goals."""
    g = goal or ""
    return bool(_NAV_GOAL.search(g)) and not _STATE_GOAL.search(g)


def is_committing(a: Action) -> bool:
    return a.kind in _COMMITTING or (a.kind in ("type", "type_xy") and a.submit)


_CONFIRM = re.compile(
    r"\b(added|success|successful|successfully|thank you|thanks|confirmed|confirmation|saved|"
    r"submitted|sent|placed|subscribed|registered|created|updated|booked|done|completed)\b",
    re.I,
)


def looks_confirmed(obs) -> bool:
    """The page itself says something happened (title, headings or text mention a confirmation)."""
    hay = " | ".join([obs.title, *obs.headings, *obs.text_lines[:60]])
    return bool(_CONFIRM.search(hay))


def update_evidence(prev_evidence: bool, last_action: Action | None, change: str, obs=None, navigation: bool = False) -> bool:
    """Evidence flag after observing the page that followed `last_action`.
    Scrolling and waiting leave it unchanged; any other action replaces it. A change on the same page (new text,
    changed elements) counts. Landing on a new page only counts when that page reads like a confirmation:
    merely opening a product page is not proof that the item was added."""
    if last_action is None or last_action.kind in _NON_ACTIONS:
        return prev_evidence
    if not is_committing(last_action) or change == "(no visible change)":
        return False
    if change == "(new page)":
        if navigation:  # for "open X" goals, getting there is the whole point
            return True
        return obs is not None and looks_confirmed(obs)
    return True
