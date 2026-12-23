"""The `claude` backends against a stand-in program. No real Claude Code call is made."""

import asyncio
import json
import sys

import pytest

from dbrowser.claude_code import ClaudeDecisionClient, ClaudeLLM, ClaudeRunner, child_env, to_answer
from dbrowser.config import Config
from dbrowser.decision import Question, create_backend, text_block
from dbrowser.generative import make_llm

FAKE = """
import json, os, sys, time
line = sys.stdin.readline()
json.dump({"argv": sys.argv[1:], "stdin": line, "cwd": os.listdir(".")}, open(os.environ["FAKE_SEEN"], "w"))
reply = json.loads(os.environ["FAKE_REPLY"])
if reply == "hang":
    time.sleep(60)
if reply == "silent":
    sys.stderr.write("not logged in"); sys.exit(1)
print(json.dumps({"type": "system"}))
print(json.dumps({"type": "result", "usage": {"input_tokens": 2, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 30, "output_tokens": 5}, **reply}))
"""

QS = {
    "target": Question("choice", "Which element?", {"4": '[4] link "Cart"', "7": '[7] link "Home"', "none": "none"}),
    "risk": Question("noul", "Risky?"),
}


@pytest.fixture
def fake(tmp_path, monkeypatch):
    prog = tmp_path / "fake.py"
    prog.write_text(FAKE, encoding="utf-8")
    seen = tmp_path / "seen.json"
    monkeypatch.setenv("FAKE_SEEN", str(seen))

    def make(reply, timeout=20):
        monkeypatch.setenv("FAKE_REPLY", json.dumps(reply))
        return ClaudeRunner("haiku", timeout, command=[sys.executable, str(prog)])

    make.seen = lambda: json.loads(seen.read_text())
    return make


def answers(*rows):
    return {"structured_output": {"answers": [dict(zip(("name", "value", "confidence"), r, strict=True)) for r in rows]}}


async def test_decide_maps_answers_and_counts_tokens(fake):
    c = ClaudeDecisionClient(Config(), fake(answers(("target", "[4]", 0.9), ("risk", "no", 0.8))))
    r = await c.decide([text_block("page")], QS)
    t = r.answers["target"]
    assert (t.choice, t.confidence) == ("4", 0.9)
    assert sum(t.probabilities.values()) == pytest.approx(1)
    assert r.answers["risk"].yes == pytest.approx(0.2)
    assert r.input_tokens == 42


async def test_call_has_no_tools_and_page_text_stays_off_the_command_line(fake):
    c = ClaudeDecisionClient(Config(), fake(answers(("target", "4", 0.9), ("risk", "no", 0.8))))
    await c.decide([text_block("EVIL-PAGE-TEXT")], QS)
    seen = fake.seen()
    a = seen["argv"]
    assert a[a.index("--tools") + 1] == "" and a[a.index("--setting-sources") + 1] == "" and "--strict-mcp-config" in a
    assert not any("mcp-config" in x and x != "--strict-mcp-config" for x in a)
    assert "EVIL-PAGE-TEXT" in seen["stdin"] and "EVIL-PAGE-TEXT" not in " ".join(a)
    assert "Cart" not in " ".join(a)
    assert seen["cwd"] == []


@pytest.mark.parametrize("rows", [[("target", "4", 0.9)], [("target", "99", 0.9), ("risk", "no", 0.8)]])
async def test_missing_or_invented_answer_is_refused(fake, rows):
    with pytest.raises(RuntimeError, match="left out or misanswered"):
        await ClaudeDecisionClient(Config(), fake(answers(*rows))).decide([], QS)


async def test_failures_say_why_and_a_hang_is_stopped(fake):
    with pytest.raises(RuntimeError, match="not logged in"):
        await fake("silent").ask([], "s")
    with pytest.raises(RuntimeError, match="usage limit"):
        await fake({"is_error": True, "result": "usage limit reached"}).ask([], "s")
    with pytest.raises(RuntimeError, match="did not answer"):
        await asyncio.wait_for(fake("hang", timeout=1.5).ask([], "s"), 10)


async def test_next_action_sends_the_screenshot_and_survives_bad_arguments(fake):
    r = await ClaudeLLM(Config(), fake({"structured_output": {"name": "click", "ref": 7}})).next_action("go", b"jpg")
    assert (r.action.kind, r.action.ref, r.cached_tokens) == ("click", 7, 30)
    assert '"type": "image"' in fake.seen()["stdin"]
    r = await ClaudeLLM(Config(), fake({"structured_output": {"name": "click"}})).next_action("go")
    assert r.action.kind == "fail"


async def test_complete_json(fake):
    r = await ClaudeLLM(Config(), fake({"result": '```json\n{"query": "mouse"}\n```'})).complete_json("x")
    assert r.data == {"query": "mouse"}


def test_answer_limits():
    assert to_answer(QS["target"], "4", 7).confidence == 0.99
    assert to_answer(QS["risk"], "maybe", 0.9) is None


def test_selected_by_setting_and_gemini_stays_available(monkeypatch):
    monkeypatch.setenv("DB_CLAUDE_BIN", sys.executable)
    cfg = Config(decision_backend="claude", llm_backend="claude")
    assert create_backend(cfg).model == "claude-code:haiku"
    assert make_llm(cfg).model == "claude-code:sonnet"
    assert cfg.prices.decision_input == 0
    g = Config(api_key="k", decision_backend="gemini", llm_backend="gemini")
    assert create_backend(g).model.startswith("gemini") and make_llm(g).model.startswith("gemini")


def test_child_keeps_the_login_folder_but_no_keys(monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "x")
    for k in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "CLAUDECODE"):
        monkeypatch.setenv(k, "secret")
    env = child_env()
    assert env["CLAUDE_CONFIG_DIR"] == "x"
    assert not {"GEMINI_API_KEY", "ANTHROPIC_API_KEY", "CLAUDECODE"} & set(env)
