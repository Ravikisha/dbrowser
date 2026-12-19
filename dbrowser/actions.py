from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class Action:
    kind: str  # click | type | select | scroll | back | navigate | finish | ask_user | fail
    ref: int | None = None
    text: str | None = None
    submit: bool = False
    option: str | None = None
    url: str | None = None
    direction: str = "down"
    answer: str | None = None
    source: str = ""  # decision | llm | cache | guard
    confidence: float | None = None
    x: int | None = None  # click_xy / type_xy: 0-999 normalized screen coordinates (Computer Use)
    y: int | None = None

    def key(self) -> tuple:
        return (self.kind, self.ref, self.text, self.option, self.url, self.direction)

    def describe(self, label: str = "") -> str:
        k = self.kind
        tgt = f" [{self.ref}]{(' ' + label) if label else ''}" if self.ref is not None else ""
        if k == "type":
            return f'type{tgt} "{self.text}"' + (" +Enter" if self.submit else "")
        if k == "select":
            return f'select{tgt} "{self.option}"'
        if k == "scroll":
            return f"scroll {self.direction}"
        if k == "navigate":
            return f"navigate {self.url}"
        if k in ("finish", "ask_user", "fail"):
            return f"{k}: {self.answer or ''}".strip()
        return f"{k}{tgt}"

    def human(self, name: str = "") -> str:
        """Short plain-language caption for the on-page cursor."""
        tgt = f' "{name[:40]}"' if name else ""
        k = self.kind
        if k == "click":
            return f"Click{tgt}"
        if k == "type":
            return f'Type "{(self.text or "")[:40]}"'
        if k == "select":
            return f'Choose "{self.option}"'
        if k == "scroll":
            return f"Scroll {self.direction}"
        if k == "back":
            return "Go back"
        if k == "navigate":
            return f"Open {self.url}"
        if k == "click_xy":
            return "Click (seen on screen)"
        if k == "type_xy":
            return f'Type "{(self.text or "")[:40]}"'
        return k

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, False, "")}
