# Review: efectos-converzzo and tipografia-converzzo

Reviewed 2026-11-29, read-only (cloned from GitHub, nothing changed or pushed).

## What they are

Both repos are **Claude plugins** (Claude Code / Cowork marketplace format) by Converzzo (`@converzzo`). Each one ships a set of slash-command skills plus a local rendering "motor" built on **Remotion 4 (React) + ffmpeg + Python** (faster-whisper, OpenCV, MediaPipe, ONNX).

Flow for every command: Claude runs `preparar.sh`, which copies the engine to `~/.claude/<plugin>/` and installs it once (npm + Python venv, 1 to 3 min). Then it transcribes the video with Whisper (word timestamps), proposes a plan table (second · effect · detail), renders still previews, and finally runs `node render.mjs <video> <plan.json> <out.mp4>`. Output keeps the source format (9:16, 16:9, 1:1 or 4:5), audio normalized to -14 LUFS.

| | efectos-converzzo | tipografia-converzzo |
|---|---|---|
| Version | 1.9.0 (4 commits, Oct 27-29 2026) | 1.0.0 (1 commit, Oct 27 2026) |
| Commands | ~56: zooms, dolly-zoom, reframe, color looks, LUT from reference, background blur/replace, green screen, glitch/flash transitions, slow-mo/speed ramps, stabilize, beat zoom, parallax 3D, object tracking (SAM 2.1: pixelate, magnifier, follow labels), business graphics (price pop, CTA WhatsApp, tier list, mockups), silence cutting, voice cleanup, music ducking, SFX | 16 caption styles (karaoke, pop, impacto, neon, behind-you, emoji…), hooks, lower thirds, counters, quotes, chapters, countdown, polls, animated text, `.srt` export and subtitle translation, 44 bundled fonts |
| Heavy downloads | PyTorch + Transformers (~1 GB), SAM 2.1, Depth Anything V2, RVM (~107 MB) | none beyond Whisper models |
| Repo size | ~5 MB | ~12 MB (fonts) |

## The BowlbyOne.ttf you linked

It is the genuine Google Fonts file: *Bowlby One* v1.001 by Vernon Adams (2011), **SIL Open Font License 1.1**, `fsType 0` (no embedding restrictions). Free for commercial use, including burning it into client videos. Two small points:

- OFL requires the license to travel with the font. The repo has no `OFL.txt`; it relies on the license URL embedded in the font metadata plus `NOTICE.md`. Acceptable in practice, but adding the OFL text to `public/fonts/` would be cleaner.
- "Bowlby One" is a *Reserved Font Name*: a modified version can't keep that name. The bundled file is unmodified, so fine. (NOTICE says variable fonts were cut to static instances "keeping their original names"; for fonts with a Reserved Font Name that's technically not allowed, though most of those Google fonts don't have one.)

All other fonts are OFL or Apache 2.0; Twemoji is CC-BY 4.0 (needs attribution if you redistribute).

## Risks and issues worth knowing

1. **Remotion license (most important for you).** Remotion is free only for individuals and companies with up to 3 people; bigger companies need a paid company license. If your production company has more than 3 people rendering with it, check remotion.dev/license before using this commercially.
2. **GPL-3.0 model.** `/cambiar-fondo` and similar use Robust Video Matting (GPL-3.0), downloaded at install, not stored in the repo. Fine for using it; it matters only if you redistribute a modified version.
3. **Installer changes your machine on its own.** The skills tell Claude to install ffmpeg/Node/Python itself (brew/winget/apt) if missing, and the installer pulls ~1 GB of PyTorch and models from Hugging Face/GitHub without checksums. Not malicious, but unpinned (`faster-whisper>=1.0`, `transformers>=4.56`), so a future upstream release can break it.
4. **Duplicated engines.** Both plugins carry their own copy of the same motor (same npm package name, diverging `render.mjs`, `recorte.py`, etc.). Installing both means two venvs and two node_modules, and fixes in one don't reach the other.
5. **Code quality.** Readable, compact (~4,200 lines in efectos), sensible caching (`motor/.cache`, 4 GB / 14-day cap) and fallbacks when there's no GPU. But: no tests in CI, no typecheck run, history squashed (changelog lists 1.2-1.9 inside 4 commits), `.DS_Store` files committed. `execFileSync` uses `shell: true` on Windows, so odd characters in file names could misbehave there.
6. **Vertical-first.** Captions in tipografia render 1080×1920 only per its README; efectos supports all formats.

## How it fits your pipeline

- **Transcription overlap.** Your plan already generates Whisper transcriptions into each project's `Transcription/` folder. These plugins run their own faster-whisper pass (model `small` on CPU, `medium` with NVIDIA, override with `EFECTOS_WHISPER`) and output word-level JSON `[{text,start,end}]`. If your script writes the same word-level JSON, it could be fed in to skip re-transcribing; today the plugins cache by file hash only, so they'd transcribe again.
- **Where it slots in.** Best used at the editor stage (`Proyecto_<Editor>_Editor/<Project>/`): quick social cut-downs, captions, and business graphics. `/srt` + `/traducir-subtitulos` are useful even without the rest.
- **Folder mapping.** Outputs could land in an `Exports/` or `Renders/` subfolder of the project; SFX/music the plugin uses are its own (`motor/public/sfx`), separate from your `SFX/` and `Music/` folders, but `/musica` accepts your own track.
- **Who runs it.** Each editor would install the plugin in their own Claude app; renders run on their machine (GPU helps a lot for SAM/tracking).

## Verdict

Solid, practical tool for short-form social video, legally clean on fonts. Before adopting it at your company: confirm the Remotion license tier, and decide whether to standardize on one Whisper transcription (yours) to avoid doing it twice.
