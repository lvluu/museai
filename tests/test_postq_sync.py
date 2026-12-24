"""postq's dashboard sync: every open dashboard video gets a queue item, nothing else does."""
import argparse
from datetime import datetime, timedelta, timezone
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

postq = SourceFileLoader("postq_cli", str(Path(__file__).parent.parent / "tools" / "postq" / "postq")).load_module()


def _feed(tmp_path, videos):
    return lambda: {"folder": str(tmp_path), "videos": videos}


def _video(tmp_path, name, **kw):
    d = tmp_path / f"Healing 01 · Mon 16-11 18h30 · {name}"
    d.mkdir()
    (d / ".museai-post").write_text("")
    (d / name).write_bytes(b"x")
    return {"name": name, "folder": str(d), "slot": "2026-11-16T18:30", "channel": "healing", "posted": {},
            "open": ["youtube", "facebook", "instagram"], "schedule": {}, **kw}


def _run(monkeypatch, tmp_path, videos):
    calls = []
    monkeypatch.setattr(postq, "cmd_episode", lambda a: calls.append(a))
    postq.sync_dashboard(now=datetime(2026, 11, 16, tzinfo=timezone.utc), fetch=_feed(tmp_path, videos))
    return calls


def test_queues_only_the_dashboard_open_list(monkeypatch, tmp_path):
    # The dashboard's `open` list decides: postq keeps no second copy of the channel's platforms.
    v = _video(tmp_path, "a.mp4", posted={"youtube": True}, open=["facebook", "instagram"])
    (call,) = _run(monkeypatch, tmp_path, [v])
    assert call.platforms == ["meta"]


def test_threads_has_no_queue(monkeypatch, tmp_path):
    v = _video(tmp_path, "a.mp4", open=["tiktok", "instagram", "threads"])
    (call,) = _run(monkeypatch, tmp_path, [v])
    assert call.platforms == ["tiktok", "meta"]


def test_meta_waits_until_inside_29_days(monkeypatch, tmp_path):
    far = (datetime(2026, 11, 16) + timedelta(days=40)).isoformat()
    v = _video(tmp_path, "a.mp4", schedule={"facebook": far + "+00:00"})
    (call,) = _run(monkeypatch, tmp_path, [v])
    assert call.platforms == ["youtube"]


def test_fully_posted_or_unknown_video_queues_nothing(monkeypatch, tmp_path):
    v = _video(tmp_path, "a.mp4", posted={"youtube": True, "facebook": True, "instagram": True}, open=[])
    lone = {**_video(tmp_path, "b.mp4"), "name": "ghost.mp4", "folder": None}
    assert _run(monkeypatch, tmp_path, [v, lone]) == []


def _queued(root, iid, source, platform="youtube", **kw):
    item = {"id": iid, "platform": platform, "account": "A", "source": str(source),
            "video": {"file": f"{iid}-video.mp4"}, "cover": None, **kw}
    (root / f"{iid}.json").write_text(postq.json.dumps(item))
    (root / f"{iid}-video.mp4").write_bytes(b"x")


def test_renamed_folder_retires_the_old_item(monkeypatch, tmp_path):
    root = tmp_path / "queue"
    root.mkdir()
    monkeypatch.setattr(postq, "ROOT", root)
    monkeypatch.setattr(postq, "DONE", root / "done")
    new = tmp_path / "Chinese 06 · Tue 24-11 12h00 · Ep 3" / "Ep 3.mp4"
    new.parent.mkdir()
    new.write_bytes(b"x")
    kept = tmp_path / "Chinese 07 · other" / "Ep 3.mp4"  # still on disk: a different folder, not a rename
    kept.parent.mkdir()
    kept.write_bytes(b"x")
    gone = tmp_path / "Chinese 10 · Thu 26-11 12h00 · Ep 3" / "Ep 3.mp4"
    _queued(root, "old", gone)
    _queued(root, "meta", gone, platform="meta")
    _queued(root, "uploading", gone, video_id="v1")
    _queued(root, "other", kept)
    assert postq.retire_renamed(str(new), "youtube", "A") == ["old"]
    done = postq.json.loads((root / "done" / "old.json").read_text())
    assert done["status"] == "superseded" and done["superseded_by"] == str(new)
    assert (root / "done" / "old-video.mp4").is_file()
    assert sorted(p.stem for p in root.glob("*.json")) == ["meta", "other", "uploading"]


def test_feed_without_open_queues_the_unticked_channel_platforms(monkeypatch, tmp_path):
    # A gateway started before the feed had `open`: sync queued nothing at all.
    v = _video(tmp_path, "a.mp4", posted={"youtube": True})
    del v["open"]
    calls = []
    monkeypatch.setattr(postq, "cmd_episode", lambda a: calls.append(a))
    feed = {"videos": [v], "channels": [{"id": "healing", "platforms": ["youtube", "facebook", "instagram"]}]}
    postq.sync_dashboard(now=datetime(2026, 11, 16, tzinfo=timezone.utc), fetch=lambda: feed)
    assert [c.platforms for c in calls] == [["meta"]]


def test_items_of_trashed_folders_off_the_dashboard_are_archived(monkeypatch, tmp_path):
    root = tmp_path / "queue"
    root.mkdir()
    monkeypatch.setattr(postq, "ROOT", root)
    monkeypatch.setattr(postq, "DONE", root / "done")
    here = tmp_path / "Chinese 01 · Fri 11-12 12h00 · Tea" / "Tea.mp4"
    here.parent.mkdir()
    here.write_bytes(b"x")
    trashed = tmp_path / "Chinese 01 · Fri 20-11 12h00 · Noodles" / "Noodles.mp4"
    for iid, src in [("gone", trashed), ("uploading", trashed), ("live", here), ("renamed", trashed.with_name("Tea.mp4"))]:
        _queued(root, iid, src, video={"file": f"{iid}-video.mp4", "name": Path(src).name},
                **({"video_id": "v1"} if iid == "uploading" else {}))
    assert postq.retire_gone({}) == []  # no video list in the answer: nothing moves
    assert postq.retire_gone({"videos": [{"name": "Tea.mp4"}]}) == ["gone"]
    assert postq.json.loads((root / "done" / "gone.json").read_text())["status"] == "gone"
    assert (root / "done" / "gone-video.mp4").is_file()
    assert sorted(p.stem for p in root.glob("*.json")) == ["live", "renamed", "uploading"]


def test_items_of_videos_done_on_the_dashboard_are_archived_while_the_file_stays(monkeypatch, tmp_path):
    # Done trashes the Desktop folder; a symlink into ~/dev/museai-renders leaves the file: its items
    # stayed hidden in the queue for good ("hidden: 5 queue item(s) not on the dashboard").
    root = tmp_path / "queue"
    root.mkdir()
    monkeypatch.setattr(postq, "ROOT", root)
    monkeypatch.setattr(postq, "DONE", root / "done")
    src = tmp_path / "Travel 01 · Tue 15-12 07h00 · bled" / "bled.mp4"
    src.parent.mkdir()
    src.write_bytes(b"x")
    for iid, kw in [("x", {}), ("uploaded", {"video_id": "v1"}), ("claimed", {}), ("again", {})]:
        name = "again.mp4" if iid == "again" else "bled.mp4"
        _queued(root, iid, src, video={"file": f"{iid}-video.mp4", "name": name}, **kw)
    (root / "claimed.claim").write_text("")
    feed = {"videos": [{"name": "again.mp4"}], "done": ["bled.mp4", "again.mp4"]}
    assert sorted(postq.retire_gone(feed)) == ["uploaded", "x"]
    # claimed: being uploaded now; again: the same name delivered again, a new video on the dashboard
    assert sorted(p.stem for p in root.glob("*.json")) == ["again", "claimed"]


def test_second_sync_skips_while_one_runs(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(postq, "ROOT", tmp_path)
    calls = []
    monkeypatch.setattr(postq, "sync_dashboard", lambda: calls.append(1) or [])
    with postq.sync_lock() as first:
        assert first
        postq.cmd_sync(None)
    assert calls == []
    assert "skipped" in capsys.readouterr().out
    postq.cmd_sync(None)
    assert calls == [1]


def test_one_queue_item_per_video(monkeypatch, tmp_path):
    """Same platform, account and file name = one video: the popup must never show it twice."""
    root = tmp_path / "queue"
    root.mkdir()
    monkeypatch.setattr(postq, "ROOT", root)
    monkeypatch.setattr(postq, "DONE", root / "done")
    a = tmp_path / "Chinese 01 · Fri 20-11 12h00 · Ep 1" / "Ep 1.mp4"
    b = tmp_path / "Chinese 04 · Tue 24-11 12h00 · Ep 1" / "Ep 1.mp4"
    _queued(root, "1-old", a, platform="meta")
    _queued(root, "2-approved", b, platform="meta", auto=True)
    _queued(root, "3-again", a, platform="meta")
    _queued(root, "4-yt", a)  # another platform: its own card
    assert sorted(postq.retire_duplicates()) == ["1-old", "3-again"]
    assert sorted(p.stem for p in root.glob("*.json")) == ["2-approved", "4-yt"]
    done = postq.json.loads((root / "done" / "3-again.json").read_text())
    assert done["status"] == "duplicate" and done["duplicate_of"] == "2-approved"
    assert postq.retire_duplicates() == []
    # enqueue (under its lock) refuses the same video from another folder
    with pytest.raises(SystemExit, match="already queued"):
        postq._enqueue(argparse.Namespace(platform="meta", account="A"), "", [], None, str(tmp_path / "x" / "Ep 1.mp4"))


def test_enqueue_gives_a_queued_item_its_missing_cover(monkeypatch, tmp_path):
    """TikTok items queued before they carried covers posted with TikTok's default frame (no Edit cover step)."""
    root = tmp_path / "queue"
    root.mkdir()
    monkeypatch.setattr(postq, "ROOT", root)
    monkeypatch.setattr(postq, "DONE", root / "done")
    src = tmp_path / "Chinese 01 · Sun 13-12 18h30 · Ep 1" / "Ep 1.mp4"
    cover = tmp_path / "Ep 1 - thumbnail 9x16.jpg"
    cover.write_bytes(b"jpg")
    _queued(root, "1-tt", src, platform="tiktok")
    _queued(root, "2-claimed", tmp_path / "Ep 2.mp4", platform="tiktok", claimed="now")
    ns = argparse.Namespace(platform="tiktok", account="A", cover=str(cover))
    with pytest.raises(SystemExit, match="cover added"):
        postq._enqueue(ns, "", [], None, str(src))
    item = postq.json.loads((root / "1-tt.json").read_text())
    assert item["cover"]["name"] == cover.name and (root / item["cover"]["file"]).read_bytes() == b"jpg"
    # one being posted right now keeps what it has
    with pytest.raises(SystemExit, match="already queued for tiktok: "):
        postq._enqueue(ns, "", [], None, str(tmp_path / "Ep 2.mp4"))
    assert postq.json.loads((root / "2-claimed.json").read_text())["cover"] is None


def test_test_apps_never_sync_the_live_postq_queue(settings, monkeypatch):
    """A test app must not start `postq sync`: it writes the real queue, from whatever checkout runs the tests."""
    from fastapi.testclient import TestClient

    from museai.api.routes import hands
    from museai.app import create_app
    from museai.drivers.mock import MockDriver

    started = []

    async def loop(*a, **kw):
        started.append(1)

    monkeypatch.setattr(hands, "postq_sync_loop", loop)
    with TestClient(create_app(settings, MockDriver(delay=0))):
        pass
    assert not started
    settings.postq_sync = True
    with TestClient(create_app(settings, MockDriver(delay=0))):
        pass
    assert started == [1] or not hands.POSTQ.is_file()


def test_pending_items_carry_the_queued_files_real_size(monkeypatch, tmp_path):
    # A cover re-rendered while sync copied it: the item recorded a size its queued file does not have,
    # and the extension's ranged transfer broke at byte 0.
    monkeypatch.setattr(postq, "ROOT", tmp_path)
    (tmp_path / "a-cover.jpg").write_bytes(b"x" * 10)
    (tmp_path / "a.json").write_text('{"id": "a", "platform": "youtube", "cover": {"file": "a-cover.jpg", "size": 99}}')
    assert [i["cover"]["size"] for i in postq.pending()] == [10]


def test_meta_queues_the_targets_an_earlier_post_left_out(monkeypatch, tmp_path):
    """An Instagram-only post leaves Facebook open on the dashboard: sync must queue Facebook, not skip."""
    root = tmp_path / "queue"
    (root / "done").mkdir(parents=True)
    monkeypatch.setattr(postq, "ROOT", root)
    monkeypatch.setattr(postq, "DONE", root / "done")
    src = tmp_path / "Healing 01 · Tue 15-12 19h00 · h" / "h.mp4"
    src.parent.mkdir()
    src.write_bytes(b"mp4")
    ig = {"id": "0-ig", "platform": "meta", "targets": ["instagram"], "account": "A", "source": str(src),
          "status": "scheduled"}
    (root / "done" / "0-ig.json").write_text(postq.json.dumps(ig))
    ns = argparse.Namespace(platform="meta", targets=["facebook", "instagram"], account="A", file=str(src),
                            cover=None, title="", caption_ig="ig text", asset=None, playlist=None, related=None,
                            channel=None, visibility="public", tz="UTC", made_for_kids=False, dry_run=False,
                            auto=False, now=False)
    monkeypatch.setattr(postq, "auto_blocked", lambda: False)
    postq._enqueue(ns, "fb text", [], None, str(src))
    (item,) = [postq.json.loads(p.read_text()) for p in root.glob("*.json")]
    assert item["targets"] == ["facebook"] and item["caption"] == "fb text" and item["caption_ig"] is None
    # both targets covered now: nothing more
    ns.targets = ["facebook", "instagram"]
    with pytest.raises(SystemExit, match="already queued"):
        postq._enqueue(ns, "fb text", [], None, str(src))


def test_a_dateless_section_does_not_swallow_the_next_one():
    text = ("=== YouTube Shorts  Tue 15-12 19:00 ===\nyt\n\n=== TikTok ===\ntt\n\n"
            "=== Facebook Reels  Tue 15-12 19:00 ===\nfb\n\n=== Instagram Reels  Tue 15-12 19:00 ===\nig\n")
    s = postq.parse_captions(text)
    assert list(s) == ["YouTube Shorts", "Facebook Reels", "Instagram Reels"]
    assert s["Facebook Reels"] == ("Tue 15-12", "19:00", "fb")


def test_retime_moves_pending_items_to_the_dashboard_time(monkeypatch, tmp_path):
    # A slot that passed unposted moved on the dashboard: the queued item follows it. Items already
    # uploading and dashboard times in the past stay.
    import json
    monkeypatch.setattr(postq, "ROOT", tmp_path)
    now = datetime(2026, 12, 14, 3, 0, tzinfo=timezone.utc)
    def item(iid, name, platform, at, **kw):
        (tmp_path / f"{iid}.json").write_text(json.dumps({"id": iid, "platform": platform, "video": {"name": name},
                                                         "schedule_at": at, **kw}))
    item("a", "ep9.mp4", "youtube", "2026-12-03T18:30:00+07:00")
    item("b", "ep9.mp4", "meta", "2026-12-03T18:30:00+07:00")
    item("c", "ep9.mp4", "tiktok", "2026-12-03T18:30:00+07:00", video_id="123")
    item("d", "old.mp4", "youtube", "2026-12-03T18:30:00+07:00")
    feed = {"videos": [{"name": "ep9.mp4", "schedule": {"youtube": "2026-12-14T18:30:00+07:00",
                                                        "facebook": "2026-12-14T18:45:00+07:00",
                                                        "tiktok": "2026-12-14T18:30:00+07:00"}},
                       {"name": "old.mp4", "schedule": {"youtube": "2026-12-13T18:30:00+07:00"}}]}
    assert sorted(postq.retime(feed, now)) == ["a", "b"]
    at = {i: json.loads((tmp_path / f"{i}.json").read_text())["schedule_at"] for i in "abcd"}
    assert at == {"a": "2026-12-14T18:30:00+07:00", "b": "2026-12-14T18:45:00+07:00",
                  "c": "2026-12-03T18:30:00+07:00", "d": "2026-12-03T18:30:00+07:00"}
    assert postq.retime(feed, now) == []


@pytest.mark.parametrize("wide, youtube", [(True, "16x9"), (False, "9x16")])
def test_only_youtube_gets_a_horizontal_films_wide_cover(monkeypatch, tmp_path, wide, youtube):
    """TikTok and Meta got the 16:9 cover of horizontal Chinese episodes; they show covers upright."""
    d = tmp_path / "Chinese 03 · Fri 25-12 18h30 · ep"
    d.mkdir()
    for n in ("ep.mp4", "ep - thumbnail 9x16.jpg", "ep - thumbnail 16x9.jpg"):
        (d / n).write_bytes(b"x")
    (d / "captions.txt").write_text("".join(
        f"=== {n}  Fri 25-12 18:30 ===\nTitle\nCaption\n"
        for n in ("YouTube Shorts", "TikTok", "Facebook Reels", "Instagram Reels")))
    got = {}
    monkeypatch.setattr(postq, "COVERS_DIR", tmp_path / "covers")
    monkeypatch.setattr(postq, "is_wide", lambda v: wide)
    monkeypatch.setattr(postq, "dashboard_posted", lambda n: set())
    monkeypatch.setattr(postq, "channel_playlist", lambda *a: None)
    monkeypatch.setattr(postq, "enqueue", lambda ns: got.setdefault(ns.platform, Path(ns.cover).name))
    postq.cmd_episode(argparse.Namespace(dir=str(d), platforms=["youtube", "tiktok", "meta"],
                                         at="2026-12-25T18:30:00+07:00", related=None,
                                         dry_run=False, auto=False, no_render=True))
    assert got == {"youtube": f"ep - thumbnail {youtube}.jpg", "tiktok": "ep - thumbnail 9x16.jpg",
                   "meta": "ep - thumbnail 9x16.jpg"}


def test_enqueue_swaps_a_queued_items_cover_in_the_wrong_shape(monkeypatch, tmp_path):
    root = tmp_path / "queue"
    root.mkdir()
    monkeypatch.setattr(postq, "ROOT", root)
    monkeypatch.setattr(postq, "DONE", root / "done")
    src, cover = tmp_path / "ep.mp4", tmp_path / "ep - thumbnail 9x16.jpg"
    cover.write_bytes(b"tall")
    (root / "1-cover.jpg").write_bytes(b"wide")
    _queued(root, "1", src, platform="meta", cover={"file": "1-cover.jpg", "name": "ep - thumbnail 16x9.jpg", "size": 4})
    ns = argparse.Namespace(platform="meta", account="A", cover=str(cover))
    with pytest.raises(SystemExit, match="cover added"):
        postq._enqueue(ns, "", [], None, str(src))
    assert postq.json.loads((root / "1.json").read_text())["cover"]["name"] == cover.name
    assert (root / "1-cover.jpg").read_bytes() == b"tall"
    with pytest.raises(SystemExit, match="already queued for meta: "):  # right cover: left alone
        postq._enqueue(ns, "", [], None, str(src))


def test_serve_leaves_background_priority_and_survives_a_missing_taskpolicy(monkeypatch):
    calls = []
    monkeypatch.setattr(postq.sys, "platform", "darwin")
    monkeypatch.setattr(postq.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    postq.leave_background()
    assert calls == [["/usr/sbin/taskpolicy", "-B", "-p", str(postq.os.getpid())]]

    def missing(cmd, **kw):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(postq.subprocess, "run", missing)
    postq.leave_background()
    monkeypatch.setattr(postq.sys, "platform", "linux")
    monkeypatch.setattr(postq.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    postq.leave_background()
    assert len(calls) == 1
