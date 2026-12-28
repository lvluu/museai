"""A scheduled Facebook reel gets the real AI label on facebook.com; a label that fails never fails or repeats the post."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

EXT = Path(__file__).parent.parent / "tools" / "postq" / "ext"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")

HARNESS = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const [, ext, mode] = process.argv;
const any = () => new Proxy(function () {}, { get: (t, k) => (k === 'then' ? undefined : any()), apply: () => any() });
const kept = {};
const store = (o) => ({ get: async (k) => ({ [k]: o[k] }), set: async (v) => { Object.assign(o, v); } });
const chrome = new Proxy({ storage: { session: store({}), local: store(kept) },
  permissions: { contains: async () => mode !== 'forbidden' } }, { get: (t, k) => (k in t ? t[k] : any()) });
const ctx = { chrome, console, URL, Intl, Date, fetch: async () => ({ ok: true, json: async () => ({}) }),
  setTimeout: (f) => { f(); return 0; }, setInterval: () => 0, importScripts: () => {} };
ctx.globalThis = ctx; ctx.self = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ext, 'background.js'), 'utf8')
  + ";metaPost = async (i) => ({ status: 'scheduled', log: 'posted once' });globalThis.metaFlow = metaFlow;globalThis.weeksAhead = weeksAhead;", ctx);
if (mode === 'weeks') {
  const t = (d) => new Date(`${d}T20:00:00`).getTime();
  console.log(JSON.stringify([['2026-12-28', '2027-01-02'], ['2026-12-28', '2027-01-03'], ['2026-12-28', '2027-01-25'], ['2027-01-03', '2027-01-26']]
    .map(([a, b]) => ctx.weeksAhead(t(b), t(a)))));
} else {
  let me = 'Owner', steps = [], looked = 0, on = mode === 'already';
  const people = ['Owner', 'Panda English', 'Other Page'];
  const fb = { go: async () => {}, inject: async () => {}, step: async (name, ...a) => {
    steps.push(name === 'switchTo' ? `switchTo ${a[0]}` : name);
    if (name === 'accounts') return { names: people, current: me };
    if (name === 'switchTo') { if (mode !== 'stuck' && !(mode === 'noback' && a[0] === 'Owner')) me = a[0]; return true; }
    if (name === 'openEdit') return mode !== 'missing' && (mode !== 'nextweek' || ++looked % 2 === 0);
    if (name === 'label') { if (mode === 'broken') throw new Error('step label: did not switch on');
      if (on) return 'already on';
      on = mode !== 'unsaved';
      if (mode === 'reloaded') throw new Error('step label: no answer from the page (navigated away?)');
      return 'saved';
    }
  } };
  const item = { id: 'i', title: 'T', caption: 'C', account: 'Panda English', schedule_at: '2027-01-26T20:00:00+07:00',
    targets: mode === 'instagram' ? ['instagram'] : ['facebook', 'instagram'] };
  ctx.metaFlow(item, { other: () => fb }).then((r) => console.log(JSON.stringify({ ...r, steps, me, kept: kept.unlabelled || [], acting: kept.fbActing || '' })));
}
"""


def run(mode):
    out = subprocess.run(["node", "-e", HARNESS, str(EXT), mode], capture_output=True, text=True, check=True).stdout
    return json.loads(out.strip().splitlines()[-1])


@pytest.mark.parametrize("mode", ["ok", "nextweek", "reloaded"])
def test_label_is_set_as_the_page_and_the_profile_switched_back(mode):
    res = run(mode)
    assert res["log"] == "posted once · Facebook AI label on, read back from the saved post"
    assert res["steps"].count("label") == 2 and res["acting"] == ""
    assert res["steps"].index("switchTo Panda English") < res["steps"].index("label") < res["steps"].index("switchTo Owner")
    assert res["me"] == "Owner" and res["kept"] == []


@pytest.mark.parametrize("mode", ["broken", "missing", "stuck", "forbidden", "unsaved"])
def test_a_failed_label_keeps_the_post_and_is_listed(mode):
    res = run(mode)
    assert res["status"] == "scheduled" and "⚠ Facebook AI label NOT set" in res["log"], res
    assert [k["id"] for k in res["kept"]] == ["i"] and res["me"] == "Owner"
    if mode in ("stuck", "forbidden"):
        assert "label" not in res["steps"]


def test_a_label_that_is_on_is_left_alone():
    res = run("already")
    assert res["log"].endswith("was on already") and res["steps"].count("label") == 1


def test_a_failed_switch_back_is_in_the_log_and_the_popup():
    res = run("noback")
    assert '⚠ Facebook still acts as "Panda English"' in res["log"] and res["acting"] == "Panda English"
    assert "read back" in res["log"] and res["kept"] == []


def test_an_instagram_only_reel_never_opens_facebook():
    assert run("instagram")["steps"] == []


def test_planner_week():
    assert run("weeks") == [0, 1, 4, 3]


def test_the_page_script_saves_only_with_boost_off():
    js = (EXT / "adapters" / "facebook.js").read_text(encoding="utf-8")
    assert js.index("'Boost post'") < js.index("save.click()")
