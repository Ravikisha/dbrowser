"""Print the CHANGELOG.md section for a version (used by the release workflow).

    python scripts/release_notes.py v0.2.0 [CHANGELOG.md]

Falls back to the "Unreleased" section when the version has no heading of its own.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


def extract_notes(changelog: str, version: str) -> str:
    """Return the body of the `## [version]` section, else the `## [Unreleased]` body, else raise ValueError."""
    version = version.lstrip("v")
    for name in (re.escape(version), "Unreleased"):
        m = re.search(rf"^## \[{name}\][^\n]*\n(.*?)(?=^## \[|\Z)", changelog, re.S | re.M | re.I)
        if m and m.group(1).strip():
            return m.group(1).strip() + "\n"
    raise ValueError(f"no changelog notes for {version}")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    path = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent / "CHANGELOG.md"
    try:
        sys.stdout.write(extract_notes(path.read_text(encoding="utf-8"), argv[0]))
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
