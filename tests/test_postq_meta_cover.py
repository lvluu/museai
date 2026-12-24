"""A Meta reel never goes out without its cover: setCover is retried, then the item stops unposted."""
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
vm.runInContext(fs.readFileSync(path.join(ext, 'background.js'), 'utf8') + ';globalThis.metaFlow = metaFlow;', ctx);
const steps = [];
const pg = {
  go: async () => {}, main: async () => {}, send: async (slot) => { steps.push('send ' + slot); },
  step: async (name, arg) => {
    steps.push(name === 'setTargets' ? 'targets ' + arg.join('+') : name);
    if (name === 'findScheduled') return [];
    if (name === 'whoami') return { id: 'a', name: 'A' };
    if (name === 'setTargets') return arg;
    if (name === 'hasCover') return process.argv[3] !== 'lost';
    if (name === 'progress') return { pct: 100, uploading: false };
    if (name === 'setCover' && fails-- > 0) throw new Error('no "Change Image" button');
    if (name === 'fill') throw new Error('FILL');
    return {};
  },
};
const item = { id: 'i', platform: 'meta', targets: ['instagram'], account: 'A', title: 'T', caption: 'T', caption_ig: null,
  video: { name: 'v.mp4', file: 'v.mp4' }, cover: { name: 'c.jpg', file: 'c.jpg' },
  asset: { business_id: 'b', asset_id: 'a' }, schedule_at: new Date(Date.now() + 5 * 86400000).toISOString(), tz: 'UTC' };
ctx.metaFlow(item, pg).catch((e) => console.log(JSON.stringify({ error: e.message, steps })));
"""


def run(fails, cover="kept"):
    out = subprocess.run(["node", "-e", HARNESS, str(EXT), str(fails), cover],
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
def test_instagram_only_ticks_facebook_just_for_the_cover():
    steps = run(0)["steps"]
    assert [s for s in steps if s.startswith("targets")] == ["targets facebook+instagram", "targets instagram"]
    assert steps.index("setCover") < steps.index("targets instagram") < steps.index("fill")
    lost = run(0, "lost")
    assert lost["error"].startswith("cover lost") and "fill" not in lost["steps"], lost
