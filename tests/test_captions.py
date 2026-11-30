import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "captions", ROOT / ".claude/skills/social-captions/scripts/captions.py"
)
captions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(captions)

GOOD = {
    "youtube": "Tập 18 | Quán hết chỗ? Nói câu này để ngồi chung bàn ☕\n\n"
    "Học câu tiếng Trung xin ngồi chung bàn.\n\n#hoctiengtrung #tiengtrung #Shorts",
    "tiktok": "Quán hết chỗ? Nói câu này là được ngồi chung bàn ☕\n#hoctiengtrung #tiengtrung",
    "facebook": "Quán hết chỗ? Nói câu này là được ngồi chung bàn ☕\nLưu lại để dùng nhé!",
    "instagram": "Quán hết chỗ? Nói câu này ☕\n#hoctiengtrung #tiengtrung #learnchinese",
    "x": "Quán hết chỗ? Nói 这里有人吗？☕ #hoctiengtrung",
    "threads": "Quán hết chỗ thì nói gì? 这里有人吗？ Bạn đã thử chưa? #hoctiengtrung",
}


def test_x_length_weights():
    assert captions.x_length("hello") == 5
    assert captions.x_length("这里") == 4
    assert captions.x_length("ế") == 2  # Vietnamese letters in U+1E00-1EFF count 2
    assert captions.x_length("👍🏽") == 2
    assert captions.x_length("see https://example.com/a/very/long/path") == 4 + 23


def test_good_captions_pass(tmp_path):
    errors, _, lines = captions.check(GOOD)
    assert errors == [] and len(lines) == 6
    f = tmp_path / "c.json"
    f.write_text(json.dumps(GOOD, ensure_ascii=False))
    assert captions.main(["check", str(f)]) == 0


def test_hard_limits_fail():
    bad = {
        **GOOD,
        "x": "a" * 281,
        "instagram": "hook " + " ".join(f"#t{i}" for i in range(6)),
        "threads": "hook #one #two",
        "youtube": "t" * 101 + "\n\ndesc #Shorts",
        "myspace": "x",
    }
    del bad["tiktok"]
    errors, _, _ = captions.check(bad)
    text = "\n".join(errors)
    for needle in ("x: 281", "instagram: 6 hashtags", "threads: 2 hashtags", "title is 101",
                   "tiktok: missing", "myspace: unknown"):
        assert needle in text


WIDE_DESC = (
    "Hồi nhỏ, mùa hè nào tôi cũng ở trong khoảng sân của bà ngoại. Bà không giảng giải điều gì, "
    "chỉ lặng lẽ tưới cây, phơi chăn, để phần tôi bát chè. Lớn rồi mới hiểu: 温柔是一种力量 "
    "(wēnróu shì yì zhǒng lìliàng) — dịu dàng là một loại sức mạnh.\n"
    "Truyện tiếng Trung có pinyin và phụ đề tiếng Việt.\n"
    "Ai là người đã dạy bạn dịu dàng mà không cần nói?\n\n#hoctiengtrung #truyentiengtrung"
)


def test_wide_rejects_episode_prefix_shorts_and_quiz():
    bad = {**GOOD, "facebook": "Tập 08 | Về nhà bà ngoại\nComment câu trả lời của bạn bên dưới nhé!"}
    errors, _, _ = captions.check(bad, wide=True)
    text = "\n".join(errors)
    for needle in ("youtube: drop the 'Tập NN |'", "facebook: drop the 'Tập NN |'", "facebook: comment-quiz",
                   "youtube: #Shorts on a 16:9", "youtube: description"):
        assert needle in text
    assert captions.check(GOOD)[0] == []  # 9:16 shorts keep their numbered title


def test_wide_deep_caption_passes(tmp_path):
    good = {**GOOD, "youtube": "Bà ngoại chưa từng nói thương con, nhưng cả khoảng sân đều nói 🌿\n\n" + WIDE_DESC}
    errors, warnings, _ = captions.check(good, wide=True)
    assert errors == [] and not any("#Shorts" in w for w in warnings)
    f = tmp_path / "c.json"
    f.write_text(json.dumps(good, ensure_ascii=False))
    assert captions.main(["check", str(f), "--wide"]) == 0
