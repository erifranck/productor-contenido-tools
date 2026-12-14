---
name: captions
description: Add animated captions (teleprompter scroll, word bounce, color, bold/thin by idea) to a clip-cutter timeline as a transparent overlay clip on V2 in DaVinci Resolve / Premiere. Use when the user asks for subtítulos, captions, animated text, or a caption style.
---

# Animated captions

Captions are rendered by `captions.py` (this folder; installed copy in `~/clip-sorter/`) into `<Project>/Editable/<name>.captions.mov` (PNG-in-MOV with alpha, 30 fps when the cut is 60 fps; ProRes 4444 from ffmpeg showed a black background in Resolve, PNG and QuickTime Animation work) and placed on V2 of `<name>.fcpxml` and `<name>.premiere.xml` by `clip_cutter.py export`. The plain `<name>.srt` stays as a fallback the editor can style in Resolve.

## Steps

1. Start from an exported cut (`<Project>/Timeline/<name>.plan.json` and `<name>.words.json`). Fix the transcript first (the clip-cutter skill, step 2b): captions show the words exactly.
2. Choose the **bold words by idea**: in each line, the word that carries the meaning (the noun, the claim, the punchline) is bold; connectors and fillers stay thin. Usually 1 per line, never the whole line. Write them in the plan's `captions.bold` list (matched by word, accents ignored). Bold words stay in `bold_color` after they're spoken; the word being spoken bounces in `accent`.
3. Add to the plan:

```json
"captions": {
  "style": {
    "name": "prompter",
    "font_bold": "~/clip-sorter/fonts/Inter-Black.otf",
    "font_thin": "~/clip-sorter/fonts/Inter-Light.otf",
    "size": 0.105, "y": 0.62,
    "color": "#FFFFFF", "bold_color": "#FFD23F", "accent": "#5CE1E6",
    "upcoming_alpha": 0.45,
    "shadow": {"blur": 10, "offset": [0, 5], "alpha": 0.95}
  },
  "bold": ["IA", "prompt", "ritmo", "peso"]
}
```

   With a variable font, set `font_variable` and `axes_bold` / `axes_thin` (for example `{"wght": 900}` / `{"wght": 200}`) instead of the two files. Expand `~` to the full path. `y` is the height of the current line (0 = top): keep it off the face and off on-screen UI.

4. `python3 clip_cutter.py export <plan> --preview`, then look at frames of the preview (grab 4-6 frames with ffmpeg) before reporting: text readable on the background, nothing cut at the frame edges, bold words make sense.
5. Report: where the `.mov` is, that it is on V2 (disable or delete that track to fall back to the `.srt`), and which words are bold.

## Presets

A preset is a saved look: one style plus the knobs that differ from its defaults, a JSON file in `caption_presets/` (installed: `~/clip-sorter/caption_presets/`). Use one with `"style": {"preset": "prompter_amarillo"}`; any other key next to `preset` overrides it for that cut. `python3 captions.py --list` shows styles and presets, `--preset <name>` uses one from the command line.

The user makes presets in the review editor (clip-review): **🎬 Animaciones** lists the presets and base styles, edits every knob with a live animated preview (9:16 or 16:9, grey or a frame of the open clip, their own sample text with `*key*` words) and saves. When the user names a preset, or says "como la última vez", use it instead of writing the knobs by hand; when they describe a look, check `--list` for a preset that fits first.

```json
{"style": "prompter", "description": "...", "params": {"bold_color": "#FFD23F", "landscape": {"y": 0.85}}}
```

`params.landscape` holds knobs only for 16:9 (the editor puts size, position and words-per-line changes made in horizontal there).

## Styles

Pick with `style.name`; `python3 captions.py --list` shows what exists. Each style is a file in `caption_styles/` (see its README to add one).
- `prompter`: teleprompter scroll, upcoming words dimmed, bounce + accent on the spoken word. Talking, explaining.
- `explosive`: 1-2 huge words, all caps, elastic pop, shake and tilt; key words get their own beat in `bold_color`. Hooks, punchlines, fast edits.
- `behind`: huge words at head height that pass behind the speaker. Use `"behind": true` in the plan's captions (clip-cutter skill, step 5c): it also renders the speaker cutout on V3.

Before a full render, check a style with stills: `python3 captions.py <words.json> /tmp/s.png --size 540x960 --stills 0.5,1,2,3 --style s.json --bold b.json`.

## Horizontal (16:9)

Sizes are measured on the frame's short side, so a style looks the same in 9:16 and 16:9. On horizontal videos each style applies its `LANDSCAPE` settings (prompter: lower third, up to 6 words per line; explosive: centred, a bit smaller). Override them per video with `"landscape": {...}` inside the style.

Pixel knobs (`shadow.blur`, `shadow.offset`, `stroke`, explosive `shake_px`) are pixels on a 1080-pixel short side and scale with the frame, so small previews match the real render.

## Prompter knobs

`pop_from` / `pop_time` (bounce size and speed), `scroll_time` (teleprompter slide), `previous_alpha` / `previous_scale` (the line above), `upper` (all caps), `stroke` (outline in px), `max_width`.

## Fonts

Only use fonts the user can use commercially. Adobe Fonts (Acumin, etc.) cannot be copied out of Creative Cloud; use an installed OFL font (Inter is bundled in `fonts/`, installed to `~/clip-sorter/fonts/`) or a file the user provides.
