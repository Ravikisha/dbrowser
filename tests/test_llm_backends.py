"""Pluggable LLM backends: registry, the OpenAI-compatible backend against a local fake server, the no-LLM
server paths, doctor, prices, and one end-to-end task. Everything is offline (no real OpenAI/Ollama/Gemini)."""

import json

import pytest
from fastapi.testclient import TestClient

from dbrowser import doctor, generative
from dbrowser.agent import Agent, Task
from dbrowser.config import Config
from dbrowser.decision import FakeDecisionClient, create_backend
from dbrowser.generative import GeminiLLM, available_llm_backends, make_llm, register_llm_backend
from dbrowser.ledger import CallRecord, Ledger
from dbrowser.llm_openai import OpenAILLM, extract_json
from dbrowser.server import create_app

from .fake_openai import FakeOpenAI, completion
from .fakes import heuristic_policy

FAKE_KEY = "sk-test-FAKEFAKEFAKEFAKEFAKE0000"


@pytest.fixture
def fake():
    s = FakeOpenAI().start()
    yield s
    s.stop()


@pytest.fixture
def ocfg(cfg, fake):
    cfg.llm_backend = "openai"
    cfg.llm_base_url = fake.url
    cfg.llm_api_key = FAKE_KEY
    cfg.llm_model = "fake-model"
    cfg.api_key = None
    cfg.prices = None
    cfg.__post_init__()  # prices follow the backend, as they do for a Config built from the environment
    return cfg


@pytest.fixture
def clean_llm_registry():
    saved = dict(generative._LLM_REGISTRY)
    yield
    generative._LLM_REGISTRY.clear()
    generative._LLM_REGISTRY.update(saved)


# ------------------------------------------------------------------ registry
def test_default_is_gemini(cfg):
    assert cfg.llm_backend == "gemini"
    assert isinstance(make_llm(cfg), GeminiLLM)
    cfg.api_key = None
    assert make_llm(cfg) is None  # unchanged: no key means decision-only


def test_env_selects_openai(monkeypatch):
    monkeypatch.setenv("DB_LLM_BACKEND", "openai")
    monkeypatch.setenv("DB_LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("DB_LLM_MODEL", "llama3.1")
    llm = make_llm(Config())
    assert isinstance(llm, OpenAILLM) and llm.model == "llama3.1" and llm.base_url == "http://localhost:11434/v1"
    assert "computer_use_action" not in dir(llm) and "computer_use" not in llm.capabilities


def test_unknown_llm_backend_message(cfg):
    with pytest.raises(ValueError) as e:
        make_llm(cfg, "nope")
    msg = str(e.value)
    assert "'nope'" in msg and "gemini" in msg and "openai" in msg and "DB_LLM_BACKEND" in msg


def test_register_custom_llm_backend(cfg, clean_llm_registry):
    class Mine:
        model = "mine"

        async def next_action(self, prompt, screenshot=None): ...

        async def complete_json(self, prompt): ...

    register_llm_backend("Mine", lambda c: Mine())
    assert "mine" in available_llm_backends()
    assert isinstance(make_llm(cfg, "MINE"), Mine)
    cfg.llm_backend = "mine"
    assert isinstance(make_llm(cfg), Mine)
    with pytest.raises(ValueError):
        register_llm_backend("  ", lambda c: None)


def test_factory_returning_non_backend_is_rejected(cfg, clean_llm_registry):
    register_llm_backend("broken", lambda c: object())
    with pytest.raises(TypeError, match="next_action"):
        make_llm(cfg, "broken")


def test_llm_entry_point(cfg, monkeypatch):
    class EP:
        name = "epl"

        def load(self):
            return lambda c: OpenAILLM(c)

    monkeypatch.setattr(generative, "_llm_entry_points", lambda: {"epl": EP()})
    assert "epl" in available_llm_backends()
    assert isinstance(make_llm(cfg, "epl"), OpenAILLM)


def test_api_key_falls_back_to_openai_env(monkeypatch):
    monkeypatch.delenv("DB_LLM_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-fallback")
    assert Config().llm_api_key == "sk-fallback"
    monkeypatch.setenv("DB_LLM_API_KEY", "sk-explicit")
    assert Config().llm_api_key == "sk-explicit"
    monkeypatch.delenv("DB_LLM_API_KEY")
    monkeypatch.delenv("OPENAI_API_KEY")
    assert Config().llm_api_key == ""


# ------------------------------------------------------------------ prices and ledger
def test_prices_default_zero_for_non_gemini(monkeypatch):
    monkeypatch.setenv("DB_LLM_BACKEND", "openai")
    c = Config()
    led = Ledger(c.prices)
    rec = led.record(CallRecord("llm", "llama3.1", 5000, 0, 0, 300))
    assert rec.cost_usd == 0 and led.summary()["llm_cost_usd"] == 0
    assert Ledger(Config(llm_backend="gemini").prices).record(CallRecord("llm", "m", 1000, output_tokens=1000)).cost_usd > 0


def test_prices_from_env(monkeypatch):
    monkeypatch.setenv("DB_LLM_BACKEND", "openai")
    monkeypatch.setenv("DB_LLM_PRICE_IN", "2")
    monkeypatch.setenv("DB_LLM_PRICE_OUT", "8")
    led = Ledger(Config().prices)
    rec = led.record(CallRecord("llm", "m", 1_000_000, 0, 0, 500_000))
    assert rec.cost_usd == pytest.approx(2 + 4)


# ------------------------------------------------------------------ the backend against the fake server
async def test_complete_json_uses_json_mode_and_usage(ocfg, fake):
    llm = OpenAILLM(ocfg)
    res = await llm.complete_json("Return JSON please")
    assert res.data == {"query": "laptop"}
    assert (res.input_tokens, res.output_tokens, res.cached_tokens) == (120, 15, 20)
    req = fake.requests[-1]
    assert req["path"] == "/v1/chat/completions"
    assert req["body"]["response_format"] == {"type": "json_object"} and req["body"]["model"] == "fake-model"
    assert req["headers"]["Authorization"] == f"Bearer {FAKE_KEY}"
    await llm.aclose()


async def test_no_auth_header_without_key(ocfg, fake):
    ocfg.llm_api_key = ""
    llm = OpenAILLM(ocfg)
    await llm.complete_json("x")
    assert "Authorization" not in fake.requests[-1]["headers"]
    await llm.aclose()


async def test_json_text_fallbacks(ocfg, fake):
    llm = OpenAILLM(ocfg)
    for content, want in [
        ('```json\n{"a": 1}\n```', {"a": 1}),
        ('Sure! Here you go: {"tasks": [{"goal": "g"}]} hope that helps', {"tasks": [{"goal": "g"}]}),
        ("<think>hmm {x}</think>[1, 2]", [1, 2]),
        ("no json at all", {}),
        (None, {}),
    ]:
        fake.script.append((200, {}, completion(content)))
        assert (await llm.complete_json("p")).data == want
    await llm.aclose()
    assert extract_json("") == {}


async def test_json_mode_rejected_falls_back_once(ocfg, fake):
    fake.script.append((400, {}, {"error": {"message": "response_format is not supported by this model"}}))
    llm = OpenAILLM(ocfg)
    res = await llm.complete_json("p")
    assert res.data == {"query": "laptop"}
    assert "response_format" in fake.requests[0]["body"] and "response_format" not in fake.requests[1]["body"]
    await llm.complete_json("again")
    assert "response_format" not in fake.requests[-1]["body"]  # remembered
    await llm.aclose()


async def test_next_action_tool_call_and_image(ocfg, fake):
    fake.tool_call = ("type_text", {"ref": 7, "text": "usb hub", "submit": True})
    llm = OpenAILLM(ocfg)
    res = await llm.next_action("TASK: x", screenshot=b"\xff\xd8jpegbytes")
    a = res.action
    assert (a.kind, a.ref, a.text, a.submit, a.source) == ("type", 7, "usb hub", True, "llm")
    body = fake.requests[-1]["body"]
    assert body["tool_choice"] == "required" and {t["function"]["name"] for t in body["tools"]} >= {"click", "finish", "ask_user"}
    parts = body["messages"][1]["content"]
    assert parts[0]["type"] == "text" and parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert (res.input_tokens, res.output_tokens, res.cached_tokens) == (120, 15, 20)
    await llm.aclose()


async def test_next_action_finish_and_ask_user(ocfg, fake):
    llm = OpenAILLM(ocfg)
    fake.tool_call = ("finish", {"answer": "42"})
    r = await llm.next_action("p")
    assert (r.action.kind, r.action.answer) == ("finish", "42")
    fake.tool_call = ("ask_user", {"question": "which one?"})
    r = await llm.next_action("p")
    assert (r.action.kind, r.action.answer) == ("ask_user", "which one?")
    await llm.aclose()


async def test_tool_choice_required_rejected_falls_back_to_auto(ocfg, fake):
    fake.script.append((400, {}, {"error": {"message": "tool_choice 'required' is not supported"}}))
    llm = OpenAILLM(ocfg)
    r = await llm.next_action("p")
    assert r.action.kind == "click" and r.action.ref == 3
    assert fake.requests[0]["body"]["tool_choice"] == "required" and fake.requests[1]["body"]["tool_choice"] == "auto"
    await llm.next_action("p")
    assert fake.requests[-1]["body"]["tool_choice"] == "auto"
    await llm.aclose()


async def test_tool_call_as_plain_text_and_garbage(ocfg, fake):
    llm = OpenAILLM(ocfg)
    fake.script.append((200, {}, completion('{"name": "click", "arguments": {"ref": 9}}')))
    assert (await llm.next_action("p")).action.ref == 9
    fake.script.append((200, {}, completion("I think you should click the button")))
    assert (await llm.next_action("p")).action.kind == "fail"
    fake.script.append((200, {}, completion(tool=("click", "{not json"))))
    assert (await llm.next_action("p")).action.kind == "fail"  # malformed args: a clean fail, no exception
    await llm.aclose()


async def test_429_with_retry_after_then_success(ocfg, fake):
    fake.script.append((429, {"Retry-After": "0"}, {"error": {"message": "slow down"}}))
    llm = OpenAILLM(ocfg)
    res = await llm.complete_json("p")
    assert res.data == {"query": "laptop"} and len(fake.requests) == 2
    await llm.aclose()


async def test_429_twice_is_a_clear_error(ocfg, fake):
    fake.script += [(429, {"Retry-After": "0"}, "busy")] * 2
    llm = OpenAILLM(ocfg)
    with pytest.raises(RuntimeError, match="429.*rate limited"):
        await llm.complete_json("p")
    assert len(fake.requests) == 2  # exactly one retry
    await llm.aclose()


async def test_error_body_never_leaks_key(ocfg, fake):
    fake.script.append((401, {}, {"error": {"message": f"Incorrect API key provided: {FAKE_KEY}"}}))
    llm = OpenAILLM(ocfg)
    with pytest.raises(RuntimeError) as e:
        await llm.next_action("p")
    assert FAKE_KEY not in str(e.value) and "DB_LLM_API_KEY" in str(e.value)
    await llm.aclose()


async def test_server_error_and_bad_body(ocfg, fake):
    llm = OpenAILLM(ocfg)
    fake.script.append((500, {}, {"error": {"message": "boom"}}))
    with pytest.raises(RuntimeError, match="500"):
        await llm.complete_json("p")
    fake.script.append((200, {}, "<html>not json</html>"))
    with pytest.raises(RuntimeError, match="non-JSON"):
        await llm.complete_json("p")
    await llm.aclose()


async def test_unreachable_server_message(ocfg):
    ocfg.llm_base_url = "http://127.0.0.1:1/v1"
    llm = OpenAILLM(ocfg)
    with pytest.raises(RuntimeError, match="cannot reach LLM server") as e:
        await llm.complete_json("p")
    assert FAKE_KEY not in str(e.value)
    await llm.aclose()


async def test_timeout_message(ocfg, fake):
    import httpx

    class Slow(httpx.AsyncClient):
        async def post(self, *a, **k):
            raise httpx.ReadTimeout("slow")

    ocfg.llm_timeout_s = 3
    llm = OpenAILLM(ocfg, client=Slow())
    with pytest.raises(RuntimeError, match="timed out after 3s"):
        await llm.complete_json("p")
    await llm.aclose()


# ------------------------------------------------------------------ planner / extract use the same calls
async def test_planner_split_goal_over_openai(ocfg, fake):
    from dbrowser.planner import split_goal

    fake.json_content = json.dumps({"tasks": [{"goal": "price on A", "start_url": "https://a.example"}, {"goal": "price on B"}]})
    llm = OpenAILLM(ocfg)
    subs, jr = await split_goal(llm, "compare prices of X on A and B", 4)
    assert [s["goal"] for s in subs] == ["price on A", "price on B"] and jr.input_tokens == 120
    await llm.aclose()


# ------------------------------------------------------------------ server without an LLM
def _app(cfg, llm=None):
    return create_app(cfg, FakeDecisionClient(heuristic_policy), llm, max_contexts=1)


def test_server_without_llm_gives_clear_errors(cfg):
    cfg.api_key = None
    with TestClient(_app(cfg)) as c:
        h = c.get("/health").json()
        assert h["ok"] and h["llm_configured"] is False
        for r in (
            c.post("/extract", json={"url": "http://127.0.0.1:1/", "instruction": "list products"}),
            c.post("/teams", json={"goal": "compare prices of X on A and B"}),
            c.post("/tasks", json={"goal": "x", "agents": "many"}),
        ):
            assert r.status_code == 503, r.text
            assert "generative model" in r.json()["detail"] and "DB_LLM_BACKEND" in r.json()["detail"]


def test_server_starts_with_local_openai_and_no_key(cfg, fake):
    cfg.api_key = None
    cfg.llm_backend, cfg.llm_base_url, cfg.llm_api_key = "openai", fake.url, ""
    cfg.decision_backend = "heuristic"
    with TestClient(create_app(cfg, max_contexts=1)) as c:
        h = c.get("/health").json()
        assert h["llm_backend"] == "openai" and h["llm_configured"] is True


# ------------------------------------------------------------------ doctor
def test_doctor_gemini_backend_needs_key(monkeypatch):
    monkeypatch.delenv("DB_LLM_BACKEND", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert doctor.check_llm_backend().status == doctor.FAIL
    monkeypatch.setenv("GEMINI_API_KEY", "x" * 39)
    assert doctor.check_llm_backend().status == doctor.PASS


def test_doctor_openai_backend(monkeypatch, fake):
    monkeypatch.setenv("DB_LLM_BACKEND", "openai")
    monkeypatch.delenv("DB_LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("DB_LLM_BASE_URL", "https://api.openai.com/v1")
    r = doctor.check_llm_backend()
    assert r.status == doctor.FAIL and "DB_LLM_API_KEY" in r.hint
    monkeypatch.setenv("DB_LLM_API_KEY", FAKE_KEY)
    r = doctor.check_llm_backend()
    assert r.status == doctor.PASS and FAKE_KEY not in r.detail and "--online" in r.detail
    monkeypatch.delenv("DB_LLM_API_KEY")
    monkeypatch.setenv("DB_LLM_BASE_URL", fake.url)  # local server: no key needed
    assert doctor.check_llm_backend().status == doctor.PASS
    r = doctor.check_llm_backend(online=True)
    assert r.status == doctor.PASS and "reachable" in r.detail
    assert fake.requests[-1]["path"] == "/v1/models"
    monkeypatch.setenv("DB_LLM_BASE_URL", "http://127.0.0.1:1/v1")
    assert doctor.check_llm_backend(online=True).status == doctor.FAIL


def test_doctor_unknown_backend(monkeypatch):
    monkeypatch.setenv("DB_LLM_BACKEND", "nope")
    r = doctor.check_llm_backend()
    assert r.status == doctor.FAIL and "openai" in r.hint


# ------------------------------------------------------------------ end to end
async def test_e2e_heuristic_decision_with_openai_llm(driver, ocfg, fake, site_url):
    """Heuristic decisions + the openai LLM backend on tests/site. The LLM is asked only for the typed values."""
    ocfg.decision_backend = "heuristic"
    dec = create_backend(ocfg)
    llm = make_llm(ocfg)
    assert isinstance(llm, OpenAILLM)
    task = Task(
        goal="Search for laptop and add Laptop Pro 14 to cart",
        start_url=f"{site_url}/index.html",
        success_text_contains="Added to cart: Laptop Pro 14",
        max_steps=10,
    )
    res = await Agent(driver, dec, llm, ocfg).run(task)
    assert res.status == "success", res.to_dict()
    assert res.usage["llm_calls"] >= 1 and res.usage["cost_usd"] == 0  # unknown model: $0, not a wrong number
    assert any(r["path"] == "/v1/chat/completions" for r in fake.requests)
    assert FAKE_KEY not in json.dumps(res.to_dict())
    await llm.aclose()


async def test_slot_prompt_is_backend_specific():
    """The default prompt is untouched; the openai backend sends worked examples (small models need them)."""
    from dbrowser.generative import SLOT_PROMPT, SLOT_PROMPT_FEWSHOT, extract_slots

    seen = []

    class Plain:
        async def complete_json(self, prompt):
            seen.append(prompt)
            return type(
                "R", (), {"data": {"query": "x"}, "input_tokens": 1, "output_tokens": 1, "cached_tokens": 0, "latency_ms": 1}
            )()

    class Shot(Plain):
        slot_prompt = SLOT_PROMPT_FEWSHOT

    await extract_slots(Plain(), "search for x")
    await extract_slots(Shot(), "search for x")
    assert seen[0] == SLOT_PROMPT + "search for x"
    assert seen[1] == SLOT_PROMPT_FEWSHOT + "search for x" and "Examples:" in seen[1]
    from dbrowser.llm_openai import OpenAILLM

    assert OpenAILLM.slot_prompt is SLOT_PROMPT_FEWSHOT
