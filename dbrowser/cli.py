"""Command line (installed as `dbrowser`; `python -m dbrowser.cli` works too).

dbrowser serve [--port 8000] [--contexts 4] [--show]
dbrowser run "goal" https://start.url [--slot key=value ...]
dbrowser mcp                   # MCP server for AI tools (needs `serve` running)
dbrowser probe-decision        # one real Decisions API call, prints raw JSON
dbrowser observe https://url   # print the compact observation (no API key needed)
dbrowser doctor [--online]     # check the install and say what is missing
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys

from .config import Config

EPILOG = """examples:
  dbrowser doctor                          check your setup (add --online to test the Decisions API)
  dbrowser observe https://news.ycombinator.com --goal "open the top story"
  dbrowser run "add the mouse to the cart" https://shop.example.com
  dbrowser serve --show                    backend + UI on http://127.0.0.1:8000/, visible browser
  dbrowser mcp                             MCP stdio server for Claude, Cursor and other MCP clients

docs: https://github.com/Ravikisha/dbrowser
"""


def get_version() -> str:
    """Installed package version, falling back to dbrowser.__version__ in a source checkout."""
    try:
        from importlib.metadata import PackageNotFoundError, version

        try:
            return version("dbrowser")
        except PackageNotFoundError:
            pass
    except Exception:
        pass
    from . import __version__

    return __version__


def _slots(items: list[str]) -> dict[str, str]:
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        out[k.strip()] = v
    return out


def _max_cost(value: str) -> float:
    try:
        amount = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number; expected a positive amount in USD, like 0.05") from None
    if not math.isfinite(amount) or amount <= 0:
        raise argparse.ArgumentTypeError("expected a positive finite amount in USD")
    return amount


async def _run(args) -> None:
    from .agent import Task
    from .browser import BrowserPool
    from .cache import ReplayCache
    from .decision import create_backend
    from .generative import make_llm
    from .orchestrator import Orchestrator

    cfg = Config()
    if args.max_cost is not None:
        cfg.max_task_cost_usd = args.max_cost
    if args.headed:
        cfg.headless = False
        cfg.show_actions = True
    async with BrowserPool(cfg, 1) as pool:
        orch = Orchestrator(cfg, pool, create_backend(cfg), make_llm(cfg), ReplayCache(f"{cfg.trace_dir}/replay_cache.json"))
        res = await orch.run_task(Task(goal=args.goal, start_url=args.url, slots=_slots(args.slot), max_steps=args.max_steps))
        print(json.dumps(res.to_dict(), indent=2))


async def _observe(args) -> None:
    from .browser import BrowserPool, PageDriver
    from .rank import top_k

    cfg = Config()
    async with BrowserPool(cfg, 1) as pool, pool.context() as ctx:
        d = PageDriver(await ctx.new_page(), cfg)
        await d.goto(args.url)
        await d.settle()
        obs = await d.observe()
        els = top_k(obs.elements, args.goal, cfg.top_k) if args.goal else obs.elements
        if args.json:
            text = json.dumps([{"ref": e.id, "role": e.role, "name": e.name, "href": e.href, "context": e.ctx} for e in els])
        else:
            text = obs.serialize(els)
        print(text)
        # The token estimate is for what the model would be sent (the text form), even when --json is printed.
        model_tokens = len(obs.serialize(els)) // 4
        print(f"\n-- {len(obs.elements)} elements, {len(els)} shown, ~{model_tokens} tokens", file=sys.stderr)


async def _probe() -> None:
    from .doctor import probe_decision

    resp = await probe_decision(Config())
    print(json.dumps(resp.raw, indent=2))
    print(f"latency {resp.latency_ms:.0f} ms, input tokens {resp.input_tokens}")


def package_extension() -> str:
    """Zip the extension for upload to the Chrome Web Store (private/unlisted listing)."""
    import zipfile
    from pathlib import Path

    from .paths import extension_dir

    root = Path(__file__).resolve().parent.parent
    ext = extension_dir()
    manifest = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))
    out_dir = root / "dist" if (root / "extension").is_dir() else Path.cwd() / "dist"
    out = out_dir / f"dbrowser-extension-{manifest['version']}.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(ext.rglob("*")):
            if f.is_file() and f.suffix in (".json", ".js", ".html", ".png", ".css", ".woff2", ".svg"):
                z.write(f, f.relative_to(ext).as_posix())
    return str(out)


def main() -> None:
    p = argparse.ArgumentParser(
        prog="dbrowser",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Decision-first, low-token browser automation: backend, CLI and MCP server.",
    )
    p.add_argument("--version", action="version", version=f"dbrowser {get_version()}")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="start the backend and web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--contexts", type=int, default=4)
    s.add_argument("--show", action="store_true", help="visible Chrome, outline each action before doing it")
    s.add_argument("--profile", default=None, help="persistent Chrome profile dir (keeps logins between runs)")
    r = sub.add_parser("run", help="run one task with the built-in browser and print the result JSON")
    r.add_argument("goal")
    r.add_argument("url")
    r.add_argument("--slot", action="append")
    r.add_argument("--max-steps", type=int, default=None)
    r.add_argument(
        "--max-cost", type=_max_cost, metavar="USD", help="override DB_MAX_TASK_COST for this run with a positive USD limit"
    )
    r.add_argument("--headed", action="store_true")
    o = sub.add_parser("observe", help="print what the model would see for a URL (no model calls)")
    o.add_argument("url")
    o.add_argument("--goal", default="")
    o.add_argument("--json", action="store_true", help="print the selected elements as a JSON list")
    sub.add_parser("probe-decision", help="one real Decisions API call, prints the raw JSON")
    dr = sub.add_parser("doctor", help="check API key, Chromium, extension, port and (with --online) the Decisions API")
    dr.add_argument("--online", action="store_true", help="also make one real Decisions API call (costs a fraction of a cent)")
    dr.add_argument("--json", action="store_true", help="machine-readable output")
    dr.add_argument("--skip-launch", action="store_true", help="do not start Chromium to test it")
    dr.add_argument("--host", default="127.0.0.1", help="host you plan to serve on (affects the token check)")
    dr.add_argument("--port", type=int, default=8000)
    sub.add_parser("sync-extension", help="copy page scripts from dbrowser/browser into extension/")
    bn = sub.add_parser("bench", help="benchmark / ablation runs on a task file (see dbrowser/bench.py)")
    bn.add_argument("tasks")
    bn.add_argument("--variants", default="full,none,llm_only")
    bn.add_argument("--repeat", type=int, default=1)
    bn.add_argument("--out", default="bench_results.csv")
    bn.add_argument("--site", default=None, help="folder to serve as {site} (default: tests/site), e.g. examples/demo-shop")
    sub.add_parser("package-extension", help="zip extension/ into dist/ for the Chrome Web Store")
    ca = sub.add_parser("client", help="manage clients offline: client add NAME | client list")
    ca.add_argument("action", choices=["add", "list"])
    ca.add_argument("name", nargs="?")
    ca.add_argument("--admin", action="store_true")
    sub.add_parser("mcp", help="MCP stdio server (bridge to a running backend; env DB_SERVER)")
    tr = sub.add_parser("traces", help="traces prune --older-than DAYS [--dry-run] | traces redact FILE [--out PATH]")
    tr.add_argument("action", choices=["prune", "redact"])
    tr.add_argument("file", nargs="?")
    tr.add_argument("--older-than", type=float, default=None, metavar="DAYS")
    tr.add_argument("--dry-run", action="store_true")
    tr.add_argument("--out", default=None)
    args = p.parse_args()

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    if args.cmd == "serve":
        import uvicorn

        from .server import create_app

        cfg = Config()
        if args.host not in ("127.0.0.1", "localhost", "::1") and not cfg.api_token:
            raise SystemExit(
                f"Refusing to serve on {args.host} without DB_API_TOKEN: anyone on the network could "
                "control the connected browsers. Set DB_API_TOKEN in .env, or use --host 127.0.0.1."
            )
        if args.show:
            cfg.headless, cfg.show_actions = False, True
        if args.profile:
            cfg.profile_dir = args.profile
        print(f"UI: http://{args.host}:{args.port}/")
        uvicorn.run(create_app(cfg, max_contexts=args.contexts), host=args.host, port=args.port)
    elif args.cmd == "doctor":
        from .doctor import main as doctor_main

        raise SystemExit(doctor_main(args.online, args.json, not args.skip_launch, args.host, args.port))
    elif args.cmd == "run":
        asyncio.run(_run(args))
    elif args.cmd == "observe":
        asyncio.run(_observe(args))
    elif args.cmd == "sync-extension":
        import shutil
        from pathlib import Path

        root = Path(__file__).resolve().parent
        for name in ("identity.js", "extractor.js", "pending.js", "cursor.js"):
            shutil.copyfile(root / "browser" / name, root.parent / "extension" / name)  # source checkout only
        print("extension scripts synced")
    elif args.cmd == "bench":
        from .bench import main as bench_main

        bench_main(args.tasks, args.variants, args.repeat, args.out, args.site)
    elif args.cmd == "package-extension":
        print(package_extension())
    elif args.cmd == "client":
        from .clients import ClientRegistry

        cfg = Config()
        reg = ClientRegistry(f"{cfg.data_dir}/clients.json", cfg.api_token)
        if args.action == "add":
            if not args.name:
                raise SystemExit("client add NAME")
            c = reg.create(args.name, args.admin)
            print(f"client {c.id} '{c.name}' token: {c.token}   (shown once; give it to the client)")
        else:
            for c in reg.list():
                print(f"{c.id:10} {c.name:20} admin={c.admin} rules={c.rules}")
    elif args.cmd == "traces":
        from .redact import redact_file
        from .retention import prune

        cfg = Config()
        if args.action == "prune":
            days = args.older_than if args.older_than is not None else cfg.trace_retention_days
            if days <= 0:
                raise SystemExit("traces prune --older-than DAYS (or set DB_TRACE_RETENTION_DAYS)")
            print(prune(cfg.trace_dir, days, args.dry_run, cfg.data_dir).summary())
        else:
            if not args.file:
                raise SystemExit("traces redact FILE")
            out, n = redact_file(args.file, args.out)
            print(f"wrote {out} ({n} line(s) changed). Read it before sharing: redaction is best effort.")
    elif args.cmd == "mcp":
        from .mcp_server import main as mcp_main

        mcp_main()
        return
    elif args.cmd == "probe-decision":
        asyncio.run(_probe())


if __name__ == "__main__":
    main()
