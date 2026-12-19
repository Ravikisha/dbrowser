import time

from fastapi.testclient import TestClient

from dbrowser.decision import FakeDecisionClient
from dbrowser.generative import FakeLLM
from dbrowser.server import create_app

from .fakes import heuristic_policy


def test_http_api_runs_batch_in_parallel(cfg, site_url):
    app = create_app(cfg, FakeDecisionClient(heuristic_policy), FakeLLM(lambda p, s: None), max_contexts=3)
    body = {
        "goal": "Search for laptop and add Laptop Pro 14 to cart",
        "start_url": f"{site_url}/index.html",
        "slots": {"query": "laptop"},
        "max_steps": 4,
    }
    with TestClient(app) as c:
        assert c.get("/health").json()["ok"]
        ids = [j["id"] for j in c.post("/tasks/batch", json=[body] * 3).json()]
        deadline = time.time() + 60
        while time.time() < deadline:
            jobs = [c.get(f"/tasks/{i}").json() for i in ids]
            if all(j["status"] != "running" for j in jobs):
                break
            time.sleep(0.3)
        for j in jobs:
            # No oracle over HTTP: the agent runs its 4 steps (type, click, click, click) and stops.
            r = j["result"]
            assert [s["action"]["kind"] for s in r["steps"]] == ["type", "click", "click", "click"], r
            assert r["usage"].get("llm_calls", 0) == 0
            assert all(s["action"]["source"] in ("decision", "cache") for s in r["steps"])
        assert len(c.get("/tasks").json()) == 3
        assert c.get("/tasks/nope").status_code == 404
