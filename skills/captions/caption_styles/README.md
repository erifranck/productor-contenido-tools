# Caption styles

Each file here is one caption look. `captions.py` is the engine: it loads the words, fonts and colors, calls your style once per frame, and encodes the frames into a transparent ProRes clip. A style only decides **what to draw at time `t`**.

No animation library is involved: [Pillow](https://pillow.readthedocs.io/) draws, the easing functions in `captions.py` make the motion, and ffmpeg encodes.

| Style | Look |
|---|---|
| `prompter` | Teleprompter: lines scroll up, upcoming words dimmed, each word bounces in and lights up |
| `explosive` | 1-2 words at a time, huge, all caps; elastic pop, shake and tilt; key words get their own beat |
| `bounce` | 2-3 words per line; each drops in and bounces on the line like a ball, squashing when it lands |
| `dynamic` | Picks one of the others per phrase from the voice (loudness, pitch) and the words (key words, `!`, `?`) |
| `behind` | 1-2 huge words at head height, clean pop; with `"behind": true` the speaker cutout covers them |

## Write a new style

1. Copy `prompter.py` or `explosive.py` to `my_style.py` (lowercase, letters, digits, `_`).
2. Change `DEFAULTS` (its knobs, merged over the base style) and `draw()`. Add `PARAMS` (label and range for each new knob) and `LABEL` so the review editor's **🎬 Animaciones** page shows sliders for them; knobs without `PARAMS` still show, as plain fields.
3. Check it in seconds without rendering video:

   ```bash
   python3 captions.py <cut>.words.json /tmp/check.png --size 540x960 --stills 0.5,1,2,3 \
     --style my_style.json --bold bold.json
   ```

   `my_style.json` is `{"name": "my_style", "font_bold": "...", "font_thin": "..."}` plus any knob you want to override.
4. Use it in a cut: `"captions": {"style": {"name": "my_style", ...}, "bold": [...]}` in the plan, then `clip_cutter.py export <plan> --preview`.

`python3 captions.py --list` shows every style found.

## The contract

```python
LABEL = "Una línea para el editor"     # optional: shown in the review editor's style list
DEFAULTS = {"size": 0.12, "y": 0.6}   # optional: your knobs and their defaults
PARAMS = {"y": {"label": "Altura", "min": 0.05, "max": 0.95, "step": 0.01, "group": "Texto"}}  # optional: editor sliders
LANDSCAPE = {"y": 0.82}               # optional: overrides used on horizontal (16:9) videos

def setup(ctx):                        # optional: runs once, precompute here
    ctx.state["groups"] = ctx.groups(max_words=3)

def draw(ctx, canvas, t):              # required: draw the frame at t seconds onto canvas
    ...
```

`canvas` is a transparent RGBA Pillow image the size of the video. Draw nothing to show nothing.

### What `ctx` gives you

| | |
|---|---|
| `ctx.words[j]` | `{"text", "start", "end"}` in seconds on the cut's timeline; with the dynamic style also `loud` (dB) and `pitch` (Hz) |
| `ctx.bold[j]` | True if word j is a key word (the plan's `bold` list) |
| `ctx.st` | the merged style dict: your `DEFAULTS` + the plan's overrides |
| `ctx.W`, `ctx.H`, `ctx.fps`, `ctx.U`, `ctx.landscape` | frame size and rate; `U` is the short side (size unit), `landscape` is True for 16:9 |
| `ctx.px` | `U / 1080`: multiply pixel knobs by it so they look the same in small previews and 4K |
| `ctx.state` | a dict for anything you want to keep between frames |
| `ctx.groups(max_words, max_chars, pause, break_on_bold, merge_lonely)` | words grouped into what shows together: `[{"idx": [j...], "start", "end"}]` |
| `ctx.current(groups, t)` | index of the group on screen at t (or None) |
| `ctx.row(idx, size, space, max_width, kind)` | lay a group out on one line: x offsets from the centre and a fit-to-width scale |
| `ctx.word(canvas, j, cx, cy, color, scale, alpha, rotate, kind, size, squash)` | draw word j centred at (cx, cy); `kind` is `"bold"`/`"thin"` (default from `ctx.bold`), `size` overrides the font size, `squash` > 0 flattens it (< 0 stretches) |
| `ctx.style` | the plan's raw overrides, before merging (a style that nests others, like `dynamic`, passes them on with `build_ctx`) |
| `ctx.measure(j, kind, size)` | word width in px |

Easing helpers to import from `captions`: `ease_out`, `ease_in`, `ease_out_back` (overshoot), `ease_out_elastic` (wobble), `shake(t, px)` (decaying jitter), `clamp`.

### Rules of thumb

- Every motion is a function of `t` only (no frame counters), so any frame can be drawn on its own and `--stills` works.
- Words appear at `words[j]["start"]`, never before (a 30-50 ms lead is fine).
- Keep text inside about 90% of the width (`ctx.row` does it) and away from faces.
- Bold words carry the idea: make them bigger, heavier or coloured, not everything at once.
