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

## Editing a recording into a cut (tested 2026-11-30)

This is the flow actually used on 2026-11-30 with the Mac mini, on `~/ClipStaging/_Sin nombre/` (Segmento 1, 33 min, and Segmento 2, 13 min). It produced three cuts: `2026-11-30_IAenAnimacion_v3` (1:19), `2026-11-30_ComfyUI_CleanColor` (1:41) and `2026-11-30_Etica_ModelosAbiertos` (1:44). Agents should follow it step by step. Commands are in [clip-cutter/SKILL.md](../skills/clip-cutter/SKILL.md) and [captions/SKILL.md](../skills/captions/SKILL.md); pending improvements are in [backlog.md](backlog.md).

### Steps

1. **Drop the clip.** The person puts the recording in `<Project>/Clips/` (or the inbox, then the clip sorter files it). If they rename a clip that was already processed (here `Record_2026-11-25-20-10-30_000.mp4` became `Segmento 2.mp4`), rename every derived file to match instead of redoing work: transcript (`.srt`, `.txt`, `.words.json`), backups in `Transcription/.originals/`, descriptions, plans in `Timeline/`, and the media paths inside exported `.fcpxml` / `.premiere.xml`.

2. **Transcribe with Whisper on the person's computer.**
   ```
   cd ~/clip-sorter && .venv/bin/python clip_cutter.py transcribe ~/ClipStaging/"<Project>"/Clips/"<clip>.mp4" --model small --language es
   ```
   This writes `Transcription/<clip>.words.json` (word timings), `.srt` and `.txt` (33 min took 186 s). Whisper is faster-whisper in `~/clip-sorter/.venv`, not Ollama (Ollama only runs the vision model). A cloud session cannot download the model, so run it through a session on the device rather than asking the person to type it. If Whisper truly can't run, `from-srt` estimates word timings and the report must say so.

3. **Agent fix pass, shown before saving.** Read the whole transcript and list Whisper mistakes with a fix, split into two groups:
   - **Sure** (applied): e.g. "la ella" / "la ya" / "la hija" → "la IA", "50-70 TI" → "5070 Ti", "taída" → "tie down", product and proper names.
   - **Guess** (check): anything uncertain, with the timestamp and a note, e.g. "Pick, Pick, True, Free" (the person said "picture 1, picture 2, picture 3").

   Put the list where the person can comment line by line (a doc, or the `<clip>.fixes.md` file), and open the reviewer (`review.py`, http://127.0.0.1:8765) in their browser if they ask for it so they can check against the video. Save nothing until they approve. Then write the fixed `.srt`, `.txt` and `.words.json` (word timings unchanged) with the originals in `Transcription/.originals/` named `before-fixes-<date>`. Segmento 2 had 46 fixes, Segmento 1 had 87 (74 sure, 13 guesses).

4. **Topic-based cut plan.** From the person's topic and maximum length (e.g. "how the ComfyUI workflow for clean and color works, max 2 min"), find the passages with `clip_cutter.py sentences --search` and read them in context. Every social cut has **hook → body → conclusion or CTA**: the hook is the strongest single claim, the body steps carry the explanation, and a CTA is used only if the speaker says one (otherwise say so, so they can add a text card). Show each part with its timestamp, length and the exact quoted text, plus the estimated total.

5. **Approval before render.** Wait for an explicit OK on the plan. A question like "is the export running?" is not approval. The person may adjust it ("do I say something before X?", "add the part where I explain the argument").

6. **Export.** Write `Timeline/<name>.plan.json` and run `clip_cutter.py export ... --preview` with prompter captions. `Editable/` receives what the editor opens:
   - `<name>.fcpxml` (Resolve: File > Import > Timeline), `<name>.premiere.xml`
   - `<name>.captions.mov` (PNG-in-MOV with alpha, on V2)
   - `<name>.srt`, `<name>.preview.mp4`, `COMO_IMPORTAR.pdf` (static editor guide copied once)

   Markers sit at the hook, each body step and the conclusion. `Timeline/` keeps the plan, word timings and report.

7. **Review and iterate.** Send the preview and fix what the person points out, then re-export. Two kinds of change came up today:
   - **Missing context.** A line referred to something the cut had dropped ("El argumento se abriría…" with no argument before it). Add the earlier passage that sets it up (the "AI bro" argument at 5:51), add a marker, re-export.
   - **Silences.** "I want to avoid the silences": pause removal now also listens to the audio, because Whisper sometimes stretches a word over a pause (one "workflow" lasted 2.7 s). Any pause over **0.45 s** heard in the audio or seen between words is cut down to **0.2 s** (`"tighten": {"max_gap": 0.45, "keep": 0.2}`, now the default). Each removed pause is a real cut, so the editor can open it again in Resolve. This took the two Segmento 1 cuts from 1:57 to 1:44 and 1:41.

### Lessons learned

- **Never render before the person approves the plan.** On 2026-11-30 an export was started after the person only asked "export is running?"; it had to be stopped. Ask, wait, then render.
- **Plan in the order the person explains things.** For a "how it works" cut, follow the sequence of the explanation in the recording (my computer renders it → Minimax template → extra nodes → tie down as reference → …), not the order of the strongest quotes. A first plan that jumped around was rejected for not explaining smoothly.
- **Check that every reference has its setup.** If a kept line points to something ("that argument", "this node"), the passage that introduces it must be in the cut.
- **Keep the person's wording for fixes.** When they correct a guess, use their text exactly.
- **Run device work on the device.** Whisper, the reviewer and folder creation all belong on the person's computer; folders made through remote file tools show up hidden in Finder.
- **Resolve and alpha.** Captions must be PNG-in-MOV (or QuickTime Animation). Resolve showed ffmpeg's ProRes 4444 alpha as black.

## Rules and open questions

- Editors only work inside their own `Proyecto_Y_Editor` folder and never move project folders themselves; they tell you when a cut is ready.
- Final exports go in the project folder root as `X_v1.mp4`, `X_v2.mp4`, so Review always shows the latest version.
- Create projects with `create project X` rather than by hand. Drive lets Claude move folders it created, but it can refuse to move folders made by hand, which you would then move yourself.

* [x] Drive access works (the connector had been signed in with another account). The root is "Proyectos para Editores".
* [ ] Confirm Review and Done as separate root folders, or keep finished projects inside each editor's folder.
* [ ] Confirm the Whisper model and language. The 2026-11-30 test used `small` and `es` through `clip_cutter.py transcribe`; the scripts above still say `medium`.
