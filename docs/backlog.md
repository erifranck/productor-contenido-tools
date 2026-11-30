# Backlog: pending features and open items

> Snapshot of 2026-11-30. Written for agents and other models picking up work in a new session. Each item says what exists, what is missing, what it is blocked on, and where to start. Read [workflow.md](workflow.md) first for how the pipeline is used today, and the `SKILL.md` of the skill you touch.

Ground rules that apply to every item:

- Every effect must land as something the editor can still change in DaVinci Resolve (free version, on Mac and Windows), Premiere second. Never bake effects into one MP4. Overlays are PNG-in-MOV with alpha on upper tracks (Resolve ignores ffmpeg ProRes 4444 alpha; PNG and QuickTime Animation work).
- Propose a plan, get the person's OK, then render. Show still frames for approval when a look is new.
- Editor-facing files go in `<Project>/Editable/` (visible folder); working files go in `<Project>/Timeline/`.
- Code lives in `skills/<skill>/` of this repo and is installed to `~/clip-sorter` with `install.sh` / `install.ps1`. Keep both in sync.

## Status legend

| Tag | Meaning |
|---|---|
| **On hold** | Waiting on an input from the person. Do not start. |
| **Needs test** | Code exists, not validated in the real environment. |
| **To build** | Agreed, nothing built yet. |
| **Needs answer** | A question for the person is open. |

---

## 1. Section transitions between chapters (On hold)

**Goal.** Animated transitions between sections/chapters of a video essay (and between hook/body/conclusion in social cuts), using the person's own frame-by-frame pieces.

**What exists.** `clip_cutter.py export` already writes a `CHAPTER: <title>` marker at each chapter start and `Editable/<name>.chapters.txt` (YouTube chapter list). The plan's ranges accept `"chapter": "Cap 1: Introducción"`.

**Blocked on.** The person's brand color palette and their frame-by-frame transition animations. They will live in a shared Animations/resources library on Drive that every project reuses. Do not invent a palette or placeholder transitions.

**Spec once unblocked.**
- Transitions are often drawn frame by frame over a chroma-key color. Key them once (ffmpeg `chromakey` + `despill`) into PNG-in-MOV with alpha and store the keyed version in the library next to the source.
- New skill command `chroma-transitions` (see the table in [clip-cutter/README.md](../skills/clip-cutter/README.md)): place a transition clip on V3 centred on each chapter marker (or each part marker for social cuts), as a separate trimmable clip.
- Brand palette becomes a style file read by captions and transitions (see item 4).

## 2. Punch-in zooms and behind-you captions (Needs test) — PR #1

**What exists.** [PR #1](https://github.com/erifranck/productor-contenido-tools/pull/1), branch `claude/project-thread-64lr50`, not merged.
- `"zoom": {"scale": 1.2}` in the plan: at each cut between talking-to-camera clips, framing alternates 100% / 120% centred on the face, written as Zoom/Position on each V1 clip (FCPXML `adjust-transform`, Premiere Basic Motion). Screen shares and small webcam boxes are left at 100%.
- `"captions": {"behind": true}`: `behind` caption style at head height, plus `Editable/<name>.cutout.mov` (speaker over transparency) on V3 above the captions on V2.
- `clip_cutter.py stills`: finished-looking frames for approval before the full export.
- `vision.py`: MediaPipe face detector + selfie segmenter (CPU, Apache-2.0, ~250 KB each, downloaded once to `~/clip-sorter/models/`).

**Open items before merge.**
1. **Not opened in Resolve.** Check that Resolve reads the FCPXML zoom/position and the cutout's alpha. Premiere zoom-centre units are a guess.
2. **Cutout is huge.** ~2.8 GB for 79 s at 720p60 as PNG-in-MOV. `"cutout": {"codec": "hevc"}` (Mac HEVC with alpha) is untested in Resolve. Options to try: HEVC alpha, lower fps cutout, cropping the cutout to the speaker's bounding box, or QuickTime Animation.
3. **mediapipe install.** Needs `python3 -m pip install mediapipe` in `~/clip-sorter/.venv` on each computer. Add it to `skills/clip-sorter/SETUP.md` and the install scripts once merged. Check the Mac mini's Python is 3.9 (see item 10).
4. **Scripts not copied to `~/clip-sorter`.** The PR's `clip_cutter.py`, `captions.py` and `vision.py` were not installed on the Mac mini because another session was using them.
5. **Rebase needed.** The PR branched before `f33a176` / `c8baadf` (audio-based pause splitting, new pause defaults in `clip_cutter.py` and `SKILL.md`). Merge `main` into the branch and resolve conflicts in `clip_cutter.py` before testing.
6. Each look should be its own skill command per the person's request (`text-behind`, `punch-in`), not only plan keys.

## 3. Custom motion styles and Remotion-style effects (To build)

**Goal.** A stock of the person's own motion and caption looks, all editable in Resolve: motion graphics anchored to spoken words, effects inspired by the Converzzo plugins (zooms, color pops, price pops, counters, titles) and Remotion caption animations.

**What exists.** Caption styles are one file each in `skills/captions/caption_styles/` (`prompter.py` default, `explosive.py`), with a contract in [caption_styles/README.md](../skills/captions/caption_styles/README.md): `draw(ctx, canvas, t)`, shared easing helpers (bounce, elastic, shake), `--stills` for quick previews, `LANDSCAPE` overrides for 16:9. The person wants to contribute styles themselves. Rendering is Pillow + ffmpeg, no Remotion (Remotion is licensed per company size; see [reviews/converzzo-repos-review.md](reviews/converzzo-repos-review.md)).

**To build.**
- `my-styles`: one style file (fonts, colors, curves) that captions and motion renderers read. Font: Inter is a stand-in; the person wanted Acumin Variable Concept (Adobe-only) and is choosing another. Re-render takes about a minute once they send a font file.
- `motion`: motion-graphic overlays rendered as PNG-in-MOV on V4, anchored to word timings from `<name>.words.json`, placed per a plan the person approves.
- Keep each style/effect a separate small file so new ones can be added by copying one.

## 4. Notion Tasks database verification (Needs answer)

**What exists.** Notion page **Producción** with databases **Video Projects** (Type: Social / Video essay / Animated, Orientation, linked Tasks, Tasks done %, Next action) and **Tasks** (Stage incl. Investigación, Scene or chapter, Owner, Status, Order, Evidence). Views: Waiting on you, AI queue, Doing now, Scenes and chapters, With editors. Agent rules are in [producer-pipeline/SKILL.md](../skills/producer-pipeline/SKILL.md).

**Open.** Formula results can't be read through the Notion API. A sample project **"ZZ test (delete me)"** with three tasks was added to check them: its Next action should read "Guion, chapters (Waiting on you)" and Tasks done should show 33%. Ask the person to confirm what they see, then delete the sample (only after they confirm).

**Also pending.** Nothing writes to Notion automatically yet. The sync loop (folder signals → task statuses, `project.json` mirror) is specified in producer-pipeline but not implemented as a command.

## 5. Name the "_Sin nombre" project (Needs answer)

All of today's test material sits in the temporary ClipStaging project `~/ClipStaging/_Sin nombre/` on the Mac mini: `Clips/Segmento 1.mp4`, `Clips/Segmento 2.mp4` (formerly `Record_2026-11-25-20-10-30_000.mp4`), their transcripts and three exported cuts in `Editable/`. It needs a real name (`YYYY-MM-DD_ShortName`, or the `CODE_PROJECTNAME` convention from producer-pipeline), then `clip_sorter.py push` to Drive.

When renaming, the absolute paths written into the `.fcpxml` / `.premiere.xml` (`link_path`) will break; re-export from the plans in `Timeline/` or tell the person to relink. Clip files should also be renamed to the naming convention (`CL_<PROJECT>_...`) only with the person's OK.

## 6. Blocked threads

### 6a. Transcript and description editor (clip-review)
Built and working: `skills/clip-review/` (`review.py` + `review.html`, launcher `Revisar clips.command` / `.bat`, http://127.0.0.1:8765). Saving was fixed for Python 3.9. Left out of scope and still open: a `/categorize_clips` command, music mood suggestions, and a standard Music/SFX/Graphics kit per project. When the person says "open the reviewer", start `review.py` on their computer and open the page in their browser; do not just give instructions.

Gap seen today: the reviewer edits `.srt`/`.txt` but the captions read `<clip>.words.json`. Edits made in the reviewer must be copied into the words file (see item 8).

### 6b. Project folder template on Drive
Drive access works now (the old "not found" problem was the connector account). Still waiting on the first project name. Drive only lets the connector move files it created, so the person uploads into the project's `Clips/` after the folder is created, or `clip_sorter.py push` creates and fills the folder from the local staging copy. Also migrate the older project that still uses `Clips / B-Roll / Audio` to the current template.

## 7. Horizontal video essays with chapters (Partly built)

**Built.** Captions size from the frame's short side and apply a style's `LANDSCAPE` dict on 16:9 (prompter moves to the lower third, up to 6 words per line; explosive stays centred and smaller). Chapter markers and `chapters.txt` in the clip cutter. Notion has the Video essay type and a Spanish script template "Plantilla: video ensayo (horizontal)" with `CAP n:` headings, `[SOURCE]` and `[TRANSITION]` markers.

**Missing.**
- Not tested end to end on a real horizontal recording in Resolve.
- No command reads the Guion's `CAP n:` headings or `[TRANSITION]` markers to pre-fill chapter ranges or transition points.
- Chapter transitions: item 1.
- The Investigación (research) stage before the Guion lives in the production pipeline and Notion, not in the editing tools.

## 8. Smaller technical debt found in today's test

- **Fix-apply is not a command.** Transcript fixes were applied with a one-off script (`runs/2026-11-30_Segmento1/apply_fixes.py` in the project files, not in this repo). It takes a `corrections.json` list of `[cue, find, replace, A|C, note]`, edits `.srt`, `.txt` and `.words.json` while keeping word timings, and reports misses. Promote it to `clip_cutter.py fixes` (write `<clip>.fixes.md` + `corrections.json`) and `clip_cutter.py apply-fixes` (back up to `Transcription/.originals/`, then write). Also sync reviewer edits from `.srt` into `.words.json`.
- **Whisper must run on the person's computer.** Cloud sessions can't download Whisper models and a folder-access shell can't use the Mac's venv. Use a session that runs on the device (Remote Control) for `clip_cutter.py transcribe`; the fallback `from-srt` gives only estimated word timings.
- **Folders created remotely show as hidden in Finder.** Folders made through the remote file tools come out hidden on macOS. Let the scripts create folders on the device (`make_visible_dir()` clears the flag), or run `chflags nohidden`.
- **Standalone `silence-cut`.** Pause removal exists inside `export` (`tighten`); a command that tightens a whole clip with no topic selection is still to build.
- **First full `scan` → `push` run** of the clip sorter on real inbox recordings has not happened.
- **Resolve relink check.** The FCPXML from `clip_cutter.py` has been imported by the person, but relinking after moving a project to another computer is untested.
- **Open questions in workflow.md:** separate Review/Done root folders, Whisper model/language defaults (`small`, `es` used today on the Mac mini; workflow.md's scripts say `medium`).

## 9. Where things are

| What | Where |
|---|---|
| Repo | `erifranck/productor-contenido-tools` (`main`) |
| Installed scripts | `~/clip-sorter/` on the Mac mini (venv with faster-whisper; Ollama runs `qwen2.5vl:7b` for descriptions only) |
| Local staging | `~/ClipStaging/<Project>/` |
| Drive root | "Proyectos para Editores": `InProgress (Not Editor Selected)`, `Proyectos_Jesus_editor`, `Proyectos_Vivi_editora` |
| Notion | Producción > Video Projects, Tasks, Plantillas (Spanish, for humans) |
| Today's run artifacts | project files `runs/2026-11-30_IAenAnimacion/`, `runs/2026-11-30_Segmento1/` |

## 10. Environment notes

- Computers: one Windows PC and two Macs (Mac mini is the main one; the MacBook has its own ClipStaging). Resolve free on both platforms.
- Mac mini system `python3` is 3.9: avoid 3.10+ only APIs (`Path.write_text(newline=)`, `match`, `X | Y` type hints at runtime).
