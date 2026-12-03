"""
Prompter: lines scroll up like a teleprompter. The new line springs in from below, the previous one
slides up and fades, upcoming words wait dimmed, each word pops with a bounce when spoken and lights
up in `accent`; bold words stay in `bold_color`.
"""
from captions import ease_out, ease_out_back

LABEL = "Teleprompter: las líneas suben, las palabras que vienen esperan atenuadas y la hablada rebota"   # one line for the review editor

DEFAULTS = {
    "size": 0.105, "y": 0.62, "line_gap": 1.15,
    "upcoming_alpha": 0.45, "previous_alpha": 0.38, "previous_scale": 0.82,
    "pop_from": 0.55, "pop_time": 0.28, "scroll_time": 0.38,
    "max_words": 4, "max_chars": 22,
}

# What the review editor shows for this style (label, range); BASE_PARAMS in captions.py covers the shared knobs.
PARAMS = {
    "line_gap": {"label": "Espacio entre líneas", "min": 0.8, "max": 2.0, "step": 0.05, "group": "Texto"},
    "max_words": {"label": "Palabras por línea (máx.)", "min": 1, "max": 10, "step": 1, "group": "Texto"},
    "max_chars": {"label": "Letras por línea (máx.)", "min": 8, "max": 60, "step": 1, "group": "Texto"},
    "upcoming_alpha": {"label": "Opacidad de las palabras que vienen", "min": 0, "max": 1, "step": 0.05, "group": "Animación"},
    "previous_alpha": {"label": "Opacidad de la línea anterior", "min": 0, "max": 1, "step": 0.05, "group": "Animación"},
    "previous_scale": {"label": "Tamaño de la línea anterior", "min": 0.4, "max": 1.0, "step": 0.02, "group": "Animación"},
    "pop_from": {"label": "Rebote: tamaño inicial", "min": 0.0, "max": 1.0, "step": 0.05, "group": "Animación"},
    "pop_time": {"label": "Rebote: duración (s)", "min": 0.05, "max": 1.0, "step": 0.01, "group": "Animación"},
    "scroll_time": {"label": "Subida de línea: duración (s)", "min": 0.05, "max": 1.5, "step": 0.01, "group": "Animación"},
}

LANDSCAPE = {"size": 0.075, "y": 0.83, "max_words": 6, "max_chars": 34, "max_width": 0.8}  # 16:9

def setup(ctx):
    ctx.state["lines"] = ctx.groups(ctx.st["max_words"], ctx.st["max_chars"])
    for L in ctx.state["lines"]:
        L["xs"], L["scale"] = ctx.row(L["idx"])

def draw_line(ctx, canvas, L, cy, alpha, lscale, t, current):
    st = ctx.st
    for j, x in zip(L["idx"], L["xs"]):
        w = ctx.words[j]
        spoken = t >= w["start"]
        active = w["start"] <= t < max(w["end"], w["start"] + 0.12) + 0.05
        k = 1.0
        if current and not spoken:
            a, col = st["upcoming_alpha"], st["color"]
        else:
            a = 1.0
            if current:
                k = st["pop_from"] + (1 - st["pop_from"]) * ease_out_back((t - w["start"]) / st["pop_time"], 2.4)
            col = st["accent"] if (active and current) else (st["bold_color"] if ctx.bold[j] else st["color"])
        s = L["scale"] * lscale
        ctx.word(canvas, j, ctx.W / 2 + x * lscale, cy, col, scale=s * k, alpha=a * alpha)

def draw(ctx, canvas, t):
    st, lines = ctx.st, ctx.state["lines"]
    cur = ctx.current(lines, t)
    if cur is None: return
    L = lines[cur]
    if t > L["end"] + 1.2 and (cur + 1 >= len(lines) or lines[cur + 1]["start"] - t > 0.3): return
    base_y, line_h = ctx.H * st["y"], ctx.U * st["size"] * st["line_gap"]
    p = ease_out_back((t - L["start"]) / st["scroll_time"], 1.4)
    q = ease_out((t - L["start"]) / st["scroll_time"])
    if cur > 0 and L["start"] - lines[cur - 1]["end"] < 1.0:          # previous line scrolls up
        prev_alpha = 1 - (1 - st["previous_alpha"]) * q
        if t - L["start"] > 1.6: prev_alpha *= max(0.0, 1 - (t - L["start"] - 1.6) / 0.4)
        if prev_alpha > 0.01:
            draw_line(ctx, canvas, lines[cur - 1], base_y - line_h * p, prev_alpha,
                      1 - (1 - st["previous_scale"]) * q, t, False)
    fade = 1.0 if t <= L["end"] + 0.8 else max(0.0, 1 - (t - L["end"] - 0.8) / 0.4)
    draw_line(ctx, canvas, L, base_y + line_h * (1 - p), min(1.0, q * 1.6) * fade, 1.0, t, True)
