"""REVEAL_MEDIA hovers a poster-only video tile so muse mounts its <video> (2026-12 UI change)."""

from museai.drivers.browser import dom


def test_reveal_hovers_video_wrapper():
    js = dom.REVEAL_MEDIA
    assert "[data-hatch-video-wrapper]" in js
    assert "pointerenter" in js and "mouseover" in js


def test_reveal_still_scrolls_and_reports():
    js = dom.REVEAL_MEDIA
    assert "scrollIntoView" in js
    assert "querySelector('video')" in js


def test_poster_only_detects_unmounted_new_tile():
    from museai.drivers.browser.driver import _poster_only

    assert _poster_only([{"kind": "video", "old": False, "src": ""}], "video")
    assert not _poster_only([{"kind": "video", "old": True, "src": ""}], "video")
    assert not _poster_only([{"kind": "video", "old": False, "src": "blob:x"}], "video")
    assert not _poster_only([{"kind": "image", "old": False, "src": ""}], "video")
