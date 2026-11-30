# Editor: agent edits that land in DaVinci Resolve

Every effect ends up as something you can still change inside Resolve (Premiere second): real cuts on the original clips, a subtitle track, markers, and rendered overlay clips with transparency on upper tracks. Nothing is baked into one MP4.

Each feature is its own skill command. The agent always proposes a plan, you approve it, then it exports into `<Project>/Timeline/`.

## Commands

| Skill | Status | What lands in Resolve |
|---|---|---|
| `clip-cutter` | **Built** (`clip_cutter.py`) | Topic found in the Whisper transcript, cut on sentence boundaries, pauses removed as separate cuts on V1/A1, markers, `.srt` re-timed to the cut |
| `silence-cut` | Built into `clip-cutter` (`tighten`); standalone command next | Same cuts on a whole clip, no topic selection |
| `captions` | **Built** (`captions.py`) | Animated caption overlay (ProRes 4444 with alpha) on V2: teleprompter scroll, word bounce, accent color, bold/thin by idea; `.srt` stays as fallback |
| `my-styles` | Later | Your own caption/motion presets (fonts, colors, animation curves) as one style file the caption and motion renderers read |
| `chroma-transitions` | Later | Your frame-by-frame chroma-key transitions keyed once (ffmpeg chromakey/despill -> ProRes 4444 alpha), placed on V3 at each cut |
| `text-behind` | Later | Text placed behind the speaker: person matte (MediaPipe/RVM) + text rendered as two overlay layers, or a Magic Mask note if you use Resolve Studio |
| `motion` | Later | Motion graphics from the Converzzo/Remotion references rendered as alpha overlays on V4, anchored to spoken words |

## Files `clip-cutter` writes

| File | Open with |
|---|---|
| `<name>.fcpxml` | Resolve: File > Import > Timeline |
| `<name>.premiere.xml` | Premiere: File > Import (FCP7 XML) |
| `<name>.srt` | Resolve: import to Media Pool, drag onto the timeline (subtitle track) |
| `<name>.words.json` | Input for `captions` |
| `<name>.md` | Report: length, clips, text kept, pauses removed |
| `<name>.plan.json` | The decision (sentence ranges). Edit and re-export in seconds |

## Usage

```bash
python3 clip_cutter.py transcribe "Proj/Clips/live.mp4"              # -> Proj/Transcription/live.words.json
python3 clip_cutter.py sentences Proj/Transcription/live.words.json --search "squash y stretch principio"
python3 clip_cutter.py sentences Proj/Transcription/live.words.json --from 400 --to 440
python3 clip_cutter.py export Proj/Timeline/2026-11-30_SquashStretch.plan.json
```

Pauses are cut only where Whisper's word gap and ffmpeg `silencedetect` agree, because Whisper alone sometimes invents gaps.

## Notes

- Media is referenced by absolute path. If the project moved (Drive on another computer), Resolve asks to relink: point it at the project's `Clips/` folder.
- Tested in a container with synthetic media: both XML files parse with OpenTimelineIO's FCPXML and FCP7 adapters with the right in/out points and markers. Not yet opened in a real Resolve.
