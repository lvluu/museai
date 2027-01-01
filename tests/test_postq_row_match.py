"""postq finds its own posts in the Business Suite and TikTok Studio lists, and shares a reel with the right button."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

EXT = Path(__file__).parents[1] / "tools/postq/ext"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")

CUT = r"""
const fs = require('fs'), path = require('path');
const [ext, ...args] = process.argv.slice(1);
const cutter = (file) => { const src = fs.readFileSync(path.join(ext, 'adapters', file), 'utf8');
  return (re) => { const m = src.match(re); if (!m) throw new Error('not in ' + file + ': ' + re); return m[0]; }; };
const sleep = async () => {};
"""

# findScheduled of meta.js over one row; the page is stubbed to what the function reads.
META_ROW = (
    CUT
    + r"""
const cut = cutter('meta.js');
const [title, caption] = args;
const cell = (t) => ({ innerText: t });
const row = { querySelector: () => null, scrollIntoView: () => {}, parentElement: null,
  querySelectorAll: (s) => (/gridcell/.test(s) ? [cell(''), cell(title), cell('31 December 19:30')] : s === 'img' ? [{ alt: 'Facebook' }] : []) };
const header = {};
const document = { body: { innerText: '' }, querySelector: () => header, querySelectorAll: () => [row], scrollingElement: { scrollTo: () => {} } };
const find = new Function('document', 'sleep', 'SEL', '$', 'getComputedStyle', `
  const PLATFORM = { Facebook: 'facebook', Instagram: 'instagram' };
  ${cut(/^  const text = .*$/m)}
  ${cut(/^  const fold = [\s\S]*?;$/m)}
  return { ${cut(/^    async findScheduled[\s\S]*?^    },$/m)} }.findScheduled;`)(document, sleep, { row: 'row' }, () => row, () => ({}));
find([caption]).then((rows) => console.log(JSON.stringify(rows.map(({ match, blank }) => ({ match, blank })))));
"""
)

# findScheduled over a list whose second row arrives only after some passes: the server was slow.
META_SLOW = (
    META_ROW.replace("const [title, caption] = args;", "const [title, caption, dry] = args;")
    .replace(
        "querySelectorAll: () => [row],",
        "querySelectorAll: () => (pass++ < +dry ? [other] : [other, row]),",
    )
    .replace(
        "const header = {};",
        "let pass = 0;\nconst other = { ...row, querySelectorAll: (s) => (/gridcell/.test(s) ? [cell(''), cell('x'), cell('y')] : []) };\nconst header = {};",
    )
)

# submit of meta.js: which of the page's buttons it presses.
META_SUBMIT = (
    CUT
    + r"""
const cut = cutter('meta.js');
const pressed = [], location = { pathname: '/latest/reels_composer/' };
const waitButton = async (label) => ({ click: () => { pressed.push(label); location.pathname = '/latest/posts'; } });
const button = () => ({}); // "Schedule" and "Save as draft" are on the page either way
const submit = new Function('waitButton', 'button', 'sleep', 'location', 'document',
  `return { ${cut(/^    async submit[\s\S]*?^    },$/m)} }.submit;`)(waitButton, button, sleep, location, {});
submit(args[0] === 'scheduled').then(() => console.log(JSON.stringify(pressed)));
"""
)

# listRows of tiktok.js over a virtual list: rows 100 px high, only those near the view are in the DOM.
TIKTOK = (
    CUT
    + r"""
const cut = cutter('tiktok.js');
const [count, view] = args.map(Number);
let top = 0;
const scroller = { clientHeight: view, scrollHeight: count * 100, get scrollTop() { return top; },
  set scrollTop(v) { top = Math.max(0, Math.min(v, count * 100 - view)); } };
const link = (i) => { const a = { getAttribute: () => `/@a/video/${1000 + i}`, innerText: `0:11\ncaption ${i}`, parentElement: null };
  a.querySelectorAll = (s) => (/video/.test(s) ? [a] : []); return a; };
const drawn = () => { const from = Math.floor(top / 100); const out = [];
  for (let i = from; i < Math.min(count, from + Math.ceil(view / 100) + 2); i++) out.push(link(i)); return out; };
const document = { querySelector: () => ({}), querySelectorAll: (s) => (s === '*' ? [scroller] : drawn()), scrollingElement: scroller };
const list = new Function('document', 'sleep', 'getComputedStyle', 'SEL', 'rowTime', `
  ${cut(/^  const text = .*$/m)}
  ${cut(/^  async function listRows[\s\S]*?^  }$/m)}
  return listRows;`)(document, sleep, () => ({ overflowY: 'auto', backgroundImage: 'none' }), { timeCell: /GMT/ }, () => null);
list().then((rows) => console.log(JSON.stringify(rows.map((r) => r.caption))));
"""
)

TITLE = "How to write 心 /Xīn/ - Heart | Cách viết từ 心 /Xīn/ - Tim, lòng |"


def node(script, *args):
    out = subprocess.run(
        ["node", "-e", script, str(EXT), *map(str, args)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(out.strip().splitlines()[-1])


@pytest.mark.parametrize(
    "shown, match",
    [
        (TITLE, True),  # scheduled
        (f"0:11 {TITLE}", True),  # published: the video's length first
        (f"1:02:45 {TITLE}", True),
        (TITLE.replace("心", "女"), False),
        (f"0:11 {TITLE.replace('心', '女')}", False),
    ],
)
def test_a_reel_is_found_with_and_without_its_length(shown, match):
    assert node(META_ROW, shown, f"{TITLE}\nViết từ 心.") == [{"match": match, "blank": False}]


def test_a_caption_that_starts_with_a_time_still_matches():
    assert node(META_ROW, "7:30 sáng ở chợ", "7:30 sáng ở chợ")[0]["match"]


def test_a_row_the_server_sends_late_is_still_found():
    assert [r["match"] for r in node(META_SLOW, TITLE, TITLE, 6)] == [False, True]


@pytest.mark.parametrize("shown", ["Your reel Reel · Page", "0:11 Your reel Reel · Page", "0:11"])
def test_a_reel_without_caption_is_blank(shown):
    assert node(META_ROW, shown, TITLE) == [{"match": False, "blank": True}]


@pytest.mark.parametrize("mode, label", [("scheduled", "Schedule"), ("now", "Share")])
def test_the_footer_button_follows_the_item(mode, label):
    assert node(META_SUBMIT, mode) == [label]


@pytest.mark.parametrize("count, view", [(87, 814), (87, 500), (3, 814)])
def test_no_tiktok_row_is_scrolled_past(count, view):
    assert node(TIKTOK, count, view) == [f"caption {i}" for i in range(count)]


def test_metaflow_tells_submit_whether_the_reel_is_scheduled():
    code = (EXT / "background.js").read_text(encoding="utf-8")
    flow = code[code.index("async function metaFlow") : code.index("async function checkMetaList")]
    assert "pg.step('submit', !!at)" in flow


def test_every_business_suite_scan_first_gets_a_window_that_draws():
    code = (EXT / "background.js").read_text(encoding="utf-8")
    flow = code[code.index("async function metaPost") : code.index("const TT_CONTENT")]
    scans = flow.split("pg.step('findScheduled'")
    assert len(scans) == 4
    assert all("pg.visible(" in before.split("pg.go(")[-1] for before in scans[:-1])
