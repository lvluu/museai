// X composer (x.com/compose/post) and its scheduled-posts list (x.com/compose/post/unsent/scheduled).
// Every selector lives in SEL: when X changes, fix it here. Run a --dry-run item after a fix.
// X has no custom thumbnail for a video uploaded on the web (checked 2026-11): the post shows the
// video's own first frame, so item.cover is not used here.
// Two layouts are live (2026-12-25, the same account got both within minutes): the old one with data-testid
// names and a Draft.js editor, and a new one with neither: a <textarea>, aria-labels, a calendar popover.
globalThis.postqAdapters.x ??= (() => {
  const { sleep, visible, $, waitFor, setValue, takeFile, attach } = globalThis.postqLib;

  const SEL = {
    composer: ['[role=dialog] [data-testid=tweetTextarea_0]', '[data-testid=tweetTextarea_0]', '[role=dialog] textarea'],
    blocks: '[data-block=true]', // one per line of the Draft.js editor
    fileInput: ['[role=dialog] input[data-testid=fileInput]', 'input[data-testid=fileInput]', '[role=dialog] input[type=file]'],
    attachments: ['[role=dialog] [data-testid=attachments]', '[data-testid=attachments]', '[role=dialog] button[aria-label^="Edit "]'],
    uploadStatus: '[role=status]', // inside attachments: "t.mp4: Uploading (0%)"
    // New layout only.
    uploadBar: '[role=dialog] progress', // aria-label "t.mp4: Uploading", gone when the video is ready
    retry: '[role=dialog] button[aria-label^="Retry "]', // always there, visibility: hidden unless the upload failed
    timeInput: ['[role=dialog] input[type=time]'], // the schedule popover, 24-hour value
    nextMonth: 'button[aria-label="Next month"]',
    aiItem: '[role=menuitemcheckbox]', // of the Content Disclosures menu
    aiOn: ['[role=dialog] button[aria-label="Remove Made with AI"]'],
    // Both layouts.
    scheduleIcon: ['[role=dialog] [data-testid=scheduleOption]', '[data-testid=scheduleOption]', '[role=dialog] button[aria-label="Schedule post"]'],
    scheduleConfirm: ['[data-testid=scheduledConfirmationPrimaryAction]'],
    disclosure: ['[role=dialog] [data-testid=contentDisclosureButton]', '[data-testid=contentDisclosureButton]',
      '[role=dialog] button[aria-label="Content Disclosures"]'],
    switches: 'input[role=switch]', // of the "Content disclosure" dialog, no ids or labels: named by their row's text
    postButton: ['[role=dialog] [data-testid=tweetButton]', '[data-testid=tweetButton]'],
    profileLink: ['[data-testid=AppTabBar_Profile_Link]', 'nav a[aria-label=Profile]'],
    switcher: ['[data-testid=SideNav_AccountSwitcher_Button]'],
    toast: ['[data-testid=toast]', '[role=alert]'],
    scheduledTab: '[role=tab]', // the one reading "Scheduled"
    unsent: '[data-testid=unsentTweet]', // one scheduled post: "Will send on …" + tweetText
    unsentText: '[data-testid=tweetText]',
  };

  const text = (el) => (el?.innerText || el?.textContent || '').trim();
  // Text compares without case, accents, emoji, punctuation or line breaks (X collapses blank lines).
  const fold = (s) => (s || '').replace(/đ/g, 'd').replace(/Đ/g, 'D').normalize('NFD').replace(/[̀-ͯ]/g, '')
    .toLowerCase().replace(/[^\p{L}\p{N}#@]+/gu, ' ').trim();
  const isNew = (box) => box.tagName === 'TEXTAREA';
  const editorText = (box) => isNew(box) ? box.value : [...box.querySelectorAll(SEL.blocks)].map((b) => text(b)).join('\n');

  // "Will send on Wed, Nov 25, 2026 at 7:00 AM" (browser's own zone) -> epoch ms, NaN when unreadable.
  const sendTime = (s) => Date.parse((s.match(/send on \w+, (.+? \d{4}) at (\d{1,2}:\d{2}\s*[AP]M)/i) || []).slice(1).join(' '));
  const shown = (ms) => new Date(ms).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' });

  // The schedule dialog: native <select>s labelled Month, Day, Year, Hour, Minute, AM/PM.
  function selects() {
    const dlg = $(SEL.scheduleConfirm)?.closest('[role=dialog]');
    if (!dlg) return null;
    const label = (s) => text(document.getElementById(s.getAttribute('aria-labelledby')));
    return { dlg, ...Object.fromEntries([...dlg.querySelectorAll('select')].map((s) => [label(s), s])) };
  }
  function pick(sel, value) {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(sel, String(value));
    sel.dispatchEvent(new Event('change', { bubbles: true }));
    if (sel.value !== String(value)) throw new Error(`schedule ${sel.id}: no option ${value}`);
  }

  // The composer's "Post" / "Schedule" button (the new layout names it by its text only).
  const postButton = () => $(SEL.postButton)
    || [...document.querySelectorAll('[role=dialog] button')].filter((b) => visible(b) && /^(post|schedule)$/i.test(text(b))).at(-1) || null;

  // New layout: calendar + time popover. Days are named "Thursday, December 31, 2026".
  async function pickDate(when) {
    const pop = (await waitFor(SEL.timeInput, { timeout: 15000, what: 'schedule popover' })).closest('[role=dialog]');
    const name = when.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });
    const off = (b) => b.disabled || b.getAttribute('aria-disabled') === 'true';
    const day = () => [...pop.querySelectorAll('button')].find((b) => b.getAttribute('aria-label') === name && !off(b));
    for (let i = 0; i < 18 && !day(); i++) {
      pop.querySelector(SEL.nextMonth).click();
      await sleep(400);
    }
    if (!day()) throw new Error(`${name} is not open in X's calendar`);
    day().click();
    await sleep(400);
    setValue($(SEL.timeInput), `${String(when.getHours()).padStart(2, '0')}:${String(when.getMinutes()).padStart(2, '0')}`);
    await sleep(500);
    [...pop.querySelectorAll('button')].find((b) => /^schedule$/i.test(text(b))).click();
  }

  // New layout, no names on the rows: a row is the largest box around one "Will send on …" line.
  function newRows(dlg) {
    const lines = (e) => (text(e).match(/will send on/gi) || []).length;
    return [...dlg.querySelectorAll('*')].filter((e) => !e.children.length && lines(e) === 1).map((leaf) => {
      let row = leaf;
      while (row !== dlg && row.parentElement !== dlg && lines(row.parentElement) === 1) row = row.parentElement;
      return { at: sendTime(text(leaf)), line: text(leaf), body: text(row).replace(text(leaf), '') };
    });
  }

  // Rows of the Scheduled tab, scrolled to the end (the list renders lazily).
  async function scheduledRows() {
    const tab = await (async () => {
      for (const end = Date.now() + 30000; Date.now() < end; await sleep(300)) {
        const t = [...document.querySelectorAll(SEL.scheduledTab)].find((e) => /^scheduled$/i.test(text(e)));
        if (t) return t;
      }
      throw new Error('no Scheduled tab in Unsent posts (logged out?)');
    })();
    if (tab.getAttribute('aria-selected') !== 'true') tab.click();
    // An empty list has no rows at all: give it a moment, then take what is there.
    for (const end = Date.now() + 8000; !document.querySelector(SEL.unsent) && Date.now() < end;) await sleep(300);
    const rows = new Map();
    const dlg = tab.closest('[role=dialog]');
    if (dlg && !document.querySelector(SEL.unsent)) for (const r of newRows(dlg)) rows.set(`${r.line}|${r.body}`, r);
    const scroller = tab.closest('[role=dialog]')?.querySelector('[data-viewportview=true]') || document.scrollingElement;
    for (let i = 0, last = -1; i < 40 && rows.size !== last; i++) {
      last = rows.size;
      for (const r of document.querySelectorAll(SEL.unsent)) {
        const body = text(r.querySelector(SEL.unsentText));
        rows.set(`${text(r).split('\n')[0]}|${body}`, { at: sendTime(text(r)), line: text(r).split('\n')[0], body });
      }
      scroller.scrollTop += 2000;
      await sleep(600);
    }
    return [...rows.values()];
  }

  return {
    async ready() {
      await waitFor(SEL.composer, { timeout: 45000, what: 'X composer (are you logged in to x.com?)' });
      await waitFor(SEL.fileInput, { hidden: true, what: 'composer media input' });
      return location.href;
    },

    // The account the composer posts as: the side nav's @handle.
    async whoami() {
      const link = await waitFor(SEL.profileLink, { hidden: true, what: 'profile link (logged in?)' });
      const handle = link.getAttribute('href').replace(/^\//, '');
      const name = text($(SEL.switcher, { hidden: true })).split('\n')[0];
      return { name: name || handle, id: handle };
    },

    async setVideo(name, type) {
      attach($(SEL.fileInput, { hidden: true }), takeFile('video', name, type));
      await waitFor(SEL.attachments, { timeout: 60000, what: 'video attachment in the composer' });
      return true;
    },

    // Draft.js takes a paste as one edit (insertText with line breaks scrambles its blocks).
    async fill(item) {
      const box = await waitFor(SEL.composer);
      box.focus();
      box.click();
      await sleep(200);
      if (isNew(box)) setValue(box, item.caption);
      else {
        if (editorText(box).trim()) document.execCommand('selectAll', false); // a restored draft: paste over it
        const dt = new DataTransfer();
        dt.setData('text/plain', item.caption);
        box.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
      }
      await sleep(800);
      const got = editorText(box);
      if (fold(got) !== fold(item.caption)) throw new Error(`text reads back as ${JSON.stringify(got.slice(0, 120))}`);
      return [];
    },

    // Content disclosure -> "Made with AI" on (old layout: a dialog with switches and Done; new: a menu). The
    // composer then shows "Made with AI" under the text (checked 2026-12-25).
    async aiLabel() {
      (await waitFor(SEL.disclosure, { what: 'Content disclosure button' })).click();
      if (isNew(await waitFor(SEL.composer))) {
        if (!$(SEL.aiOn)) {
          await waitFor(SEL.aiItem, { timeout: 15000, what: 'Content Disclosures menu' });
          [...document.querySelectorAll(SEL.aiItem)].find((i) => /^made with ai/i.test(text(i)))?.click();
        }
        await waitFor(SEL.aiOn, { timeout: 5000, what: '"Made with AI" on the composer' });
        return 'AI label on';
      }
      const row = (s) => { let p = s; while (p && !text(p)) p = p.parentElement; return text(p); };
      const find = () => [...document.querySelectorAll(SEL.switches)].find((s) => /^made with ai/i.test(row(s)));
      for (const end = Date.now() + 15000; !find() && Date.now() < end;) await sleep(250);
      if (!find()) throw new Error('no "Made with AI" switch in Content disclosure');
      if (!find().checked) find().click();
      await sleep(500);
      if (!find()?.checked) throw new Error('"Made with AI" did not switch on');
      const dlg = find().closest('[role=dialog]');
      [...dlg.querySelectorAll('button')].find((b) => /^done$/i.test(text(b))).click();
      for (const end = Date.now() + 15000; find() && Date.now() < end;) await sleep(250);
      const box = await waitFor(SEL.composer);
      await sleep(500);
      if (!/^\s*made with ai\s*$/im.test(text(box.closest('[role=dialog]')))) throw new Error('composer does not show "Made with AI" after Done');
      return 'AI label on';
    },

    // whenMs in the browser's zone (X's dialog names it): set every select, check the dialog's own
    // "Will send on …" line, Confirm, then check the composer's banner.
    async schedule(whenMs) {
      (await waitFor(SEL.scheduleIcon, { what: 'schedule icon' })).click();
      const when = new Date(whenMs);
      if (isNew(await waitFor(SEL.composer))) {
        await pickDate(when);
        await sleep(1000);
        const line = text((await waitFor(SEL.composer)).closest('[role=dialog]')).split('\n').find((l) => /will send on/i.test(l)) || '';
        if (sendTime(line) !== whenMs) throw new Error(`composer banner reads "${line}", wanted ${shown(whenMs)}`);
        return { line, zone: Intl.DateTimeFormat().resolvedOptions().timeZone };
      }
      for (const end = Date.now() + 15000; !selects() && Date.now() < end;) await sleep(250);
      const s = selects();
      if (!s) throw new Error('schedule dialog did not open');
      const h = when.getHours();
      pick(s.Year, when.getFullYear());
      pick(s.Month, when.getMonth() + 1);
      pick(s.Day, when.getDate());
      pick(s.Hour, h % 12 || 12);
      pick(s.Minute, when.getMinutes());
      pick(s['AM/PM'], h < 12 ? 'am' : 'pm');
      await sleep(400);
      const zone = text([...s.dlg.querySelectorAll('*')].find((e) => /^time zone$/i.test(text(e)))?.nextElementSibling);
      const line = text(s.dlg).split('\n').find((l) => /will send on/i.test(l)) || '';
      if (sendTime(line) !== whenMs) throw new Error(`schedule dialog reads "${line}", wanted ${shown(whenMs)}`);
      $(SEL.scheduleConfirm).click();
      await sleep(1000);
      const box = await waitFor(SEL.composer);
      const banner = text(box.closest('[role=dialog]')).split('\n').find((l) => /will send on/i.test(l)) || '';
      if (sendTime(banner) !== whenMs) throw new Error(`composer banner reads "${banner}", wanted ${shown(whenMs)}`);
      return { line: banner, zone: zone || Intl.DateTimeFormat().resolvedOptions().timeZone };
    },

    // The video uploads while the composer is open. The attachment's [role=status] reads
    // "<name>: Uploading (N%)", then empties; a bad file reads "Something went wrong | Not a valid …".
    progress() {
      const btn = postButton();
      const att = $(SEL.attachments, { hidden: true });
      const bar = document.querySelector(SEL.uploadBar);
      const retry = document.querySelector(SEL.retry);
      const status = bar?.getAttribute('aria-label') || text(att?.querySelector(SEL.uploadStatus)).replace(/\s*\n\s*/g, ' ');
      const all = text(att);
      const error = retry && getComputedStyle(retry).visibility !== 'hidden' ? 'upload failed (Retry shown)' : /something went wrong|not a valid|failed/i.test(all)
        ? all.split('\n').filter((l) => /wrong|valid|failed/i.test(l)).join(' · ') : '';
      const off = !btn || btn.disabled || btn.getAttribute('aria-disabled') === 'true';
      return { uploading: !error && /upload|process/i.test(status), error, off, button: text(btn), label: status };
    },

    // Press "Schedule" (or "Post") and wait for the composer to close.
    async submit() {
      const btn = postButton();
      if (!btn) throw new Error('no Post / Schedule button');
      const off = () => btn.disabled || btn.getAttribute('aria-disabled') === 'true';
      for (const end = Date.now() + 10 * 60000; off() && Date.now() < end;) await sleep(1000);
      if (off()) throw new Error(`"${text(btn)}" stayed disabled for 10 min (caption over 280, or upload failed?)`);
      const label = text(btn);
      btn.click();
      for (const end = Date.now() + 120000; Date.now() < end; await sleep(1000)) {
        if (!btn.isConnected || !$(SEL.composer)) return { button: label, confirm: text($(SEL.toast)) || 'composer closed' };
        const err = text($(SEL.toast));
        if (/wrong|error|failed|try again|limit/i.test(err)) throw new Error(`X said "${err}" after "${label}"`);
      }
      throw new Error(`composer still open 120 s after "${label}"`);
    },

    // On the Scheduled list: the post whose text matches, at whenMs. Null when not there.
    async findScheduled(caption, whenMs) {
      const rows = await scheduledRows();
      const mine = rows.filter((r) => fold(r.body).includes(fold(caption)));
      const hit = mine.find((r) => r.at === whenMs);
      if (hit) return { line: hit.line, count: rows.length };
      if (mine.length) return { wrong: mine.map((r) => r.line).join(' / '), count: rows.length };
      return null;
    },
  };
})();
