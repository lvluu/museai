"""A paused platform (X, 2026-12-25) is never queued: not by hand, not by the dashboard sync."""
import argparse
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

postq = SourceFileLoader("postq_cli", str(Path(__file__).parent.parent / "tools" / "postq" / "postq")).load_module()


def test_x_is_paused_by_hand():
    with pytest.raises(SystemExit, match="x is paused"):
        postq.enqueue(argparse.Namespace(platform="x"))


def test_dashboard_sync_leaves_x_out(monkeypatch):
    asked = []
    monkeypatch.setattr(postq, "cmd_episode", lambda a: asked.append(a.platforms))
    monkeypatch.setattr(postq, "retire_gone", lambda d: [])
    monkeypatch.setattr(postq, "retime", lambda d, now: [])
    feed = {"videos": [{"name": "a.mp4", "folder": "/tmp/a", "slot": 1, "open": ["youtube", "x", "tiktok"]},
                       {"name": "b.mp4", "folder": "/tmp/b", "slot": 1, "open": ["x"]}]}
    assert postq.sync_dashboard(fetch=lambda: feed) == ["a"]
    assert asked == [["youtube", "tiktok"]]
