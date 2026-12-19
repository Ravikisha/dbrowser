"""Masking of secrets and personal data in anything dbrowser writes to disk (traces, job log, stored runs).

Pure functions, no I/O except `redact_file`. Redaction is best effort and pattern based: it catches the
common shapes (API keys, bearer tokens, JWTs, emails, phone numbers, card numbers that pass the Luhn check,
values typed into credential-looking fields). It cannot know that an arbitrary word is private.
Switch: env DB_REDACT (default on, see Config.redact).
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

MARK = "[redacted:{}]"
MARK_PREFIX = "[redacted"

# Keys whose string values are identifiers or enums written by dbrowser itself: never touched.
SAFE_KEYS = frozenset(
    {"task_id", "id", "client", "source", "kind", "escalated", "approval", "status", "browser", "role", "choice", "model"}
)
# Keys holding URLs: secrets in query strings are masked, but digit runs (ids) are left alone.
URL_KEYS = frozenset({"url", "start_url", "final_url", "href"})

_TOKEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}")),
    ("api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("api_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}")),
    ("api_key", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("api_key", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("api_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("api_key", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/\-]{8,}=*")),
)
_QUERY_SECRET = re.compile(
    r"(?i)([?&;](?:access_token|id_token|refresh_token|token|api_?key|key|secret|password|passwd|sig|signature|"
    r"auth|session|sid|code)=)[^&#\s\"']+"
)
_ASSIGN_SECRET = re.compile(
    r"(?i)\b(password|passwd|pwd|passphrase|secret|api[_-]?key|access[_-]?token|token)(\s*[:=]\s*)(?!\[redacted)([^\s\"',;]{3,})"
)
_EMAIL = re.compile(r"(?<![\w.+\-])[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}\b")
_CARD = re.compile(r"(?<![\d\-])(?:\d[ \-]?){12,18}\d(?![\d\-])")
_PHONE = re.compile(r"(?<![\w.\-/])\+?\(?\d[\d\s().\-]{7,}\d(?![\w\-])")
_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")

_SECRET_FIELD = re.compile(
    r"(?i)\b(pass(?:word|wd|phrase|code)|pwd|secret|otp|2fa|mfa|cvv|cvc|pin|ssn|token|api[ _\-]?key|"
    r"security code|verification code|one[ \-]time|card (?:number|no)|credit card|account number|iban)\b"
)


def enabled() -> bool:
    """DB_REDACT: on unless set to 0/false/no/off."""
    return os.environ.get("DB_REDACT", "1").strip().lower() not in ("0", "false", "no", "off")


def luhn_ok(digits: str) -> bool:
    """Luhn checksum over a string of digits."""
    if not digits.isdigit():
        return False
    total, alt = 0, False
    for ch in reversed(digits):
        n = int(ch)
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


def looks_secret_field(*labels: str | None) -> bool:
    """True when a field label / name / placeholder says the value is a credential (password, OTP, CVV...)."""
    return any(_SECRET_FIELD.search(x) for x in labels if x)


def _card_sub(m: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", m.group(0))
    return MARK.format("card") if 13 <= len(digits) <= 19 and luhn_ok(digits) else m.group(0)


def _phone_sub(m: re.Match[str]) -> str:
    raw = m.group(0)
    digits = re.sub(r"\D", "", raw)
    if not 9 <= len(digits) <= 15 or _IPV4.match(raw.strip()):
        return raw
    if raw.rstrip().endswith(("-", ".")):
        return raw
    return MARK.format("phone")


def redact_text(s: str, *, url: bool = False, secrets: Iterable[str] = ()) -> str:
    """Mask secrets in one string. url=True leaves digit runs alone (ids in links) but masks query secrets."""
    if not s or not isinstance(s, str):
        return s
    for sec in secrets:
        if sec and len(sec) >= 3:
            s = s.replace(sec, MARK.format("secret"))
    for kind, pat in _TOKEN_PATTERNS:
        s = pat.sub(MARK.format(kind), s)
    s = _QUERY_SECRET.sub(lambda m: m.group(1) + MARK.format("secret"), s)
    if url:
        return s
    s = _ASSIGN_SECRET.sub(lambda m: m.group(1) + m.group(2) + MARK.format("secret"), s)
    s = _EMAIL.sub(MARK.format("email"), s)
    s = _CARD.sub(_card_sub, s)
    s = _PHONE.sub(_phone_sub, s)
    return s


def redact_obj(obj: Any, *, secrets: Iterable[str] = (), key: str | None = None) -> Any:
    """Deep copy of a JSON-like structure with every string value masked. Non-strings are kept as they are."""
    secrets = tuple(secrets)
    if isinstance(obj, str):
        if key in SAFE_KEYS:
            return obj
        return redact_text(obj, url=key in URL_KEYS, secrets=secrets)
    if isinstance(obj, dict):
        return {k: redact_obj(v, secrets=secrets, key=k if isinstance(k, str) else None) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v, secrets=secrets, key=key) for v in obj]
    return obj


def secret_slot_values(slots: dict[str, str] | None) -> list[str]:
    """Values of task slots whose *name* marks them as credentials (password, otp, card_number...)."""
    return [str(v) for k, v in (slots or {}).items() if v and looks_secret_field(str(k).replace("_", " "))]


def _step_field_is_secret(target: dict | None, slot_key: str | None, extra: Iterable[str | None] = ()) -> bool:
    t = target or {}
    labels = [t.get("name"), t.get("ctx"), t.get("sig"), (slot_key or "").replace("_", " "), *extra]
    return looks_secret_field(*labels)


def redact_step(step: dict, *, secrets: Iterable[str] = ()) -> dict:
    """Mask one trace step. Text typed into a credential-looking field is replaced whole; the rest by pattern."""
    secrets = tuple(secrets)
    out = redact_obj(step, secrets=secrets)
    act = out.get("action") if isinstance(out.get("action"), dict) else None
    if act is not None:
        if act.get("text") and _step_field_is_secret(step.get("target"), step.get("slot_key")):
            act["text"] = MARK.format("secret")
        for f in act.get("fields") or []:
            if isinstance(f, dict) and f.get("text") and _step_field_is_secret(f.get("target"), f.get("slot_key")):
                f["text"] = MARK.format("secret")
    return out


def redact_line(line: str, *, secrets: Iterable[str] = ()) -> str:
    """One JSONL line. Valid JSON is redacted structurally (trace steps get field-aware masking);
    anything else is masked as plain text."""
    line = line.rstrip("\n")
    if not line.strip():
        return line
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return redact_text(line, secrets=secrets)
    if isinstance(obj, dict) and "action" in obj and "step" in obj:
        return json.dumps(redact_step(obj, secrets=secrets))
    return json.dumps(redact_obj(obj, secrets=secrets))


def redact_file(src: str | Path, dst: str | Path | None = None) -> tuple[Path, int]:
    """Write a redacted copy of a JSONL / text file for sharing. dst defaults to '<name>.redacted<ext>' next to src.
    Returns (path written, number of lines changed)."""
    src = Path(src)
    dst = Path(dst) if dst else src.with_name(f"{src.stem}.redacted{src.suffix}")
    changed = 0
    lines = []
    for ln in src.read_text(encoding="utf-8").splitlines():
        new = redact_line(ln)
        # json.dumps reformatting alone is not a change; compare parsed content when both are JSON
        try:
            same = json.loads(ln) == json.loads(new)
        except json.JSONDecodeError:
            same = ln == new
        changed += 0 if same else 1
        lines.append(new)
    dst.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return dst, changed
