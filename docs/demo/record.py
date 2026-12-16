#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.66.0"]
# ///
"""Record the demo video from a live deployment.

A real browser walks the same path as docs/try-it.md on the real system, and
what it showed becomes docs/demo/demo.mp4. Nothing is staged: the workspace is
created by the click you see, the agents' work is theirs, and the waits are
sped up, never replaced.

  record.py take   [--out work/demo/take]   drive the browser, keep every frame and a timeline
  record.py render [--out work/demo/take]   turn a take into demo.mp4, poster.png and preview.gif
  record.py cards  [--out work/demo/take]   only draw the title, end and caption images (to look at them)

How it works. The browser's own screencast gives a frame whenever the page
changes, each with its time. `take` saves them and writes timeline.json: a
list of scenes, each with a caption and a speed. `render` plays every frame
for as long as it was really on screen, divided by its scene's speed (raised,
if need be, so that no wait takes more than twelve seconds of video), and
puts the caption in a strip below the page, so a caption never covers what it
describes. A scene that was sped up says so in its caption strip.

Signing in. The browser is handed an API token as a cookie; no password is
typed and none appears on screen. The Report covers the product's password
until someone presses "show", and this script does not press it.

Env:   CODER_URL, DEMO_SESSION_TOKEN (the API token of the account that stars
       in the video; a member is enough), DEMO_USERNAME
       DEMO_CHROMIUM (optional: path to a Chromium binary; default: Playwright's own)
Needs: ffmpeg on PATH for `render`.
"""

import argparse
import asyncio
import base64
import json
import math
import os
import pathlib
import shutil
import subprocess
import sys
import time

from playwright.async_api import async_playwright

HERE = pathlib.Path(__file__).resolve().parent

# The page is 1280x660 CSS pixels at 1.5x, so a frame is 1920x990; the caption
# strip takes the remaining 90 rows of a 1080p picture. The scale is the
# browser's real one (a launch flag), not an emulated one: the screencast
# delivers emulated pages at 1x, which is soft at 1080p.
VIEW = {"width": 1280, "height": 660}
SCALE = 1.5
WIDTH, PAGE_HEIGHT, STRIP = 1920, 990, 90
FPS = 30
MAX_WAIT = 12  # seconds of video that any sped-up scene may take

WORKSPACE = "aurora"
BRAND = "Aurora Assist"
# Says which thing is meant: the banner is a record in the product's database, not a line of code,
# and a request that leaves an agent to guess the target took fourteen minutes instead of two.
REQUEST = f"The banner at the top says Welcome to {BRAND}. Make it also say the office is closed on Friday."
REQUEST_MODEL = "glm-5.3-flash"  # a small change, on the small model

TITLE = ("Coder reference architecture", "A workspace per task. A key per workspace. A bill per person.")
END = ("github.com/kyryl-opens-ml/coder-reference-architecture", "scoreinforce.com/coder-reference-architecture")

# A dot that follows the mouse and a ring on every click: a headless browser
# draws no cursor of its own, and a click nobody saw looks like a jump cut.
CURSOR = """
(() => {
  if (window.top !== window || window.__demoCursor) return;
  window.__demoCursor = true;
  const make = () => {
    const dot = document.createElement('div');
    dot.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;width:18px;height:18px;margin:-9px 0 0 -9px;' +
      'border-radius:50%;background:rgba(255,255,255,.92);border:2px solid rgba(0,0,0,.75);box-shadow:0 1px 6px rgba(0,0,0,.5);' +
      'left:-40px;top:-40px;transition:transform .12s';
    document.documentElement.appendChild(dot);
    addEventListener('mousemove', (e) => { dot.style.left = e.clientX + 'px'; dot.style.top = e.clientY + 'px'; }, true);
    addEventListener('mousedown', () => { dot.style.transform = 'scale(1.9)'; }, true);
    addEventListener('mouseup', () => { dot.style.transform = 'scale(1)'; }, true);
  };
  if (document.documentElement) make(); else addEventListener('DOMContentLoaded', make);
})();
"""


def env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        sys.exit(f"{name} is not set")
    return value


SCREENCAST = {"format": "jpeg", "quality": 92, "everyNthFrame": 2}

# Two pixels in the bottom right corner change between two near-black colours: nothing a viewer
# can see, and enough for the browser to draw the page again and send a frame of it.
NUDGE = """() => new Promise(done => {
  let dot = document.getElementById('take-nudge');
  if (!dot) {
    dot = document.createElement('div');
    dot.id = 'take-nudge';
    dot.style.cssText = 'position:fixed;right:0;bottom:0;width:2px;height:2px;z-index:2147483647;pointer-events:none';
    document.documentElement.appendChild(dot);
  }
  dot.dataset.on = dot.dataset.on === '1' ? '0' : '1';
  dot.style.background = dot.dataset.on === '1' ? 'rgb(12,13,16)' : 'rgb(12,13,15)';
  requestAnimationFrame(() => requestAnimationFrame(done));
})"""


class Take:
    """Frames from whichever page is in front, and the scenes they belong to."""

    def __init__(self, out: pathlib.Path):
        self.out = out
        # A new take is recorded beside the last one and replaces it only once it has pictures:
        # a take that fails to start (no browser, no sign-in) leaves the last one in place.
        self.frames_dir = out / "frames.new"
        if self.frames_dir.exists():
            shutil.rmtree(self.frames_dir)
        self.frames_dir.mkdir(parents=True)
        self.frames: list[dict] = []
        self.scenes: list[dict] = []
        self.front = None
        self.sessions = {}

    async def watch(self, page) -> None:
        """Start the screencast of a page. Only the page in front is kept."""
        session = await page.context.new_cdp_session(page)
        self.sessions[page] = session

        def on_frame(params):
            asyncio.ensure_future(session.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]}))
            if page is not self.front:
                return
            name = "%06d.jpg" % len(self.frames)
            (self.frames_dir / name).write_bytes(base64.b64decode(params["data"]))
            self.frames.append({"file": name, "t": params["metadata"]["timestamp"]})

        session.on("Page.screencastFrame", on_frame)
        await session.send("Page.startScreencast", SCREENCAST)

    async def show(self, page) -> None:
        """Bring a page to the front: its frames are the video from now on."""
        self.front = page
        await page.bring_to_front()
        # A page that is not changing sends no frame, and the picture would stay on the page before
        # it. Repaint two pixels in a corner until a frame of this page arrives, so the cut is clean.
        seen = len(self.frames)
        for _ in range(40):
            await page.evaluate(NUDGE)
            await page.wait_for_timeout(60)
            if len(self.frames) > seen:
                return
        sys.exit("no picture from the page that was brought to the front")

    def scene(self, caption: str, speed: float = 1.0) -> None:
        """Everything from now until the next scene carries this caption and speed."""
        self.scenes.append({"t": time.time(), "caption": caption, "speed": speed})
        print("  scene:", caption, "" if speed == 1 else f"({speed:g}x)", flush=True)

    def save(self) -> None:
        if not self.frames:
            return
        kept = self.out / "frames"
        if kept.exists():
            shutil.rmtree(kept)
        self.frames_dir.rename(kept)
        self.frames_dir = kept
        (self.out / "timeline.json").write_text(json.dumps({"frames": self.frames, "scenes": self.scenes, "end": time.time()}, indent=1))


async def glide(page, locator, click: bool = True) -> None:
    """Move the mouse to an element the way a hand would, then click it."""
    await locator.scroll_into_view_if_needed()
    box = await locator.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    await page.mouse.move(x, y, steps=24)
    await page.wait_for_timeout(250)
    if click:
        await page.mouse.down()
        await page.wait_for_timeout(110)
        await page.mouse.up()


async def scroll_to(page, locator, top: int = 90) -> None:
    """Smooth-scroll so an element sits near the top of the page."""
    await locator.evaluate(
        "(el, top) => window.scrollTo({top: el.getBoundingClientRect().top + window.scrollY - top, behavior: 'smooth'})", top
    )
    await page.wait_for_timeout(1100)


async def launch(p, padding: int = 0):
    """A headless Chromium whose pages are VIEW at SCALE. `padding` is the height the window spends on its own frame."""
    return await p.chromium.launch(
        executable_path=os.environ.get("DEMO_CHROMIUM") or None,
        headless=True,
        args=[f"--force-device-scale-factor={SCALE}", f"--window-size={VIEW['width']},{VIEW['height'] + padding}"],
    )


async def window_padding(p) -> int:
    """How much taller than the page a window has to be: measured, because it differs between Chromium builds."""
    browser = await launch(p)
    page = await (await browser.new_context(no_viewport=True)).new_page()
    padding = VIEW["height"] - await page.evaluate("innerHeight")
    await browser.close()
    return padding


async def wait_for_status(page, report_url: str, done, minutes: float) -> dict:
    """Poll the workspace's own status until `done(status)`; a wait by condition, never by the clock."""
    deadline = time.time() + minutes * 60
    while time.time() < deadline:
        response = await page.request.get(report_url + "status.json")
        if response.ok:
            status = await response.json()
            if done(status):
                return status
        await page.wait_for_timeout(4000)
    sys.exit("gave up waiting: the workspace did not get there in %g minutes" % minutes)


def request_judged(status: dict) -> bool:
    """The plain-words request has been delivered and its check has run."""
    asked = [d for d in status.get("deliveries") or [] if d.get("kind") == "request"]
    return bool(asked) and not status.get("current") and asked[-1].get("verdict") in ("PASS", "FAIL")


async def take(out: pathlib.Path) -> None:
    coder = env("CODER_URL").rstrip("/")
    token = env("DEMO_SESSION_TOKEN")
    user = env("DEMO_USERNAME")
    report_url = f"{coder}/@{user}/{WORKSPACE}.main/apps/report/"
    rec = Take(out)

    async with async_playwright() as p:
        browser = await launch(p, await window_padding(p))
        context = await browser.new_context(no_viewport=True, color_scheme="dark")
        await context.add_cookies(
            # Bound to the deployment's own address (not to a domain and its subdomains), as Coder sets it.
            [{"name": "coder_session_token", "value": token, "url": coder + "/", "secure": True, "httpOnly": True}]
        )
        await context.add_init_script(CURSOR)
        page = await context.new_page()
        await rec.watch(page)

        signed_in = False
        try:
            # 1. One template.
            await page.goto(coder + "/templates", wait_until="networkidle")
            if "/login" in page.url:
                sys.exit("Coder did not accept the token: it sent the browser to its sign-in page. Nothing was recorded.")
            signed_in = True
            await rec.show(page)
            rec.scene("One template for the whole team: the product, six coding agents, and the walls around them.")
            await page.wait_for_timeout(2200)
            await glide(page, page.get_by_role("link", name="Create Workspace").first)
            await page.wait_for_url("**/workspace**")
            await page.get_by_role("button", name="Create workspace").wait_for()
            await page.wait_for_timeout(1200)

            # 2. Say what the workspace is for.
            rec.scene("Say what the workspace is for: a plan of tickets, a brand, a daily budget.")
            name = page.locator("input[id$='-workspace-name']")
            await glide(page, name)
            await name.fill("")
            await name.press_sequentially(WORKSPACE, delay=60)
            budget = page.locator("input[type='number']").first
            await glide(page, budget)
            await budget.fill("")
            await budget.press_sequentially("3", delay=60)
            await glide(page, page.locator("button[id$='-autonomous']"))
            await glide(page, page.locator("button[id$='-whitelabel']"))
            brand = page.locator("input[type='text']:not([id$='-workspace-name'])").first
            await glide(page, brand)
            await brand.fill("")
            await brand.press_sequentially(BRAND, delay=55)
            await glide(page, page.locator("button[id$='-on']"))
            await page.wait_for_timeout(900)
            await glide(page, page.get_by_role("button", name="Create workspace"))
            await page.wait_for_url(f"**/@{user}/{WORKSPACE}**", timeout=60000)

            # 3. A sandbox of its own.
            rec.scene("Coder builds it: a gateway key for this workspace, then a sandbox of its own.", speed=6)
            await page.get_by_role("link", name="Report").wait_for(timeout=240000)
            await page.get_by_text("open 3").first.wait_for(timeout=120000)
            await page.wait_for_timeout(800)
            rec.scene("Running. Every button is a tool in the sandbox; the row below is live.")
            await page.wait_for_timeout(4500)

            # 4. Three agents, nobody attached.
            rec.scene("Nobody is attached. Three agents take one ticket each; the workspace judges the result.", speed=24)
            status = await wait_for_status(page, report_url, lambda s: s.get("autopilot") == "done", minutes=15)
            print("  plan verdict:", status.get("verdict"), flush=True)
            rec.scene("The plan is done.")
            await page.wait_for_timeout(3500)

            # 5. The Report. Its page is opened only now: a page behind another one sends no frames,
            # so opening it earlier would have frozen the picture of the wait.
            report = await context.new_page()
            await rec.watch(report)
            await report.goto(report_url, wait_until="domcontentloaded")
            await report.get_by_role("heading", name="The plan").wait_for()
            await rec.show(report)
            rec.scene("The workspace's Report: the verdict, the bill, what the boundary refused.")
            await report.wait_for_timeout(4200)
            rec.scene("For each ticket: who delivered it, on which model, how long, for how much, and the check that judged it.")
            await scroll_to(report, report.get_by_role("heading", name="The plan"))
            await report.wait_for_timeout(5200)

            # 6. The product.
            await scroll_to(report, report.get_by_role("heading", name="The product"))
            rec.scene("The product is running in the workspace. One click opens it, signed in.")
            async with context.expect_page() as opened:
                await glide(report, report.locator("button[data-signin]"))
            product = await opened.value
            await rec.watch(product)
            await product.wait_for_url("**/c/**", timeout=90000)
            # The product keeps a connection open, so it is never "network idle": wait for its message box.
            await product.locator("textarea").first.wait_for(timeout=90000)
            await product.wait_for_timeout(1500)
            await rec.show(product)
            rec.scene(f"LibreChat, rebranded as {BRAND} by the agents: the banner at the top, the name at the bottom.")
            await product.wait_for_timeout(5500)

            # 7. Ask for a change in plain words.
            await rec.show(report)
            rec.scene("Ask for a change in plain words.")
            box = report.locator("textarea[name='text']")
            await glide(report, box)
            await box.press_sequentially(REQUEST, delay=30)
            await report.wait_for_timeout(600)
            await glide(report, report.locator("select[name='model']"), click=False)  # a click would open the native list over the page
            await report.locator("select[name='model']").select_option(REQUEST_MODEL)
            await report.wait_for_timeout(900)
            await glide(report, report.locator("button[data-post='request']"))
            rec.scene("A harness writes the check first, then makes the change. The workspace runs the check.", speed=20)
            status = await wait_for_status(report, report_url, request_judged, minutes=20)
            print("  request verdict:", [d.get("verdict") for d in status["deliveries"] if d.get("kind") == "request"], flush=True)
            await report.reload(wait_until="domcontentloaded")
            await scroll_to(report, report.get_by_role("heading", name="Requests"))
            rec.scene("Delivered, and judged by the check that was written before the change.")
            await report.wait_for_timeout(5200)

            # 8. The proof: the product itself, then the bill.
            await product.reload(wait_until="domcontentloaded")
            await product.locator("textarea").first.wait_for(timeout=90000)
            await rec.show(product)
            rec.scene("The product, with the change in it.")
            await product.wait_for_timeout(4800)
            await rec.show(report)
            await scroll_to(report, report.get_by_role("heading", name="Spend and egress"))
            rec.scene("Every model call went through the gateway on this workspace's own key. This is its bill.")
            await report.wait_for_timeout(6000)
        finally:
            # Keep what was recorded even when a step fails: a partial take still renders, and shows where it
            # stopped. A take that never got past the sign-in page has nothing worth the last take's place.
            if signed_in:
                rec.scene("")
                rec.save()
            await browser.close()
    print("take saved:", out, f"({len(rec.frames)} frames, {len(rec.scenes)} scenes)")


# --- render -----------------------------------------------------------------------

CARD_CSS = """
  html, body { margin: 0; background: transparent; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif; color: #f2f2f2; }
  .card { width: 1920px; height: 1080px; background: #0b0c0e; display: flex; flex-direction: column; justify-content: center; padding: 0 160px; box-sizing: border-box; }
  .card h1 { font-size: 84px; font-weight: 600; letter-spacing: -0.02em; margin: 0 0 28px; }
  .card p { font-size: 40px; color: #a8adb7; margin: 0; line-height: 1.35; }
  .card .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 38px; color: #f2f2f2; margin: 0 0 22px; }
  .card .label { font-size: 24px; letter-spacing: .08em; text-transform: uppercase; color: #7d838e; margin: 0 0 12px; }
  .strip { width: 1920px; height: 90px; background: #0b0c0e; border-top: 1px solid #23262b; box-sizing: border-box; display: flex; align-items: center; padding: 0 48px; gap: 24px; }
  .strip span { font-size: 31px; line-height: 1.15; }
  .strip b { font: 600 22px ui-monospace, SFMono-Regular, Menlo, monospace; color: #0b0c0e; background: #c5e1a5; padding: 5px 12px; white-space: nowrap; }
"""


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def draw_cards(out: pathlib.Path, scenes: list[dict]) -> dict:
    """Draw the title card, the end card and one caption strip per scene, as images."""
    cards = out / "cards"
    cards.mkdir(parents=True, exist_ok=True)
    pages = {
        "title": (f"<div class='card'><h1>{esc(TITLE[0])}</h1><p>{esc(TITLE[1])}</p></div>", 1920, 1080),
        "end": (
            f"<div class='card'><p class='label'>The code</p><p class='mono'>{esc(END[0])}</p>"
            f"<p class='label' style='margin-top:44px'>The design</p><p class='mono'>{esc(END[1])}</p></div>",
            1920,
            1080,
        ),
    }
    for i, scene in enumerate(scenes):
        speed = "" if scene["speed"] == 1 else f"<b>{scene['speed']:g}× speed</b>"
        pages[f"caption-{i:02d}"] = (f"<div class='strip'><span>{esc(scene['caption'])}</span>{speed}</div>", 1920, STRIP)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get("DEMO_CHROMIUM") or None, headless=True)
        for name, (body, width, height) in pages.items():
            page = await browser.new_page(viewport={"width": width, "height": height})
            await page.set_content(f"<style>{CARD_CSS}</style>{body}")
            await page.screenshot(path=str(cards / f"{name}.png"))
            await page.close()
        await browser.close()
    return {name: cards / f"{name}.png" for name in pages}


def ffmpeg(*args: str) -> None:
    result = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    if result.returncode:
        sys.exit("ffmpeg failed:\n" + result.stderr[-2000:])


def settle_speeds(timeline: dict) -> None:
    """A wait is as long as the agents took, which differs from take to take. No
    sped-up scene may last more than MAX_WAIT seconds in the video: its speed is
    raised until it fits, and the caption strip shows the speed that was used."""
    scenes = timeline["scenes"]
    for i, scene in enumerate(scenes):
        stop = scenes[i + 1]["t"] if i + 1 < len(scenes) else timeline["end"]
        if scene["speed"] > 1 and (stop - scene["t"]) / scene["speed"] > MAX_WAIT:
            scene["speed"] = math.ceil((stop - scene["t"]) / MAX_WAIT)


def plan(timeline: dict) -> list[dict]:
    """Each scene's frames, with how long each one stays on screen in the video."""
    frames, scenes = timeline["frames"], timeline["scenes"]
    out = []
    for i, scene in enumerate(scenes):
        if not scene["caption"]:
            continue  # the closing mark
        start, stop = scene["t"], scenes[i + 1]["t"] if i + 1 < len(scenes) else timeline["end"]
        inside = [f for f in frames if start <= f["t"] < stop]
        # The picture at the scene's first moment is the last frame before it.
        before = [f for f in frames if f["t"] < start]
        shown = ([{"file": before[-1]["file"], "t": start}] if before else []) + inside
        steps = []
        for j, frame in enumerate(shown):
            until = shown[j + 1]["t"] if j + 1 < len(shown) else stop
            steps.append({"file": frame["file"], "seconds": max(until - frame["t"], 0) / scene["speed"]})
        steps = thin(steps)
        seconds = sum(s["seconds"] for s in steps)
        # A caption needs time to be read, however fast its scene went.
        need = max(2.2, len(scene["caption"]) / 19)
        if steps and seconds < need:
            steps[-1]["seconds"] += need - seconds
        out.append({"index": i, "caption": scene["caption"], "speed": scene["speed"], "steps": steps})
    return out


def thin(steps: list[dict], shortest: float = 1 / FPS) -> list[dict]:
    """No picture may be on screen for less than one frame of the video. The
    browser sends pictures in bursts (sixty a second while something moves), and
    a sped-up scene squeezes them closer still; written out as they are, each
    would be stretched to a whole frame and the scene would run long. So a
    picture that follows one still short of a frame is dropped, and its time
    goes to the one before it. The scene keeps its length."""
    kept: list[dict] = []
    for step in steps:
        if kept and kept[-1]["seconds"] < shortest:
            kept[-1]["seconds"] += step["seconds"]
        else:
            kept.append(dict(step))
    return kept


async def render(out: pathlib.Path) -> None:
    timeline = json.loads((out / "timeline.json").read_text())
    settle_speeds(timeline)
    scenes = plan(timeline)
    cards = await draw_cards(out, timeline["scenes"])
    build = out / "build"
    build.mkdir(exist_ok=True)
    parts = []

    def still(image: pathlib.Path, seconds: float, name: str) -> None:
        target = build / f"{name}.mp4"
        ffmpeg(
            "-loop",
            "1",
            "-t",
            f"{seconds}",
            "-i",
            str(image),
            "-vf",
            f"fps={FPS},format=yuv420p",
            "-c:v",
            "libx264",
            "-crf",
            "18",
            str(target),
        )
        parts.append(target)

    still(cards["title"], 3.0, "00-title")
    for scene in scenes:
        listing = build / f"scene-{scene['index']:02d}.txt"
        lines = ["ffconcat version 1.0"]
        for step in scene["steps"]:
            lines += [f"file '{(out / 'frames' / step['file']).resolve()}'", f"duration {max(step['seconds'], 1 / FPS):.4f}"]
        # ffmpeg's list format needs the last picture named twice to honour its duration, and then
        # plays it twice as long; -t below cuts the scene to the length that was planned.
        lines.append(f"file '{(out / 'frames' / scene['steps'][-1]['file']).resolve()}'")
        length = sum(max(step["seconds"], 1 / FPS) for step in scene["steps"])
        listing.write_text("\n".join(lines) + "\n")
        target = build / f"scene-{scene['index']:02d}.mp4"
        # The page on top, its caption strip underneath. One frame rate for every part, set after the
        # two are stacked: stacking emits a frame whenever either input has one, and parts at
        # different rates do not join to their own length.
        ffmpeg(
            "-f", "concat", "-safe", "0", "-i", str(listing), "-framerate", str(FPS), "-loop", "1", "-i", str(cards[f"caption-{scene['index']:02d}"]),
            "-filter_complex", f"[0:v]scale={WIDTH}:{PAGE_HEIGHT}:flags=lanczos[page];[page][1:v]vstack=inputs=2:shortest=1,fps={FPS},format=yuv420p[v]",
            "-map", "[v]", "-t", f"{length:.3f}", "-r", str(FPS), "-c:v", "libx264", "-crf", "18", str(target),
        )  # fmt: skip
        parts.append(target)
    still(cards["end"], 4.0, "99-end")

    joined = build / "parts.txt"
    joined.write_text("ffconcat version 1.0\n" + "".join(f"file '{p.resolve()}'\n" for p in parts))
    video = HERE / "demo.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(joined), "-c:v", "libx264", "-crf", "23", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(video))  # fmt: skip
    # The poster is the Report, not the title card: a still that shows the thing.
    if not scenes:
        sys.exit("nothing to render: the take has no captioned scene")
    with_report = [s for s in scenes if "Report" in s["caption"]]
    poster_scene = with_report[0] if with_report else scenes[len(scenes) // 2]
    shutil.copy(build / f"scene-{poster_scene['index']:02d}.mp4", build / "poster-source.mp4")
    ffmpeg("-sseof", "-0.5", "-i", str(build / "poster-source.mp4"), "-frames:v", "1", "-update", "1", str(HERE / "poster.png"))
    # A short silent loop for a README: the whole video, small and at six frames a second.
    ffmpeg(
        "-i", str(video), "-vf", "fps=6,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=4",
        "-loop", "0", str(HERE / "preview.gif"),
    )  # fmt: skip
    total = 3.0 + 4.0 + sum(sum(step["seconds"] for step in s["steps"]) for s in scenes)
    print(
        f"{video}: about {total:.0f} s, {video.stat().st_size / 1e6:.1f} MB; preview.gif {(HERE / 'preview.gif').stat().st_size / 1e6:.1f} MB"
    )
    for s in scenes:
        print("  %5.1f s  %s%s" % (sum(x["seconds"] for x in s["steps"]), s["caption"], "" if s["speed"] == 1 else f"  ({s['speed']:g}x)"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=["take", "render", "cards"])
    parser.add_argument("--out", default="work/demo/take", help="where a take's frames and timeline are kept (default: work/demo/take)")
    args = parser.parse_args()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.command == "take":
        asyncio.run(take(out))
    elif args.command == "render":
        asyncio.run(render(out))
    else:
        timeline = json.loads((out / "timeline.json").read_text())
        settle_speeds(timeline)
        print("\n".join(str(path) for path in asyncio.run(draw_cards(out, timeline["scenes"])).values()))


if __name__ == "__main__":
    main()
