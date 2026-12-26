"""Related video of a Short: a series rule whose kind is not public yet links the newest video, it never stops the post."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ADAPTER = Path(__file__).parent.parent / "tools" / "postq" / "ext" / "adapters" / "youtube.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")

# setRelated with a fake picker: a list of cards, and the field that shows the clicked one.
HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [, file, want, titles, covered] = process.argv;
let shown = '', searched = null;
const cards = JSON.parse(titles).map((t) => ({ getBoundingClientRect: () => ({ height: covered ? 0 : 9 }),
  querySelector: () => ({ innerText: t }), click: () => { shown = 'Related video ' + t; } }));
const el = (sel) => { const s = String(sel);
  return s.includes('search-yours') ? { search: true } : s === '#linked-video-editor-link' ? { innerText: shown } : { click: () => {} }; };
const lib = { sleep: async () => {}, visible: () => true, $: el, typeInto: () => {}, key: () => {},
  waitFor: async (s) => { if (covered && String(s).includes('entity-card')) throw new Error('not laid out'); return el(s); },
  setValue: (_e, v) => { searched = v; }, takeFile: () => {}, attach: () => {} };
const ctx = { console, postqLib: lib, postqAdapters: {}, document: { hidden: !!covered, body: {}, querySelectorAll: () => cards,
  querySelector: () => (covered ? { querySelectorAll: () => cards, innerText: 'Choose specific video' } : null) } };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(file, 'utf8'), ctx);
ctx.postqAdapters.youtube.setRelated(want).then((picked) => ({ picked }), (e) => ({ error: e.message }))
  .then((r) => console.log(JSON.stringify({ ...r, shown, searched })));
"""
STORIES = ["Lỡ chuyến xe cuối 🌙", "Con mèo dưới lầu 🐈"]


def pick(want, titles, covered=False):
    out = subprocess.run(["node", "-e", HARNESS, str(ADAPTER), want, json.dumps(titles), "covered" if covered else ""],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_series_rule_takes_its_own_newest_video():
    res = pick("latest:Trọn bộ", [*STORIES, "Trọn bộ 100 từ", "Trọn bộ câu chào hỏi"])
    assert res["picked"] == "Trọn bộ 100 từ" and res["shown"].endswith("Trọn bộ 100 từ")


def test_series_rule_without_a_public_video_links_the_newest_one_and_says_so():
    res = pick("latest:Trọn bộ", STORIES)
    assert res["shown"].endswith(STORIES[0]) and "error" not in res
    assert res["picked"].startswith(STORIES[0]) and 'no public "Trọn bộ" video yet' in res["picked"]


def test_bare_latest_is_the_newest_video():
    assert pick("latest:", STORIES)["picked"] == STORIES[0]


def test_a_named_video_that_is_missing_still_fails():
    res = pick("Tập 3", ["Tập 30: Mua vé", *STORIES])
    assert 'no public video "Tập 3"' in res["error"] and res["shown"] == "" and res["searched"] == "Tập 3"


def test_an_empty_list_still_fails():
    assert "no public video" in pick("latest:Trọn bộ", [])["error"]


def test_a_covered_window_still_gets_its_related_video():
    # Chrome lays nothing out there: the dialog holds the cards but never shows.
    assert pick("latest:", STORIES, covered=True)["shown"].endswith(STORIES[0])


def test_a_covered_window_whose_cards_stay_empty_fails_and_says_it_is_hidden():
    res = pick("latest:", ["", ""], covered=True)
    assert "did not open after 3 clicks" in res["error"] and "hidden=true" in res["error"] and res["shown"] == ""
