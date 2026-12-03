"""
Explosive: 1-2 words at a time, big, centred, all caps. Each word bursts in from almost nothing to
oversized and snaps back (elastic), with a short shake and a small random tilt; a key (bold) word
gets its own beat, bigger and in `bold_color`. The group pops out fast when the next one arrives.
"""
import math, random
from PIL import Image
from captions import ease_in, ease_out_elastic, shake

LABEL = "1-2 palabras enormes en mayúsculas con pop elástico, temblor e inclinación"   # one line for the review editor

DEFAULTS = {
    "size": 0.16, "y": 0.6, "upper": True, "max_width": 0.9,
    "color": "#FFFFFF", "bold_color": "#FFD23F", "accent": "#FFFFFF",
    "bold_boost": 1.18,          # key word size multiplier
    "pop_from": 0.05, "pop_time": 0.42, "overshoot_bounces": 3.2, "all_bold": True,
    "shake_px": 10, "tilt_deg": 5, "word_gap": 0.5,
    "exit_time": 0.09, "hold_after": 0.5,
    "shadow": {"blur": 12, "offset": [0, 6], "alpha": 0.9}, "stroke": 3,
}

# What the review editor shows for this style (label, range); BASE_PARAMS in captions.py covers the shared knobs.
PARAMS = {
    "bold_boost": {"label": "Palabra clave: tamaño extra", "min": 1.0, "max": 2.0, "step": 0.02, "group": "Texto"},
    "all_bold": {"label": "Todas las palabras en negrita", "group": "Texto"},
    "word_gap": {"label": "Espacio entre palabras", "min": 0.1, "max": 1.2, "step": 0.05, "group": "Texto"},
    "pop_from": {"label": "Pop: tamaño inicial", "min": 0.0, "max": 1.0, "step": 0.05, "group": "Animación"},
    "pop_time": {"label": "Pop: duración (s)", "min": 0.1, "max": 1.2, "step": 0.01, "group": "Animación"},
    "overshoot_bounces": {"label": "Pop: rebotes (más = más elástico)", "min": 1.0, "max": 6.0, "step": 0.1, "group": "Animación"},
    "shake_px": {"label": "Temblor (px)", "min": 0, "max": 40, "step": 1, "group": "Animación"},
    "tilt_deg": {"label": "Inclinación máx. (grados)", "min": 0, "max": 20, "step": 0.5, "group": "Animación"},
    "exit_time": {"label": "Salida: duración (s)", "min": 0.02, "max": 0.5, "step": 0.01, "group": "Animación"},
    "hold_after": {"label": "Tiempo en pantalla tras la última palabra (s)", "min": 0.0, "max": 2.0, "step": 0.05, "group": "Animación"},
}

LANDSCAPE = {"size": 0.14, "y": 0.55, "max_width": 0.7}   # 16:9

def setup(ctx):
    st = ctx.st
    gs = ctx.groups(max_words=2, max_chars=14, pause=0.35, break_on_bold=True, merge_lonely=False)
    rnd = random.Random(7)
    for g in gs:
        size = st["size"] * (st["bold_boost"] if any(ctx.bold[j] for j in g["idx"]) else 1.0)
        g["size"] = size
        g["xs"], g["scale"] = row_bold(ctx, g["idx"], size) if st["all_bold"] else ctx.row(g["idx"], size=size, space=0.3)
        g["tilt"] = rnd.uniform(-st["tilt_deg"], st["tilt_deg"])
    ctx.state["groups"] = gs

def row_bold(ctx, idx, size):
    widths = [ctx.measure(j, kind="bold", size=size) for j in idx]
    gap = ctx.U * size * ctx.st["word_gap"]
    total = sum(widths) + gap * (len(idx) - 1)
    scale = min(1.0, ctx.W * ctx.st["max_width"] / total) if total else 1.0
    xs, x = [], -total / 2
    for w in widths:
        xs.append((x + w / 2) * scale); x += w + gap
    return xs, scale

def draw(ctx, canvas, t):
    st, gs = ctx.st, ctx.state["groups"]
    cur = ctx.current(gs, t, lead=0.04)
    if cur is None: return
    g = gs[cur]
    nxt = gs[cur + 1]["start"] if cur + 1 < len(gs) else None
    end = min(nxt, g["end"] + st["hold_after"]) if nxt else g["end"] + st["hold_after"]
    out = 1.0
    if t > end - st["exit_time"]:                     # quick pop out
        out = 1 - ease_in((t - (end - st["exit_time"])) / st["exit_time"])
        if out <= 0.01: return
    dx, dy = shake(t - g["start"], st["shake_px"] * ctx.px)
    cy = ctx.H * st["y"] + dy
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))   # draw the group, then tilt it as one piece
    for j, x in zip(g["idx"], g["xs"]):
        w = ctx.words[j]
        if t < w["start"] - 0.04: continue            # second word waits for its own beat
        p = (t - w["start"] + 0.04) / st["pop_time"]
        k = st["pop_from"] + (1 - st["pop_from"]) * ease_out_elastic(p, st["overshoot_bounces"])
        col = st["bold_color"] if ctx.bold[j] else st["color"]
        ctx.word(layer, j, ctx.W / 2 + x + dx, cy, col, scale=g["scale"] * k * (0.7 + 0.3 * out),
                 alpha=min(1.0, p * 4) * out, size=g["size"], kind="bold" if st["all_bold"] else None)
    p0 = (t - g["start"]) / st["pop_time"]
    angle = g["tilt"] * (0.4 + 0.6 * (1 - min(1.0, max(0.0, p0))))
    bb = layer.getbbox()
    if not bb: return
    # Tilt about the pivot (centre of the line), rotating only the text's box: much faster than the whole frame.
    px, py = ctx.W / 2, ctx.H * st["y"]
    piece = layer.crop(bb).rotate(angle, resample=Image.BICUBIC, expand=True)
    a = math.radians(angle)
    dx0, dy0 = (bb[0] + bb[2]) / 2 - px, (bb[1] + bb[3]) / 2 - py      # box centre, relative to the pivot
    cx = px + dx0 * math.cos(a) + dy0 * math.sin(a)                    # where it lands after the tilt
    cy2 = py - dx0 * math.sin(a) + dy0 * math.cos(a)
    x0, y0 = int(round(cx - piece.width / 2)), int(round(cy2 - piece.height / 2))
    canvas.alpha_composite(piece, (max(0, x0), max(0, y0)), (max(0, -x0), max(0, -y0)))
