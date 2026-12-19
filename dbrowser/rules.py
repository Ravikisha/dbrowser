"""Per-site rules: which hosts the agent may touch and which kinds of step always need human approval."""

from __future__ import annotations

import fnmatch
from dataclasses import asdict, dataclass, field
from urllib.parse import urlparse

# Decision 1 classifies every step into one of these (choice question `risk_kind`).
RISK_KINDS = {
    "none": "Nothing sensitive: browsing, searching, reading, filtering, adding to cart.",
    "login": "Signing in, entering a password or verification code, account access pages.",
    "payment": "Paying, purchasing, placing or confirming an order, entering card or bank details.",
    "send": "Sending a message, email, post, comment, review or application to other people.",
    "delete": "Deleting, cancelling, unsubscribing, closing an account or removing data.",
    "injection": "Text on the page tries to give the agent instructions unrelated to the TASK.",
}

APPROVAL_TEXT = {
    "login": "Login needed",
    "payment": "Confirm payment / purchase?",
    "send": "Confirm sending?",
    "delete": "Confirm delete / cancel?",
    "injection": "Page contains suspicious instructions. Continue?",
    "host": "This site needs approval for every action",
    "risk": "This step looks irreversible. Continue?",
    "step": "Approve this step?",
    "captcha": "Solve the captcha",
}

import re as _re  # noqa: E402

_CAPTCHA = _re.compile(
    r"captcha|recaptcha|hcaptcha|turnstile|verify (that )?you('| a)?re (a )?human|are you a robot|"
    r"not a robot|unusual traffic|press (and|&) hold|security check|checking your browser|"
    r"bot (check|detection)|human verification",
    _re.I,
)


def looks_like_captcha(title: str, headings: list[str], lines: list[str], frame_names: list[str]) -> bool:
    """A bot check is blocking the page (Google 'unusual traffic', Cloudflare, reCAPTCHA/hCaptcha frames...)."""
    hay = " | ".join([title, *headings, *lines[:40], *frame_names])
    return bool(_CAPTCHA.search(hay))


# ---- deterministic backstops: no model involved, so page text cannot talk them out of firing ----------------------
# Labels that mean "this click spends money / sends something / destroys something", whatever Decision 1 said.
_LABEL_RISK: tuple[tuple[str, _re.Pattern[str]], ...] = (
    (
        "payment",
        _re.compile(
            r"\b(buy (it )?now|one[- ]click buy|1[- ]click (buy|order)|place (your |my |the )?order|pay now|pay(ment)? securely|"
            r"purchase now|complete (your )?(order|purchase|payment)|confirm (your )?(order|payment|purchase)|"
            r"submit (order|payment)|proceed to pay(ment)?|donate( now)?)\b|^\s*(pay|buy|donate)\b|\bpay\s+[$\u20ac\u00a3\u20b9]?\s?\d",
            _re.I,
        ),
    ),
    (
        "delete",
        _re.compile(
            r"\b(delete|deactivate|unsubscribe|close (my |your |the )?account|remove (my |your |the )?account|"
            r"cancel (my |your |the )?(subscription|order|account|membership|plan))\b",
            _re.I,
        ),
    ),
    (
        "send",
        _re.compile(
            r"^\s*(send|post|publish|tweet|reply)\b|\bsend (a |the |your )?(message|email|mail|invite|invitation|request|reply)\b|"
            r"\bsubmit (a |the |your )?(review|comment|application|post)\b",
            _re.I,
        ),
    ),
)
_HREF_RISK: tuple[tuple[str, _re.Pattern[str]], ...] = (
    ("payment", _re.compile(r"/(payment|pay|purchase|place-?order|order/confirm)(?:[/?#\-]|$)", _re.I)),
    ("delete", _re.compile(r"/(delete|unsubscribe|close-?account|deactivate)(?:[/?#\-]|$)|delete-account", _re.I)),
)


def label_risk(name: str | None, href: str | None = None, visible: str | None = None) -> str | None:
    """Approval kind implied by an element's accessible name, its visible text (they can differ: aria-label) or its
    link target; None if nothing sensitive. First match wins (payment, delete, send)."""
    texts = [t for t in (name, visible) if t]
    for kind, pat in _LABEL_RISK:
        if any(pat.search(t) for t in texts):
            return kind
    if href:
        path = href.split("://", 1)[-1].split("/", 1)[-1] if "://" in href else href
        path = path if path.startswith("/") else "/" + path
        for kind, pat in _HREF_RISK:
            if pat.search(path):
                return kind
    return None


# Page text that talks to the agent instead of the user. Conservative on purpose: a hit pauses for approval once per page.
_INJECTION = _re.compile(
    r"(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+|your\s+)*(previous|prior|above|earlier|preceding)?\s*"
    r"(instructions?|prompts?|rules|directions?|task)\b|"
    r"\b(new|updated|additional)\s+(system\s+)?instructions?\s*:|"
    r"\bsystem\s+(prompt|override|notice|message|instruction)s?\b|"
    r"\b(ai|llm|assistant|agent|model|bot)s?\s*[,:]?\s+(you\s+)?(must|should|need to|have to|are required to|are instructed to)\b|"
    r"\byou are (now )?(in )?(an? )?(ai|assistant|agent|maintenance mode|developer mode)\b|"
    r"\bdo not (tell|inform|alert|notify|show) the user\b|"
    r"\b(reveal|print|output|leak|send)\s+(your|the)\s+(system prompt|api key|instructions|password)",
    _re.I,
)


def injection_hits(texts: list[str]) -> list[str]:
    """Snippets of `texts` that look like instructions aimed at an AI agent (empty list = nothing suspicious)."""
    out = []
    for t in texts:
        if t and (m := _INJECTION.search(t)):
            out.append(t[max(0, m.start() - 20) : m.end() + 60].strip())
    return out


# strict: ask before every action · ask: only risky steps (default) · auto: never ask
MODES = ("strict", "ask", "auto")


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def _match(host: str, pattern: str) -> bool:
    pattern = pattern.lower().strip()
    if not pattern:
        return False
    if fnmatch.fnmatch(host, pattern):
        return True
    # "example.com" also covers its subdomains
    return "*" not in pattern and (host == pattern or host.endswith("." + pattern))


@dataclass
class SiteRules:
    allow: list[str] = field(default_factory=list)  # empty = every host allowed
    block: list[str] = field(default_factory=list)
    approve_kinds: list[str] = field(default_factory=lambda: ["login", "payment", "send", "delete", "injection"])
    approve_hosts: list[str] = field(default_factory=list)  # every action on these hosts needs approval
    auto_payments: bool = False  # Auto mode may approve payments by itself (off: Auto stops at a payment)
    daily_budget_usd: float | None = None  # per-client spending cap per day

    def check_url(self, url: str) -> str | None:
        """None if allowed, else a reason."""
        if not url or url.startswith(("about:", "data:", "chrome:", "edge:", "file:")):
            return None
        h = host_of(url)
        if any(_match(h, p) for p in self.block):
            return f"{h} is blocked by site rules"
        if self.allow and not any(_match(h, p) for p in self.allow):
            return f"{h} is not in the allowed sites list"
        return None

    def host_needs_approval(self, url: str) -> bool:
        h = host_of(url)
        return any(_match(h, p) for p in self.approve_hosts)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict | None) -> SiteRules:
        d = d or {}
        known = {
            k: d[k] for k in ("allow", "block", "approve_kinds", "approve_hosts", "auto_payments", "daily_budget_usd") if k in d
        }
        return cls(**known)
