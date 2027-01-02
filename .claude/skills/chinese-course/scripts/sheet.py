"""Practice sheet (A4 PDF) of a lesson: its words, its sentences, squares to write in, exercises, and the answers on the last page.

sheet.py LESSON [LESSON ...]   -> WORK/<slug>/luyen-tap-<slug>.pdf

Run: uv run --no-project --python 3.12 --with playwright --with pillow --with numpy --with soundfile python scripts/sheet.py lessons/hsk1-01-thanh-dieu.json
Everything comes from the lesson itself, so the sheet never holds a word that the video does not teach.
"""

import random
import re
import sys
from html import escape as e

from course import HANZI, WORK, entries, load, writes

PLAYLIST = "youtube.com/playlist?list=PLSJyyi8-NVJE"
CSS = """
@page{size:A4;margin:14mm 14mm 15mm}
*{box-sizing:border-box}
body{font:11pt/1.45 "Be Vietnam Pro","Helvetica Neue",Arial,sans-serif;color:#1f2b26;margin:0}
header{border-bottom:2pt solid #2f7d5b;padding-bottom:3mm;margin-bottom:4mm}
header b{color:#2f7d5b;font-size:10pt}
h1{font-size:19pt;line-height:1.2;margin:1mm 0}
h2{font-size:13pt;color:#2f7d5b;margin:6mm 0 2mm;break-after:avoid}
p{margin:0 0 2mm}
.zh{font-family:"Songti SC","Noto Serif SC",serif;font-size:17pt;line-height:1.25;white-space:nowrap}
table{width:100%;border-collapse:collapse}
td,th{border-bottom:.5pt solid #b9c9c0;padding:1.3mm 2mm;text-align:left;vertical-align:middle}
th{font-size:9pt;color:#5b6b63}
tr,.w,.q{break-inside:avoid}
.two{columns:2;column-gap:8mm}
.q{display:flex;gap:2mm;align-items:baseline;margin-bottom:3.2mm}
.q i{flex:1;border-bottom:.6pt dotted #6b7b73;min-width:20mm}
.q .n{color:#5b6b63;width:6mm}
.w{margin-bottom:4.5mm}
.w .say{display:flex;gap:3mm;align-items:center}
.row{display:flex;margin-top:1mm}
.row svg{width:15.1mm;height:15.1mm;margin-right:-.3mm}
.steps svg{width:9.5mm;height:9.5mm}
.steps{display:flex;flex-wrap:wrap;gap:1mm;margin:1mm 0}
.new{break-before:page}
footer{margin-top:6mm;font-size:9pt;color:#5b6b63}
"""
FRAME = '<path d="M0 0H1024V1024H0Z" fill="none" stroke="#7fa593" stroke-width="14"/><path d="M512 0V1024M0 512H1024" stroke="#b9c9c0" stroke-width="7" stroke-dasharray="36 28"/>'


def square(strokes, color="", last="", frame=True):
    """One box: the strokes in `color`, the last of them in `last`."""
    ink = "".join(f'<path d="{s}" fill="{last if last and i == len(strokes) - 1 else color}"/>' for i, s in enumerate(strokes))
    return f'<svg viewBox="0 0 1024 1024">{FRAME if frame else ""}<g transform="translate(0,900) scale(1,-1)">{ink}</g></svg>'


def parts(spec):
    """(words, sentences): a sentence has a mark at its end, four characters or more, or stands for a whole clause."""
    words, lines, seen = [], [], set()
    for x in entries(spec):
        if x["zh"] in seen:
            continue
        seen.add(x["zh"])
        (lines if len(HANZI.findall(x["zh"])) > 3 or re.search(r"[。？！，]", x["zh"]) else words).append(x)
    for c in spec["chapters"]:
        for x in c.get("talk", {}).get("lines", []):
            if x["zh"] not in seen and len(HANZI.findall(x["zh"])) > 2:
                seen.add(x["zh"])
                lines.append(x)
    return words, lines


def py(x):
    return " ".join(x["py"])


def sheet(spec, glyph):
    """The HTML. The order of the exercises is mixed, the same way every time."""
    words, lines = parts(spec)
    mix = random.Random(spec["slug"])
    title = spec["youtube"].split("\n")[0].split(" | ")[0]
    unit = spec.get("cover", {}).get("sub", "")
    out = [f"<header><b>Chinese Everyday For Everyone · {e(unit)}</b><h1>{e(title)}</h1><p>Trang luyện tập. Xem video trước, rồi làm bài không nhìn lại.</p></header>"]
    if len(words) + len(lines) < 5:
        sys.exit(f"{spec['slug']}: a mock exam has nothing to practise on paper")
    hv = {c["write"]["ch"]: c["write"]["hv"] for ch in spec["chapters"] for c in [*ch.get("phrases", []), ch] if "write" in c}
    a, b, c = mix.sample(words, len(words)), mix.sample(words, len(words)), mix.sample(lines, min(8, len(lines)))
    n, answers = 0, []

    def part(name, new=False, got=None):
        """The next heading; `got`: its answers for the last page."""
        nonlocal n
        n += 1
        out.append(f'<h2{" class=new" if new else ""}>{n}. {name}</h2>')
        if got:
            answers.append(f"<p><b>Phần {n}.</b> " + " &nbsp; ".join(f"{i}. {e(x)}" for i, x in enumerate(got, 1)) + "</p>")

    def asks(items, big):
        return [f'<div class="q"><span class="n">{i}.</span><span{" class=zh" if big else ""}>{e(x)}</span><i></i></div>' for i, x in enumerate(items, 1)]

    if words:  # a lesson of review has none of its own
        part("Từ trong bài")
        out.append("<table><tr><th>Chữ<th>Pinyin<th>Nghĩa<th>Hán Việt</tr>")
        for w in words:
            out.append(f'<tr><td class="zh">{e(w["zh"])}<td>{e(py(w))}<td>{e(w["vi"])}<td>{e(w.get("hv") or hv.get(w["zh"], ""))}</tr>')
        out.append("</table>")
    part("Đọc thành tiếng")
    out.append("<p>Mỗi câu đọc hai lần: một lần chậm, một lần nhanh.</p><table>")
    for x in lines:
        out.append(f'<tr><td><span class="zh">{e(x["zh"])}</span><br>{e(py(x))}<td>{e(x["vi"])}</tr>')
    out.append("</table>")
    part("Viết chữ", new=True)
    out.append("<p>Nhìn thứ tự nét, tô ba ô mờ, rồi tự viết.</p>")
    for ch in dict.fromkeys(writes(spec)):
        s = glyph(ch)
        steps = "".join(square(s[: k + 1], "#9fb3a9", "#c8442c", False) for k in range(len(s)))
        row = square(s, "#1f2b26") + square(s, "#d3ddd8") * 3 + square([]) * 8
        out.append(f'<div class="w"><div class="say"><span class="zh">{ch}</span><span>{e(hv.get(ch, ""))} · {len(s)} nét</span></div><div class="steps">{steps}</div><div class="row">{row}</div></div>')
    if words:
        part("Ghi pinyin, nhớ cả dấu", True, [f"{w['zh']} {py(w)}" for w in a])
        out += ['<div class="two">', *asks([w["zh"] for w in a], True), "</div>"]
        part("Viết chữ Hán", False, [f"{w['vi']}: {w['zh']}" for w in b])
        out += ['<div class="two">', *asks([w["vi"] for w in b], False), "</div>"]
    part("Câu này nghĩa là gì?", not words, [f"{x['zh']} {x['vi']}" for x in c])
    out += asks([x["zh"] for x in c], True)
    out += ['<h2 class="new">Đáp án</h2>', *answers]
    out.append(f"<footer>Học theo thứ tự trong playlist Tiếng Trung từ số 0: {PLAYLIST}<br>Được in và chia sẻ miễn phí, không bán lại. Nét chữ: Make Me a Hanzi (Arphic Public License).</footer>")
    return f'<!doctype html><html lang="vi"><meta charset="utf-8"><title>{e(title)}</title><style>{CSS}</style>{"".join(out)}</html>'


def main(paths):
    import stroke
    from capture import browser
    from playwright.sync_api import sync_playwright

    stroke.CACHE = WORK / "cache"
    with sync_playwright() as p:
        b = browser(p)
        for path in paths:
            spec, d = load(path)
            pg = b.new_page()
            pg.set_content(sheet(spec, lambda ch: stroke.load_char(ch)["strokes"]))
            dst = d / f"luyen-tap-{spec['slug']}.pdf"
            pg.pdf(path=dst, prefer_css_page_size=True, print_background=True)
            print(dst)
        b.close()


if __name__ == "__main__":
    main(sys.argv[1:] or sys.exit(__doc__))
