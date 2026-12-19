"""Server-level features over HTTP: workflows, approvals, extraction, schedules + webhook, clients, rules, stats."""

import http.server
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from dbrowser.actions import Action
from dbrowser.decision import Answer, FakeDecisionClient
from dbrowser.generative import SLOT_PROMPT, FakeLLM
from dbrowser.server import create_app

from .fakes import with_overrides

GOAL = "Search for laptop and add Laptop Pro 14 to cart"


def fake_llm():
    def json_policy(prompt):
        if prompt.startswith(SLOT_PROMPT):
            return {"query": "laptop"} if "laptop" in prompt else {"query": "phone"}
        # extraction: echo product rows from the page text
        rows = [
            {"product": n, "price": "$999" if "Laptop" in n else "$599"}
            for n in ("Laptop Pro 14", "Laptop Air 13", "Phone X")
            if n in prompt
        ]
        return {"columns": ["product", "price"], "rows": rows}

    return FakeLLM(lambda p, s: Action("finish", answer="llm finished"), json_policy=json_policy)


def wait_job(c, jid, headers=None, until=("running",), timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        j = c.get(f"/tasks/{jid}", headers=headers or {}).json()
        if j["status"] not in until:
            return j
        time.sleep(0.2)
    raise AssertionError(f"job {jid} stuck: {j}")


@pytest.fixture
def client_app(cfg, site_url):
    cfg.show_actions = False
    app = create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm(), scheduler_tick_s=0.2)
    with TestClient(app) as c:
        yield c


def test_workflow_record_and_zero_cost_replay(client_app, site_url):
    c = client_app
    jid = c.post(
        "/tasks", json={"goal": GOAL, "start_url": f"{site_url}/index.html", "max_steps": 4, "browser": "playwright"}
    ).json()["id"]
    j = wait_job(c, jid)
    assert [s["action"]["kind"] for s in j["result"]["steps"]] == ["type", "click", "click", "click"]
    assert j["result"]["slots"] == {"query": "laptop"}  # pulled from the prompt
    assert j["steps"][0]["slot_key"] == "query"

    wf = c.post(f"/tasks/{jid}/save_workflow", json={"name": "buy laptop"}).json()
    assert [s["kind"] for s in wf["steps"]] == ["type", "click", "click", "click"]
    assert wf["steps"][2]["name"] == "Laptop Pro 14"
    assert c.get("/workflows").json()[0]["name"] == "buy laptop"

    rid = c.post(f"/workflows/{wf['id']}/run", json={"browser": "playwright"}).json()["id"]
    r = wait_job(c, rid)
    assert r["status"] == "finished", r
    assert all(s["action"]["source"] == "replay" for s in r["result"]["steps"])
    assert r["usage"].get("calls", 0) == 0  # zero model calls
    assert c.get("/workflows").json()[0]["runs"] == 1


def test_workflow_replay_with_new_values_falls_back_on_drift(client_app, site_url):
    c = client_app
    jid = c.post(
        "/tasks", json={"goal": GOAL, "start_url": f"{site_url}/index.html", "max_steps": 4, "browser": "playwright"}
    ).json()["id"]
    wait_job(c, jid)
    wf = c.post(f"/tasks/{jid}/save_workflow", json={"name": "buy"}).json()
    rid = c.post(f"/workflows/{wf['id']}/run", json={"browser": "playwright", "values": {"query": "phone"}}).json()["id"]
    r = wait_job(c, rid)
    steps = r["result"]["steps"]
    assert steps, r["result"]
    assert steps[0]["action"]["text"] == "phone"  # override used
    assert any("replay_drift" in (s.get("escalated") or "") for s in steps)  # "Laptop Pro 14" not in phone results


def test_approval_over_http(cfg, site_url):
    pay = Answer("choice", 0.9, choice="payment", probabilities={"payment": 0.9})
    app = create_app(cfg, FakeDecisionClient(with_overrides(risk_kind=pay)), fake_llm())
    with TestClient(app) as c:
        jid = c.post(
            "/tasks",
            json={
                "goal": "Add Laptop Pro 14 to cart",
                "browser": "playwright",
                "max_steps": 2,
                "start_url": f"{site_url}/product.html?name=Laptop%20Pro%2014",
            },
        ).json()["id"]
        j = wait_job(c, jid)
        assert j["status"] == "awaiting_approval"
        assert j["approval"]["title"].startswith("Confirm payment") and j["approval"]["options"] == ["approve", "reject"]
        assert c.post(f"/tasks/{jid}/approval", json={"decision": "continue"}).status_code == 400
        assert c.post(f"/tasks/{jid}/approval", json={"decision": "reject"}).json()["decision"] == "reject"
        j = wait_job(c, jid, until=("running", "awaiting_approval"))
        assert j["status"] == "rejected" and j["result"]["steps"][0]["approval"] == "payment:reject"
        assert c.post(f"/tasks/{jid}/approval", json={"decision": "approve"}).status_code == 409


def test_extract_endpoint_and_task_extract_csv(client_app, site_url):
    c = client_app
    d = c.post("/extract", json={"url": f"{site_url}/results.html?q=laptop", "instruction": "product names and prices"}).json()
    assert d["columns"] == ["product", "price"]
    assert [r["product"] for r in d["rows"]] == ["Laptop Pro 14", "Laptop Air 13"]
    assert d["csv"].splitlines()[0] == "product,price" and d["usage"]["llm_calls"] == 1

    jid = c.post(
        "/tasks",
        json={
            "goal": "Search for laptop",
            "start_url": f"{site_url}/index.html",
            "max_steps": 2,
            "browser": "playwright",
            "extract": "products and prices",
        },
    ).json()["id"]
    j = wait_job(c, jid)
    assert j["result"]["data"]["rows"], j["result"]
    csv_text = c.get(f"/tasks/{jid}/data.csv").text
    assert csv_text.startswith("product,price") and "Laptop Pro 14" in csv_text


class _Hook(http.server.BaseHTTPRequestHandler):
    got: list = []

    def do_POST(self):
        _Hook.got.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


def test_schedule_runs_notifies_and_webhook(client_app, site_url):
    c = client_app
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Hook)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    hook = f"http://127.0.0.1:{srv.server_address[1]}/hook"
    _Hook.got.clear()

    bad = c.post("/schedules", json={"name": "x", "goal": "y"})
    assert bad.status_code == 400  # needs a time rule
    s = c.post(
        "/schedules",
        json={
            "name": "laptop price",
            "goal": "Search for laptop",
            "browser": "playwright",
            "start_url": f"{site_url}/index.html",
            "every_minutes": 0.01,
            "extract": "products and prices",
            "notify": "always",
            "webhook": hook,
        },
    ).json()
    end = time.time() + 60
    while time.time() < end and len(c.get("/notifications").json()) < 2:
        time.sleep(0.3)
    notes = c.get("/notifications").json()
    assert len(notes) >= 2 and notes[0]["schedule"] == s["id"]
    assert "laptop price" in notes[0]["text"] and "Laptop Pro 14" in notes[0]["text"]
    assert _Hook.got and _Hook.got[0]["schedule"] == s["id"]
    hist = c.get("/schedules").json()[0]["history"]
    assert hist and hist[0]["status"] in ("finished", "max_steps")
    c.post(f"/schedules/{s['id']}/enable", json={"enabled": False})
    assert c.get("/schedules").json()[0]["enabled"] is False
    assert c.delete(f"/schedules/{s['id']}").json()["deleted"]
    srv.shutdown()


def test_daily_schedule_next_run():
    from dbrowser.scheduler import Schedule

    s = Schedule(name="d", goal="g", daily_at="07:30")
    nxt = s.compute_next(time.mktime((2026, 12, 9, 8, 0, 0, 0, 0, -1)))
    assert time.localtime(nxt)[:5] == (2026, 12, 10, 7, 30)
    nxt = s.compute_next(time.mktime((2026, 12, 9, 6, 0, 0, 0, 0, -1)))
    assert time.localtime(nxt)[:5] == (2026, 12, 9, 7, 30)


def test_clients_isolation_rules_and_stats(cfg, site_url):
    cfg.api_token = "admin-secret"
    app = create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm())
    A = {"x-db-token": "admin-secret"}
    with TestClient(app) as c:
        assert c.get("/tasks").status_code == 401
        acme = c.post("/admin/clients", json={"name": "acme"}, headers=A).json()
        beta = c.post("/admin/clients", json={"name": "beta", "rules": {"block": ["127.0.0.1"]}}, headers=A).json()
        HA, HB = {"x-db-token": acme["token"]}, {"x-db-token": beta["token"]}
        assert c.post("/admin/clients", json={"name": "evil"}, headers=HA).status_code == 403
        assert c.get("/health", headers=HA).json()["client"] == acme["id"]

        ja = c.post(
            "/tasks",
            headers=HA,
            json={"goal": GOAL, "start_url": f"{site_url}/index.html", "max_steps": 4, "browser": "playwright"},
        ).json()["id"]
        jb = c.post(
            "/tasks",
            headers=HB,
            json={"goal": GOAL, "start_url": f"{site_url}/index.html", "max_steps": 4, "browser": "playwright"},
        ).json()["id"]
        a = wait_job(c, ja, HA)
        b = wait_job(c, jb, HB)
        assert a["status"] in ("finished", "max_steps") and a["client"] == acme["id"]
        assert b["status"] == "blocked"  # beta's rules block this host
        assert c.get(f"/tasks/{ja}", headers=HB).status_code == 404  # isolation
        assert {t["id"] for t in c.get("/tasks", headers=HA).json()} == {ja}
        assert {t["id"] for t in c.get("/tasks", headers=A).json()} == {ja, jb}  # admin sees all

        assert c.put("/rules", headers=HA, json={"approve_hosts": ["127.0.0.1"]}).json()["approve_hosts"] == ["127.0.0.1"]
        assert c.get("/rules", headers=HA).json()["approve_hosts"] == ["127.0.0.1"]

        st_a = c.get("/stats", headers=HA).json()
        assert [r["client"] for r in st_a["clients"]] == [acme["id"]]
        assert st_a["clients"][0]["cheap_step_share"] == 1.0
        st_all = c.get("/stats", headers=A).json()
        assert {r["client"] for r in st_all["clients"]} == {acme["id"], beta["id"]}
        cal = c.get("/stats/calibration", headers=HA).json()
        assert cal["acted"] == 4 and cal["bins"] and cal["ece"] is not None
        assert c.get("/stats/calibration.csv", headers=HA).text.startswith("task_id,client,step,target_conf")
        assert "Decision 1 calibration" in c.get("/dashboard").text
        clients = c.get("/admin/clients", headers=A).json()
        assert {x["name"] for x in clients} >= {"local", "acme", "beta"}
        assert all("…" in x["token"] or x["token"] == "" for x in clients)  # tokens not leaked


def team_llm():
    from dbrowser.planner import MERGE_PROMPT, SPLIT_PROMPT

    split_head, merge_head = SPLIT_PROMPT.split("{")[0][:60], MERGE_PROMPT.split("{")[0][:60]

    def json_policy(prompt):
        if prompt.startswith(SLOT_PROMPT):
            return {"query": "phone"} if "phone" in prompt.lower() else {"query": "laptop"}
        if prompt.startswith(split_head):
            return {
                "tasks": [
                    {"goal": "Search for laptop and add Laptop Pro 14 to cart", "start_url": "", "collect": ""},
                    {"goal": "Search for phone and add Phone X to cart", "start_url": "", "collect": ""},
                ]
            }
        if prompt.startswith(merge_head):
            return {
                "answer": "Both items were added.",
                "columns": ["item", "status"],
                "rows": [{"item": "Laptop Pro 14", "status": "added"}, {"item": "Phone X", "status": "added"}],
            }
        return {}

    return FakeLLM(lambda p, s: Action("finish", answer="llm finished"), json_policy=json_policy)


def test_team_splits_runs_in_parallel_and_merges(cfg, site_url):
    app = create_app(cfg, FakeDecisionClient(with_overrides()), team_llm())
    with TestClient(app) as c:
        # route members to the local shop: no start_url from the planner -> default start; patch via one-per-line
        tid = c.post(
            "/teams", json={"goal": f"Add laptop and phone to the cart at {site_url}", "browser": "playwright", "mode": "auto"}
        ).json()["id"]
        end = time.time() + 90
        while time.time() < end:
            t = c.get(f"/teams/{tid}").json()
            if not t["live"]:
                break
            time.sleep(0.3)
        assert t["status"] == "finished", t
        assert len(t["plan"]) == 2 and len(t["members"]) == 2
        assert t["answer"] == "Both items were added."
        assert [r["item"] for r in t["data"]["rows"]] == ["Laptop Pro 14", "Phone X"]
        members = [c.get(f"/tasks/{m['id']}").json() for m in t["members"]]
        assert all(m["team"] == tid and m["mode"] == "auto" for m in members)
        assert t["usage"]["llm_calls"] >= 2  # split + merge (+ value extraction)


def test_team_one_task_per_line_needs_no_planner_call(cfg, site_url):
    llm = team_llm()
    app = create_app(cfg, FakeDecisionClient(with_overrides()), llm)
    with TestClient(app) as c:
        goal = "Search for laptop and add Laptop Pro 14 to cart\nSearch for phone and add Phone X to cart\nSearch for lamp"
        tid = c.post("/teams", json={"goal": goal, "browser": "playwright"}).json()["id"]
        end = time.time() + 90
        while time.time() < end:
            t = c.get(f"/teams/{tid}").json()
            if not t["live"]:
                break
            time.sleep(0.3)
        assert [p["goal"] for p in t["plan"]] == goal.splitlines()
        assert not any(p.startswith("Split the user's request") for p in llm.prompts)


def test_auto_agents_routes_with_decision1(cfg, site_url):
    app = create_app(cfg, FakeDecisionClient(with_overrides()), team_llm())
    with TestClient(app) as c:
        one = c.post(
            "/tasks",
            json={
                "goal": "Search for laptop",
                "start_url": f"{site_url}/index.html",
                "browser": "playwright",
                "agents": "auto",
                "max_steps": 2,
            },
        ).json()
        assert one["kind"] == "task"
        many = c.post(
            "/tasks", json={"goal": "Compare the laptop and the phone prices", "browser": "playwright", "agents": "auto"}
        ).json()
        assert many["kind"] == "team" and many["route"]["parallel"] >= 0.6
        lines = c.post(
            "/tasks", json={"goal": "Search for laptop\nSearch for phone", "browser": "playwright", "agents": "auto"}
        ).json()
        assert lines["kind"] == "team"  # several lines = several agents, no routing call needed
        forced = c.post("/tasks", json={"goal": "Search for laptop", "browser": "playwright", "agents": "many"}).json()
        assert forced["kind"] == "team"
