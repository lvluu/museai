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
  + ";metaPost = async (i) => ({ status: 'scheduled', log: 'posted once' });globalThis.metaFlow = metaFlow;globalThis.weeksAhead = weeksAhead;globalThis.weeksOf = weeksOf;globalThis.leftovers = labelLeftovers;globalThis.busy = laneBusy;globalThis.ask = askLabel;globalThis.code = CODE;labelAgain = async (i) => { globalThis.again = i.id; };", ctx);
if (mode === 'weeks') {
  const t = (d) => new Date(`${d}T20:00:00`).getTime();
  console.log(JSON.stringify([['2026-12-28', '2027-01-02'], ['2026-12-28', '2027-01-03'], ['2026-12-28', '2027-01-25'], ['2027-01-03', '2027-01-26']]
    .map(([a, b]) => ctx.weeksAhead(t(b), t(a)))));
} else if (mode === 'weeksof') {
  const t = (d) => new Date(`${d}T20:00:00`).getTime();
  console.log(JSON.stringify([['2027-01-02', '2027-01-01'], ['2027-01-03', '2027-01-01'], ['2027-01-20', '2027-01-01'], ['2027-01-02', '2027-01-12'], ['2027-01-02', null]]
    .map(([a, b]) => ctx.weeksOf(b ? t(b) : NaN, t(a)))));
} else if (mode.startsWith('left')) {
  const at = (h) => new Date(Date.now() + h * 3600000).toISOString();
  kept.unlabelled = { 'left': [{ id: 'later', schedule_at: at(50) }, { id: 'soon', schedule_at: at(20) }],
    'left-busy': [{ id: 'a', schedule_at: at(20) }], 'left-out': [{ id: 'a', schedule_at: at(-1) }],
    'left-tried': [{ id: 'a', schedule_at: at(20), tries: 3, code: ctx.code }], 'left-just': [{ id: 'a', schedule_at: at(20), tries: 1, code: ctx.code, tried: Date.now() }],
    'left-update': [{ id: 'a', schedule_at: at(20), tries: 3, code: '0.1', tried: Date.now() }],
    'left-asked': [{ id: 'b', schedule_at: at(1) }, { id: 'a', schedule_at: at(-9), tries: 3, code: ctx.code, tried: Date.now() }],
    'left-asked-meta': [{ id: 'a', schedule_at: at(-9) }] }[mode];
  if (mode === 'left-busy' || mode === 'left-asked') ctx.busy.youtube = 1;
  if (mode === 'left-asked-meta') ctx.busy.meta = 1;
  (mode.startsWith('left-asked') ? ctx.ask({ id: 'a' }) : ctx.leftovers()).then(async () => {
    if (mode !== 'left-asked-meta') return;
    const first = ctx.again;
    ctx.busy.meta = 0;
    await ctx.leftovers(); // the next poll, once the post is done
    ctx.again = `${first || 'waits'}, ${ctx.again}`;
  }).then(() => console.log(JSON.stringify({ again: ctx.again || null, tries: kept.unlabelled.map((u) => u.tries || 0) })));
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


def test_a_failed_label_is_tried_again_by_itself_soonest_first():
    assert run("left") == {"again": "soon", "tries": [0, 1]}


@pytest.mark.parametrize("mode", ["left-busy", "left-tried", "left-just"])
def test_no_retry_beside_a_post_too_soon_or_too_often(mode):
    assert run(mode)["again"] is None


@pytest.mark.parametrize("mode", ["left-out", "left-update"])
def test_a_reel_that_is_out_and_a_new_version_are_tried(mode):
    assert run(mode) == {"again": "a", "tries": [1]}


def test_a_press_goes_first_and_waits_only_for_a_meta_post():
    assert run("left-asked")["again"] == "a"
    assert run("left-asked-meta")["again"] == "waits, a"


def test_planner_week():
    assert run("weeks") == [0, 1, 4, 3]


def test_a_reel_that_is_out_is_looked_for_in_its_own_week():
    assert run("weeksof") == [[0, -1], [-1, 0, -2], [-3, 0, -2, -4], [2, 3, 1], [0, 1, -1]]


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


# The Planner: two single posts, then an hour with a list. A single post's window has no Back and stays open beside
# the next one until its card is clicked again; a card outside the list closes the list (live site, 2026-12-28).
PLANNER = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const [, ext, want, at] = process.argv;
let now = 0, edited = null, listOpen = null, inList = null, menu = null;
const opened = [];
const open = new Set();
const setTimeout = (f, ms = 0) => { now += ms; setImmediate(f); };
const base = (o) => ({ innerText: '', isConnected: true, getClientRects: () => [1], getAttribute: () => null, querySelector: () => null,
  querySelectorAll: () => [], contains: () => false, scrollIntoView: () => {}, ...o });
const btn = (name, click, extra) => base({ innerText: name, getAttribute: (k) => (k === 'aria-label' ? name : null), click, ...extra });
const fb = { querySelector: (s) => (s.includes('Posted to Facebook') ? {} : null) };
const PAGE = 'Chinese Everyday For Everyone';
const dialog = (body, buttons) => base({ innerText: body, querySelectorAll: () => buttons, contains: (b) => buttons.includes(b) });
const edit = (t) => btn('Edit', () => { edited = t; });
const singles = ['First reel', 'Second reel'].map((t) => {
  const win = dialog(`${PAGE} ${t}`, [edit(t)]);
  return { win, card: btn('12:00', () => { listOpen = null; open.has(win) ? open.delete(win) : open.add(win); }, fb) };
});
const listCards = ['Third reel', 'Fourth reel'].map((t) => btn('19:30', () => { inList = t; }, fb));
const listWin = dialog('Jan 5, 2027 7pm–8pm', listCards);
// Posts that are out: no Edit button, a menu instead, drawn outside the window (live site, 2027-01-02). One has no caption.
const outCards = ['', 'Reel that is out', 'Reel without the menu line'].map((t) => btn('240', () => { inList = t; }, { ...fb, innerText: '240' }));
const outWin = dialog('Jan 1, 2027 5pm–6pm 3 posts published', outCards);
const lists = { '+1 more': listWin, '+2 more': outWin };
const posts = Object.fromEntries(['Third reel', 'Fourth reel'].map((t) => [t, dialog(`${PAGE} ${t}`, [btn('Back', () => { inList = null; }), edit(t)])]));
for (const t of ['', 'Reel that is out', 'Reel without the menu line']) {
  const items = ['Copy link', ...(t.endsWith('line') ? [] : ['Edit post']), 'Delete post', 'Edit date'].map((m) => btn(m, () => { edited = `${m}: ${t}`; }));
  posts[t] = dialog(`${PAGE} ${t}`, [btn('Back', () => { inList = null; menu = null; }), btn('More post options', () => { menu = menu ? null : items; })]);
}
const more = Object.keys(lists).map((n) => btn(n, () => { listOpen = listOpen === n ? null : n; inList = null; if (listOpen) opened.push(n); }));
const dialogs = () => [...open, ...(listOpen ? [inList !== null ? posts[inList] : lists[listOpen]] : [])];
const body = base({ contains: () => true });
const document = { body, querySelectorAll: (s) => (s === '[role=dialog]' ? dialogs() : s === '[role=menuitem]' ? menu || []
  : [...singles.map((x) => x.card), ...more, ...dialogs().flatMap((d) => d.querySelectorAll())]) };
const ctx = { console, document, setTimeout, Date: { now: () => now, parse: Date.parse } };
ctx.globalThis = ctx;
ctx.postqAdapters = {};
vm.createContext(ctx);
for (const f of ['lib.js', 'facebook.js']) vm.runInContext(fs.readFileSync(path.join(ext, 'adapters', f), 'utf8'), ctx);
ctx.postqAdapters.facebook.openEdit(want, PAGE, at).then((found) => { const s = now / 1000; setImmediate(() => setImmediate(() => console.log(JSON.stringify({ found, edited, opened, s })))); });
"""


def planner(want, at="2027-01-05T19:30:00+07:00"):
    out = subprocess.run(["node", "-e", PLANNER, str(EXT), want, at], capture_output=True, text=True, check=True, timeout=20).stdout
    return json.loads(out)


@pytest.mark.parametrize("want", ["First reel", "Second reel", "Third reel", "Fourth reel", "No such reel"])
def test_every_post_of_the_week_is_looked_at(want):
    res = planner(want)
    assert (res["found"], res["edited"]) == ((True, want) if want != "No such reel" else (False, None))
    assert res["s"] < 60  # a post that is out never costs the whole wait for a window


def test_a_reel_that_is_out_is_opened_from_its_menu():
    res = planner("Reel that is out", "2027-01-01T17:30:00+07:00")
    assert res["found"] and res["edited"] == "Edit post: Reel that is out" and res["opened"][-1] == "+2 more"


def test_a_reel_that_is_out_without_edit_post_presses_nothing_else():
    res = planner("Reel without the menu line", "2027-01-01T17:30:00+07:00")
    assert (res["found"], res["edited"]) == (False, None)


def test_the_lists_of_the_day_come_first_and_the_others_after_them():
    assert planner("Reel that is out")["opened"] == ["+1 more", "+2 more", "+2 more"]
    assert planner("Third reel", "")["opened"] == ["+1 more"]  # no time known: in the order of the page


# "See all profiles" is open; the list is gone for a moment while Facebook draws it again.
PROFILES = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
let now = 0;
const setTimeout = (f, ms = 0) => { now += ms; setImmediate(f); };
const el = (label) => ({ isConnected: true, innerText: '', getClientRects: () => [1], getAttribute: () => label, closest: () => list, querySelectorAll: () => buttons });
const list = { querySelectorAll: () => buttons };
const buttons = [el('Owner, currently selected'), el('Panda English, 5 notifications')];
const document = { querySelectorAll: () => (now >= 700 && now < 1500 ? [] : buttons) };
const ctx = { console, document, setTimeout, Date: { now: () => now } };
ctx.globalThis = ctx;
ctx.postqAdapters = {};
vm.createContext(ctx);
for (const f of ['lib.js', 'facebook.js']) vm.runInContext(fs.readFileSync(path.join(process.argv[1], 'adapters', f), 'utf8'), ctx);
ctx.postqAdapters.facebook.accounts().then((r) => console.log(JSON.stringify(r)), (e) => console.log(JSON.stringify({ error: e.message })));
"""


def test_a_profile_list_that_is_drawn_again_is_waited_for():
    out = subprocess.run(["node", "-e", PROFILES, str(EXT)], capture_output=True, text=True, check=True, timeout=20).stdout
    assert json.loads(out) == {"names": ["Owner", "Panda English"], "current": "Owner"}


# page().step() against a tab that never answers; the clock runs an 8-minute wait in 20 ms.
SILENT = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const any = () => new Proxy(function () {}, { get: (t, k) => (k === 'then' ? undefined : any()), apply: () => any() });
const store = () => ({ get: async () => ({}), set: async () => {} });
const chrome = new Proxy({ storage: { session: store(), local: store() },
  scripting: { executeScript: () => new Promise(() => {}) } }, { get: (t, k) => (k in t ? t[k] : any()) });
const ctx = { chrome, console, URL, Intl, Date, fetch: async () => ({ ok: true, json: async () => ({}) }), clearTimeout,
  setTimeout: (f, ms) => setTimeout(f, ms >= 60000 ? 20 : 0), setInterval: () => 0, importScripts: () => {} };
ctx.globalThis = ctx; ctx.self = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(process.argv[1], 'background.js'), 'utf8') + ';globalThis.page = page;', ctx);
const say = (x) => { console.log(JSON.stringify(x)); process.exit(0); };
setTimeout(() => say('waits'), 400);
ctx.page(1, process.argv[2], { host: 'x', files: [] }).step('label').then(say, (e) => say(e.message));
"""


@pytest.mark.parametrize("platform, end", [("facebook", "step label: gave up after 8 min"), ("youtube", "waits")])
def test_a_facebook_step_without_an_answer_gives_up(platform, end):
    out = subprocess.run(["node", "-e", SILENT, str(EXT), platform], capture_output=True, text=True, check=True).stdout
    assert json.loads(out.strip().splitlines()[-1]) == end


# lib.js sleep() in a page whose own timers never fire, as in a window that others cover for minutes.
HIDDEN = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const [, ext, mode] = process.argv;
const asked = [];
const chrome = { runtime: { sendMessage: async (m) => { asked.push(m.ms); if (mode === 'gone') throw new Error('context invalidated'); return true; } } };
const ctx = { chrome, document: { hidden: mode !== 'seen' }, setTimeout: (f) => { if (mode !== 'hidden') setImmediate(f); } };
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ext, 'adapters', 'lib.js'), 'utf8') + ';globalThis.sleep = postqLib.sleep;', ctx);
ctx.sleep(700).then(() => console.log(JSON.stringify(asked)));
"""


@pytest.mark.parametrize("mode, asked", [("hidden", [700]), ("gone", [700]), ("seen", [])])
def test_a_hidden_pages_wait_is_timed_by_the_extension(mode, asked):
    out = subprocess.run(["node", "-e", HIDDEN, str(EXT), mode], capture_output=True, text=True, check=True, timeout=20).stdout
    assert json.loads(out) == asked


# page().go() when Facebook answers www with web.facebook.com the first time.
REDIRECT = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const any = () => new Proxy(function () {}, { get: (t, k) => (k === 'then' ? undefined : any()), apply: () => any() });
const store = () => ({ get: async () => ({}), set: async () => {} });
let url = '', loads = [];
const tabs = new Proxy({ get: async () => ({ url, status: 'complete' }), update: async (id, o) => {
  loads.push(o.url); url = loads.length > 1 ? o.url : `${o.url.replace('//www.', '//web.')}&_rdc=1&_rdr#`; } }, { get: (t, k) => (k in t ? t[k] : any()) });
const chrome = new Proxy({ tabs, storage: { session: store(), local: store() },
  scripting: { executeScript: async () => [{ result: '' }] } }, { get: (t, k) => (k in t ? t[k] : any()) });
const ctx = { chrome, console, URL, Intl, Date, fetch: async () => ({ ok: true, json: async () => ({}) }), clearTimeout: () => {},
  setTimeout: (f, ms) => { if (ms < 60000) setImmediate(f); }, setInterval: () => 0, importScripts: () => {} };
ctx.globalThis = ctx; ctx.self = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(process.argv[1], 'background.js'), 'utf8') + ';globalThis.page = page;globalThis.ad = FB_ADAPTER;', ctx);
ctx.page(1, 'facebook', ctx.ad).go('https://www.facebook.com/x/?time_offset=0').then(() => 'ok', (e) => e.message)
  .then((r) => { console.log(JSON.stringify([r, loads, url])); process.exit(0); });
"""


def test_web_facebook_is_loaded_again_as_www():
    out = subprocess.run(["node", "-e", REDIRECT, str(EXT)], capture_output=True, text=True, check=True, timeout=20).stdout
    res, loads, url = json.loads(out.strip().splitlines()[-1])
    assert res == "ok" and len(loads) == 2 and url == "https://www.facebook.com/x/?time_offset=0#"
