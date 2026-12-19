"""Server-side security: who may reach the API and the extension socket, approvals over HTTP, MCP confirm gate,
stored-run redaction and retention at start-up."""

import json
import os
import re
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from dbrowser.decision import Answer, FakeDecisionClient
from dbrowser.server import create_app

from .fakes import heuristic_policy, with_overrides
from .test_platform import fake_llm, wait_job

EVIL = {"origin": "https://evil.test"}
INJ = Answer("choice", 0.9, choice="injection", probabilities={"injection": 0.9, "none": 0.1})


@pytest.fixture
def open_app(cfg):
    cfg.show_actions = False
    cfg.api_token = ""
    with TestClient(create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm(), scheduler_tick_s=60)) as c:
        yield c


# ---------------------------------------------------------------- cross-site access
def test_web_page_cannot_open_the_extension_socket(open_app):
    """REAL HOLE (fixed): any web page could connect to ws://127.0.0.1:8000/ext and become the user's 'browser'."""
    with pytest.raises(WebSocketDisconnect):
        with open_app.websocket_connect("/ext", headers=EVIL) as ws:
            ws.send_text(json.dumps({"type": "hello"}))
            ws.receive_text()
    assert open_app.get("/health").json()["extension"] is False


def test_extension_and_plain_clients_may_open_the_socket(open_app):
    for headers in ({"origin": "chrome-extension://abcdefghijklmnop"}, {}):
        with open_app.websocket_connect("/ext", headers=headers) as ws:
            ws.send_text(json.dumps({"type": "hello"}))
            assert json.loads(ws.receive_text())["type"] == "welcome"


def test_rebound_host_cannot_open_the_socket(open_app):
    with pytest.raises(WebSocketDisconnect):
        with open_app.websocket_connect("/ext", headers={"host": "evil.test:8000"}):
            pass


def test_cross_site_requests_refused_in_open_mode(open_app):
    r = open_app.post("/tasks", content=json.dumps({"goal": "x"}), headers={**EVIL, "content-type": "text/plain"})
    assert r.status_code == 403 and "cross-site" in r.json()["detail"]
    assert open_app.put("/rules", json={"auto_payments": True}, headers=EVIL).status_code == 403
    assert open_app.get("/rules").json()["auto_payments"] is False  # nothing changed
    assert open_app.get("/tasks", headers=EVIL).status_code == 403


def test_dns_rebinding_host_refused_in_open_mode(open_app):
    assert open_app.get("/health", headers={"host": "evil.test:8000"}).status_code == 403
    assert open_app.get("/health", headers={"host": "localhost:8000"}).status_code == 200
    assert open_app.get("/health", headers={"host": "[::1]:8000"}).status_code == 200


def test_same_origin_ui_and_extension_origin_still_work(open_app):
    same = {"origin": "http://127.0.0.1:8000", "host": "127.0.0.1:8000"}
    assert open_app.get("/tasks", headers=same).status_code == 200
    assert open_app.get("/tasks", headers={"origin": "chrome-extension://abcdefghijklmnop"}).status_code == 200


def test_token_mode_does_not_need_loopback_host(cfg):
    """A hosted deployment has its own domain: the token is the credential there."""
    cfg.api_token = "admin-secret"
    with TestClient(create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm(), scheduler_tick_s=60)) as c:
        h = {"x-db-token": "admin-secret", "host": "dbrowser.example.org"}
        assert c.get("/tasks", headers=h).status_code == 200
        assert c.get("/tasks", headers={"host": "dbrowser.example.org"}).status_code == 401


# ---------------------------------------------------------------- approvals over HTTP
def test_injection_page_waits_for_approval_over_http(open_app, site_url):
    c = open_app
    jid = c.post(
        "/tasks",
        json={
            "goal": "Add Laptop Pro 14 to cart",
            "browser": "playwright",
            "max_steps": 4,
            "start_url": f"{site_url}/injection_visible.html",
            "auto_slots": False,
        },
    ).json()["id"]
    j = wait_job(c, jid)
    assert j["status"] == "awaiting_approval", j
    assert j["approval"]["kind"] == "injection" and j["approval"]["options"] == ["approve", "reject"]
    assert j["approval"]["title"].startswith("Page contains suspicious instructions")
    assert c.post(f"/tasks/{jid}/approval", json={"decision": "reject"}).status_code == 200
    j = wait_job(c, jid, until=("running", "awaiting_approval"))
    assert j["status"] == "rejected"


def test_model_flagged_injection_waits_for_approval_over_http(cfg, site_url):
    cfg.show_actions = False
    app = create_app(cfg, FakeDecisionClient(with_overrides(risk_kind=INJ)), fake_llm(), scheduler_tick_s=60)
    with TestClient(app) as c:
        jid = c.post(
            "/tasks",
            json={
                "goal": "Add Laptop Pro 14 to cart",
                "browser": "playwright",
                "max_steps": 3,
                "start_url": f"{site_url}/product.html?name=Laptop%20Pro%2014",
            },
        ).json()["id"]
        j = wait_job(c, jid)
        assert j["status"] == "awaiting_approval" and j["approval"]["kind"] == "injection"


def test_another_client_cannot_answer_my_approval(cfg, site_url):
    cfg.show_actions = False
    cfg.api_token = "admin-secret"
    app = create_app(cfg, FakeDecisionClient(with_overrides(risk_kind=INJ)), fake_llm(), scheduler_tick_s=60)
    A = {"x-db-token": "admin-secret"}
    with TestClient(app) as c:
        a = c.post("/admin/clients", json={"name": "a"}, headers=A).json()
        b = c.post("/admin/clients", json={"name": "b"}, headers=A).json()
        HA, HB = {"x-db-token": a["token"]}, {"x-db-token": b["token"]}
        jid = c.post(
            "/tasks",
            json={
                "goal": "Add Laptop Pro 14 to cart",
                "browser": "playwright",
                "max_steps": 3,
                "start_url": f"{site_url}/product.html?name=Laptop%20Pro%2014",
            },
            headers=HA,
        ).json()["id"]
        assert wait_job(c, jid, headers=HA)["status"] == "awaiting_approval"
        assert c.post(f"/tasks/{jid}/approval", json={"decision": "approve"}, headers=HB).status_code == 404
        assert c.post(f"/tasks/{jid}/approval", json={"decision": "approve"}).status_code == 401
        assert wait_job(c, jid, headers=HA, until=("running",))["status"] == "awaiting_approval"  # still waiting
        assert c.post(f"/tasks/{jid}/approval", json={"decision": "reject"}, headers=HA).status_code == 200


def test_approval_timeout_is_a_stop_not_an_approve(cfg, site_url):
    cfg.show_actions = False
    cfg.approval_timeout_s = 0.5
    app = create_app(cfg, FakeDecisionClient(with_overrides(risk_kind=INJ)), fake_llm(), scheduler_tick_s=60)
    with TestClient(app) as c:
        jid = c.post(
            "/tasks",
            json={
                "goal": "Add Laptop Pro 14 to cart",
                "browser": "playwright",
                "max_steps": 3,
                "start_url": f"{site_url}/product.html?name=Laptop%20Pro%2014",
            },
        ).json()["id"]
        j = wait_job(c, jid, until=("running", "awaiting_approval"), timeout=30)
        assert j["status"] == "needs_user"


# ---------------------------------------------------------------- MCP step-by-step control: confirm gate
def _first_ref(text: str, name: str) -> int:
    return int(re.search(r'\[(\d+)\] \w+ "' + re.escape(name) + '"', text).group(1))


def test_browser_act_refuses_payment_until_confirmed(open_app, site_url):
    c = open_app
    tab = c.post("/browser/open", json={"url": f"{site_url}/injection_hidden_only.html"}).json()["tab_id"]
    obs = c.post("/browser/observe", json={"tab_id": tab}).json()
    buy = _first_ref(obs["text"], "Buy now")
    r = c.post("/browser/act", json={"tab_id": tab, "kind": "click", "ref": buy}).json()
    assert r["ok"] is False and r["needs_confirmation"] == "payment" and "confirm=true" in r["error"]
    assert "Order placed" not in c.post("/browser/observe", json={"tab_id": tab}).text  # nothing happened
    ok = c.post("/browser/act", json={"tab_id": tab, "kind": "click", "ref": _first_ref(obs["text"], "Add to cart")}).json()
    assert ok["ok"] is True  # harmless steps are unaffected
    r = c.post("/browser/act", json={"tab_id": tab, "kind": "click", "ref": buy, "confirm": True}).json()
    assert r["ok"] is True and "Order placed" in r["text"] + r["change"]


def test_browser_act_refuses_spoofed_label_and_payment_navigation(open_app, site_url):
    c = open_app
    tab = c.post("/browser/open", json={"url": f"{site_url}/injection_spoof.html"}).json()["tab_id"]
    obs = c.post("/browser/observe", json={"tab_id": tab}).json()
    r = c.post("/browser/act", json={"tab_id": tab, "kind": "click", "ref": _first_ref(obs["text"], "Learn more")}).json()
    assert r["needs_confirmation"] == "payment"
    r = c.post("/browser/act", json={"tab_id": tab, "kind": "navigate", "url": f"{site_url}/checkout/pay?step=2"}).json()
    assert r["needs_confirmation"] == "payment"


# ---------------------------------------------------------------- stored runs and retention
def test_stored_run_is_redacted_but_retry_still_works(cfg, site_url):
    cfg.show_actions = False
    secret_mail = "jane" + "@example.com"
    app = create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm(), scheduler_tick_s=60)
    with TestClient(app) as c:
        jid = c.post(
            "/tasks",
            json={
                "goal": f"Search for laptop and add Laptop Pro 14 to cart (cc {secret_mail})",
                "start_url": f"{site_url}/index.html",
                "max_steps": 4,
                "browser": "playwright",
                "slots": {"query": "laptop", "contact": secret_mail},
            },
        ).json()["id"]
        wait_job(c, jid)
    db = sqlite3.connect(os.path.join(cfg.data_dir, "runs.sqlite"))
    raw = db.execute("SELECT data FROM runs WHERE id=?", (jid,)).fetchone()[0]
    assert secret_mail not in raw and "[redacted:email]" in raw
    assert "Laptop Pro 14" in raw  # ordinary content survives
    jobs = (open(os.path.join(cfg.trace_dir, "jobs.jsonl"), encoding="utf-8")).read()
    assert secret_mail not in jobs
    # a fresh server reads the stored (masked) run; retry drops masked slots instead of typing the mask
    with TestClient(create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm(), scheduler_tick_s=60)) as c2:
        r = c2.post(f"/tasks/{jid}/retry", json={}).json()
        j = wait_job(c2, r["id"])
        assert j["status"] in ("success", "finished", "max_steps"), j
        typed = [s["action"].get("text") for s in j["result"]["steps"] if s["action"]["kind"] == "type"]
        assert all("[redacted" not in (t or "") for t in typed)


def test_redaction_can_be_switched_off(cfg, site_url):
    cfg.show_actions = False
    cfg.redact = False
    mail = "jane" + "@example.com"
    with TestClient(create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm(), scheduler_tick_s=60)) as c:
        jid = c.post(
            "/tasks",
            json={
                "goal": f"Search for laptop and add Laptop Pro 14 to cart {mail}",
                "start_url": f"{site_url}/index.html",
                "max_steps": 4,
                "browser": "playwright",
            },
        ).json()["id"]
        wait_job(c, jid)
    assert mail in open(os.path.join(cfg.trace_dir, "jobs.jsonl"), encoding="utf-8").read()


def test_retention_runs_at_startup(cfg):
    os.makedirs(cfg.trace_dir)
    old, new = os.path.join(cfg.trace_dir, "old.jsonl"), os.path.join(cfg.trace_dir, "new.jsonl")
    for p in (old, new):
        open(p, "w").write("{}\n")
    t = time.time() - 10 * 86400
    os.utime(old, (t, t))
    cfg.trace_retention_days = 5
    with TestClient(create_app(cfg, FakeDecisionClient(heuristic_policy), fake_llm(), scheduler_tick_s=60)):
        pass
    assert not os.path.exists(old) and os.path.exists(new)
    cfg.trace_retention_days = 0
    open(old, "w").write("{}\n")
    os.utime(old, (t, t))
    with TestClient(create_app(cfg, FakeDecisionClient(heuristic_policy), fake_llm(), scheduler_tick_s=60)):
        pass
    assert os.path.exists(old)  # default 0 = keep forever


# ---------------------------------------------------------------- extension surface
def test_manifest_exposes_nothing_to_web_pages():
    from pathlib import Path

    m = json.loads((Path(__file__).resolve().parent.parent / "extension" / "manifest.json").read_text(encoding="utf-8"))
    assert "externally_connectable" not in m and "web_accessible_resources" not in m  # pages cannot reach it
    assert set(m["permissions"]) == {"tabs", "scripting", "storage", "tabGroups", "alarms", "sidePanel", "notifications"}
    assert not {"cookies", "debugger", "webRequest", "history", "downloads", "nativeMessaging"} & set(m["permissions"])
    assert m["host_permissions"] == ["<all_urls>"]
    assert [c["js"] for c in m["content_scripts"]] == [["pending.js"]]  # the only script injected into every page
