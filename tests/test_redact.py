"""Trace redaction, retention and the CLI. All secrets below are fake and built from pieces so scanners stay quiet."""

import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from dbrowser import redact
from dbrowser.agent import Agent, Task
from dbrowser.decision import FakeDecisionClient
from dbrowser.generative import FakeLLM
from dbrowser.ledger import Ledger
from dbrowser.retention import prune
from dbrowser.stats import append_job, calibration_rows, load_jobs, reliability, summarize_jobs

from .fakes import heuristic_policy

GKEY = "AIza" + "Sy" + "A" * 33
SK = "sk-" + "proj-" + "b" * 30
GH = "ghp_" + "c" * 36
JWT = "eyJ" + "hbGciOiJIUzI1NiJ9" + "." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0" + "." + "dBjftJeZ4CVPmB92K27uhbUJU1p1r_wW1gFWFOEjXk"
CARD = "4111" + " 1111 " + "1111 1111"  # Luhn-valid test number
NOT_CARD = "4111 1111 1111 1112"  # fails Luhn


@pytest.mark.parametrize("secret", [GKEY, SK, GH, JWT, "Bearer " + "q" * 24, "AKIA" + "A" * 16])
def test_tokens_masked(secret):
    out = redact.redact_text(f"key is {secret} ok")
    assert secret not in out and "[redacted:" in out and out.startswith("key is ") and out.endswith(" ok")


def test_email_phone_card():
    out = redact.redact_text(f"mail jane.doe+x@example.co.uk, call +91 98765 43210 or (415) 555-2671, card {CARD}.")
    assert "jane.doe" not in out and "98765" not in out and "555-2671" not in out and "4111" not in out
    assert out.count("[redacted:") == 4


def test_luhn_gate_and_false_positives():
    assert redact.luhn_ok("4111111111111111") and not redact.luhn_ok("4111111111111112")
    assert redact.redact_text(f"order {NOT_CARD}") == f"order {NOT_CARD}"  # fails Luhn: left alone
    # things that look numeric but are not private
    keep = "Price $1,299.00 on 2026-12-19, v1.2.3, ip 192.168.100.100, item 12345, rated 4.5/5"
    assert redact.redact_text(keep) == keep


def test_urls_keep_ids_but_mask_query_secrets():
    u = "https://x.test/item/1234567890?id=1234567890&access_token=abcdef123456&q=laptop"
    out = redact.redact_text(u, url=True)
    assert "1234567890?id=1234567890" in out and "abcdef123456" not in out and "q=laptop" in out


def test_assignment_style_secret():
    out = redact.redact_text("password: hunter2xyz and api_key=Zz9Zz9Zz9")
    assert "hunter2xyz" not in out and "Zz9Zz9Zz9" not in out


def test_secret_field_detection():
    for lbl in ("Password", "Confirm password", "One-time code", "CVV", "Card number", "API key", "Verification code"):
        assert redact.looks_secret_field(lbl), lbl
    for lbl in ("Search products", "Passport photo", "Email", "Quantity"):
        assert not redact.looks_secret_field(lbl), lbl


def test_step_typed_into_password_field_is_masked_whole():
    step = {
        "step": 2,
        "url": "https://x.test/login",
        "action": {"kind": "type", "ref": 4, "text": "plain-word"},
        "target": {"sig": "textbox|Password|", "role": "textbox", "name": "Password", "ctx": None},
        "slot_key": "pw",
    }
    out = redact.redact_step(step)
    assert out["action"]["text"] == "[redacted:secret]"
    assert step["action"]["text"] == "plain-word"  # input untouched
    ok = redact.redact_step(
        {**step, "target": {"name": "Search", "role": "searchbox", "sig": "searchbox|Search|"}, "slot_key": "query"}
    )
    assert ok["action"]["text"] == "plain-word"


def test_fill_many_fields_masked_per_field():
    step = {
        "step": 0,
        "action": {
            "kind": "fill_many",
            "fields": [{"text": "me", "target": {"name": "Username"}}, {"text": "s3cretish", "target": {"name": "Password"}}],
        },
    }
    f = redact.redact_step(step)["action"]["fields"]
    assert f[0]["text"] == "me" and f[1]["text"] == "[redacted:secret]"


def test_known_slot_secrets_masked_everywhere():
    secrets = redact.secret_slot_values({"password": "tr0ub4dor&3", "query": "laptop", "otp_code": "246810"})
    assert set(secrets) == {"tr0ub4dor&3", "246810"}
    out = redact.redact_obj({"goal": "log in with tr0ub4dor&3", "error": "typed 246810 failed"}, secrets=secrets)
    assert "tr0ub4dor" not in json.dumps(out) and "246810" not in json.dumps(out)


def test_safe_keys_and_non_strings_untouched():
    rec = {
        "task_id": "1234567890",
        "id": "r1766123456789",
        "client": "local",
        "at": 1766123456.789,
        "n": 1234567890,
        "source": "decision",
    }
    assert redact.redact_obj(rec) == rec


def test_redact_file_round_trip(tmp_path):
    src = tmp_path / "t1.jsonl"
    lines = [
        {
            "task_id": "t1",
            "step": 0,
            "url": f"https://x.test/?token={'z' * 12}",
            "goal": f"mail bob@example.com {GKEY}",
            "action": {"kind": "click", "ref": 3, "source": "decision"},
            "decision": {"target": {"choice": "e3", "conf": 0.91}},
        },
        {
            "task_id": "t1",
            "step": 1,
            "url": "https://x.test/",
            "goal": "g",
            "action": {"kind": "type", "text": "hello"},
            "error": f"Bearer {'k' * 20} rejected",
        },
    ]
    src.write_text("\n".join(json.dumps(x) for x in lines) + "\nnot json " + SK + "\n", encoding="utf-8")
    dst, changed = redact.redact_file(src)
    text = dst.read_text(encoding="utf-8")
    for s in (GKEY, SK, "bob@example.com", "k" * 20, "z" * 12):
        assert s not in text
    assert changed == 3
    out = [json.loads(x) for x in text.splitlines()[:2]]
    assert out[0]["decision"]["target"]["conf"] == 0.91 and out[0]["action"]["source"] == "decision"
    assert out[1]["action"]["text"] == "hello"


def test_enabled_env(monkeypatch):
    monkeypatch.delenv("DB_REDACT", raising=False)
    assert redact.enabled()
    for v in ("0", "false", "OFF", "no"):
        monkeypatch.setenv("DB_REDACT", v)
        assert not redact.enabled()


# ---------------------------------------------------------------- job log, ledger, calibration keep working
def test_job_log_redacted_and_stats_still_work(tmp_path):
    rec = {
        "id": "j1",
        "client": "local",
        "goal": f"login as a@b.io with {GKEY}",
        "browser": "playwright",
        "kind": "task",
        "at": time.time(),
        "status": "success",
        "steps": 3,
        "by_source": {"decision": 3},
        "usage": {"decision_calls": 3, "llm_calls": 0, "input_tokens": 900, "cost_usd": 0.00009},
        "wall_ms": 10,
    }
    append_job(str(tmp_path), rec, redact=True)
    raw = (tmp_path / "jobs.jsonl").read_text(encoding="utf-8")
    assert GKEY not in raw and "a@b.io" not in raw
    jobs = load_jobs(str(tmp_path))
    s = summarize_jobs(jobs)
    assert s["total"]["tasks"] == 1 and s["total"]["cost_usd"] == pytest.approx(0.00009)
    append_job(str(tmp_path), rec, redact=False)
    assert GKEY in (tmp_path / "jobs.jsonl").read_text(encoding="utf-8")


async def test_agent_trace_redacted_and_cache_and_ledger_intact(driver, cfg, site_url, tmp_path):
    from dbrowser.cache import ReplayCache

    cfg.redact = True
    trace = tmp_path / "tr" / "t.jsonl"
    cache = ReplayCache(str(tmp_path / "c.json"))
    led = Ledger(cfg.prices)
    task = Task(
        goal="Search for laptop and add Laptop Pro 14 to cart",
        start_url=f"{site_url}/index.html",
        slots={"query": "laptop"},
        success_text_contains="Added to cart: Laptop Pro 14",
        max_steps=10,
        id="t1",
    )
    task.goal += f" (ref {GKEY})"
    res = await Agent(
        driver, FakeDecisionClient(heuristic_policy), FakeLLM(lambda p, s: None), cfg, led, cache, trace_path=trace
    ).run(task)
    assert res.status == "success", res.to_dict()
    raw = trace.read_text(encoding="utf-8")
    assert GKEY not in raw
    rows = calibration_rows(str(trace.parent))
    assert rows and all(r["acted"] for r in rows)
    assert reliability(rows)
    assert led.summary()["decision_calls"] == 4 and led.summary()["cost_usd"] > 0
    assert len(cache) == 4  # replay cache unaffected by trace redaction


async def test_typed_credentials_never_cached_or_traced(driver, cfg, site_url, tmp_path):
    """A password slot typed into a password field: not in the trace, not in the replay cache."""
    from dbrowser.actions import Action
    from dbrowser.cache import ReplayCache
    from dbrowser.decision import Answer

    secret = "tr0ub4dor" + "&3xyz"
    page = tmp_path / "pw.html"
    page.write_text(
        '<html><body><form><input type="password" aria-label="Password" id="p">'
        '<button type="button" onclick="document.title=\'done\'">Sign in</button></form></body></html>'
    )
    await driver.page.goto(page.as_uri())
    cache = ReplayCache(str(tmp_path / "c.json"))
    trace = tmp_path / "t.jsonl"

    def policy(inputs, qs):
        a = heuristic_policy(inputs, qs)
        a["target"] = Answer("choice", 0.95, choice=next(k for k, v in qs["target"].criteria.items() if "Password" in v))
        a["slot"] = Answer("choice", 0.95, choice="password")
        return a

    agent = Agent(
        driver, FakeDecisionClient(policy), FakeLLM(lambda p, s: Action("finish", answer="x")), cfg, None, cache, trace_path=trace
    )
    res = await agent.run(Task(goal="type the password", start_url=page.as_uri(), slots={"password": secret}, max_steps=1))
    assert res.steps[0].action["kind"] == "type" and res.steps[0].action["text"] == secret
    assert secret not in trace.read_text(encoding="utf-8")
    cache.save()
    assert secret not in (tmp_path / "c.json").read_text(encoding="utf-8")


# ---------------------------------------------------------------- retention
def _old(path: Path, days: float) -> None:
    t = time.time() - days * 86400
    os.utime(path, (t, t))


def test_prune_files_log_and_runs(tmp_path):
    tr, data = tmp_path / "traces", tmp_path / "data"
    tr.mkdir()
    data.mkdir()
    (tr / "old.jsonl").write_text("{}\n")
    (tr / "new.jsonl").write_text("{}\n")
    (tr / "replay_cache.json").write_text("{}")
    _old(tr / "old.jsonl", 40)
    _old(tr / "replay_cache.json", 400)
    now = time.time()
    (tr / "jobs.jsonl").write_text(
        json.dumps({"id": "a", "at": now - 40 * 86400}) + "\n" + json.dumps({"id": "b", "at": now}) + "\n"
    )
    con = sqlite3.connect(str(data / "runs.sqlite"))
    con.execute("CREATE TABLE runs (id TEXT PRIMARY KEY, client TEXT, kind TEXT, created REAL, data TEXT)")
    con.execute("INSERT INTO runs VALUES ('o','c','task',?, '{}')", (now - 40 * 86400,))
    con.execute("INSERT INTO runs VALUES ('n','c','task',?, '{}')", (now,))
    con.commit()
    con.close()

    dry = prune(tr, 30, dry_run=True, data_dir=data)
    assert dry.files == ["old.jsonl"] and dry.log_lines == 1 and dry.runs == 1
    assert (tr / "old.jsonl").exists() and len((tr / "jobs.jsonl").read_text().splitlines()) == 2

    rep = prune(tr, 30, data_dir=data)
    assert not (tr / "old.jsonl").exists() and (tr / "new.jsonl").exists() and (tr / "replay_cache.json").exists()
    assert [json.loads(x)["id"] for x in (tr / "jobs.jsonl").read_text().splitlines()] == ["b"]
    assert sqlite3.connect(str(data / "runs.sqlite")).execute("SELECT id FROM runs").fetchall() == [("n",)]
    assert "deleted 1 trace file" in rep.summary()


def test_prune_zero_days_keeps_everything(tmp_path):
    (tmp_path / "a.jsonl").write_text("{}\n")
    _old(tmp_path / "a.jsonl", 9999)
    assert prune(tmp_path, 0).files == [] and (tmp_path / "a.jsonl").exists()


def _cli(*args, env=None, cwd=None):
    e = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent), **(env or {})}
    return subprocess.run(
        [sys.executable, "-m", "dbrowser.cli", *args], capture_output=True, text=True, env=e, cwd=cwd, timeout=60
    )


def test_cli_traces_redact_and_prune(tmp_path):
    f = tmp_path / "x.jsonl"
    f.write_text(json.dumps({"task_id": "x", "step": 0, "action": {"kind": "click"}, "goal": f"use {GKEY}"}) + "\n")
    r = _cli("traces", "redact", str(f))
    assert r.returncode == 0, r.stderr
    assert GKEY not in (tmp_path / "x.redacted.jsonl").read_text() and GKEY in f.read_text()

    tr = tmp_path / "traces"
    tr.mkdir()
    (tr / "old.jsonl").write_text("{}\n")
    _old(tr / "old.jsonl", 10)
    env = {"DB_TRACE_DIR": str(tr), "DB_DATA_DIR": str(tmp_path / "d")}
    r = _cli("traces", "prune", "--older-than", "5", "--dry-run", env=env)
    assert "would delete 1 trace file" in r.stdout and (tr / "old.jsonl").exists()
    r = _cli("traces", "prune", "--older-than", "5", env=env)
    assert "deleted 1 trace file" in r.stdout and not (tr / "old.jsonl").exists()
    assert _cli("traces", "prune", env=env).returncode != 0  # needs a number of days
