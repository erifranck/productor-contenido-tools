---
name: audio-match
description: Replace a camera or PC clip's scratch audio with the matching audio-interface recording, synced by waveform. Use when the user says their good audio is on the interface / Zoom / external recorder, asks to "match audio", "sync audio", "usa el audio de la interfaz", or drops WAVs next to camera clips. Run it before clip-sorter scan or index.
---

# Audio match

Script: `audio_match.py` in this folder (installed copy: `~/clip-sorter/audio_match.py`, run with `~/clip-sorter/.venv/bin/python`). Needs ffmpeg and numpy (numpy is already in the clip-sorter venv through faster-whisper).

## What it does

1. For every video clip, compares its loudness contour with every interface recording (FFT cross-correlation, 10 ms steps) and picks the recording and offset that match. It accepts a match only when the peak clearly beats the next best (`--min-ratio`, default 2) and the recording covers at least 90% of the clip (`--min-coverage`).
2. Refines the offset to the sample with GCC-PHAT at up to five points along the clip, and fits the clock drift between the two devices (corrected when it adds up to more than 5 ms over the clip).
3. Rewrites the clip as `<name>.mov`: video stream copied untouched, **audio track 1 = interface audio** (aligned, 48 kHz 24-bit, stereo, default track), **audio track 2 = original camera / PC audio**. Whisper, clip-cutter, captions and Resolve all read track 1.
4. Keeps the original clip in `.audio-match/originals/`, moves transcripts made from the old audio to `.audio-match/stale/` so they are redone, and writes `<name>.audiomatch.json` (which file, offset, drift, confidence).

A clip that already carries interface audio is skipped, so it is safe to run again.

## Where the interface files go

| Mode | Command | Interface recordings |
|---|---|---|
| Inbox (default) | `audio_match.py` | `ClipInbox/Interface/`, or loose audio files in `ClipInbox` (a loose file that matches a video is moved into `Interface/`; one that matches nothing stays as a normal clip, e.g. a voice over) |
| Project | `audio_match.py "<Project folder>"` | `<Project>/Clips/Interface/` |
| Any folder | `audio_match.py "<folder>"` | `<folder>/Interface/` (or `--interface <dir>`) |

`clip_sorter.py apply` carries each matched interface file into the project's `Clips/Interface/` and the report into `Descriptions/`. One long interface take can feed many clips.

## Steps

1. Run `audio_match.py --dry-run` and show the user the table: clip, interface file, offset, ratio, and any clip left without a match (and why).
2. If the matches look right, run it without `--dry-run`. Then continue with `clip_sorter.py scan` (inbox) or `clip_sorter.py index "<Project>"` (project).
3. Report what was synced and where the originals are kept. Tell the user they can delete `.audio-match/originals/` once they have checked a clip in Resolve.

## Options and troubleshooting

- `--channel N`: use only input N of a multi-channel interface file (0 = input 1), for example when the mic is on input 1 and input 2 is a guitar or empty.
- "weak match": the camera audio is too different or the take is not there. Check the right WAV is in `Interface/`, or try `--channel`.
- "covers only X%": the interface started late or stopped early. `--min-coverage 0.5` accepts it; the uncovered part of track 1 is silent, so the camera track 2 is still there for that part.
- `--clip NAME` limits the run to some clips.

## In DaVinci Resolve

The clip shows two audio tracks: A1 is the interface, A2 the camera. Mute or unlink A2 on the timeline, or in Clip Attributes > Audio keep only the first track. Timelines exported by clip-cutter point at track 1; if Resolve still brings in A2, mute it. This has not been checked in a real Resolve yet.
