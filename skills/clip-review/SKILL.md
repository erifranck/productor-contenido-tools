---
name: clip-review
description: Open the local review editor to fix Whisper transcripts and vision descriptions next to the video before captions or cuts are built. Use when the user says "revisar clips", "corregir transcripción", or a transcript has mistakes.
---

# Clip review editor

Files: `review.py` + `review.html` in this folder, kept together (installed copy in `~/clip-sorter/`). Plain Python, no extra packages; `ffmpeg` only for preview copies of codecs the browser can't play.

## Start it

- Double-click **Revisar clips.command** (macOS) or **Revisar clips.bat** (Windows), or
- `python3 ~/clip-sorter/review.py` for every project in staging and Drive (paths from `~/.clip_sorter.json`), or `python3 ~/clip-sorter/review.py "<project folder>"` for one.

It serves http://127.0.0.1:8765 on this computer only. Ctrl+C stops it.

## What the agent does

1. Tell the user how to open it (above) and which project/clips need review.
2. The user edits; saving writes `Transcription/<clip>.srt` / `.txt` and `Descriptions/<clip>.vision.json` / `.description.md`. Untouched originals go to `.originals/` on first save; review progress is in `<project>/.review.json`.
3. Before building captions or cuts, check `.review.json` and say which clips are not marked reviewed yet.

**Caption animations:** the **🎬 Animaciones** button (top right) opens the preset editor: saved presets and base styles from `captions.py`, every knob with a live preview, save as a named preset in `caption_presets/`. Point the user there when they want to tweak or compare caption looks; then use the preset in the plan (`"style": {"preset": "<name>"}`, see the captions skill). It needs `captions.py` next to `review.py` and Pillow (the `.venv` the launchers use).

Details on keys and buttons: [README.md](README.md). One computer per project at a time: the last save wins.
