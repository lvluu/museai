#!/usr/bin/env python3
"""Which words the "Cách viết từ / How to write" series already has, so no Short is made twice.

  ledger.py check WORD...   exit 1 when a word is taken
  ledger.py list            every taken word
  ledger.py scan [--views]  rescan the channel, the postq queue, the episode folders and words/*.json and
                            merge into ledger.json (--views: refresh the views and date of every series video)

Rows are only ever added or filled in, never removed; a word, pinyin or meaning already in a row is kept, so a
hand correction survives the next scan. Words are compared by their characters, traditional = simplified.
Standard library only (the channel is read with `uvx yt-dlp`, no account).
"""

import datetime as dt
import functools
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
LEDGER = SKILL / "ledger.json"
CHANNEL = "https://www.youtube.com/@chineseeverydayforeveryone8654"
# Titles of the series, old and new; a title may reach us auto-translated into English.
SERIES = re.compile(r"cách viết|how to\s+(\S+\s+)?wri?t?e|chinese vocabulary|từ vựng hsk\d\s*:", re.I)
HAN = re.compile(r"[\u3400-\u9fff]+")
TONE = "āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ"
LATIN = rf"[a-zü{TONE}' ]"
RANK = {"made": 0, "scheduled": 1, "posted": 2}
KEPT = ("word", "also", "pinyin", "meaning")  # never overwritten once set
DROPPED = ("deleted", "discarded", "dry-run", "duplicate", "gone", "superseded", "failed")


def state_path():
    """Rows of videos made on this machine, kept outside the repo until a scan commits them."""
    return Path(
        os.environ.get("STROKE_STATE", Path.home() / ".local/state/museai/stroke-made.json")
    )


@functools.cache
def table():
    t, s = (HERE / "t2s.txt").read_text(encoding="utf-8").split()
    return str.maketrans(t, s)


def norm(word):
    """The characters of a word, simplified: what makes two words the same."""
    return "".join(HAN.findall(unicodedata.normalize("NFC", word))).translate(table())


def parse_title(title):
    """(word, pinyin) of a series title, else (None, None)."""
    text = re.sub(r"#\S+", " ", unicodedata.normalize("NFC", title or ""))
    found = SERIES.search(text) and HAN.search(text)
    if not found or len(found.group()) > 4:
        return None, None
    rest = text[found.end() :].lower()
    pinyin = (
        re.match(r"\s*/\s*([^/]+?)\s*/", rest)
        or re.match(rf"\s*[(（]\s*({LATIN}*[{TONE}]{LATIN}*?)\s*[)）]", rest)
        or re.match(rf"\s*([a-zü]*[{TONE}][a-zü{TONE}]*)(?!\w)", rest)
    )
    return found.group(), pinyin.group(1).strip() if pinyin else None


def load(path):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
    part = path.with_suffix(".part")
    part.write_text(f"[\n{body}\n]\n" if rows else "[]\n", encoding="utf-8")
    part.replace(path)


def merge(old, new):
    by = {r["key"]: dict(r) for r in old}
    for row in new:
        cur = by.setdefault(row["key"], {"key": row["key"]})
        for k, v in row.items():
            if v in (None, "", []) or (k in KEPT and cur.get(k)):
                continue
            if k == "state" and RANK.get(cur.get(k), -1) > RANK.get(v, -1):
                continue
            cur[k] = v
    # the same word filled in once is filled in everywhere
    for field in ("pinyin", "meaning"):
        have = {norm(r["word"]): r[field] for r in by.values() if r.get("word") and r.get(field)}
        for r in by.values():
            if r.get("word") and not r.get(field) and norm(r["word"]) in have:
                r[field] = have[norm(r["word"])]
    return sorted(by.values(), key=lambda r: (r.get("date") or "", r["key"]))


# ---------- sources ----------
def word_row(slug, spec, date=None, source="words"):
    title = spec.get("captions", {}).get("youtube", "").split("\n")[0]
    meaning = " - ".join(x for x in (spec.get("vi"), spec.get("en")) if x)
    return {
        "key": f"made:{slug}",
        "word": spec["word"],
        "pinyin": " ".join(spec.get("pinyin", [])),
        "meaning": meaning,
        "title": title,
        "date": date,
        "source": source,
        "state": "made",
    }


def word_rows():
    return [
        word_row(f.stem, json.loads(f.read_text(encoding="utf-8")))
        for f in sorted((SKILL / "words").glob("*.json"))
    ]


def postq_rows():
    root = Path(os.environ.get("POSTQ_DIR", Path.home() / ".local/state/postq/queue"))
    rows = []
    for f in [*sorted(root.glob("*.json")), *sorted((root / "done").glob("*.json"))]:
        item = json.loads(f.read_text(encoding="utf-8"))
        if item.get("platform") != "youtube" or "Chinese" not in (item.get("account") or ""):
            continue
        if item.get("status") in DROPPED:
            continue
        url = item.get("url") or ""
        video = re.search(r"(?:shorts/|youtu\.be/|v=)([\w-]{11})", url)
        word, pinyin = parse_title(item.get("title"))
        if not word:  # the repo is public: unpublished titles outside the series stay out of it
            continue
        rows.append(
            {
                "key": video.group(1) if video else f"postq:{item['id']}",
                "word": word,
                "pinyin": pinyin,
                "id": video.group(1) if video else None,
                "url": url,
                "title": item.get("title"),
                "date": (item.get("schedule_at") or "")[:10],
                "source": "postq",
                "state": "posted" if item.get("status") == "posted" else "scheduled",
            }
        )
    return rows


def folder_rows(bases=None):
    words = {r["key"].split(":", 1)[1]: r for r in word_rows()}
    rows = []
    for base in bases or (Path.home() / "Desktop", Path.home() / "dev/museai-renders"):
        for p in sorted(Path(base).glob("Chinese *")):
            name = p.name.split(" · ")[-1]
            made = words.get(name.removeprefix("stroke-"), {}) if name.startswith("stroke-") else {}
            if not made:
                continue
            rows.append(
                {
                    "key": f"folder:{name}",
                    "word": made.get("word"),
                    "pinyin": made.get("pinyin"),
                    "meaning": made.get("meaning"),
                    "title": name,
                    "source": "folder",
                    "state": "made",
                }
            )
    return rows


def ytdlp(*args, check=True):
    res = subprocess.run(["uvx", "yt-dlp", *args], capture_output=True, text=True)
    if check and res.returncode:
        sys.exit(f"yt-dlp failed:\n{res.stderr[-800:]}")
    return res.stdout


def channel_rows():
    rows = []
    for tab in ("shorts", "videos"):
        for e in json.loads(ytdlp("--flat-playlist", "-J", f"{CHANNEL}/{tab}"))["entries"]:
            word, pinyin = parse_title(e["title"])
            rows.append(
                {
                    "key": e["id"],
                    "word": word,
                    "pinyin": pinyin,
                    "id": e["id"],
                    "url": e["url"],
                    "title": e["title"],
                    "views": e.get("view_count"),
                    "tab": tab,
                    "source": "youtube",
                    "state": "posted",
                }
            )
    return rows


def video_details(ids):
    """Views and upload date of single videos (the channel list has neither for a Short)."""
    if not ids:
        return []
    out = ytdlp(
        "--skip-download",
        "--ignore-errors",
        "--no-warnings",
        "--sleep-requests",
        "1",
        "--print",
        "%(.{id,view_count,upload_date})j",
        *[f"https://www.youtube.com/watch?v={i}" for i in ids],
        check=False,
    )
    return [detail_row(json.loads(line)) for line in out.splitlines() if line.startswith("{")]


def detail_row(meta):
    day = meta.get("upload_date")
    return {
        "key": meta["id"],
        "views": meta.get("view_count"),
        "date": f"{day[:4]}-{day[4:6]}-{day[6:]}" if day else None,
    }


def scan(views=False, details=None):
    """details: a file of yt-dlp JSON lines already fetched, instead of asking again."""
    rows = load(LEDGER)
    # the public channel last: what YouTube shows wins over the queue
    for new in (postq_rows(), folder_rows(), word_rows(), load(state_path()), channel_rows()):
        rows = merge(rows, new)
    if details:
        lines = Path(details).read_text(encoding="utf-8").splitlines()
        rows = merge(rows, [detail_row(json.loads(x)) for x in lines if x.startswith("{")])
    need = [r["id"] for r in rows if r.get("id") and r.get("word") and (views or not r.get("date"))]
    rows = merge(rows, video_details(need))
    save(LEDGER, rows)
    return rows


# ---------- the check ----------
def known():
    return merge(merge(load(LEDGER), load(state_path())), word_rows())


def words_of(row):
    return [w for w in [row.get("word"), *row.get("also", [])] if w]


def duplicates(word, slug=None, rows=None):
    """Rows that already hold this word. slug: the video being made again, whose own rows do not count."""
    own = {f"made:{slug}", f"folder:stroke-{slug}"}
    want = norm(word)
    return [
        r
        for r in (known() if rows is None else rows)
        if r["key"] not in own and want in {norm(w) for w in words_of(r)}
    ]


def similar(word, rows=None):
    """Taken words that contain this one or sit inside it (a warning, not a refusal)."""
    want = norm(word)
    taken = {norm(w) for r in (known() if rows is None else rows) for w in words_of(r)}
    return sorted(w for w in taken if w and w != want and (w in want or want in w))


def describe(row):
    where = row.get("url") or row.get("title") or row["key"]
    return f"{row.get('state')} {row.get('date') or ''} {where}".replace("  ", " ")


def on_branch():
    cmd = ["git", "-C", str(SKILL), "symbolic-ref", "-q", "HEAD"]
    return subprocess.run(cmd, capture_output=True).returncode == 0


def record(spec, slug):
    """Add a finished render. A detached checkout (museai-main) stays clean: the row waits for a scan."""
    row = word_row(slug, spec, dt.date.today().isoformat(), "stroke.py")
    save(state_path(), merge(load(state_path()), [row]))
    if on_branch():
        save(LEDGER, merge(load(LEDGER), [row]))
        print(f"ledger: {spec['word']} added to {LEDGER} (commit it with words/{slug}.json)")
    else:
        print(
            f"ledger: {spec['word']} kept in {state_path()}; `ledger.py scan` on a branch commits it"
        )


def main(argv):
    cmd, args = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "check" and args:
        rows, taken = known(), 0
        for word in args:
            found = duplicates(word, rows=rows)
            taken += bool(found)
            close = similar(word, rows)
            note = describe(found[-1]) if found else "new"
            print(
                f"{word}: {'TAKEN ' if found else ''}{note}{' (see ' + ' '.join(close) + ')' if close else ''}"
            )
        return 1 if taken else 0
    if cmd == "list":
        words = {}
        for r in known():
            for w in words_of(r):
                words.setdefault(norm(w), []).append(r)
        for w, found in words.items():
            print(f"{w}\t{found[-1].get('pinyin') or ''}\t{describe(found[-1])}")
        return 0
    if cmd == "scan":
        details = next((a.split("=", 1)[1] for a in args if a.startswith("--details=")), None)
        rows = scan("--views" in args, details)
        words = {norm(w) for r in rows for w in words_of(r)}
        print(f"{LEDGER}: {len(rows)} rows, {len(words)} words")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
