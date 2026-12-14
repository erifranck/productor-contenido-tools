#!/usr/bin/env bash
# Copy every skill's scripts into ~/clip-sorter (the flat runtime folder the skills refer to).
# Keeps .venv and ~/.clip_sorter.json untouched. Usage: ./install.sh [target]
set -euo pipefail
SRC="$(cd "$(dirname "$0")/skills" && pwd)"
DST="${1:-$HOME/clip-sorter}"
mkdir -p "$DST"
cp "$SRC"/clip-sorter/clip_sorter.py "$SRC"/audio-match/audio_match.py "$DST"/
cp "$SRC"/clip-review/review.py "$SRC"/clip-review/review.html "$SRC"/clip-review/"Revisar clips.command" "$DST"/
cp "$SRC"/clip-cutter/clip_cutter.py "$SRC"/clip-cutter/vision.py "$SRC"/captions/captions.py "$DST"/
mkdir -p "$DST"/assets && cp "$SRC"/clip-cutter/assets/COMO_IMPORTAR.pdf "$DST"/assets/
mkdir -p "$DST"/caption_styles "$DST"/fonts
cp "$SRC"/captions/caption_styles/*.py "$SRC"/captions/caption_styles/README.md "$DST"/caption_styles/
cp "$SRC"/captions/fonts/* "$DST"/fonts/
mkdir -p "$DST"/caption_presets            # example presets: never overwrite ones saved in the editor
for f in "$SRC"/captions/caption_presets/*.json; do
  [ -e "$DST/caption_presets/$(basename "$f")" ] || cp "$f" "$DST"/caption_presets/
done
chmod +x "$DST/Revisar clips.command"
echo "Installed into $DST"
