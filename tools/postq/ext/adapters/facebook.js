// The real "Add AI label" switch of a scheduled reel. Business Suite has none; facebook.com has it in the
// post's editor, reached from the Planner while acting as the Page. Nothing here posts or boosts.
// Edit opens one of two editors, and which one differs per Page: the page /post/edit/ with the switch on it, or an
// "Edit post" dialog over the Planner with a button "AI label on" / "AI label off", where Next leads to the switch.
// Names checked against the live site (English) 2026-12-28.
(() => {
  const { sleep, visible, waitFor } = globalThis.postqLib;
  const text = (el) => (el?.innerText || '').replace(/\s+/g, ' ').trim();
  const fold = (s) => (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const all = (sel, root = document) => [...root.querySelectorAll(sel)].filter(visible);
  const labelled = (name, root) => all('[role=button]', root).find((b) => (b.getAttribute('aria-label') || text(b)) === name);
  const switchIn = (name) => [...document.querySelectorAll('input[role=switch]')]
    .find((s) => (s.getAttribute('aria-labelledby') || '').split(' ').some((id) => text(document.getElementById(id)) === name));
  const aiButton = () => all('[role=dialog] [role=button]').find((b) => /^AI label (on|off)$/.test(b.getAttribute('aria-label') || ''));
  const ready = (name) => { const b = labelled(name); return b && b.getAttribute('aria-disabled') !== 'true' && b; };
  async function until(get, what, timeout = 20000) {
    for (const end = Date.now() + timeout; Date.now() < end; await sleep(300)) {
      const got = get();
      if (got) return got;
    }
    throw new Error(`${what} not found`);
  }

  // Account menu → "See all profiles": every profile and Page of this login, the one in use marked
  // "Dream Jobs, 5 notifications, currently selected". The quick list before it holds only two of them.
  const ACCOUNT = '[role=button][aria-label="Your profile"], [role=button][aria-label^="Account"]';
  async function profiles() {
    const read = () => {
      const now = all('[role=dialog] [role=button]').find((b) => /, currently /i.test(b.getAttribute('aria-label') || ''));
      return now && all('[role=button][aria-label]', now.closest('[role=list]')).map((b) => {
        const label = b.getAttribute('aria-label');
        return { b, name: label.replace(/, currently .*$/i, '').replace(/, \d[\d.,]*\+? notifications?$/i, ''), current: b === now };
      });
    };
    if (!read()) {
      const more = () => all('[role=button]').find((b) => (b.getAttribute('aria-label') || text(b)) === 'See all profiles');
      if (!more()) (await waitFor(ACCOUNT, { what: 'Facebook account menu (logged in? language English?)' })).click();
      (await until(more, '"See all profiles" in the account menu')).click();
    }
    await until(read, 'list of profiles');
    await sleep(700);
    return until(read, 'list of profiles'); // it can be drawn again meanwhile, gone for a moment (2026-12-28)
  }

  globalThis.postqAdapters.facebook = {
    async accounts() {
      const list = await profiles();
      return { names: list.map((x) => x.name), current: list.find((x) => x.current).name };
    },
    async switchTo(name) {
      const to = (await profiles()).find((x) => fold(x.name) === fold(name));
      if (!to) throw new Error(`this Facebook login has no Page "${name}"`);
      if (!to.current) setTimeout(() => to.b.click(), 50); // the page reloads: answer first
      return true;
    },
    // Opens this reel's edit page from the Planner week on screen. False: the week does not show it.
    // `at` (ISO time) only sets the order: lists of that day first, the others after them.
    async openEdit(caption, page, at) {
      const want = fold(caption).slice(0, 40);
      // A post alone in its hour is a card of its own; several share one card with a "+1 more" button that lists them.
      const cards = () => all('[role=button]').filter((b) => b.querySelector('svg[aria-label="Posted to Facebook"]')
        || (b.getAttribute('aria-haspopup') === 'dialog' && /^\d{1,2}:\d\d( ?[ap]m)?$/i.test(text(b))));
      const more = () => all('[role=button]').filter((b) => /^\+?\d+ more$/i.test(text(b)));
      await until(() => cards().length || more().length, 'post in the Planner', 25000).catch(() => {});
      await sleep(1500);
      // The window hangs on its button: while that is scrolled out of view, the window is there but hidden.
      const click = async (b) => { b.scrollIntoView({ block: 'center' }); await sleep(700); b.click(); };
      const right = (d) => fold(text(d)).includes(want) && fold(text(d)).includes(fold(page));
      // A single post's window has no Back or Close and stays open beside the next one (seen 2026-12-28: every later
      // card was then judged by the first window). Only a window that was not there before the click counts, hidden
      // ones included, and a second click on its card closes it.
      const windows = () => [...document.querySelectorAll('[role=dialog]')]
        .filter((d) => [...d.querySelectorAll('[role=button]')].some((b) => /^(Edit|More post options)$/.test(b.getAttribute('aria-label') || text(b))));
      // A reel that is out has no Edit button: "Edit post" is in its "More post options" menu, drawn outside the window
      // (2027-01-02: without it every such card cost 8 s, and the reel was "not in the Planner").
      const editOf = async (dialog) => {
        const edit = labelled('Edit', dialog);
        if (edit) return edit;
        const options = labelled('More post options', dialog);
        options.click();
        const item = await until(() => all('[role=menuitem]').find((m) => text(m) === 'Edit post'), '"Edit post"', 8000).catch(() => null);
        if (!item) { options.click(); await sleep(700); }
        return item;
      };
      const list = () => all('[role=dialog]').find((d) => cards().some((c) => d.contains(c)));
      const tryCards = async (root) => {
        const inRoot = () => cards().filter((c) => root()?.contains(c));
        const n = inRoot().length;
        for (let i = 0; i < n; i++) {
          const card = inRoot()[i];
          if (!card) break;
          const before = new Set(windows());
          await click(card);
          const dialog = await until(() => windows().find((d) => visible(d) && !before.has(d)), 'post window', 8000).catch(() => null);
          if (dialog) {
            await sleep(800);
            const edit = right(dialog) && await editOf(dialog);
            if (edit) { setTimeout(() => edit.click(), 50); return true; }
          }
          const back = (dialog ? [dialog] : all('[role=dialog]')).map((d) => labelled('Back', d) || labelled('Close', d)).find(Boolean);
          if (back) back.click();
          else if (card.isConnected && (dialog ? visible(dialog) : card.getAttribute('aria-expanded') === 'true')) card.click();
          await sleep(1000);
        }
        return false;
      };
      if (await tryCards(() => document.body)) return true;
      // The list is headed "Jan 1, 2027 5pm–6pm". Another day's list is closed again and looked through only at the end.
      const farFrom = (d) => Math.abs(Date.parse(text(d).match(/[A-Z][a-z]{2} \d{1,2}, \d{4}/)?.[0]) - Date.parse(at)) > 36 * 3600000;
      const later = new Set();
      for (const last of [false, true]) {
        for (let i = 0; i < more().length; i++) {
          if (last && !later.has(i)) continue;
          const button = more()[i];
          await click(button);
          const day = await until(list, 'list of the day', 8000).catch(() => null);
          if (day && !last && farFrom(day)) later.add(i);
          // Only the list's own cards: a click on one outside it closes the list.
          else if (day && await tryCards(list)) return true;
          if (list()) button.click();
          await sleep(1000);
        }
      }
      return false;
    },
    // In the editor: label on, Boost off, saved. The answer says whether it was on already.
    async label(caption) {
      await until(() => switchIn('Add AI label') || aiButton(), 'editor', 45000).catch(() => {
        throw new Error(`no AI label in the editor (${location.pathname}, window ${document.visibilityState})`);
      });
      // The dialog keeps its other screens in the page, hidden, with an empty caption box of their own.
      const box = await until(() => all('[role=textbox][contenteditable=true]').find((b) => !b.closest('[aria-hidden=true], [inert]')), 'caption box');
      if (!fold(text(box)).startsWith(fold(caption).slice(0, 40))) throw new Error('the editor shows another post');
      if (!switchIn('Add AI label')) {
        if (aiButton().getAttribute('aria-label') === 'AI label on') return 'already on';
        (await until(() => ready('Next'), 'Next button')).click();
      }
      const ai = await until(() => switchIn('Add AI label'), '"Add AI label" switch', 30000);
      if (ai.checked) return 'already on';
      ai.click();
      await until(() => switchIn('Add AI label')?.checked, 'AI label (did not switch on)', 5000);
      if (switchIn('Boost post')?.checked) throw new Error('Boost post is on: not saving');
      (await until(() => ready('Save'), 'Save button')).click();
      // The dialog stays open, on the Planner's own address, until Facebook has saved (over 12 s, seen 2026-12-28).
      await until(() => location.pathname !== '/post/edit/' && !labelled('Save'), 'end of saving', 60000);
      return 'saved';
    },
  };
})();
