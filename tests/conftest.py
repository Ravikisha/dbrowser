import asyncio
import functools
import http.server
import os
import sys
import threading
from pathlib import Path

import pytest

# The developer's own .env must not change what the tests check: real variables win over .env, so pin the defaults first.
os.environ["DB_DECISION_BACKEND"] = os.environ["DB_LLM_BACKEND"] = "gemini"

from dbrowser.browser import BrowserPool, PageDriver
from dbrowser.config import Config

SITE = Path(__file__).parent / "site"

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope="session")
def site_url():
    handler = functools.partial(_Quiet, directory=str(SITE))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def cfg(tmp_path):
    c = Config()
    c.api_key = "test-key"
    c.trace_dir = str(tmp_path / "traces")
    c.data_dir = str(tmp_path / "data")
    c.api_token = ""
    c.settle_quiet_ms = 150
    c.settle_cap_ms = 1500
    return c


@pytest.fixture
async def pool(cfg):
    async with BrowserPool(cfg, max_contexts=4) as p:
        yield p


@pytest.fixture
async def driver(pool, cfg):
    async with pool.context() as ctx:
        yield PageDriver(await ctx.new_page(), cfg)
