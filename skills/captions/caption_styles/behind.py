"""
Behind: big bold words at head height, meant to sit *behind* the speaker. clip_cutter.py puts the
speaker cutout (<name>.cutout.mov) on V3 over these captions on V2, so the head and shoulders cover
part of the letters, the "text behind me" look. 1-2 words at a time, all caps, a clean pop
(no shake or tilt, the occlusion is the effect). Key words get their own beat in `bold_color`.

Set "captions": {"behind": true} in the plan; `y` defaults to the speaker's forehead height,
found by the face detector, unless the plan's style sets it.
"""
from captions import ease_in, ease_out_back

DEFAULTS = {
    "size": 0.26, "y": 0.32, "upper": True, "max_width": 0.96,
    "color": "#FFFFFF", "bold_color": "#FFD23F", "accent": "#FFFFFF",
    "bold_boost": 1.12, "word_gap": 0.28,
    "pop_from": 0.6, "pop_time": 0.28, "rise": 0.04,      # rise: slide up by this fraction of the size
    "exit_time": 0.1, "hold_after": 0.45,
    "shadow": {"blur": 14, "offset": [0, 8], "alpha": 0.55}, "stroke": 0,
}

LANDSCAPE = {"size": 0.3, "max_width": 0.9}

def setup(ctx):
    st = ctx.st
    gs = ctx.groups(max_words=2, max_chars=12, pause=0.35, break_on_bold=True, merge_lonely=False)
    for g in gs:
        size = st["size"] * (st["bold_boost"] if any(ctx.bold[j] for j in g["idx"]) else 1.0)
        widths = [ctx.measure(j, kind="bold", size=size) for j in g["idx"]]
        gap = ctx.U * size * st["word_gap"]
        total = sum(widths) + gap * (len(widths) - 1)
        g["scale"] = min(1.0, ctx.W * st["max_width"] / total) if total else 1.0
        xs, x = [], -total / 2
        for w in widths: xs.append((x + w / 2) * g["scale"]); x += w + gap
        g["xs"], g["size"] = xs, size
    ctx.state["groups"] = gs

def draw(ctx, canvas, t):
    st, gs = ctx.st, ctx.state["groups"]
    cur = ctx.current(gs, t, lead=0.04)
    if cur is None: return
    g = gs[cur]
    nxt = gs[cur + 1]["start"] if cur + 1 < len(gs) else None
    end = min(nxt, g["end"] + st["hold_after"]) if nxt else g["end"] + st["hold_after"]
    out = 1.0
    if t > end - st["exit_time"]:
        out = 1 - ease_in((t - (end - st["exit_time"])) / st["exit_time"])
        if out <= 0.01: return
    for j, x in zip(g["idx"], g["xs"]):
        w = ctx.words[j]
        if t < w["start"] - 0.04: continue
        p = (t - w["start"] + 0.04) / st["pop_time"]
        k = st["pop_from"] + (1 - st["pop_from"]) * ease_out_back(p, 1.6)
        rise = (1 - min(1.0, max(0.0, p))) * ctx.U * g["size"] * st["rise"] * 4
        col = st["bold_color"] if ctx.bold[j] else st["color"]
        ctx.word(canvas, j, ctx.W / 2 + x, ctx.H * st["y"] + rise, col, scale=g["scale"] * k,
                 alpha=min(1.0, p * 3) * out, size=g["size"], kind="bold")
