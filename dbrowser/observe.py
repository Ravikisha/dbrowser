"""Structured observation: compact one-line-per-element serialization and step-to-step diffs."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


def _strip_origin(href: str) -> str:
    h = href.split("#", 1)[0]
    if "://" in h:
        rest = h.split("://", 1)[1]
        h = "/" + rest.split("/", 1)[1] if "/" in rest else "/"
    return h


def short_href(href: str, named: bool) -> str:
    """Path plus short queries (ids, search terms); long tracking queries dropped; at most 48 chars."""
    path, _, query = _strip_origin(href).partition("?")
    if query and len(query) <= 24:
        path = f"{path}?{query}"
    if not path.strip("/?"):
        return "" if named else path
    return path[:48] + ("…" if len(path) > 48 else "")


def href_key(href: str) -> str:
    """Identity of a link target for de-duplication: tracking query strings ignored on long paths."""
    path, _, query = _strip_origin(href).partition("?")
    return path if len(path.strip("/")) > 12 else f"{path}?{query}"


@dataclass
class Element:
    id: int
    tag: str
    role: str
    name: str
    bbox: tuple[int, int, int, int]
    in_viewport: bool = True
    href: str | None = None
    input_type: str | None = None
    value: str | None = None
    placeholder: str | None = None
    options: list[str] | None = None
    checked: bool = False
    disabled: bool = False
    ctx: str | None = None  # surrounding row/card text for ambiguous names
    frame: int = 0  # iframe depth (0 = top document)
    cross_origin: bool = False
    vis: str | None = None  # visible text when it differs from the accessible name (aria-label); never sent to models

    @classmethod
    def from_raw(cls, d: dict) -> Element:
        return cls(
            id=d["id"],
            tag=d["tag"],
            role=d["role"],
            name=d.get("name", ""),
            bbox=tuple(d.get("bbox", (0, 0, 0, 0))),
            in_viewport=d.get("inViewport", True),
            href=d.get("href"),
            input_type=d.get("inputType"),
            value=d.get("value"),
            placeholder=d.get("placeholder"),
            options=d.get("options"),
            checked=d.get("checked", False),
            disabled=d.get("disabled", False),
            ctx=d.get("ctx"),
            frame=d.get("frame", 0),
            cross_origin=d.get("crossOrigin", False),
            vis=d.get("vis"),
        )

    def identity(self) -> dict | None:
        """What the page-side check compares at action time (see browser/identity.js). None for cross-origin frames."""
        if self.cross_origin:
            return None
        return {
            "tag": self.tag,
            "role": self.role,
            "name": self.name,
            "vis": self.vis or "",
            "href": self.href or "",
            "type": self.input_type or "",
        }

    @property
    def signature(self) -> str:
        """Identity that survives id renumbering (replay cache, workflows)."""
        return f"{self.role}|{self.name}|{self.ctx or ''}"

    @property
    def is_text_input(self) -> bool:
        return self.role in ("textbox", "searchbox") or (
            self.tag in ("input", "textarea")
            and (self.input_type or "text") not in ("checkbox", "radio", "submit", "button", "reset", "image")
        )

    @property
    def is_select(self) -> bool:
        return self.tag == "select"

    def line(self, short: bool = True) -> str:
        """`[12] button "Search"` plus only the attributes that matter.
        short: trim link URLs to a short path (long tracking query strings cost tokens and carry no meaning)."""
        parts = [f"[{self.id}] {self.role}"]
        if self.name:
            parts.append(f'"{self.name}"')
        if self.ctx:
            parts.append(f'ctx="{self.ctx}"')
        if self.href and not self.href.startswith("javascript"):
            h = short_href(self.href, bool(self.name)) if short else self.href
            if h:
                parts.append(f"href={h}")
        if self.placeholder and self.placeholder != self.name:
            parts.append(f'placeholder="{self.placeholder}"')
        if self.value:
            parts.append(f'value="{self.value}"')
        if self.options:
            parts.append("options=" + "|".join(self.options[:10]) + ("|…" if len(self.options) > 10 else ""))
        if self.checked:
            parts.append("(checked)")
        if self.disabled:
            parts.append("(disabled)")
        if not self.in_viewport:
            parts.append("(offscreen)")
        if self.cross_origin:
            parts.append("(cross-origin frame: contents not readable, use vision)")
        return " ".join(parts)


@dataclass
class Observation:
    url: str
    title: str
    headings: list[str]
    elements: list[Element]
    scroll_y: int = 0
    scroll_height: int = 0
    viewport: tuple[int, int] = (1280, 800)
    text_lines: list[str] = field(default_factory=list, repr=False)
    by_id: dict[int, Element] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.by_id = {e.id: e for e in self.elements}

    @classmethod
    def from_raw(cls, raw: dict) -> Observation:
        return cls(
            url=raw["url"],
            title=raw.get("title", ""),
            headings=raw.get("headings", []),
            elements=[Element.from_raw(e) for e in raw.get("elements", [])],
            scroll_y=raw.get("scrollY", 0),
            scroll_height=raw.get("scrollHeight", 0),
            viewport=tuple(raw.get("viewport", (1280, 800))),
            text_lines=raw.get("textLines", []),
        )

    def header(self) -> str:
        h = f"URL: {self.url}\nTitle: {self.title}"
        if self.headings:
            h += "\nHeadings: " + " | ".join(self.headings)
        more = self.scroll_height - (self.scroll_y + self.viewport[1])
        if more > 50:
            h += f"\n(page continues {more}px below)"
        return h

    def serialize(self, elements: list[Element] | None = None, short: bool = True) -> str:
        els = self.elements if elements is None else elements
        return self.header() + "\nElements:\n" + "\n".join(e.line(short) for e in els)

    def fingerprint(self) -> str:
        """State hash (roles+names+values+checked, no ids) for replay-cache keys."""
        sig = "\n".join(f"{e.signature}|{e.value or ''}|{int(e.checked)}" for e in self.elements)
        return hashlib.sha256(f"{self.url.split('#')[0]}\n{sig}".encode()).hexdigest()[:16]


def diff(prev: Observation | None, cur: Observation) -> str:
    """Compact change summary between two steps. Full serialize() when the document changed."""
    if prev is None or prev.url != cur.url:
        return "(new page)"
    old = {e.id: e.line() for e in prev.elements}
    new = {e.id: e.line() for e in cur.elements}
    added = [new[i] for i in new if i not in old]
    removed = [old[i] for i in old if i not in new]
    changed = [new[i] for i in new if i in old and old[i] != new[i]]
    names = {e.name for e in cur.elements}
    prev_text = set(prev.text_lines)
    new_text = [t for t in cur.text_lines if t not in prev_text and t not in names]
    if not (added or removed or changed or new_text):
        return "(no visible change)"
    out = []
    if added:
        out.append("+ " + "\n+ ".join(added[:15]) + (f"\n+ …{len(added) - 15} more" if len(added) > 15 else ""))
    if removed:
        out.append("- " + "\n- ".join(removed[:10]) + (f"\n- …{len(removed) - 10} more" if len(removed) > 10 else ""))
    if changed:
        out.append("~ " + "\n~ ".join(changed[:10]))
    if new_text:
        out.append("new text: " + "\nnew text: ".join(new_text[:6]))
    return "\n".join(out)
