"""dbrowser doctor: pass and fail paths with monkeypatching, plus the online check against a local fake server."""

import http.server
import json
import socket
import threading

import pytest

from dbrowser import doctor
from dbrowser.doctor import FAIL, PASS, WARN


def test_python_check(monkeypatch):
    assert doctor.check_python().status == PASS
    monkeypatch.setattr(doctor.sys, "version_info", (3, 9, 0, "final", 0))
    assert doctor.check_python().status == FAIL


def test_packages_check(monkeypatch):
    assert doctor.check_packages().status == PASS
    real = doctor.importlib.util.find_spec
    monkeypatch.setattr(doctor.importlib.util, "find_spec", lambda m: None if m == "mcp" else real(m))
    r = doctor.check_packages()
    assert r.status == FAIL and "mcp" in r.detail and r.hint


def test_api_key_never_printed(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "x" * 39)
    r = doctor.check_api_key()
    assert r.status == PASS and r.detail == "set (39 chars)" and "xxx" not in r.detail
    monkeypatch.delenv("GEMINI_API_KEY")
    r = doctor.check_api_key()
    assert r.status == FAIL and r.hint


def test_chromium_paths(monkeypatch, tmp_path):
    class FakeChromium:
        executable_path = str(tmp_path / "missing" / "chrome.exe")

    class FakePW:
        chromium = FakeChromium()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    import playwright.sync_api as sa

    monkeypatch.setattr(sa, "sync_playwright", lambda: FakePW())
    r = doctor.check_chromium()
    assert r.status == FAIL and "playwright install" in r.hint
    exe = tmp_path / "chrome.exe"
    exe.write_text("x")
    FakeChromium.executable_path = str(exe)
    assert doctor.check_chromium(launch=False).status == PASS
    monkeypatch.setattr(doctor, "_launch_chromium", lambda: "1.2.3")
    assert "1.2.3" in doctor.check_chromium().detail

    def boom():
        raise RuntimeError("no display")

    monkeypatch.setattr(doctor, "_launch_chromium", boom)
    assert doctor.check_chromium().status == FAIL


def test_extension_check(monkeypatch, tmp_path):
    assert doctor.check_extension().status == PASS
    import dbrowser.paths as paths

    monkeypatch.setattr(paths, "extension_dir", lambda: tmp_path)
    assert doctor.check_extension().status == FAIL  # no manifest
    (tmp_path / "manifest.json").write_text("{not json")
    assert doctor.check_extension().status == FAIL
    (tmp_path / "manifest.json").write_text(
        json.dumps({"manifest_version": 3, "version": "1", "background": {"service_worker": "bg.js"}})
    )
    r = doctor.check_extension()
    assert r.status == FAIL and "bg.js" in r.detail
    (tmp_path / "bg.js").write_text("//")
    assert doctor.check_extension().status == PASS


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_port_free_and_busy():
    assert doctor.check_port(_free_port()).status == PASS

    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(404)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert doctor.check_port(srv.server_address[1]).status == WARN
    finally:
        srv.shutdown()


def test_port_with_backend_running():
    class Health(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"ok": true}'
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Health)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r = doctor.check_port(srv.server_address[1])
        assert r.status == PASS and "running" in r.detail
    finally:
        srv.shutdown()


def test_env_file(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("A=1")
    assert doctor.check_env_file().status == PASS


def test_token_check(monkeypatch):
    monkeypatch.delenv("DB_API_TOKEN", raising=False)
    assert doctor.check_token("127.0.0.1").status == PASS
    r = doctor.check_token("0.0.0.0")
    assert r.status == FAIL and "DB_API_TOKEN" in r.hint
    monkeypatch.setenv("DB_API_TOKEN", "secret-token-value")
    r = doctor.check_token("0.0.0.0")
    assert r.status == PASS and "secret" not in r.detail


class _Decisions(http.server.BaseHTTPRequestHandler):
    status = 200

    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length", 0)))
        body = json.dumps(
            {
                "answers": {
                    "target": {"type": "choice", "confidence": 0.9, "choice": "e2"},
                    "done": {"type": "noul", "noul": 0.1, "confidence": 0.9},
                },
                "usage": {"total_input_tokens": 42},
            }
            if self.status == 200
            else {"error": "denied"}
        ).encode()
        self.send_response(self.status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def decisions_server(monkeypatch):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Decisions)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("DB_API_BASE", f"http://127.0.0.1:{srv.server_address[1]}")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    yield _Decisions
    _Decisions.status = 200
    srv.shutdown()


def test_decisions_api_ok(decisions_server):
    r = doctor.check_decisions_api()
    assert r.status == PASS and "42 input tokens" in r.detail


def test_decisions_api_error(decisions_server):
    decisions_server.status = 403
    r = doctor.check_decisions_api()
    assert r.status == FAIL and "403" in r.detail and "test-key" not in r.detail


def test_decisions_api_needs_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert doctor.check_decisions_api().status == FAIL


def _stub_all(monkeypatch, status=PASS):
    for name in ("check_python", "check_packages", "check_api_key", "check_extension", "check_env_file"):
        monkeypatch.setattr(doctor, name, lambda n=name: doctor.Result(n, status, "stub"))
    monkeypatch.setattr(doctor, "check_chromium", lambda launch=True: doctor.Result("chromium", PASS, "stub"))
    monkeypatch.setattr(doctor, "check_port", lambda p, h: doctor.Result("port", PASS, "stub"))
    monkeypatch.setattr(doctor, "check_token", lambda h: doctor.Result("token", PASS, "stub"))


def test_online_only_when_requested(monkeypatch):
    _stub_all(monkeypatch)
    called = []
    monkeypatch.setattr(doctor, "check_decisions_api", lambda: called.append(1) or doctor.Result("decisions api", PASS, "ok"))
    assert len(doctor.run_checks()) == 8 and not called
    assert len(doctor.run_checks(online=True)) == 9 and called


def test_exit_code_and_json(monkeypatch, capsys):
    _stub_all(monkeypatch)
    assert doctor.main(as_json=True) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True and len(data["checks"]) == 8
    _stub_all(monkeypatch, status=FAIL)
    assert doctor.main() == 1
    out = capsys.readouterr().out
    assert "[FAIL]" in out and "failed" in out
    _stub_all(monkeypatch, status=WARN)
    assert doctor.main() == 0
