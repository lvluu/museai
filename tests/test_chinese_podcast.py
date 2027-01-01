"""chinese-podcast in 16:9 and 9:16 (no network, no fonts, no ffmpeg)."""

import argparse
import importlib.util
import json
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1] / ".claude/skills/chinese-podcast"
spec = importlib.util.spec_from_file_location("podcast", SKILL / "scripts/podcast.py")
podcast = importlib.util.module_from_spec(spec)
spec.loader.exec_module(podcast)


class Mono:
    """A font whose every letter is 10 px wide."""

    def getbbox(self, s):
        return 0, 0, 10 * len(s), 10


@pytest.fixture(autouse=True)
def wide_again():
    yield
    podcast.set_aspect("16:9")


def episode(tmp_path, **kw):
    (tmp_path / "episode.json").write_text(json.dumps({"lines": [], **kw}))
    podcast.ep_load(tmp_path)


def test_the_episode_decides_the_frame(tmp_path):
    episode(tmp_path)
    assert (podcast.W, podcast.H) == (1920, 1080)
    assert podcast.no_text().startswith("16:9 horizontal frame.")
    episode(tmp_path, aspect="9:16")
    assert (podcast.W, podcast.H) == (1080, 1920)
    assert podcast.no_text().startswith("9:16 vertical frame.")
    with pytest.raises(SystemExit):
        episode(tmp_path, aspect="4:5")


def test_a_vertical_line_takes_as_many_rows_as_it_needs(tmp_path):
    line = [(c, "") for c in "早上好，今天是十二月三十一号，星期四。"]
    assert len(podcast.ruby_rows(line, Mono(), Mono(), 110)) == 2  # 16:9 keeps its two rows
    episode(tmp_path, aspect="9:16")
    rows = ["".join(c for c, *_ in r) for r in podcast.ruby_rows(line, Mono(), Mono(), 110)]
    assert rows == ["早上好，", "今天是十二月三十一号，", "星期四。"]


def test_wrap_fills_the_lines_evenly():
    text = "Chào buổi sáng, hôm nay là ngày 31 tháng 12, Thứ Năm."
    assert podcast.wrap(Mono(), text, 1000) == [text]
    rows = podcast.wrap(Mono(), text, 480)
    assert " ".join(rows) == text and len(rows) == 2
    assert min(map(len, rows)) > 20


def test_the_crop_follows_the_subject():
    assert "iw*0.5-ow/2" in podcast.cover(1080, 1920)
    assert "crop=1080:1920:'max(0,min(iw-ow,iw*0.78-ow/2))'" in podcast.cover(1080, 1920, 0.78)


def test_a_clip_can_start_after_its_first_frame_snap():
    assert podcast.clip_input("s.mp4", 5.0, 6.0) == (["-t", "5.000", "-i", "s.mp4"], 1.0)
    assert podcast.clip_input("s.mp4", 5.0, 6.0, 0.5) == (["-ss", "0.50", "-t", "5.000", "-i", "s.mp4"], 1.0)
    inp, slow = podcast.clip_input("s.mp4", 6.0, 6.5, 0.5 + 1.0)  # what is left is shorter than the shot
    assert inp == ["-ss", "1.50", "-i", "s.mp4"] and slow == pytest.approx(1.2)


PLAN = [{"i": 0, "start": 0.0, "off": 3.2, "vo": 2.0, "end": 6.0}, {"i": 1, "start": 5.1, "off": 0.9, "vo": 2.0, "end": 12.0}]


def test_the_music_is_set_against_the_measured_voice(tmp_path, monkeypatch):
    music = tmp_path / "music.m4a"
    music.write_bytes(b"")
    monkeypatch.setattr(podcast, "lufs", lambda files, af="anull": -14.0 if files == [music] else -23.0)
    inp, fc = podcast.sound(tmp_path, PLAN, music, 5)
    assert inp.count("-i") == 3 and any(f.startswith("[7:a]") and "volume=-21.00dB" in f for f in fc)
    assert "adelay=6000|6000" in fc[1] and fc[1].startswith("[6:a]")
    assert "volume=7.00dB,alimiter" in fc[-1]
    assert "loudnorm" not in ";".join(fc)  # it raised the music alone to the voice's level


def test_a_film_without_music_keeps_its_voice(tmp_path, monkeypatch):
    monkeypatch.setattr(podcast, "lufs", lambda files, af="anull": -23.0)
    inp, fc = podcast.sound(tmp_path, PLAN, tmp_path / "none.m4a", 0)
    assert inp.count("-i") == 2 and fc[-1].startswith("[vs]volume=7.00dB")


def test_new_sound_needs_the_music_and_a_film_of_the_same_length(tmp_path, monkeypatch):
    (tmp_path / "episode.json").write_text(json.dumps({"lines": []}))
    monkeypatch.setattr(podcast, "plan", lambda d, ep: PLAN)
    monkeypatch.setattr(podcast, "dur", lambda p: 13.0)
    args = argparse.Namespace(dir=str(tmp_path), video="film.mp4", out=str(tmp_path / "n.mp4"), music=None)
    with pytest.raises(SystemExit, match="lose its music"):
        podcast.cmd_sound(args)
    (tmp_path / "music.m4a").write_bytes(b"")
    with pytest.raises(SystemExit, match="miss their captions"):
        podcast.cmd_sound(args)


def test_a_hook_episode_speaks_at_once_and_others_keep_the_date_card(tmp_path):
    lines = [{"zh": "一。", "vi": "a"}, {"zh": "二。", "vi": "b"}]
    (tmp_path / "vo").mkdir()
    (tmp_path / "vo/durations.json").write_text(json.dumps({"l00": 2.0, "l01": 2.0}))
    old, new = podcast.plan(tmp_path, {"lines": lines}), podcast.plan(tmp_path, {"lines": lines, "open": "hook"})
    assert old[0]["off"] == podcast.LEAD == 3.2
    assert new[0]["off"] < 0.5
    assert old[1]["start"] - new[1]["start"] == pytest.approx(podcast.LEAD - podcast.HOOK_LEAD)


prompts = {}


def stills(tmp_path, monkeypatch, lines):
    made = []

    def fake(prompt, out, key, ref=None):
        made.append((out.name, ref and ref.name))
        prompts[out.name] = prompt
        out.write_bytes(b"x")
        return True

    (tmp_path / "episode.json").write_text(json.dumps({"look": "water-dream", "lines": lines}))
    monkeypatch.setattr(podcast, "still", fake)
    monkeypatch.setattr(podcast, "muse_key", lambda: "k")
    with pytest.raises(SystemExit) as e:
        podcast.cmd_stills(argparse.Namespace(dir=str(tmp_path), j=1, only=None))
    return made, e.value.code


def test_a_still_waits_for_the_picture_it_refers_to(tmp_path, monkeypatch):
    made, rc = stills(tmp_path, monkeypatch, [{"shot": "a", "ref": 2}, {"shot": "b"}, {"shot": "c", "ref": 1}])
    assert made == [("s01.png", None), ("s02.png", "s01.png"), ("s00.png", "s02.png")] and rc == 0


def test_stills_that_refer_in_a_circle_stop(tmp_path, monkeypatch):
    made, rc = stills(tmp_path, monkeypatch, [{"shot": "a", "ref": 1}, {"shot": "b", "ref": 0}])
    assert made == [] and "circle" in rc


def test_a_line_can_have_its_own_look(tmp_path, monkeypatch):
    stills(tmp_path, monkeypatch, [{"shot": "a room", "look": "morning-cycle"}, {"shot": "a lake"}])
    assert "documentary" in prompts["s00.png"] and "still water" not in prompts["s00.png"]
    assert "still water" in prompts["s01.png"]
