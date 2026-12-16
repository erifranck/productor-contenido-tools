"""
Dynamic: mixes styles inside one video, phrase by phrase, from how each phrase is said and what it says.

Every phrase (a sentence or the words between pauses) gets a score:
  - voice: how much louder and higher-pitched than the speaker's usual it is. clip_cutter.py export
    measures each word's loudness ("loud", dB) and pitch ("pitch", Hz) into <name>.words.json when the
    style is dynamic. Without them (sample text, old words.json) only the words count.
  - words: a key (bold) word, "!" and "?", a short punchy phrase.
The score picks a mood, and the mood a style: calm -> prompter, lift -> bounce, peak -> explosive by
default. Change them in "moods", and tune each style with a block named after it:
  {"name": "dynamic", "moods": {"peak": "behind"}, "explosive": {"size": 0.18}}
Colors and fonts set at the top level apply to every style.
"""
import statistics, sys
from captions import build_ctx, load_style

LABEL = "Mezcla estilos por frase según la voz (volumen, tono) y las palabras clave"   # one line for the review editor

DEFAULTS = {
    "size": 0.105, "y": 0.62, "bold_color": "#FFD23F",   # also what the editable titles use
    "moods": {"calm": "prompter", "lift": "bounce", "peak": "explosive"},
    "lift_at": 0.55, "peak_at": 1.3,            # score thresholds
    "min_seconds": 1.0,                        # a shorter phrase keeps the previous mood (unless it peaks): fewer jumps
    "voice_weight": 1.0,                       # 0 = only the words decide
    "phrase_words": 8, "pause": 0.5,
}

PARAMS = {
    "moods": {"label": "Estilo para cada ánimo: calm, lift, peak", "group": "Mezcla"},
    "lift_at": {"label": "Umbral para rebote (lift)", "min": -1.0, "max": 3.0, "step": 0.05, "group": "Mezcla"},
    "peak_at": {"label": "Umbral para explosivo (peak)", "min": 0.0, "max": 4.0, "step": 0.05, "group": "Mezcla"},
    "voice_weight": {"label": "Peso de la voz (volumen y tono)", "min": 0.0, "max": 2.0, "step": 0.05, "group": "Mezcla"},
    "min_seconds": {"label": "Frase mínima para cambiar de estilo (s)", "min": 0.0, "max": 5.0, "step": 0.1, "group": "Mezcla"},
    "phrase_words": {"label": "Palabras por frase (máx.)", "min": 2, "max": 20, "step": 1, "group": "Mezcla"},
    "pause": {"label": "Pausa que corta frase (s)", "min": 0.1, "max": 1.5, "step": 0.05, "group": "Mezcla"},
}

SHARED = ("font_variable", "axes_bold", "axes_thin", "font_bold", "font_thin", "color", "bold_color", "accent", "upper")

def zscores(values):
    """How far each value is from the typical one, in spreads; None stays 0."""
    known = [v for v in values if v]
    if len(known) < 3: return [0.0] * len(values)
    mid, spread = statistics.median(known), statistics.pstdev(known) or 1.0
    return [(v - mid) / spread if v else 0.0 for v in values]

def score(ctx, phrase, loud, pitch):
    idx, st = phrase["idx"], ctx.st
    voice = sum(0.6 * loud[j] + 0.4 * pitch[j] for j in idx) / len(idx)
    peak_word = max(0.6 * loud[j] + 0.4 * pitch[j] for j in idx)
    last = ctx.words[idx[-1]]["text"]
    words = (0.4 * any(ctx.bold[j] for j in idx) + 0.8 * last.endswith("!") + 0.4 * last.endswith("?")
             + 0.3 * (len(idx) <= 3))
    return st["voice_weight"] * (0.7 * voice + 0.3 * peak_word) + words

def setup(ctx):
    st = ctx.st
    phrases = ctx.groups(st["phrase_words"], 999, st["pause"], merge_lonely=False)
    loud = zscores([w.get("loud") for w in ctx.words])
    pitch = zscores([w.get("pitch") for w in ctx.words])
    for n, phrase in enumerate(phrases):
        phrase["score"] = score(ctx, phrase, loud, pitch)
        phrase["mood"] = "peak" if phrase["score"] >= st["peak_at"] else "lift" if phrase["score"] >= st["lift_at"] else "calm"
        if n and phrase["mood"] != "peak" and phrase["end"] - phrase["start"] < st["min_seconds"]:
            phrase["mood"] = phrases[n - 1]["mood"]
    shared = {k: ctx.style[k] for k in SHARED if k in ctx.style}
    renderers = {}
    for mood in {p["mood"] for p in phrases}:
        name = st["moods"][mood]
        idx = [j for p in phrases if p["mood"] == mood for j in p["idx"]]
        mod = load_style(name)
        sub = build_ctx(mod, [ctx.words[j] for j in idx], [ctx.bold[j] for j in idx], ctx.W, ctx.H, ctx.fps,
                        {**shared, **ctx.style.get(name, {}), "name": name})
        renderers[mood] = (mod, sub)
    ctx.state.update(phrases=phrases, renderers=renderers)
    counts = {m: sum(p["mood"] == m for p in phrases) for m in ("calm", "lift", "peak")}
    print("  dynamic: " + ", ".join(f"{n} {m} ({st['moods'][m]})" for m, n in counts.items() if n), file=sys.stderr)

def moods(ctx):
    """[(start, end, mood, text)] per phrase: what the report and the editable titles show."""
    return [(p["start"], p["end"], p["mood"], " ".join(ctx.words[j]["text"] for j in p["idx"]))
            for p in ctx.state["phrases"]]

def draw(ctx, canvas, t):
    cur = ctx.current(ctx.state["phrases"], t, lead=0.05)
    if cur is None: return
    mod, sub = ctx.state["renderers"][ctx.state["phrases"][cur]["mood"]]
    mod.draw(sub, canvas, t)
