# Video workflow: folders, states and editor handoff

> Exported from the Claude Doc "Video workflow: folders, states and editor handoff" on 2026-11-29. The doc is the living version; this is a snapshot.

## Overview

A project's status is the folder it sits in. Moving the whole ProjectName folder is the only way a project changes state, so a glance at Drive shows who owns what and nothing needs a separate tracker.

- One video project = one folder, always moved whole, never split.
- You drop raw videos in the root folder; Claude files them into a project when you ask.
- Claude makes every move only when you send a command (see Commands below).

## Folder structure

The root folder holds four kinds of state folders plus loose uploads. Review and Done are new folders this doc proposes; the other two you already have.

```
Root (shared Drive folder)
├── (loose raw videos you upload)
├── InProgress (Not Editor Selected)/
│   └── ProjectName/
├── Proyecto_Ana_Editor/
│   └── ProjectName/
├── Proyecto_Luis_Editor/
├── Review/
│   └── ProjectName/
└── Done/
    └── ProjectName/
```

Every ProjectName folder is created with the same seven subfolders:

| Subfolder | What goes in it | Who fills it |
| --- | --- | --- |
| Clips | Raw footage for this video | You (Claude moves your uploads here) |
| B-Roll | Supporting footage | You or the editor |
| SFX | Sound effects | Editor |
| Music | Licensed tracks | You or the editor |
| Transcription | Whisper output, one set of files per clip | The Whisper script |
| Animations | Motion graphics, titles, overlays | Editor or animator |
| Guion | The script and notes for the video | You |

Project names use the pattern `YYYY-MM-DD_ShortName` (for example `2026-12-05_ReviewCamara`), so folders sort by date and a name never contains spaces.

## States and transitions

A project moves left to right as work progresses, and back only when you send it back.

```
Unassigned (InProgress) ──assign──▶ Assigned (Proyecto_Y_Editor) ──send to review──▶ In review (Review) ──mark done──▶ Done
        ▲                                   │  ▲                                  │
        └──────────── unassign ─────────────┘  └──────── back for changes ────────┘
```

| State | Folder | Who acts next |
| --- | --- | --- |
| Unassigned | InProgress (Not Editor Selected)/X | You: add clips, Guion, run transcription, pick an editor |
| Assigned | Proyecto\_Y\_Editor/X | Editor: edits and drops the export in X |
| In review | Review/X | You: approve, or send it back with notes |
| Done | Done/X | Nobody; kept as the archive |

## Whisper transcription

The script reads every video in a project's Clips folder and writes its transcript into that project's Transcription folder, named after the clip. It runs on your computer against the Drive folder synced by Google Drive for desktop, because Whisper needs local files and a machine with enough power.

Output for a clip called `toma01.mp4`:

- `Transcription/toma01.srt` for subtitles in the editor's timeline
- `Transcription/toma01.txt` for reading and for writing the Guion
- `Transcription/toma01.json` with word timings, for tools that cut by text

The script, saved as `transcribe.sh` and run as `./transcribe.sh "<path to ProjectName>"`:

```bash
#!/usr/bin/env bash
# Transcribe every clip in ProjectName/Clips into ProjectName/Transcription
set -euo pipefail
PROJECT="$1"
mkdir -p "$PROJECT/Transcription"
for clip in "$PROJECT"/Clips/*.{mp4,mov,MP4,MOV,m4a,wav}; do
  [ -e "$clip" ] || continue
  name=$(basename "${clip%.*}")
  # Skip clips that already have a transcript
  [ -e "$PROJECT/Transcription/$name.srt" ] && continue
  whisper "$clip" --model medium --language es \
    --output_format all --output_dir "$PROJECT/Transcription"
done
```

On the Windows PC, save this as `transcribe.ps1` and run `powershell -ExecutionPolicy Bypass -File transcribe.ps1 "<path to ProjectName>"`:

```powershell
# Transcribe every clip in ProjectName\Clips into ProjectName\Transcription
param([Parameter(Mandatory)][string]$Project)
$out = Join-Path $Project 'Transcription'
New-Item -ItemType Directory -Force -Path $out | Out-Null
Get-ChildItem (Join-Path $Project 'Clips') -File |
  Where-Object { $_.Extension -match '^\.(mp4|mov|m4a|wav)$' } |
  ForEach-Object {
    if (-not (Test-Path (Join-Path $out ($_.BaseName + '.srt')))) {
      whisper $_.FullName --model medium --language es --output_format all --output_dir $out
    }
  }
```

Both scripts need Python, `openai-whisper` (`pip install openai-whisper`) and ffmpeg installed on that computer.

It skips clips that already have a transcript, so you can run it again after adding clips. Run it while the project is in InProgress, before you assign an editor, so the editor gets transcripts on day one. When you send "transcribe X", Claude can run this on your computer through a connected session, or give you the exact command to paste.

## Commands you can send

Send these in the project chat, in English or Spanish. Each one is your approval for exactly the moves it describes; Claude replies with what it moved and links to the folders.

| Command | What Claude does |
| --- | --- |
| `create project X` | Creates `InProgress (Not Editor Selected)/X` with the seven subfolders. Asks which loose videos in the root go to `X/Clips` and moves them. |
| `add videos to X` | Moves the loose videos you name (or all new ones) from the root into `X/Clips`, wherever X is now. |
| `match audio X` | Finds the interface recording that belongs to each clip in `X/Clips` (WAVs in `X/Clips/Interface`), syncs it and makes it the clip's main audio, then re-transcribes. Also works on the inbox before sorting. |
| `transcribe X` | Runs the Whisper script on `X/Clips`, or gives you the command to run. |
| `add editor Y` | Creates the folder `Proyecto_Y_Editor` in the root. |
| `move X to editor Y` | Moves the whole X folder into `Proyecto_Y_Editor`. Works from InProgress, from Review (for changes), or from another editor to reassign. |
| `send X to review` | Moves X from the editor's folder into Review. Sent by you when the editor tells you the cut is ready. |
| `mark X done` | Moves X from Review into Done. |
| `unassign X` | Moves X back to InProgress (Not Editor Selected). |
| `status` | Lists every project by state and editor, with the date each one last changed. |

If a name matches more than one project or no project, Claude asks which one before it moves anything.

## Tracking production tasks

Every project gets the same list of production tasks, and one tracker across all projects shows your single next action, so you never have to remember what is on hold. Folders say who has a project; the tracker says what it is missing.

Tasks in the order they usually happen (any can be marked Not needed, for example Voice over on a video with dialog):

1. Guion: write the script
2. Record clips: film what the Guion needs
3. Transcription: run Whisper on the clips
4. Voice over: record narration for clips with no dialog
5. B-Roll
6. Music and SFX
7. Animations
8. Edit (assigned editor)
9. Review
10. Publish

Each task is To do, Doing, Done or Not needed. A project's next action is its first task that is still To do. The tracker has one row per project, sorted by the priority you give it:

| Priority | Project | Guion | Clips | Voice over | Animations | Edit | Next action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-05\_ReviewCamara | Done | Done | To do | Not needed | To do | Record voice over |
| 2 | 2026-12-12\_Tutorial | To do | To do | Not needed | To do | To do | Write Guion |

(Example rows; the real tracker has a column for each of the ten tasks.)

Two rules keep you focused:

- Only one task is Doing at a time. If you start something else, Claude reminds you what is open and asks whether to pause it.
- "What's next" always answers with one task: the next action of the highest-priority project.

Claude also checks the folders so the tracker does not depend on your memory: an empty Guion folder means the script is missing, clips without a transcript mean Transcription is not done, and clips the clip sorter marks as having no dialog in the Descriptions folder mean the project needs a voice over.

Task commands:

| Command | What Claude does |
| --- | --- |
| `what's next` | Gives your one next task and the project it belongs to |
| `start X animations` | Marks that task Doing, after checking nothing else is Doing |
| `done X guion` | Marks that task Done and tells you the project's next action |
| `X needs voice over` / `X no voice over` | Sets Voice over to To do or Not needed |
| `priority X 1` | Moves X to the top of the list |
| `status` | Shows every project's state, editor and next action |

## Rules and open questions

- Editors only work inside their own `Proyecto_Y_Editor` folder and never move project folders themselves; they tell you when a cut is ready.
- Final exports go in the project folder root as `X_v1.mp4`, `X_v2.mp4`, so Review always shows the latest version.
- Create projects with `create project X` rather than by hand. Drive lets Claude move folders it created, but it can refuse to move folders made by hand, which you would then move yourself.

* [ ] Claude could not see the shared Drive folder yet (it returned not found). Check that the Google Drive connector is signed in with the account that owns it, then Claude will check the current structure.
* [ ] Confirm Review and Done as separate root folders, or keep finished projects inside each editor's folder.
* [ ] Confirm the Whisper model (`medium`) and language (`es`), or tell Claude which you use.
