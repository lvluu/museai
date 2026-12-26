---
name: chinese-course
description: Make a long (15-25 min) 16:9 interactive Chinese lesson for Vietnamese learners, "Trọn bộ N câu ..." - the viewer guesses, chooses, writes a character stroke by stroke, says each phrase along and plays a role in short dialogues with two Panda mascots, and keeps a score. One JSON script gives voices, sounds, pictures, subtitles, chapters, cover and description. For the 20:30 full-lesson slot (Tue/Thu/Sat) of the Chinese channel. Use for "bài dài", "bài học dài", "trọn bộ", "long lesson", "full lesson", "chinese course".
---

# chinese-course

Paths relative to `.claude/skills/chinese-course/`. The output name starts with `course-`: the dashboard books it by that
prefix in the 20:30 full-lesson slot.

Why long lessons: only public long videos collect the watch hours that the YouTube Partner Program asks for; watch time of
Shorts in the Shorts feed does not count. A lesson must therefore hold the viewer: something to do every 10-20 seconds.

## Make one
1. Copy `lessons/chao-hoi.json` to `lessons/<slug>.json` and write the script (format below).
2. `scripts/course script lessons/<slug>.json` prints the Vietnamese lines. Read them aloud once: short, spoken, no long clauses.
3. `scripts/course build lessons/<slug>.json` makes voices, sound, page, subtitles and chapters in
   `~/dev/museai-work/chinese-course/<slug>/`. `PINYIN=1` also prints the pinyin of the dialogues: check the light tones and
   the changes of 不 and 一. The free voice
   service can hang on new Vietnamese lines; the first build took an hour on a bad day, 2 minutes on a good one. "voices failed": build again, it asks only
   for the missing ones.
4. `scripts/course still lessons/<slug>.json 12 95 ...`: look at one second of every kind of scene. `TOO WIDE` names a text
   that leaves its box.
5. `scripts/course sample lessons/<slug>.json 0 80`: a short local mp4 (90 s at most) to judge movement and sound.
6. `scripts/course cover` and `scripts/course captions`.
7. `scripts/course render lessons/<slug>.json`: the full mp4 on the Colab render queue, never on the Mac. A 17-minute lesson
   takes about 40 minutes on a free CPU runtime (`--gpu none`). When the queue's login service is off, leave it off and ask the
   owner for a single run of `worker.py --once` (options: `worker.py --help` in muse-renderer).
   Nothing here writes many files on the Mac: Python that writes hundreds of pictures or clips at once probably set off a Sophos
   CryptoGuard alert (22 December 2026). `sample` sends its pictures straight to ffmpeg; keep it that way.
8. Show the owner the mp4, the cover and the description. **Only after the owner's OK** make the delivery folder
   `Chinese NN · Tue 29-12 20h30 · course-<slug>/` on the Desktop: `postq episodes --series Chinese --auto` posts every folder
   with a `Chinese ` name without asking again.

## The script (JSON)
- `open`: lines before the first chapter. `chapters`: 3-5, each with `phrases` (about 5) and a `talk` (dialogue of A and B).
- A phrase: `zh`, `py` (list of syllables), `vi`, `en`, `hv` (Hán Việt, only where it helps; check each on hvdic.thivien.net),
  `teach` (lines), `write` (one character that no other phrase writes), `read` (what the voice says when `zh` has a gap) and
  one `game`: `pick` (choose the meaning or the phrase), `order` (put the words in order) or `reply` (what do you answer).
  `first: true` = the game comes before the explanation: the viewer guesses. Use it where a guess is possible.
- A lesson of single words (`lessons/100-tu.json`: 100 words, 10 chapters, about 26 minutes) has `groups`, `games` and `write` in
  a chapter instead of `phrases`; `talk` is optional there.
  - A group: five `words`, each `"老师|lǎo shī|thầy cô giáo|lão sư|👩‍🏫"` (Chinese, pinyin with a space between syllables, meaning,
    Hán Việt or nothing, picture), then a `drill` that asks three of them: `find` (hear it, find the picture; not for words that sound
    the same), `read` (see the characters, say the meaning) or `say` (see the picture, say it in Chinese).
  - A picture: one to four emoji with an optional size (`👦*.55 🙂`), short text (`T2–CN`) or `svg:table`, `svg:mug`. They come from Google's
    Noto Color Emoji, so the Mac and Colab draw the same.
  - `games`: one `pick` about something Vietnamese learners get wrong, one `order` that makes a sentence of words learned so far.
  - Sentences and dialogues use only words that came before. `unit` ("Từ") and `quick.q` change the wording of the counters.
- `quick`: the final round, 10 questions (20 for 100 words); `ids` count the phrases or words from 1. `score`: what the points mean. Every game, every question of a drill
  and every question of the final round is one point.
- `youtube`: title with "Trọn bộ" (the related-video rule of the Shorts looks for these words), blank line, description with
  `%%CHAPTERS%%` (and `%%WORDS%%` for the word list). `cover`: 2-5 words, with `zh` and `py` beside the Panda or three word cards (`words`).
- `theme`: the look, a file in `scripts/themes/` (colours, letters, background, the two speakers). New lessons take a light one:
  `bac-ha` (river at dawn with lotus, mint and apricot) or `mat-ong` (village on an autumn evening, honey and orange). Their
  background is a watercolour from museai (`<theme>.webp` beside the css, `--hero`), because the owner likes a painting better than
  plain shapes. Not `panda`: the owner wants this channel to
  look different from Panda English, with a light, warm, calm main look instead of a dark one (26 December 2026). `bang-dem` (dark
  writing board, amber) and `do-vang` (red, gold) only when the owner asks for them. Without `theme` a lesson gets `panda`; only the first two
  lessons (`chao-hoi`, `100-tu`) have it. A new theme defines every variable that `panda.css` defines.
- In a line, `{...}` is Chinese and the Mandarin voice reads it.
- A real voice is better than a machine voice: `rec/<slug>/<id>.wav|m4a|mp3` (ids from `script`) replaces a Vietnamese line.

## Rules
- The answer is never seen or heard before the time to think is up; one voice at a time. `build` stops when this is broken.
- Never more than about 20 seconds without something for the viewer to do. Mix the games, and change what a `pick` asks (meaning, sound, situation, missing word).
- One short sound for each action on the screen, the same sound for the same action. No music under the voices.
- Two people in a dialogue: one female, one male voice. No name labels. The Pandas of the `panda` theme come from
  `~/dev/social-marketing/films/shared/assets` (`PANDA_ASSETS`); not `panda-hero.webp` (its book says "ENGLISH PASSPORT").
- Each lesson has its own phrases, dialogues and examples. The same template with a few words changed is what YouTube calls
  inauthentic content, and a channel can be refused for it.
- The description says that the voices are machine voices, for as long as they are.
