from dbrowser.actions import Action
from dbrowser.agent import Agent, Task
from dbrowser.cache import ReplayCache
from dbrowser.decision import Answer, FakeDecisionClient
from dbrowser.generative import FakeLLM
from dbrowser.orchestrator import Orchestrator

from .fakes import heuristic_policy


def shop_task(site_url, **kw):
    return Task(
        goal="Search for laptop and add Laptop Pro 14 to cart",
        start_url=f"{site_url}/index.html",
        slots={"query": "laptop"},
        success_text_contains="Added to cart: Laptop Pro 14",
        max_steps=10,
        **kw,
    )


def never_llm(prompt, shot):
    raise AssertionError("LLM should not be called")


async def test_decision_only_run(driver, cfg, site_url):
    dec = FakeDecisionClient(heuristic_policy)
    agent = Agent(driver, dec, FakeLLM(never_llm), cfg)
    res = await agent.run(shop_task(site_url))
    assert res.status == "success", res.to_dict()
    kinds = [s.action["kind"] for s in res.steps]
    assert kinds == ["type", "click", "click", "click"]
    assert res.usage["llm_calls"] == 0 and res.usage["decision_calls"] == 4
    assert res.usage["output_tokens"] == 0


async def test_low_confidence_escalates_to_llm(driver, cfg, site_url):
    def unsure(inputs, qs):
        a = heuristic_policy(inputs, qs)
        a["target"] = Answer("choice", 0.4, choice=a["target"].choice)
        return a

    def llm_policy(prompt, shot):
        assert "(Escalated: low_confidence)" in prompt
        page = prompt.split("Elements:")[1]
        if 'searchbox "Search products"' in page and 'value="laptop"' not in page:
            ref = int(page.split('searchbox "Search products"')[0].rsplit("[", 1)[1].split("]")[0])
            return Action("type", ref=ref, text="laptop", submit=True)
        return Action("finish", answer="stop")

    llm = FakeLLM(llm_policy)
    res = await Agent(driver, FakeDecisionClient(unsure), llm, cfg).run(shop_task(site_url))
    assert res.steps[0].escalated == "low_confidence"
    assert res.steps[0].action["source"] == "llm"
    assert res.usage["llm_calls"] >= 1 and res.usage["llm_cost_usd"] > 0


async def test_vision_route_sends_screenshot(driver, cfg, site_url):
    def wants_vision(inputs, qs):
        a = heuristic_policy(inputs, qs)
        a["route"] = Answer("choice", 0.95, choice="vision")
        return a

    shots = []

    def llm_policy(prompt, shot):
        shots.append(shot)
        return Action("finish", answer="seen")

    res = await Agent(driver, FakeDecisionClient(wants_vision), FakeLLM(llm_policy), cfg).run(shop_task(site_url))
    assert res.status == "finished" and shots[0] and shots[0][:2] == b"\xff\xd8"
    assert res.usage["image_tokens"] == 280


async def test_risk_stops_for_user(driver, cfg, site_url):
    def risky(inputs, qs):
        a = heuristic_policy(inputs, qs)
        a["risk"] = Answer("noul", 0.9, yes=0.9)
        return a

    res = await Agent(driver, FakeDecisionClient(risky), FakeLLM(never_llm), cfg).run(shop_task(site_url))
    assert res.status == "needs_user" and len(res.steps) == 1


async def test_done_question_finishes(driver, cfg, site_url):
    def done(inputs, qs):
        a = heuristic_policy(inputs, qs)
        a["done"] = Answer("noul", 0.95, yes=0.95)
        return a

    t = shop_task(site_url)
    t.success_text_contains = None
    res = await Agent(driver, FakeDecisionClient(done), FakeLLM(never_llm), cfg).run(t)
    assert res.status == "finished"


async def test_replay_cache_makes_second_run_free(pool, cfg, site_url, tmp_path):
    cache = ReplayCache(str(tmp_path / "cache.json"))
    dec = FakeDecisionClient(heuristic_policy)
    orch = Orchestrator(cfg, pool, dec, FakeLLM(never_llm), cache)
    first = await orch.run_task(shop_task(site_url))
    assert first.status == "success" and first.usage["decision_calls"] == 4
    second = await orch.run_task(shop_task(site_url))
    assert second.status == "success", second.to_dict()
    assert second.usage["calls"] == 0
    assert all(s.action["source"] == "cache" for s in second.steps)
    assert ReplayCache(str(tmp_path / "cache.json")).__len__() == 4  # persisted


async def test_parallel_contexts(pool, cfg, site_url):
    orch = Orchestrator(cfg, pool, FakeDecisionClient(heuristic_policy), FakeLLM(never_llm))
    tasks = [shop_task(site_url) for _ in range(4)]
    tasks.append(Task(goal="Search for phone and add Phone X to cart", start_url=f"{site_url}/index.html",
                      slots={"query": "phone"}, success_text_contains="Added to cart: Phone X", max_steps=10))
    results = await orch.run_many(tasks)
    assert [r.status for r in results] == ["success"] * 5, [r.to_dict() for r in results]


async def test_consecutive_failures_stop(driver, cfg, site_url):
    def unsure(inputs, qs):
        a = heuristic_policy(inputs, qs)
        a["target"] = Answer("choice", 0.1, choice="none")
        return a

    llm = FakeLLM(lambda p, s: Action("click", ref=9999))
    res = await Agent(driver, FakeDecisionClient(unsure), llm, cfg).run(shop_task(site_url))
    assert res.status == "error" and len(res.steps) == 3


async def test_empty_page_never_sends_one_option_choice(driver, cfg, site_url, tmp_path):
    (tmp_path / "e.html").write_text("<html><body><p>nothing to click</p></body></html>")
    seen = []

    def policy(inputs, qs):
        seen.append(qs)
        return heuristic_policy(inputs, qs)

    shots = []
    llm = FakeLLM(lambda p, s: (shots.append(s), Action("finish", answer="empty"))[1])
    await driver.page.set_content("<html><body><p>nothing to click</p></body></html>")
    agent = Agent(driver, FakeDecisionClient(policy), llm, cfg)
    agent.d.goto = lambda url: driver.page.wait_for_timeout(1)  # stay on the set_content page
    res = await agent.run(Task(goal="do something", start_url="about:blank", max_steps=2))
    assert not seen  # decision API not called with <2 options
    assert res.status == "finished" and shots[0] is not None  # escalated with a screenshot


async def test_decision_api_error_escalates(driver, cfg, site_url):
    def boom(inputs, qs):
        raise RuntimeError("Decisions API 400")

    llm = FakeLLM(lambda p, s: Action("finish", answer="fallback"))
    res = await Agent(driver, FakeDecisionClient(boom), llm, cfg).run(shop_task(site_url))
    assert res.status == "finished" and res.steps[0].escalated == "decision_error"


async def test_no_scroll_when_confident_visible_target(driver, cfg, site_url):
    """Regression: route said 'scroll' (>= tau_target) although a visible element was a confident pick."""
    def scrolly(inputs, qs):
        a = heuristic_policy(inputs, qs)
        a["route"] = Answer("choice", 0.9, choice="scroll", probabilities={"scroll": 0.9, "act": 0.1})
        return a

    res = await Agent(driver, FakeDecisionClient(scrolly), FakeLLM(never_llm), cfg).run(shop_task(site_url))
    assert res.status == "success", res.to_dict()
    assert [s.action["kind"] for s in res.steps] == ["type", "click", "click", "click"]


async def test_no_scroll_when_page_has_nothing_below(driver, cfg, site_url):
    """A scroll route on a page that does not continue below must not scroll (old code scrolled blindly)."""
    def policy(inputs, qs):
        a = heuristic_policy(inputs, qs)
        a["target"] = Answer("choice", 0.3, choice="none")
        a["route"] = Answer("choice", 0.95, choice="scroll", probabilities={"scroll": 0.95})
        return a

    llm = FakeLLM(lambda p, s: Action("finish", answer="stop"))
    t = shop_task(site_url)
    t.start_url = f"{site_url}/product.html?name=Phone"
    res = await Agent(driver, FakeDecisionClient(policy), llm, cfg).run(t)
    assert res.steps[0].action["kind"] != "scroll" and res.steps[0].escalated == "low_confidence"


async def test_scroll_still_used_when_target_is_below(driver, cfg, site_url):
    def policy(inputs, qs):
        a = heuristic_policy(inputs, qs)
        a["target"] = Answer("choice", 0.3, choice="none")
        a["route"] = Answer("choice", 0.9, choice="scroll", probabilities={"scroll": 0.9})
        return a

    llm = FakeLLM(lambda p, s: Action("finish", answer="stop"))
    res = await Agent(driver, FakeDecisionClient(policy), llm, cfg).run(shop_task(site_url))  # index.html is long
    assert res.steps[0].action["kind"] == "scroll" and res.steps[0].action["source"] == "decision"
