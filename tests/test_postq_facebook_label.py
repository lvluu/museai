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
      const looks = steps.filter((s) => s === 'label').length;
      if ((mode === 'noeditor' && looks === 2) || (mode === 'unchecked' && looks > 1)) throw new Error('step label: no AI label in the editor (/x, window visible)');
      if (mode === 'reloads' && looks % 2) throw new Error('step label: no answer from the page (navigated away?)');
      if (on) return 'already on';
      on = mode !== 'unsaved';
      if (mode === 'reloaded') throw new Error('step label: no answer from the page (navigated away?)');
      return 'saved';
    }
  } };
  const item = { id: 'i', title: 'T', caption: 'C', account: 'Panda English', channel: mode === 'healing' ? 'healing' : 'english', schedule_at: '2027-01-26T20:00:00+07:00',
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


def test_an_editor_that_did_not_open_is_opened_once_more():
    res = run("noeditor")
    assert res["log"].endswith("Facebook AI label on, read back from the saved post") and res["kept"] == []
    assert res["steps"].count("openEdit") == res["steps"].count("label") == 3


def test_a_saved_label_that_could_not_be_checked_is_not_called_missing():
    res = run("unchecked")
    assert "AI label saved but not checked" in res["log"] and "NOT set" not in res["log"]
    assert res["kept"][0]["saved"] is True and res["steps"].count("label") == 4


def test_an_editor_that_loads_as_a_new_page_goes_on_there():
    res = run("reloads")
    assert res["log"].endswith("Facebook AI label on, read back from the saved post") and res["kept"] == []
    assert res["steps"].count("openEdit") == 2 and res["steps"].count("label") == 4


def test_a_label_that_is_on_is_left_alone():
    res = run("already")
    assert res["log"].endswith("was on already") and res["steps"].count("label") == 1


def test_a_failed_switch_back_is_in_the_log_and_the_popup():
    res = run("noback")
    assert '⚠ Facebook still acts as "Panda English"' in res["log"] and res["acting"] == "Panda English"
    assert "read back" in res["log"] and res["kept"] == []


def test_an_instagram_only_reel_never_opens_facebook():
    assert run("instagram")["steps"] == []


def test_a_healing_reel_goes_without_the_label():
    res = run("healing")
    assert res["steps"] == [] and res["log"] == "posted once" and res["kept"] == []


def test_planner_week():
    assert run("weeks") == [0, 1, 4, 3]


# The page script itself, on a page made of the elements Facebook shows (names from the live site, 2026-12-28).
PAGE = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const [, ext, mode] = process.argv;
let now = 0;
const clicks = [], els = [];
const add = (attrs, text, { hidden = false, onclick, checked } = {}) => {
  const el = { innerText: text, isConnected: true, checked, getClientRects: () => (el.isConnected ? [1] : []), getAttribute: (k) => attrs[k] ?? null,
    closest: () => (hidden ? el : null), attrs, click: () => { clicks.push(attrs['aria-label'] || text || 'switch'); onclick?.(); } };
  els.push(el);
  return el;
};
const remove = (el) => { el.isConnected = false; els.splice(els.indexOf(el), 1); };
const MATCH = { '[role=button]': (a) => a.role === 'button', '[role=dialog] [role=button]': (a) => a.role === 'button',
  'input[role=switch]': (a) => a.role === 'switch', '[role=textbox][contenteditable=true]': (a) => a.role === 'textbox' };
const location = { pathname: '/professional_dashboard/content_calendar/' };
const document = { visibilityState: 'visible', getElementById: (id) => ({ innerText: id.replaceAll('_', ' ') }),
  querySelectorAll: (sel) => els.filter((e) => MATCH[sel](e.attrs)) };
const later = (ms, f) => { const at = now + ms; timers.push([at, f]); };
const timers = [];
const setTimeout = (f, ms = 0) => { now += ms; for (const t of timers.splice(0)) (t[0] <= now ? t[1]() : timers.push(t)); setImmediate(f); };
const editor = (on) => {
  const ai = add({ role: 'switch', 'aria-labelledby': 'x Add_AI_label' }, '', { checked: on, onclick: () => { ai.checked = !ai.checked; } });
  add({ role: 'switch', 'aria-labelledby': 'Boost_post' }, '', { checked: mode === 'boost' });
  const save = add({ role: 'button', 'aria-label': 'Save' }, 'Save', { onclick: () => later(12000, () => { remove(save); location.pathname = '/professional_dashboard/content_calendar/'; }) });
};
if (mode !== 'none') {
  add({ role: 'textbox' }, '', { hidden: true });
  add({ role: 'textbox' }, mode === 'other' ? 'Another reel' : 'The Italian town ⛰️ slowly falling off its cliff. A saint grew up here.');
}
if (mode.startsWith('page')) { location.pathname = '/post/edit/'; editor(mode === 'page-on'); } else if (mode !== 'none') {
  add({ role: 'button', 'aria-label': `AI label ${mode === 'dialog-on' ? 'on' : 'off'}` }, 'AI label');
  add({ role: 'button', 'aria-label': 'Next' }, 'Next', { onclick: () => later(4000, () => editor(false)) });
}
const ctx = { console, location, document, setTimeout, Date: { now: () => now } };
ctx.globalThis = ctx;
ctx.postqAdapters = {};
vm.createContext(ctx);
for (const f of ['lib.js', 'facebook.js']) vm.runInContext(fs.readFileSync(path.join(ext, 'adapters', f), 'utf8'), ctx);
ctx.postqAdapters.facebook.label('The Italian town ⛰️ slowly falling off its cliff. A saint grew up here.')
  .then((value) => ({ value }), (e) => ({ error: e.message }))
  .then((r) => console.log(JSON.stringify({ ...r, clicks, open: els.some((e) => e.attrs['aria-label'] === 'Save') })));
"""


def label_on(mode):
    out = subprocess.run(["node", "-e", PAGE, str(EXT), mode], capture_output=True, text=True, check=True, timeout=20).stdout
    return json.loads(out.strip().splitlines()[-1])


@pytest.mark.parametrize("mode, clicks", [("page-off", ["switch", "Save"]), ("dialog-off", ["Next", "switch", "Save"])])
def test_both_editors_get_the_label_and_are_left_only_when_saved(mode, clicks):
    assert label_on(mode) == {"value": "saved", "clicks": clicks, "open": False}


@pytest.mark.parametrize("mode", ["page-on", "dialog-on"])
def test_a_label_that_is_on_is_read_without_saving(mode):
    res = label_on(mode)
    assert res["value"] == "already on" and res["clicks"] == []


@pytest.mark.parametrize("mode, why", [("none", "no AI label in the editor (/professional_dashboard/content_calendar/, window visible)"),
                                       ("other", "the editor shows another post"), ("boost", "Boost post is on: not saving")])
def test_nothing_is_saved_when_something_is_off(mode, why):
    res = label_on(mode)
    assert res["error"] == why and "Save" not in res["clicks"]
