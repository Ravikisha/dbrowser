"""Approvals, login pause, site rules, dropdowns, auto slots, row context, iframes, modes, parallel fill."""

import asyncio

from dbrowser.actions import Action
from dbrowser.agent import Agent, Task
from dbrowser.cache import ReplayCache
from dbrowser.decision import Answer, FakeDecisionClient
from dbrowser.generative import SLOT_PROMPT, FakeLLM
from dbrowser.rules import SiteRules

from .fakes import with_overrides

PAY = Answer("choice", 0.9, choice="payment", probabilities={"payment": 0.9, "none": 0.1})
LOGIN = Answer("choice", 0.95, choice="login", probabilities={"login": 0.95, "none": 0.05})


def no_llm(p, s):
    raise AssertionError("LLM should not be called")


def product_task(site_url, **kw):
    return Task(
        goal="Add Laptop Pro 14 to cart",
        start_url=f"{site_url}/product.html?name=Laptop%20Pro%2014",
        success_text_contains="Added to cart: Laptop Pro 14",
        max_steps=4,
        auto_slots=False,
        **kw,
    )


async def test_payment_step_waits_for_approval_and_runs(driver, cfg, site_url):
    asked = []

    async def approver(req):
        asked.append(req)
        return "approve"

    agent = Agent(driver, FakeDecisionClient(with_overrides(risk_kind=PAY)), FakeLLM(no_llm), cfg, approver=approver)
    res = await agent.run(product_task(site_url))
    assert res.status == "success", res.to_dict()
    assert asked[0]["kind"] == "payment" and asked[0]["title"].startswith("Confirm payment")
    assert asked[0]["action"]["kind"] == "click" and "Add to cart" in asked[0]["detail"]
    assert res.steps[0].approval == "payment:approve"


async def test_rejected_step_is_not_executed(driver, cfg, site_url):
    async def approver(req):
        return "reject"

    agent = Agent(driver, FakeDecisionClient(with_overrides(risk_kind=PAY)), FakeLLM(no_llm), cfg, approver=approver)
    res = await agent.run(product_task(site_url))
    assert res.status == "rejected" and "Confirm payment" in res.answer
    assert "Added to cart" not in await driver.page_text()


async def test_no_approver_stops_with_reason(driver, cfg, site_url):
    agent = Agent(driver, FakeDecisionClient(with_overrides(risk_kind=PAY)), FakeLLM(no_llm), cfg)
    res = await agent.run(product_task(site_url))
    assert res.status == "needs_user" and res.answer.startswith("Confirm payment")


async def test_approved_steps_never_cached(driver, cfg, site_url, tmp_path):
    cache = ReplayCache(str(tmp_path / "c.json"))

    async def approver(req):
        return "approve"

    agent = Agent(driver, FakeDecisionClient(with_overrides(risk_kind=PAY)), FakeLLM(no_llm), cfg, cache=cache, approver=approver)
    assert (await agent.run(product_task(site_url))).status == "success"
    assert len(cache) == 0


async def test_login_pauses_until_user_continues(driver, cfg, site_url):
    calls = {"n": 0}

    def kind(inputs, qs):
        calls["n"] += 1
        return LOGIN if "Sign in to Demo Shop" in inputs[0]["text"] else Answer("choice", 0.9, choice="none")

    asked = []

    async def approver(req):
        asked.append(req)
        # simulate the user logging in by hand: the page moves on
        await driver.page.goto(f"{site_url}/product.html?name=Laptop%20Pro%2014")
        return "continue"

    t = Task(
        goal="Add Laptop Pro 14 to cart",
        start_url=f"{site_url}/login.html",
        auto_slots=False,
        success_text_contains="Added to cart: Laptop Pro 14",
        max_steps=5,
    )
    agent = Agent(driver, FakeDecisionClient(with_overrides(risk_kind=kind)), FakeLLM(no_llm), cfg, approver=approver)
    res = await agent.run(t)
    assert asked[0]["kind"] == "login" and asked[0]["options"] == ["continue", "reject"]
    assert res.steps[0].approval == "login:continue"
    assert res.status == "success", res.to_dict()


async def test_blocked_site(driver, cfg, site_url):
    agent = Agent(driver, FakeDecisionClient(with_overrides()), FakeLLM(no_llm), cfg, rules=SiteRules(block=["127.0.0.1"]))
    res = await agent.run(product_task(site_url))
    assert res.status == "blocked" and "blocked" in res.answer


async def test_allow_list_blocks_navigation_elsewhere(driver, cfg, site_url):
    llm = FakeLLM(lambda p, s: Action("navigate", url="https://example.org/"))

    def unsure(inputs, qs):
        return Answer("choice", 0.1, choice="none")

    rules = SiteRules(allow=["127.0.0.1"])
    agent = Agent(driver, FakeDecisionClient(with_overrides(target=unsure)), llm, cfg, rules=rules)
    res = await agent.run(product_task(site_url))
    assert res.status == "blocked" and "example.org" in res.answer


async def test_host_rule_requires_approval_for_every_action(driver, cfg, site_url):
    asked = []

    async def approver(req):
        asked.append(req["kind"])
        return "approve"

    rules = SiteRules(approve_hosts=["127.0.0.1"])
    agent = Agent(driver, FakeDecisionClient(with_overrides()), FakeLLM(no_llm), cfg, rules=rules, approver=approver)
    res = await agent.run(product_task(site_url))
    assert res.status == "success" and asked == ["host"]


async def test_select_from_known_value_without_extra_call(driver, cfg, site_url):
    def pick_select(inputs, qs):
        key = next(k for k, v in qs["target"].criteria.items() if "combobox" in v)
        return Answer("choice", 0.95, choice=key)

    dec = FakeDecisionClient(with_overrides(target=pick_select))
    t = Task(goal="Set quantity", start_url=f"{site_url}/product.html?name=X", slots={"qty": "3"}, max_steps=1, auto_slots=False)
    res = await Agent(driver, dec, FakeLLM(no_llm), cfg).run(t)
    assert res.steps[0].action["kind"] == "select" and res.steps[0].action["option"] == "3"
    assert res.steps[0].slot_key == "qty"
    assert len(dec.requests) == 1  # no follow-up option question
    assert await driver.page.eval_on_selector("#qty", "e => e.value") == "3"


async def test_select_by_decision_option_question(driver, cfg, site_url):
    def pick_select(inputs, qs):
        key = next(k for k, v in qs["target"].criteria.items() if "combobox" in v)
        return Answer("choice", 0.95, choice=key)

    dec = FakeDecisionClient(with_overrides(target=pick_select))
    t = Task(goal="Set quantity to 2", start_url=f"{site_url}/product.html?name=X", max_steps=1, auto_slots=False)
    res = await Agent(driver, dec, FakeLLM(no_llm), cfg).run(t)
    assert res.steps[0].action == {
        "kind": "select",
        "ref": res.steps[0].action["ref"],
        "option": "2",
        "direction": "down",
        "source": "decision",
        "confidence": 0.9,
    }
    assert len(dec.requests) == 2
    assert await driver.page.eval_on_selector("#qty", "e => e.value") == "2"


async def test_auto_slots_from_prompt(driver, cfg, site_url):
    llm = FakeLLM(no_llm, json_policy=lambda p: {"query": "laptop"} if p.startswith(SLOT_PROMPT) else {})
    t = Task(
        goal="Search the shop for laptop and add Laptop Pro 14 to cart",
        start_url=f"{site_url}/index.html",
        success_text_contains="Added to cart: Laptop Pro 14",
        max_steps=6,
    )
    res = await Agent(driver, FakeDecisionClient(with_overrides()), llm, cfg).run(t)
    assert res.slots == {"query": "laptop"}
    assert res.status == "success", res.to_dict()
    assert res.steps[0].action["kind"] == "type" and res.steps[0].action["source"] == "decision"
    assert res.usage["llm_calls"] == 1  # just the extraction


async def test_row_context_disambiguates(driver, site_url):
    await driver.goto(f"{site_url}/list.html")
    await driver.settle()
    obs = await driver.observe()
    lines = {e.name: e.line() for e in obs.elements}
    assert 'ctx="2. A new image model from a big lab"' in lines["473 comments"]
    adds = [e for e in obs.elements if e.name == "Add"]
    assert {a.ctx.split(" ")[0] for a in adds} == {"Laptop", "Phone"}
    assert adds[0].signature != adds[1].signature


async def test_same_origin_iframe_is_readable_and_actionable(driver, site_url):
    await driver.goto(f"{site_url}/frame.html")
    await driver.settle()
    obs = await driver.observe()
    box = next(e for e in obs.elements if e.role == "searchbox")
    assert box.frame == 1
    await driver.type(box.id, "phone")
    frame = next(f for f in driver.page.frames if f.url.endswith("index.html"))
    assert await frame.eval_on_selector("#q", "e => e.value") == "phone"


# ---------------------------------------------------------------- modes
async def test_strict_mode_asks_before_every_action(driver, cfg, site_url):
    asked = []

    async def approver(req):
        asked.append(req["kind"])
        return "approve"

    t = Task(
        goal="Search for laptop and add Laptop Pro 14 to cart",
        start_url=f"{site_url}/index.html",
        slots={"query": "laptop"},
        success_text_contains="Added to cart: Laptop Pro 14",
        max_steps=6,
        auto_slots=False,
        mode="strict",
    )
    res = await Agent(driver, FakeDecisionClient(with_overrides()), FakeLLM(no_llm), cfg, approver=approver).run(t)
    assert res.status == "success" and asked == ["step"] * 4
    assert all(s.approval == "step:approve" for s in res.steps)


async def test_auto_mode_never_asks(driver, cfg, site_url):
    async def approver(req):
        raise AssertionError("auto mode must not ask")

    agent = Agent(
        driver,
        FakeDecisionClient(with_overrides(risk_kind=PAY)),
        FakeLLM(no_llm),
        cfg,
        approver=approver,
        rules=SiteRules(auto_payments=True),
    )
    res = await agent.run(product_task(site_url, mode="auto"))
    assert res.status == "success" and res.steps[0].approval == "payment:auto"


async def test_auto_mode_does_not_pay_unless_allowed(driver, cfg, site_url):
    async def approver(req):
        raise AssertionError("auto mode must not ask")

    agent = Agent(driver, FakeDecisionClient(with_overrides(risk_kind=PAY)), FakeLLM(no_llm), cfg, approver=approver)
    res = await agent.run(product_task(site_url, mode="auto"))
    assert res.status == "needs_user" and "doesn't pay" in res.answer
    assert "Added to cart" not in await driver.page_text()


async def test_auto_mode_stops_at_login_without_waiting(driver, cfg, site_url):
    async def approver(req):
        raise AssertionError("auto mode must not ask")

    t = Task(goal="Add Laptop Pro 14 to cart", start_url=f"{site_url}/login.html", auto_slots=False, max_steps=3, mode="auto")
    res = await Agent(driver, FakeDecisionClient(with_overrides(risk_kind=LOGIN)), FakeLLM(no_llm), cfg, approver=approver).run(t)
    assert res.status == "needs_user" and "auto mode doesn't wait" in res.answer


async def test_unreadable_start_page_goes_to_search_and_screenshot_failure_is_survivable(driver, cfg, site_url, monkeypatch):
    import dbrowser.agent as agent_mod

    monkeypatch.setattr(agent_mod, "SEARCH_START", f"{site_url}/index.html")
    await driver.page.goto("about:blank")

    async def broken_shot(*a, **k):
        raise RuntimeError("The 'activeTab' permission is not in effect")

    driver.screenshot = broken_shot
    calls = {"n": 0}

    def llm_policy(prompt, shot):
        calls["n"] += 1
        assert shot is None
        if calls["n"] == 1:
            raise RuntimeError("generateContent 503: overloaded")
        return Action("finish", answer="ok")

    def blind(inputs, qs):
        return Answer("choice", 0.9, choice="vision")

    t = Task(goal="Search for laptop", start_url=None, auto_slots=False, max_steps=5)
    res = await Agent(driver, FakeDecisionClient(with_overrides(route=blind)), FakeLLM(llm_policy), cfg).run(t)
    kinds = [(s.action["kind"], s.escalated, bool(s.error)) for s in res.steps]
    assert kinds[0] == ("navigate", "unreadable_page", False)
    assert kinds[1][2] is True  # the 503 became a failed step, not a crashed run
    assert res.status == "finished" and res.answer == "ok"


# ---------------------------------------------------------------- parallel cursors on one page
async def test_parallel_fill_one_decision_call_actions_overlap(driver, cfg, site_url):
    import time as _t

    cfg.show_actions = True
    cfg.show_delay_ms = 300
    spans = []
    real_type, real_select = driver.type, driver.select

    async def slow_type(ref, text, submit=False, expect=None):
        t0 = _t.perf_counter()
        await asyncio.sleep(0.3)
        await real_type(ref, text, submit, expect=expect)
        spans.append((t0, _t.perf_counter()))

    async def slow_select(ref, option, expect=None):
        t0 = _t.perf_counter()
        await asyncio.sleep(0.3)
        await real_select(ref, option, expect=expect)
        spans.append((t0, _t.perf_counter()))

    driver.type, driver.select = slow_type, slow_select
    cursors_seen = []
    real_hl = driver.highlight

    async def spy_hl(*a, **k):
        await real_hl(*a, **k)
        cursors_seen.append(
            await driver.page.evaluate(
                "() => document.querySelector('.__db_hl') ? document.querySelector('.__db_hl').shadowRoot.querySelectorAll('.cur').length : 0"
            )
        )

    driver.highlight = spy_hl
    dec = FakeDecisionClient(with_overrides())
    t = Task(
        goal="Create an account",
        start_url=f"{site_url}/form.html",
        max_steps=1,
        auto_slots=False,
        slots={"first_name": "Ravi", "last_name": "K", "email": "r@example.com", "city": "Pune"},
    )
    res = await Agent(driver, dec, FakeLLM(no_llm), cfg).run(t)
    step = res.steps[0]
    assert step.action["kind"] == "fill_many" and len(step.action["fields"]) == 4
    assert len(dec.requests) == 1 and len(dec.requests[0][1]) >= 4  # ONE request, one question per field
    assert max(cursors_seen) >= 2  # several cursors on the page at once
    starts, ends = [a for a, _ in spans], [b for _, b in spans]
    assert max(starts) < min(ends)  # all four actions overlapped in time
    vals = await driver.page.evaluate("() => [fn.value, ln.value, em.value, city.value]")
    assert vals == ["Ravi", "K", "r@example.com", "Pune"]


async def test_parallel_fill_is_recorded_as_replayable_steps(driver, cfg, site_url):
    from dbrowser.workflows import Workflow

    t = Task(
        goal="Create an account",
        start_url=f"{site_url}/form.html",
        max_steps=1,
        auto_slots=False,
        slots={"first_name": "Ravi", "last_name": "K", "email": "r@example.com", "city": "Pune"},
    )
    res = await Agent(driver, FakeDecisionClient(with_overrides()), FakeLLM(no_llm), cfg).run(t)
    wf = Workflow.from_result("signup", t.goal, res.to_dict())
    assert [s.kind for s in wf.steps] == ["type", "type", "type", "select"]
    assert {s.slot_key for s in wf.steps} == {"first_name", "last_name", "email", "city"}
