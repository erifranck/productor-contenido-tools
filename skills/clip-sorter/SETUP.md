# Clip sorter: setup on each computer

The flow is the same on every computer: record into a **local inbox**, sort locally, then **push** the finished project to Drive.

```
~/ClipInbox  ──scan──▶  plan.json (you name projects)  ──apply──▶  ~/ClipStaging/<Project>/  ──push──▶  Drive/Proyectos para Editores/...
```

Each project gets: Clips, B-Roll, SFX, Music, Transcription, Descriptions, Animations, Guion, plus `project.json` (name, folder_state Unassigned/Assigned, editor, recorded_on, clips, path). That file holds the same fields as the project's row in Notion.

## 1. Install (one time per computer)

| Step | macOS (both Macs) | Windows PC |
|---|---|---|
| Google Drive for desktop | installed and signed in | installed and signed in (usually `G:\My Drive`) |
| Python 3.9+ | already installed (`python3`) | install from python.org, tick "Add to PATH" |
| Folder | `mkdir ~/clip-sorter` | `mkdir %USERPROFILE%\clip-sorter` |
| Script | copy `clip_sorter.py` into it | same |
| Virtual env | `python3 -m venv ~/clip-sorter/.venv` | `py -m venv %USERPROFILE%\clip-sorter\.venv` |
| Packages | `~/clip-sorter/.venv/bin/pip install faster-whisper open_clip_torch pillow` | `%USERPROFILE%\clip-sorter\.venv\Scripts\pip install faster-whisper open_clip_torch pillow` |
| Ollama | `brew install ollama && brew services start ollama` | install from ollama.com (starts automatically) |
| Vision model | `ollama pull qwen2.5vl:7b` (6 GB, needs 16 GB RAM; use `qwen2.5vl:3b` on smaller machines) | same |
| Config | `.venv/bin/python clip_sorter.py init --machine macmini --recorded-on "Mac 1"` | `.venv\Scripts\python clip_sorter.py init --machine windows --recorded-on "Windows PC"` |

`init` finds the Drive folder by itself. If it can't, pass `--drive-root "<path to Proyectos para Editores>"`. It creates `~/ClipInbox` and `~/ClipStaging` and saves `~/.clip_sorter.json`. Use a different `--machine` name on each computer (`macmini`, `macbook`, `windows`) and its Notion "Recorded on" value: `"Mac 1"`, `"Mac 2"` or `"Windows PC"`.

## 2. Day to day

1. Save or copy your recordings into **ClipInbox**. Audio-interface recordings go into **ClipInbox/Interface** (or loose in ClipInbox); then run `audio_match.py` so each camera clip gets the interface audio before transcription.
2. `clip_sorter.py scan`: transcribes and describes the clips, groups them, and suggests matches with projects already in Drive. Only the small text files are read from Drive, never videos.
3. Name each group (Claude asks you, or you edit `ClipStaging/.work/plan.json`), then `clip_sorter.py apply`.
4. `clip_sorter.py push`: copies to Drive and checks each file's size. It deletes the local copy only after that check passes (`--keep-local` keeps it). Drive for desktop uploads in the background.
5. `clip_sorter.py assign "<Project>" Vivi`: moves the project to that editor's folder, and project.json switches to folder_state "Assigned".

`clip_sorter.py status` shows the inbox, what's staged, and every Drive project.

## Conflicts across computers
- Same project name on two computers: the clips are merged into the one Drive project.
- Same clip filename with different content: the second one gets the computer name added (`C0001_windows.MP4`), along with its transcript and description.
- An identical file that's already in Drive is skipped.
