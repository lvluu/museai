"""Usage: stroke.py words/<slug>.json [--date=YYYY-MM-DD] [--preview=DIR] [--picture]
Run: uv run --no-project --python 3.12 --with pillow --with numpy --with soundfile --with edge-tts python scripts/stroke.py ...

One vertical (9:16, 1080x1920) "How to write <hanzi> | Cách viết từ <hanzi>" Short in the look of the channel's
series (reference: youtube.com/shorts/7YV4U8QT8ro, 很): a cream title card, then one large practice box where
every stroke is drawn in order (grey to blue to black), one character at a time, then an example sentence with
a picture on a yellow page, piano music under it all. No muse clips. The word is checked against ledger.json first: a word the series
already has is refused. Stroke data: hanzi-writer-data (Make Me a Hanzi), downloaded once per character from
cdn.jsdelivr.net and cached in scripts/.cache/hanzi/. Voice: edge-tts zh-CN-XiaoxiaoNeural. Music: "Hovering Thoughts" by Spence (YouTube Audio
Library, the track on the reference; STROKE_MUSIC for another file). Times measured on the reference's frames and sound.
--preview=DIR  write stills of the parts only (no voice, no video, ledger untouched)
--picture      draw the example picture from the word's "scene" text with the local museai server
"""

import asyncio
import base64
import hashlib
import io
import json
import os
import random
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import ledger
import numpy as np
import soundfile as sf
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H, FPS, SR = 1080, 1920, 30, 48000
HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
CACHE = HERE / ".cache"
DATA = "https://cdn.jsdelivr.net/npm/hanzi-writer-data@2.0.1/{}.json"
PINGFANG = (
    "/System/Library/AssetsV2/com_apple_MobileAsset_Font8/86ba2c91f017a3749571a82f2c6d890ac7ffb2fb"
    ".asset/AssetData/PingFang.ttc"
)
CJK = PINGFANG if Path(PINGFANG).exists() else "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONTS = {
    "zh": (CJK, 7 if CJK == PINGFANG else 0),
    "zh-serif": ("/System/Library/Fonts/Supplemental/Songti.ttc", 1),
    "serif": ("/System/Library/Fonts/Supplemental/Times New Roman.ttf", 0),
    "sans": ("/System/Library/Fonts/HelveticaNeue.ttc", 0),
    "bold": ("/System/Library/Fonts/HelveticaNeue.ttc", 1),
}
# colours and places measured on the reference
CREAM, SAGE, COVER_ORANGE = (241, 237, 225), (117, 132, 106), (224, 140, 90)
WHITE, ORANGE, GREY = (255, 255, 255), (226, 153, 80), (82, 82, 82)
PAPER, BORDER, GUIDE = (252, 252, 252), (222, 158, 70), (208, 208, 208)
GHOST, INK, BLUE, BLACK = (202, 202, 202), (0, 0, 0), (0, 0, 232), (10, 10, 10)
YELLOW = (243, 229, 115)
CAM, XANH = (232, 112, 20), (0, 90, 235)  # the two strokes a "choice" hook asks about, and their names in the question
BOX = (60, 772, 1020, 1710)  # practice box
COVER, GAP, BETWEEN, SCENE = 0.9, 0.2, 0.4, 4.3  # seconds: title card, after a stroke, a character; example
FIRST, SECOND = 0.95, 2.15  # the word is read twice as the writing starts
# the series' own track (YouTube Audio Library, free in YouTube videos; not for this public repo)
MUSIC = Path(os.environ.get("STROKE_MUSIC", Path.home() / "dev/museai-renders/music/Hovering Thoughts - Spence.mp3"))
VOICE, RATE = "zh-CN-XiaoxiaoNeural", -10
HOOK_VOICE, HOOK_RATE = "vi-VN-HoaiMyNeural", 0  # the Vietnamese opening line of a word with "hook"
HOLD = 0.9  # seconds the finished character stays under the answer


def font(face, size):
    path, index = FONTS[face]
    return ImageFont.truetype(path, size, index=index)


def fit(d, text, face, size, width):
    """The largest font of this face, up to size, that fits the text in width."""
    f = font(face, size)
    while d.textlength(text, font=f) > width and f.size > 24:
        f = font(face, f.size - 4)
    return f


def middle(d, text, cy, f, fill):
    d.text((W / 2, cy), text, font=f, fill=fill, anchor="mm")


def title_case(pinyin):
    p = "".join(pinyin)
    return p[:1].upper() + p[1:]


# ---------- stroke data ----------
def load_char(ch):
    f = CACHE / "hanzi" / f"{ch}.json"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        url = DATA.format(urllib.parse.quote(ch))
        f.write_bytes(urllib.request.urlopen(url, timeout=30).read())
    return json.loads(f.read_text())


def flatten(path):
    """Absolute M/L/Q/C/Z path of hanzi-writer-data -> polygon points (1024 space, y up)."""
    t = re.findall(r"[MLQCZ]|-?\d+\.?\d*", path)
    pts, i, cur = [], 0, (0.0, 0.0)
    while i < len(t):
        c = t[i]
        i += 1
        if c in "ML":
            cur = (float(t[i]), float(t[i + 1]))
            i += 2
            pts.append(cur)
        elif c == "Q":
            p1, p2 = (float(t[i]), float(t[i + 1])), (float(t[i + 2]), float(t[i + 3]))
            i += 4
            for k in range(1, 9):
                u = k / 8
                pts.append(
                    (
                        (1 - u) ** 2 * cur[0] + 2 * (1 - u) * u * p1[0] + u * u * p2[0],
                        (1 - u) ** 2 * cur[1] + 2 * (1 - u) * u * p1[1] + u * u * p2[1],
                    )
                )
            cur = p2
        elif c == "C":
            p1, p2, p3 = [(float(t[i + j]), float(t[i + j + 1])) for j in (0, 2, 4)]
            i += 6
            for k in range(1, 9):
                u = k / 8
                pts.append(
                    tuple(
                        (1 - u) ** 3 * cur[d]
                        + 3 * (1 - u) ** 2 * u * p1[d]
                        + 3 * (1 - u) * u * u * p2[d]
                        + u**3 * p3[d]
                        for d in (0, 1)
                    )
                )
            cur = p3
    return pts


class Glyph:
    """One character at box size S: a filled mask per stroke and its median polyline (screen space)."""

    def __init__(self, ch, S):
        d, k = load_char(ch), S / 1024
        self.S = S
        self.masks, self.medians = [], []
        for s, m in zip(d["strokes"], d["medians"], strict=False):
            big = Image.new("L", (S * 2, S * 2), 0)
            ImageDraw.Draw(big).polygon(
                [(x * k * 2, (900 - y) * k * 2) for x, y in flatten(s)], fill=255
            )
            self.masks.append(big.resize((S, S), Image.LANCZOS))
            self.medians.append([(x * k, (900 - y) * k) for x, y in m])

    def draw_time(self, i):
        """Seconds to draw stroke i, fitted to the reference's nine strokes (hanzi-writer's own pace)."""
        pts = self.medians[i]
        length = sum(np.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:], strict=False))
        return float(0.46 + 1.76 * length / self.S)

    def reveal(self, i, p):
        """Mask of stroke i drawn up to fraction p along its median."""
        if p >= 1:
            return self.masks[i]
        pts = self.medians[i]
        seg = [
            float(np.hypot(b[0] - a[0], b[1] - a[1])) for a, b in zip(pts, pts[1:], strict=False)
        ]
        goal, upto, run = p * sum(seg), [pts[0]], 0.0
        for (a, b), L in zip(zip(pts, pts[1:], strict=False), seg, strict=False):
            if run + L >= goal:
                f = (goal - run) / L if L else 1
                upto.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
                break
            upto.append(b)
            run += L
        r = Image.new("L", (self.S, self.S), 0)
        d, w = ImageDraw.Draw(r), int(self.S * 0.16)
        d.line(upto, fill=255, width=w, joint="curve")
        for x, y in upto:
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=255)
        return ImageChops.multiply(self.masks[i], r)


# ---------- voice ----------
async def say(text, dst, voice=VOICE, rate=RATE):
    import edge_tts

    key = hashlib.sha1(f"{text}|{voice}|{rate}".encode()).hexdigest()[:12]
    mp3 = CACHE / "voice" / f"{key}.mp3"
    mp3.parent.mkdir(parents=True, exist_ok=True)
    part = mp3.with_suffix(".part")  # a dropped request leaves an empty file; it must not count as cached
    for attempt in range(1, 9):
        if mp3.exists():
            break
        try:
            talk = edge_tts.Communicate(text.replace("！", "。"), voice, rate=f"{rate:+d}%")
            await talk.save(str(part))
            part.replace(mp3)
        except Exception as e:  # the free service refuses often: one request at a time, wait, retry
            if attempt == 8:
                raise
            print(f"voice refused ({type(e).__name__}), try {attempt + 1} in {30 * attempt}s")
            await asyncio.sleep(30 * attempt)
    trim = "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(mp3), "-af", trim, "-ar", str(SR), "-ac", "1"]
    await asyncio.to_thread(subprocess.run, [*cmd, str(dst)], check=True)
    data, _ = sf.read(dst)
    return data.astype(np.float32)


def music(work):
    """The music track as float samples, from its first note."""
    if not MUSIC.exists():
        sys.exit(f"no music: {MUSIC} (YouTube Studio > Audio library, or set STROKE_MUSIC)")
    wav = work / "music.wav"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(MUSIC), "-af", "silenceremove=start_periods=1:start_threshold=-50dB"]
    subprocess.run([*cmd, "-ar", str(SR), "-ac", "1", str(wav)], check=True)
    return sf.read(wav)[0].astype(np.float32)


def loudness(wav):
    """Integrated loudness of a sound file in LUFS."""
    cmd = ["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "ebur128", "-f", "null", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", res.stderr)[-1])


# ---------- title card ----------
def leaf(layer, x, y, length, angle, colour):
    big = Image.new("RGBA", (length * 2, length * 2), (0, 0, 0, 0))
    along = np.linspace(-1, 1, 24)  # an almond: two arcs that meet in points
    top = [(length + u * length / 2, length - (1 - u * u) * length * 0.2) for u in along]
    bottom = [(length + u * length / 2, length + (1 - u * u) * length * 0.2) for u in along[::-1]]
    ImageDraw.Draw(big).polygon(top + bottom, fill=colour)
    big = big.rotate(angle, resample=Image.BICUBIC)
    layer.alpha_composite(big, (x - length, y - length))


def decorations():
    """Watercolour patches and two leaf branches in the corners, the same on every title card."""
    rng = random.Random(7)
    img = Image.new("RGBA", (W, H), (*CREAM, 255))
    blobs = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(blobs)
    for box, colour in (
        ((180, -110, 920, 110), (196, 207, 172, 150)),
        ((-190, 300, 120, 640), (196, 207, 172, 140)),
        ((900, 1500, 1260, 1840), (196, 207, 172, 150)),
        ((170, 1720, 830, 2040), (233, 182, 148, 185)),
        ((600, 1800, 1150, 2000), (196, 207, 172, 120)),
    ):
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        rx, ry = (box[2] - box[0]) / 2, (box[3] - box[1]) / 2
        pts = []
        for a in np.linspace(0, 2 * np.pi, 26):
            r = rng.uniform(0.94, 1.04)
            pts.append((cx + rx * r * np.cos(a), cy + ry * r * np.sin(a)))
        d.polygon(pts, fill=colour)
    img.alpha_composite(blobs.filter(ImageFilter.GaussianBlur(7)))
    line = ImageDraw.Draw(img)
    line.arc((-260, 280, 140, 640), -80, 80, fill=(*SAGE, 180), width=3)
    line.arc((940, 1510, 1300, 1830), 110, 260, fill=(*SAGE, 180), width=3)
    for stem, leaves in (
        (
            [(1100, 60), (960, 190), (900, 330)],
            [
                (960, 90, 150, 35, 235),
                (890, 200, 160, 60, 220),
                (1010, 235, 130, -65, 200),
                (890, 340, 110, 80, 80),
                (975, 380, 100, -60, 60),
            ],
        ),
        (
            [(-10, 1910), (110, 1760), (170, 1600)],
            [
                (90, 1800, 170, 25, 225),
                (165, 1680, 150, 70, 210),
                (40, 1690, 130, 115, 90),
                (180, 1565, 110, 80, 60),
                (170, 1850, 160, 8, 235),
            ],
        ),
    ):
        line.line(stem, fill=(*SAGE, 200), width=5, joint="curve")
        for x, y, length, angle, alpha in leaves:
            leaf(img, x, y, length, angle, (104, 128, 92, alpha))
    return img.convert("RGB")


def cover(spec):
    img = decorations()
    d = ImageDraw.Draw(img)
    word = spec["word"]
    middle(d, "HOW TO WRITE", 520, font("serif", 108), SAGE)
    middle(d, word, 872, fit(d, word, "zh", 320, 880), COVER_ORANGE)
    meaning = spec["en"].upper()
    middle(d, meaning, 1248, fit(d, meaning, "serif", 108, 900), SAGE)
    return img


# ---------- practice page ----------
def dashed(d, a, b):
    length = np.hypot(b[0] - a[0], b[1] - a[1])
    for s in np.arange(0, length, 14):
        p, q = s / length, min(s + 7, length) / length
        d.line(
            [(a[0] + (b[0] - a[0]) * v, a[1] + (b[1] - a[1]) * v) for v in (p, q)],
            fill=GUIDE,
            width=2,
        )


def page(spec):
    """White page with the word, its pinyin, its meaning and the empty practice box."""
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    word = spec["word"]
    middle(d, word, 285, fit(d, word, "zh-serif", 250, 900), ORANGE)
    first = title_case(spec["pinyin"]) if len(word) == 1 else "".join(spec["pinyin"])
    middle(d, f"/{first}/", 478, fit(d, f"/{first}/", "sans", 100, 960), GREY)
    meaning = f"{spec['vi']} - {spec['en']}"
    f = font("sans", 100)
    if d.textlength(meaning, font=f) <= 980:
        middle(d, meaning, 634, f, GREY)
    else:
        for text, y in ((spec["vi"], 604), (spec["en"], 694)):
            middle(d, text, y, fit(d, text, "sans", 76, 980), GREY)
    x0, y0, x1, y1 = BOX
    d.rectangle(BOX, fill=PAPER, outline=BORDER, width=3)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    for a, b in (((x0, y0), (x1, y1)), ((x1, y0), (x0, y1))):
        dashed(d, a, b)
    dashed(d, (cx, y0), (cx, y1))
    dashed(d, (x0, cy), (x1, cy))
    return img


def headline(blank, lines, first=BLACK):
    """The practice page with big Vietnamese lines in place of the word, pinyin and meaning."""
    img = blank.copy()
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, BOX[1] - 6), fill=WHITE)
    sizes = [fit(d, x, "bold", 170, 980).size for x in lines]
    if first == BLACK:  # one sentence over the lines: one size; a coloured first line keeps its own
        sizes = [min(sizes)] * len(lines)
    step = max(sizes) * 1.25
    for i, text in enumerate(lines):
        middle(d, text, 430 + (i - (len(lines) - 1) / 2) * step, font("bold", sizes[i]), BLACK if i else first)
    return img


def choice_page(blank, hint):
    """The practice page with "Nét cam hay nét xanh viết cuối?" as large as it gets, the colours in their own colour."""
    img = headline(blank, [" "])
    d = ImageDraw.Draw(img)
    middle(d, hint, 105, fit(d, hint, "bold", 100, 980), CAM)
    f = font("bold", 165)
    lines = ([("Nét ", BLACK), ("cam", CAM), (" hay", BLACK)], [("nét ", BLACK), ("xanh", XANH)], [("viết cuối?", BLACK)])
    for i, parts in enumerate(lines):
        x = (W - sum(d.textlength(t, font=f) for t, _ in parts)) / 2
        for text, colour in parts:
            d.text((x, 275 + 183 * i), text, font=f, fill=colour, anchor="lm")
            x += d.textlength(text, font=f)
    return img


def answer_page(blank, lines, spec):
    """The practice page with the answer on top and the word, pinyin and meaning under it."""
    img = headline(blank, [" "])
    d = ImageDraw.Draw(img)
    text = " ".join(lines)
    middle(d, text, 170, fit(d, text, "bold", 150, 980), BLACK)
    middle(d, spec["word"], 400, fit(d, spec["word"], "zh-serif", 220, 900), ORANGE)
    meaning = f"/{title_case(spec['pinyin'])}/ {spec['vi']} - {spec['en']}"
    middle(d, meaning, 610, fit(d, meaning, "sans", 84, 980), GREY)
    return img


def paint(img, mask, colour):
    x0, y0, x1, y1 = BOX
    at = ((x0 + x1 - mask.width) // 2, (y0 + y1 - mask.height) // 2)
    img.paste(Image.new("RGB", mask.size, colour), at, mask)


# ---------- example page ----------
def wrap(d, text, f, width):
    """Chinese has no spaces: break at the comma, else lines of nearly equal length, no leading punctuation."""
    if d.textlength(text, font=f) <= width:
        return [text]
    head, comma, tail = text.partition("，")
    if tail and max(d.textlength(head + comma, font=f), d.textlength(tail, font=f)) <= width:
        return [head + comma, tail]
    n = max(1, int(np.ceil(d.textlength(text, font=f) / width)))
    size = int(np.ceil(len(text) / n))
    lines = [text[i : i + size] for i in range(0, len(text), size)]
    for i in range(1, len(lines)):
        while lines[i] and lines[i][0] in "。，！？、…":
            lines[i - 1] += lines[i][0]
            lines[i] = lines[i][1:]
    return [x for x in lines if x]


def example_page(spec):
    ex = spec["example"]
    picture = spec.get("picture")
    art = None
    background = YELLOW
    if picture:
        art = Image.open(SKILL / picture).convert("RGB")
        background = art.getpixel((6, 6))
    img = Image.new("RGB", (W, H), background)
    if art:
        flat = Image.new("RGB", art.size, background)
        drawn = ImageChops.difference(art, flat).convert("L").point(lambda v: 255 if v > 24 else 0)
        art = art.crop(drawn.filter(ImageFilter.MedianFilter(5)).getbbox() or (0, 0, *art.size))
        k = min(1010 / art.width, 940 / art.height)
        art = art.resize((round(art.width * k), round(art.height * k)), Image.LANCZOS)
        img.paste(art, ((W - art.width) // 2, 500 + (940 - art.height) // 2))
    d = ImageDraw.Draw(img)
    f = font("zh", 128)
    lines = wrap(d, ex["zh"], f, 640)
    wide = max(d.textlength(x, font=f) for x in lines) + 110
    left, top = (W - wide) / 2 + 120, 50
    left = min(left, W - 40 - wide)
    bottom = top + 70 + 160 * len(lines)
    tail = [(left + 90, bottom - 8), (left - 20, bottom + 110), (left + 220, bottom - 8)]
    for off, colour in ((12, (130, 122, 60)), (0, BLACK)):
        d.rounded_rectangle((left + off, top + off, left + wide + off, bottom + off), 56, colour)
        d.polygon([(x + off, y + off) for x, y in tail], fill=colour)
    d.rounded_rectangle((left + 7, top + 7, left + wide - 7, bottom - 7), 50, WHITE)
    d.polygon([(left + 106, bottom - 9), (left + 14, bottom + 80), (left + 196, bottom - 9)], fill=WHITE)
    for i, text in enumerate(lines):
        d.text((left + 55, top + 45 + 160 * i), text, font=f, fill=BLACK)
    middle(d, ex["vi"], 1672, fit(d, ex["vi"], "bold", 74, 1010), BLACK)
    py = f"/{ex['py'].strip('/').rstrip('.!')}/"
    middle(d, py, 1772, fit(d, py, "sans", 72, 1010), BLACK)
    return img


def picture(path, spec):
    """Ask the local museai server for the example picture and remember it in the word's json."""
    key = next(
        (
            (Path(h) / "data/api_key").read_text().strip()
            for h in [os.environ.get("MUSEAI_HOME"), SKILL.parents[2], Path.home() / "dev/museai-work", Path.home() / "dev/museai"]
            if h and (Path(h) / "data/api_key").exists()
        ),
        None,
    )
    if not key:
        sys.exit("no data/api_key; start museai once (python -m museai) or set MUSEAI_HOME")
    prompt = (
        f"Flat vector illustration for a language lesson: {spec['scene']}. Simple friendly cartoon style, clean shapes, "
        "no outlines, the whole scene small in the middle of a completely plain solid warm yellow background (#F3E573) "
        "that reaches every edge. Absolutely no text, letters, numbers, speech bubbles, logos or watermarks."
    )
    body = {"prompt": prompt, "n": 1, "size": "1080x1080", "response_format": "b64_json"}
    req = urllib.request.Request(
        os.environ.get("MUSEAI_BASE", "http://127.0.0.1:18610") + "/v1/images/generations",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    data = json.load(urllib.request.urlopen(req, timeout=600))["data"][0]["b64_json"]
    out = SKILL / "pictures" / f"{path.stem}.jpg"
    out.parent.mkdir(exist_ok=True)
    art = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
    art.thumbnail((1080, 1080))
    art.save(out, quality=90)
    spec["picture"] = f"pictures/{out.name}"
    path.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n")
    print(f"picture: {out}")


# ---------- captions and delivery ----------
def captions(spec):
    """The series' title; descriptions by the social-captions rules. spec["captions"] overrides."""
    word, vi, en = spec["word"], spec["vi"], spec["en"]
    p = title_case(spec["pinyin"])
    title = f"How to write {word} /{p}/ - {en} | Cách viết từ {word} /{p}/ - {vi} |"
    if len(title) > 100:
        title = f"How to write {word} /{p}/ - {en} | Cách viết từ {word} - {vi} |"[:100]
    body = f"Viết từ {word} ({vi}) đúng thứ tự từng nét. Learn to write {word} ({en}) stroke by stroke."
    tags = "#LearnChinese #WriteChinese #HocTiengTrung #Mandarin"
    out = {
        "youtube": f"{title}\n\n{body}\nLưu lại để tập viết nhé.\n\n{tags} #Shorts",
        "tiktok": f"Bạn viết {word} đúng thứ tự nét chưa? ✍️\n{word} /{p}/ = {vi} - {en}. Lưu lại để tập viết.\n#hoctiengtrung #cachvietchuhan #learnchinese",
        "facebook": f"{word} /{p}/ ({vi}) viết thế nào cho đúng? ✍️\n{body} Lưu lại để tập viết nhé.\n#HocTiengTrung",
        "instagram": f"{word} = {vi} ✍️\n/{p}/ - {en}. Lưu lại để tập viết.\n#hoctiengtrung #learnchinese #writechinese",
        "x": f"{word} /{p}/ = {vi}. Bạn viết đúng thứ tự nét chưa? ✍️ #hoctiengtrung",
        "threads": f"Bạn hay viết sai nét nào của {word} ({vi})?\n#hoctiengtrung",
    }
    return {**out, **spec.get("captions", {})}


def deliver(spec, video, slug, date=None):
    """Episode folder on the Desktop (DEST to change): "Chinese NN · Thu 26-11 12h00 · stroke-<slug>/" with the
    video, "<name> - thumbnail 9x16.jpg" and captions.txt, the layout the dashboard and postq read."""
    import datetime as dt
    import shutil

    day = dt.date.fromisoformat(date) if date else dt.date.today()
    dest = Path(os.environ.get("DEST", Path.home() / "Desktop"))
    name = f"stroke-{slug}"
    nums = [
        int(m.group(1))
        for p in dest.glob("Chinese [0-9]* · *")
        if (m := re.match(r"Chinese (\d+) ·", p.name))
    ]
    old = [p for p in dest.glob(f"Chinese * · {name}") if p.is_dir()]
    folder = old[0] if old else dest / f"Chinese {max(nums, default=0) + 1:02d} · {day:%a %d-%m} 12h00 · {name}"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(video, folder / f"{name}.mp4")
    cover(spec).save(folder / f"{name} - thumbnail 9x16.jpg", quality=92)
    heads = {
        "youtube": "YouTube Shorts",
        "tiktok": "TikTok",
        "facebook": "Facebook Reels",
        "instagram": "Instagram Reels",
        "x": "X",
        "threads": "Threads",
    }
    when = f"{day:%a %d-%m} 12:00"
    caps = captions(spec)
    text = "\n\n".join(
        f"=== {heads[k]}{'  ' + when if k not in ('x', 'threads') else ''} ===\n{caps[k]}" for k in heads
    )
    (folder / "captions.txt").write_text(text + "\n")
    checker = SKILL.parent / "social-captions" / "scripts" / "captions.py"
    res = subprocess.run(
        [sys.executable, str(checker), "check", "/dev/stdin"],
        input=json.dumps(caps),
        text=True,
    )
    print(f"delivered: {folder} (captions check exit {res.returncode})")


# ---------- the video ----------
def schedule(glyphs, start, pause=0.0):
    """[(glyph, stroke, begins, draw seconds)] for every stroke, then the time the last one is finished.
    pause = extra wait before the very last stroke."""
    out, t = [], start
    for g, glyph in enumerate(glyphs):
        if g:
            t += BETWEEN
        for i in range(len(glyph.masks)):
            d = glyph.draw_time(i)
            if g == len(glyphs) - 1 and i == len(glyph.masks) - 1:
                t += pause
            out.append((g, i, t, d))
            t += d + GAP
    return out, t


def flash_frame(blank, glyph, p):
    """The finished character in black at fraction p of the opening, one stroke after the other in orange.
    Starts at the second stroke, so the flashes never show the writing order (the hook asks about it)."""
    img, n = blank.copy(), len(glyph.masks)
    for mask in glyph.masks:
        paint(img, mask, INK)
    paint(img, glyph.masks[(min(int(p * n), n - 1) + 1) % n], ORANGE)
    return img


def blend(a, b, p):
    return tuple(round(x + (y - x) * p) for x, y in zip(a, b, strict=True))


def choice_frame(blank, glyph, pair, t):
    """The finished character in black with the two strokes asked about in orange and blue, pulsing in turn."""
    img = blank.copy()
    for mask in glyph.masks:
        paint(img, mask, INK)
    for k, (i, colour) in enumerate(zip(pair, (CAM, XANH), strict=True)):
        up = np.sin(2 * np.pi * t / 1.1) * (1 if k == 0 else -1)  # one at a time, both plain at t = 0
        paint(img, glyph.masks[i], blend(colour, WHITE, 0.55 * max(up, 0)))
    return img


def choice_writing(blank, glyph, pair, sched, t):
    """writing_frame of a "choice" hook: the two strokes stay in their colours, pale until written; the rest black."""
    own = dict(zip(pair, (CAM, XANH), strict=True))
    img = blank.copy()
    for i, mask in enumerate(glyph.masks):
        paint(img, mask, blend(own[i], WHITE, 0.65) if i in own else GHOST)
    for _, i, at, d in sched:
        if t >= at:
            paint(img, glyph.reveal(i, (t - at) / d), own.get(i, INK))
    return img


def writing_frame(blank, glyphs, sched, t):
    """The practice page at time t: finished strokes black, the one being drawn blue, the rest grey."""
    g = next((s[0] for s in reversed(sched) if s[2] - (BETWEEN if s[1] == 0 else 0) / 2 <= t), 0)
    img = blank.copy()
    for mask in glyphs[g].masks:
        paint(img, mask, GHOST)
    for gi, i, at, d in sched:
        if gi != g or t < at:
            continue
        if t < at + d:
            paint(img, glyphs[g].reveal(i, (t - at) / d), BLUE)
        else:
            fade = min((t - at - d) / 0.2, 1.0)
            colour = tuple(round(b + (k - b) * fade) for b, k in zip(BLUE, INK, strict=True))
            paint(img, glyphs[g].masks[i], colour)
    return img


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opts = dict(a[2:].split("=", 1) for a in sys.argv[1:] if a.startswith("--") and "=" in a)
    src = Path(args[0]).resolve()
    spec = json.loads(src.read_text())
    word, slug = spec["word"], src.stem
    taken = ledger.duplicates(word, slug)
    if taken:
        sys.exit(f"REFUSED: {word} is already in the series: {ledger.describe(taken[-1])}")
    close = ledger.similar(word)
    if close:
        print(f"note: the series also has {' '.join(close)}")
    if "--picture" in sys.argv:
        picture(src, spec)

    side = min(BOX[2] - BOX[0], BOX[3] - BOX[1]) - 16
    glyphs = [Glyph(c, side) for c in dict.fromkeys(word)]  # 谢谢 is written once, as in the series
    blank, first = page(spec), cover(spec)
    hook = spec.get("hook")  # {"text": [lines], "say", "start", "pause", "end_text": [lines], "end_say"}
    pair = hook.get("choice") if hook else None  # [stroke in orange, stroke in blue], counted from 0
    flash = bool(hook and (hook.get("flash") or pair))
    asks = headline(blank, hook["text"], ORANGE if flash else BLACK) if hook else None
    if pair:
        last_stroke = len(glyphs[0].masks) - 1
        answer = "cam" if pair[0] == last_stroke else "xanh"
        if len(glyphs) != 1 or last_stroke not in pair or f"nét {answer} " not in hook["end_text"][0].lower():
            sys.exit(f"hook: choice needs one character, its last stroke ({last_stroke}) and that colour in end_text")
        asks = choice_page(blank, hook["text"][0])
    answers = None
    if hook:
        answers = answer_page(blank, hook["end_text"], spec) if flash else headline(blank, hook["end_text"])
    ex = spec.get("example")
    last = example_page(spec) if ex else None

    if "preview" in opts:
        out = Path(opts["preview"])
        out.mkdir(parents=True, exist_ok=True)
        sched, end = schedule(glyphs, 0)
        mid = sched[len(sched) // 2]
        stills = {
            "1-cover": first,
            "2-writing": writing_frame(blank, glyphs, sched, mid[2] + mid[3] / 2),
            "3-done": writing_frame(blank, glyphs, sched, end),
        }
        if hook:
            stills["1-cover"] = flash_frame(asks, glyphs[0], 0) if flash else writing_frame(asks, glyphs, sched, 0)
            stills["3-done"] = writing_frame(answers, glyphs, sched, end)
            if pair:
                stills["1-cover"] = choice_frame(asks, glyphs[0], pair, 0)
                stills["2-writing"] = choice_writing(asks, glyphs[0], pair, sched, mid[2] + mid[3] / 2)
                stills["3-done"] = choice_writing(answers, glyphs[0], pair, sched, end)
            print("strokes per character:", [len(g.masks) for g in glyphs])
        if last:
            stills["4-example"] = last
        for name, img in stills.items():
            img.save(out / f"{name}.jpg", quality=90)
        print(f"stills in {out}")
        return

    work = SKILL / "work" / f"stroke-{slug}"
    work.mkdir(parents=True, exist_ok=True)
    out = work / f"stroke-{slug}.mp4"

    async def voices():
        v = {"word": await say(word, work / "word.wav")}
        if ex:
            v["ex"] = await say(ex["zh"], work / "ex.wav")
        if hook:
            v["hook"] = await say(hook["say"], work / "hook.wav", HOOK_VOICE, HOOK_RATE)
            if hook.get("end_say"):
                v["end"] = await say(hook["end_say"], work / "end.wav", HOOK_VOICE, HOOK_RATE)
        return v

    v = asyncio.run(voices())

    def dur(k):
        return len(v[k]) / SR

    # timeline: title card, strokes, then the example at once (or a short hold on the finished character)
    t_cover = 0 if hook else COVER
    sched, t_end = schedule(glyphs, hook["start"] if hook else t_cover + 0.4, hook.get("pause", 0) if hook else 0)
    t_last = sched[-1][2]
    if hook and "end" in v:
        t_end = max(t_end, t_last + dur("end"))
    t_ex = t_end + (HOLD if hook else 0) if ex else t_end + 0.8
    total = t_ex + (max(SCENE, 2 * dur("ex") + 1.55) if ex else 0.0)

    mix = np.zeros(int(total * SR) + 3 * SR, dtype=np.float32)

    def put(a, at):
        i = int(at * SR)
        mix[i : i + len(a)] += a

    if hook:  # no title card: the Vietnamese line from the first frame, then the word
        t_ask = dur("hook") + 0.15
        put(v["hook"], 0)
        put(v["word"], t_ask)
        if t_ask + 2 * dur("word") + 0.5 < t_last or "end" not in v:
            put(v["word"], t_ask + dur("word") + 0.35)
        if "end" in v:
            put(v["end"], t_last)
    else:
        put(v["word"], FIRST)
        put(v["word"], max(SECOND, FIRST + dur("word") + 0.3))
    if ex:
        put(v["ex"], t_ex + 0.35)
        put(v["ex"], t_ex + 0.35 + dur("ex") + 0.8)
    mix = mix[: int(total * SR)]
    bed = np.resize(music(work), len(mix))
    fade = np.ones(len(bed), dtype=np.float32)
    fade[-SR // 2 :] = np.linspace(1, 0, SR // 2)

    def rms(x):
        return float(np.sqrt(np.mean(x**2)) + 1e-9)

    mix += bed * fade * (rms(v["word"]) / rms(bed) * 0.5)  # under the voice
    mix /= max(1.0, float(np.abs(mix).max()) / 0.95)
    sf.write(work / "mix.wav", mix, SR)
    # one fixed gain: loudnorm in one pass lifts the music in the gaps to the level of the voice
    sound = f"volume={-14 - loudness(work / 'mix.wav'):.2f}dB,alimiter=limit=0.84:level=false"

    ff = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
         "-i", "-", "-i", str(work / "mix.wav"), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-threads", "4", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
         "-af", sound, "-shortest", str(out)],
        stdin=subprocess.PIPE,
    )  # fmt: skip
    stills = {id(first): first.tobytes(), id(last): last.tobytes() if last else b""}
    for k in range(int(total * FPS)):
        t = k / FPS
        if t < t_cover:
            ff.stdin.write(stills[id(first)])
        elif last and t >= t_ex:
            ff.stdin.write(stills[id(last)])
        else:
            head = blank
            if hook:
                head = answers if t >= t_last else asks if flash or t < t_ask else blank
            if pair:
                img = choice_writing(head, glyphs[0], pair, sched, t)
                if t < hook["start"]:  # black until the writing starts, then a short fade to grey
                    full = choice_frame(head, glyphs[0], pair, t)
                    img = Image.blend(img, full, min((hook["start"] - t) / 0.3, 1.0))
            elif flash and t < hook["start"]:
                img = flash_frame(head, glyphs[0], t / hook["start"])
            else:
                img = writing_frame(head, glyphs, sched, t)
                wait = t - (t_last - hook.get("pause", 0)) if flash else -1
                if 0 <= wait and t < t_last:  # the stroke asked about lights up once before it is written
                    up = np.sin(np.pi * wait / hook["pause"])
                    tint = tuple(round(a + (b - a) * up) for a, b in zip(GHOST, ORANGE, strict=True))
                    paint(img, glyphs[-1].masks[-1], tint)
            ff.stdin.write(img.tobytes())
    ff.stdin.close()
    if ff.wait():
        sys.exit("ffmpeg failed")
    print(f"{out} {total:.1f}s {len(sched)} strokes")
    deliver(spec, out, slug, opts.get("date"))
    ledger.record({**spec, "captions": captions(spec)}, slug)


if __name__ == "__main__":
    main()
