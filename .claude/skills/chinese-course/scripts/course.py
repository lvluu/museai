"""Long interactive Chinese lesson for Vietnamese learners (16:9, 15-30 min) from one JSON script.

course.py script  LESSON              the Vietnamese lines with their ids (to record with a real voice)
course.py build   LESSON              voices, timeline, sound, page  -> WORK/<slug>/ (page.html, mix.m4a, timeline.json, .srt)
course.py still   LESSON T [T ...]    photographs of seconds T with the local Chrome -> WORK/<slug>/still-T.jpg
course.py sample  LESSON A Z          a short local mp4 of seconds A..Z (90 s at most) to judge look and sound
course.py render  LESSON              the full mp4 on the Colab render queue (never on this Mac; RENDER_LOCAL=1 only when asked)
course.py cover   LESSON              16:9 cover
course.py captions LESSON             captions.txt with the chapter times

Run: uv run --no-project --python 3.12 --with pillow --with numpy --with soundfile --with edge-tts --with pypinyin \
     --with playwright python scripts/course.py build lessons/chao-hoi.json
In a line, {...} is Chinese and is read by the Mandarin voice. A file rec/<slug>/<id>.wav|m4a|mp3 replaces a Vietnamese line.
"""

import asyncio
import base64
import json
import os
import re
import subprocess
import sys
from calendar import monthrange
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path[:0] = [str(HERE), str(SKILL.parent / "stroke-order" / "scripts"), str(SKILL.parent / "muse-video" / "scripts")]
WORK = Path(os.environ.get("COURSE_WORK", Path.home() / "dev/museai-work/chinese-course"))
ASSETS = Path(os.environ.get("PANDA_ASSETS", Path.home() / "dev/social-marketing/films/shared/assets"))
VOICES = {"vi": "vi-VN-HoaiMyNeural", "a": "zh-CN-XiaoxiaoNeural", "b": "zh-CN-YunxiNeural"}
SPEED = 1.28  # the Vietnamese voice says 4.2 syllables a second, the Chinese ones 5.4: this makes them equally fast
SR, FPS = 48000, 25
HANZI = re.compile(r"[\u3400-\u9fff]")
THINK = 3.0  # seconds to answer a question
FIND = 2.5  # seconds to find a word among five
DEAL = 4.0  # seconds to choose between two answers in Chinese
BILL = 8.0  # to add up the prices of a bill
OWN = 4.5  # to say something about oneself
# a listening video: the silence before a sentence, before its meaning, before the second and the third reading, and after it
REST = (0.5, 1.2, 1.4, 2.2, 3.0)
SLOW, EASY = -45, -20  # its slow readings (about 3 syllables a second) and the last one, in % of the normal speed


def grid(t):
    """Every time sits on a frame."""
    return round(t * FPS) / FPS


def pinyin(zh, given=None):
    if given:
        return given
    from pypinyin import Style, load_phrases_dict
    from pypinyin import pinyin as pp

    # words whose second syllable is light in speech; 不 before a 4th tone; 一 before 刻, and unchanged in 十一
    load_phrases_dict({"早上": [["zǎo"], ["shang"]], "晚上": [["wǎn"], ["shang"]], "早上好": [["zǎo"], ["shang"], ["hǎo"]], "晚上好": [["wǎn"], ["shang"], ["hǎo"]],
                       "差一刻": [["chà"], ["yí"], ["kè"]], "十一点": [["shí"], ["yī"], ["diǎn"]],
                       "是谁": [["shì"], ["shéi"]], "下个月": [["xià"], ["ge"], ["yuè"]],
                       "客气": [["kè"], ["qi"]], "看看": [["kàn"], ["kan"]],
                       "不客气": [["bú"], ["kè"], ["qi"]], "关系": [["guān"], ["xi"]], "认识": [["rèn"], ["shi"]],
                       "没关系": [["méi"], ["guān"], ["xi"]], "对不起": [["duì"], ["bu"], ["qǐ"]],
                       "谢谢": [["xiè"], ["xie"]], "名字": [["míng"], ["zi"]], "什么": [["shén"], ["me"]],
                       "不见": [["bú"], ["jiàn"]], "不大": [["bú"], ["dà"]], "好久不见": [["hǎo"], ["jiǔ"], ["bú"], ["jiàn"]],
                       "吃了": [["chī"], ["le"]], "来晚了": [["lái"], ["wǎn"], ["le"]],
                       "喜欢": [["xǐ"], ["huan"]], "漂亮": [["piào"], ["liang"]], "衣服": [["yī"], ["fu"]],
                       "朋友": [["péng"], ["you"]], "哥哥": [["gē"], ["ge"]], "学生": [["xué"], ["sheng"]],
                       "多少": [["duō"], ["shao"]], "多少钱": [["duō"], ["shao"], ["qián"]],
                       "师傅": [["shī"], ["fu"]], "生意": [["shēng"], ["yi"]], "兴隆": [["xīng"], ["lóng"]]})
    return [x[0] for x in pp("".join(re.findall(r"[\u3400-\u9fff，。！？、]", zh)), style=Style.TONE) if x[0][0] not in "，。！？、"]


def number(n):
    """47 -> ('四十七', ['sì', 'shí', 'qī']), for 1 to 100"""
    zh, py = "零一二三四五六七八九", "líng yī èr sān sì wǔ liù qī bā jiǔ".split()
    if n == 100:
        return "一百", ["yì", "bǎi"]
    tens, ones = divmod(n, 10)
    parts = [(zh[tens], py[tens])] * (tens > 1) + [("十", "shí")] * (tens > 0) + [(zh[ones], py[ones])] * (ones > 0)
    return "".join(x for x, _ in parts), [x for _, x in parts]


def heard(x):
    """'三块五|sān kuài wǔ|ba tệ rưỡi|3,5' -> a number to write down: Chinese, pinyin, meaning, in digits"""
    zh, py, vi, no = x.split("|")
    return {"zh": zh, "py": py.split(), "vi": vi, "no": no}


def dish(x):
    """'米饭|mǐ fàn|cơm trắng|🍚|2' -> a line of a menu: Chinese, pinyin, meaning, picture, price"""
    zh, py, vi, pic, price = x.split("|")
    return {"zh": zh, "py": py.split(), "vi": vi, "pic": pic, "price": int(price)}


def walk(at, go):
    """The corners of a walk on the map of a town and the heading at its end. `at`: [x, y, "N"] in blocks from the top left corner;
    `go`: "0.5 L 1.5" = half a block ahead, turn left as the walker sees it, one block and a half."""
    x, y, h = at
    pts = [[x, y]]
    for w in go.split():
        if w in "LR":
            h = "NESW"[("NESW".index(h) + (1 if w == "R" else 3)) % 4]
        else:
            dx, dy = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}[h]
            x, y = x + dx * float(w), y + dy * float(w)
            pts.append([x, y])
    return pts, h


def beside(at, side):
    """The block (column, row) on the left or right hand of a walker who stands in the middle of a street."""
    x, y, h = at
    dx, dy = {"N": (1, 0), "E": (0, 1), "S": (-1, 0), "W": (0, -1)}[h]  # the right hand
    k = 0.5 if side == "R" else -0.5
    return int(x + dx * k), int(y + dy * k)


def person(x):
    """One of a family tree: Chinese, pinyin, meaning, picture, column (0-7), row (0-2), a tag or nothing, "known" when named from the start."""
    zh, py, vi, pic, col, row, *more = x.split("|")
    tag, known = [*more, "", ""][:2]
    return {"zh": zh, "py": py.split(), "vi": vi, "pic": pic, "col": float(col), "row": int(row), "tag": tag, "known": bool(known)}


def word(x):
    """'老师|lǎo shī|thầy cô giáo|lão sư|👩' -> a word of a group: Chinese, pinyin, meaning, Hán Việt, picture. A sixth part is how to
    remember one character ('火|huǒ|lửa|hỏa|🔥|Đống lửa, hai bên có hai tàn lửa.'): it is then written stroke by stroke."""
    zh, py, vi, hv, pic, *tip = x.split("|")
    return {"zh": zh, "py": py.split(), "vi": vi, "hv": hv, "pic": pic, **({"tip": tip[0]} if tip else {})}


def sentence(x):
    """'我饿了。|wǒ è le|Tôi đói rồi.|I'm hungry.' -> a sentence of a listening video"""
    zh, py, vi, en = x.split("|")
    return {"zh": zh, "py": py.split(), "vi": vi, "en": en}


def spoken(x):
    """'b|师傅，去火车站。|shī fu qù huǒ chē zhàn|Bác tài, ra ga tàu hỏa.|2.6-4.5' -> a line of a situation: speaker, Chinese, pinyin,
    meaning, its seconds in the clip. A sixth part is a word to learn: '|火车站,huǒ chē zhàn,ga tàu hỏa'. '2.6-4.5/3/0': its first
    3 pictures still show the shot before it (a dissolve), so the fourth one stands still until then; the same at the end."""
    who, zh, py, vi, at, *word = x.split("|")
    at, *hold = at.split("/")
    a, z = map(float, at.split("-"))
    w = dict(zip(("zh", "py", "vi"), word[0].split(","), strict=True)) if word else None
    return {"who": who, "zh": zh, "py": py.split(), "vi": vi, "a": a, "z": z, "hold": [int(k) for k in hold], "word": w and {**w, "py": w["py"].split()}}


def entries(spec):
    """What the final round can ask for: the phrases, or the words of all groups, in the order of the lesson. In a listening
    video: its sentences. With situations: the first line of each, or its line number `key`."""
    return [p for c in spec["chapters"] for p in [*c.get("phrases", []), *(word(x) for g in c.get("groups", []) for x in g["words"]),
                                                  *map(sentence, c.get("lines", [])),
                                                  *(spoken(x["lines"][x.get("key", 1) - 1]) for x in c.get("situations", []))]]


def writes(spec):
    """The characters that the lesson writes stroke by stroke."""
    own = [p["zh"] for p in entries(spec) if "tip" in p]
    return own + [x["write"]["ch"] for c in spec["chapters"] for x in [*c.get("phrases", []), c] if "write" in x]


def split(line):
    """'Xin {你好} nhé' -> [('vi', 'Xin'), ('a', '你好'), ('vi', 'nhé')]"""
    out = []
    for k, s in enumerate(re.split(r"\{([^}]*)\}", line)):
        s = s.strip()
        if k % 2:
            out.append(("a", s))
        elif re.search(r"\w", s):
            out.append(("vi", s.lstrip(".,:;!? ")))
    return out


# ---------- voices ----------
class Voice:
    """Every line is asked for once (add), read together (load), then used by (voice, text, rate)."""

    def __init__(self, slug):
        self.want, self.got, self.rec, self.slug = {}, {}, SKILL / "rec" / slug, slug

    def add(self, who, text, rate=0, rid=None):
        self.want[(who, text, rate)] = rid
        return who, text, rate

    def own(self, rid):
        """A recording of a real person for this line, if there is one."""
        return next((f for x in ("wav", "m4a", "mp3") if rid and (f := self.rec / f"{rid}.{x}").exists()), None)

    async def _load(self):
        import hashlib

        import edge_tts

        mp3s = WORK / "cache" / "voice"
        mp3s.mkdir(parents=True, exist_ok=True)
        ask, trim, lost = asyncio.Semaphore(1), asyncio.Semaphore(4), []
        failed = 0  # requests in a row

        async def one(key, rid):
            nonlocal failed
            who, text, rate = key
            if who == "clip":
                async with trim:
                    self.got[key] = level(await asyncio.to_thread(decode, WORK / self.slug / "clips" / text, rate))
                return
            if who != "vi":
                text = text.replace("喂", "围")  # the voice says wèi; on the phone, and in our pinyin, it is wéi
            f = self.own(rid) or mp3s / f"{hashlib.sha1(f'{text}|{VOICES[who]}|{rate}'.encode()).hexdigest()[:12]}.mp3"
            for _ in range(20):
                if f.exists():
                    break
                part = f.with_suffix(".part")
                async with ask:  # the free voice service answers within 13 seconds or closes; more requests at once only make it refuse longer
                    try:
                        await asyncio.wait_for(edge_tts.Communicate(text.replace("!", "."), VOICES[who], rate=f"{rate:+d}%").save(str(part)), 15)
                        part.replace(f)
                        failed = 0
                    except Exception as e:
                        why, failed = str(e) or type(e).__name__, failed + 1
                        part.unlink(missing_ok=True)
                        await asyncio.sleep(min(2**failed, 30))
            else:
                lost.append(f"{text}: {why[:160]}")
                return
            async with trim:
                self.got[key] = level(await asyncio.to_thread(decode, f, None, speed(who, rate, f.parent == mp3s)))

        await asyncio.gather(*(one(key, rid) for key, rid in self.want.items()))
        if lost:  # the others are kept: the next build asks only for these
            raise SystemExit(f"{len(lost)} of {len(self.want)} voices failed, build again:\n" + "\n".join(lost))

    def load(self):
        asyncio.run(self._load())

    def dur(self, key):
        return len(self.got[key]) / SR


def speed(who, rate, machine=True):
    """How much faster a voice file plays: the Vietnamese machine voice of a lesson. Not a real person, not the slow narrator of a
    listening video (`rate` below 0)."""
    return SPEED if who == "vi" and rate == 0 and machine else 1


def decode(f, part=None, tempo=1):
    """The sound of a voice file, or of the seconds `part` of a clip. `tempo`: faster at the same pitch."""
    import numpy as np

    # without the silence at both ends; in memory, no file (Sophos takes many new files at once for an attack)
    trim = "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse"
    cut = []
    if tempo != 1:
        trim += f",atempo={tempo}"
    if part:
        n = part[1] - part[0]
        cut, trim = ["-ss", str(part[0]), "-t", f"{n:.3f}"], f"afade=d=0.02,afade=t=out:st={n - 0.03:.3f}:d=0.03,apad=whole_dur={n:.3f}"
    raw = subprocess.run(["ffmpeg", "-v", "error", *cut, "-i", str(f), "-vn", "-af", trim, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def level(x, rms=0.1):
    """The three voices equally loud: same RMS over the parts that speak."""
    import numpy as np

    n = SR // 50
    e = np.sqrt((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(1)) if len(x) > n else np.array([1.0])
    loud = e[e > e.max() * 0.15]
    return (x * (rms / max(1e-4, float(np.sqrt((loud**2).mean()))))).astype(np.float32)


# ---------- timeline ----------
class Build:
    """Walks through the lesson. Voices, effects, scenes, subtitles and chapters all take their times from here."""

    def __init__(self, spec, voice, dry, gap=1.0):
        self.spec, self.v, self.dry, self.gap = spec, voice, dry, gap
        self.calm = spec.get("kind") == "listen"  # to fall asleep with: no clicks, a slower narrator
        self.t, self.clips, self.fx, self.scenes, self.subs, self.marks = 0.0, [], [], [], [], []
        self.phrases = entries(spec)
        self.ch, self.pill = 0, ""

    def put(self, who, text, at, rate=0, rid=None, sub=None):
        """One clip at second `at`; returns its end."""
        key = (who, text, rate)
        if self.dry:
            self.v.add(*key, rid)
            return at + 1
        at = grid(at)
        z = at + self.v.dur(key)
        self.clips.append((at, z, key))
        self.subs.append((at, z, sub or text))
        return z

    def play(self, f, x, at, sub=False):
        """The line `x` of clip `f` with its own sound at second `at`; returns its end and what the page shows."""
        at, n = grid(at), grid(x["z"] - x["a"])
        key = ("clip", f, (x["a"], round(x["a"] + n, 3)))
        if self.dry:
            self.v.add(*key)
        else:
            self.clips.append((at, at + n, key))
            if sub:
                self.subs.append((at, at + n, f"{x['zh']}\n{x['vi']}"))
        return grid(at + n), {"at": at, "f": f, "s": x["a"], "n": round(n * FPS)} | ({"hold": x["hold"]} if any(x["hold"]) else {})

    def line(self, say, rid, at=None, gap=0.12, after=0.35):
        """A narration line with Chinese inside. Returns (start, end, [[a, z] of the Chinese parts])."""
        t = a = self.t if at is None else at
        zh = []
        for k, (who, text) in enumerate(split(say)):
            z = self.put(who, text, t, -10 if self.calm and who == "vi" else 0, rid=f"{rid}-{k}" if who == "vi" else None)
            if who == "a":
                zh.append([grid(t), z])
            t = z + (0.28 if who == "a" else gap)
        self.t = grid(t + after)
        return grid(a), t, zh

    def sound(self, t, name, *a):
        if not self.calm or name == "bowl":
            self.fx.append((grid(t), name, *a))

    def scene(self, k, a, **kw):
        s = {"k": k, "a": grid(a), "z": grid(self.t), "ch": self.ch, "pill": self.pill, **kw}
        self.scenes.append(s)
        return s

    def head(self, p):
        return {"zh": p["zh"], "py": p["py"], "vi": p["vi"], "en": p.get("en", ""), "hv": p.get("hv", "")}

    # --- scenes ---
    def open(self):
        self.t = 0.4
        s, flash = self.spec, []
        for i, x in enumerate(s["open"]):
            a, _, zh = self.line(x["say"], f"open{i}")
            if x.get("flash"):
                texts = [q for w, q in split(x["say"]) if w == "a"]
                flash = [{"zh": re.sub("[！。]", "", q), "py": pinyin(q), "t": b[0]} for q, b in zip(texts, zh, strict=True)]
                for i2, f in enumerate(flash):
                    self.sound(f["t"], "pop", 440 + 90 * i2)
        self.t += 0.3
        self.scene("open", 0, title=s["title"], sub=s["sub"], flash=flash)

    def chapter(self, i, c):
        self.ch, self.pill = i, f"Phần {i + 1} · {c['title']}"
        a = self.t
        self.marks.append((a, f"Phần {i + 1}: {c['title']}"))
        self.sound(a, "whoosh")
        self.t += 0.5
        self.line(c["intro"], f"c{i + 1}", after=0.5)
        self.scene("chap", a, no=i + 1, title=c["title"])

    def teach(self, n, p):
        a = self.t
        self.sound(a, "whoosh")
        self.t += 0.35
        notes, talk, tv = [], [], None
        for k, x in enumerate(p["teach"]):
            b, _, zh = self.line(x["say"], f"p{n:02d}-t{k + 1}", after=0.3)
            talk += zh
            if k == 0:
                tv = zh[0][1] + 0.1
            if x.get("note"):
                at = grid(b + 0.4)
                notes.append({"t": at, "text": x["note"]})
                self.sound(at, "pop", 420 + 60 * len(notes))
        self.t += 0.4
        self.scene("teach", a, p=self.head(p), notes=notes, talk=talk, tv=grid(tv), no_p=n)

    def count(self, secs):
        """Time to think: a wood tick on each half second and nothing else."""
        c0 = grid(self.t)
        for i in range(int(secs * 2)):
            self.sound(c0 + i * 0.5, "wood", i % 2)
        self.t = grid(c0 + secs)
        return c0, self.t

    def right(self, t):
        self.sound(t, "click")
        self.sound(t + 0.08, "bells")

    def game(self, n, p, rid=None):
        g, a = p["game"], self.t
        self.sound(a, "whoosh")
        self.t += 0.35
        rid = rid or f"p{n:02d}-g"
        if g["kind"] == "reply":
            _, _, zh0 = self.line(g["ask"], rid, after=0.3)
            t1 = grid(self.t)
            self.sound(t1, "pop", 480)
            z = self.put("a", g["a"]["zh"], t1 + 0.15)
            talk_a = [*zh0, [t1 + 0.15, z]]
            self.t = z + 0.45
            self.sound(self.t - 0.35, "pop", 640)
            c0, c1 = self.count(4.0)
            self.right(c1)
            z = self.put("b", g["b"]["zh"], c1 + 0.35)
            self.t = grid(z + 1.0)
            la, lb = ({**x, "py": pinyin(x["zh"])} for x in (g["a"], g["b"]))
            self.scene("reply", a, la=la, lb=lb, hint=g["hint"], help=g["help"], top=170, t1=t1, c0=c0, c1=c1, ta=c1,
                       talkA=talk_a, talkB=[[c1 + 0.35, z]], no_p=n)
            return
        n_opt = len(g["opts"] if g["kind"] == "pick" else g["tiles"])
        b, e, zh = self.line(g["ask"], rid, after=0.1)
        to = [grid(max(b + 0.8, e - 1.2) + 0.35 * i) for i in range(n_opt)]
        for i, x in enumerate(to):
            self.sound(x, "pop", 460 + 90 * i)
        self.t = max(self.t, to[-1] + 0.5)
        c0, c1 = self.count(g.get("secs", THINK) + (1 if g["kind"] == "order" else 0))
        if g["kind"] == "pick":
            self.right(c1)
            _, _, zh2 = self.line(g["why"], rid + "w", at=c1 + 0.75, after=0.7)
            self.scene("pick", a, q=g["q"], qs=g.get("qs", ""), hear=bool(g.get("hear")), opts=g["opts"], ans=g["ans"],
                       pic=g.get("pic", ""), note=g["note"], to=to, c0=c0, c1=c1, ta=c1, talk=zh + zh2, no_p=n)
        else:
            for k in range(n_opt):
                self.sound(c1 + 0.22 * k, "whoosh")
            self.right(c1 + 0.22 * n_opt + 0.2)
            self.line(g["why"], rid + "w", at=c1 + 0.22 * n_opt + 0.9, after=0.7)
            self.scene("order", a, goal=g["goal"], tiles=g["tiles"], ans=g["ans"], note=g["note"], to=to, c0=c0, c1=c1,
                       ta=c1, n=sum(len(x) for x in g["tiles"]), no_p=n)

    def words(self, n, ws):
        """Five words: each slowly, its meaning, at normal speed, then time to say it. `n` words came before."""
        a, items = self.t, []
        self.sound(a, "whoosh")
        self.t += 0.3
        for i, w in enumerate(ws):
            t = grid(self.t)
            self.sound(t, "pop", 440 + 60 * i)
            z1 = self.put("a", w["zh"], t + 0.2, -25)
            v = grid(z1 + 0.4)
            z2 = self.put("vi", w["vi"], v, rid=f"w{n + i + 1:03d}")
            s2 = grid(z2 + 0.4)
            z3 = self.put("a", w["zh"], s2)
            r0 = grid(z3 + 0.15)
            r1 = grid(r0 + max(1.5, (z3 - s2) * 1.3 + 0.8))
            items.append({**w, "t": t, "v": v, "r0": r0, "r1": r1, "talk": [[t + 0.2, z1], [s2, z3]]})
            self.t = r1 + 0.1
        self.t += 0.2
        self.scene("words", a, items=items, base=n, no_p=n + len(ws))

    def chars(self, n, ws, strokes):
        """Five characters: each slowly, then written stroke by stroke while the voice says its meaning and how to remember it, at
        normal speed, and time to say and write it. `n` characters came before."""
        a, items, dt = self.t, [], 0.42
        self.sound(a, "whoosh")
        self.t += 0.3
        for i, w in enumerate(ws):
            t = grid(self.t)
            self.sound(t, "pop", 440 + 60 * i)
            z1 = self.put("a", w["zh"], t + 0.2, -25)
            v = grid(z1 + 0.35)
            z2 = self.put("vi", f"{w['vi'][0].upper()}{w['vi'][1:]}. {w['tip']}", v, rid=f"w{n + i + 1:03d}-t")
            pen = [grid(v + 0.1 + k * (dt + 0.1)) for k in range(strokes[w["zh"]])]
            for x in pen:
                self.sound(x, "pen")
            s2 = grid(max(z2, pen[-1] + dt) + 0.35)
            z3 = self.put("a", w["zh"], s2)
            r0 = grid(z3 + 0.15)
            r1 = grid(r0 + 1.6)
            items.append({**w, "t": t, "v": v, "pen": pen, "r0": r0, "r1": r1})
            self.t = r1 + 0.1
        self.t += 0.2
        self.scene("chars", a, items=items, base=n, dt=dt, no_p=n + len(ws))

    def merge(self, i, c):
        """Two parts with their meanings (`a`, `b`) become one character: the viewer guesses what it means."""
        k, a, asks = c["merge"], self.t, []
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(k["say"], f"c{i + 1}-merge", after=0.3)
        for n, x in enumerate(k["items"]):
            t = grid(self.t)
            self.sound(t, "pop", 480)
            self.sound(t + 0.3, "pop", 560)
            _, e, _ = self.line(x["ask"], f"c{i + 1}-m{n + 1}", at=t + 0.3, after=0.1)
            to = [grid(e + 0.1 + 0.3 * j) for j in range(2)]
            for j, y in enumerate(to):
                self.sound(y, "pop", 460 + 90 * j)
            self.t = to[-1] + 0.45
            c0, c1 = self.count(THINK)
            self.sound(c1, "whoosh")
            self.right(c1 + 0.25)
            self.t = self.put("a", x["zh"], c1 + 0.8) + 0.35
            self.line(x["why"], f"c{i + 1}-m{n + 1}w", after=0.8)
            parts = [dict(zip(("zh", "vi"), x[p].split("|"), strict=True)) for p in "ab"]
            asks.append({"parts": parts, "zh": x["zh"], "py": x["py"].split(), "vi": x["vi"], "opts": [{"t": o} for o in x["opts"]], "ans": x["ans"],
                         "why": x["why"], "t": t, "to": to, "c0": c0, "c1": c1, "ta": c1, "z": self.t})
        self.scene("merge", a, asks=asks)

    def drill(self, n, ws, d, rid, learned=True):
        """A game with the five words just learned: `find` (hear it, find the picture), `read` (see the characters, say the
        meaning) or `say` (see the picture, say it in Chinese). `learned` False: words of earlier lessons (`recall`)."""
        a, asks = self.t, []
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(d["say"], rid, after=0.35)
        for k in d["ask"]:
            w, t = ws[k - 1], grid(self.t)
            self.sound(t, "pop", 520)
            z = t + 0.35
            if d["kind"] == "find":
                z = self.put("a", w["zh"], t + 0.25)
            self.t = z + 0.15
            c0, c1 = self.count(FIND)
            self.right(c1)
            e = self.put("a", w["zh"], c1 + 0.55)
            if d["kind"] == "read":
                e = self.put("vi", w["vi"], e + 0.25, rid=f"w{n - len(ws) + k:03d}" if learned else f"{rid}-{k + 50}")  # +50: the pieces of d["say"] count from 0
            self.t = grid(e + 0.75)
            asks.append({"i": k - 1, "t": t, "talk": [[t + 0.25, z], [c1 + 0.55, e]], "c0": c0, "c1": c1, "ta": c1, "z": self.t})
        self.scene("drill", a, mode=d["kind"], items=ws, asks=asks, no_p=n)

    def board(self, i, c):
        """All numbers from 1 to 100 in a square, counted aloud row by row, one voice for each row. At the numbers in `you` the
        voice stops and the viewer says them."""
        k, a, cells, asks = c["board"], self.t, [], []
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(k["say"], f"c{i + 1}-board", after=0.5)
        for n in range(1, 101):
            (zh, py), who, t = number(n), "ab"[(n - 1) // 10 % 2], grid(self.t)
            if n in k["you"]:
                self.sound(t, "pop", 640)
                self.t = t + 0.25
                c0, v = self.count(FIND)
                self.right(v)
                self.t = self.put(who, zh, v + 0.5) + 0.6
                asks.append({"n": n, "t": t, "c0": c0, "c1": v, "ta": v})
            else:
                v = t
                self.t = self.put(who, zh, t) + (0.22 if n % 10 else 0.6)
            cells.append({"zh": zh, "py": py, "t": t, "v": v})
        self.t = grid(self.t + 0.6)
        self.scene("board", a, cells=cells, asks=asks)

    def digits(self, i, c):
        """Numbers or prices by ear: heard from two voices, written down by the viewer, then shown."""
        k, a, asks = c["digits"], self.t, []
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(k["say"], f"c{i + 1}-digits", after=0.4)
        for x in map(heard, k["items"]):
            t = grid(self.t)
            self.sound(t, "pop", 520)
            z1 = self.put("a", x["zh"], t + 0.25)
            b = grid(z1 + 0.6)
            self.t = self.put("b", x["zh"], b, -15) + 0.15
            c0, c1 = self.count(THINK)
            self.right(c1)
            z2 = self.put("a", x["zh"], c1 + 0.6)
            self.t = grid(z2 + 0.9)
            asks.append({**x, "t": t, "talk": [[t + 0.25, z1], [b, c0 - 0.15]], "c0": c0, "c1": c1, "ta": c1, "z": self.t})
        self.scene("digits", a, title=k.get("title", "Nghe rồi viết số"), q=k.get("q", "Bạn nghe được số mấy?"), asks=asks)

    def deal(self, i, c):
        """Bargaining: a thing with its price tag. The seller speaks, the viewer picks what to answer, and the price on the tag
        changes when the seller names a new one."""
        k, a, asks = c["deal"], self.t, []
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(k["say"], f"c{i + 1}-deal", after=0.5)
        for r, x in enumerate(k["rounds"]):
            t, b = grid(self.t), x["b"]
            self.sound(t, "pop", 640)
            s1 = self.put("b", b["zh"], t + 0.25, sub=f"{b['zh']}\n{b['vi']}")
            if r and x["price"] != k["rounds"][r - 1]["price"]:
                self.sound(s1, "click")
            to = [grid(s1 + 0.4 + 0.35 * j) for j in range(2)]
            for j, y in enumerate(to):
                self.sound(y, "pop", 460 + 90 * j)
            self.t = to[-1] + 0.5
            c0, c1 = self.count(DEAL)
            self.right(c1)
            z = self.put("a", x["opts"][x["ans"]]["t"], c1 + 0.75)
            self.t = z + 0.4
            self.line(x["why"], f"c{i + 1}-r{r + 1}", after=0.6)
            asks.append({"b": {**b, "py": pinyin(b["zh"], b.get("py"))}, "price": x["price"], "opts": x["opts"], "ans": x["ans"], "note": x["note"],
                         "t": t, "talk": [[t + 0.25, s1]], "s1": s1, "to": to, "c0": c0, "c1": c1, "ta": c1, "z": self.t})
        d = grid(self.t)
        self.sound(d, "bells")
        self.line(k["done"], f"c{i + 1}-done", at=d + 0.4, after=0.9)
        self.scene("deal", a, item=k["item"], name=k["name"], purse=k["purse"], won=k["won"], asks=asks, td=d)

    def map(self, i, c):
        """A town seen from above. `asks`: somebody tells the way, twice; the viewer finds the place, then the arrow walks there.
        `rounds`: a stranger asks and the viewer picks how to tell the way to `goal`; the arrow goes on from where it stands. A later
        map without `places` is the first one again. The end of every walk is worked out here and must be the place it names."""
        k, a, asks = c["map"], self.t, []
        places = [p.split("|") for p in next(x["map"] for x in self.spec["chapters"] if "map" in x)["places"]]
        names = [p[0] for p in places]
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(k["say"], f"c{i + 1}-map", after=0.5)
        at = k.get("from")
        for r, x in enumerate(k.get("asks", []) + k.get("rounds", [])):
            t, own = grid(self.t), "b" in x
            at = x.get("from", at)
            pts, h = walk(at, x.get("go", ""))
            end, place = [*pts[-1], h], -1
            if "side" in x:
                col, row = beside(end, x["side"])
                place = row * 4 + col
                if names[place] != x["to"]:
                    raise SystemExit(f"map: {x.get('zh') or x['b']['zh']} ends at {names[place]}, not at {x['to']}")
            self.sound(t, "pop", 640 if own else 520)
            if own:
                b = x["b"]
                s1 = self.put("b", b["zh"], t + 0.25, sub=f"{b['zh']}\n{b['vi']}")
                to, talk = [grid(s1 + 0.4 + 0.35 * j) for j in range(2)], [[t + 0.25, s1]]
                for j, y in enumerate(to):
                    self.sound(y, "pop", 460 + 90 * j)
                self.t = to[-1] + 0.5
            else:
                z1 = self.put(x["who"], x["zh"], t + 0.25)
                b = grid(z1 + 0.6)
                z2 = self.put(x["who"], x["zh"], b, -15)
                self.t, talk = z2 + 0.15, [[t + 0.25, z1], [b, z2]]
            c0, c1 = self.count(DEAL)
            self.right(c1)
            far = sum(abs(p[0] - q[0]) + abs(p[1] - q[1]) for p, q in zip(pts, pts[1:], strict=False))
            w0 = grid(c1 + 0.7)
            w1 = grid(w0 + far * 0.9)
            if far:
                self.sound(w0 - 0.1, "whoosh")
            z = self.put("a", x["opts"][x["ans"]]["t"], c1 + 0.75) if own else self.put(x["who"], x["zh"], c1 + 0.75, sub=f"{x['zh']}\n{x['vi']}")
            if place >= 0:
                self.sound(max(w1, c1 + 0.4), "pop", 700)
            self.t = max(z, w1) + 0.4
            if "why" in x:
                self.line(x["why"], f"c{i + 1}-w{r + 1}", after=0.6)
            else:
                self.t = grid(self.t + 0.9)
            q = {"b": {**x["b"], "py": pinyin(x["b"]["zh"], x["b"].get("py"))}, "opts": x["opts"], "ans": x["ans"], "note": x["note"], "to": to} if own else {
                "zh": x["zh"], "py": pinyin(x["zh"], x["py"]), "vi": x["vi"]}
            asks.append({**q, "pts": pts, "h": at[2], "place": place, "w0": w0, "w1": w1, "t": t, "talk": talk, "c0": c0, "c1": c1, "ta": c1, "z": self.t})
            at = end
        d = grid(self.t)
        if "done" in k:
            self.sound(d, "bells")
            self.line(k["done"], f"c{i + 1}-done", at=d + 0.4, after=0.9)
        self.scene("map", a, places=[dict(zip(("zh", "vi", "pic"), p, strict=True)) for p in places], who=k["who"], goal=names.index(k["goal"]) if "goal" in k else -1,
                   asks=asks, td=d, won=k.get("won", ""))

    def find(self, i, c, kind):
        """`clock`: a time is said twice and the viewer finds its clock among four. `calendar`: something is said about a day and the
        viewer finds it on the page of a month. `tree`: somebody is described by their place in the family; the viewer finds them,
        then hears what to call them. `room`: somebody says where a thing goes at home; the viewer finds the place and the thing lands there."""
        k, a, asks = c[kind], self.t, []
        people = [person(x) for x in k.get("people", [])]
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(k["say"], f"c{i + 1}-{kind}", after=0.5)
        for x in k["asks"]:
            t = grid(self.t)
            self.sound(t, "pop", 520)
            z1 = self.put(x["who"], x["zh"], t + 0.25)
            b = grid(z1 + 0.6)
            z2 = self.put(x["who"], x["zh"], b, -15)
            self.t = z2 + 0.15
            c0, c1 = self.count(DEAL)
            self.right(c1)
            self.t = grid(self.put(x["who"], x["zh"], c1 + 0.75, sub=f"{x['zh']}\n{x['vi']}") + 0.4)
            more, named = {}, 0
            if kind == "room":
                more = {"item": x["item"], "tn": grid(c1 + 0.4)}
                self.sound(more["tn"], "pop", 700)
            if kind == "tree":
                n = next(p for p in people if p["zh"] == x["ans"])
                named = grid(self.t)
                self.sound(named, "pop", 700)
                self.t = grid(self.put("a", n["zh"], named + 0.15, -10, sub=f"{n['zh']}: {n['vi']}") + 0.4)
                more = {"name": n["zh"], "npy": pinyin(n["zh"], n["py"]), "nvi": n["vi"], "tn": named}
            if "why" in x:
                self.line(x["why"], f"c{i + 1}-w{len(asks) + 1}", after=0.6)
            else:
                self.t = grid(self.t + 0.9)
            asks.append({"zh": x["zh"], "py": pinyin(x["zh"], x["py"]), "vi": x["vi"], **more, "ans": x["ans"], "clocks": x.get("clocks", []), "rows": x.get("rows"), "t": t,
                         "talk": [[t + 0.25, z1], [b, z2]], "c0": c0, "c1": c1, "ta": c1, "z": self.t})
        month = {}
        if kind == "calendar":
            d = date.fromisoformat(k["today"])
            month = {"title": k["title"], "today": d.day, "skip": d.replace(day=1).weekday(), "days": monthrange(d.year, d.month)[1],
                     "pics": {int(n): p for n, p in k.get("pics", {}).items()}}
        self.scene(kind, a, asks=asks, **month, **({"people": people, "links": k["links"]} if people else {}),
                   **({"spots": [dict(zip(("zh", "vi", "pic"), y.split("|"), strict=True)) for y in k["spots"]]} if "spots" in k else {}))

    def menu(self, i, c):
        """A menu with prices. `asks`: a guest orders and the viewer finds the dishes, or adds up the bill (`sum`). `rounds`: the
        waiter speaks, the viewer picks what to answer, and what they order (`add`) goes on their own bill. A later menu
        without `dishes` is the first one again."""
        k, a, asks = c["menu"], self.t, []
        m = next(x["menu"] for x in self.spec["chapters"] if "menu" in x)
        dishes = [dish(x) for x in m["dishes"]]
        rows = {x["zh"]: n for n, x in enumerate(dishes)}
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(k["say"], f"c{i + 1}-menu", after=0.5)
        for r, x in enumerate(k.get("asks", [])):
            t, sub = grid(self.t), f"{x['zh']}\n{x['vi']}"
            self.sound(t, "pop", 520)
            if "sum" in x:
                self.line(x["say"], f"c{i + 1}-m{r + 1}", at=t + 0.25, after=0.15)
                talk = []
            else:
                z1 = self.put(x["who"], x["zh"], t + 0.25)
                b = grid(z1 + 0.6)
                z2 = self.put(x["who"], x["zh"], b, -15)
                self.t, talk = z2 + 0.15, [[t + 0.25, z1], [b, z2]]
            c0, c1 = self.count(BILL if "sum" in x else THINK)
            self.right(c1)
            self.t = grid(self.put(x["who"], x["zh"], c1 + 0.6, sub=sub) + 1.5)
            asks.append({"zh": x["zh"], "py": pinyin(x["zh"], x["py"]), "vi": x["vi"], "q": x.get("q", "Khách gọi món nào?"), "sum": x.get("sum", 0),
                         "find": [[rows[d], n] for d, n in x["find"].items()], "t": t, "talk": talk, "c0": c0, "c1": c1, "ta": c1, "z": self.t})
        for r, x in enumerate(k.get("rounds", [])):
            t, b = grid(self.t), x["b"]
            self.sound(t, "pop", 640)
            s1 = self.put("b", b["zh"], t + 0.25, sub=f"{b['zh']}\n{b['vi']}")
            to = [grid(s1 + 0.4 + 0.35 * j) for j in range(2)]
            for j, y in enumerate(to):
                self.sound(y, "pop", 460 + 90 * j)
            self.t = to[-1] + 0.5
            c0, c1 = self.count(DEAL)
            self.right(c1)
            self.t = self.put("a", x["opts"][x["ans"]]["t"], c1 + 0.75) + 0.4
            self.line(x["why"], f"c{i + 1}-r{r + 1}", after=0.6)
            asks.append({"b": {**b, "py": pinyin(b["zh"], b["py"])}, "opts": x["opts"], "ans": x["ans"], "note": x["note"], "add": [[rows[d], n] for d, n in x.get("add", {}).items()],
                         "t": t, "talk": [[t + 0.25, s1]], "to": to, "c0": c0, "c1": c1, "ta": c1, "z": self.t})
        end = {}
        if "done" in k:
            end = {"td": grid(self.t), "won": k["won"]}
            self.sound(end["td"], "bells")
            self.line(k["done"], f"c{i + 1}-done", at=end["td"] + 0.4, after=0.9)
        self.scene("menu", a, title=m["title"], name=m["name"], dishes=dishes, asks=asks, **end)

    def profile(self, i, c):
        """A card with facts about a person. Rows with `zh`: somebody says one sentence, twice, and the viewer guesses what the card
        gets. Rows with `b`: the viewer answers the question with their own facts in a frame (`frame`, a gap is ＿＿), then hears a
        model. `run`: all the frames once more, one after another, and the viewer says them without a stop."""
        k, a, asks, end = c["profile"], self.t, [], {}
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(k["say"], f"c{i + 1}-card", after=0.5)
        for x in k["rows"]:
            t, own = grid(self.t), "b" in x
            said, who = (x["model"], "a") if own else (x, k["who"])
            self.sound(t, "pop", 640 if own else 520)
            if own:
                z1 = self.put("b", x["b"]["zh"], t + 0.25, sub=f"{x['b']['zh']}\n{x['b']['vi']}")
                talk, tf = [[t + 0.25, z1]], grid(z1 + 0.35)
                self.sound(tf, "pop", 480)
                self.t = tf + 0.5
            else:
                z1 = self.put(who, x["zh"], t + 0.25)
                b = grid(z1 + 0.6)
                z2 = self.put(who, x["zh"], b, -15)
                self.t, talk, tf = z2 + 0.15, [[t + 0.25, z1], [b, z2]], 0
            c0, c1 = self.count(OWN if own else THINK)
            self.right(c1)
            self.t = grid(self.put(who, said["zh"], c1 + 0.6, sub=f"{said['zh']}\n{said['vi']}") + (1.0 if own else 1.5))
            r = {"pic": x["pic"], "label": x["label"], "zh": said["zh"], "py": pinyin(said["zh"], said["py"]), "vi": said["vi"]}
            r |= {"b": {**x["b"], "py": pinyin(x["b"]["zh"], x["b"]["py"])}, "hint": x["hint"], "frame": x["frame"], "fpy": x["fpy"], "tf": tf} if own else {"q": x["q"], "show": x["show"]}
            asks.append({**r, "t": t, "talk": talk, "c0": c0, "c1": c1, "ta": c1, "z": self.t})
        if "run" in k:
            r, t = k["run"], grid(self.t)
            self.sound(t, "whoosh")
            self.line(r["say"], f"c{i + 1}-run", at=t + 0.3, after=0.3)
            g0, step = grid(self.t), r["secs"] / len(asks)
            for n in range(r["secs"]):
                self.sound(g0 + n, "wood", n % 2)
            for n in range(len(asks)):
                self.sound(g0 + n * step, "pop", 440 + 40 * n)
            self.t = td = grid(g0 + r["secs"])
            end = {"run": {"t": t, "g0": g0, "g1": td, "text": r["text"], "secs": r["secs"]}, "td": td, "won": r["won"]}
            self.sound(td, "bells")
            self.line(r["done"], f"c{i + 1}-done", at=td + 0.4, after=0.9)
        self.scene("profile", a, title=k["title"], pic=k.get("pic", ""), asks=asks, **end)

    @staticmethod
    def field(top, hide=None, bottom=1114):
        """The part of a 1080x1920 clip that the page shows in 860x740: from `top` down to the burned-in subtitles (`bottom`), not
        more than 1070x920. And where our own card lies over the old one, in pixels of the page; one that starts above the field hangs from
        its edge (`tab`), one that ends below it stands on the lower edge (`foot`)."""
        h = min(920, bottom - top)
        w = 2 * round(h * 860 / 740 / 2)
        f = [(1080 - w) // 2, top, w, h]
        if not hide:
            return f, None
        k, y = 860 / w, max(hide[1], top)
        up, end = round((y - top) * k - 8), round((hide[1] + hide[3] - top) * k + 8)
        return f, {"x": round((hide[0] - f[0]) * k - 8), "y": up, "w": round(hide[2] * k + 16), "h": min(end, 740) - up,
                   "tab": hide[1] < top, "foot": end > 740}

    def situation(self, n, x):
        """A short scene from a clip: heard first, without any text and with one question; then line by line with the text, a
        slow reading and time to repeat."""
        a, f, lines, vids = self.t, x["clip"], [spoken(s) for s in x["lines"]], []
        field, hide = self.field(x.get("top", 150), x.get("hide"), x.get("bottom", 1114))
        bare = [{} if i in x.get("on", [i]) else {"bare": 1} for i in range(1, len(lines) + 1)]  # lines without the old card
        look = {"title": x["title"], "field": field, "hide": hide, "no_p": n}
        self.sound(a, "whoosh")
        self.t += 0.35
        b, e, _ = self.line(x["ask"], f"s{n:02d}-q", after=0.3)
        to = [grid(e - 0.5), grid(e - 0.15)]
        for i, t in enumerate(to):
            self.sound(t, "pop", 460 + 90 * i)
        for s, no in zip(lines, bare, strict=True):
            self.t, v = self.play(f, s, self.t)
            vids.append(v | no)
        self.t += 0.1
        c0, c1 = self.count(FIND)
        self.right(c1)
        self.t = grid(c1 + 1.7)
        self.scene("watch", a, q=x["ask"], opts=x["opts"], ans=x["ans"], to=to, c0=c0, c1=c1, ta=c1, vids=vids, **look)
        a, rows, vids = self.t, [], []
        self.sound(a, "whoosh")
        self.t += 0.3
        for s, no in zip(lines, bare, strict=True):
            t = grid(self.t)
            z, v = self.play(f, s, t, sub=True)
            vids.append(v | no)
            s1 = grid(z + 0.3)
            z = self.put(s["who"], s["zh"], s1, -30)
            r0 = grid(z + 0.15)
            r1 = grid(r0 + max(1.5, (z - s1) * 1.05 + 0.4))
            self.sound(r0, "pop", 640)
            rows.append({k: s[k] for k in ("zh", "py", "vi", "word")} | {"t": t, "r0": r0, "r1": r1})
            self.t = r1 + 0.15
        self.t = grid(self.t + 0.3)
        self.scene("learn", a, rows=rows, vids=vids, **look)

    def table(self, i, c):
        """The words of a part in one table, each in Chinese and Vietnamese."""
        a, items = self.t, []
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(c.get("table_say", "Ôn lại các từ vừa gặp. Nhìn chữ và đọc theo."), "table", after=0.4)
        for k, x in enumerate(c["table"]):
            zh, py, vi = x.split("|")
            t = grid(self.t)
            self.sound(t, "pop", 440 + 40 * (k % 5))
            z = self.put("a", zh, t + 0.15, -20)
            v = grid(z + 0.9)  # time to say what it means
            self.t = grid(self.put("vi", vi, v, rid=f"c{i + 1}-v{k + 1}") + 0.45)
            items.append({"zh": zh, "py": py.split(), "vi": vi, "t": t, "v": v, "z": self.t})
        self.t = grid(self.t + 0.4)
        self.scene("table", a, items=items)

    def write(self, n, p, strokes):
        w, a = p["write"], self.t
        self.sound(a, "whoosh")
        self.t += 0.35
        _, e, _ = self.line(w["say"], f"p{n:02d}-w", after=0)
        dt = 0.62
        t = grid(a + 1.3)
        times = []
        for _ in range(strokes[w["ch"]]):
            times.append(grid(t))
            self.sound(t, "pen")
            t += dt + 0.16
        self.sound(t + 0.05, "bells")
        self.t = grid(max(e, t) + 1.1)
        i = [c for c in p["zh"] if HANZI.match(c)].index(w["ch"])
        self.scene("write", a, ch=w["ch"], hv=w["hv"], py=p["py"][i], tip=w["tip"], t=times, dt=dt, no_p=n)

    def say(self, n, p):
        a, turns, talk = self.t, [], []
        self.sound(a, "whoosh")
        self.t += 0.4
        zh = p.get("read", p["zh"])
        for rate, label in ((-30, "Nghe chậm"), (0, "Nghe tốc độ thường")):
            t = grid(self.t)
            z = self.put("a", zh, t, rate)
            talk.append([t, z])
            r0 = grid(z + 0.3)
            r1 = grid(r0 + max(1.5, (z - t) * 1.15 + 0.6))
            self.sound(r0, "pop", 640)
            turns.append({"a": t, "label": label, "r0": r0, "r1": r1})
            self.t = r1 + 0.25
        self.scene("say", a, p=self.head(p), turns=turns, talk=talk, no_p=n)

    def talk(self, i, c):
        k, a = c["talk"], self.t
        self.sound(a, "whoosh")
        self.t += 0.35
        self.line(k["say"], f"c{i + 1}-talk", after=0.4)
        passes, talk = [], {"a": [], "b": []}
        for r, mode in enumerate(("text", k["again"])):
            if r:
                self.sound(self.t, "whoosh")
                self.t += 0.3
                self.line(k.get("turn", "Nghe lại, lần này không có chữ. Bạn hiểu được mấy câu?"), f"c{i + 1}-again", after=0.4)
            lines, p0 = [], passes and self.t or a
            for x in k["lines"]:
                t = grid(self.t)
                you = mode == "role" and x["who"] == k["role"]
                self.sound(t, "pop", 640 if x["who"] == "b" else 480)
                if you:  # the viewer speaks: time for it and no voice
                    secs = self.v.dur((x["who"], x["zh"], 0)) if not self.dry else 1
                    e = grid(t + 1.2 + secs * 1.5)
                    self.t = e + 0.2
                else:
                    e = self.put(x["who"], x["zh"], t + 0.15, sub=None if mode != "text" else f"{x['zh']}\n{x['vi']}")
                    talk[x["who"]].append([t + 0.15, e])
                    self.t = e + (0.9 if mode == "text" else 0.6)
                lines.append({"who": x["who"], "zh": x["zh"], "py": pinyin(x["zh"], x.get("py")), "vi": x["vi"], "you": x.get("you", ""),
                              "t": t, "e": grid(e), "mode": "you" if you else "nosub" if mode == "nosub" else "text"})
            title = k["place"] + (" · Nghe lại, không có chữ" if mode == "nosub" else " · Đến lượt bạn" if mode == "role" else "")
            passes.append({"a": grid(p0), "z": grid(self.t), "title": title, "lines": lines})
        self.t = grid(self.t + 0.5)
        self.scene("talk", a, passes=passes, talkA=talk["a"], talkB=talk["b"])

    def quick(self):
        q, a = self.spec["quick"], self.t
        self.ch, self.pill = 1, q["title"]
        self.marks.append((a, q["title"] + ": chỉ nghe, không nhìn chữ"))
        self.sound(a, "whoosh")
        self.t += 0.4
        self.line(q["say"], "quick", after=0.5)
        items = []
        for n in q["ids"]:
            p = self.phrases[n - 1]
            t = grid(self.t)
            self.sound(t, "pop", 520)
            z = self.put("a", p.get("read", p["zh"]), t + 0.25)
            self.t = z + 0.2
            c0, c1 = self.count(THINK)
            self.right(c1)
            z2 = self.put("a", p.get("read", p["zh"]), c1 + 0.6)
            self.t = grid(z2 + 0.9)
            items.append({"p": self.head(p), "t": t, "s0": t + 0.25, "s1": z, "c0": c0, "c1": c1, "ta": c1, "z": self.t})
        self.scene("quick", a, title=q["title"], items=items, **({"q": q["q"]} if "q" in q else {}))

    def end(self):
        a, tn = self.t, 0
        self.pill = "Tổng kết"
        self.marks.append((a, "Tính điểm"))
        self.sound(a, "whoosh")
        self.t += 0.4
        for i in range(3):
            self.sound(a + 0.5 + i * 0.35, "pop", 440 + 80 * i)
        for i, x in enumerate(self.spec["end"]):
            tn, _, _ = self.line(x["say"], f"end{i}", after=0.45)
        self.t += 11  # room for YouTube's end screen
        self.scene("end", a, score=self.spec["score"], next=self.spec["next"], tn=tn)

    def listen(self):
        """To listen to with closed eyes: every sentence slowly, its meaning, slowly again, then at normal speed by the other
        voice. The silences between them grow with `gap`."""
        n, (r0, r1, r2, r3, r4) = 0, (x * self.gap for x in REST)
        for i, c in enumerate(self.spec["chapters"]):
            self.ch, self.pill = i, f"Phần {i + 1} · {c['title']}"
            a = self.t
            self.marks.append((a, f"Phần {i + 1}: {c['title']}"))
            self.sound(a + 0.2, "bowl")
            self.t += 1.6
            self.line(c["intro"], f"c{i + 1}", after=1.6)
            self.scene("chap", a, no=i + 1, title=c["title"])
            for p in map(sentence, c["lines"]):
                n += 1
                a = self.t
                z = self.put("a", p["zh"], a + r0, SLOW)
                v = grid(z + r1)
                z = self.put("vi", p["vi"], v, -10, rid=f"s{n:03d}")
                z = self.put("a", p["zh"], z + r2, SLOW)
                self.t = grid(self.put("b", p["zh"], z + r3, EASY) + r4)
                self.scene("hear", a, p=self.head(p), v=v, no_p=n)
        a, self.pill = self.t, ""
        self.marks.append((a, "Chúc ngủ ngon"))
        self.sound(a + 0.2, "bowl")
        self.t += 1.6
        for i, x in enumerate(self.spec["end"]):
            self.line(x["say"], f"end{i}", after=0.8)
        self.t = grid(self.t + 14)  # room for YouTube's end screen while the river fades
        self.scene("bye", a, title=self.spec["bye"][0], sub=self.spec["bye"][1])
        return self

    def run(self, strokes):
        self.marks.append((0, "Bắt đầu"))
        self.open()
        if self.calm:
            return self.listen()
        n = 0
        for i, c in enumerate(self.spec["chapters"]):
            self.chapter(i, c)
            for g, x in enumerate(c.get("recall", [])):
                self.drill(n, [word(w) for w in x["words"]], x, f"c{i + 1}-r{g + 1}", learned=False)
            if "merge" in c:
                self.merge(i, c)
            for g, x in enumerate(c.get("groups", [])):
                ws = [word(w) for w in x["words"]]
                if "tip" in ws[0]:
                    self.chars(n, ws, strokes)
                else:
                    self.words(n, ws)
                n += len(ws)
                self.drill(n, ws, x["drill"], f"c{i + 1}-d{g + 1}")
            if "board" in c:
                self.board(i, c)
            for x in c.get("situations", []):
                n += 1
                self.situation(n, x)
            if "table" in c:
                self.table(i, c)
            for g, x in enumerate(c.get("games", [])):
                self.game(n, {"game": x}, f"c{i + 1}-g{g + 1}")
            if "write" in c:
                w = next(p for p in self.phrases[:n][::-1] if c["write"]["ch"] in p["zh"])
                self.write(n, {**w, "write": c["write"]}, strokes)
            for p in c.get("phrases", []):
                n += 1
                a = self.t
                self.marks.append((a, None if p.get("first") else p))
                steps = [self.game, self.teach] if p.get("first") else [self.teach, self.game]
                for f in steps:
                    f(n, p)
                if "write" in p:
                    self.write(n, p, strokes)
                self.say(n, p)
            if "digits" in c:
                self.digits(i, c)
            if "talk" in c:
                self.talk(i, c)
            if "deal" in c:
                self.deal(i, c)
            if "menu" in c:
                self.menu(i, c)
            if "map" in c:
                self.map(i, c)
            for x in ("clock", "calendar", "tree", "room"):
                if x in c:
                    self.find(i, c, x)
            if "profile" in c:
                self.profile(i, c)
        self.quick()
        self.end()
        self.t = grid(self.t)
        return self


# ---------- sound ----------
def effects():
    """The Panda films' interactive sounds (social-marketing films/*/sound.js), a few of them, in numpy."""
    import numpy as np

    rng = np.random.default_rng(7)

    def mk(d, f):
        t = np.arange(int(SR * d)) / SR
        x = f(t)
        x = x / max(1e-6, np.abs(x).max())
        k = int(SR * 0.012)
        x[-k:] *= np.linspace(1, 0, k)
        return x.astype(np.float32)

    def band(d, lo, hi):
        n = int(SR * d)
        spec, f = np.fft.rfft(rng.standard_normal(n)), np.fft.rfftfreq(n, 1 / SR)
        return np.fft.irfft(spec * np.exp(-(((np.log(f + 1) - np.log((lo * hi) ** 0.5)) / (np.log(hi / lo) / 2)) ** 2)), n)

    hz = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
    bell = lambda m: mk(1.3, lambda t: (np.sin(2 * np.pi * hz(m) * t) * np.exp(-t * 3.2) + 0.3 * np.sin(4 * np.pi * hz(m) * t) * np.exp(-t * 5)) * np.minimum(1, t / 0.003))  # noqa: E731
    noise = band(0.34, 1200, 4600)
    pen = band(0.3, 1800, 5200)

    def bells():
        out = np.zeros(int(SR * 1.6), np.float32)
        for i, m in enumerate((79, 83, 86, 91)):
            b, at = bell(m), int(SR * 0.05 * i)
            out[at : at + len(b)] += b * 0.06
        return out

    wood = [mk(0.3, lambda t, m=m: (np.sin(2 * np.pi * hz(m) * t) + 0.5 * np.sin(2 * np.pi * hz(m) * 2.76 * t) * np.exp(-t * 20)) * np.exp(-t * 14)) for m in (84, 79)]
    return {
        "pop": lambda f=480: 0.13 * mk(0.13, lambda t: np.sin(2 * np.pi * (f * t + f * 3.5 * t * t)) * np.exp(-t * 32) * np.minimum(1, t / 0.002)),
        "click": lambda: 0.2 * mk(0.05, lambda t: np.sin(2 * np.pi * 2600 * t) * np.exp(-t * 300) + 0.5 * np.sin(2 * np.pi * 240 * t) * np.exp(-t * 130)),
        "wood": lambda i=0: 0.11 * wood[i],
        "whoosh": lambda: 0.05 * mk(0.34, lambda t: noise[: len(t)] * np.sin(np.pi * t / 0.34) ** 1.5),
        "pen": lambda: 0.045 * mk(0.3, lambda t: pen[: len(t)] * np.minimum(1, t / 0.02) * np.exp(-t * 7)),
        "bells": bells,
        "bowl": lambda: 0.05 * mk(4.0, lambda t: (np.sin(2 * np.pi * 392 * t) + 0.35 * np.sin(2 * np.pi * 1064 * t) * np.exp(-t * 2)) * np.exp(-t * 1.3) * np.minimum(1, t / 0.03)),
    }


def river(n, rms=0.006):
    """A quiet river for `n` samples, 24 dB under the voices: soft noise that swells slowly, a loop of 40 seconds without a seam."""
    import numpy as np

    m = SR * 40
    f = np.fft.rfftfreq(m, 1 / SR)
    noise = np.fft.rfft(np.random.default_rng(3).standard_normal(m)) * np.exp(-((np.log((f + 1) / 520) / 0.95) ** 2))
    t = np.arange(m) / m * 2 * np.pi
    x = np.fft.irfft(noise, m) * (1 + 0.22 * np.sin(3 * t) + 0.14 * np.sin(7 * t + 1))
    x = (x * (rms / np.sqrt((x**2).mean()))).astype(np.float32)
    out = np.resize(x, n)
    k = min(n // 2, SR * 8)
    out[:k] *= np.linspace(0, 1, k, dtype=np.float32)
    out[n - k :] *= np.linspace(1, 0, k, dtype=np.float32)
    return out


def mix(b, dst):
    import numpy as np
    import soundfile as sf

    out, fx = np.zeros(int((b.t + 1) * SR), np.float32), effects()

    def add(x, t):
        i = int(round(t * SR))
        out[i : i + len(x)] += x

    for a, _, key in b.clips:
        add(b.v.got[key], a)
    for t, name, *args in b.fx:
        add(fx[name](*args), t)
    out = out[: int(b.t * SR)]
    if b.calm:
        out += river(len(out))
    raw = dst.with_suffix(".wav")
    sf.write(raw, np.clip(out, -1, 1), SR, subtype="PCM_16")
    log = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-i", str(raw), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    lufs = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af",
                    f"volume={-15 - lufs:.2f}dB,alimiter=limit=0.84:level=disabled", "-c:a", "aac", "-b:a", "160k", str(dst)], check=True)
    raw.unlink()
    print(f"sound: {b.t:.1f} s, {lufs:.1f} -> -15 LUFS")


# ---------- page ----------
def looks(text, theme):
    """A theme (themes/*.css) with its fonts and pictures as CSS, and the address part that asks for exactly the Chinese
    characters used in `text`."""
    import urllib.parse

    def uri(name, kind, folder=ASSETS):
        return f"data:{kind};base64,{base64.b64encode((folder / name).read_bytes()).decode()}"

    css = (HERE / "themes" / f"{theme}.css").read_text()
    text += "".join(re.findall(r"content:'(.)'", css))
    hanzi = urllib.parse.quote("".join(sorted(set(re.findall(r"[\u3000-\u303f\u3400-\u9fff\uff00-\uffef…]", text)))))
    if theme != "panda":
        if (HERE / "themes" / f"{theme}.webp").exists():  # its painting
            css += f":root{{--hero:url({uri(theme + '.webp', 'image/webp', HERE / 'themes')})}}\n"
        if (HERE / "themes" / f"{theme}-badge.webp").exists():  # the round picture of its title scenes
            css += f":root{{--badge:url({uri(theme + '-badge.webp', 'image/webp', HERE / 'themes')})}}\n"
        return css, hanzi
    faces = {"BG": "bricolage-grotesque-latin", "BGV": "bricolage-grotesque-vietnamese", "IN": "inter-latin", "INV": "inter-vietnamese"}
    css += "".join(f"@font-face{{font-family:{k};font-weight:100 900;src:url({uri(v + '-wght-normal.woff2', 'font/woff2')})}}\n" for k, v in faces.items())
    css += f":root{{--hero:url({uri('hero.webp', 'image/webp')});--pa:url({uri('panda-speaking.webp', 'image/webp')});--pb:url({uri('panda-business.webp', 'image/webp')})}}\n"
    return css, hanzi


def links(pics, theme):
    """Google's fonts: the emoji font for the pictures of the words (the same drawings on the Mac and on Colab), and the letters
    of a theme without the Pandas, whose two speakers are emoji too."""
    import urllib.parse

    signs = "".join(sorted(set(re.findall(r"[^\x00-\x7f–]", re.sub(r"svg:\w+", "", "".join(pics) + ("" if theme == "panda" else "👩👨"))))))
    href = f"https://fonts.googleapis.com/css2?family=Noto+Color+Emoji&display=block&text={urllib.parse.quote(signs)}"
    letters = "https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@500;600;700;800&display=block"
    return "".join(f'<link href="{x}" rel="stylesheet">' for x in ([href] if signs else []) + ([letters] if theme != "panda" else []))


def footage(b):
    """clip -> the seconds of it that the page shows, for capture.py: from, to, and the field of the picture."""
    out = {}
    for s in b.scenes:
        for v in s.get("vids", []):
            o = out.setdefault(v["f"], [v["s"], 0, s["field"]])
            o[0], o[1] = min(o[0], v["s"]), max(o[1], round(v["s"] + v["n"] / FPS, 3))
    return out


def page(b, spec, glyphs, dst):
    tl = json.dumps({"scenes": b.scenes, "count": len(b.phrases), "dur": b.t, "unit": spec.get("unit", "Câu"), "clips": footage(b)}, ensure_ascii=False)
    theme = spec.get("theme", "bac-ha")
    css, hanzi = looks(tl, theme)
    html = (HERE / "page.html").read_text()
    for k, x in (("%%PICS%%", links([x.get("pic", "") + x.get("item", "") for x in [*b.phrases, *b.scenes, *(d for s in b.scenes for d in [*s.get("dishes", []), *s.get("asks", []), *(s["items"] if s["k"] == "drill" else [])])]], theme)), ("%%HANZI%%", hanzi), ("%%FONTS%%", css), ("%%TL%%", tl), ("%%STROKES%%", json.dumps(glyphs))):
        html = html.replace(k, x)
    dst.write_text(html)


def cover(path):
    """1920x1080: the promise in 2-5 words and one Panda with a Chinese word, three word cards (`words`: "学生|xuésheng|🎒"), or
    a picture from a clip with the word (`photo`: clip, second, then x, y and height of the part, without old text in it).
    Bottom right stays free (YouTube's time badge)."""
    spec, d = load(path)
    c = spec["cover"]
    cards = [w.split("|") for w in c.get("words", [])]
    theme = spec.get("theme", "bac-ha")
    css, hanzi = looks(c.get("zh", "") + "".join(w[0] for w in cards), theme)
    if cards:
        art = '<div class="grid">' + "".join(f'<p><em>{pic}</em><i style="font-size:{min(60, 640 // len(py))}px">{py}</i><b style="font-size:{min(158, 390 // len(zh))}px">{zh}</b></p>' for zh, py, pic in cards) + "</div>"
    else:
        who = '<div class="pa pd"></div>'
        if "photo" in c:
            clip, at, x, y, h = c["photo"]
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(at), "-i", str(d / "clips" / clip), "-frames:v", "1", "-update", "1",
                            "-vf", f"crop={round(h * 690 / 956)}:{h}:{x}:{y},scale=1380:-2:flags=lanczos", "-q:v", "2", str(d / "cover-photo.jpg")], check=True)
            who = '<img src="cover-photo.jpg" alt="">'
        art = f'{who}<div class="bub"><i>{c["py"]}</i><b>{c["zh"]}</b></div>'
    part = "" if "part" not in c else f'<div class="part"><i style="width:{c["part"][0] / c["part"][1]:.1%}"></i></div>'  # lesson 3 of 22
    html = (HERE / "cover.html").read_text()
    for k, x in (("%%HANZI%%", hanzi), ("%%FONTS%%", css), ("%%BIG%%", "<br>".join(c["big"])), ("%%SUB%%", c["sub"]), ("%%SIZE%%", f' style="font-size:{c["size"]}px"' if "size" in c else ""), ("%%PART%%", part), ("%%ART%%", art), ("%%PICS%%", links((w[2] for w in cards), theme))):
        html = html.replace(k, x)
    (d / "cover.html").write_text(html)
    capture(d, "cover.html", "--still", "cover")
    print((d / "still-cover.jpg").rename(d / f"course-{spec['slug']} - thumbnail 16x9.jpg"))


def stamp(t, srt=True):
    ms = int(round(t * 1000))
    if srt:
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    return f"{ms // 60000:02d}:{ms // 1000 % 60:02d}"


def problems(b):
    """What must never happen: two voices at once, or an answer before its time is up."""
    bad = []
    c = sorted(b.clips)
    bad += [f"two voices at {y[0]:.2f}: {x[2][1]} / {y[2][1]}" for x, y in zip(c, c[1:], strict=False) if y[0] < x[1] - 0.02]
    think = [(s["c0"], s["c1"]) for s in b.scenes if "c0" in s] + [(x["c0"], x["c1"]) for s in b.scenes for x in s.get("asks", s["items"] if s["k"] == "quick" else [])]
    bad += [f"a voice speaks during the countdown at {a:.2f}: {k[1]}" for a, z, k in c for x, y in think if a < y - 0.02 and z > x + 0.02]
    bad += [f"scene {s['k']} at {s['a']} does not start where the last one ends" for r, s in zip(b.scenes, b.scenes[1:], strict=False) if abs(r["z"] - s["a"]) > 0.05]
    return bad


def load(path):
    spec = json.loads(Path(path).read_text())
    d = WORK / spec["slug"]
    d.mkdir(parents=True, exist_ok=True)
    return spec, d


def timeline(spec, v, strokes):
    """The lesson with its real voices. `minutes`: a listening video is exactly that long, its silences make up the difference."""
    b = Build(spec, v, False).run(strokes)
    if "minutes" in spec:
        gap = 1 + (spec["minutes"] * 60 - b.t) / (sum(REST) * len(b.phrases))
        if not 0.7 <= gap <= 1.8:
            sys.exit(f"{len(b.phrases)} sentences do not fill {spec['minutes']} minutes well: {b.t / 60:.0f} minutes with normal silences")
        b = Build(spec, v, False, gap).run(strokes)
    return b


def build(path):
    import stroke

    spec, d = load(path)
    stroke.CACHE = WORK / "cache"
    glyphs = {ch: stroke.load_char(ch) for ch in writes(spec)}
    glyphs = {k: {"strokes": g["strokes"], "medians": g["medians"]} for k, g in glyphs.items()}
    strokes = {k: len(g["strokes"]) for k, g in glyphs.items()}
    v = Voice(spec["slug"])
    Build(spec, v, True).run(strokes)
    print(f"voices: {len(v.want)}", flush=True)
    v.load()
    b = timeline(spec, v, strokes)
    if bad := problems(b):
        sys.exit("\n".join(bad))
    mix(b, d / "mix.m4a")
    page(b, spec, glyphs, d / "page.html")
    (d / "timeline.json").write_text(json.dumps({"dur": b.t, "scenes": [{k: s[k] for k in ("k", "a", "z")} | {"n": s.get("no_p")} for s in b.scenes],
                                                 "marks": [[t, x if isinstance(x, str) else None] for t, x in b.marks]}, ensure_ascii=False))
    srt = "\n".join(f"{i}\n{stamp(a)} --> {stamp(z)}\n{x}\n" for i, (a, z, x) in enumerate(sorted(b.subs), 1))
    (d / f"course-{spec['slug']}.srt").write_text(srt)
    print(f"{d}: {stamp(b.t, False)}, {len(b.scenes)} scenes")
    if os.environ.get("PINYIN"):
        for s in b.scenes:
            for x in [s[k] for k in ("la", "lb") if k in s] + [x for p in s.get("passes", [])[:1] for x in p["lines"]] + s.get("flash", []):
                print(x["zh"], " ".join(x["py"]))


def chapters(d):
    return [(t, x) for t, x in json.loads((d / "timeline.json").read_text())["marks"] if x]


def script(path):
    spec, _ = load(path)
    v = Voice(spec["slug"])
    Build(spec, v, True).run(dict.fromkeys(writes(spec), 5))
    seen = {}
    for (who, text, _), rid in v.want.items():
        if who == "vi":
            if seen.setdefault(rid, text) != text:  # one recording cannot be two lines
                sys.exit(f"two lines share the id {rid}: {seen[rid]!r} and {text!r}")
            print(f"{rid}\t{text}")


def captions(path):
    spec, d = load(path)
    lines = "\n".join(f"{stamp(t, False)} {x}" for t, x in chapters(d))
    words = "\n".join(f"{i}. {p['zh']} {''.join(p['py'])}: {p['vi']}" for i, p in enumerate(entries(spec), 1))
    text = spec["youtube"].replace("%%CHAPTERS%%", lines).replace("%%WORDS%%", words)
    (d / "captions.txt").write_text(f"=== YouTube ===\n{text}\n")
    sys.path.insert(0, str(SKILL.parent / "social-captions" / "scripts"))
    from captions import check

    errors, warnings, _ = check({"youtube": text}, wide=True)
    errors = [e for e in errors if e.startswith("youtube")]  # a long lesson goes to YouTube only
    print(*errors, *[w for w in warnings if w.startswith("youtube")], d / "captions.txt", sep="\n")
    if errors:
        sys.exit(1)


def capture(d, *args):
    subprocess.run([sys.executable, str(HERE / "capture.py"), *map(str, args)], cwd=d, check=True)


def render(path):
    spec, d = load(path)
    out = d / f"course-{spec['slug']}.mp4"
    if os.environ.get("RENDER_LOCAL") == "1":
        capture(d, "page.html", "mix.m4a", out)
    else:
        import remote

        cmd = ("pip -q install playwright && playwright install --with-deps chromium >/dev/null && "
               "cd w && python3 _assets/capture.py page.html mix.m4a ../out.mp4 && cd ..")
        remote.compose_here_or_exit("course", d, [d / "page.html", d / "mix.m4a"], {"capture.py": str(HERE / "capture.py")},
                                    cmd, str(out), name=f"course-{spec['slug']}")
    print(f"wrote {out}")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd, path, *rest = sys.argv[1:]
    if cmd == "still":
        capture(load(path)[1], "page.html", "--still", *rest)
    elif cmd == "sample":
        a, z = map(float, rest)
        if z - a > 90:
            sys.exit("a local sample is 90 s at most; use render for more")
        capture(load(path)[1], "page.html", "mix.m4a", f"sample-{int(a)}.mp4", "--from", a, "--to", z)
    elif cmd in ("build", "script", "render", "cover", "captions"):
        {"build": build, "script": script, "render": render, "cover": cover, "captions": captions}[cmd](path)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
