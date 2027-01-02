"""The timeline of the long Chinese lesson, with made-up voice lengths (no network, no browser)."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1] / ".claude/skills/chinese-course"
spec = importlib.util.spec_from_file_location("course", SKILL / "scripts/course.py")
course = importlib.util.module_from_spec(spec)
spec.loader.exec_module(course)
# pypinyin is not a dependency of museai; the times do not depend on the spelling
real_pinyin = course.pinyin
course.pinyin = lambda zh, given=None: given or ["mā"] * len(course.HANZI.findall(zh))
FILES = sorted((SKILL / "lessons").glob("*.json"))
LISTEN = [p for p in FILES if json.loads(p.read_text()).get("kind") == "listen"]
LESSONS = [p for p in FILES if p not in LISTEN]


class FakeVoice:
    def dur(self, key):
        return 0.4 + 0.09 * len(key[1])


def built(path):
    lesson = json.loads(path.read_text())
    strokes = dict.fromkeys(course.writes(lesson), 6)
    return lesson, course.Build(lesson, FakeVoice(), False).run(strokes)


def test_vietnamese_is_as_fast_as_chinese():
    assert course.speed("vi", 0) == course.SPEED > 1.2
    assert course.speed("a", 0) == course.speed("a", -25) == course.speed("vi", -10) == course.speed("vi", 0, machine=False) == 1


def gives_away(x):
    """The words that only the right answer has and that the title shows while the viewer still has to guess."""
    words = lambda s: set(course.re.findall(r"\w+", s.lower()))  # noqa: E731
    return words(x["opts"][x["ans"]]) & words(x["title"]) - words(x["opts"][1 - x["ans"]]) - words(x["ask"])


def test_no_title_gives_the_answer_away():
    assert gives_away({"title": "Mất ví", "ask": "Cô ấy bị mất gì?", "opts": ["Ví tiền", "Điện thoại"], "ans": 0}) == {"ví"}
    every = [x for p in LESSONS for c in json.loads(p.read_text())["chapters"] for x in c.get("situations", [])]
    assert len(every) >= 40 and {x["title"]: w for x in every if (w := gives_away(x))} == {}


OUT_ABOVE_LIMIT = {"hsk1-03-pinyin-2", "hsk1-09-on-tap-1", "hsk1-15-o-dau", "hsk1-17-di-lai"}


@pytest.mark.parametrize("path", LESSONS, ids=lambda p: p.stem)
def test_lesson(path):
    lesson, b = built(path)
    assert course.problems(b) == []  # no two voices at once, no voice before the time to answer is up
    marks = [t for t, x in b.marks if isinstance(x, str) and x]
    assert marks[0] == 0 and len(marks) >= 3  # YouTube shows chapters only then
    assert all(y - x >= 10 for x, y in zip(marks, marks[1:], strict=False))
    games = sum(1 for s in b.scenes if s["k"] in ("pick", "order", "reply"))
    assert games == sum(len(c.get("phrases", [])) + len(c.get("games", [])) for c in lesson["chapters"])
    games += sum(len(s["asks"]) for s in b.scenes if s["k"] in ("drill", "board", "digits", "deal", "menu", "profile", "merge", "map", "clock", "calendar", "tree", "room"))
    games += sum(1 for s in b.scenes if s["k"] == "watch")  # one question for each situation
    # the points that the last scene speaks of are the points one can get
    top = max(int(n) for row in lesson["score"] for n in course.re.findall(r"\d+", row[0]))
    assert games + sum(len(s["items"]) for s in b.scenes if s["k"] == "quick") == top
    right = [s["ans"] for s in b.scenes if s["k"] in ("pick", "watch")]
    # Who always says A gets few points. Four films went out on YouTube just over the limit and stay as they are.
    limit = 3 / 4 if path.stem in OUT_ABOVE_LIMIT else 2 / 3
    assert max(map(right.count, (0, 1))) <= len(right) * limit
    title, _, text = lesson["youtube"].partition("\n")
    # a long title of the course drops "Trọn bộ" to stay under the 100 characters of YouTube
    assert ("Trọn bộ" in title or " | HSK 1 · Bài " in title) and len(title) <= 100 and "%%CHAPTERS%%" in text


def test_hundred_words():
    lesson, b = built(SKILL / "lessons/100-tu.json")
    words = course.entries(lesson)
    assert len(words) == len({w["zh"] for w in words}) == 100
    assert all(len(w["py"]) == len(w["zh"]) and w["vi"] and w["pic"] for w in words)
    ids = lesson["quick"]["ids"]
    assert len(ids) == len(set(ids)) == 20 and all(1 <= i <= 100 for i in ids)
    for c in lesson["chapters"]:
        for g in c["groups"]:
            asked = [g["words"][i - 1].split("|")[1] for i in g["drill"]["ask"]]
            # by ear only: two words of the group that sound the same (他, 她) cannot be asked
            assert g["drill"]["kind"] != "find" or all([w.split("|")[1] for w in g["words"]].count(p) == 1 for p in asked)
        for g in c["games"]:
            assert g["kind"] != "order" or sorted(g["ans"]) == list(range(len(g["tiles"])))
    assert 15 * 60 < b.t < 30 * 60


def test_numbers():
    assert course.number(4) == ("四", ["sì"]) and course.number(10) == ("十", ["shí"]) and course.number(100) == ("一百", ["yì", "bǎi"])
    assert course.number(16) == ("十六", ["shí", "liù"]) and course.number(20) == ("二十", ["èr", "shí"])
    assert course.number(47) == ("四十七", ["sì", "shí", "qī"])
    assert len({course.number(n)[0] for n in range(1, 101)}) == 100
    lesson, b = built(SKILL / "lessons/so-dem.json")
    (board,) = [s for s in b.scenes if s["k"] == "board"]
    assert len(board["cells"]) == 100 and [q["n"] for q in board["asks"]] == lesson["chapters"][1]["board"]["you"]
    said = {k[1]: a for a, _, k in b.clips if board["a"] <= a < board["z"]}
    assert all(said[course.number(q["n"])[0]] > q["c1"] for q in board["asks"])  # the viewer first, then the voice
    written = [x for s in b.scenes if s["k"] == "digits" for x in s["asks"]]
    assert len(written) == 15 and all(len(x["py"]) == len(x["zh"]) for x in written)
    for x in written:  # the digits on the screen are the number that the voice says
        whole, _, rest = x["zh"].partition("块")
        n = 120 if whole == "一百二" else next(n for n in range(1, 101) if course.number(n)[0] == whole)
        assert x["no"] == str(n) + ("," + str("零一二三四五六七八九".index(rest)) if rest else "")


def test_bargaining():
    lesson, b = built(SKILL / "lessons/tra-gia.json")
    (deal,) = [s for s in b.scenes if s["k"] == "deal"]
    prices = [x["price"] for x in deal["asks"]]
    assert prices == sorted(prices, reverse=True) and str(prices[-1]) in deal["purse"]  # in the end the viewer can pay
    learned = "".join(p["zh"] for p in course.entries(lesson))
    for x in deal["asks"]:
        right = x["opts"][x["ans"]]["t"]
        said = [(a, k[1]) for a, _, k in b.clips if x["t"] <= a < x["z"]]
        assert said[0][1] == x["b"]["zh"] and next(a for a, zh in said if zh == right) > x["c1"]  # the viewer first, then the voice
        assert set(course.HANZI.findall(right)) <= set(learned) | set("谢")  # nothing that the lesson did not teach
    assert len({x["ans"] for x in deal["asks"]}) == 2  # not always the same letter
    for c in lesson["chapters"]:
        for x in map(course.heard, c.get("digits", {}).get("items", [])):  # 打八五折 = pay 85 %, so 15 % less
            pay = "".join(str("零一二三四五六七八九".index(z)) for z in x["zh"][1:-1]).ljust(2, "0")
            assert x["no"] == f"−{100 - int(pay)}%"


def test_ordering():
    lesson, b = built(SKILL / "lessons/goi-mon.json")
    guests, own = [s for s in b.scenes if s["k"] == "menu"]
    dishes, count = guests["dishes"], {"一": 1, "两": 2}
    assert own["dishes"] == dishes and all(len(d["py"]) == len(d["zh"]) for d in dishes)
    cost = lambda rows: sum(dishes[d]["price"] * n for d, n in rows)  # noqa: E731
    for x in guests["asks"]:  # the dishes that light up are the ones that the guest names, as many as the guest says
        assert len(x["py"]) == len(course.HANZI.findall(x["zh"]))
        if x["sum"]:
            assert x["sum"] == cost(x["find"]) and course.number(x["sum"])[0] in x["zh"]
            continue
        named = {d["zh"]: re.search(r"([一两]?)[份碗]?" + d["zh"], x["zh"]) for d in dishes}
        named = {zh: count.get(m[1], 1) for zh, m in named.items() if m}
        assert named == {dishes[d]["zh"]: n for d, n in x["find"]}
    ordered = [r for x in own["asks"] for r in x["add"]]
    done = lesson["chapters"][-1]["menu"]
    assert cost(ordered) == done["sum"] and course.number(done["sum"])[0] in done["done"] and str(done["sum"]) in done["won"]
    assert not any("🌶" in dishes[d]["pic"] for d, _ in ordered)  # the promise of the opening: nothing hot
    learned = "".join(d["zh"] for d in dishes) + "".join(p["zh"] + "".join(x["say"] for x in p.get("teach", [])) for p in course.entries(lesson))
    for x in own["asks"]:
        right = x["opts"][x["ans"]]["t"]
        assert all(dishes[d]["zh"] in right or "碗" in right for d, _ in x["add"])
        assert set(course.HANZI.findall(right)) <= set(learned)  # nothing that the lesson did not teach
        assert min(a for a, _, k in b.clips if k[1] == right and x["t"] <= a < x["z"]) > x["c1"]  # the viewer first, then the voice
    assert len({x["ans"] for x in own["asks"]}) == 2  # not always the same letter


@pytest.mark.parametrize("path", LISTEN, ids=lambda p: p.stem)
def test_listening(path):
    lesson = json.loads(path.read_text())
    b = course.timeline(lesson, FakeVoice(), {})
    assert course.problems(b) == []
    assert abs(b.t - lesson["minutes"] * 60) < 10  # as long as its title says
    said = course.entries(lesson)
    assert len({p["zh"] for p in said}) == len(said) and all(p["vi"] and p["en"] for p in said)
    assert all(len(p["py"]) == len(course.HANZI.findall(p["zh"])) for p in said)
    assert str(len(said)) in lesson["youtube"].partition("\n")[0] and "Trọn bộ" in lesson["youtube"].partition("\n")[0]
    for s, p in zip([s for s in b.scenes if s["k"] == "hear"], said, strict=True):
        heard = [k for a, _, k in b.clips if s["a"] <= a < s["z"]]
        assert [k[1] for k in heard] == [p["zh"], p["vi"], p["zh"], p["zh"]]
    assert {name for _, name, *_ in b.fx} == {"bowl"}  # nothing that clicks


def test_listening_of_a_level_keeps_to_its_words():
    """All 300 words of HSK 1 and no other: only the names of two people, and 没 and 小时候, which are made of words of the list."""
    words = set((SKILL / "hsk" / "hsk1.txt").read_text().split())
    known = sorted(words | {"小月", "小雪", "没", "小时候"}, key=len, reverse=True)
    used = set()
    for p in course.entries(json.loads((SKILL / "lessons" / "nghe-hsk1.json").read_text())):
        for run in re.findall("[\u4e00-\u9fff]+", p["zh"]):
            while run:
                word = next((w for w in known if run.startswith(w)), None)
                assert word, f"{run[0]} in {p['zh']} is not in the list"
                used.add(word)
                run = run[len(word):]
    assert words <= used


def test_a_situation_from_a_clip():
    lines = ["a|师傅，去火车站。|shī fu qù huǒ chē zhàn|Bác tài, ra ga.|2.6-4.52|火车站,huǒ chē zhàn,ga tàu hỏa", "b|好的。|hǎo de|Được.|4.64-6.04"]
    lesson = {"kind": "", "chapters": [{"situations": [{"title": "Đi taxi", "clip": "taxi.mp4", "ask": "Cô ấy đi đâu?", "opts": ["Sân bay", "Ga"],
                                                        "ans": 1, "lines": lines}], "table": ["火车站|huǒ chē zhàn|ga tàu hỏa"]}]}
    b = course.Build(lesson, FakeVoice(), False)
    b.situation(1, lesson["chapters"][0]["situations"][0])
    b.table(0, lesson["chapters"][0])
    c = course.Build(lesson, FakeVoice(), False)
    c.situation(1, lesson["chapters"][0]["situations"][0] | {"hide": [104, 228, 376, 292], "on": [2]})
    assert [v.get("bare") for s in c.scenes for v in s["vids"]] == [1, None] * 2  # our card only where the old one is
    assert not [v for s in b.scenes for v in s.get("vids", []) if "bare" in v]
    assert course.problems(b) == [] and [s["k"] for s in b.scenes] == ["watch", "learn", "table"]
    watch, learn, _ = b.scenes
    own = [(a, z, k) for a, z, k in b.clips if k[0] == "clip"]
    assert [k[2] for _, _, k in own] == [(2.6, 4.52), (4.64, 6.04)] * 2  # heard twice, the picture with its own sound
    assert [v["at"] for s in (watch, learn) for v in s["vids"]] == [a for a, _, _ in own]
    assert all(v["n"] == round((z - a) * course.FPS) for v, (a, z, _) in zip(watch["vids"] + learn["vids"], own, strict=True))
    assert not [t for a, _, t in b.subs if a < watch["z"] and "师傅" in t]  # first without any text
    assert course.footage(b) == {"taxi.mp4": [2.6, 6.04, [5, 150, 1070, 920]]}
    assert course.entries(lesson)[0]["py"] == ["shī", "fu", "qù", "huǒ", "chē", "zhàn"]


def test_the_field_of_a_clip_and_the_card_over_an_old_card():
    assert course.Build.field(150) == ([5, 150, 1070, 920], None)
    f, h = course.Build.field(356)
    assert f == [100, 356, 880, 758] and h is None and f[1] + f[3] == 1114  # never down to the burned-in subtitles
    f, h = course.Build.field(240, [356, 66, 368, 294])  # the old card starts above the field: ours hangs from its edge
    assert h["tab"] and h["y"] == -8 and h["y"] + h["h"] >= (66 + 294 - 240) * 860 / f[2]
    f, h = course.Build.field(214, [104, 228, 376, 292])
    assert not h["tab"] and not h["foot"]
    f, h = course.Build.field(214, [104, 796, 376, 292], 1080)  # it ends below the field: ours stands on the lower edge
    assert h["foot"] and h["y"] + h["h"] == 740
    assert course.Build.field(214, None, 1080)[0] == [37, 214, 1006, 866]  # subtitles with two lines of translation
    x = course.spoken("a|好的。|hǎo de|Được.|2.6-4.52/3/0")
    assert (x["a"], x["z"], x["hold"]) == (2.6, 4.52, [3, 0]) and course.spoken("a|好的。|hǎo de|Được.|2.6-4.52")["hold"] == []


def test_all_words_of_a_level_in_one_video():
    """Every word of HSK 1 once, and in the exercises no word of a later part."""
    level = (SKILL / "hsk" / "hsk1.txt").read_text().split()
    lesson = json.loads((SKILL / "lessons" / "300-tu-hsk1.json").read_text())
    parts = [[w.split("|") for g in c["groups"] for w in g["words"]] for c in lesson["chapters"]]
    assert sorted(w[0] for p in parts for w in p) == sorted(level)
    for c in lesson["chapters"]:
        for g in c["groups"]:
            pictures = [w.split("|")[4] for w in g["words"]]
            assert len(set(pictures)) == len(pictures), g["words"]
    known = {"小明", "小月", "小雪", "没"}
    for c, words in zip(lesson["chapters"], parts, strict=True):
        known |= {w[0] for w in words}
        longest = sorted(known, key=len, reverse=True)
        exercises = json.dumps({k: v for k, v in c.items() if k != "groups"}, ensure_ascii=False)
        for run in re.findall("[\u4e00-\u9fff]+", exercises):
            while run:
                word = next((w for w in longest if run.startswith(w)), None)
                assert word, f"{c['title']}: {run}"
                run = run[len(word) :]


def test_mai_clips_leave_room_for_the_pauses(tmp_path):
    """Forty lines of one word are short to say, but the pauses between them fill more than one clip."""
    spec = importlib.util.spec_from_file_location("mai", SKILL / "scripts" / "mai.py")
    mai = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mai)
    f = tmp_path / "lines.tsv"
    f.write_text("".join(f"w{i:03d}\tmua\n" for i in range(1, 91)))
    for chunk in mai.chunks(f):
        assert len(chunk) * (1 / mai.RATE + mai.PAUSE) <= mai.CLIP


def test_two_voices_at_once_are_found():
    _, b = built(LESSONS[0])
    a, z, key = b.clips[0]
    b.clips.append((a + 0.1, z, key))
    assert any("two voices" in x for x in course.problems(b))


def test_a_voice_during_the_countdown_is_found():
    _, b = built(LESSONS[0])
    s = next(s for s in b.scenes if "c0" in s)
    b.clips.append((s["c0"] + 0.5, s["c0"] + 1, ("vi", "đáp án", 0)))
    assert any("countdown" in x for x in course.problems(b))


@pytest.mark.parametrize("theme", sorted((SKILL / "scripts" / "themes").glob("*.css")), ids=lambda p: p.stem)
def test_a_theme_defines_every_colour(theme):
    used = {v for f in ("page.html", "cover.html") for v in re.findall(r"var\((--\w+)\)", (SKILL / "scripts" / f).read_text())}
    assert used - {"--hero", "--pa", "--pb"} <= set(re.findall(r"(--\w+):", theme.read_text()))


def test_a_lesson_gets_its_theme(tmp_path):
    lesson, b = built(SKILL / "lessons/100-tu.json")
    course.page(b, lesson | {"theme": "bang-dem"}, {}, tmp_path / "page.html")
    html = (tmp_path / "page.html").read_text()
    assert "--paper:#14151c" in html and "Be+Vietnam+Pro" in html and "%%" not in html
    course.page(b, {k: v for k, v in lesson.items() if k != "theme"}, {}, tmp_path / "page.html")
    html = (tmp_path / "page.html").read_text()
    assert "--hero:url(data:image/webp;base64," in html and "Be+Vietnam+Pro" in html  # the main look, without the Pandas


def test_introducing_oneself():
    lesson, b = built(SKILL / "lessons/gioi-thieu.json")
    him, her, own = [s for s in b.scenes if s["k"] == "profile"]
    said = lambda x: [(a, k[0], k[1]) for a, _, k in b.clips if x["t"] <= a < x["z"]]  # noqa: E731
    for card, who in ((him, "b"), (her, "a")):
        for x in card["asks"]:
            assert len(x["py"]) == len(course.HANZI.findall(x["zh"]))
            assert [(w, zh) for _, w, zh in said(x)] == [(who, x["zh"])] * 3  # twice before the answer, once with the words
            nos = course.re.findall(r"\d+", x["show"])
            assert all(course.number(int(n))[0] in x["zh"] or (n == "2" and "两" in x["zh"]) for n in nos)  # the card says what the voice says
    learned = "".join(p["zh"] + "".join(x["say"] for x in p.get("teach", [])) for p in course.entries(lesson)) + "大家很高兴认识"
    for x in own["asks"]:
        assert len(x["fpy"]) == len(course.HANZI.findall(x["frame"]))
        assert course.re.fullmatch(x["frame"].replace("＿＿", ".+"), x["zh"])  # the example fills the frame
        assert set(course.HANZI.findall(x["frame"])) <= set(learned)  # nothing that the lesson did not teach
        assert min(a for a, _, zh in said(x) if zh == x["zh"]) > x["c1"]  # the viewer first, then the voice
    run = own["run"]
    assert run["secs"] / len(own["asks"]) >= 4  # time to say each line
    assert not [k for a, z, k in b.clips if a < run["g1"] and z > run["g0"]]  # and nobody else speaks


def test_hundred_characters():
    lesson, b = built(SKILL / "lessons/100-chu.json")
    chars = course.entries(lesson)
    assert len(chars) == len({w["zh"] for w in chars}) == 100
    assert all(len(w["zh"]) == len(w["py"]) == 1 and w["tip"] and w["pic"] for w in chars)
    assert set(course.writes(lesson)) == {w["zh"] for w in chars}  # each one is written stroke by stroke
    for s in (s for s in b.scenes if s["k"] == "chars"):
        for x in s["items"]:
            assert x["v"] < x["pen"][0] and x["pen"][-1] + s["dt"] <= x["r0"]  # the last stroke is done before the viewer writes
    merges = [x for s in b.scenes if s["k"] == "merge" for x in s["asks"]]
    assert len(merges) == 20 and [x["ans"] for x in merges].count(0) == 10
    assert {x["zh"] for x in merges} <= {w["zh"] for w in chars} | set("问从")
    for c in lesson["chapters"]:
        guessed = [x["zh"] for x in c["merge"]["items"]]
        for x in c["merge"]["items"]:
            assert not any(z in x["ask"] or z in x["a"] + x["b"] for z in guessed)
            assert x["opts"][x["ans"]].lower() not in x["ask"].lower()  # the question does not say the answer
    assert 25 * 60 < b.t < 40 * 60


def test_map():
    """The words of every direction and the walk of the arrow say the same thing."""
    assert course.walk([3, 0.5, "S"], "0.5 L 0.5") == ([[3, 0.5], [3, 1], [3.5, 1]], "E")  # left of somebody who walks down
    assert course.beside([3.5, 1, "E"], "R") == (3, 1) and course.beside([3.5, 1, "E"], "L") == (3, 0)
    lesson, b = built(SKILL / "lessons/hoi-duong.json")
    listen, tell = [c["map"] for c in lesson["chapters"] if "map" in c]
    count = {"第二个路口": 2, "到路口": 1}
    for x in listen["asks"]:
        turn = [w for w in x["go"].split() if w in "LR"]
        assert turn == [{"左": "L", "右": "R"}[t] for t in course.re.findall("往(.)拐", x["zh"])]
        assert {"L": "左边", "R": "右边"}[x["side"]] in x["zh"]
        pts, _ = course.walk(x["from"], x["go"])
        crossed = [int(abs(p[0] - q[0]) + abs(p[1] - q[1]) + 0.5) for p, q in zip(pts, pts[1:], strict=False)]
        assert crossed[-1] - len(turn) == ("过一个路口" in x["zh"])  # after a turn the first half block starts at the crossing
        assert not turn or crossed[0] == next(n for w, n in count.items() if w in x["zh"])
    assert len({x["to"] for x in listen["asks"]}) == 5
    assert tell["rounds"][2]["to"] == tell["goal"]
    assert len({x["ans"] for x in tell["rounds"]}) == 2
    for s in (s for s in b.scenes if s["k"] == "map"):
        assert all(x["w0"] >= x["c1"] and x["w1"] <= x["z"] for x in s["asks"])  # the arrow stands still while one thinks


def test_clock_and_calendar():
    """The clock and the day that count as right are the ones that the sentence says."""
    lesson, _ = built(SKILL / "lessons/ngay-gio.json")
    n = {**{x: i for i, x in enumerate("零一二三四五六七八九十")}, "两": 2, "十一": 11, "十二": 12, "二十": 20, "二十四": 24}
    num, m = "([一二两三四五六七八九十]+)", {"半": 30, "一刻": 15}
    (clock,), (page,) = ([c[k] for c in lesson["chapters"] if k in c] for k in ("clock", "calendar"))
    for x in clock["asks"]:
        assert len(set(x["clocks"])) == 4
        if less := course.re.search(f"差(一刻|{num}分){num}点", x["zh"]):
            t = n[less[3]] * 60 - (m.get(less[1]) or n[less[2]])
        else:
            h, rest = course.re.search(f"{num}点(半|一刻|{num})", x["zh"]).group(1, 2)
            t = n[h] * 60 + (m.get(rest) or n[rest])
        assert x["clocks"][x["ans"]] == f"{t // 60}:{t % 60:02d}"
    today = course.date.fromisoformat(page["today"])
    assert today.weekday() == 2 and "thứ tư" in page["say"]
    says = {"后天": today.day + 2, "一个星期以后": today.day + 7, "下个星期一": today.day + 7 - today.weekday(), "二月二十四号": 24, "星期六是春节": 6}
    assert [x["ans"] for x in page["asks"]] == [next(d for w, d in says.items() if w in x["zh"]) for x in page["asks"]]
    assert course.date(2027, 2, 6).weekday() == 5  # the first day of the year of the goat is a Saturday


def test_family_tree():
    """Following the words of a description through the tree leads to the person that counts as right."""
    lesson, _ = built(SKILL / "lessons/ho-hang.json")
    (tree,) = [c["tree"] for c in lesson["chapters"] if "tree" in c]
    people = {p["zh"]: p for p in map(course.person, tree["people"])}
    taught = {w.split("|")[0]: w.split("|")[1] for c in lesson["chapters"] for g in c.get("groups", []) for w in g["words"]}
    assert len(taught) == 30 and all(" ".join(p["py"]) == taught.get(z, " ".join(p["py"])) for z, p in people.items())
    assert len({(p["col"], p["row"]) for p in people.values()}) == len(people)
    women = set("奶奶 外婆 姑姑 妈妈 姨妈 阿姨 表姐".split())
    for x in tree["asks"]:
        who, what = course.re.match("[他她]是我(..)的(..)", x["zh"]).groups()
        if what == "爸爸":
            ok = {next(a for a, b, k in tree["links"] if who in k)}
        elif what in ("儿子", "女儿"):
            ok = {z for z in next(k for a, b, k in tree["links"] if who in (a, b)) if (z in women) == (what == "女儿")}
        else:
            age = "lớn" if what == "姐姐" else "nhỏ"
            ok = {z for z in next(k for a, b, k in tree["links"] if who in k) if z != who and (z in women) == (what != "弟弟") and people[z]["tag"] in ("", age)}
        assert ok == {x["ans"]}, x["zh"]
        assert x["ans"] not in x["zh"] and x["zh"][0] == ("她" if x["ans"] in women else "他")


def test_room():
    """Everything lands where the sentence puts it, and every place gets one thing."""
    lesson, _ = built(SKILL / "lessons/tu-vung-tet.json")
    (room,) = [c["room"] for c in lesson["chapters"] if "room" in c]
    spots = [x.split("|")[0] for x in room["spots"]]
    assert sorted(x["ans"] for x in room["asks"]) == sorted(spots)
    taught = {w["zh"] for w in course.entries(lesson)}
    for x in room["asks"]:
        thing, spot = course.re.match("把(.+)[贴挂放]在(.+)[上里]。", x["zh"]).groups()
        assert spot == x["ans"] and thing in taught and (spot in taught or spot == "树")


def test_yi_in_a_time_of_day():
    pytest.importorskip("pypinyin")
    assert real_pinyin("差一刻七点见！") == ["chà", "yí", "kè", "qī", "diǎn", "jiàn"]
    assert real_pinyin("我晚上十一点睡觉。")[3:6] == ["shí", "yī", "diǎn"]
    assert real_pinyin("他是谁？") == ["tā", "shì", "shéi"]


def test_practice_sheet(monkeypatch):
    monkeypatch.syspath_prepend(str(SKILL / "scripts"))
    import sheet

    for path in sorted((SKILL / "lessons").glob("hsk1-*.json")):
        lesson = json.loads(path.read_text())
        if path.stem == "hsk1-22-thi-thu":  # the mock exam
            with pytest.raises(SystemExit):
                sheet.sheet(lesson, list)
            continue
        words, lines = sheet.parts(lesson)
        every = [x["zh"] for x in words + lines]
        assert len(every) == len(set(every)) > 5
        html = sheet.sheet(lesson, lambda ch: ["M0 0Z"] * 3)
        exercises, answers = html.split("Đáp án")
        assert all(w["zh"] in answers and w["vi"] for w in words) and ("Từ trong bài" in exercises) == bool(words)
        assert [int(n) for n in re.findall(r"<h2[^>]*>(\d+)\.", html)] == list(range(1, 7 if words else 4))
