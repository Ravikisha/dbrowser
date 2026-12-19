"""Record a team of agents working in separate tabs of one Chromium window, with the extension loaded.

Each tab is recorded by Playwright (page video, so only page content is captured, never your desktop). The three
recordings are then put side by side with ffmpeg.

    pip install -e . imageio-ffmpeg
    python scripts/record_tabs_demo.py --out docs/assets/tabs.mp4

Needs GEMINI_API_KEY (in .env). It starts the demo shop and the backend itself and stops them at the end.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"
SITE_PORT, API_PORT = 8765, 8012


def http(method: str, url: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"content-type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def compose(ffmpeg: str, videos: list[Path], out: Path) -> None:
    """Side by side, cropped to the useful top part, one label per tab."""
    font = "C\\:/Windows/Fonts/segoeuib.ttf" if os.name == "nt" else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    args: list[str] = [ffmpeg, "-v", "error", "-y"]
    chains = []
    for i, v in enumerate(videos):
        args += ["-i", str(v)]
        chains.append(
            f"[{i}:v]trim=start=1,setpts=PTS-STARTPTS,fps=10,scale=560:-1,crop=560:250:0:0,"
            f"tpad=stop_mode=clone:stop_duration=2,drawbox=x=0:y=0:w=iw:h=32:color=0x4126d8@0.92:t=fill,"
            f"drawtext=fontfile='{font}':text='Tab {i + 1}  -  same window, own cursor':fontcolor=white:fontsize=17:x=12:y=7[v{i}]"
        )
    stack = "".join(f"[v{i}]" for i in range(len(videos))) + f"hstack=inputs={len(videos)}[out]"
    args += [
        "-filter_complex",
        ";".join(chains) + ";" + stack,
        "-map",
        "[out]",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "24",
        "-preset",
        "slow",
        "-movflags",
        "+faststart",
        str(out),
    ]
    subprocess.run(args, check=True)


async def main(out: Path, ffmpeg: str) -> None:
    from playwright.async_api import async_playwright

    work = Path(tempfile.mkdtemp(prefix="dbtabs_"))
    vids = work / "video"
    site = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "http.server",
            str(SITE_PORT),
            "--bind",
            "127.0.0.1",
            "--directory",
            str(ROOT / "examples" / "demo-shop"),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    srv = subprocess.Popen(
        [sys.executable, "-m", "dbrowser.cli", "serve", "--port", str(API_PORT)],
        cwd=work,
        env=dict(os.environ, DB_SHOW="1"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            try:
                http("GET", f"http://127.0.0.1:{API_PORT}/health")
                break
            except Exception:
                time.sleep(0.5)
        async with async_playwright() as pw:
            ctx = await pw.chromium.launch_persistent_context(
                str(work / "profile"),
                headless=True,
                channel="chromium",
                viewport={"width": 1280, "height": 720},
                record_video_dir=str(vids),
                record_video_size={"width": 1280, "height": 720},
                args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"],
            )
            sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
            await sw.evaluate(f"chrome.storage.local.set({{server: 'ws://127.0.0.1:{API_PORT}/ext', token: ''}})")
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            await page.goto(f"http://127.0.0.1:{SITE_PORT}/index.html")
            for _ in range(100):
                if http("GET", f"http://127.0.0.1:{API_PORT}/health").get("extension"):
                    break
                await asyncio.sleep(0.1)
            u = f"http://127.0.0.1:{SITE_PORT}/index.html"
            goal = "\n".join(
                f"Open {u}, type '{q}' in the search box, search, open the {name} and add it to the cart"
                for q, name in (("mouse", "Wireless Mouse"), ("keyboard", "Mechanical Keyboard"), ("hub", "USB-C Hub"))
            )
            team = http(
                "POST",
                f"http://127.0.0.1:{API_PORT}/teams",
                {"goal": goal, "browser": "extension", "mode": "auto", "layout": "tabs", "max_agents": 3, "show": True},
            )
            for _ in range(200):
                t = http("GET", f"http://127.0.0.1:{API_PORT}/teams/{team['id']}")
                if not t.get("live"):
                    break
                await asyncio.sleep(0.5)
            print("team", t["status"], [m["status"] for m in t["members"]], "cost", t.get("usage", {}).get("cost_usd"))
            await asyncio.sleep(2)
            await ctx.close()  # flushes the page videos
        files = sorted(vids.glob("*.webm"), key=lambda p: p.stat().st_ctime)
        team_tabs = files[-3:]  # the first file is the tab we opened ourselves
        print("composing", [f.name for f in team_tabs])
        compose(ffmpeg, team_tabs, out)
    finally:
        srv.terminate()
        site.terminate()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="tabs.mp4")
    ap.add_argument("--ffmpeg", default=None, help="path to ffmpeg (default: imageio-ffmpeg's)")
    a = ap.parse_args()
    ff = a.ffmpeg
    if not ff:
        import imageio_ffmpeg

        ff = imageio_ffmpeg.get_ffmpeg_exe()
    asyncio.run(main(Path(a.out), ff))
