"""Photographs page.html and makes the mp4. Runs on the render queue (or here for stills and short samples).

capture.py PAGE SOUND OUT.mp4 [--from A --to Z]
capture.py PAGE --still T [T ...]
Only frames that differ from the one before are photographed; ffmpeg holds each until the next.
"""

import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

FPS = 25


def browser(p):
    args = ["--disable-gpu", "--mute-audio", "--force-color-profile=srgb"]
    if sys.platform == "darwin":
        return p.chromium.launch(channel="chrome", args=args, timeout=200_000)
    return p.chromium.launch(args=[*args, "--no-sandbox"], timeout=200_000)


def opened(b, page):
    errors = []
    pg = b.new_page(viewport={"width": 1920, "height": 1080})
    pg.set_default_timeout(200_000)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(f"file://{Path(page).resolve()}?capture", wait_until="load")
    pg.evaluate("window.ready")
    fonts = pg.evaluate("""[...document.fonts].map(f=>[f.family.replace(/["']/g,''),f.status])""")
    missing = {f for f, state in fonts if state != "loaded"} | ({"Noto Sans SC"} - {f for f, _ in fonts})
    if missing:
        errors.append("fonts that did not load: " + ", ".join(sorted(missing)))
    if errors:
        sys.exit("\n".join(errors))
    clips(pg)
    return pg


def clips(pg):
    """The page asks for the pictures of its clips one by one (window.shown): ffmpeg cuts them, they stay in memory and never
    touch the disk."""
    wins, got = pg.evaluate("typeof TL==='undefined'?{}:TL.clips||{}"), {}  # the cover has no TL

    def answer(route):
        name, k = route.request.url.split("/")[-2:]
        if name not in got:
            a, z, (x, y, w, h) = wins[name]
            raw = subprocess.run(["ffmpeg", "-v", "error", "-threads", "2", "-ss", str(a), "-t", str(z - a + 0.1), "-i", f"clips/{name}", "-an", "-vf",
                                  f"fps={FPS},crop={w}:{h}:{x}:{y},scale=860:740", "-c:v", "mjpeg", "-q:v", "2", "-f", "image2pipe", "-"],
                                 capture_output=True, check=True).stdout
            got.clear()  # one clip at a time
            got[name] = split(raw)
        pics = got[name]
        route.fulfill(body=pics[min(int(k), len(pics) - 1)], content_type="image/jpeg")

    if wins:
        pg.route("http://clip.invalid/**", answer)


def split(raw):
    """A stream of JPEGs -> its pictures. Each ends with FF D9, and the next begins with FF D8."""
    parts = raw.split(b"\xff\xd9\xff\xd8")
    return [(b"" if i == 0 else b"\xff\xd8") + x + (b"" if i == len(parts) - 1 else b"\xff\xd9") for i, x in enumerate(parts)]


def shots(page, frames):
    """(frame number, JPEG) of each frame, from a browser of its own."""
    from playwright.sync_api import sync_playwright

    t0 = time.time()
    with sync_playwright() as p:
        b = browser(p)
        pg = opened(b, page)
        for i, f in enumerate(frames):
            pg.evaluate(f"render({f / FPS}),shown()")
            yield f, pg.screenshot(type="jpeg", quality=94)
            if i % 200 == 0:
                print(f"{i}/{len(frames)} at {f / FPS:.0f} s, {time.time() - t0:.0f} s", flush=True)
        b.close()


def save(page, frames, tmp):
    for f, jpg in shots(page, frames):
        (tmp / f"{f:06d}.jpg").write_bytes(jpg)


def main():
    from playwright.sync_api import sync_playwright

    args = sys.argv[1:]
    opt = {k: float(args[args.index(k) + 1]) for k in ("--from", "--to") if k in args}
    with sync_playwright() as p:
        b = browser(p)
        pg = opened(b, args[0])
        if "--still" in args:
            for t in args[args.index("--still") + 1 :]:
                pg.evaluate(f"render({float(t)}),shown()" if t != "cover" else "0")
                pg.screenshot(path=f"still-{t}.jpg", type="jpeg", quality=88)
                wide = pg.evaluate("wide()")
                print(f"still-{t}.jpg", *(f"TOO WIDE {w}" for w in wide))
            return
        sound, out = args[1], Path(args[2])
        dur = pg.evaluate("TL.dur")
        a, z = opt.get("--from", 0.0), min(opt.get("--to", dur), dur)
        t0 = time.time()
        frames = pg.evaluate(f"plan({a},{z})")
        print(f"{len(frames)} pictures for {z - a:.1f} s (planned in {time.time() - t0:.0f} s)", flush=True)
        b.close()
    out_args = ["-ss", str(a), "-i", sound, "-t", f"{z - a:.3f}", "-map", "0:v", "-map", "1:a", "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "18", "-g", "125", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
    ends = [*frames[1:], round(z * FPS)]
    if sys.platform == "darwin":  # no picture files here: Sophos takes hundreds of new files at once for an attack
        cmd = ["nice", "-n", "15", "ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-",
               *out_args, "-threads", "2", str(out)]
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for (_, jpg), f, nxt in zip(shots(args[0], frames), frames, ends, strict=True):
            for _ in range(nxt - f):
                ff.stdin.write(jpg)
        ff.stdin.close()
        if ff.wait():
            sys.exit("ffmpeg failed")
    else:
        tmp = Path("frames")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        n = os.cpu_count() or 1
        size = -(-len(frames) // n)
        with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as pool:
            for x in [pool.submit(save, args[0], frames[k : k + size], tmp) for k in range(0, len(frames), size)]:
                x.result()
        rows = [f"file frames/{f:06d}.jpg\nduration {(nxt - f) / FPS:.3f}" for f, nxt in zip(frames, ends, strict=True)]
        Path("list.txt").write_text("\n".join(["ffconcat version 1.0", *rows, f"file frames/{frames[-1]:06d}.jpg"]) + "\n")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt", *out_args, str(out)], check=True)
        shutil.rmtree(tmp)
    print(f"{out} {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
