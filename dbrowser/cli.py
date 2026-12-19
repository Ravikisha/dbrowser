"""Command line.

    python -m dbrowser.cli serve [--port 8000] [--contexts 4] [--show]
    python -m dbrowser.cli run "goal" https://start.url [--slot key=value ...]
    python -m dbrowser.cli mcp                   # MCP server for AI tools (needs `serve` running)
    python -m dbrowser.cli probe-decision        # one real Decisions API call, prints raw JSON
    python -m dbrowser.cli observe https://url   # print the compact observation (no API key needed)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from .config import Config


def _slots(items: list[str]) -> dict[str, str]:
    out = {}
    for it in items or []:
        k, _, v = it.partition("=")
        out[k.strip()] = v
    return out


async def _run(args) -> None:
    from .agent import Task
    from .browser import BrowserPool
    from .cache import ReplayCache
    from .decision import GeminiDecisionClient
    from .generative import GeminiLLM
    from .orchestrator import Orchestrator

    cfg = Config()
    if args.headed:
        cfg.headless = False
        cfg.show_actions = True
    async with BrowserPool(cfg, 1) as pool:
        orch = Orchestrator(cfg, pool, GeminiDecisionClient(cfg), GeminiLLM(cfg), ReplayCache(f"{cfg.trace_dir}/replay_cache.json"))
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
        text = obs.serialize(els)
        print(text)
        print(f"\n-- {len(obs.elements)} elements, {len(els)} shown, ~{len(text) // 4} tokens", file=sys.stderr)


async def _probe() -> None:
    from .decision import GeminiDecisionClient, Question, text_block

    c = GeminiDecisionClient(Config())
    resp = await c.decide(
        [text_block("TASK: search for laptops\nElements:\n[1] link \"Home\"\n[2] searchbox \"Search\"\n[3] button \"Go\"")],
        {
            "target": Question("choice", "Which element should be used next?", {"e1": "link Home", "e2": "searchbox Search", "e3": "button Go"}),
            "done": Question("noul", "Is the task complete?"),
        },
    )
    print(json.dumps(resp.raw, indent=2))
    print(f"latency {resp.latency_ms:.0f} ms, input tokens {resp.input_tokens}")
    await c.aclose()


def package_extension() -> str:
    """Zip the extension for upload to the Chrome Web Store (private/unlisted listing)."""
    import zipfile
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    ext = root / "extension"
    manifest = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))
    out = root / "dist" / f"dbrowser-extension-{manifest['version']}.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(ext.rglob("*")):
            if f.is_file() and f.suffix in (".json", ".js", ".html", ".png", ".css", ".woff2", ".svg"):
                z.write(f, f.relative_to(ext).as_posix())
    return str(out)


def main() -> None:
    p = argparse.ArgumentParser(prog="dbrowser")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--contexts", type=int, default=4)
    s.add_argument("--show", action="store_true", help="visible Chrome, outline each action before doing it")
    s.add_argument("--profile", default=None, help="persistent Chrome profile dir (keeps logins between runs)")
    r = sub.add_parser("run")
    r.add_argument("goal")
    r.add_argument("url")
    r.add_argument("--slot", action="append")
    r.add_argument("--max-steps", type=int, default=None)
    r.add_argument("--headed", action="store_true")
    o = sub.add_parser("observe")
    o.add_argument("url")
    o.add_argument("--goal", default="")
    sub.add_parser("probe-decision")
    sub.add_parser("sync-extension", help="copy page scripts from dbrowser/browser into extension/")
    bn = sub.add_parser("bench", help="benchmark / ablation runs on a task file (see dbrowser/bench.py)")
    bn.add_argument("tasks")
    bn.add_argument("--variants", default="full,none,llm_only")
    bn.add_argument("--repeat", type=int, default=1)
    bn.add_argument("--out", default="bench_results.csv")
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
            raise SystemExit(f"Refusing to serve on {args.host} without DB_API_TOKEN: anyone on the network could "
                             "control the connected browsers. Set DB_API_TOKEN in .env, or use --host 127.0.0.1.")
        if args.show:
            cfg.headless, cfg.show_actions = False, True
        if args.profile:
            cfg.profile_dir = args.profile
        print(f"UI: http://{args.host}:{args.port}/")
        uvicorn.run(create_app(cfg, max_contexts=args.contexts), host=args.host, port=args.port)
    elif args.cmd == "run":
        asyncio.run(_run(args))
    elif args.cmd == "observe":
        asyncio.run(_observe(args))
    elif args.cmd == "sync-extension":
        import shutil
        from pathlib import Path

        root = Path(__file__).resolve().parent
        for name in ("extractor.js", "pending.js", "cursor.js"):
            shutil.copyfile(root / "browser" / name, root.parent / "extension" / name)
        print("extension scripts synced")
    elif args.cmd == "bench":
        from .bench import main as bench_main

        bench_main(args.tasks, args.variants, args.repeat, args.out)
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
        from .retention import prune
        from .redact import redact_file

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
