"""Deadlines and clear errors for anything that waits on the browser."""

import asyncio
import json

import pytest

from dbrowser.browser.page import ActionError, PageDriver, bounded
from dbrowser.ext_hub import ExtensionError, ExtensionHub


class FakeWS:
    """Stands in for a Starlette WebSocket; records what the hub sends."""

    def __init__(self, fail_send: bool = False):
        self.sent, self.fail_send, self.closed = [], fail_send, None

    async def send_text(self, text):
        if self.fail_send:
            raise RuntimeError("socket closed")
        self.sent.append(json.loads(text))

    async def close(self, code=1000):
        self.closed = code


async def test_hub_call_timeout_names_the_operation():
    hub = ExtensionHub()
    hub._ws = FakeWS()
    with pytest.raises(ExtensionError) as e:
        await hub.call("observe", timeout=0.05, tabId=1)
    assert "did not answer 'observe' within 0.05s" in str(e.value) and "asleep" in str(e.value)
    assert hub._pending == {}  # nothing leaks


async def test_hub_call_send_failure_is_an_extension_error():
    hub = ExtensionHub()
    hub._ws = FakeWS(fail_send=True)
    with pytest.raises(ExtensionError, match="could not send 'click'"):
        await hub.call("click", timeout=1)
    assert hub._pending == {}


async def test_no_extension_is_a_clear_error():
    with pytest.raises(ExtensionError, match="no browser extension connected"):
        await ExtensionHub().call("tabs")


async def test_reconnect_fails_inflight_calls_immediately():
    """Replies to calls sent on the old socket can never arrive; they used to wait out the full timeout."""
    hub = ExtensionHub()
    old = FakeWS()
    hub._ws = old
    task = asyncio.create_task(hub.call("observe", timeout=30))
    await asyncio.sleep(0.05)

    class NewWS(FakeWS):
        async def receive_text(self):
            await asyncio.sleep(3600)

    attach = asyncio.create_task(hub.attach(NewWS(), {"type": "hello"}))
    with pytest.raises(ExtensionError, match="reconnected"):
        await asyncio.wait_for(task, 2)
    assert old.closed == 4002
    attach.cancel()


async def test_bounded_reports_what_hung():
    with pytest.raises(ActionError, match="reading the page did not finish within 0.05s"):
        await bounded(asyncio.sleep(5), 0.05, "reading the page")
    assert await bounded(asyncio.sleep(0, "x"), 1, "noop") == "x"


async def test_observe_gives_up_with_the_reason(cfg, monkeypatch):
    class Page:
        async def evaluate(self, *a, **k):
            await asyncio.sleep(60)

        async def wait_for_load_state(self, *a, **k):
            return None

    d = PageDriver(Page(), cfg)
    monkeypatch.setattr("dbrowser.browser.page.bounded", _fast(bounded))
    with pytest.raises(ActionError, match="could not extract page state: reading the page did not finish"):
        await d.observe()


def _fast(real):
    async def run(aw, seconds, what):
        return await real(aw, 0.05, what)

    return run
