"""The narrator Mai, recorded through muse.ai: rec/<slug>/<id>.wav for the Vietnamese lines of a lesson.

  scripts/course script lessons/<slug>.json > lines.tsv
  mai.py record <slug> lines.tsv [chunk ...]   # needs the museai gateway; finished chunks are kept, a named chunk is taken again
  mai.py cut <slug> lines.tsv                  # hears every chunk (faster-whisper), checks the words, cuts it into lines

A clip of muse holds up to a minute, so 10-15 lines are spoken in one go. The pieces of a sentence around a Chinese word are read as one
sentence with a pause ("Dùng … thì nghe như đã quyết rồi."), then cut there. `cut` prints what was heard differently and exits 1 while a
chunk is bad: listen, then record that chunk again. Work files: ~/dev/museai-work/chinese-course/mai/<slug>/.
The lines are saved SPEED times as fast, at the same pitch. Lessons 1-22 went out at her own speed: to repair one of those, MAI_SPEED=1.
"""

import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
WORK = Path.home() / "dev/museai-work/chinese-course/mai"
KEY = Path.home() / "dev/museai-work/data/api_key"
WHO = (
    "Mai, a warm Vietnamese woman aged thirty from Hanoi, a friendly teacher with a clear, smooth, mid-pitched voice and a standard "
    "Northern (Hanoi) Vietnamese accent"
)
SR, RATE, SIZE, LANES = 24000, 3.6, 85, 3
PAUSE, CLIP = 0.9, 50  # a pause after each line; many one-word lines fill a clip with pauses, not with words
SPEED = float(os.environ.get("MAI_SPEED", "1.25"))  # she says 3.4 syllables a second, too slow for the owner; now about 4.2


def groups(tsv):
    """Lines of the script; the pieces of one line (same id up to the last number) stay together."""
    out = []
    for row in Path(tsv).read_text().splitlines():
        if "\t" not in row:
            continue
        rid, text = row.split("\t", 1)
        base = re.sub(r"-\d+$", "", rid) if rid.count("-") else rid
        if out and base != rid and out[-1][0] == base:
            out[-1][1].append((rid, text))
        else:
            out.append((base, [(rid, text)]))
    return [g for _, g in out]


def spoken(g):
    s = " … ".join(t.rstrip(",.") if i < len(g) - 1 else t for i, (_, t) in enumerate(g))
    s = s[0].upper() + s[1:]
    if s[-1] in ".!?":
        return s
    return s.rstrip(",") + ("." if re.fullmatch(r"w\d+", g[-1][0]) else " …")  # a Chinese word follows


def chunks(tsv):
    out, n = [[]], 0
    for g in groups(tsv):
        k = len(spoken(g).split())
        if out[-1] and (n + k > SIZE or (n + k) / RATE + PAUSE * (len(out[-1]) + 1) > CLIP):
            out.append([])
            n = 0
        out[-1].append(g)
        n += k
    return out


def record(slug, tsv, again):
    sys.path.insert(0, str(SKILL.parents[2] / "tools/tts-shim"))
    import tts_shim as T

    d = WORK / slug
    d.mkdir(parents=True, exist_ok=True)
    T.build_prompt = lambda text, voice, style="": (
        f"A plain still scene in a quiet recording booth. {WHO}, talks in Vietnamese to one learner sitting at the same table. The voice "
        f"speaks this Vietnamese script exactly, word for word, at a natural conversational pace, relaxed and lively. Every line is separate: "
        f"after each line there is one full second of silence. Where the script has … there is half a second of silence and the sentence goes "
        f'on. No music, no background noise, no extra words, no added sentences, nothing left out:\n"{text}"'
    )
    T.video_seconds = lambda t: min(60, round(len(t.split()) / RATE + 0.9 * (t.count("\n") + 1) + 0.4 * t.count("…")) + 3)
    s = T.Synth("http://127.0.0.1:18610", T.read_api_key(KEY), d, LANES, attempts=2)

    def one(x):
        i, c = x
        text = "\n".join(spoken(g) for g in c)
        f, m = d / f"{i:02d}.wav", d / f"{i:02d}.json"
        h = hashlib.sha1(text.encode()).hexdigest()
        if f.exists() and m.exists() and json.loads(m.read_text())["sha"] == h and i not in again:
            return True
        try:
            wav = s.render(text, "mai", retake=i in again)
        except Exception as e:  # the other chunks go on
            print("FAIL", i, str(e)[:160], flush=True)
            return False
        f.write_bytes(wav)
        m.write_text(json.dumps({"sha": h, "text": text}, ensure_ascii=False))
        print("ok", i, f"{len(wav) / 2 / SR:.0f}s", flush=True)
        return True

    with ThreadPoolExecutor(LANES) as p:
        if not all(list(p.map(one, enumerate(chunks(tsv))))):
            sys.exit("some chunks are missing: run it again")


D = "không một hai ba bốn năm sáu bảy tám chín".split()


def number(n):
    if n > 99:
        return str(n)
    a, b = divmod(n, 10)
    if n < 10:
        return D[n]
    ten = "mười" if a == 1 else D[a] + " mươi"
    return ten + ("" if b == 0 else " lăm" if b == 5 else " mốt" if b == 1 and a > 1 else " " + D[b])


def words(t):
    """Words to compare: 2 is hai, kỷ is kĩ's twin kỉ."""
    t = unicodedata.normalize("NFC", t).lower()
    t = re.sub(r"\d+", lambda m: f" {number(int(m[0]))} ", t)
    t = re.sub(r"\b([hklmst])([yỳýỷỹỵ])\b", lambda m: m[1] + "iìíỉĩị"["yỳýỷỹỵ".index(m[2])], t)
    return re.sub(r"[^\w\s]", " ", t).split()


def faster(y, sr, speed):
    """The same voice, `speed` times as fast, at the same pitch."""
    import numpy as np

    if speed == 1:
        return y
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-af", f"atempo={speed}", "-f", "f32le", "-"],
        input=np.asarray(y, np.float32).tobytes(), capture_output=True, check=True,
    )
    return np.frombuffer(raw.stdout, np.float32)


def cut(slug, tsv, model="small"):
    import numpy as np
    import soundfile as sf

    try:
        from faster_whisper import WhisperModel
    except ImportError:
        WhisperModel = None  # every chunk was heard elsewhere

    d, out = WORK / slug, SKILL / "rec" / slug
    out.mkdir(parents=True, exist_ok=True)
    m, bad = None, []
    for i, c in enumerate(chunks(tsv)):
        f, hear = d / f"{i:02d}.wav", d / f"{i:02d}.words.json"
        if not hear.exists() or hear.stat().st_mtime < f.stat().st_mtime:
            m = m or WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=4)
            pcm = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(f), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True, check=True
            )
            seg, _ = m.transcribe(
                np.frombuffer(pcm.stdout, np.float32), language="vi", beam_size=5, word_timestamps=True, condition_on_previous_text=False
            )
            hear.write_text(json.dumps([[w.word, w.start, w.end] for s in seg for w in s.words], ensure_ascii=False))
        heard = [(x, a, z) for w, a, z in json.loads(hear.read_text()) for x in words(w)]
        pieces = [p for g in c for p in g]
        said = [(x, k) for k, (_, t) in enumerate(pieces) for x in words(t)]
        sm = difflib.SequenceMatcher(None, [x for x, _ in said], [x for x, _, _ in heard], autojunk=False)
        at = {a: b for x in sm.get_matching_blocks() for a, b in zip(range(x.a, x.a + x.size), range(x.b, x.b + x.size), strict=True)}
        y, sr = sf.read(f)
        e = np.array([np.sqrt((y[j : j + sr // 100] ** 2).mean()) for j in range(0, len(y) - sr // 100, sr // 100)])
        soft, cuts, rough = np.convolve(e, np.ones(12) / 12, "same"), [0], []
        for k in range(1, len(pieces)):
            n = next(j for j, x in enumerate(said) if x[1] == k)
            before, after = [j for j in at if j < n], [j for j in at if j >= n]
            a = heard[at[max(before)]][1] if before else 0
            z = heard[at[min(after)]][2] if after else len(y) / sr
            # whisper lets a word begin inside the pause before it: the piece must hold its voice first, then the cut may come
            spoke = np.cumsum(e[cuts[-1] * 100 // sr :] > 0.012)
            full = cuts[-1] * 100 // sr + int(np.searchsorted(spoke, 5 * len(words(pieces[k - 1][1]))))
            lo, hi = max(full, int(a * 100)), min(len(soft) - 1, int(z * 100))
            j = lo + int(np.argmin(soft[lo:hi])) if hi > lo else lo
            if soft[j] > 0.012 or (max(before or [0]) < n - 2 and min(after or [n]) > n + 1):
                rough.append(pieces[k][0])
            cuts.append(j * sr // 100)
        cuts.append(len(y))
        for (rid, _), a, z in zip(pieces, cuts[:-1], cuts[1:], strict=True):
            sf.write(out / f"{rid}.wav", faster(y[a:z], sr, SPEED), sr)
            e1 = e[a * 100 // sr : z * 100 // sr]
            many = max(1, len(words(dict(pieces)[rid])))
            talk = float((e1 > 0.012).sum()) / 100 / many
            if not 0.06 < talk < {1: 1.1, 2: 0.8}.get(many, 0.55):  # seconds of voice a word; one or two alone are drawn out
                rough.append(f"{rid} {talk:.2f}s a word")
        diff = [
            f"{' '.join(x for x, _ in said[a:b]) or '-'} > {' '.join(x[0] for x in heard[p:q]) or '-'}"
            for o, a, b, p, q in sm.get_opcodes()
            if o != "equal"
        ]
        print(f"{i:02d} match {sm.ratio():.2f}  {len(y) / sr:.0f}s  rough {rough}  {'; '.join(diff)}", flush=True)
        if sm.ratio() < 0.9 or rough:
            bad.append(i)
    print("bad chunks:", bad)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    cmd, slug, tsv, *rest = sys.argv[1:]
    if cmd == "record":
        record(slug, tsv, {int(x) for x in rest})
    elif cmd == "cut":
        cut(slug, tsv, *rest)
    else:
        sys.exit(__doc__)
