# Clip review: fix transcripts and descriptions next to the video

Two columns: on the left the Whisper transcript (or the vision description and shot list), on the right the video.
Click a line and the video jumps there; play the video and the current line lights up. Saving writes the
corrected files back into the project, so captions are built from the fixed `.srt`.

## Install
Nothing new. It uses plain Python (already installed for the clip sorter). Copy these into the same folder,
next to `clip_sorter.py`:

- `review.py`
- `review.html`
- `Revisar clips.command` (Mac) or `Revisar clips.bat` (Windows)

## Run
Double-click **Revisar clips.command** (Mac) or **Revisar clips.bat** (Windows) in the clip-sorter folder. It starts the
local server and opens the editor in your browser; keep that terminal window open while you work. Save with the
**💾 Guardar en archivos** button or Cmd/Ctrl+S: both write into the clip's files. Don't open `review.html` directly.
If the editor is already running, double-clicking again just reopens the page.

First time on a Mac, if it says the file can't be opened: right-click it > Open, once.

From a terminal instead:
| | macOS | Windows |
|---|---|---|
| All projects (staging + Drive, read from `~/.clip_sorter.json`) | `python3 ~/clip-sorter/review.py` | `py %USERPROFILE%\clip-sorter\review.py` |
| One project | `python3 ~/clip-sorter/review.py "<project folder>"` | `py %USERPROFILE%\clip-sorter\review.py "<project folder>"` |

The browser opens at http://127.0.0.1:8765. Only this computer can reach it. Stop it with Ctrl+C.

## Using it
- **Transcripción** tab: one row per subtitle. Click the time or the text to seek. Edit the text directly.
  - `[ inicio` / `fin ]`: set the start or end of the line to where the video is now (Alt+[ / Alt+]).
  - `✂ dividir`: put the video where the cut should be and the text cursor where the words split (Alt+S).
  - `⤓ unir`, `✕ borrar`, `▶ escuchar` (plays only that line, Alt+Enter). "Repetir segmento" loops it.
- **Descripción y planos** tab: edit the summary and each shot caption; `⌖ tiempo = vídeo` moves a shot to the current frame.
- Esc plays and pauses even while typing. Alt+↑/↓ moves between lines. Ctrl/Cmd+S saves. Speed 0.5x helps with fast speech.
- Tick **Transcripción revisada** / **Descripción revisada** when a clip is done. The project menu shows how many clips are fully reviewed.

## Caption animations (🎬 Animaciones)
The button at the top right opens the editor for the animated captions' look (the same engine `captions.py` uses for the overlay on V2):
- **Presets guardados** and **Estilos base**: click one to load it. A preset is a style plus the knobs you changed.
- Every knob with a slider, colour picker or field, grouped (Texto, Color, Sombra, Animación, Fuente). Changed knobs are orange; ↺ puts back the style's value.
- The preview on the right plays the animation with your sample text (`*palabra*` marks a key word, or **Usar la frase del clip** takes what is said in the open clip). Switch **Vertical 9:16 / Horizontal 16:9** and **Fondo gris / Fotograma del clip** (the frame where the video is paused).
  In 16:9, size, position and words-per-line changes are kept for horizontal only (marked "solo 16:9"); colours and timing change for both.
- **💾 Guardar preset** (or Ctrl/Cmd+S) writes `caption_presets/<nombre>.json` next to `captions.py`; saving with an existing name asks before replacing. **Borrar** moves it to `caption_presets/.deleted/`.
- Use it in a cut's plan: `"captions": {"style": {"preset": "<nombre>"}, "bold": [...]}`.

It needs Pillow, so open the editor with the launchers (they use the clip sorter's `.venv`).

## What it writes
| File | Change |
|---|---|
| `Transcription/<clip>.srt` | Your text; timings untouched unless you move them (millisecond precision) |
| `Transcription/<clip>.txt` | Rebuilt from the SRT |
| `Descriptions/<clip>.vision.json` | Summary and shots; the embedding used for matching is kept |
| `Descriptions/<clip>.description.md` | Rebuilt in the same layout, with the corrected transcript under "Audio" |
| `.originals/` (hidden, in each folder) | Untouched Whisper/vision copy, made on the first save only |
| `<project>/.review.json` | Which clips are reviewed, and when |

## Drive and video formats
- Clips that are online-only in Drive for desktop download when you open them, so the first play can take a moment.
- Sony/Panasonic `.MP4`/`.MOV` in H.264 play directly. If the browser can't play a file (HEVC on Windows, 10-bit 4:2:2, `.MTS`, `.avi`),
  the page offers **Crear copia de vista previa**. That needs `ffmpeg` installed and makes a 720p copy in `~/.clip_review_cache`,
  never in Drive. Timings stay the same.
- Two computers editing the same clip at the same time: the last save wins. Review a project on one machine at a time.
