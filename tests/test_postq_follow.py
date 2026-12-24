"""The postq popup's list is the dashboard's "Ready to post" list: one `open` list, computed by the dashboard."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

FOLLOW = Path(__file__).parent.parent / "tools" / "postq" / "ext" / "follow.js"


def test_dashboard_open_list_follows_channel_and_ticks(client, admin, settings):
    settings.post_dir.mkdir()
    (settings.post_dir / "healing-rain.mp4").write_bytes(b"video")
    (settings.post_dir / "travel-story-rome.mp4").write_bytes(b"video")
    videos = {v["name"]: v for v in client.get("/dashboard/posts", headers=admin).json()["videos"]}
    assert set(videos["healing-rain.mp4"]["open"]) == {"youtube", "facebook", "instagram"}
    assert set(videos["travel-story-rome.mp4"]["open"]) == {"youtube", "tiktok", "facebook", "instagram", "x", "threads"}
    v = client.post("/dashboard/posts/healing-rain.mp4", headers=admin, json={"platform": "facebook"}).json()["video"]
    assert set(v["open"]) == {"youtube", "instagram"}


def _follow(items, videos, now):
    js = f"const {{followDashboard}} = require({json.dumps(str(FOLLOW))});" \
         f"console.log(JSON.stringify(followDashboard({json.dumps(items)}, {json.dumps(videos)}, {now})));"
    return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)


def _item(iid, platform, name, **kw):
    return {"id": iid, "platform": platform, "video": {"name": name}, "schedule_at": "old", **kw}


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_popup_list_equals_the_dashboard_list():
    now = 1_795_000_000_000  # 2026-11-18
    soon = "2026-11-20T07:00:00+07:00"
    far = "2027-01-20T07:00:00+07:00"
    videos = [
        {"name": "a.mp4", "channel": "healing", "slot": "2026-11-20/1", "folder": "/f/a",
         "open": ["youtube", "instagram"], "schedule": {"youtube": soon, "facebook": soon}},
        {"name": "b.mp4", "channel": "healing", "slot": "2026-11-20/2", "folder": "/f/b",
         "open": ["youtube", "facebook", "instagram"], "schedule": {"facebook": soon}},
        {"name": "c.mp4", "channel": "healing", "slot": "2027-01-20/1", "folder": "/f/c",
         "open": ["facebook", "instagram"], "schedule": {"facebook": far}},
    ]
    items = [
        _item("b-meta", "meta", "b.mp4", targets=["facebook", "instagram"]),
        _item("a-meta", "meta", "a.mp4", targets=["facebook", "instagram"]),  # instagram still open
        _item("a-yt", "youtube", "a.mp4"),
        _item("a-yt2", "youtube", "a.mp4", auto=True),  # queued twice: the approved one is the card
        _item("a-x", "x", "a.mp4"),  # Healing has no X: not in its open list
        _item("gone-meta", "meta", "gone.mp4", targets=["facebook", "instagram"]),  # left the dashboard
    ]
    f = _follow(items, videos, now)
    assert [i["id"] for i in f["items"]] == ["a-meta", "a-yt2", "b-meta"]  # dashboard order
    assert f["items"][0]["schedule_at"] == soon  # the dashboard's slot time, not the queued one
    assert sorted(i["id"] for i in f["off"]) == ["a-x", "gone-meta"]
    assert [i["id"] for i in f["dups"]] == ["a-yt"]
    assert [(m["name"], m["platform"]) for m in f["missing"]] == [("b.mp4", "youtube"), ("c.mp4", "meta")]
    assert "29 days" in f["missing"][1]["why"]
    assert f["missing"][1]["wait"] == "2026-12-22" and "wait" not in f["missing"][0]  # panel: one summary line
    twice = _follow([], [videos[2], {**videos[2], "folder": "/f/c2"}], now)["missing"]
    assert len(twice) == 1  # two dashboard videos with one name: one row, not two


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_feed_without_open_lists_what_the_dashboard_shows_unticked():
    # A gateway started before the feed had `open`: the popup listed nothing at all.
    feed = {"platforms": [{"id": p} for p in ("youtube", "tiktok", "facebook", "instagram", "x", "threads")],
            "channels": [{"id": "healing", "platforms": ["youtube", "facebook", "instagram"]}],
            "videos": [{"name": "a.mp4", "channel": "healing", "posted": {"youtube": "2026-11-17"}},
                       {"name": "b.mp4", "channel": "chinese", "posted": {}, "open": ["x"]}]}
    js = f"const {{dashboardVideos}} = require({json.dumps(str(FOLLOW))});" \
         f"console.log(JSON.stringify(dashboardVideos({json.dumps(feed)})));"
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert [v["open"] for v in out] == [["facebook", "instagram"], ["x"]]
    items = [_item("a-meta", "meta", "a.mp4", targets=["facebook", "instagram"]), _item("a-yt", "youtube", "a.mp4")]
    assert [i["id"] for i in _follow(items, out, 0)["items"]] == ["a-meta"]


def _today(feed, now):
    js = f"const {{todayRows}} = require({json.dumps(str(FOLLOW))});" \
         f"console.log(JSON.stringify(todayRows({json.dumps(feed)}, 'chinese', Date.parse({json.dumps(now)}))));"
    return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)


def _slot(day, n, hhmm, video=None, gone=None):
    return {"key": f"{day}/{n}", "time": f"{day}T{hhmm}:00+07:00", "focus": f"{hhmm} kind {n}", "video": video,
            "gone": gone and {"name": gone, "title": ""}}


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_today_box_says_what_really_happened():
    # 2026-12-24 17:00: the 20:30 post (only scheduled) read "posted", and 18:30 read "to make" although the
    # dashboard books nothing before the channel's last posted slot.
    day = "2026-12-24"
    feed = {"calendar": {"chinese": [
        {"date": day, "slots": [_slot(day, 1, "12:00", gone="tea.mp4"), _slot(day, 2, "18:30"), _slot(day, 3, "20:30", gone="juli.mp4")]},
    ]}, "videos": []}
    out = _today(feed, f"{day}T17:00:00+07:00")
    assert out["date"] == day
    assert [(r["time"], r["state"]) for r in out["rows"]] == [
        ("12:00", "posted ✓"), ("18:30", "free"), ("20:30", "scheduled ✓")]
    assert [r["state"] for r in _today(feed, f"{day}T21:00:00+07:00")["rows"]] == ["posted ✓", "posted ✓"]


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_today_box_tells_part_posted_ready_late_and_to_make_apart():
    day = "2026-12-25"
    feed = {"calendar": {"chinese": [
        {"date": day, "slots": [_slot(day, 1, "12:00", "late.mp4"), _slot(day, 2, "18:30", "cat.mp4"),
                                _slot(day, 3, "20:30", "full.mp4"), _slot(day, 4, "21:30", "done.mp4"), _slot(day, 5, "22:30")]},
    ]}, "videos": [
        {"name": "late.mp4", "posted": {}, "open": ["youtube"]},
        {"name": "cat.mp4", "posted": {"tiktok": 1}, "open": ["youtube", "facebook"]},
        {"name": "full.mp4", "posted": {}, "open": ["youtube"]},
        {"name": "done.mp4", "posted": {"youtube": 1}, "open": []},
    ]}
    rows = _today(feed, f"{day}T17:00:00+07:00")["rows"]
    assert [r["state"] for r in rows] == ["late, not posted", "partly scheduled", "ready", "scheduled ✓", "to make"]
    assert rows[1]["text"] == "cat.mp4 · still open: youtube, facebook"
    assert rows[4]["text"] == "kind 5"  # the time is not printed twice


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_a_video_without_a_slot_is_not_called_not_queued_yet():
    v = {"name": "green-vault.mp4", "channel": "chinese", "slot": None, "folder": None, "open": ["facebook"]}
    (row,) = _follow([], [v], 0)["missing"]
    assert not row["slot"] and row["why"] == "no slot for this kind in the channel's plan"
