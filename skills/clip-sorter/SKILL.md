---
name: clip-sorter
description: Sort raw recordings from the local ClipInbox into named video projects (Whisper transcript + local vision description), build the project folder template, push to Google Drive and assign projects to editors. Use when the user says "ordena los clips", "scan", "push", "assign X to <editor>" or asks for project status.
---

# Clip sorter

Script: `clip_sorter.py` in this folder (installed copy: `~/clip-sorter/clip_sorter.py`, run with `~/clip-sorter/.venv/bin/python`). Setup per computer: [SETUP.md](SETUP.md).

If `~/clip-sorter/` is missing or older than this plugin, copy the scripts there first: `bash "${CLAUDE_PLUGIN_ROOT}/install.sh"` on macOS, `powershell -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/install.ps1"` on Windows. It never touches `.venv` or `~/.clip_sorter.json`.

## Commands

| Command | What it does |
|---|---|
| `init --machine <macmini|macbook|windows> --recorded-on "<Mac 1|Mac 2|Windows PC>"` | One time per computer: writes `~/.clip_sorter.json`, finds the Drive folder, creates `~/ClipInbox` and `~/ClipStaging` |
| `scan` | Transcribes (faster-whisper) and describes (Qwen2.5-VL via Ollama) every clip in the inbox, groups them by topic, suggests matches with existing Drive projects, writes `ClipStaging/.work/plan.json` |
| `apply` | After every group has a project name, builds each project in staging with the template folders |
| `push [--keep-local]` | Copies staged projects to Drive, verifies each file by size, then deletes the local copy |
| `index "<Project>"` | Transcribes and describes clips already inside a Drive project |
| `assign "<Project>" <Editor>` | Moves the whole project from InProgress into `Proyectos_<Editor>_editor/` |
| `status` | Inbox, staging and every Drive project |

## Steps

0. If the user recorded audio on the audio interface, run the [audio-match](../audio-match/SKILL.md) skill first (interface WAVs in `ClipInbox/Interface/`), so Whisper hears the good audio.
1. Run `scan`. Read `plan.json` and show the user each group: clip names, a one-line summary from the transcript, and the suggested existing project if any.
2. Ask the user for one name per group in a single message (pattern `YYYY-MM-DD_ShortName`, no spaces). Never invent names.
3. Write the names into `plan.json`, run `apply`, then `push`.
4. Report what moved where. `assign` only when the user names the editor.

## Rules

- Nothing is overwritten: a clash gets the machine name appended (`C0001_windows.MP4`).
- Interface recordings matched by audio-match travel with their clips into `Clips/Interface/`; the match report goes to `Descriptions/`.
- Template folders: Clips, B-Roll, SFX, Music, Transcription, Descriptions, Animations, Guion, plus `project.json` (mirrors the Notion "Video Projects" row; see the producer-pipeline skill).
- Only the small text files are read from Drive, never videos.
