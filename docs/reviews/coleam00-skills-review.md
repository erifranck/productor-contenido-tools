# Review: coleam00/skills (focus: edit-video)

Reviewed 2026-11-29, read-only. MIT license (Cole Medin). Active: last commits Nov 14-21 2026.

## What the repo is

Cole Medin's personal Claude Code skills folder, installable as a plugin (`/plugin marketplace add coleam00/skills`). Most skills are about coding with agents (the prime → plan → implement → validate → review → commit → PR loop, worktrees, hooks, a config audit). The one relevant to you is **`edit-video`** (~5,800 lines of skill docs + Python scripts). There's also `drive-screen` (agent drives the screen) and some hooks, not relevant here.

## edit-video in short

A script-driven pipeline for talking-head footage, built on one principle: **the agent can't watch video, so every stage ends with a check it can read** (word diff, table of numbers, frame grid). A stage is done only when the check passes.

Stages:
1. **Workspace + transcript** with faster-whisper large-v3, word timestamps. Agent reads the whole transcript and notes retakes, false starts, contradictions.
2. **Cut points** (`cutpoints.py`): heads, tails, joins, flags `RETAKE?` pairs. Hand-set cuts are placed with **forced alignment** (`align.py`, torchaudio MMS_FA), not Whisper's times, which are often off by a few hundred ms.
3. **Pauses and slips inside takes** (`pauses.py`): quiet stretches ≥0.6 s spliced down to 0.25 s; repeated words confirmed on raw audio first, because Whisper invents doubles.
4. **Eyes and split edits** (`eye_strip.py`): frame strips at every cut; if the speaker looks away before the last word, the picture cuts early and the audio continues (a J/L cut).
5. **Assemble + validate**: alternating punch-in (about 10% face-size change) to hide jump cuts, loudness leveling; `validate_cut.py` fails on dead air >0.3 s, cuts on sound, or a clipped tail.
6. Scene-change transitions for screen recordings. 7. Word-highlighted captions + `.srt`. 8. Motion-graphics B-roll (HyperFrames), anchored to spoken phrases, not typed seconds. 9. Export at -14 LUFS with an A/V sync check.

Every decision lives in small JSON files: `cuts.json` (segments), `overrides.json` (`drop`, `in`, `out`, `video_out`, `splice`) and `cut/timeline_<tag>.json`, which maps every segment to its **source file + audio in/out + picture in/out**. Basic mode is fully local; "full" mode (OpenRouter) is opt-in because it uploads footage.

## Why it fits your Resolve goal better than Converzzo

Converzzo bakes everything into an MP4. edit-video also renders an MP4, but its decisions are already a clean **edit decision list**: `timeline_<tag>.json` has source clip path, in/out, and separate picture/audio in/out for split edits. That's almost exactly what a DaVinci Resolve timeline needs. A small exporter can turn it into:

- **OpenTimelineIO (`.otio`)**: Resolve 18.5+ imports it natively (File > Import > Timeline). This is the main target.
- **FCPXML**: also imports into Resolve; a fallback if OTIO has issues.
- **FCP7 XML (`xmeml`)**: for Premiere (Premiere doesn't read FCPXML). OTIO's adapters can write it.
- **`.srt`**: already produced by step 7; Resolve imports it as a subtitle track you can style.

Mapping:
| edit-video decision | In the Resolve timeline |
|---|---|
| segment in/out on a source clip | clip on V1 + A1 pointing at the original file in `Clips/` (fully trimmable) |
| `video_out` split edit | V1 and A1 cut at different points (J/L cut) |
| punch-in | clip scale ~110% (FCPXML transform; check how Resolve imports it, otherwise a marker) |
| pauses/slips removed | real cuts, so the editor can roll them back |
| `RETAKE?` kept/dropped | kept take on the timeline; the dropped one as a marker, or on a disabled track |
| B-roll beats / effects | markers with notes at the spoken word, or rendered clips from `Animations/` on V2 |
| captions | `.srt` on a subtitle track |

## Ideas to adopt in your pipeline

1. **Word timestamps + forced alignment.** Your `clip_sorter.py` saves sentence-level SRT only. Switch to `word_timestamps=True` and save a `<clip>.words.json` in `Transcription/`. Use alignment only for the final cut points.
2. **Readable checks at every stage.** Before handing a timeline to Vivi or Jesus, the agent produces a word diff (what was removed), a list of joins with gap times, and a frame grid of every cut, saved as a `Review/` report in the project.
3. **Decisions as JSON, not renders.** Keep `cuts.json` / `overrides.json` in the project folder. Re-exporting the timeline after a change takes seconds, and the editor or you can edit the JSON directly.
4. **"Ask first, then go".** One upfront message (deliverables, approved script?, brand), then no check-ins until there's something to show. That maps onto your Guion folder and Notion task.
5. **Local by default.** Footage never leaves the machine unless you opt in, which matters for client work.

## Risks

- It's built for **talking-head** content (single speaker, camera facing). Multicam, interviews or heavy B-roll edits need more work.
- Heavy setup: `uv`, Python 3.11-3.12, ffmpeg with specific filters, optional torch for alignment (~500 MB env, rebuilt on each plugin update), Node for HyperFrames.
- It renders MP4s itself; the timeline exporter doesn't exist yet and would be new code (likely 150-300 lines with `opentimelineio`).
- Resolve **free vs Studio**: importing `.otio`/FCPXML works in both. Automating Resolve itself (create project, import media, build timeline via Python) is a Studio feature for external scripts; in the free version scripts run from inside Resolve's console.

## Suggested prototype

On one real project (e.g. the Avatar art-book clips): run edit-video stages 1-5 locally, export the result as `.otio` + `.fcpxml` + `.srt` into a new `Timeline/` subfolder, import into Resolve, relink to `Clips/`, and check that cuts, split edits and subtitles land correctly.
