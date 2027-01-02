importScripts('follow.js'); // followDashboard: the badge counts the popup's list, the dashboard's "Ready to post"
// The version of this file, same as manifest.json (tests/test_postq_ext_version.py). Not getManifest():
// after an update while Chrome was closed, Chrome starts with the new manifest but the old cached
// service worker (2026-12-27: 0.61 code ran as "0.62", so it neither reloaded nor was refused).
const CODE = '0.82';
const QUEUE = 'http://127.0.0.1:8766';
const DASH = 'http://127.0.0.1:18610/dashboard/posts';
const CHUNK = 4 * 1024 * 1024; // bytes per executeScript call while moving a video into the tab
const UPLOAD_TIMEOUT_MS = 60 * 60 * 1000;
const log = (...args) => console.debug('[post-approve]', ...args);

// Background side of each platform: where the composer lives and which page scripts drive it.
const ADAPTERS = {
  youtube: { url: 'https://www.youtube.com/upload', host: 'studio.youtube.com', files: ['adapters/lib.js', 'adapters/youtube.js'], flow: youtubeFlow },
  x: { url: 'https://x.com/compose/post', host: 'x.com', files: ['adapters/lib.js', 'adapters/x.js'], flow: xFlow },
  meta: { url: 'https://business.facebook.com/latest/', host: 'business.facebook.com', files: ['adapters/lib.js', 'adapters/meta.js'], flow: metaFlow },
  tiktok: { url: 'https://www.tiktok.com/tiktokstudio/upload', host: 'www.tiktok.com', files: ['adapters/lib.js', 'adapters/tiktok.js'], flow: tiktokFlow },
};

const api = (path, body) => fetch(`${QUEUE}/api/items${path}`, {
  method: 'POST',
  headers: { 'X-Postq': '1', 'X-Postq-Ext': CODE, 'Content-Type': 'application/json' },
  body: JSON.stringify(body ?? {}),
});

// Progress lines the popup shows while a post runs (the popup may be closed and reopened meanwhile).
async function progress(id, line) {
  log(id, line);
  const { progress: all = {} } = await chrome.storage.session.get('progress');
  await chrome.storage.session.set({ progress: { ...all, [id]: line } });
}

// Chrome keeps running the code it loaded until the extension is reloaded, even after `git pull`
// updated the folder (2026-11-25: 0.36 kept running while postq shipped 0.42). When the folder's
// manifest has another version and no post runs, reload from disk. At most once per 10 min, so a
// folder Chrome cannot read never turns into a reload loop.
async function reloadIfUpdated() {
  if (running.size || starting.size) return false;
  let disk;
  try { disk = (await (await fetch(chrome.runtime.getURL('manifest.json'), { cache: 'no-store' })).json()).version; } catch { return false; }
  if (!disk || disk === CODE) return false;
  const { reloadedAt = 0 } = await chrome.storage.local.get('reloadedAt');
  if (Date.now() - reloadedAt < 10 * 60000) return false;
  await chrome.storage.local.set({ reloadedAt: Date.now() });
  log('folder has', disk, 'running', CODE, ': reloading');
  chrome.runtime.reload();
  return true;
}

async function refreshBadge() {
  if (await reloadIfUpdated()) return;
  try {
    // The header tells the queue server the extension is alive (`postq approve` warns when it is not).
    const res = await fetch(`${QUEUE}/api/items`, { headers: { 'X-Postq-Poller': CODE } });
    // The folder Chrome loads is older than postq (a feature-branch checkout): a reload cannot help.
    const stale = res.headers.get('X-Postq-Ext-Stale');
    chrome.action.setTitle({ title: stale ? `post-approve: OUTDATED - ${stale}` : 'post-approve: pending posts' });
    if (stale) {
      chrome.action.setBadgeText({ text: 'OLD' });
      chrome.action.setBadgeBackgroundColor({ color: '#e67e00' });
      return; // old code must not post: postq refuses it anyway (`approve` checks the version)
    }
    const items = await res.json();
    let shown = items;
    try {
      const feed = await (await fetch(DASH, { signal: AbortSignal.timeout(4000) })).json();
      if (Array.isArray(feed.videos)) shown = followDashboard(items, dashboardVideos(feed)).items;
    } catch { /* dashboard down: count the whole queue */ }
    chrome.action.setBadgeText({ text: shown.length ? String(shown.length) : '' });
    chrome.action.setBadgeBackgroundColor({ color: '#cc0000' });
    autoPost(items).then(labelLeftovers).catch((e) => log('label retry', e.message));
  } catch {
    chrome.action.setBadgeText({ text: '' });
  }
}

// `postq approve` sets item.auto. The claim stops a second start while one runs, and a failed post
// comes back from the server with auto cleared, so it is not retried until approved again.
// One platform at a time (curPlatform, drained before the next), one account at a time within it; each post in its own window. A window of its own renders even when
// another is in front (Chrome pauses only hidden tabs and fully covered windows), and it never takes
// focus, so the popup stays open. YouTube: three lanes on one channel until it is empty (a lane
// never joins another channel while a post runs, a channel switch is login-wide); Business Suite and X pick the account per post.
const LANES = { youtube: 3, meta: 1, x: 1, tiktok: 1 };
const laneBusy = {};
const ytActive = new Map(); // id -> account of in-flight auto posts: a new one joins only that account
const skipUntil = new Map(); // id -> ms: a refused claim (held or posting elsewhere) waits, no spin
// Facebook blocked Business Suite ("You're Temporarily Blocked", 2026-11-05) after a reel every ~75 s
// back to back. Meta posts now start GAP apart (with jitter), and a block page pauses the lane for
// PAUSE. Both live in chrome.storage.local, so an extension reload does not reset them.
const GAP_MS = { meta: [8 * 60000, 12 * 60000] };
const PAUSE_MS = 6 * 60 * 60000;
const BLOCKED = /temporarily blocked|you can.t use this feature right now|going too fast|misusing this feature/i;
class Blocked extends Error {}
// Chrome draws no window while the screen is locked: no cover can be set, and Studio's upload form never opens.
// These posts wait, still approved, until it is unlocked (2026-12-28: a locked Mac failed one approved reel
// after another; 2026-12-29: two YouTube videos).
class Locked extends Error {}
const NEEDS_SCREEN = new Set(['meta', 'tiktok', 'youtube']);
const screenLocked = async () => (await chrome.idle.queryState(15)) === 'locked';
let laneNext = {}; // platform -> ms before which the lane starts nothing new
let ytCurrent = ''; // YouTube channel Studio is on, as last confirmed: drained before any switch
// Series channel ("dream", "travel", "healing", "chinese") that posts first on every platform. '' = none.
// Change: chrome.storage.local.set({ priorityChannel: 'travel' }) in the service worker console.
let priorityChannel = 'dream';
const laneNextLoaded = chrome.storage.local.get(['laneNext', 'ytCurrent', 'priorityChannel']).then(({ laneNext: ln, ytCurrent: yc, priorityChannel: pc }) => {
  laneNext = ln || {};
  ytCurrent = yc || '';
  if (typeof pc === 'string') priorityChannel = pc;
});
async function setYtCurrent(account) {
  ytCurrent = account;
  await chrome.storage.local.set({ ytCurrent });
}
async function holdLane(platform, ms) {
  laneNext = { ...laneNext, [platform]: Math.max(laneNext[platform] || 0, Date.now() + ms) };
  await chrome.storage.local.set({ laneNext });
}
let curPlatform = ''; // the one platform the auto queue works on: drained before it moves to the next
const lastAcct = {}; // platform -> account last started (YouTube uses ytCurrent)
async function autoPost(items) {
  await laneNextLoaded;
  const locked = await screenLocked();
  const now = Date.now();
  const ready = (i, p) => i.auto && i.platform === p && !(locked && NEEDS_SCREEN.has(p)) && !running.has(i.id)
    && !starting.has(i.id) && !((skipUntil.get(i.id) || 0) > now);
  const isPrio = (i) => priorityChannel && i.channel === priorityChannel;
  // A held lane (Meta gap) is waited out; a long pause (block page) lets the next platform go.
  const waitOk = (p) => (laneNext[p] || 0) - now < 15 * 60000;
  // A rush item (a "post now" tap) starts at once: past the Meta gap and the platform being drained.
  for (const item of items.filter((i) => i.rush && LANES[i.platform] && ready(i, i.platform))) {
    if (!laneBusy[item.platform]) start(item, item.platform); // an idle lane only: no account switch mid-run
  }
  const busy = Object.keys(LANES).find((p) => (laneBusy[p] || 0) > 0);
  if (busy) curPlatform = busy;
  else if (!curPlatform || !items.some((i) => ready(i, curPlatform)) || !waitOk(curPlatform)) {
    const cand = items.filter((i) => LANES[i.platform] && ready(i, i.platform) && waitOk(i.platform));
    curPlatform = (cand.find(isPrio) || cand[0])?.platform || '';
  }
  const platform = curPlatform;
  if (!platform) return;
  const n = LANES[platform];
  while ((laneBusy[platform] || 0) < n) {
    if ((laneNext[platform] || 0) > Date.now()) break;
    // Priority channel (Dream) goes first; then the rest in queue order.
    const pool = items.filter((i) => ready(i, platform) && isPrio(i));
    const rest = items.filter((i) => ready(i, platform) && !isPrio(i));
    const queue = [...pool, ...rest];
    // One account at a time: the in-flight one, else the priority channel's, else the one last used while
    // it has auto items; switch only when none are left (an account switch costs a re-login / page reload).
    const last = platform === 'youtube' ? ytCurrent : lastAcct[platform];
    const acct = [...ytActive.values()][0] ?? pool[0]?.account ?? (queue.some((i) => i.account === last) ? last : undefined);
    const item = queue.find((i) => acct === undefined || i.account === acct);
    if (!item) break;
    start(item, platform);
  }
}

function start(item, platform) {
  laneBusy[platform] = (laneBusy[platform] || 0) + 1;
  starting.add(item.id);
  ytActive.set(item.id, item.account);
  lastAcct[platform] = item.account;
  const gap = GAP_MS[platform];
  if (gap) holdLane(platform, gap[0] + Math.random() * (gap[1] - gap[0]));
  approve(item, {})
    .catch((e) => {
      log('auto failed', item.id, e.message);
      if (/Already being posted/.test(e.message)) skipUntil.set(item.id, Date.now() + 120000);
    })
    .finally(() => { laneBusy[platform] -= 1; starting.delete(item.id); ytActive.delete(item.id); });
}

const starting = new Set();
const running = new Set();
const slots = new Set(); // window positions in use (cascaded, so each window keeps a visible strip)
async function approve(item, edits, manual = false) {
  if (running.has(item.id)) throw new Error('Already posting.');
  const adapter = ADAPTERS[item.platform];
  if (!adapter) throw new Error(`No ${item.platform} adapter yet.`);
  const claim = await api(`/${item.id}/claim`);
  // 426: this extension is older than the one beside the queue server (loaded from a stale checkout).
  if (claim.status === 426) throw new Error(await claim.text());
  if (!claim.ok) throw new Error('Already being posted (or posted) elsewhere: skipped.');
  running.add(item.id);
  const post = { ...item, ...edits };
  let tabId;
  try {
    // Visible tab: Studio renders its upload form with requestAnimationFrame, which Chrome pauses
    // in background tabs, so a hidden tab never shows the details form (checked 2026-11).
    // More windows than slots (or a slot never freed) must not leave `slot` undefined: windows.create
    // rejects a NaN position.
    const slot = [...Array(8).keys()].find((k) => !slots.has(k)) ?? slots.size % 8;
    slots.add(slot);
    post.slot = slot;
    // A single card's Approve opens maximized and focused so the schedule date is easy to change;
    // the auto queue keeps small unfocused cascaded windows (several maximized ones would hide each other).
    const win = await chrome.windows.create(manual
      ? { url: adapter.url, focused: true, type: 'normal', state: 'maximized' }
      : { url: adapter.url, focused: false, type: 'normal',
        left: 40 + slot * 70, top: 40 + slot * 50, width: 1280, height: 900 });
    tabId = win.tabs[0].id;
    const flow = item.kind === 'branding' ? brandingFlow : adapter.flow;
    const result = await flow(post, page(tabId, item.platform, adapter));
    await api(`/${item.id}`, { ...edits, ...result });
    await progress(item.id, `${result.status}${result.url ? ` · ${result.url}` : ''}`);
    if (result.status !== 'dry-run') chrome.tabs.remove(liveTab(tabId)).catch(() => {}); // last tab: closes its window
    return result;
  } catch (e) {
    // An upload that got as far as a video id is kept, so the retry finishes that video, no second copy.
    // Locked is thrown only before anything is submitted: the item stays approved, with the card's edits.
    // A YouTube step that failed in a window the lock hid waits too: its retry finds the copy already on the channel.
    const wait = e instanceof Locked
      || (item.platform === 'youtube' && /window covered by others/.test(e.message) && await screenLocked());
    await api(`/${item.id}/release`, { error: e.message, video_id: post.video_id, ...(wait && { ...edits, wait }) });
    if (e instanceof Blocked) {
      // Not the item's fault: pause the whole lane and keep the item approved for after the pause.
      await holdLane(item.platform, e.ms || PAUSE_MS);
      await api(`/${item.id}/approve`);
      const until = new Date(laneNext[item.platform]).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
      await progress(item.id, `paused: ${e.message} · ${item.platform} posts wait until ${until}`);
    } else if (wait) await progress(item.id, `waiting: ${e.message}`);
    else await progress(item.id, `failed: ${e.message}`);
    // Close it too: the error is in the queue (last_error) and a retry opens a fresh window.
    if (tabId) chrome.tabs.remove(liveTab(tabId)).catch(() => {});
    throw e;
  } finally {
    running.delete(item.id);
    slots.delete(post.slot);
    refreshBadge();
  }
}

// Chrome swaps in a new tab id when it activates a prerendered page (TikTok/Meta prerender their own
// links), so a posting tab can change id mid-flow, mostly on the navigation after Post/Schedule.
// Every call follows the swap; the old id answers "No tab with id: N".
const swapped = new Map();
chrome.tabs.onReplaced.addListener((added, removed) => swapped.set(removed, added));
function liveTab(id) {
  while (swapped.has(id)) id = swapped.get(id);
  return id;
}

// A person does not act the instant a page answers: every page action waits 1-3 s first (user rule 2026-11-24).
const ACTION_WAIT_MS = [1000, 3000];
const actionWait = () => new Promise((r) => setTimeout(r, ACTION_WAIT_MS[0] + Math.random() * (ACTION_WAIT_MS[1] - ACTION_WAIT_MS[0])));

// Page driver for one tab: waits for the platform host, injects lib + adapter, runs steps.
// A script Chrome never gets an answer from waits for ever.
async function limited(what, ms, work) {
  let timer;
  const late = new Promise((_, no) => { timer = setTimeout(() => no(new Error(`${what}: gave up after ${ms / 60000} min`)), ms); });
  try { return await Promise.race([work, late]); } finally { clearTimeout(timer); }
}
const FB_LIMIT_MS = 8 * 60000; // looking for the reel opens a week's posts one by one, which takes minutes

function page(tabId, platform, adapter) {
  const id = () => (tabId = liveTab(tabId));
  // Facebook's AI label is set after the post is in, yet it holds the lane, and with it every platform: twice on
  // 2027-01-01 it ran on for over 30 min and nothing went out until the extension was reloaded. It gives up instead.
  const exec = (what, script) => (platform === 'facebook'
    ? limited(what, FB_LIMIT_MS, chrome.scripting.executeScript(script)) : chrome.scripting.executeScript(script));
  async function inject() {
    const end = Date.now() + 60000;
    for (let again = 0; ;) {
      const tab = await chrome.tabs.get(id());
      // Facebook now and then sends www on to web.facebook.com, where the extension may not run: www once more.
      if (platform === 'facebook' && tab.status === 'complete' && /^https:\/\/web\.facebook\.com\//.test(tab.url || '') && again < 3) {
        again += 1;
        const to = new URL(tab.url.replace('//web.', '//www.'));
        for (const k of ['_rdc', '_rdr']) to.searchParams.delete(k);
        await chrome.tabs.update(id(), { url: to.href });
        await new Promise((r) => setTimeout(r, 2000));
        continue;
      }
      if (/facebook\.com\/checkpoint/.test(tab.url || '')) throw new Blocked(`Facebook checkpoint (${tab.url})`);
      if (tab.status === 'complete' && new URL(tab.url || 'about:blank').host === adapter.host) break;
      if (Date.now() > end) throw new Error(`${adapter.host} did not load (logged in? tab url: ${tab.url})`);
      await new Promise((r) => setTimeout(r, 500));
    }
    const [{ result: text }] = await exec('page text', {
      target: { tabId: id() }, func: () => (document.body?.innerText || '').slice(0, 3000),
    });
    if (/^(meta|facebook)$/.test(platform) && BLOCKED.test(text)) throw new Blocked(`${adapter.host} says: ${text.trim().split('\n').slice(0, 2).join(' ').slice(0, 160)}`);
    if (/^(youtube|facebook)$/.test(platform)) await main(framesWhileCovered);
    await exec('page scripts', { target: { tabId: id() }, files: adapter.files });
  }
  async function step(name, ...args) {
    await actionWait();
    const run = async () => (await exec(`step ${name}`, {
      target: { tabId: id() }, func: (p, s, a) => globalThis.postqRun(p, s, a), args: [platform, name, args],
    }))[0];
    const gone = /frame with id|was removed|cannot access contents|context invalidated|no tab with id/i;
    let result;
    for (let attempt = 1; ; attempt++) {
      let lost = null;
      try {
        ({ result } = await run());
        if (!result) lost = new Error(`step ${name}: no answer from the page (navigated away?)`);
      } catch (e) {
        if (!gone.test(e.message)) throw e;
        lost = e;
      }
      if (!lost) break;
      if (name === 'submit' || name === 'label' || attempt >= 3) throw lost;
      await new Promise((r) => setTimeout(r, 2000));
      await inject();
    }
    if (result.error) throw new Error(`step ${name}: ${result.error}`);
    return result.value;
  }
  // Pull the file from the queue server in ranges and hand it to the page chunk by chunk.
  async function send(slot, media, onPct) {
    // The file's real size comes back in Content-Range: a queue item's recorded size can be stale.
    let size = media.size;
    for (let start = 0; start < size; start += CHUNK) {
      const res = await fetch(`${QUEUE}/media/${media.file}`, { headers: { Range: `bytes=${start}-${Math.min(start + CHUNK, size) - 1}` } });
      if (res.status !== 206) throw new Error(`queue server answered ${res.status} for ${media.file}`);
      size = Number((res.headers.get('Content-Range') || '').split('/')[1]) || size;
      const bytes = new Uint8Array(await res.arrayBuffer());
      const end = start + bytes.length - 1;
      // Native base64 (Chrome 140+): the old per-character loop kept a core busy for minutes per video.
      const got = await chrome.scripting.executeScript({
        target: { tabId: id() }, func: (s, b, f) => globalThis.postqLib.chunk(s, b, f), args: [slot, bytes.toBase64(), start === 0],
      });
      if (got[0].result !== end + 1) throw new Error(`${slot} transfer broke at byte ${start}`);
      onPct?.(Math.round(((end + 1) / size) * 100));
    }
  }
  // A window that others cover completely is hidden to its page: Chrome draws nothing in it, and Business
  // Suite then never adds its Thumbnail section, also not when the window shows up later (2026-12-24: a reel
  // went out without its cover). A new window opens right behind the one in use, so it moves to another
  // screen until the page is visible. Second round with focus: over Chrome's own windows there; the keyboard
  // stays where it was unless Chrome is the app in use.
  // True when the window was fine where it stood, false when it had to move.
  // `slot` keeps the cascade: YouTube windows that post at the same time must not end up on top of each other.
  async function visible(slot = 0) {
    const unlocked = async () => { if (await screenLocked()) throw new Locked('the screen is locked, nothing posted yet: goes on by itself after you unlock it'); };
    await unlocked();
    // It has to stay visible: a window just opened or moved says so until Chrome has seen that it is covered.
    const seen = async () => {
      let since = null;
      for (const end = Date.now() + 7000; Date.now() < end; await new Promise((r) => setTimeout(r, 300))) {
        const [{ result }] = await chrome.scripting.executeScript({
          target: { tabId: id() }, injectImmediately: true, func: () => document.visibilityState,
        });
        since = result === 'visible' ? since ?? Date.now() : null;
        if (since !== null && Date.now() - since >= 3000) return true;
      }
      return false;
    };
    if (await seen()) return true;
    const { windowId } = await chrome.tabs.get(id());
    const spots = (await chrome.system.display.getInfo()).map(({ workArea: a }) => ({ left: a.left + 40 + slot * 70, top: a.top + 40 + slot * 50 }));
    for (const spot of [...spots, ...spots.map((s) => ({ ...s, focused: true }))]) {
      await chrome.windows.update(windowId, spot);
      if (await seen()) return false;
    }
    await unlocked(); // locked while the window was being moved
    throw new Error('the posting window is covered on every screen, so the site does not draw its form: nothing posted. Bring Chrome to the front and approve again');
  }
  // Load another page in the same tab and re-inject (status reads 'complete' until the new load starts).
  // `until`: the URL prefix to wait for, where the site rewrites the query string on load.
  async function go(url, until = url) {
    await actionWait();
    await chrome.tabs.update(id(), { url, active: true });
    const end = Date.now() + 60000;
    const there = (u) => u?.startsWith(until) || (platform === 'facebook' && u?.startsWith(until.replace('//www.', '//web.')));
    while (!there((await chrome.tabs.get(id())).url)) {
      if (Date.now() > end) throw new Error(`tab did not go to ${url} (a "leave page?" prompt?)`);
      await new Promise((r) => setTimeout(r, 500));
    }
    await inject();
  }
  // After a channel switch: let Studio's own reload settle, then load the upload page again.
  async function reopen(url = adapter.url) {
    const end = Date.now() + 30000;
    const before = (await chrome.tabs.get(id())).url;
    while ((await chrome.tabs.get(id())).url === before && Date.now() < end) await new Promise((r) => setTimeout(r, 500));
    while ((await chrome.tabs.get(id())).status !== 'complete' && Date.now() < end) await new Promise((r) => setTimeout(r, 500));
    await chrome.tabs.update(id(), { url, active: true });
    while ((await chrome.tabs.get(id())).status === 'complete' && Date.now() < end) await new Promise((r) => setTimeout(r, 200));
    await inject();
  }
  // Run `func` in the page's own (MAIN) world, e.g. to patch a prototype the page itself calls.
  async function main(func, ...args) {
    await exec('page patch', { target: { tabId: id() }, world: 'MAIN', func, args });
  }
  // Same tab, another site's adapter.
  const other = (name, ad) => page(id(), name, ad);
  return { inject, step, send, go, reopen, main, visible, other };
}

const mimeOf = (file) => ({ mp4: 'video/mp4', mov: 'video/quicktime', webm: 'video/webm', jpg: 'image/jpeg',
  jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp' })[file.split('.').pop()];

const accountMatches = (want, who) => {
  const norm = (s) => (s || '').trim().replace(/^@/, '').toLowerCase();
  return [who.name, who.id].some((v) => v && norm(v) === norm(want));
};

// Studio on the item's channel (switched when it is on another one, and refused when the switch does
// not take): nothing is ever set on the wrong channel. Returns whoami {name, id}.
async function youtubeChannel(item, pg) {
  const say = (line) => progress(item.id, line);
  await say('Opening YouTube Studio…');
  await pg.inject();
  await pg.step('ready');
  let who = await pg.step('whoami');
  if (!accountMatches(item.account, who)) {
    await say(`Studio is on "${who.name}", switching to "${item.account}"…`);
    await pg.step('switchChannel', item.account);
    await pg.reopen(); // the switch reloads Studio on the channel's dashboard
    await pg.step('ready');
    who = await pg.step('whoami');
    if (!accountMatches(item.account, who)) {
      throw new Error(`switched channel, but Studio is on "${who.name}" (${who.id}), item wants "${item.account}"`);
    }
  }
  await setYtCurrent(item.account);
  return who;
}

async function youtubeFlow(item, pg) {
  const say = (line) => progress(item.id, line);
  const who = await youtubeChannel(item, pg);
  const when = item.schedule_at ? Date.parse(item.schedule_at) : null;
  // A run killed between upload and saving the id (reload, crash, closed window) left a copy on the
  // channel: find it by title (or the filename title a fresh draft gets) and finish that one instead.
  if (!item.video_id) {
    await say(`Channel ${who.name} ✓ · checking it has no copy of this video yet…`);
    const want = new Set([item.title, item.video.name.replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' ')].map(fold));
    const copies = [];
    // A long film is listed under Videos, not under Shorts. An interrupted upload holds no video: not a copy.
    for (const tab of ['short', 'upload']) {
      await pg.go(`https://studio.youtube.com/channel/${who.id}/videos/${tab}`);
      copies.push(...(await pg.step('uploads')).filter((u) => want.has(fold(u.title)) && !u.broken && !copies.some((c) => c.id === u.id)));
    }
    if (copies.length > 1) throw new Error(`${copies.length} copies of "${item.title}" already on the channel (${copies.map((c) => `${c.id} ${c.vis}`).join(', ')}): delete the extras in Studio, then approve again`);
    const copy = copies[0];
    if (copy && !copy.vis) throw new Error(`Studio shows no visibility for ${copy.id} "${copy.title}": check it there, then approve again`);
    if (copy && !/draft/i.test(copy.vis)) {
      // Already public / scheduled: this item is done; touching it again could only break it.
      return { status: /schedul/i.test(copy.vis) ? 'scheduled' : 'posted', url: `https://youtube.com/shorts/${copy.id}`,
        video_id: copy.id, log: `already on the channel as ${copy.id} (${copy.vis}): not uploaded again` };
    }
    if (copy) {
      item.video_id = copy.id;
      await say(`Found an earlier draft ${copy.id}: finishing it, no second copy`);
    } else {
      await pg.go(ADAPTERS.youtube.url, 'https://studio.youtube.com');
      await pg.step('ready');
    }
  }
  // Already uploaded (`postq approve --video <id>`): no second copy, only finish and check that video.
  if (item.video_id) {
    await say(`Channel ${who.name} ✓ · resuming video ${item.video_id}`);
    return checkOnEditPage(item, pg, item.video_id, `https://youtube.com/shorts/${item.video_id}`, when, 'resumed');
  }
  await say(`Channel ${who.name} ✓ · moving video into the tab…`);
  await pg.send('video', item.video, (p) => say(`Moving video into the tab ${p}%`));
  // Studio never opens its details form in a covered window (2026-12-29: the film went up, the post failed).
  await pg.visible(item.slot);
  try {
    await pg.step('setVideo', item.video.name, mimeOf(item.video.file));
  } catch (e) {
    // Covered while it waited: the file is already in, so uncover the window and only wait for the form.
    if (!/window covered by others/.test(e.message)) throw e;
    await pg.visible(item.slot);
    await pg.step('form');
  }
  item.video_id = (await pg.step('progress')).url?.match(/(?:shorts\/|youtu\.be\/|[?&]v=)([\w-]{11})/)?.[1];
  await say('Filling details…');
  const warnings = await pg.step('fill', item);
  await pg.step('toVisibility');
  const vis = await pg.step('visibility', item, when);
  const note = [vis.mode === 'scheduled' ? `scheduled ${vis.date} ${vis.time} (${vis.zone})` : vis.mode, ...warnings].join(' · ');
  await say(note);

  const end = Date.now() + UPLOAD_TIMEOUT_MS;
  for (let p = await pg.step('progress'); p.uploading; p = await pg.step('progress')) {
    if (Date.now() > end) throw new Error(`upload did not finish within 60 min (${p.label})`);
    await say(`${p.label}`);
    await new Promise((r) => setTimeout(r, 3000));
  }
  const { url } = await pg.step('progress');
  if (item.dry_run) return { status: 'dry-run', url, log: `${note} · form filled, not submitted (tab left open)` };
  const sent = await pg.step('submit');
  const link = sent.url || url;
  await say(`${sent.confirm} · checking the edit page`);
  const id = link?.match(/(?:shorts\/|youtu\.be\/|[?&]v=)([\w-]{11})/)?.[1];
  if (!id) throw new Error(`pressed "${sent.button}" but got no video id to check (link: ${link})`);
  return checkOnEditPage(item, pg, id, link, when, note);
}

// Only the saved video counts: reopen it in Studio, schedule it if it is still a draft, fix what
// drifted, read the schedule back.
async function checkOnEditPage(item, pg, id, link, when, note) {
  const say = (line) => progress(item.id, line);
  const edit = `https://studio.youtube.com/video/${id}/edit`;
  // A dry run that finds the video already uploaded (an earlier dry run left a draft, or a copy is on the
  // channel) stops here: scheduling, fixing fields or the cover would post it for real (2026-11-24, 001).
  if (item.dry_run) return { status: 'dry-run', url: edit, log: `${note} · video ${id} already on the channel: dry run, nothing pressed` };
  await pg.go(edit);
  if (await pg.step('openDraft')) {
    await say('Still a draft: setting its schedule…');
    await pg.step('toVisibility');
    await pg.step('visibility', item, when);
    const sent = await pg.step('submit');
    await say(`${sent.confirm} · checking the edit page`);
    await pg.go(edit);
    if (await pg.step('openDraft')) throw new Error(`video ${id} is still a draft after "${sent.button}"`);
  }
  // Cover goes up on the edit page: the upload dialog has no thumbnail picker for Shorts.
  if (item.cover) await pg.send('cover', item.cover, (p) => say(`Moving thumbnail into the tab ${p}%`));
  const checks = await pg.step('verify', { ...item, cover: item.cover && { name: item.cover.name, type: mimeOf(item.cover.file) } }, when);
  return { status: when ? 'scheduled' : 'posted', url: link, log: [note, ...checks].join(' · ') };
}

// Channel art: every image of the item set on the editing page, published once, then read back on a
// fresh load of the page. Setting the same images again converges, so a retry is safe.
async function brandingFlow(item, pg) {
  const say = (line) => progress(item.id, line);
  const who = await youtubeChannel(item, pg);
  const edit = `https://studio.youtube.com/channel/${who.id}/editing/profile`;
  const slots = Object.keys(item.images); // postq stores them in Studio's order: avatar, banner, watermark
  await pg.go(edit);
  const before = await pg.step('artState');
  for (const slot of slots) {
    const img = item.images[slot];
    await say(`Channel ${who.name} ✓ · moving ${slot} into the tab…`);
    await pg.send(slot, img);
    await say(`Setting ${slot}…`);
    await pg.step('setArt', slot, img.name, mimeOf(img.file));
  }
  await say('Publishing channel art…');
  await pg.step('publishArt');
  // Another page first: go() to the URL the tab already shows would inject into the page being replaced.
  await pg.go(`https://studio.youtube.com/channel/${who.id}/videos/short`);
  await pg.go(edit);
  const after = await pg.step('artState', slots, before);
  const bad = slots.filter((s) => !after.set[s]).map((s) => `${s} shows no image`);
  if (bad.length) throw new Error(`channel art after Publish and reload: ${bad.join(', ')}`);
  // Studio serves an image identical to the one it replaces under the same URL, so "unchanged" is not a failure:
  // publishArt already proved Studio published, and every slot holds an image.
  const note = (s) => (s === 'banner' ? 'banner ✓ (presence only: Studio shows no banner URL)'
    : after[s] === before[s] ? `${s} ✓ (same URL: identical to the previous image)` : `${s} ✓ changed`);
  return { status: 'posted', url: edit, log: slots.map(note).join(' · ') };
}

const X_SCHEDULED = 'https://x.com/compose/post/unsent/scheduled';

// X: one composer, no account switch here (the wrong @handle stops the post), no custom thumbnail.
// The Scheduled list is checked first (a retry must not schedule a second copy) and after.
async function xFlow(item, pg) {
  const say = (line) => progress(item.id, line);
  await say('Opening the X composer…');
  await pg.inject();
  await pg.step('ready');
  const who = await pg.step('whoami');
  if (!accountMatches(item.account, who)) {
    throw new Error(`x.com is on @${who.id}, item wants @${item.account.replace(/^@/, '')}: switch account on x.com, then approve again`);
  }
  const when = item.schedule_at ? Date.parse(item.schedule_at) : null;
  if (when && !item.dry_run) {
    await say(`@${who.id} ✓ · checking the Scheduled list…`);
    await pg.go(X_SCHEDULED);
    const there = await pg.step('findScheduled', item.caption, when);
    if (there?.line) return { status: 'scheduled', url: X_SCHEDULED, log: `already scheduled: ${there.line}` };
    if (there?.wrong) throw new Error(`same text already scheduled at another time (${there.wrong}): fix it on x.com`);
    await pg.go(ADAPTERS.x.url);
    await pg.step('ready');
  }
  await say(`@${who.id} ✓ · moving video into the tab…`);
  await pg.send('video', item.video, (p) => say(`Moving video into the tab ${p}%`));
  await pg.step('setVideo', item.video.name, mimeOf(item.video.file));
  await say('Filling text…');
  await pg.step('fill', item);
  const ai = await pg.step('aiLabel');
  const sched = when ? await pg.step('schedule', when) : null;
  const note = [sched ? `${sched.line} (${sched.zone})` : 'post now', ai, 'no custom thumbnail on X'].join(' · ');
  await say(note);
  // Uploading -> Processing -> Ready; the Schedule/Post button turns on once X has the video.
  const end = Date.now() + UPLOAD_TIMEOUT_MS;
  let idle = 0; // checks with the button off and nothing uploading (text over 280?)
  for (let p = await pg.step('progress'); p.error || p.uploading || p.off; p = await pg.step('progress')) {
    if (p.error) throw new Error(`X rejected the video: ${p.error}`);
    if (Date.now() > end) throw new Error(`upload did not finish within 60 min (${p.label})`);
    if (!p.uploading && ++idle > 10) throw new Error(`"${p.button}" stays off with the video ready (${p.label}): text too long?`);
    await say(p.label || 'waiting for X…');
    await new Promise((r) => setTimeout(r, 3000));
  }
  if (item.dry_run) return { status: 'dry-run', url: null, log: `${note} · composer filled, not sent (tab left open)` };
  const sent = await pg.step('submit');
  if (!when) return { status: 'posted', url: `https://x.com/${who.id}`, log: `${note} · ${sent.confirm}` };
  await say(`${sent.confirm} · checking the Scheduled list`);
  await pg.go(X_SCHEDULED);
  const got = await pg.step('findScheduled', item.caption, when);
  if (!got?.line) throw new Error(`pressed "${sent.button}" but the Scheduled list has no matching post${got?.wrong ? ` (found ${got.wrong})` : ''}`);
  return { status: 'scheduled', url: X_SCHEDULED, log: `${note} · on the Scheduled list: ${got.line}` };
}

// MAIN world: Studio opens its dialogs and popovers in requestAnimationFrame, which Chrome pauses while other
// windows cover this one, so they never showed (2026-12-26). Facebook's list of profiles does the same (2026-12-28).
// Every callback also gets a timer: the first runs it.
function framesWhileCovered() {
  if (window.__postqFrames) return;
  window.__postqFrames = true;
  const raf = window.requestAnimationFrame.bind(window);
  const caf = window.cancelAnimationFrame.bind(window);
  const timers = new Map(); // frame id -> its timer; gone once the callback ran or was cancelled
  const drop = (id) => { clearTimeout(timers.get(id)); caf(id); return timers.delete(id); };
  window.requestAnimationFrame = (cb) => {
    const run = (now) => { if (drop(id)) cb(now); };
    const id = raf(run);
    timers.set(id, setTimeout(() => run(performance.now()), 100));
    return id;
  };
  window.cancelAnimationFrame = (id) => { drop(id); };
}

// MAIN world: Business Suite opens its file picker with .click() on a detached <input type=file>.
// Keep that input instead (in the DOM, marked), so the adapter can set its files; no native dialog.
function hookFileInputs() {
  if (window.__postqFileHook) return;
  window.__postqFileHook = true;
  const click = HTMLInputElement.prototype.click;
  HTMLInputElement.prototype.click = function () {
    if (this.type !== 'file') return click.call(this);
    this.dataset.postqFile = String(Date.now());
    this.style.display = 'none';
    if (!this.isConnected) document.body.appendChild(this);
  };
}

const BS = 'https://business.facebook.com/latest';
// "17 November 12:00": how the Scheduled list shows a time in the Page's zone.
function listTime(ms, tz) {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', { timeZone: tz, day: 'numeric', month: 'long',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
  return `${p.day} ${p.month} ${p.hour}:${p.minute}`;
}

// Reels have no title field: item.title goes in as each caption's first line, unless that line already is it.
const fold = (s) => (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
function titled(title, caption) {
  if (!title || !caption || fold(caption.split('\n')[0]) === fold(title)) return caption;
  return `${title}\n${caption}`;
}

// One Business Suite Reel for the Page and/or its Instagram account (item.targets).
// Business Suite takes a scheduled post only 20 min to 29 days ahead. A past slot goes out soon after
// now; a slot too far ahead is never moved (2026-11: clamping it to now+28 d saved reels at the run
// time of day, e.g. 16:38 for a 19:00 slot): the item waits until its slot is inside the window.
const META_MIN_MS = 25 * 60000;
const META_MAX_MS = 29 * 86400000 - 30 * 60000;
// Business Suite has no AI label switch (composers and Edit reel checked 2026-12-25), so Facebook and
// Instagram captions say it, and labelFacebook sets Facebook's real label afterwards. "AI" only in capitals: "ai" is Vietnamese for "who".
const SAYS_AI = /(?:with|by|bằng|bởi|do) AI(?![\p{L}\p{N}])|(?<![\p{L}\p{N}])AI[- ]?(?:generated|made)|#(?:AI|ai)(?:generated|video|art)?(?![\p{L}\p{N}])/u;
function aiCaption(caption) {
  return !caption || SAYS_AI.test(caption) ? caption : `${caption.trimEnd()}\n\n✨ Made with AI`;
}

function metaWhen(when) {
  if (!when) return when;
  const now = Date.now();
  if (when < now + META_MIN_MS) return now + META_MIN_MS;
  if (when > now + META_MAX_MS) {
    throw new Error(`slot is more than 29 days ahead (Business Suite's limit): run it again after ${new Date(when - META_MAX_MS).toISOString().slice(0, 16)}Z`);
  }
  return when;
}

// Channels whose reels go without Facebook's label (user, 2026-12-28).
const NO_FB_LABEL = new Set(['healing']);

// The reel first, then its real AI label on Facebook. The reel is scheduled by then, so a label that does
// not turn on never fails the item (a retry must not post twice): the log and the popup say so, and the popup
// has a button that tries the label again.
async function metaFlow(stored, pg) {
  const result = await metaPost(stored, pg);
  if (result.status === 'dry-run' || !stored.targets.includes('facebook') || NO_FB_LABEL.has(stored.channel)) return result;
  const note = await label(stored, pg);
  return { ...result, log: [result.log, note].filter(Boolean).join(' · ') };
}

// Runs the label step and keeps what is still without one in storage, for the popup.
async function label(item, pg) {
  const { id, title, caption, account, schedule_at, tries = 0 } = item;
  let note, why = '', saved = false;
  const out = {};
  try { note = `Facebook AI label ${await labelFacebook(item, pg, out)}`; } catch (e) {
    why = e.message;
    note = `⚠ Facebook AI label ${e.saved ? 'saved but not checked' : 'NOT set'}: ${why}`;
    saved = !!e.saved;
    if (e instanceof Blocked) await holdLane('meta', PAUSE_MS);
  }
  // Every Facebook tab of the owner would go on as the Page: said in the log, and in the popup until it is put right.
  if (out.stuck) note += ` · ⚠ Facebook still acts as "${account}"`;
  if (out.stuck || out.back) await chrome.storage.local.set({ fbActing: out.stuck ? account : '' });
  const { unlabelled = [] } = await chrome.storage.local.get('unlabelled');
  const rest = unlabelled.filter((u) => u.id !== id);
  await chrome.storage.local.set({ unlabelled: why ? [...rest, { id, title, caption, account, schedule_at, why, saved, tries, code: CODE, tried: Date.now() }] : rest });
  await progress(id, note);
  return note;
}

// Only the label, in a window of its own, never beside a Meta post. The popup shows the row as running meanwhile.
async function labelAgain(item) {
  if (laneBusy.meta) throw new Error('a Meta post is running: try again when it is done');
  laneBusy.meta = 1;
  running.add(item.id);
  let tabId;
  try {
    await chrome.storage.session.set({ labelling: item.id });
    await progress(item.id, 'Opening Facebook for the AI label…');
    const win = await chrome.windows.create({ url: FB, focused: false, type: 'normal', left: 40, top: 40, width: 1280, height: 900 });
    tabId = win.tabs[0].id;
    const pg = page(tabId, 'facebook', FB_ADAPTER);
    return await label(item, { ...pg, other: () => pg });
  } finally {
    laneBusy.meta -= 1;
    running.delete(item.id);
    await chrome.storage.session.set({ labelling: '' });
    if (tabId) chrome.tabs.remove(liveTab(tabId)).catch(() => {});
  }
}

// The popup's "Set AI label": the row waits its turn. A press beside a Meta post used to end at once, with the reason
// only in the button's tooltip (2027-01-02: "no sign of anything").
async function askLabel({ id }) {
  const { unlabelled = [] } = await chrome.storage.local.get('unlabelled');
  await chrome.storage.local.set({ unlabelled: unlabelled.map((u) => (u.id === id ? { ...u, asked: u.asked || Date.now() } : u)) });
  await labelLeftovers();
}

// A label that failed is tried again by itself, up to 3 times and 10 min apart, while nothing is being posted
// (2026-12-28: four stayed in the popup after the cause was fixed), also when the reel is out. A new version starts
// over: it may have the fix. One asked for in the popup goes first, and only waits for Meta posts.
const LABEL_TRIES = 3;
async function labelLeftovers() {
  if (laneBusy.meta) return;
  await chrome.storage.session.set({ labelling: '' }); // left by a worker Chrome stopped midway: a run holds the lane
  if (laneBusy.meta) return;
  const { unlabelled = [] } = await chrome.storage.local.get('unlabelled');
  const tries = (u) => (u.code === CODE ? u.tries || 0 : 0);
  const quiet = !running.size && !starting.size && !Object.values(laneBusy).some(Boolean)
    && (laneNext.meta || 0) - Date.now() <= 15 * 60000; // longer: Facebook blocked us, a pause, not the gap
  const due = unlabelled.filter((u) => u.asked).sort((a, b) => a.asked - b.asked)[0] || (quiet && unlabelled
    .filter((u) => tries(u) < LABEL_TRIES && (u.code !== CODE || Date.now() - (u.tried || 0) > 10 * 60000))
    .sort((a, b) => (Date.parse(a.schedule_at) || 0) - (Date.parse(b.schedule_at) || 0))[0]);
  if (!due || laneBusy.meta) return;
  // Counted before it runs: a worker Chrome stops midway must not try for ever.
  const next = { ...due, asked: 0, tries: tries(due) + 1, code: CODE, tried: Date.now() };
  await chrome.storage.local.set({ unlabelled: unlabelled.map((u) => (u.id === due.id ? next : u)) });
  await labelAgain(next);
}

const FB = 'https://www.facebook.com/';
const LOST = /no answer from the page|frame with id|was removed|cannot access contents|context invalidated|no tab with id/i;
const NO_EDITOR = /no AI label in the editor/;
const FB_ADAPTER = { host: 'www.facebook.com', files: ['adapters/lib.js', 'adapters/facebook.js'] };
const PLANNER = `${FB}professional_dashboard/content_calendar/`;
// Weeks from this one to the week of `at`. The Planner's weeks start on Sunday (seen 2026-12-28).
function weeksAhead(at, now = Date.now()) {
  const sunday = (ms) => { const d = new Date(ms); return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate() - d.getDay()); };
  return Math.round((sunday(at) - sunday(now)) / (7 * 86400000));
}

// The weeks to look in for a reel, its own first. One that is out may have gone out later than planned, never ahead of now.
function weeksOf(at, now = Date.now()) {
  const own = weeksAhead(at || now, now);
  return [...new Set((at || now) < now ? [own, 0, own + 1, own - 1].filter((w) => w <= 0) : [own, own + 1, own - 1])];
}

// Acts as the Page for the label (that switch is login-wide, like YouTube's), then back as it was.
async function labelFacebook(stored, pg, out = {}) {
  // Optional permission: a new required host would switch the extension off until accepted.
  if (!await chrome.permissions.contains({ origins: [`${FB}*`] })) throw new Error('allow facebook.com in the popup first');
  const say = (line) => progress(stored.id, line);
  const caption = titled(stored.title, stored.caption);
  const fb = pg.other('facebook', FB_ADAPTER);
  await say('Opening Facebook for the AI label…');
  await fb.go(FB);
  const before = await fb.step('accounts');
  const same = (a, b) => fold(a) === fold(b);
  if (!before.names.some((n) => same(n, stored.account))) throw new Error(`this Facebook login has no Page "${stored.account}"`);
  const other = !same(before.current, stored.account);
  const actAs = async (name) => {
    await fb.step('switchTo', name);
    await new Promise((r) => setTimeout(r, 8000));
    await fb.go(FB);
    const { current } = await fb.step('accounts');
    if (!same(current, name)) throw new Error(`could not switch to "${name}" (still "${current}")`);
  };
  try {
    if (other) await actAs(stored.account);
    const openPost = async () => {
      for (const w of weeksOf(Date.parse(stored.schedule_at))) {
        await say(`Looking for the reel in the Facebook Planner (week ${w})…`);
        await fb.go(`${PLANNER}?time_offset=${w}`);
        if (!await fb.step('openEdit', caption, stored.account, stored.schedule_at || new Date().toISOString())) continue;
        await new Promise((r) => setTimeout(r, 6000));
        await fb.inject();
        return;
      }
      throw new Error('the reel is not in the Facebook Planner');
    };
    // Edit often loads the editor as a new page after a while (2026-12-28), which ends the step: it runs again
    // there. It is safe to repeat: a label that is on is only read.
    const setLabel = async () => {
      for (let i = 1; ; i++) {
        try { return await fb.step('label', caption); } catch (e) {
          if (!LOST.test(e.message)) throw e;
          touched = true; // it may also have been Save that loaded the page
          if (i >= 3) throw e;
          await fb.inject();
        }
      }
    };
    // Only the saved post counts: after Save it is opened again and the switch read.
    let saved = false, touched = false, why;
    for (let look = 1; look <= 4; look++) {
      if (saved) await say('Checking that the label was saved…');
      let got;
      try {
        await openPost();
        got = await setLabel();
      } catch (e) {
        why = Object.assign(e, { saved });
        if (NO_EDITOR.test(e.message) || LOST.test(e.message)) continue;
        throw why;
      }
      if (got === 'already on') return touched ? 'on, read back from the saved post' : 'was on already';
      if (saved) throw new Error('it did not stay on after Save');
      saved = touched = true;
    }
    throw why;
  } finally {
    if (other) {
      try {
        await fb.go(FB);
        await actAs(before.current);
        out.back = true;
      } catch (e) { out.stuck = e.message; }
    }
  }
}

async function metaPost(stored, pg) {
  // Steps see the titled captions; `stored` (persisted) keeps them apart so an edit or retry never doubles the title.
  const item = { ...stored, caption: titled(stored.title, stored.caption), caption_ig: titled(stored.title, stored.caption_ig) };
  const say = (line) => progress(item.id, line);
  const a = item.asset;
  if (!a?.asset_id || !a?.business_id) throw new Error('item has no Business Suite asset (postq add --asset BUSINESS_ID:ASSET_ID)');
  const q = `asset_id=${a.asset_id}&business_id=${a.business_id}`;
  const when = item.schedule_at ? Date.parse(item.schedule_at) : null;
  const list = `${BS}/posts/${when ? 'scheduled' : 'published'}_posts?${q}`;
  if (!item.video_id) metaWhen(when); // a slot too far ahead stops here, before any upload
  // Rows match on the first 40 caption chars, often just the shared title: an Instagram reel of the same
  // video posted earlier is not this Facebook-only item's post (2026-11-23: it stopped the Facebook one).
  const mine = (r) => r.match && (!r.platform || item.targets.includes(r.platform));

  // Never a second post: a submitted item, or one whose caption is already in the list, is only checked;
  // a reel already at this slot for a target (one saved without its caption looks like nobody's) stops it.
  if (!item.dry_run) {
    await say('Opening Business Suite…');
    // The other list too: a reel scheduled earlier (or already gone out) is this item, at whatever time.
    const other = `${BS}/posts/${when ? 'published' : 'scheduled'}_posts?${q}`;
    await pg.go(other, `${BS}/posts/`);
    // Business Suite loads the rows further down only in a window it can draw: behind another one the scan ended
    // at the first rows, and posts that were there read as missing (2027-01-01).
    await pg.visible(item.slot);
    const elsewhere = (await pg.step('findScheduled', [item.caption, item.caption_ig])).filter(mine);
    if (elsewhere.length) {
      await say(`Already ${when ? 'posted' : 'scheduled'} (${elsewhere.length} row(s)) · checking it`);
      return checkMetaList(item, pg, other, null, 'resumed', elsewhere);
    }
    await pg.go(list, `${BS}/posts/`);
    await pg.visible(item.slot);
    const rows = await pg.step('findScheduled', [item.caption, item.caption_ig]);
    const found = rows.filter(mine);
    if (item.video_id || found.length) {
      await say(`Already ${when ? 'scheduled' : 'posted'} (${found.length} row(s)) · checking it`);
      return checkMetaList(item, pg, list, when, 'resumed', found);
    }
    const slot = when && listTime(when, item.tz);
    const taken = rows.filter((r) => slot && r.date === slot && item.targets.includes(r.platform));
    if (taken.length) {
      const what = taken.map((r) => `${r.platform} "${r.blank ? '(no caption)' : r.title.slice(0, 40)}"`).join(', ');
      throw new Error(`${slot} already has ${what} in ${list}: not posting a second reel (fix or remove it there, or move this item)`);
    }
  }
  await say('Opening the Reel composer…');
  let up;
  // Loads the composer, uploads the video and sets the cover. False: this composer has no place for a cover.
  const compose = async (load) => {
    for (let n = 1; ; n++) {
      if (item.cover) await pg.visible();
      await pg.go(`${BS}/reels_composer/?${q}`, `${BS}/reels_composer/`);
      await pg.main(hookFileInputs);
      await pg.step('ready');
      // Covered while it loaded: load it again now that the window has moved.
      if (!item.cover || n === 3 || await pg.visible()) break;
    }
    const who = await pg.step('whoami');
    if (who.id !== a.asset_id || !accountMatches(item.account, who)) {
      throw new Error(`composer is on "${who.name}" (${who.id}), item wants "${item.account}" (${a.asset_id})`);
    }
    const targets = await pg.step('setTargets', item.targets);
    await say(`${who.name}${who.ig ? ` + ${who.ig}` : ''} ✓ · ${targets.join('+')} · moving video into the tab…`);
    await pg.send('video', item.video, (p) => say(`Moving video into the tab ${p}%`));
    await pg.step('setVideo', item.video.name, mimeOf(item.video.file));
    const end = Date.now() + UPLOAD_TIMEOUT_MS;
    up = await pg.step('progress', item.video.name);
    let lastPct = -1, lastMove = Date.now(), retries = 0;
    for (; up.uploading; up = await pg.step('progress', item.video.name)) {
      if (up.pct !== lastPct) { lastPct = up.pct; lastMove = Date.now(); }
      // Still 0% after 90 s: the composer never took the file (it still shows the "Upload video" prompt). Send it again.
      if (up.pct === 0 && retries < 2 && Date.now() - lastMove > 90000) {
        retries++;
        await say(`No upload progress after 90 s, sending the video again (${retries}/2)…`);
        try {
          await pg.send('video', item.video, (p) => say(`Moving video into the tab ${p}%`));
          await pg.step('setVideo', item.video.name, mimeOf(item.video.file));
        } catch (e) { await say(`retry failed: ${e.message}`); }
        lastMove = Date.now();
      }
      if (Date.now() - lastMove > 5 * 60000) throw new Error(`upload stalled at ${up.pct}% for 5 min (progress bar: ${up.hasBar}; page: "${up.snap}")`);
      if (Date.now() > end) throw new Error(`upload did not finish within 60 min (${up.pct}%)`);
      await say(`Uploading ${up.pct}%`);
      await new Promise((r) => setTimeout(r, 2000));
    }
    if (up.failed) throw new Error(up.failed);
    // Thumbnail first: switching the thumbnail tab re-renders "Reel details" and drops typed captions.
    if (item.cover) {
      // Never without it: a skipped cover went out as the film's first frame, a black square, and the log
      // still said "thumbnail ✓" (2026-12-24). Retried, then the item stops here with nothing posted.
      for (let n = 1; ; n++) {
        await pg.visible();
        await say('Moving thumbnail into the tab…');
        await pg.send('cover', item.cover, (p) => say(`Moving thumbnail into the tab ${p}%`));
        try {
          await pg.step('setCover', item.cover.name, mimeOf(item.cover.file));
          break;
        } catch (e) {
          // Business Suite can leave its Thumbnail section out for good (2026-12-28, most likely another window
          // covered this one during the upload): the same page never takes the cover, one loaded again can.
          if (/no thumbnail button/.test(e.message) && load < 3) {
            await say(`No thumbnail section in the composer: opening it again (${load}/2)…`);
            return false;
          }
          if (n === 3) throw new Error(`cover not set after 3 tries, nothing posted: ${e.message}`);
          await say(`Thumbnail try ${n} failed: ${e.message}`.slice(0, 300));
          await new Promise((r) => setTimeout(r, 5000));
        }
      }
    }
    return true;
  };
  for (let load = 1; !await compose(load); load++);
  // Only typed, never searched for: the lists match on how a caption starts.
  const labelled = { ...item, caption: aiCaption(item.caption), caption_ig: aiCaption(item.caption_ig) };
  const captions = await pg.step('fill', labelled);
  await pg.step('checkCaptions', labelled);
  await pg.step('toShare');
  const at = metaWhen(when);
  const sch = await pg.step('schedule', at, item.tz);
  const { story } = await pg.step('extras', a.story);
  const note = [
    sch.mode === 'scheduled' ? sch.rows.map((r) => `${r.platform} ${r.date} ${r.time}`).join(', ') + ` (${sch.zone})` : 'share now',
    captions, 'AI line in caption', item.cover ? 'cover uploaded' : 'no cover', up.check, story ? 'Facebook story share on' : a.story === false ? 'Facebook story share off' : null,
  ].filter(Boolean).join(' · ');
  await say(note);
  if (item.dry_run) return { status: 'dry-run', url: `${BS}/reels_composer/?${q}`, log: `${note} · form filled, not submitted (tab left open)` };
  // Marked on the server before the press: whatever happens next (no confirmation, the extension dies),
  // a retry finds video_id and only checks the list.
  stored.video_id = item.video_id = 'meta-submitted';
  const mark = await api(`/${item.id}/mark`, { video_id: stored.video_id });
  if (!mark.ok) throw new Error(`could not mark the item submitted (HTTP ${mark.status}): not pressing ${when ? 'Schedule' : 'Share'}`);
  const sent = await pg.step('submit', !!at);
  await say(`${sent.confirm} · checking the ${when ? 'Scheduled' : 'Published'} list`);
  await pg.go(list, `${BS}/posts/`);
  return checkMetaList(item, pg, list, at, note);
}

// Only the saved post counts: each target has a row with the caption, the time and a thumbnail.
// `when` = the time typed into the composer. A row at another time is still this item's post: it is
// done (never a second reel) and the log says the time differs, so the item leaves the queue.
async function checkMetaList(item, pg, list, when, note, rows) {
  let found = rows;
  // Few, slow reloads: a resumed check whose rows are missing will not find them by reloading
  // (2026-11-05: 10 reloads 6 s apart per captionless reel helped get Business Suite blocked).
  const tries = note === 'resumed' ? 2 : 4;
  const thumbless = () => found && item.targets.some((t) => found.find((r) => r.platform === t && !r.thumb));
  for (let i = 0; i < tries && (!found || found.length < item.targets.length || thumbless()); i++) {
    if (i) {
      await new Promise((r) => setTimeout(r, 20000));
      await pg.go(list, `${BS}/posts/`);
    }
    // Submitted by now, so a window that stays covered is no failure of its own: look anyway.
    await pg.visible(item.slot).catch((e) => log('list check', item.id, e.message));
    found = (await pg.step('findScheduled', [item.caption, item.caption_ig]))
      .filter((r) => r.match && (!r.platform || item.targets.includes(r.platform)));
  }
  const checks = [];
  for (const t of item.targets) {
    const row = found.find((r) => r.platform === t);
    if (!row) throw new Error(`no ${t} row with this caption in ${list}${item.video_id ? ' (item is marked submitted, so it is never posted again; if nothing went out, clear its video_id)' : ''}`);
    if (!row.thumb) throw new Error(`${t} row has no thumbnail`);
    const off = when && row.date !== listTime(when, item.tz) ? ` ⚠ slot was ${listTime(when, item.tz)}` : '';
    checks.push(`${t} ${row.date || 'posted'}${off} ✓ thumbnail ✓`);
  }
  return { status: /published_posts/.test(list) ? 'posted' : 'scheduled', url: list, log: [note, ...checks].join(' · ') };
}

const TT_CONTENT = 'https://www.tiktok.com/tiktokstudio/content';

// TikTok Studio upload (one account per browser login, no switch here: the wrong @handle stops it).
// Like Meta: the content list is checked first, the item is marked before the press, and only a
// row with this caption at this time counts as done.
async function tiktokFlow(stored, pg) {
  // `plain`: the same video may have gone out from an item without a title (2026-12-26: queued by hand,
  // then queued again by the dashboard sync with one), so the list is searched for both captions.
  const item = { ...stored, caption: titled(stored.title, stored.caption), plain: stored.caption };
  const say = (line) => progress(item.id, line);
  const when = item.schedule_at ? Date.parse(item.schedule_at) : null;
  await say('Opening TikTok Studio…');
  await pg.inject();
  await pg.step('ready');
  const who = await pg.step('whoami');
  if (!accountMatches(item.account, who)) {
    throw new Error(`TikTok is logged in as @${who.id}, item wants @${item.account.replace(/^@/, '')}: switch account on tiktok.com, then approve again`);
  }
  if (!item.dry_run) {
    await say(`@${who.id} ✓ · checking the post list…`);
    await pg.go(TT_CONTENT);
    const rows = await pg.step('findScheduled', item.caption, item.plain);
    if (item.video_id || rows.some((r) => r.match)) {
      await say('Already on TikTok · checking it');
      return checkTiktokList(item, pg, when, 'resumed', rows);
    }
    const taken = when && rows.find((r) => r.at === when);
    if (taken) throw new Error(`${taken.line} already has "${taken.caption.slice(0, 40)}" (video ${taken.id}): not posting a second video at this slot`);
  }
  // The cover editor never shows its upload box in a covered window (2026-12-24).
  if (item.cover) await pg.visible();
  await pg.go(ADAPTERS.tiktok.url);
  await pg.step('ready');
  await say(`@${who.id} ✓ · moving video into the tab…`);
  await pg.send('video', item.video, (p) => say(`Moving video into the tab ${p}%`));
  await pg.step('setVideo', item.video.name, mimeOf(item.video.file));
  const end = Date.now() + UPLOAD_TIMEOUT_MS;
  let up = await pg.step('progress');
  for (; up.uploading; up = await pg.step('progress')) {
    if (up.failed) break;
    if (Date.now() > end) throw new Error(`upload did not finish within 60 min (${up.label})`);
    await say(up.label || 'Uploading…');
    await new Promise((r) => setTimeout(r, 3000));
  }
  if (up.failed) throw new Error(`TikTok upload failed: ${up.failed}`);
  const chars = await pg.step('fill', item);
  if (item.cover) {
    await pg.send('cover', item.cover, (p) => say(`Moving cover into the tab ${p}%`));
    await pg.visible();
    await pg.step('setCover', item.cover.name, mimeOf(item.cover.file));
  }
  const ai = await pg.step('aiLabel');
  const brand = item.own_brand ? await pg.step('ownBrand') : null;
  const sch = when ? await pg.step('schedule', when) : null;
  const note = [sch ? `scheduled ${sch.date} ${sch.time} ${sch.zone}` : 'post now', `caption ${chars}`, ai, brand,
    item.cover ? 'cover uploaded' : 'no cover'].filter(Boolean).join(' · ');
  await say(note);
  if (item.dry_run) return { status: 'dry-run', url: ADAPTERS.tiktok.url, log: `${note} · form filled, not submitted (tab left open)` };
  // Marked before the press: a retry finds video_id and only checks the list, never posts twice.
  stored.video_id = item.video_id = 'tiktok-submitted';
  const mark = await api(`/${item.id}/mark`, { video_id: stored.video_id });
  if (!mark.ok) throw new Error(`could not mark the item submitted (HTTP ${mark.status}): not pressing ${when ? 'Schedule' : 'Post'}`);
  const sent = await pg.step('submit');
  await say(`${sent.confirm} · checking the post list`);
  return checkTiktokList(item, pg, when, note);
}

// Only the saved post counts: a row with this caption (and, scheduled, at this time).
async function checkTiktokList(item, pg, when, note, rows) {
  let row = rows?.find((r) => r.match);
  for (let i = 0; i < 10 && !row; i++) {
    if (i) await new Promise((r) => setTimeout(r, 6000));
    await pg.go(TT_CONTENT);
    row = (await pg.step('findScheduled', item.caption, item.plain)).find((r) => r.match);
  }
  if (!row) throw new Error(`no post with this caption in ${TT_CONTENT}${item.video_id ? ' (item is marked submitted, so it is never posted again; if nothing went out, clear its video_id)' : ''}`);
  if (when && row.at !== when) throw new Error(`video ${row.id} is "${row.line || 'not scheduled'}", wanted ${new Date(when).toISOString()}`);
  const url = `https://www.tiktok.com/@${item.account.replace(/^@/, '')}/video/${row.id}`;
  return { status: when ? 'scheduled' : 'posted', url, video_id: row.id,
    log: [note, `on TikTok as ${row.id}: ${row.line || 'posted'}`, row.thumb ? 'cover ✓' : 'no cover shown'].join(' · ') };
}

// Duplicate cleaner: a window on `account`'s Content > Shorts list, closed again when `fn` is done.
async function onChannelShorts(account, fn) {
  const adapter = ADAPTERS.youtube;
  // Studio's dashboard, not the upload page: no upload dialog to wait for.
  const STUDIO = 'https://studio.youtube.com/';
  const win = await chrome.windows.create({ url: STUDIO, focused: false, type: 'normal', left: 600, top: 40, width: 1280, height: 900 });
  const tabId = win.tabs[0].id;
  try {
    const pg = page(tabId, 'youtube', adapter);
    await pg.inject();
    await pg.step('studio');
    let who = await pg.step('whoami');
    if (!accountMatches(account, who)) {
      await pg.step('switchChannel', account);
      await pg.reopen(STUDIO);
      await pg.step('studio');
      who = await pg.step('whoami');
      if (!accountMatches(account, who)) throw new Error(`Studio is on "${who.name}", wanted "${account}"`);
    }
    await pg.go(`https://studio.youtube.com/channel/${who.id}/videos/short`);
    return await fn(pg);
  } finally {
    chrome.tabs.remove(liveTab(tabId)).catch(() => {});
  }
}

// Same-title groups on the channel: keep the copy the queue tracks, else the most public one; every
// other copy, and every lone draft, is offered for deletion (one click each in the panel).
const RANK = (vis) => [/public/i, /schedul/i, /unlisted/i, /private/i, /draft/i].findIndex((r) => r.test(vis)) + 1 || 9;
// Scan state lives in storage, not in the popup: opening the scan window closes the popup, and the
// user reopens it later to find the list (and each delete's outcome) still there.
// One writer at a time: Delete all fires many updates at once, a plain read-modify-write loses some.
let dupWrites = Promise.resolve();
function dupState(account, patch) {
  const run = dupWrites.then(async () => {
    const { dups = {} } = await chrome.storage.session.get('dups');
    dups[account] = typeof patch === 'function' ? patch(dups[account] || {}) : { ...(dups[account] || {}), ...patch };
    await chrome.storage.session.set({ dups });
  });
  dupWrites = run.catch(() => {});
  return run;
}

async function dupScan(account) {
  await dupState(account, { state: 'scanning', error: null, rows: [], at: Date.now() });
  try {
    const tracked = await (await fetch(`${QUEUE}/api/tracked`)).json();
    const rows = await onChannelShorts(account, (pg) => pg.step('uploads'));
    const groups = new Map();
    for (const r of rows) groups.set(fold(r.title), [...(groups.get(fold(r.title)) || []), r]);
    const out = [];
    for (const g of groups.values()) {
      if (g.length === 1) {
        if (/draft/i.test(g[0].vis) && !tracked[g[0].id]) out.push({ ...g[0], why: 'Draft, no published copy with this title' });
        continue;
      }
      // Only drafts, none tracked: leftovers of interrupted uploads, all of them go.
      const keep = g.find((r) => tracked[r.id]) || (g.every((r) => /draft/i.test(r.vis)) ? null
        : [...g].sort((a, b) => RANK(a.vis) - RANK(b.vis))[0]);
      if (!keep) { for (const r of g) out.push({ ...r, why: 'Draft, only drafts carry this title' }); continue; }
      for (const r of g) if (r !== keep && !tracked[r.id]) out.push({ ...r, why: `Extra copy · ${keep.id} (${keep.vis}) stays` });
    }
    await dupState(account, { state: 'done', total: rows.length, rows: out });
    return { total: rows.length, rows: out };
  } catch (e) {
    await dupState(account, { state: 'error', error: e.message });
    throw e;
  }
}

const rowState = (account, id, patch) => dupState(account, (d) => ({ ...d, rows: (d.rows || []).map((r) => (r.id === id ? { ...r, ...patch } : r)) }));

// Deletes collect per channel; one Studio window takes every id clicked so far (Delete all is one
// window, one channel read), checking each against that read, which it updates as rows go.
const delWant = new Map(); // account -> Map(id -> title)
async function dupDelete(account, id, title) {
  if (!delWant.has(account)) delWant.set(account, new Map());
  delWant.get(account).set(id, title);
  await rowState(account, id, { del: 'queued', delError: null });
  return ytQueued(() => dupDrain(account))();
}

async function dupDrain(account) {
  const want = delWant.get(account);
  delWant.delete(account);
  if (!want?.size) return;
  const fail = (id, e) => rowState(account, id, { del: 'error', delError: e.message || String(e) });
  let tracked;
  try { tracked = await (await fetch(`${QUEUE}/api/tracked`)).json(); } catch (e) {
    for (const id of want.keys()) await fail(id, e);
    return;
  }
  try {
    await onChannelShorts(account, async (pg) => {
      let rows = await pg.step('uploads');
      const shorts = `https://studio.youtube.com/channel/${(await pg.step('whoami')).id}/videos/short`;
      for (const [id, title] of want) {
        try {
          await rowState(account, id, { del: 'deleting' });
          if (tracked[id]) throw new Error(`${id} is the copy the queue tracks (${tracked[id].item}): not deleted`);
          const me = rows.find((r) => r.id === id);
          if (!me) throw new Error(`${id} is not on the channel any more`);
          // Never the last copy of a title unless it is a draft.
          if (!/draft/i.test(me.vis) && !rows.some((r) => r.id !== id && fold(r.title) === fold(me.title))) {
            throw new Error(`${id} is the only copy of "${me.title}": not deleted`);
          }
          await pg.go(shorts);
          await pg.step('deleteForever', id, title);
          rows = rows.filter((r) => r.id !== id);
          await rowState(account, id, { del: 'deleted' });
        } catch (e) { await fail(id, e); }
      }
    });
  } catch (e) {
    for (const [id] of want) {
      const { dups = {} } = await chrome.storage.session.get('dups');
      const row = dups[account]?.rows?.find((r) => r.id === id);
      if (!row || row.del === 'queued' || row.del === 'deleting') await fail(id, e);
    }
  }
}

// Deletes wait their turn: one Studio window at a time, so clicking several rows quickly is fine.
let ytChain = Promise.resolve();
const ytQueued = (fn) => () => {
  const run = ytChain.then(ytIdle(fn));
  ytChain = run.catch(() => {});
  return run;
};

// A channel switch is login-wide: never while a YouTube post runs in another window.
const ytIdle = (fn) => async () => {
  if (laneBusy.youtube) throw new Error('a YouTube post is running: try again when it is done');
  laneBusy.youtube = LANES.youtube; // holds the auto queue off YouTube while this runs
  try { return await fn(); } finally { laneBusy.youtube = 0; }
};

// Posting runs here, not in the popup: the popup closes on blur, an upload must not.
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.type === 'sleep') { setTimeout(() => reply(true), Math.min(msg.ms, 20000)); return true; } // a hidden page's wait (lib.js)
  const run = {
    dupScan: ytQueued(() => dupScan(msg.account)),
    dupDelete: () => dupDelete(msg.account, msg.id, msg.title),
    approve: () => approve(msg.item, msg.edits || {}, true),
    discard: () => api(`/${msg.item.id}`, { status: 'discarded' }).then(refreshBadge),
    kick: () => refreshBadge(),
    label: () => askLabel(msg.item),
  }[msg.type];
  if (!run || sender.tab) return false;
  run().then((data) => reply({ data }), (e) => reply({ error: e.message }));
  return true;
});

chrome.alarms.create('badge', { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(refreshBadge);
chrome.runtime.onStartup.addListener(refreshBadge);
chrome.runtime.onInstalled.addListener(refreshBadge);
