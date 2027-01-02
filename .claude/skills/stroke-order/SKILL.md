---
name: stroke-order
description: Make a ~20 s vertical (9:16) "How to write <hanzi> | Cách viết từ <hanzi>" stroke-order Short in the look of the channel's series - title card, every stroke drawn in order in one large box, an example sentence with a picture - and keep the ledger of words already made so none is made twice. No muse clips; rendered from stroke data. The daily 12:00 slot of the Chinese channel (dashboard kind "stroke"). Use for "stroke order video", "cách viết từ", "how to write", "viết chữ Hán", "daily stroke short", "Chinese character writing video".
---

# stroke-order

Paths relative to `.claude/skills/stroke-order/`. Output file name MUST start with `stroke-` (the dashboard
books it in the Chinese 12:00 slot by that prefix). Reference for the look: the channel's own
https://www.youtube.com/shorts/7YV4U8QT8ro (很). Change the template only to get closer to it.

## Never twice: the ledger
`ledger.json` holds every video of the channel and every word the series already has (posted, scheduled,
made). Words are compared by characters, traditional = simplified. `stroke.py` refuses a taken word.
```bash
python3 scripts/ledger.py check 再见 北京     # exit 1 when one is taken; also names words that contain it
python3 scripts/ledger.py list               # every taken word
python3 scripts/ledger.py scan               # rescan channel, postq queue, episode folders, words/ and merge
```
- `scan` needs `uvx` (yt-dlp, public list, no account). It only adds and fills in rows. `--views` refreshes
  the view counts of the whole series. Unlisted and private videos are not visible to it.
- A wrong word in a row (a title that does not match its video): correct `word` in `ledger.json`; a scan keeps it.
- A finished render adds its word at once (and in `~/.local/state/museai/stroke-made.json`). Run scripts from
  your own branch (`MUSE_SKILL_DEV=1`), not from `museai-main`, then commit `ledger.json`, `words/<slug>.json`
  and `pictures/<slug>.jpg` together. A detached checkout is left unchanged; a later `scan` on a branch picks
  the word up.

## Make one
1. `ledger.py check <word>`. Pick a searched word (HSK1-3, 1-3 characters, under ~25 strokes in all).
2. Copy `words/zaijian.json` to `words/<slug>.json`: `word`, `pinyin` (tone-marked syllables), `tones`,
   `vi`, `en`, `hanviet`, `example` {zh, py, vi}, `scene` (English description of the example picture).
   Check pinyin, tones, meaning and stroke order. `captions` is optional: the title and descriptions are
   built in the series' pattern.
3. Picture, then stills (no voice, ledger untouched); look at all four:
```bash
MUSE_SKILL_DEV=1 uv run --no-project --python 3.12 --with pillow --with numpy --with soundfile --with edge-tts \
  python scripts/stroke.py words/<slug>.json --picture --preview=<dir>
```
   `--picture` asks the local museai server (port 18610) and writes `pictures/<slug>.jpg`; leave it out to keep
   the picture there is.
4. Render and deliver (`--date=YYYY-MM-DD` = post day; `DEST=<folder>` until the user has said yes, because
   `postq episodes` queues every `Chinese …` folder on the Desktop):
```bash
MUSE_SKILL_DEV=1 DEST=<folder> uv run --no-project --python 3.12 --with pillow --with numpy --with soundfile \
  --with edge-tts python scripts/stroke.py words/<slug>.json --date=2026-12-30
```
   It makes `Chinese NN · … 12h00 · stroke-<slug>/` with the mp4, the 9:16 cover and `captions.txt`, and checks
   the captions. Look at frames of the mp4 before showing it.
5. YouTube: set "Video liên quan" to the long lesson of the same theme.

## Hook opening (test, 2026-12-31)
A word file with `hook` opens on the practice page, without the title card: big Vietnamese lines and a Vietnamese voice
from the first frame, and an answer at the last stroke. Words without `hook` keep the reference look. First two: 女
(question answered by the last stroke) and 心 (known Hán-Việt word). Keep it only if "Stayed to watch" is clearly better.
`{"text": [lines], "say", "start": first stroke at s, "pause": wait before the last stroke, "end_text": [lines], "end_say"}`
(`end_say` optional). `"flash": true` (second test, 女): the finished character in black from the first frame, its strokes lit orange one
after the other for `start` seconds (out of writing order, so the answer stays hidden), first line orange, question on
screen until the answer, the last stroke lit once during `pause`, word and meaning under the answer. The claim must match the stroke data: look at `3-done.jpg` of `--preview`.
`"choice": [orange stroke, blue stroke]` (third test, 2027-01; 0-based stroke numbers, one of them the last stroke) asks which of two
coloured strokes is written last: the finished character in black, the two strokes pulsing in turn, the question in large
words of the same colours, the answer in the colour that won. Only for characters whose two candidates are easy to tell apart.
Tested against `flash` with six words, one a day at 17:00, each read 48 h after posting: `choice` 小 必 日, `flash` 山 王 出.

## Format
Times were measured on the reference's frames and sound (很, with 我, 谢谢 and 不客气 beside it).
- Title card (0.9 s): cream with leaves, "HOW TO WRITE", the word in orange, the English meaning.
- Practice page: word (orange), `/Pinyin/`, "Vi - En", one large box with dotted guides; strokes grey, the one
  being drawn blue, then black; one character at a time, a repeated character (谢谢) once. A stroke takes
  0.46 s + 1.76 x its length (of the box), 0.2 s apart. The word is read twice, at 0.95 s and 2.15 s.
- Example (4.3 s or more): straight after the last stroke; yellow page, speech bubble with the sentence,
  picture, Vietnamese, `/pinyin/`; the sentence is read twice.
- Sound: "Hovering Thoughts" by Spence under everything (the reference's own track, YouTube Audio Library; keep the
  mp3 at `~/dev/museai-renders/music/` or set `STROKE_MUSIC`, never commit it), female voice
  zh-CN-XiaoxiaoNeural.
- No counter, tone colours, ticks or call-to-action card. The reference fills the frame (box down to y 1710),
  so the usual Shorts safe zones do not apply here.
- Length: about 6 s + 1.3 s per stroke.
