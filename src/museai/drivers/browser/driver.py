"""Browser driver: operates the muse.ai web client in headless Chromium over CDP.

Design notes
------------
* One Chromium process; each account gets its own *browser context* (isolated
  cookie jar), so switching accounts never requires clearing cookies.
* One tab per account, reused across requests. Per-account serialisation is
  guaranteed by the account pool (``MUSE2API_ACCOUNT_MAX_CONCURRENCY=1``).
* A follow-up from the same user stays on that tab when the new ``messages``
  continue the conversation already on the page. Anything else opens a fresh
  thread, so two users never share a page.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import logging
import re
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from ...accounts.model import Account
from ...config import Settings
from ...core.media import is_still, mp4_complete
from ...core.prompt import followup_text
from ...errors import (
    BrowserTimeout,
    GenerationTimeout,
    StillClip,
    UpstreamAuthError,
    UpstreamError,
    UpstreamMediaLost,
    UpstreamQuotaError,
    UpstreamRefused,
    UpstreamTimeout,
    VideoLimitReached,
)
from ...upstream import muse
from ..base import (
    ChatRequest,
    DriverCapabilities,
    ImageRequest,
    InputImage,
    MediaResult,
    MuseDriver,
    SessionInfo,
    VideoRequest,
)
from . import dom
from .cdp import CDPError, CDPSession
from .chromium import ChromiumProcess, find_chromium

log = logging.getLogger(__name__)

POLL_INTERVAL = 0.15
STABLE_POLLS_DONE = 4
STABLE_POLLS_FORCE = 12
# Past this many assistant bubbles the page gets slow and a new thread is cheaper.
HOT_BUBBLE_LIMIT = 16
# How many returned media files the driver remembers by content hash.
MEDIA_DIGEST_LIMIT = 2000
# A job that keeps getting old media back gives up after this many repeats.
MAX_STALE_MEDIA = 3
# muse's agent often posts its "here is your video" text before the upload of the
# file finishes, or stops to show a script and wait. Give a text-only reply this long
# to grow an attachment, then ask in the same thread for the file, up to MEDIA_NUDGES times.
TEXT_ONLY_GRACE = 90.0
MEDIA_NUDGES = 2
REVEAL_WAIT = 3.0
HOVER_EVERY = 3.0  # seconds between hovers of a poster-only tile


def _poster_only(atts: list[dict], kind: str) -> bool:
    """A new tile of the wanted kind is on the page but its media has not mounted (no src yet)."""
    return any(a.get("kind") == kind and not a.get("old") and not a.get("src") for a in atts)
STATE_POLL_TIMEOUT = 60.0  # one tab poll may not hang longer than this
STALL_LIMIT = 900.0  # a tab silent this long (15 min) fails the job so it moves to another account
# Short final replies meaning muse's generator lost the clip ("Video not found"), not a refusal.
# The agent answers in text when the account's rolling video limit is used up.
VIDEO_LIMIT = re.compile(
    r"\b(video|daily|weekly|hourly|usage|24[- ]hour|\d+[- ]day|video[- ]generation)\s+limit\b"
    r"|\blimit for the last 24 hours\b",
    re.I,
)
LOST_MEDIA = re.compile(r"\b(not found|went wrong|failed|error)\b", re.I)
# muse's agent attaches a still picture as an MP4 when the account cannot generate video, and says
# so: "True video generation isn't available for this account in its country or region, so this is
# a still-frame version", "Native video generation is at the 7-day limit, so this is a still-frame MP4".
STILL_CLIP = re.compile(
    r"\bvideo generation\b[^.\n]{0,40}?(?:\bis(?:n['\u2019]t| not) available|\b(?:is|was) unavailable"
    r"|\bat the [\w-]+ limit)"
    r"|\b(?:this is|it['\u2019]s|it is|as) an? (?:labell?ed )?still[- ](?:frame|image|picture|photo)\b"
    r"|(?<!not a )(?<!never a )(?<!no )\bstill[- ](?:frame|scene|image|picture|photo)(?:[- ]based)? "
    r"(?:version|mp4|video|clip|draft|substitute|file|fallback)\b"
    r"|\b(?:assembled|made|built|created) from an? (?:single )?still\b",
    re.I,
)
# Jobs that keep only the sound: the voice (tools/tts-shim) and the song (gown-run/scripts/song).
SOUND_ONLY = re.compile(r"\bplain still scene\b|\bSOUND \(most important\)", re.I)
STILL_TEXT_WAIT = 15.0  # the reply that names a still clip can finish after the file is attached


def _still_error(reply: str) -> UpstreamError:
    """The error for a still picture sent as a video, with muse's reply in it."""
    said = " ".join(reply.split())[:300]
    if VIDEO_LIMIT.search(reply):
        return VideoLimitReached(f"muse.ai video limit reached, sent a still picture: {said}")
    return StillClip(f"muse sent a still picture, not a video: {said}")


def is_thread_url(url: str) -> bool:
    """A real muse conversation, not the empty "new thread" page."""
    path = urlsplit(url).path.rstrip("/")
    return path.startswith("/thread/") and path != "/thread/new"


@dataclass
class _Tab:
    account_id: str
    context_id: str
    target_id: str
    session: CDPSession
    hint: str | None = None
    turns: list[tuple[str, str]] = field(default_factory=list)
    image_count: int = 0
    thread_url: str = ""
    # Media srcs already returned from this tab: a new thread can still show the
    # previous thread's DOM, so a list index alone mistakes old media for new.
    media_srcs: set[str] = field(default_factory=set)
    # A job holds the tab from `_tab()` until `_release()`; other jobs on the account get another tab.
    busy: bool = False
    # Cookies rotated while a job held the tab: close it once that job releases it.
    stale: bool = False


class BrowserDriver(MuseDriver):
    name = "browser"
    capabilities = DriverCapabilities(
        chat=True, chat_images=True, image=True, image_edit=True, video=True, renew_session=True
    )

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._chromium: ChromiumProcess | None = None
        self._browser: CDPSession | None = None
        # Up to `account_max_concurrency` tabs per account, each running its own muse thread.
        self._tabs: dict[str, list[_Tab]] = defaultdict(list)
        # Per account, so opening one account's tab never blocks another account's job.
        self._tab_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._browser_lock = asyncio.Lock()
        # sha256 of every media file returned, oldest first. muse serves an old clip under a new
        # URL each time it mounts, so only the bytes prove a download is not an earlier result.
        self._media_digests: dict[str, None] = {}

    # ------------------------------------------------------------ lifecycle
    async def startup(self) -> None:
        exe = find_chromium(self.settings.chromium_path)
        self._chromium = ChromiumProcess(
            exe,
            self.settings.cdp_port,
            self.settings.profile_dir,
            self.settings.headless,
            proxy=self.settings.browser_proxy,
        )
        await self._connect()
        log.info("browser driver ready")

    async def _connect(self) -> None:
        assert self._chromium
        # start() attaches when Chromium still answers on the port, else relaunches it.
        ws_url = await self._chromium.start()
        self._browser = await CDPSession.connect(ws_url)

    def _browser_alive(self) -> bool:
        if self._browser is None or self._browser.closed:
            return False
        proc = self._chromium.proc if self._chromium else None
        return proc is None or proc.returncode is None

    async def _ensure_browser(self) -> None:
        """Reconnect (relaunching Chromium if it exited) after the browser connection drops.

        Every tab's context belonged to the old connection, so all tabs are dropped and
        reopened on demand with fresh cookies; `_load_hot` restores each conversation.
        """
        if self._browser_alive():
            return
        async with self._browser_lock:
            if self._browser_alive():
                return
            proc = self._chromium.proc if self._chromium else None
            log.warning(
                "browser CDP connection lost (chromium exit code %s); reconnecting",
                proc.returncode if proc else None,
            )
            tabs = self._all_tabs()
            self._tabs.clear()
            for tab in tabs:
                await tab.session.close()
            if self._browser:
                await self._browser.close()
            if proc and proc.returncode is not None:
                self._chromium.proc = None
            await self._connect()
            # Chromium may have survived the drop; free the contexts nobody owns now.
            for tab in tabs:
                with contextlib.suppress(Exception):
                    await self._browser.send(
                        "Target.disposeBrowserContext", {"browserContextId": tab.context_id}
                    )
            log.info("browser driver reconnected")

    async def shutdown(self) -> None:
        for tab in self._all_tabs():
            await self._close_tab(tab)
        if self._browser:
            await self._browser.close()
        if self._chromium:
            await self._chromium.stop()

    async def health(self) -> dict[str, Any]:
        ok = self._browser is not None and not self._browser.closed
        return {"driver": self.name, "ok": ok, "tabs": len(self._all_tabs())}

    # ------------------------------------------------------------ tabs
    def _all_tabs(self) -> list[_Tab]:
        return [tab for tabs in self._tabs.values() for tab in tabs]

    async def _tab(self, account: Account) -> _Tab:
        """Hold an idle tab of ``account``, opening one when all its tabs are busy.

        The pool caps jobs per account at ``account_max_concurrency``, so this opens
        at most that many tabs; each job renders in its own tab and muse thread.
        """
        await self._ensure_browser()
        async with self._tab_locks[account.id]:
            for tab in list(self._tabs[account.id]):
                if tab.busy:
                    continue
                if tab.session.closed or tab.stale:
                    await self._close_tab(tab)
                    continue
                tab.busy = True
                return tab
            tab = await self._open_tab(account)
            tab.busy = True
            self._tabs[account.id].append(tab)
            log.info("%s now has %d tab(s)", account.id, len(self._tabs[account.id]))
            return tab

    async def _release(self, tab: _Tab) -> None:
        tab.busy = False
        if tab.stale:
            await self._close_tab(tab)

    async def _open_tab(self, account: Account) -> _Tab:
        if missing := muse.missing_session_cookies(account.cookies):
            raise UpstreamAuthError(f"account is missing session cookies: {', '.join(missing)}")
        assert self._browser and self._chromium
        ctx = await self._browser.send("Target.createBrowserContext", {"disposeOnDetach": False})
        context_id = ctx["browserContextId"]
        target = await self._browser.send(
            "Target.createTarget", {"url": "about:blank", "browserContextId": context_id}
        )
        target_id = target["targetId"]
        session = await CDPSession.connect(
            f"ws://127.0.0.1:{self._chromium.port}/devtools/page/{target_id}"
        )
        for domain in ("Page", "Runtime", "Network"):
            await session.send(f"{domain}.enable")
        await self._set_cookies(session, account)
        return _Tab(account.id, context_id, target_id, session)

    async def _close_tab(self, tab: _Tab) -> None:
        tabs = self._tabs.get(tab.account_id, [])
        if tab in tabs:
            tabs.remove(tab)
        await tab.session.close()
        if self._browser and not self._browser.closed:
            with contextlib.suppress(Exception):
                await self._browser.send("Target.closeTarget", {"targetId": tab.target_id})
            with contextlib.suppress(Exception):
                await self._browser.send(
                    "Target.disposeBrowserContext", {"browserContextId": tab.context_id}
                )

    @staticmethod
    async def _set_cookies(session: CDPSession, account: Account) -> None:
        import urllib.parse

        floor = time.time() + 3600
        # Snapshot: keepalive may renew the account's cookies while this awaits each send.
        expires = dict(account.cookie_expires)
        for name, value in list(account.cookies.items()):
            if not value:
                continue
            val = urllib.parse.unquote(value)
            # Chrome rejects values with these characters ("Sanitizing cookie failed");
            # keep the encoded form the site set, e.g. the JSON `theme` cookie.
            if any(c in val for c in ';,"\\ ') or not val.isprintable():
                val = value
            exp = expires.get(name) or 0
            expires_val = exp if exp > floor else time.time() + 7 * 86400
            # __Host- cookies must be host-only: no Domain attribute allowed.
            scopes = (
                [{"url": "https://muse.ai/"}]
                if name.startswith("__Host-")
                else [{"domain": d} for d in (".muse.ai", "muse.ai")]
            )
            for scope in scopes:
                params = {
                    "name": name,
                    "value": val,
                    **scope,
                    "path": "/",
                    "secure": True,
                    "expires": expires_val,
                }
                await session.send("Network.setCookie", params)

    @staticmethod
    def _forget(tab: _Tab) -> None:
        tab.hint = None
        tab.turns = []
        tab.image_count = 0
        tab.thread_url = ""

    def _load_hot(self, tab: _Tab, account: Account) -> None:
        """Restore the last conversation after a restart or a new browser tab."""
        if tab.turns or tab.thread_url:
            return
        hot = account.meta.get("hot_page")
        if not isinstance(hot, dict):
            return
        turns = []
        for item in hot.get("turns") or []:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                turns.append((str(item[0]), str(item[1])))
        tab.turns = turns
        tab.hint = hot.get("hint") or None
        tab.thread_url = str(hot.get("url") or "")
        try:
            tab.image_count = int(hot.get("image_count") or 0)
        except (TypeError, ValueError):
            tab.image_count = 0

    def _save_hot(self, tab: _Tab, account: Account, req: ChatRequest, url: str) -> None:
        if url:
            tab.thread_url = url
        tab.hint = req.conversation_hint
        tab.turns = list(req.turns)
        tab.image_count = len(req.images)
        account.meta["hot_page"] = {
            "hint": req.conversation_hint or "",
            "turns": [list(turn) for turn in req.turns],
            "url": tab.thread_url,
            "image_count": tab.image_count,
        }

    async def _href(self, tab: _Tab) -> str:
        try:
            return (await tab.session.evaluate("location.href")) or ""
        except CDPError:
            return ""

    async def _on_thread(self, tab: _Tab) -> bool:
        """The open page is the saved conversation and can take another message."""
        href = await self._href(tab)
        if not is_thread_url(href):
            return False
        if tab.thread_url and urlsplit(href).path.rstrip("/") != urlsplit(
            tab.thread_url
        ).path.rstrip("/"):
            return False
        try:
            page = await tab.session.evaluate(dom.PAGE_STATE) or {}
            if not page.get("hasInput"):
                return False
            if "Connecting..." in (page.get("head") or ""):
                return False
            state = await self._state(tab, check=False)
        except CDPError:
            return False
        if state.get("generating"):
            return False
        if any(hint in state.get("tail", "") for hint in dom.STALL_HINTS):
            return False
        return (state.get("agentCount") or 0) < HOT_BUBBLE_LIMIT

    async def _new_thread(self, tab: _Tab) -> None:
        self._forget(tab)
        # Until the navigation commits, the old thread still looks ready; the marker dies with it.
        with contextlib.suppress(CDPError):
            await tab.session.evaluate(dom.MARK_LEAVING)
        await tab.session.send("Page.navigate", {"url": muse.NEW_THREAD_URL})
        deadline = time.monotonic() + self.settings.page_ready_timeout
        state: dict = {}
        while time.monotonic() < deadline:
            await asyncio.sleep(0.25)
            with contextlib.suppress(CDPError):
                state = await tab.session.evaluate(dom.PAGE_STATE) or {}
                log.info("PAGE_STATE check: %s", state)
                if state.get("ready"):
                    return
        head = (state.get("head") or "").lower()
        log.warning("PAGE_STATE final before error: %s", state)
        if any(h in head for h in dom.LOGIN_HINTS):
            raise UpstreamAuthError("muse.ai redirected to login; cookies are no longer valid")
        raise BrowserTimeout(
            f"muse.ai page did not become ready (path={state.get('path')}, hasInput={state.get('hasInput')})"
        )

    # ------------------------------------------------------------ input
    async def _attach(self, tab: _Tab, images: list[InputImage]) -> None:
        for idx, img in enumerate(images):
            ext = img.mime.split("/")[-1].replace("jpeg", "jpg")
            res = await tab.session.evaluate(
                dom.attach_file(base64.b64encode(img.data).decode(), img.mime, f"input_{idx}.{ext}")
            )
            if not (res or {}).get("ok"):
                raise UpstreamError(f"failed to attach image: {(res or {}).get('err')}")
        if images:
            await asyncio.sleep(1.0)

    async def _send(self, tab: _Tab, prompt: str) -> None:
        res = await tab.session.evaluate(dom.fill_input(prompt))
        if not (res or {}).get("ok"):
            raise UpstreamError(f"cannot fill chat input: {(res or {}).get('err')}")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if await tab.session.evaluate(dom.CLICK_SEND) == "clicked":
                return
            await asyncio.sleep(0.1)
        for kind in ("keyDown", "keyUp"):
            await tab.session.send(
                "Input.dispatchKeyEvent",
                {
                    "type": kind,
                    "key": "Enter",
                    "code": "Enter",
                    "windowsVirtualKeyCode": 13,
                    **({"text": "\r"} if kind == "keyDown" else {}),
                },
            )
        await asyncio.sleep(0.5)
        if not await tab.session.evaluate(dom.INPUT_EMPTY):
            raise UpstreamError("send button not found and Enter did not submit")

    async def _state(self, tab: _Tab, base: dict | None = None, check: bool = True) -> dict:
        """Page state; raises on a quota message that appeared after ``base`` was taken.

        Text already on the page before the job (old chat titles such as "daily limit
        reached") is no proof the account is out of quota, so base snapshots skip the
        check and later polls ignore hints that were already in the base tail.
        """
        state = await tab.session.evaluate(dom.CHAT_STATE) or {}
        if not check:
            return state
        tail = state.get("tail", "")
        low = tail.lower()
        old = ((base or {}).get("tail") or "").lower()
        if hint := next((h for h in dom.QUOTA_HINTS if h in low and h not in old), None):
            at = low.index(hint)
            seen = " ".join(tail[max(0, at - 60):at + len(hint) + 60].split())
            raise UpstreamQuotaError(f"muse.ai reports the account is out of quota (page says: ...{seen}...)")
        return state

    async def _prepare(self, account: Account, prompt: str, images: list[InputImage]):
        try:
            tab = await self._tab(account)
        except CDPError as exc:
            # Browser socket dropped while opening the tab: retryable, so the job fails over.
            raise UpstreamError(f"browser error: {exc}") from exc
        try:
            await self._new_thread(tab)
            base = await self._state(tab, check=False)
            with contextlib.suppress(CDPError):
                if old := await tab.session.evaluate(dom.MARK_OLD_MEDIA):
                    log.warning("%s new thread still shows %d old attachments", tab.account_id, len(old))
            await self._attach(tab, images)
            await self._send(tab, prompt)
        except CDPError as exc:
            await self._close_tab(tab)
            raise UpstreamError(f"browser error: {exc}") from exc
        except BaseException:
            await self._release(tab)
            raise
        return tab, base

    # ------------------------------------------------------------ chat
    async def _live_continuation(self, tab: _Tab) -> bool:
        """This tab already shows the stored conversation, even if its URL is still /thread/new."""
        last_user = next((text for role, text in reversed(tab.turns) if role == "user"), "")
        if not last_user:
            return False
        try:
            page = await tab.session.evaluate(dom.PAGE_STATE) or {}
            if not page.get("hasInput"):
                return False
            state = await self._state(tab, check=False)
            present = await tab.session.evaluate(
                f"!!(document.body && document.body.innerText.includes({dom.q(last_user[:80])}))"
            )
        except CDPError:
            return False
        if state.get("generating"):
            return False
        if any(hint in state.get("tail", "") for hint in dom.STALL_HINTS):
            return False
        if (state.get("agentCount") or 0) >= HOT_BUBBLE_LIMIT:
            return False
        return bool(present)

    async def _open_saved(self, tab: _Tab) -> None:
        await tab.session.send("Page.navigate", {"url": tab.thread_url})
        deadline = time.monotonic() + self.settings.page_ready_timeout
        while time.monotonic() < deadline:
            await asyncio.sleep(0.25)
            if await self._on_thread(tab):
                return
        raise UpstreamTimeout("saved conversation did not become ready")

    async def _begin_chat(self, account: Account, req: ChatRequest):
        """Send ``req`` on the saved conversation when it continues that page."""
        tab = await self._tab(account)
        prompt, images = req.prompt, req.images
        try:
            self._load_hot(tab, account)
            same_owner = (tab.hint or "") == (req.conversation_hint or "")
            follow = followup_text(tab.turns, req.turns) if tab.turns and same_owner else None
            if (
                follow
                and len(req.images) >= tab.image_count
                and (tab.thread_url or await self._live_continuation(tab))
            ):
                if await self._on_thread(tab) or await self._live_continuation(tab):
                    log.info("reusing hot page %s", tab.thread_url or "open page")
                elif tab.thread_url:
                    log.info("reopening %s", tab.thread_url)
                    await self._open_saved(tab)
                prompt = follow
                images = req.images[tab.image_count :]
            else:
                log.info("opening a new thread")
                account.meta.pop("hot_page", None)
                await self._new_thread(tab)
            base = await self._state(tab, check=False)
            await self._attach(tab, images)
            await self._send(tab, prompt)
            return tab, base
        except CDPError as exc:
            await self._close_tab(tab)
            raise UpstreamError(f"browser error: {exc}") from exc
        except BaseException:
            self._forget(tab)
            await self._release(tab)
            raise

    async def chat_stream(self, account: Account, req: ChatRequest) -> AsyncIterator[str]:
        tab, base = await self._begin_chat(account, req)
        base_count, base_text = base.get("agentCount", 0), base.get("lastText", "")
        started = time.monotonic()
        emitted, last, stable, got_first = "", None, 0, False
        finished = False
        try:
            while True:
                if req.cancel and req.cancel.is_set():
                    return
                elapsed = time.monotonic() - started
                if elapsed > req.timeout:
                    raise UpstreamTimeout("assistant reply timed out")
                if not got_first and elapsed > req.first_token_timeout:
                    raise UpstreamTimeout("no first token from assistant")
                await asyncio.sleep(POLL_INTERVAL)
                st = await self._state(tab, base)
                text = st.get("lastText", "")
                is_new = st.get("agentCount", 0) > base_count or (text and text != base_text)
                if not is_new or not text:
                    if elapsed > 15 and any(h in st.get("tail", "") for h in dom.STALL_HINTS):
                        raise UpstreamTimeout("upstream workspace is stuck connecting")
                    continue
                got_first = True
                if text != last:
                    if text.startswith(emitted):
                        delta = text[len(emitted) :]
                    elif emitted.startswith(text):
                        delta = ""  # a transient re-render briefly shortened the bubble
                    else:
                        delta = text
                    if delta:
                        emitted = text
                        yield delta
                    last, stable = text, 0
                else:
                    stable += 1
                    if (
                        not st.get("generating") and stable >= STABLE_POLLS_DONE
                    ) or stable >= STABLE_POLLS_FORCE:
                        finished = True
                        return
        except CDPError as exc:
            await self._close_tab(tab)
            raise UpstreamError(f"browser error: {exc}") from exc
        finally:
            await self._finish_chat(tab, account, req, finished)
            await self._release(tab)

    async def chat_complete(self, account: Account, req: ChatRequest) -> str:
        """Return the final assistant bubble instead of joining streamed snapshots.

        muse re-renders a bubble while it streams; an earlier ``lastText`` can stop
        being a prefix of the next one, so concatenating deltas duplicates text.
        A buffered caller only needs the finished, stable snapshot.
        """
        tab, base = await self._begin_chat(account, req)
        base_count, base_text = base.get("agentCount", 0), base.get("lastText", "")
        started = time.monotonic()
        last, stable, got_first = "", 0, False
        finished = False
        try:
            while True:
                if req.cancel and req.cancel.is_set():
                    return last
                elapsed = time.monotonic() - started
                if elapsed > req.timeout:
                    raise UpstreamTimeout("assistant reply timed out")
                if not got_first and elapsed > req.first_token_timeout:
                    raise UpstreamTimeout("no first token from assistant")
                await asyncio.sleep(POLL_INTERVAL)
                st = await self._state(tab, base)
                text = st.get("lastText", "")
                is_new = st.get("agentCount", 0) > base_count or (text and text != base_text)
                if not is_new or not text:
                    if elapsed > 15 and any(h in st.get("tail", "") for h in dom.STALL_HINTS):
                        raise UpstreamTimeout("upstream workspace is stuck connecting")
                    continue
                got_first = True
                if text != last:
                    last, stable = text, 0
                else:
                    stable += 1
                    if (
                        not st.get("generating") and stable >= STABLE_POLLS_DONE
                    ) or stable >= STABLE_POLLS_FORCE:
                        finished = True
                        return last
        except CDPError as exc:
            await self._close_tab(tab)
            raise UpstreamError(f"browser error: {exc}") from exc
        finally:
            await self._finish_chat(tab, account, req, finished)
            await self._release(tab)

    async def _finish_chat(
        self, tab: _Tab, account: Account, req: ChatRequest, finished: bool
    ) -> None:
        if finished:
            url = ""
            for _ in range(10):
                url = await self._href(tab)
                if is_thread_url(url):
                    break
                await asyncio.sleep(0.2)
            self._save_hot(tab, account, req, url if is_thread_url(url) else "")
            if tab.thread_url:
                log.info("saved hot page %s", tab.thread_url)
            else:
                log.info("reply finished but the thread url was not ready yet")
        else:
            self._forget(tab)
            # An unfinished page (stuck connecting, timeout) keeps retrying in the background: about half a core
            # per tab on dell (2026-11-22). `_release` closes a stale tab; the next job opens a fresh one.
            tab.stale = True

    # ------------------------------------------------------------ media
    @staticmethod
    def _media_prompt(prompt: str, kind: str, size: str | None, duration: int | None = None) -> str:
        hints = []
        if size:
            hints.append(f"aspect ratio {size}")
        if duration:
            hints.append(f"{duration} seconds long")
        verb = "Generate an image" if kind == "image" else "Generate a video"
        suffix = f" ({', '.join(hints)})" if hints else ""
        return f"{verb}{suffix}: {prompt}"

    @staticmethod
    def _nudge_prompt(kind: str) -> str:
        return (
            f"Please make the {kind} now and attach the finished {kind} file to this chat "
            f"as a {kind} attachment. Do not ask me anything and do not only describe it."
        )

    async def _wait_media(
        self,
        tab: _Tab,
        base: dict,
        kind: str,
        timeout: float,
        on_progress,
        cancel: asyncio.Event | None,
    ) -> dict:
        seen = tab.media_srcs | {a.get("src") for a in base.get("attachments", [])}
        base_count = base.get("agentCount", 0)
        started = last_ok = time.monotonic()
        text_only_since: float | None = None
        last_text, nudges, revealed = "", 0, False
        last_hover = 0.0
        while time.monotonic() - started < timeout:
            if cancel and cancel.is_set():
                raise asyncio.CancelledError
            await asyncio.sleep(0.6)
            try:
                st = await asyncio.wait_for(self._state(tab, base), STATE_POLL_TIMEOUT)
                last_ok = time.monotonic()
            except asyncio.TimeoutError:  # the tab stopped answering
                if time.monotonic() - last_ok > STALL_LIMIT:
                    raise UpstreamTimeout(
                        f"{kind} tab unresponsive for {STALL_LIMIT:.0f}s; retrying on another account"
                    ) from None
                continue
            atts = st.get("attachments", [])
            fresh = [
                a
                for a in atts
                if a.get("src") and a.get("kind") == kind and not a.get("old") and a["src"] not in seen
            ]
            if fresh:
                tab.media_srcs.add(fresh[-1]["src"])
                return fresh[-1]
            if _poster_only(atts, kind) and time.monotonic() - last_hover > HOVER_EVERY:
                # A finished tile can sit as a poster until hovered: reveal it now, not after the
                # text-only grace (saves ~90 s per clip).
                last_hover = time.monotonic()
                with contextlib.suppress(CDPError):
                    await tab.session.evaluate(dom.REVEAL_MEDIA)
            elapsed = time.monotonic() - started
            if on_progress:
                on_progress(min(95, int(elapsed / timeout * 100)))
            text = st.get("lastText", "")
            if not (st.get("agentCount", 0) > base_count and text and not st.get("generating")):
                text_only_since = None
                continue
            if text != last_text or text_only_since is None:
                last_text, text_only_since = text, time.monotonic()
                continue
            if time.monotonic() - text_only_since < TEXT_ONLY_GRACE:
                continue
            if not revealed:
                # Mount any attachment still showing only its poster, then look again.
                revealed = True
                with contextlib.suppress(CDPError):
                    found = await tab.session.evaluate(dom.REVEAL_MEDIA)
                    log.info("%s reply has no %s; attachments: %s", tab.account_id, kind, found)
                await asyncio.sleep(REVEAL_WAIT)
                continue
            if nudges >= MEDIA_NUDGES:
                if LOST_MEDIA.search(text) and len(text) < 200:
                    raise UpstreamMediaLost(f"upstream lost the {kind}: {text[:200]}")
                if VIDEO_LIMIT.search(text):
                    raise VideoLimitReached(f"muse.ai video limit reached: {text[:200]}")
                raise UpstreamRefused(f"upstream replied with text only: {text[:200]}")
            nudges += 1
            log.info(
                "%s reply has no %s after %.0fs, asking for the file (%d/%d)",
                tab.account_id,
                kind,
                TEXT_ONLY_GRACE,
                nudges,
                MEDIA_NUDGES,
            )
            base_count = st.get("agentCount", 0)
            text_only_since, last_text, revealed = None, "", False
            await self._send(tab, self._nudge_prompt(kind))
        raise GenerationTimeout(
            f"{kind} generation timed out after {timeout:.0f}s; raise MUSE2API_{kind.upper()}_TIMEOUT"
        )

    async def _reject_still(self, tab: _Tab, base: dict, prompt: str) -> str:
        """Raise when muse's reply says the attached video is a still picture:
        ``VideoLimitReached`` if it blames a video limit, else ``StillClip``. Returns the reply."""
        if SOUND_ONLY.search(prompt):
            return ""
        deadline = time.monotonic() + STILL_TEXT_WAIT
        while True:
            st: dict = {}
            with contextlib.suppress(asyncio.TimeoutError):
                st = await asyncio.wait_for(self._state(tab, base, check=False), STILL_TEXT_WAIT)
            text = st.get("lastText", "") if st.get("agentCount", 0) > base.get("agentCount", 0) else ""
            if STILL_CLIP.search(text):
                raise _still_error(text)
            if (text and not st.get("generating")) or time.monotonic() >= deadline:
                return text
            await asyncio.sleep(0.6)

    async def _download(self, tab: _Tab, att: dict, kind: str) -> MediaResult:
        if kind == "image":
            res = await tab.session.evaluate(
                dom.fetch_full_image(att["src"]), await_promise=True, timeout=60
            )
            if (res or {}).get("ok"):
                return MediaResult(
                    data=base64.b64decode(res["b64"]),
                    mime=res.get("mime") or "image/png",
                    kind=kind,
                    width=res.get("w") or None,
                    height=res.get("h") or None,
                )
            log.info(
                "%s full-size image not reached (%s), keeping the preview",
                tab.account_id,
                (res or {}).get("err"),
            )
        res = await tab.session.evaluate(
            dom.fetch_as_base64(att["src"]), await_promise=True, timeout=300
        )
        if not (res or {}).get("ok"):
            raise UpstreamError(f"failed to download generated {kind}: {(res or {}).get('err')}")
        mime = res.get("mime") or ("video/mp4" if kind == "video" else "image/png")
        data = base64.b64decode(res["b64"])
        if kind == "video" and mime in ("video/mp4", "video/quicktime") and not mp4_complete(data):
            # A cut-off download would be saved, marked done and handed back to every retry.
            raise UpstreamMediaLost(f"downloaded {kind} is incomplete ({len(data)} bytes, no moov)")
        return MediaResult(
            data=data,
            mime=mime,
            kind=kind,
            width=att.get("w") or None,
            height=att.get("h") or None,
        )

    async def _generate(
        self,
        account: Account,
        prompt: str,
        images: list[InputImage],
        kind: str,
        timeout: float,
        on_progress,
        cancel,
    ) -> MediaResult:
        tab, base = await self._prepare(account, prompt, images)
        try:
            deadline = time.monotonic() + timeout
            for _ in range(MAX_STALE_MEDIA):
                left = max(1.0, deadline - time.monotonic())
                att = await self._wait_media(tab, base, kind, left, on_progress, cancel)
                reply = ""
                if kind == "video":
                    reply = await self._reject_still(tab, base, prompt)
                res = await self._download(tab, att, kind)
                digest = hashlib.sha256(res.data).hexdigest()
                if digest not in self._media_digests:
                    self._remember_media(digest)
                    # muse does not always admit to a still picture: look at the file itself.
                    if (kind == "video" and not SOUND_ONLY.search(prompt)
                            and await asyncio.to_thread(is_still, res.data)):
                        raise _still_error(reply)
                    return res
                log.warning(
                    "%s %s matches one returned before (sha256 %s), waiting for the new one",
                    tab.account_id,
                    kind,
                    digest[:12],
                )
            raise UpstreamError(f"muse.ai kept returning an earlier {kind}; retrying on another account")
        except CDPError as exc:
            await self._close_tab(tab)
            raise UpstreamError(f"browser error: {exc}") from exc
        finally:
            await self._release(tab)

    def _remember_media(self, digest: str) -> None:
        self._media_digests[digest] = None
        while len(self._media_digests) > MEDIA_DIGEST_LIMIT:
            del self._media_digests[next(iter(self._media_digests))]

    async def generate_image(self, account: Account, req: ImageRequest) -> list[MediaResult]:
        prompt = self._media_prompt(req.prompt, "image", req.size)
        if req.reference_images:  # without this muse tends to describe the picture instead of editing it
            prompt = prompt.replace(
                "Generate an image", "Edit the attached image(s) and generate the edited image", 1)
        results = []
        for _ in range(max(1, req.n)):
            r = await self._generate(
                account,
                prompt,
                req.reference_images,
                "image",
                req.timeout,
                req.on_progress,
                req.cancel,
            )
            r.revised_prompt = req.prompt
            results.append(r)
        return results

    async def generate_video(self, account: Account, req: VideoRequest) -> MediaResult:
        prompt = self._media_prompt(req.prompt, "video", req.size, req.duration)
        images = [req.first_frame] if req.first_frame else []
        return await self._generate(
            account, prompt, images, "video", req.timeout, req.on_progress, req.cancel
        )

    # ------------------------------------------------------------ session
    async def renew_session(self, account: Account) -> SessionInfo:
        info = await muse.renew_session(account.cookies)
        # Force the tabs to pick up rotated cookies; a busy tab closes when its job ends.
        for tab in list(self._tabs.get(account.id, [])):
            if tab.busy:
                tab.stale = True
            else:
                await self._close_tab(tab)
        return info
