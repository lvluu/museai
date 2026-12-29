"""While the screen is locked a post that needs a drawn window waits, still approved; it does not fail."""
import json
import shutil
import subprocess
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

TOOL = Path(__file__).parent.parent / "tools" / "postq"
postq = SourceFileLoader("postq_cli", str(TOOL / "postq")).load_module()

# background.js in a vm. `queue`: which of three approved items start; `cut`: approve() with the real
# page().visible(), what the queue server is told.
HARNESS = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const [, ext, mode, state] = process.argv;
const any = () => new Proxy(function () {}, { get: (t, k) => (k === 'then' ? undefined : any()), apply: () => any() });
const store = () => ({ get: async () => ({}), set: async () => {} });
let now = 1e12; const calls = [], started = [];
class Clock extends Date { static now() { return now; } }
const chrome = new Proxy({ storage: { session: store(), local: store() }, idle: { queryState: async () => state },
  windows: new Proxy({ create: async () => ({ tabs: [{ id: 1 }] }) }, { get: (t, k) => (k in t ? t[k] : any()) }),
  tabs: new Proxy({ get: async () => ({ windowId: 7 }), remove: async () => {} }, { get: (t, k) => (k in t ? t[k] : any()) }),
  scripting: { executeScript: async () => [{ result: 'hidden' }] },
  system: { display: { getInfo: async () => [{ workArea: { left: 0, top: 0 } }] } },
}, { get: (t, k) => (k in t ? t[k] : any()) });
const ctx = { chrome, console, URL, Intl, Date: Clock, setInterval: () => 0, importScripts: () => {}, AbortSignal,
  fetch: async (url, o) => { if (o?.body) calls.push([url.split('/items')[1], JSON.parse(o.body)]); return { ok: true, status: 200, headers: { get: () => null }, json: async () => [] }; },
  setTimeout: (f, ms) => { now += ms || 0; f(); return 0; } };
ctx.globalThis = ctx; ctx.self = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(ext, 'background.js'), 'utf8')
  + ';globalThis.autoPost = autoPost;globalThis.approve = approve;globalThis.stub = (f) => { start = f; };'
  + 'globalThis.youtubeFlow = youtubeFlow;youtubeChannel = async () => ({ id: "UC", name: "A" });'
  + 'checkOnEditPage = async (i, pg, id) => ({ status: "resumed " + id });'
  + `ADAPTERS.youtube.flow = async () => { throw new Error("${mode === 'youtube' ? 'not found after 60s: form (window covered by others)' : 'wrong channel'}"); };`
  + 'ADAPTERS.meta.flow = async (i, pg) => { await pg.visible(); };', ctx);
if (mode === 'queue') {
  ctx.stub((i, p) => { started.push(i.id); vm.runInContext(`laneBusy['${p}'] = 9`, ctx); });
  const item = (platform, more) => ({ id: platform, platform, account: 'A', auto: true, ...more });
  ctx.autoPost([item('meta', { rush: true }), item('tiktok'), item('youtube')]).then(() => console.log(JSON.stringify(started)));
} else if (mode === 'copies') {
  let tab = '';
  const pg = { go: async (u) => { tab = u.split('/').pop(); }, send: async () => { throw new Error('uploads'); },
    step: async (n) => (n === 'uploads' && tab === 'upload' ? JSON.parse(state).map((r) => ({ title: 'course goi mon', ...r })) : []) };
  ctx.youtubeFlow({ id: 'i', title: 'T', video: { name: 'course-goi-mon.mp4', file: 'v.mp4' } }, pg)
    .then((r) => r.status, (e) => e.message).then((r) => console.log(JSON.stringify(r)));
} else if (mode === 'upload') {
  const steps = [], fails = state.split(',').filter(Boolean);
  const pg = { go: async () => {}, send: async () => steps.push('send'), visible: async (slot) => { steps.push(`visible ${slot}`); },
    step: async (n) => {
      if (n === 'uploads') return [];
      if (n === 'fill') throw new Error('stop');
      if (['setVideo', 'form'].includes(n)) steps.push(n);
      if (n === 'setVideo' && fails.length) throw new Error(fails[0]);
      return {};
    } };
  ctx.youtubeFlow({ id: 'i', slot: 2, title: 'T', video: { name: 'v.mp4', file: 'v.mp4' } }, pg)
    .catch((e) => console.log(JSON.stringify({ steps, error: e.message })));
} else {
  ctx.approve({ id: 'i', platform: mode.startsWith('youtube') ? 'youtube' : 'meta', account: 'A' }, { title: 'edited' }).catch((e) => console.log(JSON.stringify({ error: e.message,
    release: calls.filter(([p]) => p === '/i/release').map(([, b]) => b), hits: calls.map(([p]) => p) })));
}
"""


def run(mode, state):
    out = subprocess.run(["node", "-e", HARNESS, str(TOOL / "ext"), mode, state], capture_output=True, text=True, check=True).stdout
    return json.loads(out.strip().splitlines()[-1])


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_a_locked_screen_starts_no_post():
    assert run("queue", "locked") == []
    assert run("queue", "idle")[0] == "meta"


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_a_post_cut_off_by_the_lock_waits_and_a_covered_window_still_fails():
    res = run("cut", "locked")
    assert "locked" in res["error"] and len(res["release"]) == 1, res
    assert res["release"][0]["wait"] is True and res["release"][0]["title"] == "edited", res
    res = run("cut", "active")
    assert "covered on every screen" in res["error"] and "wait" not in res["release"][0], res


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_a_youtube_step_that_failed_behind_the_lock_waits():
    res = run("youtube", "locked")
    assert "covered by others" in res["error"] and res["release"][0]["wait"] is True, res
    assert "wait" not in run("youtube", "active")["release"][0]
    assert "wait" not in run("youtube-other", "locked")["release"][0]


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
@pytest.mark.parametrize("rows, end", [
    ([{"id": "a", "vis": "Draft"}, {"id": "b", "vis": "", "broken": True}], "resumed a"),
    ([{"id": "b", "vis": "", "broken": True}], "uploads"),
    ([{"id": "c", "vis": "Scheduled"}], "scheduled"),
    ([{"id": "d", "vis": ""}], "no visibility"),
    ([{"id": "a", "vis": "Draft"}, {"id": "e", "vis": "Draft"}], "2 copies"),
])
def test_a_long_film_left_as_a_draft_is_finished_not_uploaded_again(rows, end):
    """The copies are listed under Videos, none under Shorts, with the file name as their title."""
    assert end in run("copies", json.dumps(rows))


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_a_youtube_window_is_uncovered_before_the_upload_and_when_covered_during_it():
    assert run("upload", "") == {"steps": ["send", "visible 2", "setVideo"], "error": "stop"}
    # The file is already in: only the form is waited for again, no second pick.
    res = run("upload", "not found after 60s: details form (window covered by others)")
    assert res == {"steps": ["send", "visible 2", "setVideo", "visible 2", "form"], "error": "stop"}
    assert run("upload", "wrong file") == {"steps": ["send", "visible 2", "setVideo"], "error": "wrong file"}


@pytest.mark.parametrize("wait", [True, False])
def test_the_queue_keeps_a_waiting_item_approved_and_reports_no_failure(monkeypatch, tmp_path, wait):
    monkeypatch.setattr(postq, "ROOT", tmp_path)
    monkeypatch.setattr(postq, "DONE", tmp_path / "done")
    reported = []
    monkeypatch.setattr(postq, "page_outcome", lambda *a: reported.append(a))
    p = tmp_path / "20261228-000000-abcdef.json"
    p.write_text(json.dumps({"id": p.stem, "platform": "meta", "auto": True, "title": "old"}))
    p.with_suffix(".claim").write_text("")
    server = ThreadingHTTPServer(("127.0.0.1", 0), postq.Handler)
    monkeypatch.setattr(postq, "PORT", server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        body = {"error": "locked", "title": "edited", **({"wait": True} if wait else {})}
        urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}/api/items/{p.stem}/release", json.dumps(body).encode(),
            {postq.GUARD_HEADER: "1", "Content-Type": "application/json"}), timeout=10)
    finally:
        server.shutdown()
        server.server_close()
    item = json.loads(p.read_text())
    assert not p.with_suffix(".claim").exists()
    assert (item["auto"], item["last_error"], item["title"], len(reported)) == (
        (True, None, "edited", 0) if wait else (False, "locked", "old", 1))
