"""Studio opens its dialogs in requestAnimationFrame, which Chrome pauses in a covered window: a timer stands in."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

BACKGROUND = Path(__file__).parent.parent / "tools" / "postq" / "ext" / "background.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")

# The page function on a fake window whose native frames come after `frame` ms (-1 = paused, a covered window).
HARNESS = r"""
const [, src, frame, cancel] = process.argv;
let next = 1; const native = new Map();
globalThis.window = {
  requestAnimationFrame: (cb) => { const id = next++; if (+frame >= 0) native.set(id, setTimeout(() => cb(1), +frame)); return id; },
  cancelAnimationFrame: (id) => { clearTimeout(native.get(id)); },
};
const install = eval(`(${src})`);
install(); install(); // every page load injects again: wrapped once
let ran = 0;
const id = window.requestAnimationFrame(() => { ran += 1; });
if (cancel) window.cancelAnimationFrame(id);
setTimeout(() => console.log(JSON.stringify({ ran })), 400);
"""


def ran(frame, cancel=False):
    src = re.search(r"^function framesWhileCovered\(\) \{.*?^\}", BACKGROUND.read_text(), re.M | re.S).group(0)
    out = subprocess.run(["node", "-e", HARNESS, src, str(frame), "1" if cancel else ""],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)["ran"]


def test_a_paused_frame_still_runs_its_callback_once():
    assert ran(-1) == 1


@pytest.mark.parametrize("frame", [5, 250])
def test_a_drawn_frame_runs_its_callback_once(frame):
    assert ran(frame) == 1


@pytest.mark.parametrize("frame", [-1, 5])
def test_a_cancelled_frame_never_runs(frame):
    assert ran(frame, cancel=True) == 0


def test_only_studio_and_facebook_pages_get_the_timer():
    assert "if (/^(youtube|facebook)$/.test(platform)) await main(framesWhileCovered);" in BACKGROUND.read_text()
