"""Panda English films (English section): the right accounts, story off, own brand on; drama never goes out as Panda."""
import argparse
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

postq = SourceFileLoader("postq_cli", str(Path(__file__).parent.parent / "tools" / "postq" / "postq")).load_module()

CAPTIONS = "\n".join(f"=== {p}  Tue 26-01 20:00 ===\nTitle\n\nText\n" for p in
                     ("YouTube Shorts", "TikTok", "Facebook Reels", "Instagram Reels"))


def _episode(monkeypatch, tmp_path, name):
    d = tmp_path / f"English 01 · Tue 26-01 20h00 · {name}"
    d.mkdir()
    (d / f"{name}.mp4").write_bytes(b"v")
    (d / "captions.txt").write_text(CAPTIONS)
    got = {}
    monkeypatch.setattr(postq, "enqueue", lambda ns: got.setdefault(ns.platform, ns) and "id")
    monkeypatch.setattr(postq, "dashboard_posted", lambda n: set())
    postq.cmd_episode(argparse.Namespace(dir=str(d), platforms=["youtube", "meta", "tiktok"], at=None, related=None,
                                         dry_run=False, auto=False, now=False, no_render=True))
    return got


def test_panda_film_goes_to_its_own_accounts(monkeypatch, tmp_path):
    got = _episode(monkeypatch, tmp_path, "panda-i-think")
    assert {p: ns.account for p, ns in got.items()} == {
        "youtube": "Panda English", "meta": "Panda English", "tiktok": "panda_english_304"}
    assert got["meta"].asset == {"business_id": "1697407931764185", "asset_id": "425724337288852", "story": False}
    assert got["tiktok"].own_brand and not got["youtube"].own_brand


def test_drama_is_not_queued_as_panda(monkeypatch, tmp_path):
    with pytest.raises(SystemExit, match="only panda-"):
        _episode(monkeypatch, tmp_path, "me-0002-final")
