# Productor de Contenido: video production skills

Agent skills and scripts for the "Proyectos para Editores" pipeline. Raw clips are sorted into projects, transcribed and described on your own computer, pushed to Google Drive, cut into editable DaVinci Resolve timelines with animated captions, handed to an editor by moving the whole project folder, and tracked in Notion.

Each skill is one folder: `SKILL.md` tells the agent when and how to use it, and the scripts it runs sit next to it.

```
skills/
├── producer-pipeline/   rules: Notion tracker, task statuses, file naming, Guion markers
├── clip-sorter/         inbox → projects → Drive → editor (clip_sorter.py)
├── clip-review/         fix transcripts and descriptions next to the video (review.py)
├── clip-cutter/         topic → Resolve/Premiere timeline, pauses removed (clip_cutter.py)
└── captions/            animated caption overlay on V2 (captions.py + caption_styles/ + fonts/)
docs/                    workflow (incl. tested editing flow), backlog, Drive snapshot, research notes
install.sh / install.ps1 copy the scripts into ~/clip-sorter on a computer
```

## Pipeline

```
record ─▶ ~/ClipInbox ─scan─▶ plan.json ─apply─▶ ~/ClipStaging/<Project>/ ─push─▶ Drive/InProgress ─assign─▶ Drive/Proyectos_<Editor>_editor
          (clip-sorter: faster-whisper + Qwen2.5-VL via Ollama)                        │
                                                          clip-review: fix transcript ◀┘
                                                          clip-cutter: <Project>/Timeline/<name>.fcpxml  ─▶ DaVinci Resolve
                                                          captions:    <name>.captions.mov on V2 (prompter / explosive)
```

| Skill | What it does |
|---|---|
| [producer-pipeline](skills/producer-pipeline/SKILL.md) | Agent rules: Notion "Video Projects" tracker, who owns each task and which statuses it can reach, signals read from the Guion and the folders, the `CODE_PROJECTNAME_PART_n` naming convention. |
| [clip-sorter](skills/clip-sorter/SKILL.md) | `init`, `scan`, `apply`, `push`, `index`, `assign`, `status`. Local transcription and vision description, grouping by topic, matching to existing Drive projects using only small text files, project template, size-verified push. macOS and Windows. [Setup](skills/clip-sorter/SETUP.md). |
| [clip-review](skills/clip-review/SKILL.md) | Local web page (double-click `Revisar clips.command` / `.bat`) with the transcript next to the video: seek, edit, split, merge, retime, save back into the project with originals kept. |
| [clip-cutter](skills/clip-cutter/SKILL.md) | Finds a topic in a long recording, cuts on sentence boundaries, removes pauses (where Whisper and ffmpeg agree), and exports `.fcpxml` (Resolve), FCP7 `.xml` (Premiere), `.srt`, markers and a report. |
| [captions](skills/captions/SKILL.md) | Renders animated captions as a transparent PNG-in-MOV clip on V2 (Resolve reads its alpha; it ignored ffmpeg ProRes alpha). Styles are one file each in `caption_styles/`: **prompter** (teleprompter scroll, bounce, bold/thin by idea, the default) and **explosive** (1-2 huge words with an elastic pop). Bundled font: Inter (OFL). |

## Install on a computer

```bash
git clone <this repo> && cd productor-contenido-tools
./install.sh                       # macOS: copies the scripts into ~/clip-sorter
# Windows: powershell -ExecutionPolicy Bypass -File install.ps1
```

Then follow [SETUP.md](skills/clip-sorter/SETUP.md) once per computer (venv, `pip install faster-whisper open_clip_torch pillow`, Ollama + `qwen2.5vl:7b`, ffmpeg, `clip_sorter.py init`). Re-run the installer after a `git pull`; it never touches `.venv` or `~/.clip_sorter.json`.

## Status (2026-11-30)

**Working**
- Clip sorter, local-first (inbox → staging → Drive), with cross-computer conflict handling.
- Review editor with double-click launchers for macOS and Windows.
- Clip cutter with Resolve FCPXML and Premiere XML export, tested on a real recording (`2026-11-30_IAenAnimacion`: a 1:19 cut in 17 clips with HOOK / BODY / CONCLUSION markers).
- Animated captions on V2, prompter and explosive styles, with a guide for writing new ones.
- Notion tracker rules and naming convention (producer-pipeline).

**Pending** (full spec for each item in [docs/backlog.md](docs/backlog.md))
- Section transitions on hold until the brand palette and frame-by-frame animations arrive.
- Punch-in zooms and behind-you captions ([PR #1](https://github.com/erifranck/productor-contenido-tools/pull/1)) not yet tested in Resolve.
- First full `scan` → `push` run on real recordings from the inbox.
- Open the exported FCPXML in a real DaVinci Resolve and confirm relinking (so far checked with OpenTimelineIO).
- Standalone `silence-cut` command; later `my-styles`, `chroma-transitions`, `text-behind`, `motion` (see the [clip-cutter README](skills/clip-cutter/README.md)).
- Migrate the older project that still uses `Clips / B-Roll / Audio` to the new template.
- Open questions in [docs/workflow.md](docs/workflow.md): separate Review/Done root folders, Whisper model and language defaults.

## Not in this repo

Per-computer config (`~/.clip_sorter.json`), the inbox and staging folders, and all media. See `.gitignore`.
