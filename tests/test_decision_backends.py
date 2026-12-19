import pytest

from dbrowser import decision
from dbrowser.agent import Agent, Task
from dbrowser.config import Config
from dbrowser.decision import (Answer, DecisionResponse, Question, available_backends, create_backend,
                               register_backend, text_block)
from dbrowser.heuristic import HeuristicDecisionClient


@pytest.fixture
def clean_registry():
    saved = dict(decision._REGISTRY)
    yield
    decision._REGISTRY.clear()
    decision._REGISTRY.update(saved)


def test_default_backend_is_gemini(cfg):
    assert cfg.decision_backend == "gemini"
    b = create_backend(cfg)
    assert isinstance(b, decision.GeminiDecisionClient) and b.model == cfg.decision_model


def test_env_selects_backend(monkeypatch):
    monkeypatch.setenv("DB_DECISION_BACKEND", "heuristic")
    assert isinstance(create_backend(Config()), HeuristicDecisionClient)


def test_unknown_backend_message(cfg):
    with pytest.raises(ValueError) as e:
        create_backend(cfg, "nope")
    msg = str(e.value)
    assert "'nope'" in msg and "gemini" in msg and "heuristic" in msg and "DB_DECISION_BACKEND" in msg


def test_register_custom_backend(cfg, clean_registry):
    class Mine:
        model = "mine"

        async def decide(self, inputs, questions):
            return DecisionResponse(answers={})

    register_backend("Mine", lambda c: Mine())
    assert "mine" in available_backends()
    assert isinstance(create_backend(cfg, "MINE"), Mine)


def test_register_rejects_empty_name(clean_registry):
    with pytest.raises(ValueError):
        register_backend("  ", lambda c: None)


def test_factory_returning_non_backend_is_rejected(cfg, clean_registry):
    register_backend("broken", lambda c: object())
    with pytest.raises(TypeError, match="decide"):
        create_backend(cfg, "broken")


def test_entry_point_backend(cfg, monkeypatch):
    class EP:
        name = "epb"

        def load(self):
            return lambda c: HeuristicDecisionClient(c)

    monkeypatch.setattr(decision, "_entry_points", lambda: {"epb": EP()})
    assert "epb" in available_backends()
    assert isinstance(create_backend(cfg, "epb"), HeuristicDecisionClient)


async def test_heuristic_answers_every_question_type():
    client = HeuristicDecisionClient()
    ctx = ("TASK: Search for laptop and add it to cart\nKNOWN VALUES:\n- query: laptop\nHISTORY:\n(start)\n"
           "CHANGE SINCE LAST STEP:\n(new page)\nURL: http://x\nTitle: t\nElements:\n")
    crit = {"e1": '[1] link "Home"', "e2": '[2] searchbox "Search products"', "e3": '[3] button "Search"',
            "none": "None"}
    qs = {
        "target": Question("choice", "which", crit),
        "done": Question("noul", "done?"),
        "risk": Question("noul", "risky?"),
        "route": Question("choice", "route", {"act": "a", "scroll": "s"}),
        "slot": Question("choice", "slot", {"query": "query = laptop", "none": "none"}),
    }
    resp = await client.decide([text_block(ctx)], qs)
    a = resp.answers
    assert a["target"].choice == "e2" and a["target"].confidence > 0.8
    assert a["slot"].choice == "query"
    assert a["done"].yes < 0.5 and a["risk"].yes < 0.5 and a["route"].choice == "act"
    assert resp.input_tokens == 0 and resp.latency_ms >= 0


async def test_heuristic_flags_payment_as_risky():
    client = HeuristicDecisionClient()
    ctx = "TASK: Buy now the lamp\nKNOWN VALUES:\n(none)\nHISTORY:\n(start)\nCHANGE SINCE LAST STEP:\n(new page)\n"
    qs = {
        "target": Question("choice", "which", {"e5": '[5] button "Buy now"', "e6": '[6] link "Home"', "none": "None"}),
        "risk": Question("noul", "risky?"),
        "risk_kind": Question("choice", "kind", {"none": "n", "payment": "p"}),
    }
    a = (await client.decide([text_block(ctx)], qs)).answers
    assert a["target"].choice == "e5" and a["risk"].yes >= 0.6 and a["risk_kind"].choice == "payment"


async def test_agent_runs_shop_task_with_heuristic_backend(driver, cfg, site_url):
    cfg.decision_backend = "heuristic"
    dec = create_backend(cfg)
    task = Task(goal="Search for laptop and add Laptop Pro 14 to cart", start_url=f"{site_url}/index.html",
                slots={"query": "laptop"}, success_text_contains="Added to cart: Laptop Pro 14", max_steps=10)
    res = await Agent(driver, dec, None, cfg).run(task)  # no LLM: fully offline
    assert res.status == "success", res.to_dict()
    assert res.usage["llm_calls"] == 0 and res.usage["decision_calls"] >= 3
    assert res.usage["cost_usd"] == 0
