"""A Meta reel or TikTok video never goes out without its cover: a failed setCover stops the item unposted."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

EXT = Path(__file__).parent.parent / "tools" / "postq" / "ext"

# background.js in a vm; setCover fails the first `fails` times, reaching 'fill' means the cover is set.
HARNESS = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const ext = process.argv[1]; let fails = +process.argv[2];
const any = () => new Proxy(function () {}, { get: (t, k) => (k === 'then' ? undefined : any()), apply: () => any() });
const store = () => ({ get: async () => ({}), set: async () => {} });
const chrome = new Proxy({ storage: { session: store(), local: store() } }, { get: (t, k) => (k in t ? t[k] : any()) });
const ctx = { chrome, console, URL, Intl, Date, fetch: async () => ({ ok: true, json: async () => ({}) }),
  setTimeout: (f) => { f(); return 0; }, setInterval: () => 0, importScripts: () => {} };
ctx.globalThis = ctx; ctx.self = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ext, 'background.js'), 'utf8') + ';globalThis.flows = { metaFlow, tiktokFlow };', ctx);
const steps = [];
const pg = {
  inject: async () => {}, go: async (url) => { if (/composer|tiktokstudio.upload/.test(url)) steps.push('composer'); }, main: async () => {}, send: async (slot) => { steps.push('send ' + slot); },
  visible: async () => { steps.push('visible'); if (process.argv[3] === 'covered') throw new Error('COVERED');
    return !(process.argv[3] === 'moved' && steps.at(-2) === 'composer' && steps.filter((s) => s === 'composer').length === 1); },
  step: async (name) => {
    steps.push(name);
    if (name === 'findScheduled') return [];
    if (name === 'whoami') return { id: 'a', name: 'A' };
    if (name === 'setTargets') return ['instagram'];
    if (name === 'progress') return { pct: 100, uploading: false };
    if (name === 'setCover' && fails-- > 0) throw new Error(process.argv[3] === 'nosection' ? 'step setCover: no thumbnail button (window visible)' : 'no "Change Image" button');
    if (name === 'fill') throw new Error('FILL');
    return {};
  },
};
const item = { id: 'i', platform: 'meta', targets: ['instagram'], account: 'A', title: 'T', caption: 'T', caption_ig: null,
  video: { name: 'v.mp4', file: 'v.mp4' }, cover: { name: 'c.jpg', file: 'c.jpg' },
  asset: { business_id: 'b', asset_id: 'a' }, schedule_at: new Date(Date.now() + 5 * 86400000).toISOString(), tz: 'UTC' };
ctx.flows[process.argv[4]](item, pg).catch((e) => console.log(JSON.stringify({ error: e.message, steps })));
"""


def run(fails, window="visible", flow="metaFlow"):
    out = subprocess.run(["node", "-e", HARNESS, str(EXT), str(fails), window, flow],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out.strip().splitlines()[-1])


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_cover_is_sent_again_after_a_failed_try():
    res = run(2)
    assert res["error"] == "FILL" and res["steps"].count("send cover") == 3, res


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_nothing_is_posted_without_the_cover():
    res = run(9)
    assert res["error"].startswith("cover not set after 3 tries, nothing posted") and "fill" not in res["steps"], res


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_a_composer_without_a_thumbnail_section_is_loaded_again():
    res = run(1, "nosection")
    assert res["error"] == "FILL", res
    assert [res["steps"].count(s) for s in ("composer", "send video", "setCover")] == [2, 2, 2], res
    res = run(99, "nosection")
    assert res["error"].startswith("cover not set after 3 tries, nothing posted") and "fill" not in res["steps"], res
    assert res["steps"].count("composer") == 3, res


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_the_window_is_visible_before_the_composer_loads():
    steps = run(0)["steps"]
    assert steps.index("visible") < steps.index("composer")
    res = run(0, "covered")
    assert res["error"] == "COVERED" and "send video" not in res["steps"], res
    steps = run(0, "moved")["steps"]
    assert steps.count("composer") == 2 and steps.count("send video") == 1, steps


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_tiktok_window_is_visible_before_the_upload_page_loads():
    res = run(0, flow="tiktokFlow")
    assert res["error"] == "FILL" and res["steps"].index("visible") < res["steps"].index("composer"), res
    assert "send video" not in run(0, "covered", "tiktokFlow")["steps"]


# page().visible() against a fake Chrome: the window claims to be visible for its first second on the
# covered screen (0), is really visible on screen 1. The clock only moves with setTimeout.
VISIBLE = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const any = () => new Proxy(function () {}, { get: (t, k) => (k === 'then' ? undefined : any()), apply: () => any() });
const store = () => ({ get: async () => ({}), set: async () => {} });
let now = 1e12, opened = now, screen = 0; const moves = [], open = +process.argv[2];
class Clock extends Date { static now() { return now; } }
const chrome = new Proxy({ storage: { session: store(), local: store() },
  tabs: new Proxy({ get: async () => ({ windowId: 7 }) }, { get: (t, k) => (k in t ? t[k] : any()) }),
  scripting: { executeScript: async () => [{ result: screen === open || now - opened < 1000 ? 'visible' : 'hidden' }] },
  system: { display: { getInfo: async () => [0, 1].map((n) => ({ workArea: { left: n * 1000, top: 0 } })) } },
  windows: new Proxy({ update: async (w, s) => { screen = Math.floor(s.left / 1000); opened = now; moves.push(s); } },
    { get: (t, k) => (k in t ? t[k] : any()) }),
}, { get: (t, k) => (k in t ? t[k] : any()) });
const ctx = { chrome, console, URL, Intl, Date: Clock, fetch: async () => ({ ok: true, json: async () => ({}) }),
  setTimeout: (f, ms) => { now += ms || 0; f(); return 0; }, setInterval: () => 0, importScripts: () => {} };
ctx.globalThis = ctx; ctx.self = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(process.argv[1], 'background.js'), 'utf8') + ';globalThis.page = page;', ctx);
ctx.page(1, 'meta', {}).visible(+(process.argv[3] || 0)).then((stayed) => ({ stayed }), (e) => ({ error: e.message }))
  .then((r) => console.log(JSON.stringify({ ...r, moves })));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
@pytest.mark.parametrize("screen", [0, 1, 9])
def test_the_window_moves_until_it_stays_visible(screen):
    out = subprocess.run(["node", "-e", VISIBLE, str(EXT), str(screen)], capture_output=True, text=True, check=True).stdout
    res = json.loads(out.strip().splitlines()[-1])
    if screen == 0:
        assert res == {"stayed": True, "moves": []}
    elif screen == 1:
        assert res["stayed"] is False and [m["left"] for m in res["moves"]] == [40, 1040], res
    else:
        assert "covered on every screen" in res["error"] and len(res["moves"]) == 4, res


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_windows_that_post_together_keep_their_cascade_when_moved():
    out = subprocess.run(["node", "-e", VISIBLE, str(EXT), "1", "2"], capture_output=True, text=True, check=True).stdout
    res = json.loads(out.strip().splitlines()[-1])
    assert [(m["left"], m["top"]) for m in res["moves"]] == [(180, 140), (1180, 140)], res
