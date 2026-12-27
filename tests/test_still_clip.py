"""A still picture saved as an MP4 must fail the video job with muse's own reason."""

from __future__ import annotations

import asyncio
import shutil
import subprocess

import pytest

from museai.accounts.model import Account
from museai.config import Settings
from museai.core import media
from museai.drivers.base import MediaResult
from museai.drivers.browser import driver as drv_mod
from museai.drivers.browser.driver import STILL_CLIP, VIDEO_LIMIT, BrowserDriver, _Tab
from museai.errors import StillClip, VideoLimitReached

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
# Still pictures sent because a video limit is used up, 2026-12-27.
LIMIT_STILL_REPLIES = [
    "Generated video hit its weekly limit, so this is a still-image fallback",
    "The weekly video limit blocked the fully generated version, so this is a still-frame draft only",
    "Generated video hit its hourly limit, so this is a still-image fallback",
    "Native video generation is at the 7-day limit, so this is a still-frame MP4 with no lip movement.",
]
LIMIT_TEXT_REPLY = (
    "The video cannot be made now because the weekly video generation limit has been reached"
)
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


@pytest.mark.parametrize("text", LIMIT_STILL_REPLIES)
def test_still_clip_from_a_video_limit_is_a_limit(monkeypatch, text):
    with pytest.raises(VideoLimitReached):
        _reject(monkeypatch, [{"agentCount": 1, "lastText": text}])


def test_video_generation_limit_text_is_a_limit():
    assert VIDEO_LIMIT.search(LIMIT_TEXT_REPLY)


def test_real_clip_that_mentions_a_limit_passes(monkeypatch):
    text = "Here is your clip. Note the weekly video limit is close."
    assert _reject(monkeypatch, [{"agentCount": 1, "lastText": text}]) == 1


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


def test_text_only_video_generation_limit_is_a_limit(monkeypatch):
    drv = BrowserDriver(Settings())

    class Session:
        async def evaluate(self, *_a, **_k):
            return []

    tab = _Tab(account_id="a", context_id="c", target_id="t", session=Session())
    for name, value in (("TEXT_ONLY_GRACE", 0.0), ("MEDIA_NUDGES", 0), ("REVEAL_WAIT", 0.0)):
        monkeypatch.setattr(drv_mod, name, value)

    async def fake_state(_tab, *_a, **_k):
        return {"agentCount": 1, "lastText": LIMIT_TEXT_REPLY}

    monkeypatch.setattr(drv, "_state", fake_state)
    with pytest.raises(VideoLimitReached):
        asyncio.run(drv._wait_media(tab, {"agentCount": 0}, "video", 30.0, None, None))


def _generate(monkeypatch, prompt, still, reply=""):
    drv = BrowserDriver(Settings())
    tab = _Tab(account_id="a", context_id="c", target_id="t", session=None)

    async def prepare(*_a, **_k):
        return tab, {"agentCount": 0}

    async def nothing(*_a, **_k):
        return {"src": "blob:1", "kind": "video"}

    async def reject(*_a, **_k):
        return reply

    async def download(*_a, **_k):
        return MediaResult(data=b"clip", mime="video/mp4", kind="video")

    for name, fake in (("_prepare", prepare), ("_wait_media", nothing), ("_reject_still", reject),
                       ("_download", download), ("_release", nothing)):
        monkeypatch.setattr(drv, name, fake)
    monkeypatch.setattr(drv_mod, "is_still", lambda _data: still)
    account = Account(id="a")
    return asyncio.run(drv._generate(account, prompt, [], "video", 30.0, None, None))


def test_silent_still_file_is_not_a_finished_video(monkeypatch):
    with pytest.raises(StillClip):
        _generate(monkeypatch, "a boat", still=True, reply="Here is your clip.")


def test_still_file_with_a_limit_in_the_reply_is_a_limit(monkeypatch):
    with pytest.raises(VideoLimitReached):
        _generate(monkeypatch, "a boat", still=True, reply="Your weekly limit is used up.")


def test_moving_file_is_returned(monkeypatch):
    assert _generate(monkeypatch, "a boat", still=False).data == b"clip"


def test_sound_only_job_keeps_its_still_file(monkeypatch):
    assert _generate(monkeypatch, "A plain still scene.", still=True).data == b"clip"


def _frame(dots=(), level=100):
    px = bytearray([level]) * 1024
    for i in dots:
        px[i] = 250
    return bytes(px)


def test_motion_ignores_grain_and_light_but_sees_movement():
    still = _frame(range(0, 100))
    grain = bytes(v + (i % 3) - 1 for i, v in enumerate(still))
    brighter = bytes(min(255, v + 5) for v in still)
    moved = _frame(range(500, 600))
    mean, strong = media.motion([still, grain, brighter])
    assert mean < media.STILL_MEAN and strong < media.STILL_STRONG
    mean, strong = media.motion([still, grain, moved])
    assert mean > media.STILL_MEAN and strong > media.STILL_STRONG


def test_small_strong_movement_counts():
    """A lone dancer in a wide static shot barely moves the mean."""
    mean, strong = media.motion([_frame(range(0, 10)), _frame(range(500, 510))])
    assert mean < media.STILL_MEAN + 1 and strong > media.STILL_STRONG


def test_unreadable_video_is_not_called_still():
    assert media.is_still(b"not a video") is False


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
@pytest.mark.parametrize(("source", "still"), [
    ("color=c=gray:s=320x576:d=2,noise=alls=12:allf=t", True),
    ("testsrc2=s=320x576:d=2", False),
])
def test_real_files(tmp_path, source, still):
    out = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, "-pix_fmt", "yuv420p",
                    str(out)], check=True)
    assert media.is_still(out.read_bytes()) is still
