---
name: producer-pipeline
description: Use when sorting, naming or tracking video production files for Productor de Contenido, or syncing project folders with the Notion Video Projects tracker.
---

# Producer pipeline rules (agent-facing)

Human-facing guides live in Notion (Producción > Plantillas, in Spanish). This skill holds the rules agents apply. The other skills in this repo do the work: `audio-match` (interface audio into camera clips, before transcription), `clip-sorter` (sort and move), `clip-review` (fix transcripts), `clip-cutter` (Resolve timeline), `captions` (animated captions).

## Tracker
- Notion page "Producción" > database "Video Projects" (data source collection://427af600-dd89-814a-9b73-000bba5ff4dd).
- One row per project. Folder state mirrors the Drive folder: Unassigned = `InProgress (Not Editor Selected)`, Assigned = `Proyecto_EditorName_Editor`, In review, Done.
- `project.json` in each project folder mirrors the row (written by clip_sorter.py).

## Task owners and statuses
- Statuses: Not needed, To do, Waiting on you, Doing, AI Edition finished, Done.
- AI-owned tasks end at **AI Edition finished**. Only the user's confirmation turns them into Done.
- Human-owned tasks: when their files appear, set **Waiting on you** and ask the user "Is X final?". Set Done only on a yes.
- Batch all questions into one message per run.
- Conflicts: the folder wins for files, Notion wins for the user's decisions (Not needed, Priority).

## Project types
Social tasks: Guion, Record clips, Voice over, Transcription (AI), B-Roll (AI finds, user approves), Music & SFX (AI), Animations, Edit (editor), Review, Publish.
Animated tasks: Guion, Scene breakdown (AI), Character design, then per scene Storyboard, Layout, Background, Animation; Voice over, Music & SFX (AI), Edit and composite, Review, Publish.

## Signals read from the Guion (.docx or .pdf in Guion/)
- Header `Type: Social|Animated` sets the project type.
- Social markers: [ON CAMERA] means Record clips, [VO] means Voice over (none means Not needed), [B-ROLL] means one B-roll shot each, [ANIM] means Animations, [MUSIC] and [SFX] mean Music & SFX. Section headings (HOOK, P1, P2, CTA) are the PART in file names.
- Clips but no Guion: ask "No script for this one?" and on yes set Guion to Not needed.
- Animated: scene headings `INT./EXT. LOCATION - TIME #SC_n#`. A new location creates a BG task, and a repeated one reuses it. A CHARACTER NAME in a scene creates AN for that scene, plus CH on first appearance. A scene with no characters gets ST, LY and BG with no AN. Dialogue or (V.O.) creates a VO task per character and scene.

## Folder signals
- Videos in Clips/: Record clips is Waiting on you.
- Audio in Voice over/: Voice over is Waiting on you.
- Whisper output in Transcription/: Transcription is AI Edition finished.
- Folder moved into Proyecto_EditorName_Editor: Assigned, and Edit is Doing.
- EXP_* file in the project folder: In review, Edit is Done, and Review is To do.

## File naming
Pattern: `CODE_PROJECTNAME_PART_n[_vN].ext`. PROJECTNAME is in capitals with no spaces or accents and matches the folder name. Numbers have no leading zeros (SC_1). The highest version counts as current.

| Code | Meaning | Subfolder |
| --- | --- | --- |
| GUION | Script | Guion/ |
| CL | On-camera clip (social) | Clips/ |
| VO | Voice over | Voice over/ |
| BR | B-roll (social) | B-Roll/ |
| AN | Animation / animated scene | Animations/ or Animation/ |
| CH | Character design (animated, PART = character) | Characters/ |
| ST | Storyboard (PART = SC_n) | Storyboard/ |
| LY | Layout (PART = SC_n) | Layouts/ |
| BG | Background (PART = location) | Backgrounds/ |
| MUS | Music | Music/ |
| SFX | Sound effect | SFX/ |
| TR | Whisper transcription | Transcription/ |
| EXP | Final export | project root |

Examples: LY_PERFILANONIMO_SC_1.psd, CL_PERFILANONIMO_HOOK_1.mp4.

## Files without the convention
- Never rename or move them without the user's answer. Leave them where they landed.
- Video or audio with speech: transcribe with Whisper, match the text to a Guion section, and suggest a name, such as "IMG_4031.mov says '3 errores que...', which matches the HOOK. Rename it to CL_PERFILANONIMO_HOOK_1.mp4?"
- No speech: suggest a code from the folder it landed in and the next free number, and ask for the section or scene.
- Images, PSDs and other files: ask for the project, code and scene, and suggest the most likely one (for example, the next scene with no storyboard).
- After the user answers: rename, file it, and update the matching task.
