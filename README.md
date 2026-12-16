# Productor de Contenido: video production skills

Agent skills and scripts for the "Proyectos para Editores" pipeline. Raw clips are sorted into projects, transcribed and described on your own computer, pushed to Google Drive, cut into editable DaVinci Resolve timelines with animated captions, handed to an editor by moving the whole project folder, and tracked in Notion.

Each skill is one folder: `SKILL.md` tells the agent when and how to use it, and the scripts it runs sit next to it.

```
skills/
├── producer-pipeline/   rules: Notion tracker, task statuses, file naming, Guion markers
├── audio-match/         swap camera audio for the synced audio-interface take (audio_match.py)
├── clip-sorter/         inbox → projects → Drive → editor (clip_sorter.py)
├── clip-review/         fix transcripts and descriptions next to the video (review.py)
├── clip-cutter/         topic → Resolve/Premiere timeline, pauses removed (clip_cutter.py)
└── captions/            animated caption overlay on V2 (captions.py + caption_styles/ + fonts/)
docs/                    workflow (incl. tested editing flow), backlog, Drive snapshot, research notes
install.sh / install.ps1 copy the scripts into ~/clip-sorter on a computer
.claude-plugin/          plugin manifest + marketplace file (install with /plugin)
```

## Pipeline

```
record ─▶ ~/ClipInbox ─(audio-match)─scan─▶ plan.json ─apply─▶ ~/ClipStaging/<Project>/ ─push─▶ Drive/InProgress ─assign─▶ Drive/Proyectos_<Editor>_editor
          (clip-sorter: faster-whisper + Qwen2.5-VL via Ollama)                        │
                                                          clip-review: fix transcript ◀┘
                                                          clip-cutter: <Project>/Timeline/<name>.fcpxml  ─▶ DaVinci Resolve
                                                          captions:    <name>.captions.mov on V2 (prompter / bounce / explosive / dynamic)
```

| Skill | What it does |
|---|---|
| [producer-pipeline](skills/producer-pipeline/SKILL.md) | Agent rules: Notion "Video Projects" tracker, who owns each task and which statuses it can reach, signals read from the Guion and the folders, the `CODE_PROJECTNAME_PART_n` naming convention. |
| [audio-match](skills/audio-match/SKILL.md) | Finds which audio-interface recording belongs to each camera or PC clip by waveform cross-correlation, aligns it to the sample (with clock-drift correction), and rewrites the clip as a `.mov` with the interface audio on track 1 and the camera audio on track 2. Runs before `scan`/`index`, so transcripts and captions come from the good audio. |
| [clip-sorter](skills/clip-sorter/SKILL.md) | `init`, `scan`, `apply`, `push`, `index`, `assign`, `status`. Local transcription and vision description, grouping by topic, matching to existing Drive projects using only small text files, project template, size-verified push. macOS and Windows. [Setup](skills/clip-sorter/SETUP.md). |
| [clip-review](skills/clip-review/SKILL.md) | Local web page (double-click `Revisar clips.command` / `.bat`) with the transcript next to the video: seek, edit, split, merge, retime, save back into the project with originals kept. Also edits caption animation presets with a live preview (🎬 Animaciones). |
| [clip-cutter](skills/clip-cutter/SKILL.md) | Finds a topic in a long recording, cuts on sentence boundaries, removes pauses (where Whisper and ffmpeg agree), and exports `.fcpxml` (Resolve), FCP7 `.xml` (Premiere), `.srt`, markers and a report. |
| [captions](skills/captions/SKILL.md) | Renders animated captions as a transparent PNG-in-MOV clip on V2 (Resolve reads its alpha; it ignored ffmpeg ProRes alpha). Styles are one file each in `caption_styles/`: **prompter** (teleprompter scroll, bounce, bold/thin by idea, the default), **bounce** (words drop in and bounce like a ball), **explosive** (1-2 huge words with an elastic pop), **behind** and **dynamic** (picks a style per phrase from the voice's loudness and pitch and the key words). `"titles": true` also exports the captions as editable Text+ titles for Resolve. Saved looks are presets in `caption_presets/`, made in the review editor's **🎬 Animaciones** page. Bundled font: Inter (OFL). |

## Install in Claude Code (plugin)

The repo is its own plugin marketplace. In a Claude Code session:

```
/plugin marketplace add erifranck/productor-contenido-tools
/plugin install productor-contenido@erifranck-tools
```

(Same from a terminal: `claude plugin marketplace add erifranck/productor-contenido-tools` then `claude plugin install productor-contenido@erifranck-tools`.) The six skills then load in every session, named `productor-contenido:<skill>`. To get new commits run `claude plugin marketplace update erifranck-tools` then `claude plugin update productor-contenido@erifranck-tools`, or turn on auto-update for the marketplace under **Marketplaces** in `/plugin`.

The plugin carries the skills; the scripts still run from `~/clip-sorter` with its own venv. The first time, ask Claude to set up clip-sorter (it runs the plugin's `install.sh` / `install.ps1`), or use the manual steps below.

## Install on a computer (scripts)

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
- Animated captions on V2, prompter, bounce and explosive styles, with a guide for writing new ones; a dynamic mode that mixes them by the voice.
- Notion tracker rules and naming convention (producer-pipeline).
- Audio match (interface audio into camera clips), tested on synthetic takes built from real recordings: sync within 1 ms, 80 ppm drift corrected over 10 minutes.

**Pending** (full spec for each item in [docs/backlog.md](docs/backlog.md))
- Section transitions on hold until the brand palette and frame-by-frame animations arrive.
- Editable Text+ caption titles (`"titles": true`) not yet opened in a real Resolve.
- Punch-in zooms and behind-you captions ([PR #1](https://github.com/erifranck/productor-contenido-tools/pull/1)) not yet tested in Resolve.
- First full `scan` → `push` run on real recordings from the inbox.
- Audio match on a real camera clip + interface WAV, and check the two-track `.mov` in Resolve.
- Open the exported FCPXML in a real DaVinci Resolve and confirm relinking (so far checked with OpenTimelineIO).
- Standalone `silence-cut` command; later `my-styles`, `chroma-transitions`, `text-behind`, `motion` (see the [clip-cutter README](skills/clip-cutter/README.md)).
- Migrate the older project that still uses `Clips / B-Roll / Audio` to the new template.
- Open questions in [docs/workflow.md](docs/workflow.md): separate Review/Done root folders, Whisper model and language defaults.

## Not in this repo

Per-computer config (`~/.clip_sorter.json`), the inbox and staging folders, and all media. See `.gitignore`.
