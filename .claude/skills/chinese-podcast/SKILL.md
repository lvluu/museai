---
name: chinese-podcast
description: Make a 16:9 (or vertical 9:16) Mandarin "emotional radio" story video (情感电台 / 林晚电台 style) that people both listen to and learn Chinese from - a calm close-mic narrator tells one small deep story (the road home, mother's phone call, a cup of tea, a letter to your 18-year-old self) over real slow muse video clips, a calm healing piano / guzheng / guitar bed, a date card with the lunar date, and captions with tone-marked pinyin over every hanzi plus a Vietnamese line, new-word cards and a word recap at the end. 1000 script seeds (50 themes x 20 story frames) and banks of voices, music moods and visual looks, mixed at random so no two episodes look or sound alike; a history keeps seeds from repeating. Use for "chinese podcast video", "pinyin caption story", "情感电台", "林晚电台 style", "deep chinese story video", "learn chinese with a story", "deep chinese video 9:16", or "next chinese podcast".
---

# chinese-podcast

Paths are relative to this folder (`.claude/skills/chinese-podcast/`). Server, retries and QA come from `../muse-video/SKILL.md`.
Style source: `references/reference-reels.md` (5 reels the user picked), `references/reel-1456768899288979.md` (sunlit cottage, verdict-first, low calm female voice) and
`references/rangchieuwanxia.md` (that reel's whole page, 10 reels: home vlog and seasonal-window looks, six more story shapes). They are style references only: never download
or reuse their audio, never clone the speakers; the narrator is Mandarin edge-tts and the music is our own ACE track.

## Banks (`bank/`)
| file | what | count |
|---|---|---|
| `themes.json` | one quiet truth each (遇见, 放下, 家, 今天, 回忆, 亲人, 光鲜 …) with vi | 59 |
| `frames.json` | story shapes (一把伞, 回家的路, 妈妈的电话 …) + the looks that fit (f21 先说结论: verdict first, end on a question; f22-f27 from rangchieuwanxia: 什么是, 把自己养好, 还没去过的地方, 换个地方开花, 光鲜背后, 如果再一次) | 27 |
| `scripts.json` | seeds = theme x frame; `podcast.py bank` keeps existing ids and appends new pairs after a bank edit | 1593 |
| `voices.json` | Standard Mandarin narrators, slow rate, lower pitch (4 female incl. the brisker xiaoyi-diary, 2 male) | 6 |
| `music.json` | healing beds with full ACE tags: soft, pianissimo, no crescendo or swells, all instrumental | 10 |
| `looks.json` | visual looks from the reels: street-cinema, zen-still, illustrated-home, morning-cycle, sunlit-cottage, vlog-diary, season-window, water-dream; each lists its music | 8 |

`podcast.py next` picks an unused seed whose theme was not in the last 15 episodes and frame not in the last 5, then a
random look (from the frame), voice and music (from the look), never repeating the previous episode's choice.
A seed is a brief, not a script: write the script fresh each time from the seed's truth and shape.

## Writing the script (the part that makes it deep)
- One truth (the seed's `truth`), told through one concrete small story (the frame). No lecture, no list of advice.
- Open on the story, never on a greeting (the user, 2027-01-01: the viewer must want to stop and listen). `new` writes
  `"open": "hook"`: line 0 is the strangest true thing of the story (爷爷从来不摘树顶的柿子。), spoken 0.25 s in, over the
  most beautiful picture, with `hook_vi` big on the first frame and no date card. A space in `zh` is where a caption may
  break. Episodes without `open` keep the old date card and greeting.
- It is listening practice too: `ask` = one Vietnamese question shown over line 1, whose answer comes late in the story and
  is not the first one the viewer thinks of; `answer: {zh, vi}` opens the recap. So line 1 carries no `word`, and with an
  answer the recap has room for 4 words.
- `new` dates an episode tomorrow (`--date` to change). The date and weekday are said in the last line, before 晚安.
- Shape: the hook (line 0) → the story in
  the first person with small physical details (the umbrella, the bowl of noodles, the light still on) → the turn
  (那一刻我才懂 / 后来才明白) → the truth in plain words → a gentle second-person close (所以，如果你累了…) → 晚安 / 早安.
- 20-28 lines, each one breath: 16 hanzi or fewer, HSK 2-4 words, short sentences, no chengyu pile-ups.
- `vi`: natural Vietnamese, not word for word. `shot`: one concrete image per line, people from behind or far away.
- `ref: N` on a line = draw it with line N's picture as reference: the same yard, tree or prop in every shot that needs it.
- `look: ID` on a line = another look for that shot. A look adds its own scenery: `water-dream` put a lake behind the window of a
  room where the story says nobody can see the lake (ep034), so an indoor shot names an indoor look.
- 3-5 lines carry `word: {zh, py, vi}`: the useful word of that line (shown top right, then in the end recap).
- `py` on a line overrides pypinyin (space-separated syllables for the hanzi only) when `captions` prints a wrong
  reading; `say` overrides what the narrator reads; `pause` (s) overrides the gap after the line.

## Steps
Work folder `~/dev/museai-work/chinese-podcast/<epNNN-slug>/`. Python deps:
`UV="uv run --no-project --python 3.12 --with edge-tts --with pypinyin --with pillow --with lunardate python"`.
1. `python3 scripts/podcast.py new DIR` → write `title`, `title_vi`, `lines` into `DIR/episode.json`.
2. `$UV scripts/podcast.py voice DIR` → `vo/lNN.wav`. Listen to two lines; `pron.py` (muse-video) if a word sounds off.
3. `$UV scripts/podcast.py captions DIR` → `cap/`. It prints the pinyin per line: check polyphones (还, 长, 了, 着, 行, 得).
   Look at `cap/card.png`, one `cap/lNN.png` with two rows and one `cap/wNN.png`.
4. Pictures are real video, never a moving still (the user, 2026-11-24). `python3 scripts/podcast.py stills DIR`
   → one muse still per line, the first frame and look anchor (`--only 3 7` redoes lines); look at a contact sheet,
   redo any with text, faces to camera or a wrong look. Then `python3 scripts/podcast.py clips DIR` (after `voice`,
   so each clip is asked for its shot's length) → `stills/sNN.mp4` per line through muse-video, the still as first
   frame. Compose uses the mp4; a clip shorter than its shot plays slower, never loops. Check `clips.log` and watch
   two clips; `--only` redoes lines. Run `../muse-video/scripts/jumps.py` on each clip: a snap in its first half second
   (muse leaves the first frame for its own framing) needs `"in": 0.5` on that line, not a new clip. A line left with only a png falls back to a push-in: never deliver that.
5. `python3 scripts/podcast.py music DIR` → `music.m4a` (ACE on Colab; length = film + 8 s). Always the healing-video
   soft preset and its calm gate: a take that is busy, bright or swells is refused and the next seed runs (`--tries`).
   Never `BUSY_OK`: the user hears those as dramatic.
6. `python3 scripts/podcast.py compose DIR` → `DIR/<slug>.mp4` on the Colab render queue (never ffmpeg on this Mac;
   `RENDER_LOCAL=1` only when asked). The runtime clones museai main: podcast.py changes must be merged first.
7. QA: `python3 ../muse-video/scripts/qa.py DIR/<slug>.mp4 --travel` + watch the first 20 s and one caption with
   a word card. Then `python3 scripts/podcast.py record DIR --video DIR/<slug>.mp4`.
8. Deliver at once, never wait to be asked (the user, 2026-11-25 and again 2026-11-27: "I told many times"). Write
   `DIR/captions.json` (social-captions skill, series "CHINESE PODCAST": a deep reflective caption on the story's
   theme with its key line in hanzi + pinyin + Vietnamese, no `Tập NN |`, no `#Shorts`, no quiz CTA; deliver
   refuses it otherwise via `captions.py check --wide`), then `python3 scripts/podcast.py deliver DIR [--time 18h30]`. It makes
   the thumbnails (`thumb.py podcast ... --wide --badge "LUYỆN NGHE HSK"`), the Desktop folder of the posting day
   `Chinese NN · Fri 27-11 18h30 · <slug>/` (day = `episode.json` date, NN = next free number, a day already taken
   by another episode stops it) holding the mp4, both thumbnails, `captions.txt` and `.museai-post`, sends the work
   folder (and anything named after the slug beside it in `~/dev/museai-work/chinese-podcast`) to the Trash, deletes this episode's `<time>-<slug>-compose` folders from the render queue's done/ and
   failed/ on the drive, and records the history. Look at both thumbnails afterwards. Leave nothing in
   `~/dev/museai-work` or `muse-renderer` for a finished episode.

## Vertical 9:16
`"aspect": "9:16"` in `episode.json` (`new DIR --aspect 9:16`) makes every step 1080x1920: larger captions in up to
three rows, clear of the Shorts / TikTok / Reels buttons and title, a wrapped Vietnamese line, a stacked recap, only the
9x16 thumbnail. An episode shot in 16:9 can become vertical without new clips: work in a copy of its folder with its
own slug (`deliver` trashes everything named after the slug), look at a contact sheet with the 9:16 box drawn on each
frame, and give a line `"cx": 0.7` (0 left .. 1 right, default 0.5) when its subject is outside the centre crop,
or `"bottom": 820` (free px under the caption, default 440) when the caption covers it.

## Film grammar (encoded in `compose`)
16:9 1920x1080 30 fps. Hook from the first frame, bright grade (without `open`: date card alone for 3.2 s, muted grade), then one muse video clip per line,
0.9 s dissolves, grain, vignette. Caption fades in with the voice and out after it; gap 0.8 s
(1.3 s after 。？！). Word recap card 7 s at the end, 2.5 s fade to black. The music is set against the
measured voice: 12 LU (about 15 dB) under it between lines, side-chain ducked to about 21 dB under while she speaks (user,
2026-12-28: the old fixed -6 dB was too loud). One constant gain brings the voice to -16 LUFS, then a limiter at
-1.5 dBFS peak; no loudnorm on the mix, it raises the music alone (date card, recap) to the voice's level.
Film already rendered, sound wrong: `podcast.py sound DIR FILM.mp4 --out NEW.mp4` (seconds, picture copied; DIR needs
`episode.json`, `vo/`, `music.m4a`).
