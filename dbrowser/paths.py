"""Locate bundled resources (the Chrome extension) in a source checkout or an installed wheel."""

from __future__ import annotations

from pathlib import Path


def extension_dir() -> Path:
    """Folder holding the unpacked Chrome extension (manifest.json inside).

    A source checkout has it at <repo>/extension; a wheel ships it as the package ``dbrowser_extension``.
    """
    repo = Path(__file__).resolve().parent.parent / "extension"
    if (repo / "manifest.json").is_file():
        return repo
    try:
        import dbrowser_extension
    except ImportError:
        return repo
    return (
        Path(dbrowser_extension.__file__).resolve().parent
        if getattr(dbrowser_extension, "__file__", None)
        else Path(list(dbrowser_extension.__path__)[0])
    )
