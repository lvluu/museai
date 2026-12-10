---
name: travel-narrated
description: Make a 60-90 s vertical narrated travel video of one real place or one travel idea in the style of the "dreamy scenery + one-line facts + calm voice" travel pages - a hook line that names a surprise ("The country with no airport, no currency and no language of its own"), a calm voice-over that tells 6-9 short true facts, each over its own cinematic muse shot, a few big-idea words on screen, a quiet instrumental bed, a closing line that turns the place into a feeling ("you don't need size to succeed"), and the page caption formula (emoji title, hook, one line per fact, either/or comment question, tag-a-friend, follow). Also has a silent "poem" mode (scenery plus one small-caps line per shot, no voice). Use when the user wants "travel video like valorrise / miindsetunlocked", "dreamy travel reel with a voice", "country facts video", "bucket list place video", "travel mindset reel", or a travel video longer than a 10-18 s scenic-drop-reel that is more emotional than place-story's fact cards. Takes the shared brief (muse-video "Format skills"); files are named travel-narrated-<slug>.
---

# travel-narrated

Paths are relative to this folder (`.claude/skills/travel-narrated/`). Rendering, server, brief, music engine, shot history, QA and delivery come from `../muse-video/SKILL.md` ("Format skills" shared steps, "Music"); shots render through `../scenic-drop-reel/scripts/shot` (aerial and gimbal rules in its `prompt/drone.txt`); composing reuses `../place-story/scripts/compose.py` (kinds `plain` = no card, `note` = one small yellow line) and `../place-story/scripts/vo.py` (Kokoro voice-over). This skill adds the style, the script formula and the caption formula. Name everything `travel-narrated-<slug>`.

## What the style is (studied 2026-12-02 from two public travel pages, watched in a browser; only the pattern is used)
Two sibling formats, same look:
- **A. Narrated facts** (about 78 s, 9:16, 1080x1920). Voice-over tells a surprising true story of one place in short sentences; the screen shows cinematic scenery with at most 2-5 big-idea words at a time, lower-middle, lowercase serif-like ("not Switzerland", "on mutual respect"), no boxes. Shots are 2-5 s, soft cuts. The last line is a life lesson ("you don't need size, spotlight, or your own systems to succeed").
- **B. Silent poem** (about 176 s on the source; use 45-90 s). No voice. One small-caps serif line per shot, centred, light tracking ("THROUGH THE VALLEYS", "IT OVERWHELMS YOU", "LOVE TO EXPERIENCE"), a small channel name at the bottom, an end card with the channel name. Calm music only. Shots alternate train, path, village, mountain, aurora, fjord; light changes from day to blue night and back.
- **Caption formula** (both): `<emoji> title with the surprise` → one dreamy hook question ("Have you ever heard of X 🇱🇮? Not many people have.") → one emoji line per fact (🚫 No airport…) → one "and still…" payoff 🤯 → two imagined-scene sentences → the lesson line → `✨ Put it on your bucket list` → `Tag a friend who loves discovering unique places` → `Join us on our journey` → hashtags.

## Realism first (user direction 2026-12-10, full text in `realism.md`)
Overrides any rule below that conflicts. If a viewer would say "AI video", the reel failed; realism beats beauty.
- **Hybrid footage, not 100 % muse.** About 60-70 % real footage (landmarks, streets, people, food, local activity), 20-30 % muse shots (atmosphere, transitions, what can't be sourced), about 10 % map or graphic beats. Real clips only from reuse-licensed sources (Pexels, Pixabay, Wikimedia Commons under its stated licence); write source URL, author and licence per clip in `footage.json` and put required attributions in `captions.txt`. A landmark muse can't draw accurately is always real footage. Never present a muse shot as real documentary footage of an event.
- **People where the real place has them**: residents, vendors, tourists, families doing ordinary local things, candid, mid-distance, never staring into the lens, never frozen or cloned, no invented customs.
- **Documentary camera**: per location wide → medium (people, buildings) → close detail → travelling/walking shot; mix about 20 % wide, 25 % medium, 25 % close-up, 30 % travelling/observational. Muse prompts say "handheld documentary footage, natural exposure, ungraded real colour, real imperfections (weathered walls, uneven street, everyday clutter)", never "cinematic", "dreamy", "epic" or "perfect". No identical push-in on every shot, no orbit, no impossible drone path.
- **Variety**: no two shots of the same landmark from near-identical angles, no runs of empty wides.
- **Sound**: real ambience under the voice (street, birds, wind, waves, market), music kept low.
- **Scene-by-scene realism gate** (step 5): every shot, real or muse, is checked against the questions in `realism.md` "Quality gate". A muse shot with plastic skin, warped hands or architecture, drifting buildings, fake crowds or a graded "AI look" is rejected; if a second take still fails, replace it with real footage. Never lower the bar to finish faster.

## Rules (what makes it work, and what to avoid)
1. **Original everything.** The sources repost other people's footage and music ("DM for credit or removal"). Never copy their clips, audio, script or wording: shots are muse renders or reuse-licensed real footage (see "Realism first"), never reposts; the music by `music.py`, the facts re-researched from UNESCO, Britannica or the country's own tourism and statistics pages with a `src` each.
2. **Shots must be the place.** A viewer comment on the source: "The videos used are mostly from Switzerland. Next time use the actual footage of Liechtenstein!" Every shot prompt names the real landmark or landscape of THIS place (Vaduz Castle on its cliff, vineyards of the Rhine valley), never "alpine village". A neighbouring country's famous look (Swiss chalets, the Matterhorn) is not allowed unless the fact is about the neighbour; then say so on screen ("not Switzerland").
3. **Facts true or left out.** Surprise lists ("no airport, no own currency, no own language") are checked: Liechtenstein has no airport, uses the Swiss franc, German is the official language: true. Hedge with "about" where sources differ; never invent a record.
4. **Hook in the first 2 s**: the surprise, spoken in the first line and shown as the first on-screen words. Hook text never covers the landmark (same `pos` rule as place-story).
5. **Calm, not busy**: one subject per shot, slow handheld, gimbal or drone move at constant speed, real natural colour (no heavy grade), 5-7 s per shot render (the cut uses 3-5 s), the music bed below the voice.
   - **Camera speed (user feedback on Monaco, 2026-12-03: "camera moving a bit fast, making the image blurry").** Drone moves were too fast: fine detail (rooftops, boats, facades) smeared and qa `motion` flagged every shot (up to 20% of width/s). Every shot prompt must say: a very slow, almost static glide / slow push-in covering a short distance over the 8 s, the camera barely travelling, no flying over or past the subject, no orbit, no descent, ground and buildings stay sharp and crisp, every frame tack-sharp with no motion blur. Prefer a near-static wide or a slow gimbal push on a fixed subject over a long forward drone run. Target: qa `motion` drift under 3% of width/s on every shot; a shot above 6% is re-rendered once with an even slower prompt before composing.
6. **A feeling, not a lecture**: facts 1-6 inform, fact 7-8 turn into the emotional line; the last card is the lesson plus the follow cta.
7. **No fake text from muse** (qa `--travel` check), no logos. People appear naturally ("Realism first"); in muse shots keep them candid and mid-distance, no face held large in focus (muse faces read as AI).
8. **Safe zone**: top 230, bottom 430, right 150 px (compose.py keeps cards inside; keep on-screen words lower-middle, around y 1100-1300).

## Voice
The reference narrator cannot be heard or identified from the page (no download is made), so the voice is a Kokoro one chosen per channel: `af_heart` (warm female, default), `am_michael` (deep male, closest to a "mindset documentary" feel), `bf_emma` (British). Chosen 2026-12-07 by the user: **`am_michael`** for every travel-narrated reel (use `--voice am_michael`). Pick one per channel and keep it for every video of that channel. Speed `0.95`. edge-tts stays banned. Put spelling in `say` (names, years as words).

## Steps (format A, narrated facts)
0. **Earlier shots**: shared step 1 (`../shot-history/scripts/shots.py check`).
1. **Research** 6-9 true facts about the place (one fact per beat, each with `src`), one surprise as hook, one lesson as end line. Write `story.json` in `~/Movies/museai/travel-narrated-<slug>/`:
   - beat 1: `{"kind": "plain", "clip": "s1.mp4", "vo": "<hook, ≤ 14 words>"}` plus a `note` line when a big-idea phrase helps: `{"kind": "note", "kicker": "", "title": "no airport", "body": "", ...}` (see `../place-story/scripts/compose.py` docstring).
   - facts: `vo` = one or two short sentences (≤ 22 words), `say` for pronunciation, `src`; `note` only on the 3-5 strongest ("no currency of its own").
   - last beat: `kind: end` with the lesson in `title` and a `cta` ("Follow for more places 🌍").
2. **Shots**: one per beat, each a different real subject of this place, following the "Realism first" shot mix and footage split. First write `footage.json`: per beat `real` (source URL, author, licence, in/out seconds) or `muse` (prompt). Real clips: download from the licensed source, cut to the beat, scale/crop to 1080x1920 and save as `sN.mp4`. Muse beats: one light family (natural daylight or soft overcast), 8 s clips (`DURATION=8`), one `../muse-video/scripts/render-queue jobs.txt` call, absolute output paths.
3. **Voice**:
   ```bash
   uv run --no-project --python 3.11 --with "kokoro>=0.9" --with soundfile --with "misaki[en]" python ../place-story/scripts/vo.py story.json --voice am_michael --speed 0.95
   ```
4. **Music** (after shots, same machine rule): calm cinematic instrumental, soft piano and strings, the place's own instrument when it has one, 70-84 bpm, as long as `compose.py --dry` prints.
   ```bash
   uv run --no-project ../muse-video/scripts/music.py --style "<calm cinematic travel, soft piano, warm strings, gentle pad>" --bpm 76 --body-beats <from --dry> --out ~/Movies/museai/travel-narrated-<slug>/track.m4a
   ```
5. **Check each shot**: `qa.py sN.mp4 --travel 0 sheetN.jpg`; re-render a shot that shows a wrong country's look, fake text, the wrong subject, or a `motion` TIME-LAPSE / blur (rule 5, camera speed); read the `motion` and `noise` lines, do not accept them by eye. Then the realism gate (`realism.md` "Quality gate") on the contact sheet of every shot: a muse shot that fails it is re-rendered once, then replaced with real footage.
6. **Compose**:
   ```bash
   uv run --no-project --python 3.12 --with pillow --with fonttools python ../place-story/scripts/compose.py \
     --story ~/Movies/museai/travel-narrated-<slug>/story.json --music track.m4a --out ~/Movies/museai/travel-narrated-<slug>/travel-narrated-<slug>.mp4
   ```
7. **Verify**: contact sheet (`ffmpeg -i out.mp4 -vf "fps=1/3,scale=180:-1,tile=8x4" -frames:v 1 sheet.png`): hook readable by 2 s, every on-screen phrase matches the sentence spoken, every shot looks like the place, 60-90 s, voice clearly above the bed.
8. **Deliver**: shared step 7. Thumbnail via `../travel-thumbnail` with the surprise as text. Caption via `../social-captions` using the formula above (title with emoji, hook, fact lines, 🤯 payoff, lesson, either/or question, tag-a-friend, follow; no "DM for credit" line, nothing is repost). Record shots in shot history before `FINAL=1`. Destination: one dated folder per reel at the Desktop top level, never `~/Desktop/travel/<place>/`: `DEST="$HOME/Desktop/Travel NN · Ddd DD-MM HHhMM · travel-narrated-<slug>" NO_POST=1 FINAL=1 bash ../muse-video/scripts/deliver.sh ...` (NN = next number in `ls ~/Desktop | grep '^Travel '`; date and time = next free dashboard slot (07h00 or 19h00) after the last Travel folder; re-check `ls ~/Desktop | grep '^Travel '` right before delivering, the dashboard scheduler renumbers; the folder holds the mp4, `... - thumbnail 9x16.jpg` and `captions.txt`). **Never auto-post (user rule 2026-12-10)**: `NO_POST=1` keeps `.museai-post` out of the folder so the posting queue never uploads it; never create that marker by hand. Same convention as the `Chinese NN ·` and `Healing NN ·` folders.

## Steps (format B, silent poem)
Same as A without voice: beats are `note`/`plain` with one small-caps line each (`"title": "THROUGH THE VALLEYS"`, no body), 4-6 s per shot, 10-16 shots, 45-90 s. Lines read as one poem when read in order ("There are places… that stay with you… it overwhelms you… love to experience…"). Light arc: bright day → golden hour → blue night/aurora → bright morning. End card: channel name only. Music carries the mood; size it from `compose.py --dry`.

## Choosing the place
Prefer places with a verifiable surprise: tiny states (Liechtenstein, San Marino, Monaco), countries with unusual rules, famous-not-famous spots, "places that feel like another planet". One place per video; the next video must use new shots (shot history) and a different surprise.

## Maintaining this skill
Same rules as `../muse-video/SKILL.md` "Maintaining this skill": a lesson proven by a render or the user's feedback goes into this file, not into one video. Voice pick is recorded under "Voice" (`am_michael`); change it there if the user changes it.
