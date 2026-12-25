"""Every post is marked as made with AI: a switch on TikTok, X and YouTube, a caption line on Facebook / Instagram."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

EXT = Path(__file__).parent.parent / "tools" / "postq" / "ext"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")

HARNESS = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const [, ext, flow, caption] = process.argv;
const any = () => new Proxy(function () {}, { get: (t, k) => (k === 'then' ? undefined : any()), apply: () => any() });
const store = () => ({ get: async () => ({}), set: async () => {} });
const chrome = new Proxy({ storage: { session: store(), local: store() } }, { get: (t, k) => (k in t ? t[k] : any()) });
const ctx = { chrome, console, URL, Intl, Date, fetch: async () => ({ ok: true, json: async () => ({}) }),
  setTimeout: (f) => { f(); return 0; }, setInterval: () => 0, importScripts: () => {} };
ctx.globalThis = ctx; ctx.self = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ext, 'background.js'), 'utf8') + ';globalThis.flows = { metaFlow, tiktokFlow, xFlow };', ctx);
const steps = [], args = {};
const pg = {
  inject: async () => {}, go: async () => {}, main: async () => {}, send: async () => {}, visible: async () => true,
  step: async (name, ...a) => {
    steps.push(name); args[name] = a;
    if (name === 'aiLabel' && caption === 'broken') throw new Error('did not switch on');
    if (name === 'findScheduled') return flow === 'xFlow' ? null : [];
    if (name === 'whoami') return { id: 'a', name: 'A' };
    if (name === 'setTargets') return ['facebook', 'instagram'];
    if (name === 'progress') return { pct: 100, uploading: false };
    if (name === 'submit') throw new Error('SUBMIT');
    if (name === 'schedule') return { mode: 'now', rows: [] };
    if (name === 'extras') return {};
    return name === 'aiLabel' ? 'AI label on' : 'ok';
  },
};
const item = { id: 'i', targets: ['facebook', 'instagram'], account: 'A', title: '', caption, caption_ig: null,
  video: { name: 'v.mp4', file: 'v.mp4' }, asset: { business_id: 'b', asset_id: 'a' }, schedule_at: null, tz: 'UTC' };
ctx.flows[flow](item, pg).catch((e) => console.log(JSON.stringify({ error: e.message, steps, typed: args.fill?.[0].caption,
  checked: args.checkCaptions?.[0].caption, searched: args.findScheduled?.[0] })));
"""


def run(flow, caption="Malta"):
    out = subprocess.run(["node", "-e", HARNESS, str(EXT), flow, caption], capture_output=True, text=True, check=True).stdout
    return json.loads(out.strip().splitlines()[-1])


@pytest.mark.parametrize("flow", ["tiktokFlow", "xFlow"])
def test_label_is_on_before_the_post_goes_out(flow):
    res = run(flow)
    assert res["error"] == "SUBMIT" and "aiLabel" in res["steps"], res


@pytest.mark.parametrize("flow", ["tiktokFlow", "xFlow"])
def test_nothing_goes_out_when_the_label_stays_off(flow):
    res = run(flow, "broken")
    assert res["error"] == "did not switch on" and "submit" not in res["steps"], res


@pytest.mark.parametrize("caption", ["Malta", "Hội thoại: AI đang nói?", "Ai là người đó? #travel"])
def test_meta_caption_gets_the_line_but_is_searched_without_it(caption):
    res = run("metaFlow", caption)
    assert res["error"] == "SUBMIT", res
    assert res["typed"] == res["checked"] == f"{caption}\n\n✨ Made with AI"
    assert res["searched"][0] == caption


@pytest.mark.parametrize("caption", ["🎨 Pictures made with AI.", "Hình ảnh tạo bằng AI", "AI-generated film", "Malta #AI"])
def test_meta_caption_that_says_so_is_left_alone(caption):
    assert run("metaFlow", caption)["typed"] == caption
