# Productor de Contenido: video production tools

Local-first tools for the "Proyectos para Editores" video pipeline: raw clips are sorted into projects, transcribed and described on your own computer, pushed to Google Drive, handed to an editor by moving the whole project folder, and tracked in Notion.

## Pipeline

```
record ─▶ ~/ClipInbox ─scan─▶ plan.json ─apply─▶ ~/ClipStaging/<Project>/ ─push─▶ Drive/InProgress ─assign─▶ Drive/Proyectos_<Editor>_editor
                         (Whisper + Qwen2.5-VL)       (template folders)                                 │
                                                                                            review editor ◀┘ (fix transcripts/descriptions)
```

| Piece | Where | What it does |
|---|---|---|
| Clip sorter | [`clip-sorter/`](clip-sorter/) | `init`, `scan`, `apply`, `push`, `index`, `assign`, `status`. Transcribes with local **faster-whisper**, describes frames with a local vision model (**Qwen2.5-VL via Ollama**, `qwen2.5vl:7b` or `:3b`), groups clips by topic, matches them to existing Drive projects using only the small text files, and builds each project from the template. Works on macOS and Windows. See [SETUP.md](clip-sorter/SETUP.md). |
| Drive project template | built by `apply` / `push` | `Clips, B-Roll, SFX, Music, Transcription, Descriptions, Animations, Guion` plus `project.json`. Projects live in `InProgress (Not Editor Selected)/` until assigned, then move whole into `Proyectos_<Editor>_editor/`. |
| Notion tracker | Notion "Video Projects" database | One row per project. `project.json` carries the same fields (name, folder_state Unassigned/Assigned, editor, recorded_on, clips, path); "In review" and "Done" are set in Notion. |
| Review editor | [`clip-review/`](clip-review/) | Local web page (`python3 review.py`, http://127.0.0.1:8765) with the transcript next to the video. Click a line to seek, edit, split, merge, retime; saves corrected `.srt`/`.txt`/descriptions back into the project and keeps the originals. |
| Workflow | [`docs/workflow.md`](docs/workflow.md) | Folder states, editor handoff, chat commands, production task list. |
| Research | [`docs/reviews/`](docs/reviews/) | Notes on `coleam00/skills` (edit-video) and the Converzzo effects/typography plugins. |
| Drive snapshot | [`docs/drive-map.md`](docs/drive-map.md) | Read-only map of the Drive folders on 2026-11-29. |

`clip-sorter/legacy/clip_sorter.v2-drive-direct.py` is the earlier version that worked directly inside the Drive sync folder. It is kept for reference; use `clip-sorter/clip_sorter.py`.

## Status (2026-11-29)

**Finished**
- Clip sorter, local-first version (inbox → staging → Drive, size-verified push, cross-computer conflict handling).
- Setup guide for the Mac mini, MacBook and Windows PC.
- Review editor for transcripts and descriptions, with ffmpeg preview copies for codecs the browser can't play.
- Workflow doc: folder states, commands, task tracking.
- Notion "Video Projects" fields mirrored in `project.json`.
- Research reviews of the edit-video skill and the Converzzo plugins.

**Pending**
- First real `scan` on actual recordings (nothing has been sorted end to end yet).
- DaVinci Resolve timeline exporter prototype (build a Resolve timeline from a project's clips and corrected transcripts).
- Migrate the existing project that still uses `Clips / B-Roll / Audio` to the new template.
- Open questions in the workflow doc: separate Review/Done root folders, Whisper model and language defaults.

## Config

Each computer keeps its own settings in `~/.clip_sorter.json`, created by `clip_sorter.py init`. That file holds local paths and is not part of this repo.
