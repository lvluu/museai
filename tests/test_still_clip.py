"""A still picture saved as an MP4 must fail the video job with muse's own reason."""

from __future__ import annotations

import asyncio

import pytest

from museai.config import Settings
from museai.drivers.browser import driver as drv_mod
from museai.drivers.browser.driver import STILL_CLIP, BrowserDriver, _Tab
from museai.errors import StillClip

# Replies muse.ai sent with a frozen clip, December 2026.
STILL_REPLIES = [
    "Here's your 8-second clip of the luzzu. True video generation isn't available for this account "
    "in its country or region, so this is a still-frame version with no rocking or ripple motion.",
    "Video generation isn\u2019t available in this region, so this verified 8-second clip holds the "
    "cliffs scene still with instrumental music.",
    "Native video generation is unavailable for your account in your country or region, so this is a "
    "labelled still-frame MP4 of Valletta.",
    "Here's your 10-second clip. Native video generation is at the 7-day limit, so this is a "
    "still-frame MP4 with no lip movement.",
    "As noted, it's assembled from a still frame because true video generation is unavailable.",
    "Here's the finished 8-second video file attached below \u2014 a labelled still-frame MP4, verified "
    "at exactly 8.000 seconds.",
    "Here is the 23-second still-scene version, with no lip movement.",
]
REAL_REPLIES = [
    "",
    "Here is your 8-second clip, with gentle waves and real motion in every second.",
    "Generated as real footage, not a still picture. The boat rocks and the water moves.",
    "Real generated footage, not a still-frame video.",
    "The camera holds still while the water moves.",
]


@pytest.mark.parametrize("text", STILL_REPLIES)
def test_still_reply_is_recognised(text):
    assert STILL_CLIP.search(text)


@pytest.mark.parametrize("text", REAL_REPLIES)
def test_real_clip_reply_passes(text):
    assert not STILL_CLIP.search(text)


def _reject(monkeypatch, states, prompt="a boat", base_count=0):
    drv = BrowserDriver(Settings())
    tab = _Tab(account_id="a", context_id="c", target_id="t", session=None)
    monkeypatch.setattr(drv_mod, "STILL_TEXT_WAIT", 2.0)
    it = iter(states)
    seen = []

    async def fake_state(_tab, *_a, **_k):
        seen.append(next(it))
        return seen[-1]

    monkeypatch.setattr(drv, "_state", fake_state)
    asyncio.run(drv._reject_still(tab, {"agentCount": base_count}, prompt))
    return len(seen)


def test_still_clip_fails_with_muses_reason(monkeypatch):
    with pytest.raises(StillClip, match="country or region"):
        _reject(monkeypatch, [{"agentCount": 1, "lastText": STILL_REPLIES[0]}])


def test_waits_for_the_reply_to_finish(monkeypatch):
    writing = {"agentCount": 1, "lastText": "Here's your 8-second clip", "generating": True}
    with pytest.raises(StillClip):
        _reject(monkeypatch, [writing, {"agentCount": 1, "lastText": STILL_REPLIES[1]}])


def test_real_clip_passes_on_the_first_look(monkeypatch):
    assert _reject(monkeypatch, [{"agentCount": 1, "lastText": REAL_REPLIES[1]}]) == 1


def test_reply_from_before_the_job_is_ignored(monkeypatch):
    old = {"agentCount": 3, "lastText": STILL_REPLIES[0]}
    new = {"agentCount": 4, "lastText": REAL_REPLIES[1]}
    assert _reject(monkeypatch, [old, new], base_count=3) == 2


@pytest.mark.parametrize("prompt", [
    'A plain still scene. Amy speaks this script exactly: "Hello."',
    "NO TEXT ON SCREEN. A music video clip.\n\nSOUND (most important): a complete, catchy song",
])
def test_sound_only_jobs_keep_a_still(monkeypatch, prompt):
    assert _reject(monkeypatch, [], prompt=prompt) == 0
