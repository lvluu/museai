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
