"""Run persistence, captcha handling, Computer Use, budgets, retry, labels, estimate, bench harness, host guard."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dbrowser import cli
from dbrowser.actions import Action
from dbrowser.agent import Agent, Task
from dbrowser.decision import Answer, FakeDecisionClient
from dbrowser.generative import FakeLLM, LLMResult, cu_to_action
from dbrowser.server import create_app

from .fakes import with_overrides
from .test_platform import fake_llm, wait_job

ROOT = Path(__file__).resolve().parent.parent


def no_llm(p, s):
    raise AssertionError("LLM should not be called")


def test_runs_survive_a_restart(cfg, site_url):
    body = {
        "goal": "Search for laptop and add Laptop Pro 14 to cart",
        "start_url": f"{site_url}/index.html",
        "max_steps": 4,
        "browser": "playwright",
    }
    with TestClient(create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm())) as c:
        jid = c.post("/tasks", json=body).json()["id"]
        first = wait_job(c, jid)
    with TestClient(create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm())) as c2:  # new process state
        again = c2.get(f"/tasks/{jid}").json()
        assert again["status"] == first["status"] and len(again["result"]["steps"]) == 4
        assert any(t["id"] == jid for t in c2.get("/tasks").json())


async def test_captcha_pauses_then_continues(driver, cfg, site_url):
    asked = []

    async def approver(req):
        asked.append((req["kind"], req["options"]))
        await driver.page.goto(f"{site_url}/product.html?name=Laptop%20Pro%2014")  # the user solved it
        return "continue"

    t = Task(
        goal="Add Laptop Pro 14 to cart",
        start_url=f"{site_url}/captcha.html",
        auto_slots=False,
        max_steps=4,
        success_text_contains="Added to cart: Laptop Pro 14",
    )
    res = await Agent(driver, FakeDecisionClient(with_overrides()), FakeLLM(no_llm), cfg, approver=approver).run(t)
    assert asked == [("captcha", ["continue", "reject"])] and res.status == "success"


async def test_captcha_in_auto_mode_stops(driver, cfg, site_url):
    t = Task(goal="Add Laptop Pro 14 to cart", start_url=f"{site_url}/captcha.html", auto_slots=False, max_steps=4, mode="auto")
    res = await Agent(driver, FakeDecisionClient(with_overrides()), FakeLLM(no_llm), cfg).run(t)
    assert res.status == "needs_user" and res.answer.startswith("Solve the captcha")


def test_computer_use_action_mapping():
    assert cu_to_action("click", {"x": 500, "y": 120, "intent": "press search"}).kind == "click_xy"
    a = cu_to_action("type_text_at", {"x": 10, "y": 20, "text": "hi", "press_enter": True})
    assert (a.kind, a.text, a.submit) == ("type_xy", "hi", True)
    assert cu_to_action("scroll_document", {"direction": "up"}).direction == "up"
    assert (
        cu_to_action(
            "click", {"x": 1, "y": 1, "safety_decision": {"decision": "require_confirmation", "explanation": "buys"}}
        ).kind
        == "ask_user"
    )


async def test_vision_step_uses_computer_use_coordinates(driver, cfg, site_url):
    await driver.goto(f"{site_url}/index.html")
    await driver.settle()
    box = await driver.page.locator("button[type=submit]").bounding_box()
    vw, vh = driver.page.viewport_size["width"], driver.page.viewport_size["height"]
    cx, cy = int((box["x"] + box["width"] / 2) / vw * 1000), int((box["y"] + box["height"] / 2) / vh * 1000)

    class CULLM(FakeLLM):
        async def computer_use_action(self, prompt, shot):
            assert shot is not None
            return LLMResult(Action("click_xy", x=cx, y=cy, source="llm"), 1000, 280, 0, 20)

    seen = []
    await driver.page.evaluate("document.querySelector('#f').addEventListener('submit', () => window.__clicked = 1)")
    llm = CULLM(lambda p, s: Action("finish", answer="x"))
    t = Task(goal="Press search", start_url=None, auto_slots=False, max_steps=1)
    vision = Answer("choice", 0.95, choice="vision")
    res = await Agent(driver, FakeDecisionClient(with_overrides(route=vision)), llm, cfg).run(t)
    seen.append(res.steps[0].action)
    assert seen[0]["kind"] == "click_xy"
    assert "results.html" in driver.page.url or await driver.page.evaluate("window.__clicked === 1")


def test_run_max_cost_overrides_environment_for_one_task(monkeypatch, site_url, tmp_path, capsys):
    monkeypatch.setenv("DB_MAX_TASK_COST", "0.25")
    monkeypatch.setenv("DB_TRACE_DIR", str(tmp_path / "traces"))
    monkeypatch.setenv("DB_PROFILE_DIR", "")
    monkeypatch.setenv("DB_OPT_CACHE", "0")
    monkeypatch.setattr("dbrowser.decision.create_backend", lambda cfg: FakeDecisionClient(with_overrides()))
    monkeypatch.setattr("dbrowser.generative.make_llm", lambda cfg: FakeLLM(no_llm))
    args = ["dbrowser", "run", "Search for laptop", f"{site_url}/index.html", "--slot", "query=laptop", "--max-steps", "2"]

    monkeypatch.setattr(sys, "argv", [*args, "--max-cost", "0.0000001"])
    cli.main()
    limited = json.loads(capsys.readouterr().out)
    assert limited["status"] == "budget" and len(limited["steps"]) == 1

    monkeypatch.setattr(sys, "argv", args)
    cli.main()
    default = json.loads(capsys.readouterr().out)
    assert default["status"] != "budget" and len(default["steps"]) == 2


@pytest.mark.parametrize("amount", ["-1", "0", "nan", "inf", "1e400"])
def test_run_rejects_invalid_max_cost(monkeypatch, capsys, amount):
    monkeypatch.setattr(sys, "argv", ["dbrowser", "run", "goal", "about:blank", "--max-cost", amount])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "positive finite" in capsys.readouterr().err


async def test_task_spending_limit(driver, cfg, site_url):
    cfg.max_task_cost_usd = 0.0000001
    t = Task(
        goal="Search for laptop", start_url=f"{site_url}/index.html", slots={"query": "laptop"}, auto_slots=False, max_steps=5
    )
    res = await Agent(driver, FakeDecisionClient(with_overrides()), FakeLLM(no_llm), cfg).run(t)
    assert res.status == "budget" and len(res.steps) == 1


def test_daily_budget_blocks_new_runs(cfg, site_url):
    with TestClient(create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm())) as c:
        jid = c.post(
            "/tasks",
            json={"goal": "Search for laptop", "start_url": f"{site_url}/index.html", "max_steps": 2, "browser": "playwright"},
        ).json()["id"]
        wait_job(c, jid)
        c.put("/rules", json={"daily_budget_usd": 0.0})
        r = c.post("/tasks", json={"goal": "again", "browser": "playwright"})
        assert r.status_code == 402 and "Daily budget" in r.text


def test_retry_from_here_labels_and_estimate(cfg, site_url):
    with TestClient(create_app(cfg, FakeDecisionClient(with_overrides()), fake_llm())) as c:
        jid = c.post(
            "/tasks",
            json={
                "goal": "Search for laptop and add Laptop Pro 14 to cart",
                "start_url": f"{site_url}/index.html",
                "max_steps": 2,
                "browser": "playwright",
            },
        ).json()["id"]
        j = wait_job(c, jid)
        assert j["status"] == "max_steps"
        assert j["estimate"]["screenshot_agent_usd"] > j["usage"]["cost_usd"]
        r = c.post(f"/tasks/{jid}/retry", json={}).json()
        assert "results.html" in r["start_url"]
        j2 = wait_job(c, r["id"])
        assert j2["result"]["steps"][0]["url"].startswith(f"{site_url}/results.html")
        assert c.post("/stats/label", json={"task_id": jid, "step": 0, "ok": False}).json()["ok"]
        csv_text = c.get("/stats/calibration.csv").text
        row = next(ln for ln in csv_text.splitlines() if ln.startswith(f"{jid},"))
        assert row.endswith(",False,True")  # human label overrides the proxy


async def test_bench_harness_runs_variants(tmp_path, cfg):
    from dbrowser.bench import run_bench, summarize

    rows = await run_bench(
        str(ROOT / "bench" / "local_tasks.jsonl"),
        ["full", "llm_only"],
        1,
        str(tmp_path / "r.csv"),
        decision=FakeDecisionClient(with_overrides()),
        llm=fake_llm(),
        cfg=cfg,
    )
    assert {r["variant"] for r in rows} == {"full", "llm_only"} and len(rows) == 10
    full = [r for r in rows if r["variant"] == "full"]
    llm_only = [r for r in rows if r["variant"] == "llm_only"]
    assert sum(r["decision_calls"] for r in llm_only) == 0
    assert sum(r["success"] for r in full) >= 2
    assert (tmp_path / "r.csv").exists() and "llm_only" in summarize(rows)


def test_refuses_network_serving_without_token():
    r = subprocess.run(
        [sys.executable, "-m", "dbrowser.cli", "serve", "--host", "0.0.0.0"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        env={**__import__("os").environ, "DB_API_TOKEN": ""},
    )
    assert r.returncode != 0 and "Refusing to serve" in (r.stderr + r.stdout)


def test_run_max_cost_not_a_number_says_so(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["dbrowser", "run", "goal", "about:blank", "--max-cost", "abc"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "not a number" in err and "_max_cost" not in err
