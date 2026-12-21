"""DOM selectors and in-page scripts for the muse.ai web client.

All knowledge about the page structure lives here. When muse.ai ships a UI
change, this is normally the only file that needs updating. Scripts return
JSON-serialisable values and never throw (errors are reported in the payload).
"""

from __future__ import annotations

import json

INPUT = "textarea"
AGENT_BUBBLE = 'div[class*="hatch-agent-bubble-bg"]'
ATTACHMENT = '[data-testid^="hatch-chat-attachment-presentation-"]'
STOP_BUTTON = 'button[aria-label*="Stop" i]'
FILE_INPUT = 'input[type="file"]'

LOGIN_HINTS = ("log in", "sign in", "create an account", "use another account")
QUOTA_HINTS = ("out of credits", "usage limit", "limit reached", "token limit")
STALL_HINTS = ("Still sending", "Connecting...")


def q(value: str) -> str:
    """JSON-quote a Python string for safe interpolation into JS."""
    return json.dumps(value)


PAGE_STATE = f"""(() => {{
  const body = document.body ? document.body.innerText : '';
  const hydration = document.querySelector('[data-hatch-shell-hydration-state]');
  return {{
    ready: document.readyState === 'complete' && !!document.querySelector({q(INPUT)})
           && !document.documentElement.hasAttribute('data-museai-leaving')
           && (!hydration || hydration.getAttribute('data-hatch-shell-hydration-state') === 'hydrated')
           && !body.includes('Connecting...'),
    hasInput: !!document.querySelector({q(INPUT)}),
    path: location.pathname,
    head: body.slice(0, 800),
  }};
}})()"""

# Snapshot of the conversation used to detect new output after sending.
CHAT_STATE = f"""(() => {{
  const scrollers = [...document.querySelectorAll('*')].filter(e => {{
    const s = getComputedStyle(e);
    return (s.overflowY === 'auto' || s.overflowY === 'scroll') && e.scrollHeight > e.clientHeight + 50;
  }});
  scrollers.forEach(e => {{ e.scrollTop = e.scrollHeight; }});
  const bubbles = [...document.querySelectorAll({q(AGENT_BUBBLE)})];
  // innerText drops code fences and leaves the language label as a bare line; rebuild the
  // markdown fence so clients (and /v1/projects) get code blocks back.
  // innerText skips code that muse hides behind a preview tab and drops the fences; mark each <pre>
  // with a visible token, read the text, then swap the tokens for fenced textContent.
  const textOf = (el) => {{
    const pres = [...el.querySelectorAll('pre')];
    // muse collapses some cards (display/visibility hidden), so a token placed at the <pre> can
    // vanish from innerText: climb until it shows, i.e. place it before the hidden root.
    const marks = pres.map((pre, i) => {{
      const tok = '@@PRE' + i + '@@';
      const m = document.createElement('div');
      m.textContent = tok;
      let at = pre;
      for (;;) {{
        at.parentNode.insertBefore(m, at);
        if ((el.innerText || '').includes(tok) || !at.parentElement || at.parentElement === el) break;
        m.remove();
        at = at.parentElement;
      }}
      return m;
    }});
    let out = el.innerText || '';
    marks.forEach((m) => m.remove());
    pres.forEach((pre, i) => {{
      // shiki draws one span per line with no newline in textContent
      const lines = [...pre.querySelectorAll('code > span')];
      let txt = (lines.length ? lines.map((l) => l.textContent).join('\\n') : (pre.textContent || '')).replace(/\\s+$/, '');
      let lang = '';
      const code = pre.querySelector('code');
      const m = ((code && code.className) || '').match(/language-([\\w+#-]+)/);
      if (m) lang = m[1];
      out = out.replace('@@PRE' + i + '@@', () => '\\n```' + lang + '\\n' + txt + '\\n```\\n');
    }});
    // muse draws the language as a label above the block, outside the <pre>.
    out = out.replace(/^([A-Za-z+#-]{{1,14}})\\n+```\\n/gm, '```$1\\n');
    return out.trim();
  }};
  const last = bubbles.length ? textOf(bubbles[bubbles.length - 1]) : '';
  const atts = [...document.querySelectorAll({q(ATTACHMENT)})].map(a => {{
    const v = a.querySelector('video'), i = a.querySelector('img');
    const m = v || i;
    const tid = a.getAttribute('data-testid') || '';
    // A video attachment shows a poster <img> until its <video> mounts; the testid says
    // what it is, and the empty src keeps it from being downloaded too early.
    const isVideo = !!v || tid.endsWith('-video');
    return {{
      tid,
      old: a.hasAttribute('data-museai-old'),
      kind: isVideo ? 'video' : (i ? 'image' : 'unknown'),
      src: isVideo ? (v ? (v.currentSrc || v.src || '') : '') : (i ? (i.currentSrc || i.src || '') : ''),
      w: m ? (m.videoWidth || m.naturalWidth || 0) : 0,
      h: m ? (m.videoHeight || m.naturalHeight || 0) : 0,
    }};
  }});
  // The page body ends with a chat-history panel full of old titles ("token limit video
  // issue", "daily limit reached"), so the quota tail is only the latest agent reply plus
  // any alert or toast.
  const alerts = [...document.querySelectorAll('[role="alert"], [role="status"], [data-sonner-toast]')]
    .map(e => e.innerText || '').join(' ');
  const tail = (last + ' ' + alerts).slice(-600);
  return {{ agentCount: bubbles.length, lastText: last,
            generating: !!document.querySelector({q(STOP_BUTTON)}),
            attachments: atts, tail }};
}})()"""


# Set on the page before navigating away: the old document keeps it, the new one does not,
# so PAGE_STATE cannot call the previous thread "ready" before the navigation commits.
MARK_LEAVING = "document.documentElement.setAttribute('data-museai-leaving', '1')"

# Mark every attachment already on the page when the job starts. An old video shows only a
# poster (empty src) until it mounts, so a src snapshot alone cannot tell it from new output.
MARK_OLD_MEDIA = f"""(() => [...document.querySelectorAll({q(ATTACHMENT)})]
  .map(a => {{ a.setAttribute('data-museai-old', '1'); return a.getAttribute('data-testid') || ''; }}))()"""


# A video attachment shows only a poster until its <video> mounts in view, so a reply that
# says "attached below" can read as text-only. Scroll each attachment into view to mount
# it, and report what is there for the log.
# A video tile can show only its poster <img> (data-hatch-video-ready="false") and mount its
# <video> only on hover, so scrolling alone leaves the driver with no src: hover the wrapper too.
REVEAL_MEDIA = f"""(() => [...document.querySelectorAll({q(ATTACHMENT)})].map(a => {{
  a.scrollIntoView({{ block: 'center' }});
  const w = a.querySelector('[data-hatch-video-wrapper]');
  if (w) for (const t of ['pointerover', 'pointerenter', 'mouseover', 'mouseenter'])
    w.dispatchEvent(new PointerEvent(t, {{ bubbles: true }}));
  const v = a.querySelector('video');
  return {{ tid: a.getAttribute('data-testid') || '', video: !!v,
            src: v ? (v.currentSrc || v.src || '').slice(0, 24) : '' }};
}}))()"""


def fill_input(text: str) -> str:
    """Set the textarea value through the native setter so React picks it up."""
    return f"""(() => {{
  const ta = document.querySelector({q(INPUT)});
  if (!ta) return {{ ok: false, err: 'no-input' }};
  ta.focus();
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
  setter.call(ta, {q(text)});
  ta.dispatchEvent(new Event('input', {{ bubbles: true }}));
  return {{ ok: true, len: ta.value.length }};
}})()"""


CLICK_SEND = """(() => {
  const btn = [...document.querySelectorAll('button,[role=button]')]
    .filter(b => b.offsetParent !== null)
    .find(b => /send|发送/i.test((b.getAttribute('aria-label') || '') + ' ' + (b.getAttribute('data-testid') || '')));
  if (!btn) return 'missing';
  if (btn.disabled) return 'disabled';
  btn.click();
  return 'clicked';
})()"""

INPUT_EMPTY = f"!(document.querySelector({q(INPUT)}) || {{value: ''}}).value"


def attach_file(b64: str, mime: str, filename: str) -> str:
    return f"""(() => {{
  try {{
    const input = document.querySelector({q(FILE_INPUT)});
    if (!input) return {{ ok: false, err: 'no-file-input' }};
    const bin = atob({q(b64)});
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const dt = new DataTransfer();
    dt.items.add(new File([bytes], {q(filename)}, {{ type: {q(mime)} }}));
    input.files = dt.files;
    input.dispatchEvent(new Event('change', {{ bubbles: true }}));
    return {{ ok: true }};
  }} catch (e) {{ return {{ ok: false, err: String(e) }}; }}
}})()"""


def fetch_full_image(src: str) -> str:
    """The chat shows a ~500 px preview of a generated image; its viewer loads the full-size picture.
    Open the viewer of the preview ``src``, fetch the biggest picture it shows, close the viewer."""
    return f"""(async () => {{
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const close = () => {{
    const d = document.querySelector('[role="dialog"]');
    const b = d && [...d.querySelectorAll('button')].find((x) => /^close$/i.test(x.getAttribute('aria-label') || x.textContent.trim()));
    if (b) b.click(); else document.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Escape', bubbles: true }}));
  }};
  try {{
    const pre = [...document.querySelectorAll('img')].find((i) => (i.currentSrc || i.src) === {q(src)});
    const opener = pre && pre.closest('button, [role="button"], a');
    if (!opener) return {{ ok: false, err: 'no viewer button' }};
    opener.click();
    let big = null;
    for (let t = 0; t < 40 && !big; t++) {{
      await sleep(250);
      big = [...document.querySelectorAll('[role="dialog"] img')]
        .filter((i) => i.complete && i.naturalWidth > pre.naturalWidth)
        .sort((x, y) => y.naturalWidth - x.naturalWidth)[0] || null;
    }}
    if (!big) {{ close(); return {{ ok: false, err: 'viewer showed no bigger image' }}; }}
    const b = await (await fetch(big.currentSrc || big.src)).blob();
    const buf = new Uint8Array(await b.arrayBuffer());
    let s = '';
    for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    close();
    return {{ ok: true, mime: b.type || '', b64: btoa(s), w: big.naturalWidth, h: big.naturalHeight }};
  }} catch (e) {{ close(); return {{ ok: false, err: String(e) }}; }}
}})()"""


def fetch_as_base64(url: str) -> str:
    """Fetch a (possibly blob:) URL inside the page context and return base64 bytes."""
    return f"""(async () => {{
  try {{
    const r = await fetch({q(url)});
    const b = await r.blob();
    const buf = new Uint8Array(await b.arrayBuffer());
    let s = '';
    for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    return {{ ok: true, mime: b.type || '', b64: btoa(s) }};
  }} catch (e) {{ return {{ ok: false, err: String(e) }}; }}
}})()"""
