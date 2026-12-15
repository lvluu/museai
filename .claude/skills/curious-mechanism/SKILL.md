---
name: curious-mechanism
description: Make a video for The Curious Mechanism (@curiousmechai) - a faceless, AI-illustrated educational channel that explains the hidden engineering, design decisions and strange history of everyday things, in a classic 2D motion-graphics explainer look (dark navy background, flat shapes with simple flat shading, full characters with clear faces, hair and clothing, teal / amber / cream with a thin red for danger). Every story opens on what went wrong (an accident, a failure, a near miss) and then explains why. Long-form 8-12 min 16:9 mini-documentaries (one a week), 30-55 s 9:16 Shorts (complete mini-stories) and 60-150 s "ladder" Shorts (build one system part by part: problem, fix, "That's the ..."), built from one episode.json - verified claims with 2 sources each, a script for the ear, illustrations through museai animated scene by scene with muse video, one fixed narrator voice, editorial labels drawn in the edit, a 1280x720 thumbnail drawn by muse and a QA gate. Use for "Curious Mechanism", "curiousmechai", "why are airplane windows round", "how X actually works", "hidden engineering of X", "everyday engineering video", "explainer like the airplane window one", "build it up part by part like the red lights / security camera Short", or the next episode or Short of this channel.
---

# curious-mechanism

Paths are relative to this folder. Script: `scripts/cm.py` (run with
`uv run --no-project --python 3.12 --with edge-tts --with pillow python scripts/cm.py ...`).
The full channel playbook is in `playbook/` (`PLAYBOOK.md`, `brand/style-guide.md`, `templates/`,
`research/topic-backlog.md`, `production/001-airplane-windows/`). The channel kit (handle, bios, art) is
`../new-channel/channels/curious-mechanism/`. Never print `data/api_key` or `data/accounts.json`.

**Honesty rule**: never say a video, file or check exists or passed unless the command that makes it ran
and its output says so. Never put a fact into narration that is not a verified claim with 2 sources.

## The channel in five lines
- One video answers one question an ordinary viewer never thought to ask ("Why are airplane windows round?").
- Pillars: Everyday Engineering + Invisible Systems ~80 %, Strange Origins ~15 %, Forgotten Mechanisms ~5 %.
- Look: classic 2D motion-graphics explainer, like a modern flat-design animated explainer video
  (`prompt/look.txt`, `prompt/avoid.txt`): solid dark navy background, flat shapes with simple flat shading
  (no cel shading, gradients or cross-hatching), rounded shapes suited to bouncy motion, generous empty dark
  space, deep teal and warm amber as the two main accents, cream/white highlights, a thin red reserved only
  for danger or the key part. People are full flat-design characters with a clearly readable face, hair and
  era-appropriate clothing, never a blank silhouette. Never photoreal. No text inside generated images:
  labels are drawn in the edit.
  (2026-12-06: replaces the faceless silhouette-people minimal infographic look - muse's blank, clothesless
  humanoid shapes read as deliberately hiding people, which the user flagged as wrong, not minimal; the new
  look keeps the channel's navy/teal/amber identity but gives people a real face, hair and clothing.) Change
  the look in those two files only. `CM_LOOK=minimal` renders the previous faceless-silhouette look
  (`prompt/look-minimal.txt`) into its own work folder `<id>--minimal` for comparison, `CM_LOOK=cartoon`
  renders the cel-shaded cartoon look (`prompt/look-cartoon.txt`) the same way, and `CM_LOOK=painted` still
  renders the original painted look the same way.
- Story = problem, then the engineers' solution (user rule 2026-11-21, model episode: s003 v2 "How do we
  protect internet cables from underwater avalanches?"). Tell a good story that leads the viewer into a real
  problem; let the problem lead to the solution engineers actually use; end on a twist and the viewer's own
  everyday object. The opening does not have to be an accident or a shock: any real problem told well works
  (an accident, a failure, a myth, a limit of nature, a daily nuisance). The video teaches what the viewer
  did not know, never just a detailed retelling of an event: an incident gets 1-2 scenes as evidence, the
  solution gets most of the time. Before writing scenes, state in one line: the problem, the solution, and
  the surprise.
- People: anonymous, ordinary passengers, crew, engineers, drawn as full flat-design characters with a
  clearly readable face, hair and era-appropriate clothing; emotion reads from face and pose together.
  Never a real victim's face, never invented dialogue or quotes, no gore. Show the accident itself
  (viewers expect to see it), but only from
  far away, as a witness would (a jet breaking apart high in the sky), or through what it leaves (an empty
  gate, a suitcase). Never people dying, never inside the cabin at the moment of the accident.
- Voice: one narrator for the whole channel (`CM_VOICE`, default `en-US-AndrewNeural`, rate `+0%`): a curious
  storyteller, warm, restrained, a pause before reveals. Change it only for the whole channel, never per video.
- Language: episode `"lang"` (default `en`; `vi` = `vi-VN-NamMinhNeural` at `+15%`) sets the narrator, rate, outro, title
  formulas (vi: *Vì sao...?* / *Làm sao...?*), Whisper language and word limits (vi counts syllables, ~3.1/s at +15%
  measured, so a Short is 84-145). A translated version reuses the original's pictures and clips: new episode
  `<id>-vi` with `from_video`, copy `img/` and `anim/` into its work folder, then `voice`, `build`, `thumb`, `qa`.
  Vietnamese runs longer than English: trim lines until `qa` shows <= 60 s and no scene over its clip by 25 %.
  edge-tts sometimes fails a whole burst ("No audio was received"); run `voice` again.
  To publish both languages as one video: after `voice` for both, `cm.py dual <id> <id>-vi` builds both on one
  timeline (each scene lasts the longer of its two narrations) and writes `<id>-dual.mp4` (audio 0 = eng default,
  audio 1 = vie, English and Vietnamese subtitles) and `<id>-vi.m4a` (the Vietnamese audio, same length as the video)
  in the `<id>` work folder. Facebook, TikTok and Instagram play only the first track; YouTube takes the m4a as a
  multi-language audio upload. Labels are burned in English in the dual file. It exits 1 if the lengths differ by > 0.1 s.
- Title formulas: *Why does X...?* / *The hidden engineering inside X* / *How X actually works*. Thumbnail:
  one subject, 2-4 words that are not the title.

## Pipeline (one episode = `episodes/<id>/episode.json`)
Order matters: research, then script, then pictures. Never generate images before the script is locked.

1. **Topic.** Pick from `playbook/research/topic-backlog.md`; score it with
   `playbook/templates/topic-scorecard.md`. Approve at >= 20/25; Evidence < 3 = reject, however good the rest.
2. **Research.** Fill `claims` in the episode: every fact the narration states is one claim with 2
   independent sources (title, publisher, URL) and `verified: true` only after you opened both and they agree.
   Prefer primary sources (accident reports, manufacturer docs, museums, textbooks). An AI answer is never a
   source. List myths: they often make the best twist. Cannot verify? Cut it, or say the doubt on screen.
3. **Script = scenes.** `python scripts/cm.py new <id> "<Title>" [--short]` copies `episode.template.json`.
   Each scene: `say` (narration for one picture, 4-8 s and never over 9 s: one muse clip is at most 10 s, user rule
   2026-11-24; `check` fails a longer line and `qa` fails a scene over 10 s; split it, written for the ear), `section`
   (hook / mystery / background / mechanism / discovery / payoff), `image` (`subject`, `show`, `variant`:
   main | cutaway | closeup | map | diagram) or the id of an earlier scene to reuse its picture, `move`
   (push_in | pull_out | pan_left | pan_right | pan_up | pan_down | still), `labels` (uppercase editorial
   labels drawn on the frame), `claims` (ids the line relies on).
   - Long-form: 1150-1750 words (8-12 min at ~145 wpm). Hook <= 20 s, no channel intro. Structure from the
     playbook: hook, mystery, background, mechanism (analogies), unexpected discovery, payoff.
   - Short: 75-130 words, 30-55 s, spoken hook <= 3 s that names the problem ("Avalanches can cut the
     internet."), the problem shown (1-2 scenes), the question "so how do engineers deal with it?" (1), the
     solution step by step (3-4), the twist (1), the payoff on today's object. A complete mini-story, never a
     trailer for the long video.
   - Ladder Short (`new <id> "<Title>" --ladder`, format `ladder`): 140-360 words, 60-150 s, 9:16, same 2D look.
     Model: the bru3D Short "Those red lights are NOT just for decoration" (2026-11-26), which builds a home
     security system part by part. The viewer builds one system in the second person ("Put a camera by your
     door..."), and each rung solves the last rung's problem:
     1. The problem, starting with "But..." ("But the burglar doesn't open anything. He breaks a window.").
     2. The fix, shown as one new part appearing in the picture.
     3. The name, said as a reveal ("That's the motion sensor.").
     Each scene has a `rung` (1, 2, ...); `check` wants 4-7 rungs in order, warns about a rung with no name
     beat, and fails when the last line ends a sentence. Plan the rungs as one line each before writing scenes:
     problem, fix, name. Simple and everyday first, then deeper. The title's mystery ("the red lights") is
     answered late, around 75 %. The last rung is a twist the viewer can check at home (why the camera clicks
     to black and white at dusk), then one practical tip.
     The ending comes back to the start: the last line closes the story by naming the first rung's object
     ("...every one of them still starts with two lights at a crossing."), and the last picture shows the same
     view as S01. Give the last scene's image `"ref": "S01"`: `images` attaches S01's picture as the
     reference, so muse redraws the same view instead of a new one. Then the channel's subscribe outro plays,
     like every other episode (user rule 2026-11-26: "thiếu outro"; it replaces the earlier loop with no outro).
     Look at the last picture against S01 yourself: the `rung` checks do not cover it.
     The same research rule applies: every rung's fact is a verified claim with 2 sources.
   - Every scene has its own illustration and its own muse clip: never reuse a picture (`"image": "S03"`)
     (user rule 2026-11-23: the same clip seen twice in one video is unacceptable; `check` fails on it).
     A crash is drawn as what it is (the airliner clearly snapping apart, smoke trails, falling pieces),
     never as a flash or starburst that reads as fireworks.
     Every picture must make physical sense: a test rig, tank or wreck has no passengers or crew inside
     (user note 2026-11-23: passengers drawn in a fuselage being filled with water).
     Long-form budget: 12-18 main + 8-12 close-ups + 4-6 cutaways + 2-4 maps.
4. **Gate.** `cm.py check <id>` must print `RESULT ok` (length, hook, every claim with 2 sources and
   verified, no filler phrases like "since the dawn of", no text asked of the image model, valid
   moves / reuse, title formula, 2-4 thumbnail words). `--draft` lets unverified claims through for a test
   render only; never publish a draft.
5. **Pictures.** museai must run on the real browser driver (`python -m museai` with accounts; the mock
   driver returns 64 px squares that QA rejects). `cm.py images <id>` renders each scene's illustration with
   the master prompt from `playbook/brand/style-guide.md` at the episode's frame (16:9 or 9:16) into
   `videos/curious-mechanism/<id>/img/`; existing files are skipped, `--only S04` redoes one. Look at every
   image at 100 %: reject photoreal frames, garbled letters, wrong mechanics (check against a real
   reference photo). AI illustrations are not automatically accurate technical diagrams.
6. **Voice.** `cm.py voice <id>` -> one wav per scene + `timeline.json` (0.3 s breath inside a section,
   0.7 s between sections, 1.2 s hold at the end; every episode ends with the `CTA` subscribe outro from cm.py,
   ladders included). Listen to it before building; fix a word by rewriting the
   line (spell a name the way it sounds), then re-run (unchanged lines are cached).
7. **Animate.** Every scene is a muse video clip, not a still (user rule 2026-11-13: "I want animation").
   Each scene needs `motion`: one simple thing that moves and how, in concrete terms (the crack grows in
   short jumps, the water rises, a single line of dots drifts along the flow path), never several things
   moving at once; `move` becomes the camera line. `cm.py anim <id>` writes one
   `muse-video` job per scene into `anim/jobs.txt` (`STYLE=animation`, the scene's illustration as the
   first frame, `DURATION` = scene length + 0.5 s, min 5 s); run it in ONE background call with
   `../muse-video/scripts/render-queue anim/jobs.txt` (one clip at a time, ~10-15 min each).
   `--only S05` re-renders one clip (RETAKE). Look at every clip: same minimal flat look and palette as the
   still, the motion happens, no warp, no text, no cut.
8. **Build.** `cm.py build <id>` -> `<id>.mp4` (1920x1080 or 1080x1920, 24 fps like the muse clips): each scene's muse clip,
   muted and cut to the scene length (a clip up to 25 % short is slowed to fit, a shorter one holds its last frame; a clip drawn on twos, each picture shown twice, is interpolated to 24 fps); a scene without a clip falls
   back to a slow 8 % push / pull / pan on its still. Labels fade in after 0.6 s, narration -14 LUFS,
   optional licensed music (`music.file`, ducked under the voice), plus `<id>.srt` captions.
9. **Thumbnail.** `cm.py thumb <id> [--scene S03]` -> `<id>_thumb.jpg` (1280x720). muse draws the whole thumbnail
   (user rule 2026-11-23: every picture comes from muse): paper left with the 2-4 `thumbnail.text` words in ink
   blue + muted red, the scene's illustration attached as the reference on the right, brass CM mark. OCR
   (rapidocr) must read the words exactly; a miss is redrawn, up to `THUMB_TRIES` (3), then it stops and keeps
   the last render as `<id>_thumb_muse.png`. Still look at it: OCR does not see a wrong drawing.
10. **QA.** `cm.py qa <id>` checks frame, duration, audio, loudness, image size, time per picture and the
   thumbnail, then runs muse-video's quality gate `../muse-video/scripts/qa.py --travel` on the video
   (sound, noise, smooth: no freezes, repeated frames <= 5 %, no jumps, cuts only at the scene changes via
   `PLANNED_CUTS`; motion is only a WARN, it is tuned to real footage) and Whisper (`transcribe.py`,
   `WLANG=en`): >= 90 % of the narration heard as written. A jump inside a clip = re-render that clip
   (`anim --only`). Look at
   `<id>_qa.jpg`. Then it prints the playbook's manual checklist. Go through each manual line. Never publish with an
   unresolved factual error, a misleading thumbnail or a copyright doubt because of a deadline.
11. **Publish.** Description from `playbook/publishing/descriptions.md`: chapters, every source, "original
    illustrations created with AI-assisted tools", music licence, max 3 hashtags (`#howitworks
    #engineering #designhistory`). Turn on YouTube's *altered or synthetic content* label when the policy asks.
    Log music / SFX in `playbook/templates/asset-license-log.md` and results in
    `playbook/publishing/analytics/metrics-log.md`. Schedule: 1 long-form + 2-3 Shorts a week.

## Episodes
- `s010-manhole-round` - Short "Why Are Manhole Covers Round?": a round cover can't fall through its own
  opening at any angle (always wider than the hole) while a square one can slip in diagonally, no need to
  align it to fit, easier to roll than lift, and the myth-check that IBM asked this in interviews since the
  1960s, long before the "Microsoft interview question" reputation. First narration recorded back at the
  normal `+0%` rate (2026-12-09), after two episodes trying `+15%` then `+10%` on s009 - the user settled on
  normal speed being correct after all. `qa`'s smooth check failed on the payoff scene (S10, a pedestrian
  walking away) with the same dense cluster of jumps across 6 straight re-renders, including after rewriting
  its `motion` text three times (a full walk cycle, a plain forward step, then just a hair/jacket breeze) and
  changing `move` from `pull_out` to `still` - the jump positions and rough severity barely changed between
  attempts, which was the tell that the motion wording was not the cause. `on_twos()` on the clip returned
  `False` (muse was not drawing it on twos), ruling out the usual judder fix. The one change that actually
  worked was re-rendering the still **picture** itself (`images --only S10`, same prompt text) before
  re-animating: the first picture's own fine detail (hair strands, backpack fold lines, cover grooves) was
  evidently what drove the clip instability, not the motion instruction layered on top of it. Lesson: when a
  clip keeps failing `qa`'s smooth check in the same place across several re-renders with different motion
  wording, suspect the source picture before the motion text - redraw the picture first, cheaper than several
  failed animate+build+qa loops.
- `s009-elevator-mirror` - Short "Why Does Your Elevator Have a Mirror?": the NY law requiring a viewing
  mirror in self-service elevators, the wheelchair blind-spot reason, the illusion-of-space reason. First
  episode in the classic 2D motion-graphics look (2026-12-06), after the user flagged the previous
  faceless-silhouette look as looking wrong ("Muse tạo ra hình ảnh có hình dáng con người nhưng không có mặt
  mũi và trang phục, trông hơi kỳ"); v1 was produced and delivered in the old silhouette look, then every
  scene's `image` text was rewritten from "a silhouette figure" to "a person ... face, hair and clothing
  clearly visible" and the whole episode was re-rendered (pictures, clips, build, thumbnail) on the user's
  "tạo lại video elevator" - the narration and claims did not need to change, only the visual description.
  Two retakes were needed: a `still`-camera scene (S06) kept snapping from a wide to a tight framing in its
  first ~0.3 s regardless of the motion wording (fixed by chance on a third render; the exact wording change
  did not reliably control it - look at the clip's first few frames, not just its last); a close two-person
  mirror shot (S02) had a fine-detail (hair/face) alternating two-frame flicker that `qa`'s smooth check
  caught as a cluster of jumps right after the cut into it, fixed by a plain re-render with the same prompt.
  Both were diagnosed by reading several frames across the clip (not just one), not by changing the episode
  text.
- `s008-microwave-mesh` - Short "Why Does Your Microwave Door Have Tiny Holes?": the door's mesh holes are far
  smaller than a microwave's 12 cm wavelength so the waves reflect off it, while light's much shorter wavelength
  passes through the same holes; the federal leakage limit on the door seal. First episode in the new minimal
  flat infographic look (2026-11-28); the diagram scenes needed 2-3 retakes each to keep the animate step from
  drifting back into the old cel-shaded look (fixed by adding a `STYLE: keep the exact flat look` line to the
  anim prompt in `cm.py`, and by using `push_in`/`still` moves instead of `pull_out` for the shots that kept
  inventing cartoon-style surroundings). v1 (8 scenes, 36 s) shipped with no context before the diagrams and
  moved too fast to follow; user feedback (2026-11-29: "tôi không hiểu gì về content của video"). v2 (10
  scenes, 47 s) opens on a wide establishing shot of the whole microwave before any abstraction, gives each
  diagram a real cut-out gap in the mesh instead of a circle or outline drawn on solid mesh (the first version
  looked like a sticker, not an opening), draws the waves as a plain zigzag line labelled in the edit instead
  of an ambiguous thick arc, and gives the wave and the light their own short beat each rather than merging two
  ideas into one line. `pan_right`/`pull_out` on scenes revealing a cavity or a wider room re-invented duplicate
  or cartoon-style surroundings on a couple of retakes; `still` with the motion stated as a continuous small
  change (a slow breathing glow, not "nothing moves at all") avoided both that drift and the QA repeated-frames
  fail that too many literally-frozen clips triggered. One more round after v2: the "watch your food cook" line
  was still illustrated as abstract glowing dots on the mesh grid with nothing recognisable as food (user:
  "chúng ta đã quá tay với việc chỉ dùng những hình ảnh quá đơn giản"); redrawn as a plain recognisable plate of
  food on a turntable, seen through a faint mesh overlay, same palette. The lesson: diagram pure mechanism
  beats, draw concrete beats (an object or action the viewer already pictures) recognisably, don't abstract
  both alike.
- `s008-microwave-mesh-vi` - the Vietnamese version of s008 (same pictures and clips, `from_video`), translated
  with a review table before recording (2026-12-04). Labels translated except the bare unit "2.45 GHZ".
- `s005-lighthouse-lens` - Short "How does a lighthouse throw light so far?": lamps losing most of their light,
  Fresnel's stepped lens of prism rings gathering it into one beam, the same rings in car tail lights.
- `s004-rail-gaps` - Short "Why don't train tracks have gaps anymore?": sun kinks, old jointed rail,
  continuous welded rail stretched to a summer stress-free temperature and locked down, white paint.
- `s004-rail-gaps-vi` - the Vietnamese version of s004 (same pictures and clips), the first `lang: vi` episode.
- `s003-cable-avalanche` - Short "How do we protect internet cables from underwater avalanches?": the model
  for the story shape (1929 Grand Banks breaks as 1 scene of evidence, then routing, many paths, repair
  ships with a grapnel, cables that sense earthquakes). The rejected v1 (an incident retold in detail) is
  kept in `videos/curious-mechanism/s003-cable-avalanche/_v1/`.
- `s002-comet-corners` - Short "Why do airplane windows have round corners?": the 1954 Comet breakups,
  the water-tank test, the crack at the roof ADF window (not a passenger window), stress at corners.
- `s001-window-hole` - first test Short (hole in the window), engraving look; rejected by the user
  (look hard to see, no incident hook). Kept as a reference, not for publishing.
- Long-form 001 airplane windows: research leads in `playbook/production/001-airplane-windows/`
  (none verified yet; the Comet crack origin nuance is the trap most videos get wrong).

## Rules
- Do not mass-produce near-identical videos: each one needs real editorial input (YouTube's
  repetitive-content rule is the main monetisation risk for AI channels).
- Never invent quotes, dialogue or historical scenes. Stylised illustration only, never fake evidence.
- Change rules in this file, `scripts/cm.py` or `playbook/`, not in one episode's prompts.
