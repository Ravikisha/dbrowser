"""Packaging: version sync, CLI entry point, release notes script, bundled extension."""

import importlib.util
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import dbrowser
from dbrowser import cli
from dbrowser.paths import extension_dir

ROOT = Path(__file__).resolve().parent.parent


def _load_release_notes():
    spec = importlib.util.spec_from_file_location("release_notes", ROOT / "scripts" / "release_notes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_version_matches_pyproject():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert dbrowser.__version__ == meta["project"]["version"]


def test_entry_point_declared():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert meta["project"]["scripts"]["dbrowser"] == "dbrowser.cli:main"
    assert callable(cli.main)


def test_get_version_fallback(monkeypatch):
    import importlib.metadata as md

    def boom(name):
        raise md.PackageNotFoundError(name)

    monkeypatch.setattr(md, "version", boom)
    assert cli.get_version() == dbrowser.__version__


def test_cli_version_and_help():
    env_cwd = str(ROOT)
    out = subprocess.run([sys.executable, "-m", "dbrowser.cli", "--version"], capture_output=True, text=True, cwd=env_cwd)
    assert out.returncode == 0 and out.stdout.startswith("dbrowser ")
    out = subprocess.run([sys.executable, "-m", "dbrowser.cli", "--help"], capture_output=True, text=True, cwd=env_cwd)
    assert "examples:" in out.stdout and "doctor" in out.stdout


def test_extension_dir_has_valid_manifest():
    m = json.loads((extension_dir() / "manifest.json").read_text(encoding="utf-8"))
    assert m["manifest_version"] == 3


def test_package_extension_zip(tmp_path, monkeypatch):
    zpath = Path(cli.package_extension())
    try:
        import zipfile

        names = zipfile.ZipFile(zpath).namelist()
        assert "manifest.json" in names and "bg.js" in names
    finally:
        zpath.unlink(missing_ok=True)


def test_dist_is_gitignored():
    assert re.search(r"^dist/$", (ROOT / ".gitignore").read_text(encoding="utf-8"), re.M)


CHANGELOG = """# Changelog

## [Unreleased]

### Added
- upcoming thing

## [0.3.0] - 2027-01

### Fixed
- three fix

## [0.2.0] - 2026-12

First build.
"""


def test_release_notes_picks_section():
    rn = _load_release_notes()
    assert rn.extract_notes(CHANGELOG, "v0.3.0") == "### Fixed\n- three fix\n"
    assert rn.extract_notes(CHANGELOG, "0.2.0") == "First build.\n"


def test_release_notes_falls_back_to_unreleased():
    rn = _load_release_notes()
    assert "upcoming thing" in rn.extract_notes(CHANGELOG, "v9.9.9")


def test_release_notes_missing_raises():
    rn = _load_release_notes()
    with pytest.raises(ValueError):
        rn.extract_notes("# Changelog\n", "v1.0.0")


def test_release_notes_cli(tmp_path, capsys):
    rn = _load_release_notes()
    f = tmp_path / "CHANGELOG.md"
    f.write_text(CHANGELOG, encoding="utf-8")
    assert rn.main(["v0.3.0", str(f)]) == 0
    assert "three fix" in capsys.readouterr().out
    assert rn.main([]) == 2
    f.write_text("# nothing\n", encoding="utf-8")
    assert rn.main(["v1.0.0", str(f)]) == 1


def test_dockerfile_is_sane():
    d = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "python:3.12-slim" in d and "USER app" in d and "HEALTHCHECK" in d and "/health" in d
    assert 'ENTRYPOINT ["dbrowser"]' in d and "0.0.0.0" in d and "DB_API_TOKEN" in d


def test_compose_binds_localhost_and_uses_env_file():
    c = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "127.0.0.1:8000:8000" in c and "env_file" in c and "/data" in c


def test_serve_refuses_public_host_without_token(monkeypatch):
    monkeypatch.delenv("DB_API_TOKEN", raising=False)
    monkeypatch.setattr(sys, "argv", ["dbrowser", "serve", "--host", "0.0.0.0"])
    with pytest.raises(SystemExit) as e:
        cli.main()
    assert "DB_API_TOKEN" in str(e.value)


def test_workflows_exist_and_pypi_is_manual_only():
    yaml = pytest.importorskip("yaml")
    wf = ROOT / ".github" / "workflows"
    for name in ("docker.yml", "release.yml", "pypi.yml"):
        assert (wf / name).is_file()
    pypi = yaml.safe_load((wf / "pypi.yml").read_text(encoding="utf-8"))
    triggers = pypi.get("on", pypi.get(True))
    assert list(triggers) == ["workflow_dispatch"]
    assert "ghcr.io/ravikisha/dbrowser" in (wf / "docker.yml").read_text(encoding="utf-8")
