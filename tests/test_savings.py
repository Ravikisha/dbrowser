"""Token-saving features: dedupe, short lines, answer-on-screen, margin rule, two-stage candidates, scroll route."""

from dbrowser.actions import Action
from dbrowser.agent import Agent, Task
from dbrowser.decision import Answer, FakeDecisionClient
from dbrowser.generative import FakeLLM
from dbrowser.observe import Element
from dbrowser.rank import dedupe

from .fakes import heuristic_policy, with_overrides


def no_llm(p, s):
    raise AssertionError("LLM should not be called")


def el(i, role, name, href=None, ctx=None):
    return Element(id=i, tag="a" if role == "link" else "button", role=role, name=name, bbox=(0, 0, 1, 1), href=href, ctx=ctx)


def test_dedupe_merges_twins_keeps_most_descriptive():
    els = [
        el(1, "link", "", "/Sony-WH-1000XM5-Headphones/dp/B09XS7JWHH/ref=sr_1_1?a=1"),
        el(2, "link", "Sony WH-1000XM5 Wireless", "/Sony-WH-1000XM5-Headphones/dp/B09XS7JWHH/ref=sr_1_1?a=2"),
        el(3, "link", "45 comments", "item?id=1"),
        el(4, "link", "12 comments", "item?id=2"),
        el(5, "button", "Add", ctx="Laptop"),
        el(6, "button", "Add", ctx="Phone"),
    ]
    out = dedupe(els)
    assert [e.id for e in out] == [2, 3, 4, 5, 6]


def test_short_lines_drop_tracking_query():
    e = el(
        9,
        "link",
        "Sony WH-1000XM5",
        "https://www.amazon.in/Sony-WH/dp/B09XS7JWHH/ref=sr_1_1?crid=3K&dib=eyJ2IjoiMSJ9eyJ2IjoiMSJ9",
    )
    assert e.line() == '[9] link "Sony WH-1000XM5" href=/Sony-WH/dp/B09XS7JWHH/ref=sr_1_1'
    assert "crid" in e.line(short=False)


async def test_answer_on_screen_finishes_with_one_read(driver, cfg, site_url):
    dec = FakeDecisionClient(with_overrides(answer=Answer("noul", 0.95, yes=0.95)))
    llm = FakeLLM(no_llm, json_policy=lambda p: {"found": True, "answer": "Price: $999"} if "PAGE TEXT" in p else {})
    t = Task(
        goal="What is the price of Laptop Pro 14?",
        start_url=f"{site_url}/product.html?name=Laptop%20Pro%2014",
        max_steps=5,
        auto_slots=False,
    )
    res = await Agent(driver, dec, llm, cfg).run(t)
    assert res.status == "finished" and res.answer == "Price: $999"
    assert len(dec.requests) == 1 and res.steps[0].escalated == "answer"


async def test_margin_rule_acts_on_clear_winner(driver, cfg, site_url):
    def target(inputs, qs):
        key = next(k for k, v in qs["target"].criteria.items() if '"Search"' in v)
        return Answer("choice", 0.6, choice=key, probabilities={key: 0.6, "none": 0.2, "x": 0.2})

    t = Task(goal="Click search", start_url=f"{site_url}/index.html", max_steps=1, auto_slots=False)
    res = await Agent(driver, FakeDecisionClient(with_overrides(target=target)), FakeLLM(no_llm), cfg).run(t)
    assert res.steps[0].action["kind"] == "click" and res.steps[0].action["source"] == "decision"
    cfg.opt_margin = False
    res2 = await Agent(
        driver, FakeDecisionClient(with_overrides(target=target)), FakeLLM(lambda p, s: Action("finish", answer="llm")), cfg
    ).run(t)
    assert res2.steps[0].action["source"] == "llm"  # ablation: without the margin rule it escalates


async def test_two_stage_asks_small_then_next_batch(driver, cfg, site_url):
    cfg.top_k_first = 3
    calls = []

    def policy(inputs, qs):
        calls.append(list(qs["target"].criteria))
        a = heuristic_policy(inputs, qs)
        names = qs["target"].criteria
        hit = next((k for k, v in names.items() if '"Cart"' in v), None)  # "Cart" is NOT in the goal: ranked low
        a["target"] = Answer("choice", 0.95, choice=hit) if hit else Answer("choice", 0.9, choice="none")
        a.setdefault("route", Answer("choice", 0.9, choice="act"))
        return a

    t = Task(goal="Search products for a laptop", start_url=f"{site_url}/index.html", max_steps=1, auto_slots=False)
    res = await Agent(driver, FakeDecisionClient(policy), FakeLLM(no_llm), cfg).run(t)
    assert len(calls) == 2 and len(calls[0]) == 4
    assert not any('"Cart"' in str(k) for k in calls[0])  # 3 candidates + "none", then the next batch
    assert res.steps[0].action["kind"] == "click" and res.steps[0].decision["target2"]["choice"].startswith("e")


async def test_scroll_route_scrolls_instead_of_escalating(driver, cfg, site_url):
    route = Answer("choice", 0.55, choice="scroll", probabilities={"scroll": 0.55, "act": 0.3, "think": 0.15})
    dec = FakeDecisionClient(with_overrides(target=Answer("choice", 0.9, choice="none"), route=route))
    t = Task(goal="Find the newsletter", start_url=f"{site_url}/index.html", max_steps=1, auto_slots=False)
    res = await Agent(driver, dec, FakeLLM(no_llm), cfg).run(t)
    assert res.steps[0].action["kind"] == "scroll" and res.steps[0].action["source"] == "decision"
