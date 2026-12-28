"""The word ledger of the stroke-order series: no word is made twice (no network)."""

import importlib.util
import json
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1] / ".claude/skills/stroke-order"
spec = importlib.util.spec_from_file_location("ledger", SKILL / "scripts/ledger.py")
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)


@pytest.fixture
def files(tmp_path, monkeypatch):
    (tmp_path / "words").mkdir()
    (tmp_path / "scripts").mkdir()
    monkeypatch.setattr(ledger, "SKILL", tmp_path)
    monkeypatch.setattr(ledger, "LEDGER", tmp_path / "ledger.json")
    monkeypatch.setenv("STROKE_STATE", str(tmp_path / "state.json"))
    return tmp_path


@pytest.mark.parametrize(
    ("title", "word", "pinyin"),
    [
        ("How to write 很 /Hěn/ - Very | Cách viết từ 很 /Hěn/ - Rất |", "很", "hěn"),
        ("Cách viết từ Mẹ(妈妈) trong tiếng Trung #learnchinese", "妈妈", None),
        ("How to write 步bù in Chinese #shorts", "步", "bù"),
        ("How to write in 擦 /cā/ in Chinese", "擦", "cā"),
        ("Cách viết từ 零（Số không)", "零", None),
        ("Cách viết và đọc từ 办法 - Mỗi ngày một từ vựng tiếng Trung", "办法", None),
        ("How to 感/gǎn/ write in Chinese", "感", "gǎn"),
        ("How to wrie 影 /yǐng/ in Chinese", "影", "yǐng"),
        ("Chinese Vocabulary | 坐 /Zuò/ : sit", "坐", "zuò"),
        ("Từ vựng HSK4: 警察/Jǐngchá/ (Cảnh sát - police)", "警察", "jǐngchá"),
        ("How to write 读(dú) in Chinese", "读", "dú"),
        ("Tập 18 | Quán hết chỗ? 你好", None, None),
        ("How to teach your child to write in Chinese? 🖌️", None, None),
    ],
)
def test_parse_title(title, word, pinyin):
    assert ledger.parse_title(title) == (word, pinyin)


def test_simplified_and_traditional_are_one_word():
    assert ledger.norm("謝謝") == ledger.norm("谢谢")
    assert ledger.norm("學習") == "学习"
    rows = [{"key": "a", "word": "愛"}]
    assert ledger.duplicates("爱", rows=rows)
    assert not ledger.duplicates("好", rows=rows)


def test_part_of_a_word_is_only_a_warning():
    rows = [{"key": "a", "word": "留学生"}]
    assert not ledger.duplicates("学生", rows=rows)
    assert ledger.similar("学生", rows) == ["留学生"]


def test_merge_never_loses_a_row_or_a_correction():
    old = [
        {"key": "x", "word": "他", "title": "old", "state": "posted", "views": 1},
        {"key": "gone", "word": "猫", "state": "posted"},
    ]
    new = [{"key": "x", "word": "她", "title": "new", "state": "made", "views": None}]
    rows = {r["key"]: r for r in ledger.merge(old, new)}
    assert rows["gone"]["word"] == "猫"
    assert rows["x"] == {"key": "x", "word": "他", "title": "new", "state": "posted", "views": 1}


def test_a_made_word_is_taken_but_can_be_rendered_again(files):
    ledger.record({"word": "再见", "vi": "tạm biệt", "en": "goodbye"}, "zaijian")
    assert ledger.duplicates("再見")
    assert not ledger.duplicates("再见", "zaijian")
    assert ledger.duplicates("再见", "other-slug")
    assert ledger.main(["check", "再见"]) == 1
    assert ledger.main(["check", "北京"]) == 0


def test_word_files_count_before_any_scan(files):
    (files / "words/hao.json").write_text(json.dumps({"word": "好"}))
    assert ledger.duplicates("好")


def test_committed_ledger_holds_the_reference_video():
    rows = ledger.load(SKILL / "ledger.json")
    assert any(r.get("word") == "很" and r.get("id") == "7YV4U8QT8ro" for r in rows)
    assert len({r["key"] for r in rows}) == len(rows)


def test_queue_titles_outside_the_series_stay_out(files, monkeypatch):
    monkeypatch.setenv("POSTQ_DIR", str(files / "queue"))
    (files / "queue").mkdir()
    base = {"platform": "youtube", "account": "Chinese Everyday For Everyone", "status": "scheduled"}
    for i, title in enumerate(["Tập 99 | 你好", "Cách viết từ 书"]):
        (files / "queue" / f"{i}.json").write_text(json.dumps({**base, "id": str(i), "title": title}))
    assert [r["word"] for r in ledger.postq_rows()] == ["书"]
