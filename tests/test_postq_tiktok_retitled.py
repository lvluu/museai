"""A video already on TikTok is found again when its item was queued a second time with a title."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

EXT = Path(__file__).parents[1] / "tools/postq/ext"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")

# The real tiktokFlow, with findScheduled comparing through the adapter's own fold/same/findScheduled code.
HARNESS = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const [ext, onTikTok, title, caption] = process.argv.slice(1);
const any = () => new Proxy(function () {}, { get: (t, k) => (k === 'then' ? undefined : any()), apply: () => any() });
const store = () => ({ get: async () => ({}), set: async () => {} });
const chrome = new Proxy({ storage: { session: store(), local: store() } }, { get: (t, k) => (k in t ? t[k] : any()) });
const ctx = { chrome, console, URL, Intl, Date, fetch: async () => ({ ok: true, json: async () => ({}) }),
  setTimeout: (f) => { f(); return 0; }, setInterval: () => 0, importScripts: () => {} };
ctx.globalThis = ctx; ctx.self = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ext, 'background.js'), 'utf8') + ';globalThis.flow = tiktokFlow;', ctx);
const src = fs.readFileSync(path.join(ext, 'adapters/tiktok.js'), 'utf8');
const cut = (re) => { const m = src.match(re); if (!m) throw new Error('not in tiktok.js: ' + re); return m[0]; };
const at = Date.now() + 5 * 86400000;
const listRows = async () => [{ id: '77', caption: onTikTok, line: 'LINE', at, thumb: true }];
const adapter = new Function('listRows', `${cut(/^  const fold = [\s\S]*?;$/m)}
  ${cut(/^  const same = [\s\S]*?^  };$/m)}
  return { ${cut(/^    async findScheduled[\s\S]*?^    },$/m)} };`)(listRows);
const steps = [];
const pg = { inject: async () => {}, go: async () => {}, main: async () => {}, visible: async () => {}, send: async () => {},
  step: async (name, ...args) => {
    steps.push(name);
    if (name === 'findScheduled') return adapter.findScheduled(...args);
    if (name === 'whoami') return { id: 'a', name: 'A' };
    if (name === 'progress') throw new Error('UPLOADED');
    return {};
  } };
const item = { id: 'i', platform: 'tiktok', targets: [], account: 'a', title, caption, video: { name: 'v.mp4', file: 'v.mp4' },
  schedule_at: new Date(at).toISOString(), tz: 'UTC' };
ctx.flow(item, pg).then((r) => ({ ...r }), (e) => ({ error: e.message })).then((r) => console.log(JSON.stringify({ ...r, steps })));
"""

CAPTION = "Bà cụ trên tàu có một chiếc hộp sắt ít khi dám mở 🕯️\nChuyện kể bằng tiếng Trung, có pinyin và phụ đề Việt.\n#hoctiengtrung"
TITLE = "Có một chiếc hộp sắt, bà cụ mang theo nhiều năm mà ít khi dám mở 🕯️"


def run(on_tiktok, title, caption=CAPTION):
    out = subprocess.run(["node", "-e", HARNESS, str(EXT), on_tiktok, title, caption],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out.strip().splitlines()[-1])


@pytest.mark.parametrize("on_tiktok, title", [
    (CAPTION, TITLE),  # posted without a title, queued again with one
    (f"{TITLE} {CAPTION}", TITLE),  # posted with the title
    (CAPTION, ""),
])
def test_the_post_already_there_is_only_checked(on_tiktok, title):
    res = run(on_tiktok, title)
    assert res.get("status") == "scheduled" and res["video_id"] == "77" and res["log"].startswith("resumed"), res
    assert "setVideo" not in res["steps"], res


def test_another_video_in_the_slot_still_stops_the_item():
    res = run("Một câu chuyện khác hẳn, không liên quan gì tới chiếc hộp sắt trên chuyến tàu về quê", TITLE)
    assert "not posting a second video at this slot" in res["error"] and "setVideo" not in res["steps"], res


def test_an_empty_caption_matches_nothing():
    res = run("", "", "")
    assert "not posting a second video at this slot" in res["error"], res
