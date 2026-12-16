---
name: clip-cutter
description: Cut a topic out of a long recording or livestream into an editable DaVinci Resolve / Premiere timeline, on sentence boundaries, with pauses removed and captions as SRT. Use when the user says "corta", "clip cutter", "saca X segundos sobre <tema>", or names a topic to find in a long video.
---

# Clip cutter

Turn "40 sec about '<topic>'" plus a long recording into a timeline the editor can still trim. Nothing is rendered: the result is cuts on the original file.

Script: `clip_cutter.py` in this folder (installed copy: `~/clip-sorter/clip_cutter.py`) (needs Python 3.9+, ffprobe; `transcribe` also needs faster-whisper).

## 1. Ask once, then work

Before starting, confirm only what is missing:
- Which recording (a file in `<Project>/Clips/`), the topic in the user's words, and the target length (default 40 s, 60 s max for Reels/TikTok/Shorts).
- Whether to remove pauses (default yes: any pause over 0.45 s, heard in the audio or seen between words, cut down to 0.2 s; use `"tighten": {"max_gap": 0.45, "keep": 0.2}`).

## 2. Word-level transcript

Look for `<Project>/Transcription/<clip>.words.json`. If missing:

```
python3 ~/clip-sorter/clip_cutter.py transcribe "<Project>/Clips/<clip>.mp4" --model small --language es
```

If Whisper can't run (no model on this machine), estimate word timings from the existing `.srt` and the audio:
`python3 ~/clip-sorter/clip_cutter.py from-srt <clip>.srt <clip>.mp4 --out <Project>/Transcription/<clip>.words.approx.json`.
Cuts still land in real pauses (the exporter snaps every cut to quiet audio), but a cut inside a burst of speech can pull in a neighbouring word, so prefer ranges that start and end at pauses. Say in the report that timings are estimated.

## 2b. Fix Whisper mistakes (show before saving)

Read the whole transcript and list nonsense words with the fix (Spanish streams: "la ella"/"la ida"/"y a" misheard for "IA", missing accents, names like DotCSV). Mark each fix **Applied** (obvious) or **Check** (a guess). Write `<clip>.fixes.md` and a corrected `.srt` for the user to review; never overwrite the original transcript until they approve (backups go to `Transcription/.originals/`). Build words and captions from the corrected text.

## 3. Find the topic

1. Get candidates: `python3 ~/clip-sorter/clip_cutter.py sentences <words.json> --search "<topic>" --window 90`
2. Read each candidate in full with some context: `sentences <words.json> --from N-10 --to M+10`.
3. Pick the passage that best covers the topic. Rules:
   - Start on a sentence that makes sense with no context (a hook, a claim, a question). Skip "bueno", "entonces", "como decía", greetings, and chat replies ("sí, Juan, buena pregunta") unless they are the point.
   - End on a sentence that closes the idea. Never end mid-list or on a cliffhanger to a later part.
   - Ranges can be non-contiguous (`ranges` is a list) to drop a tangent or a repeated take in the middle. Prefer one range when it fits the target.
   - Stay within about 15% of the target length after pause removal (sentence length is in the listing).
   - If the topic appears more than once in the stream, show the user the 2-3 best options instead of choosing silently.

**Rule for every social media cut** (vertical shorts, reels, summaries, any "video de X minutos sobre Y"): always define **hook → body → conclusion or call to action**, and show these three parts with their text and times in the plan. Use a CTA only when the speaker actually says one; otherwise end on a conclusion. Build them from the best passages anywhere in the stream (ranges can come in any order). The hook is the strongest single claim. Say when the material has no CTA so the user can add one (a text card or a 3 s recording). Put a marker at the start of each part.

**Horizontal and vertical.** The cut keeps the source's size and frame rate (9:16 or 16:9 alike), and captions switch to a horizontal layout on their own (see the captions skill).

**Video essays with chapters.** For a long horizontal video split into sections, give each range a `"chapter"` title (`{"from": 12, "to": 80, "chapter": "Cap 1: Introducción"}`); a chapter can span several ranges, only the first range of each chapter needs the title. Export adds a `CHAPTER: …` marker at each start and writes `Editable/<name>.chapters.txt` (YouTube chapter list, starts at 00:00, paste into the description). Section transitions between chapters are not built yet: they will come from the user's own motion pieces and brand palette in the shared Animations/resources library.

## 4. Propose the plan, wait for OK

Show the user: sentence ranges with times, the exact text that will be kept, the estimated length, and any dropped middle part. Only export after they approve (they can change ranges by sentence number).

## 5. Export

Write `<Project>/Timeline/<name>.plan.json` (name: `<YYYY-MM-DD>_<ShortTopic>`, no spaces):

```json
{
  "name": "2026-11-30_SquashStretch",
  "source": "../Clips/live_2026-11-28.mp4",
  "words": "../Transcription/live_2026-11-28.words.json",
  "ranges": [{"from": 412, "to": 431}, {"w0": 5120, "w1": 5188}],
  "tighten": {"max_gap": 0.45, "keep": 0.2},
  "pad": 0.12,
  "target_seconds": 40,
  "caption_words": 5,
  "markers": [{"sentence": 418, "note": "B-roll: Disney 12 principles chart"}]
}
```

Ranges take sentence ids (`from`/`to`) or word indices (`w0`/`w1`, from `sentences <words> --words-at 8:55-9:10`). Paths are relative to the plan file; `link_path` sets the media path written into the XML when exporting on another machine. Omit `tighten` to keep pauses. Then:

```
python3 ~/clip-sorter/clip_cutter.py export "<Project>/Timeline/<name>.plan.json" --preview
```

## 5b. Punch-in zooms (optional)

For talking-to-camera footage, jump cuts look organic when the framing changes at each cut. Add to the plan:

```json
"zoom": {"scale": 1.2}
```

At every cut the framing alternates wide (100%) and tight (120%), zoomed around the speaker's face so the face stays put and the frame stays filled. Each clip gets it as a Zoom / Position on V1 (Resolve Inspector > Transform), so the editor can change or remove any of them. Only camera shots zoom: a clip counts as camera when a face at least `min_face` (default 0.15) of the frame height shows in most sampled frames; screen shares, a small webcam box in a stream layout, or no face keep 100% and restart the wide/tight pattern. Knobs: `levels` (e.g. `[1.0, 1.15, 1.3]` to cycle three framings), `min_face`, `headroom`, `samples`. Per range, `"zoom": false` turns it off and `"zoom": 1.3` forces a level (also on a screen-share clip).

Needs `vision.py` next to this script and `python3 -m pip install mediapipe`. The two models (Google MediaPipe face detector and selfie segmenter, ~250 KB each, Apache-2.0, CPU) download once to `~/clip-sorter/models/`.

## 5c. Behind-you captions (optional)

Words pass behind the speaker. Add `"behind": true` to the plan's `captions`:

```json
"captions": {"behind": true, "style": {"font_bold": "...", "font_thin": "..."}, "bold": ["IA", "ritmo"]}
```

This picks the `behind` caption style (big words, 1-2 at a time) at the speaker's head height (found by the face detector; set `style.y` to override, or `zoom.behind_lift` to move it), and renders `Editable/<name>.cutout.mov`: the speaker cut out over transparency, which goes on **V3 above the captions on V2**, piece by piece with the same zoom as each V1 clip. Resolve free has no Magic Mask; this clip replaces it. Optional `captions.cutout`: `region` `[x, y, w, h]` (0-1) to cut out only part of the frame (the webcam box of a stream layout), `codec: "hevc"` for a ~30x smaller file on a Mac (HEVC with alpha; the default PNG-in-MOV works everywhere but is ~2-3 GB a minute at 720p60), `feather`, `choke`, `smooth`, `low`/`high` for the mask edge.

## 5d. Caption mood and editable titles (optional)

`"style": {"name": "dynamic"}` mixes caption styles by how each phrase is said (export measures loudness and pitch per word) and `"titles": true` adds the captions as editable Text+ titles on the top track of the `.fcpxml`, to animate by hand in Resolve. Both are in the captions skill.

## 5e. Approve with stills first

Before a full export (the cutout takes a few minutes), show the user finished-looking frames:

```
python3 ~/clip-sorter/clip_cutter.py stills "<Project>/Timeline/<name>.plan.json" --out "<Project>/Timeline/<name>.stills.png"
```

It draws, just after the first cuts, the frame as the timeline will show it: V1 with its zoom, captions, and the cutout on top, labelled with time, clip and zoom. `--at 1.5,8,20` picks times on the cut. Look at it yourself, then send it; export only after the user approves (they may ask for a different zoom level, caption height, or style).

## 6. Check, then report

Read `<name>.md`: the length, the first and last words of each clip, and the text on the timeline. If the text starts or ends mid-idea, or the length is far from the target, fix the plan and export again. Then tell the user:
- Length and number of clips, pauses removed.
- `Editable/COMO_IMPORTAR.pdf`: the editor guide (Spanish: what each file is, import, relink, alpha, what to edit, where to put the final export). It lives once in this skill at `assets/COMO_IMPORTAR.pdf`; `export` copies it into `Editable/` if it isn't there. If you put files in `Editable/` any other way, copy it yourself. Always mention it; it's what the user forwards to an editor. Edit the guide only in `assets/make_guide.py` and regenerate the PDF.
- The captions clip is PNG-in-MOV so Resolve keeps its transparency (ffmpeg's ProRes 4444 showed a black background). If it still shows black, the fix is **Clip Attributes > Video > Alpha Mode: Straight** (it's in the editor guide).
- How to open it: **Resolve**: File > Import > Timeline > `Editable/<name>.fcpxml` (relink to `Clips/` if asked), then import `<name>.srt` into the Media Pool and drag it onto the timeline for the subtitle track. **Premiere**: File > Import > `<name>.premiere.xml`.
- `<name>.words.json` is the input for the captions step.
- With zoom: which clips zoomed (the report's Framing table). With behind captions: `<name>.cutout.mov` is on V3; if the editor moves or retimes a V1 clip, the V3 piece above it must move too (select both).

**Never overwrite an export the user may already be editing.** Once the user has the files, any change (new cut, pause removal, caption style) is exported under a new name (`<name>_v2`, `<name>_sinpausas`, …). Overwriting `<name>.captions.mov` under a timeline the user already imported makes it go offline or out of sync. To rebuild an older cut exactly, export with its old settings; `"tighten": {"audio_pauses": false}` turns off the audio-pause cuts added on 2026-11-30.

Never edit or move files in `Clips/`. Two output folders: `Timeline/` holds the working files (plan, word timings, report) and may stay out of sight; `Editable/` holds what the editor opens (`.fcpxml`, `.premiere.xml`, `.srt`, `.captions.mov`, `.preview.mp4`) and must be a normal visible folder. `clip_cutter.py export` creates `Editable/` that way on the user's computer (it clears any hidden flag). If files were copied over with a remote file tool instead, check `Editable/` shows in Finder / Explorer (`chflags nohidden` on macOS) and give the user the exact path.
