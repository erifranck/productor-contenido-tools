"""
Bounce: 2-3 words per line, each one drops in from above when spoken and bounces on the line like a
ball (a few damped hops), squashing flat when it lands and stretching tall while it falls. The spoken
word lights up in `accent`; key words stay in `bold_color`. The line drops out when the next arrives.
"""
import math
from captions import clamp, ease_in

LABEL = "2-3 palabras que caen y rebotan como una pelota, se aplastan al tocar la línea"   # one line for the review editor

DEFAULTS = {
    "size": 0.12, "y": 0.62, "upper": True, "max_words": 3, "max_chars": 18, "word_space": 0.3, "all_bold": True,
    "color": "#FFFFFF", "bold_color": "#FFD23F", "accent": "#5CE1E6",
    "drop": 0.15,            # starting height above the line, fraction of the frame height
    "bounce_time": 0.55,     # seconds until the word stops bouncing
    "hops": 2.5,             # bounces before it settles (more = bouncier)
    "squash": 0.28,          # how flat it gets on landing (0 = rigid)
    "exit_time": 0.14, "hold_after": 0.5,
    "shadow": {"blur": 10, "offset": [0, 6], "alpha": 0.9}, "stroke": 3,
}

PARAMS = {
    "max_words": {"label": "Palabras por línea (máx.)", "min": 1, "max": 6, "step": 1, "group": "Texto"},
    "max_chars": {"label": "Letras por línea (máx.)", "min": 6, "max": 40, "step": 1, "group": "Texto"},
    "word_space": {"label": "Espacio entre palabras", "min": 0.1, "max": 1.0, "step": 0.05, "group": "Texto"},
    "all_bold": {"label": "Todas las palabras en negrita", "group": "Texto"},
    "drop": {"label": "Altura de caída", "min": 0.0, "max": 0.8, "step": 0.01, "group": "Animación"},
    "bounce_time": {"label": "Rebote: duración (s)", "min": 0.15, "max": 1.5, "step": 0.01, "group": "Animación"},
    "hops": {"label": "Rebotes", "min": 0.5, "max": 6.0, "step": 0.1, "group": "Animación"},
    "squash": {"label": "Aplastado al caer", "min": 0.0, "max": 0.6, "step": 0.01, "group": "Animación"},
    "exit_time": {"label": "Salida: duración (s)", "min": 0.02, "max": 0.5, "step": 0.01, "group": "Animación"},
    "hold_after": {"label": "Tiempo en pantalla tras la última palabra (s)", "min": 0.0, "max": 2.0, "step": 0.05, "group": "Animación"},
}

LANDSCAPE = {"size": 0.1, "y": 0.8, "max_words": 4, "max_chars": 26}   # 16:9

def setup(ctx):
    st = ctx.st
    lines = ctx.groups(st["max_words"], st["max_chars"], pause=0.4)
    for line in lines:
        line["xs"], line["scale"] = ctx.row(line["idx"], space=st["word_space"], kind=weight(ctx))
    ctx.state["lines"] = lines

def weight(ctx):
    return "bold" if ctx.st["all_bold"] else None

def hop(progress, hops):
    """Height of a dropped ball, 1 at the start, touching 0 at each bounce, settled at progress 1."""
    progress = clamp(progress)
    return (1 - progress) ** 2 * abs(math.cos(progress * math.pi * hops))

def draw(ctx, canvas, t):
    st, lines = ctx.st, ctx.state["lines"]
    cur = ctx.current(lines, t, lead=0.04)
    if cur is None: return
    line = lines[cur]
    next_start = lines[cur + 1]["start"] if cur + 1 < len(lines) else math.inf
    end = min(next_start, line["end"] + st["hold_after"])
    leaving = ease_in((t - (end - st["exit_time"])) / st["exit_time"])
    if leaving >= 0.99: return
    base_y = ctx.H * st["y"] + leaving * ctx.H * 0.08
    for j, x in zip(line["idx"], line["xs"]):
        word = ctx.words[j]
        if t < word["start"] - 0.04: continue
        progress = (t - word["start"] + 0.04) / st["bounce_time"]
        height = hop(progress, st["hops"])
        contact = max(0.0, 1 - height / 0.12)       # 1 on the line, 0 once it is in the air
        squash = st["squash"] * (1 - clamp(progress)) * (contact - 0.6 * height)
        spoken = word["start"] <= t < max(word["end"], word["start"] + 0.15) + 0.05
        color = st["accent"] if spoken else (st["bold_color"] if ctx.bold[j] else st["color"])
        ctx.word(canvas, j, ctx.W / 2 + x, base_y - height * ctx.H * st["drop"]
                 + squash * ctx.U * st["size"] * 0.5, color, scale=line["scale"],
                 alpha=min(1.0, progress * 5) * (1 - leaving), squash=squash, kind=weight(ctx))
