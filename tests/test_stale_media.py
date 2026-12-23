"""A new thread that still shows the previous thread's video must not return that video."""

from __future__ import annotations

import asyncio

import pytest

from museai.config import Settings
from museai.drivers.base import MediaResult
from museai.drivers.browser.driver import MAX_STALE_MEDIA, BrowserDriver, _Tab
from museai.errors import UpstreamError


def test_wait_media_skips_media_returned_before(monkeypatch):
    drv = BrowserDriver(Settings())
    tab = _Tab(account_id="a", context_id="c", target_id="t", session=None)
    tab.media_srcs.add("old.mp4")
    old = {"src": "old.mp4", "kind": "video"}
    new = {"src": "new.mp4", "kind": "video"}
    # Base snapshot taken before the old thread's DOM rendered; the old video then
    # appears on /thread/new, and only later the new one.
    states = iter([{"attachments": [old]}, {"attachments": [old]}, {"attachments": [old, new]}])

    async def fake_state(_tab, *_a, **_k):
        return next(states)

    monkeypatch.setattr(drv, "_state", fake_state)
    got = asyncio.run(drv._wait_media(tab, {"attachments": []}, "video", 30, None, None))
    assert got == new
    assert tab.media_srcs == {"old.mp4", "new.mp4"}


def test_wait_media_skips_attachments_marked_old(monkeypatch):
    """muse remounts an old clip under a new URL, so the src alone cannot tell it apart."""
    drv = BrowserDriver(Settings())
    tab = _Tab(account_id="a", context_id="c", target_id="t", session=None)
    old = {"src": "fresh-url-for-old-clip.mp4", "kind": "video", "old": True}
    new = {"src": "new.mp4", "kind": "video"}
    states = iter([{"attachments": [old]}, {"attachments": [old, new]}])

    async def fake_state(_tab, *_a, **_k):
        return next(states)

    monkeypatch.setattr(drv, "_state", fake_state)
    got = asyncio.run(drv._wait_media(tab, {"attachments": []}, "video", 30, None, None))
    assert got == new


def _media_driver(monkeypatch, payloads):
    drv = BrowserDriver(Settings())
    tab = _Tab(account_id="a", context_id="c", target_id="t", session=None)
    downloads = iter(payloads)

    async def fake_prepare(*_a):
        return tab, {"attachments": []}

    async def fake_wait(*_a):
        return {"src": "x.mp4", "kind": "video"}

    async def fake_download(_tab, _att, kind):
        return MediaResult(data=next(downloads), mime="video/mp4", kind=kind)

    async def fake_state(_tab, *_a, **_k):
        return {"agentCount": 1, "lastText": "Here is your clip."}

    async def fake_release(_tab):
        pass

    monkeypatch.setattr(drv, "_prepare", fake_prepare)
    monkeypatch.setattr(drv, "_wait_media", fake_wait)
    monkeypatch.setattr(drv, "_download", fake_download)
    monkeypatch.setattr(drv, "_state", fake_state)
    monkeypatch.setattr(drv, "_release", fake_release)
    return drv


def _gen(drv):
    return asyncio.run(drv._generate(None, "p", [], "video", 30, None, None))


def test_generate_skips_bytes_returned_before(monkeypatch):
    drv = _media_driver(monkeypatch, [b"clip-1", b"clip-1", b"clip-2"])
    assert _gen(drv).data == b"clip-1"
    # A retake that first gets the earlier clip back keeps waiting for the new one.
    assert _gen(drv).data == b"clip-2"


def test_generate_gives_up_when_only_old_bytes_come_back(monkeypatch):
    drv = _media_driver(monkeypatch, [b"clip-1"] * (MAX_STALE_MEDIA + 1))
    _gen(drv)
    with pytest.raises(UpstreamError):
        _gen(drv)
