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
    if not pg.evaluate("document.fonts.check('700 40px \"Noto Sans SC\"','你')"):
        errors.append("the Chinese font did not load")
    if errors:
        sys.exit("\n".join(errors))
    return pg


def shots(page, frames, tmp, who):
    """One browser photographs its share of the frames."""
    from playwright.sync_api import sync_playwright

    t0 = time.time()
    with sync_playwright() as p:
        b = browser(p)
        pg = opened(b, page)
        for i, f in enumerate(frames):
            pg.evaluate(f"render({f / FPS})")
            pg.screenshot(path=str(tmp / f"{f:06d}.jpg"), type="jpeg", quality=94)
            if who == 0 and i % 200 == 0:
                print(f"{i}/{len(frames)} at {f / FPS:.0f} s, {time.time() - t0:.0f} s", flush=True)
        b.close()


def main():
    from playwright.sync_api import sync_playwright

    args = sys.argv[1:]
    opt = {k: float(args[args.index(k) + 1]) for k in ("--from", "--to") if k in args}
    with sync_playwright() as p:
        b = browser(p)
        pg = opened(b, args[0])
        if "--still" in args:
            for t in args[args.index("--still") + 1 :]:
                pg.evaluate(f"render({float(t)})" if t != "cover" else "0")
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
    tmp = Path("frames")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    n = 1 if sys.platform == "darwin" else os.cpu_count() or 1
    size = -(-len(frames) // n)
    parts = [frames[k : k + size] for k in range(0, len(frames), size)]
    with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as pool:
        for x in [pool.submit(shots, args[0], part, tmp, k) for k, part in enumerate(parts)]:
            x.result()
    end, rows = round(z * FPS), ["ffconcat version 1.0"]
    for f, nxt in zip(frames, [*frames[1:], end], strict=True):
        rows += [f"file frames/{f:06d}.jpg", f"duration {(nxt - f) / FPS:.3f}"]
    rows.append(f"file frames/{frames[-1]:06d}.jpg")
    Path("list.txt").write_text("\n".join(rows) + "\n")
    here = sys.platform == "darwin"
    cmd = [*(["nice", "-n", "15"] if here else []), "ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt",
           "-ss", str(a), "-i", sound, "-t", f"{z - a:.3f}", "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264",
           "-preset", "veryfast", "-crf", "18", *(["-threads", "2"] if here else []), "-g", "125", "-c:a", "aac", "-b:a", "160k",
           "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    if not os.environ.get("KEEP_FRAMES"):
        shutil.rmtree(tmp)
    print(f"{out} {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
