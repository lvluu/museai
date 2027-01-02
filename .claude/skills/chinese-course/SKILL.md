---
name: chinese-course
description: Make a long 16:9 video for the Chinese channel - a 60-minute slow listening video ("nghe khi ngủ", "bài nghe") or a 15-25 min interactive Chinese lesson for Vietnamese learners, "Trọn bộ N câu ..." - the viewer guesses, chooses, writes a character stroke by stroke, says each phrase along and plays a role in short dialogues, and keeps a score. One JSON script gives voices, sounds, pictures, subtitles, chapters, cover and description. For the 20:30 full-lesson slot (Tue/Thu/Sat) of the Chinese channel. Use for "bài dài", "bài học dài", "trọn bộ", "long lesson", "full lesson", "chinese course".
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
6. `scripts/course cover` and `scripts/course captions`. `scripts/sheet.py lessons/<slug>.json` makes a practice sheet to print (A4 PDF: words,
   sentences, squares to write in, exercises, answers).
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
  - A lesson of characters (`lessons/100-chu.json`: 100 characters, 31 minutes): a sixth part of a word, `"火|huǒ|lửa|hỏa|🔥|Đống lửa, hai
    bên có hai tàn lửa."`, is how to remember that one character, up to 12 spoken words, in Vietnamese only. It is then written stroke by
    stroke while the voice says it, so a chapter needs no `write`. Tips are memory aids: the description says so.
  - `merge` opens a chapter: `say` and two `items`. Two parts (`"a": "日|mặt trời"`, `"b": "月|mặt trăng"`) slide together into one character
    (`zh`, `py`, `vi`); the viewer first picks its meaning from two `opts` (`ans`), then hears `why`. One point each.
  - `games`: one `pick` about something Vietnamese learners get wrong, one `order` that makes a sentence of words learned so far.
  - Sentences and dialogues use only words that came before. `unit` ("Từ") and `quick.q` change the wording of the counters.
- A lesson of numbers (`lessons/so-dem.json`) has `groups`, `phrases` and `games` in one lesson, and two more keys for a chapter:
  - `board`: `{"say": ..., "you": [24, 40, ...]}`: 1 to 100 in a square, counted aloud; at the numbers in `you` the voice stops and
    the viewer says them. About 2.5 minutes.
  - `digits`: `{"say": ..., "items": ["三块五|sān kuài wǔ|ba tệ rưỡi|3,5", ... five]}`, with `title` and `q` where it is about prices:
    heard from two voices, written on paper by the viewer, then shown. Each number in `you` and each item is one point.
  - A `pick` with `pic` ("🤙") shows a picture beside its question. Three `opts` are allowed (A, B, C); `p` in place of `t` is a picture; `secs` is the time to think
    (`lessons/hsk1-22-thi-thu.json`, a mock test). All words of a level once more in one video: `lessons/300-tu-hsk1.json`
    (new exercises, each with words of earlier parts only; a test checks it).
- `deal` (`lessons/tra-gia.json`), a chapter of its own: a thing (`item`: emoji, `name`) with its price on a tag and what the viewer has
  (`purse`). In each of the `rounds` the seller says `b`, the viewer picks one of two answers in Chinese (`opts`: `t`, pinyin in `s`), and
  the tag drops when the seller names a new `price`. `done` and `won` close it. The right answers use only phrases of the lesson. One point each.
- `menu` (`lessons/goi-mon.json`): `title` (the restaurant), `name` (what it is, in Vietnamese) and eight `dishes`
  (`"米饭|mǐ fàn|cơm trắng|🍚|2"`: Chinese, pinyin, meaning up to 17 letters, picture, price; 🌶️ in the picture of everything hot; `svg:tofu` exists).
  - `asks`: a guest (`who`) orders (`zh`, `py`, `vi`), twice, and the viewer finds the dishes (`find`: dish and how many). An ask
    with `say`, `q` and `sum` is a bill to add up from the prices.
  - `rounds` in a later chapter, without `dishes`: the same menu, and the viewer orders. The waiter says `b`, the viewer picks one
    of two answers as in `deal`, and `add` puts the dishes on their own bill. `done`, `won` and `sum` close it. One point for each.
- `profile` (`lessons/gioi-thieu.json`): a card with facts about a person (`title`), up to seven `rows` (`pic`, `label` up to 8 letters). One point a row.
  - Listening: `who` ("a" or "b") and `pic` of the person; each row has `zh`, `py`, `vi`, the question `q` and what the card gets (`show`, up to
    18 letters). Heard twice, guessed, then written on the card.
  - The viewer's own card: each row has the question `b`, a `hint` in Vietnamese, a `frame` with its gap ("我来自＿＿。", pinyin of the
    characters in `fpy`) and a `model` that fills it. `run` (`say`, `text`, `secs`, `done`, `won`) shows all the frames once more, one
    after another: the viewer says them without a stop, at least 4 seconds a line.
- `map` (`lessons/hoi-duong.json`): a town of eight blocks (`places`, `"医院|bệnh viện|🏥"`, four above and four below) with streets between and
  around them. `who`: what the arrow is.
  - `asks`: somebody (`who`) tells the way (`zh`, `py`, `vi`), twice; the viewer finds the place (`to`), then the arrow walks there. `from`: `[x, y,
    "N"]`, in blocks from the top left corner, in the middle of a street, with the heading. `go`: `"0.5 L 1.5"` = half a block ahead, turn left
    as the walker sees it, one and a half blocks. `side`: `L` or `R`, where the place is then. `build` stops when the walk ends somewhere
    else. The same words with another heading lead to another place: say `why` there.
  - `rounds` in a later chapter, without `places`: a stranger asks (`b`) for the way to `goal`, the viewer picks one of two answers (up to 10
    characters) as in `deal`, and the arrow goes on (`go`). `done`, `won` close it. One point for each.
- `clock` and `calendar` (`lessons/ngay-gio.json`): `say` and `asks`, each heard twice (`who`, `zh`, `py`, `vi`), one point each; `why` is a line after it.
  - `clock`: the viewer finds the time among four `clocks` (`"3:30"`); `ans` counts from 0. The wrong ones are the mistakes one makes.
  - `calendar`: the page of the month of `today` (`"2027-02-03"`, marked on it) with `title` and `pics` (`{"6": "🧧"}`); `ans` is the day. A long sentence without a comma: `rows`, its two halves.
- `tree` (`lessons/ho-hang.json`): a family. `people`: `"叔叔|shū shu|chú|👱‍♂️|2|1|nhỏ"` (Chinese, pinyin, meaning, picture, column 0-7, row 0-2, a tag
  or nothing, `known` when the name is there from the start). `links`: `[father, mother or null, [children]]`. `asks`: `他是我爸爸的弟弟。`,
  heard twice; the viewer finds the person (`ans`) and says the name, then hears it. Only one person may fit. One point each.
- `room` (`lessons/tu-vung-tet.json`): six places at home (`spots`, `"门|cửa|🚪"`; `svg:fridge` and `svg:fu` exist) and six `asks`: `把福字贴在门上。`,
  heard twice; the viewer finds the place (`ans`), then the thing (`item`, a picture) lands there and stays. The words come before the game.
- A meaning such as `"chú, em của bố"` (a comma, then "của") is read whole; small cards show only what stands before the comma.
- A listening video (`lessons/nghe-ngu-200.json`: 200 sentences, 60 minutes, to fall asleep with) has `"kind": "listen"`, `minutes`, and
  `lines` in a chapter: `"我饿了。|wǒ è le|Tôi đói rồi.|I'm hungry."` (Chinese, pinyin as spoken, Vietnamese, English). Each sentence is
  heard slowly, its meaning, slowly again, then at normal speed by the man. No games, no clicks, one low bell at a chapter and a
  quiet river (`river`, made here) under it all; the silences stretch until the video lasts `minutes`. `bye`: the two lines of the last
  scene. It never claims that one learns while asleep. The two rules below about games and about sounds under the voices are
  for lessons, not for this kind.
  One for a whole level (`lessons/nghe-hsk1.json`): one story told with the words of that level only, all of them; a test checks it.
- Short scenes from clips that exist already have `situations` in a chapter: `title`, `clip` (a file in `<work folder>/clips/`; a hard
  link is enough), `ask` with two `opts` and `ans` (the title is on the screen while the viewer guesses: it must not say the answer), and 2-4 `lines`:
  `"a|师傅，去火车站。|shī fu qù huǒ chē zhàn|Bác tài, ra ga tàu hỏa.|2.6-4.52|火车站,huǒ chē zhàn,ga tàu hỏa"` (speaker, Chinese, pinyin,
  meaning, its seconds in the clip, a word to learn or nothing). First the clip alone with the question, then line by line: the
  clip, our text, a slow reading, time to repeat. `table`: 6-10 words of the part, asked and answered.
  - The page shows the part of an upright 1080x1920 clip from `top` (150) down to its burned-in subtitles (y 1114), at most
    1070x920 pixels; a larger `top` is a closer picture. Nothing burned in may be seen: take lines without a banner or word card,
    cut them off with `top`, or cover a card that stays in one place with `hide` (`[x, y, width, height]` in the clip; one that
    starts above `top` hangs from the edge). Look at the first, middle and last picture of every line. In our old clips:
    costume dramas have the word card at x 360-720, y 70-356, so `top` 356 is clean and faces still fit in most of them; modern
    ones have a banner down to y 212 (`top` 214) and the card at x 108-476 in one place per clip (y 232, 308 or 800).
    Subtitles whose translation has two lines start at y 1085: `bottom` 1080. A card that only some lines have: `on` with their
    numbers (from 1), and ours is there only in these. A face that `top` 356 cuts: `top` 240 with `hide` [356, 66, 368, 294] and `on`.
  - A line whose first pictures still show the shot before it (a dissolve) gets their number after the seconds: `2.6-4.52/3/0`
    (3 at the start, none at the end); the first clean picture stands still until then. The last picture stays for seconds
    (question, slow reading, repeating): no dissolve and no closed eyes there either.
  - What is said and when: `faster-whisper` (`small`, `word_timestamps`) on the sound of the clip, then trimmed to the pauses. It
    must hear the same words as our text; cut a name at the start only where there is a pause after it.
  - Only the talk of an old clip is used, never its hook, recap or quiz, and never two situations alike: the same video again with
    little added is what YouTube calls repeated content.
- `recall` opens a lesson of the HSK course (`lessons/hsk1-*.json`): drills with words of earlier lessons, `{"words": [five], "kind": ..., "say": ..., "ask": [...]}`
  as in a `drill`, but they are not taught again and do not count as entries. One point each question.
- The HSK course: `hsk/hsk1.md` says which of the 300 official words belongs to which of the 22 lessons. A talk uses only words of
  this lesson and the ones before. `svg:to1` to `svg:to4` and `svg:to0` draw the path of the voice for each tone.
- `quick`: the final round, 10 questions (20 for 100 words); `ids` count the phrases or words from 1. `score`: what the points mean. Every game, every question of a drill
  and every question of the final round is one point.
- `youtube`: title with "Trọn bộ" (the related-video rule of the Shorts looks for these words), blank line, description with
  `%%CHAPTERS%%` (and `%%WORDS%%` for the word list). `cover`: 2-5 words, with `zh` and `py` beside the Panda, three word cards (`words`), or a face from a clip
  with the word (`photo`: `["taxi.mp4", 3.4, 285, 330, 780]` = clip, second, x, y, height; no old text in it). `part`: `[3, 22]` draws how far the course is; `size` makes long words smaller
  (`TOO WIDE big under the cards`). Look at it: words must not touch.
- `theme`: leave it out. Every new lesson gets `bac-ha`, the channel's main look: a watercolour river at dawn with lotus, mint and
  apricot (owner, 26 December 2026: light, warm and calm, a painting, not dark and not like Panda English). The first two lessons
  (`chao-hoi`, `100-tu`) keep `panda`. The other files in `scripts/themes/` are for when the owner asks: `mat-ong` (autumn village,
  honey), `bang-dem` (dark board), `do-vang` (red and gold). A new theme defines every variable that `panda.css` defines; its painting
  is `<theme>.webp` beside the css (`--hero`), the round picture of its title scenes `<theme>-badge.webp` (`--badge`): the channel's bee.
- In a line, `{...}` is Chinese and the Mandarin voice reads it.
- The Vietnamese voice is as fast as the Chinese voices (user, 28 December 2026): `SPEED` in `course.py`, for every lesson. A
  listening video keeps its slow narrator.
- A real voice is better than a machine voice: `rec/<slug>/<id>.wav|m4a|mp3` (ids from `script`) replaces a Vietnamese line.
- The narrator is Mai (user, 31 December 2026), a voice of muse.ai, from lesson 18 on and in the lessons that were not online by then:
  `scripts/mai.py` records the Vietnamese lines into `rec/<slug>/`, 10 lines a clip, about 4 minutes a clip. The recordings stay out of git.
  `cut` saves her 1.25 times as fast (user, 2 January 2027: she was too slow). Lessons 1-22 are online at her own speed and stay so.

## Rules
- The answer is never seen or heard before the time to think is up; one voice at a time. `build` stops when this is broken.
- Never more than about 20 seconds without something for the viewer to do. Mix the games, and change what a `pick` asks (meaning, sound, situation, missing word).
- One short sound for each action on the screen, the same sound for the same action. No music under the voices.
- Two people in a dialogue: one female, one male voice. No name labels. The Pandas of the `panda` theme come from
  `~/dev/social-marketing/films/shared/assets` (`PANDA_ASSETS`); not `panda-hero.webp` (its book says "ENGLISH PASSPORT").
- Each lesson has its own phrases, dialogues and examples. The same template with a few words changed is what YouTube calls
  inauthentic content, and a channel can be refused for it.
- The description says that the voices are machine voices, for as long as they are.
