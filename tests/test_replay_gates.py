"""Workflow replay must honour the same approval rules as the live agent, and must not store credentials."""

import json

from dbrowser.decision import FakeDecisionClient
from dbrowser.generative import FakeLLM
from dbrowser.ledger import Ledger
from dbrowser.rules import SiteRules
from dbrowser.workflows import Replayer, Workflow

from .fakes import heuristic_policy


def no_llm(p, s):
    raise AssertionError("LLM should not be called")


def buy_workflow(site_url, approval=None) -> Workflow:
    step = {
        "step": 0,
        "url": f"{site_url}/injection_hidden_only.html",
        "action": {"kind": "click", "ref": 3},
        "target": {"sig": "button|Buy now|", "role": "button", "name": "Buy now", "ctx": None},
    }
    if approval:
        step["approval"] = approval
    return Workflow.from_result("buy", "Buy it", {"steps": [step], "start_url": f"{site_url}/injection_hidden_only.html"})


class Approver:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    async def __call__(self, req):
        self.asked.append(req)
        return self.answer


def replayer(driver, cfg, mode, rules=None, approver=None):
    return Replayer(
        driver,
        FakeDecisionClient(heuristic_policy),
        FakeLLM(no_llm),
        cfg,
        Ledger(cfg.prices),
        rules or SiteRules(),
        approver,
        None,
        mode,
    )


async def test_auto_mode_replay_stops_at_recorded_payment(driver, cfg, site_url):
    """REAL HOLE (fixed): Auto replay answered 'auto' to every recorded approval, payments included."""
    res = await replayer(driver, cfg, "auto").run(buy_workflow(site_url, "payment:approve"), task_id="t")
    assert res.status == "needs_user" and "Confirm payment" in res.answer
    assert "Order placed" not in await driver.page_text()


async def test_auto_mode_replay_pays_only_when_rules_allow(driver, cfg, site_url):
    res = await replayer(driver, cfg, "auto", SiteRules(auto_payments=True)).run(
        buy_workflow(site_url, "payment:approve"), task_id="t"
    )
    assert res.steps[0].approval == "payment:auto" and "Order placed" in await driver.page_text()


async def test_replay_checks_the_label_even_if_nothing_was_recorded(driver, cfg, site_url):
    """Workflows saved before approvals were label-checked have no approval on their Buy now step."""
    ap = Approver("reject")
    res = await replayer(driver, cfg, "ask", approver=ap).run(buy_workflow(site_url), task_id="t")
    assert ap.asked and ap.asked[0]["kind"] == "payment" and res.status == "rejected"
    assert "Order placed" not in await driver.page_text()


async def test_replay_without_approver_stops(driver, cfg, site_url):
    res = await replayer(driver, cfg, "ask").run(buy_workflow(site_url), task_id="t")
    assert res.status == "needs_user"


def test_saved_workflow_does_not_keep_typed_credentials():
    secret = "tr0ub4dor" + "&3xyz"
    result = {
        "slots": {"user": "me", "password": secret},
        "steps": [
            {
                "step": 0,
                "url": "http://x/",
                "action": {"kind": "type", "ref": 1, "text": "me"},
                "slot_key": "user",
                "target": {"sig": "textbox|Username|", "role": "textbox", "name": "Username"},
            },
            {
                "step": 1,
                "url": "http://x/",
                "action": {"kind": "type", "ref": 2, "text": secret},
                "slot_key": "password",
                "target": {"sig": "textbox|Password|", "role": "textbox", "name": "Password"},
            },
        ],
    }
    wf = Workflow.from_result("login", "log in", result)
    assert secret not in json.dumps(wf.to_dict())
    assert wf.slots == {"user": "me", "password": ""} and wf.steps[0].text == "me" and wf.steps[1].text is None
