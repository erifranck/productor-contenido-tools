#!/usr/bin/env python3
"""
captions.py - animated captions rendered as a transparent overlay clip for Resolve / Premiere.

Input:  <name>.words.json written by clip_cutter.py export (word timings on the cut's timeline)
Output: <name>.captions.mov  PNG-in-MOV with alpha (Resolve and Premiere read it), starts at 0. clip_cutter.py puts it on V2 of
        the .fcpxml / .premiere.xml; the plain .srt stays as a fallback.

How it works: no animation library. Pillow draws every frame, the easing curves below make the
motion, ffmpeg encodes the frames. Each look is a small module in caption_styles/ (one file per
style); this file is the shared engine: fonts, word sprites, easing, grouping, encoding.

Write a style: copy caption_styles/prompter.py, change DEFAULTS and draw(), pick it with
{"name": "<file name>"} in the plan's captions.style. See caption_styles/README.md.

Presets: a preset is a saved set of knobs for one style, a JSON file in caption_presets/
({"style": "prompter", "description": "...", "params": {...}}). Use it with {"preset": "<name>"} in the
plan's captions.style (any other key there still overrides the preset). The review editor
(clip-review, "Animaciones" button) lists, edits, previews and saves them.

Needs Pillow and ffmpeg. Fonts: a variable font with a wght axis, or two static files (thin + bold);
without either, the Inter files in fonts/ next to this script are used.
"""
import importlib, json, math, re, subprocess, sys, unicodedata
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
PRESETS_DIR = HERE / "caption_presets"
FONTS_DIR = HERE / "fonts"

BASE_STYLE = {
    "name": "prompter",
    "font_variable": None, "axes_bold": {"wght": 900}, "axes_thin": {"wght": 150},
    "font_bold": None, "font_thin": None,
    "size": 0.085,                 # font size, fraction of the frame's short side
    "y": 0.64,                     # vertical centre of the text, fraction of height
    "max_width": 0.86,
    "upper": False,
    "color": "#FFFFFF", "accent": "#FFD23F", "bold_color": "#FFFFFF",
    "shadow": {"blur": 6, "offset": [0, 4], "alpha": 0.75},
    "stroke": 0,
}

# Knobs the review editor shows, with a label and a range. A style adds its own in PARAMS.
# Pixel knobs (shadow blur/offset, stroke, shake) are pixels on a 1080-pixel short side and scale with the frame.
BASE_PARAMS = {
    "size": {"label": "Tamaño de letra", "min": 0.03, "max": 0.3, "step": 0.005, "group": "Texto"},
    "y": {"label": "Altura (0 arriba, 1 abajo)", "min": 0.05, "max": 0.95, "step": 0.01, "group": "Texto"},
    "max_width": {"label": "Ancho máximo", "min": 0.3, "max": 1.0, "step": 0.01, "group": "Texto"},
    "upper": {"label": "Todo en mayúsculas", "group": "Texto"},
    "color": {"label": "Color", "group": "Color"},
    "bold_color": {"label": "Color de palabras clave", "group": "Color"},
    "accent": {"label": "Color de la palabra hablada", "group": "Color"},
    "stroke": {"label": "Contorno (px)", "min": 0, "max": 12, "step": 1, "group": "Color"},
    "shadow.blur": {"label": "Sombra: difuminado (px)", "min": 0, "max": 30, "step": 1, "group": "Sombra"},
    "shadow.offset": {"label": "Sombra: desplazamiento x, y (px)", "group": "Sombra"},
    "shadow.alpha": {"label": "Sombra: opacidad", "min": 0, "max": 1, "step": 0.05, "group": "Sombra"},
}

STOP = set("""a al algo ante con contra de del desde el ella ellas ellos en entre era es esa ese eso esta
este esto fue ha hay la las le les lo los me mi muy ni no nos o para pero por que se si sin sobre son su
sus te tu un una uno unos y ya yo como cuando donde mas más porque tan tanto ser estar estoy estás está
the and of to in is it""".split())

class CaptionsError(ValueError):
    """A problem in the style or preset (bad name, missing font...). The CLI prints it and exits."""

# ---------------------------------------------------------------- easing (all take 0..1, clamp)
def clamp(x, a=0.0, b=1.0): return min(max(x, a), b)
def ease_out(x): x = clamp(x); return 1 - (1 - x) ** 3
def ease_in(x): x = clamp(x); return x ** 3
def ease_out_back(x, k=1.9):                       # overshoot then settle: the "bounce"
    x = clamp(x); return 1 + (k + 1) * (x - 1) ** 3 + k * (x - 1) ** 2
def ease_out_elastic(x, bounces=3.0):              # rubber-band wobble
    x = clamp(x)
    if x in (0.0, 1.0): return x
    return 2 ** (-10 * x) * math.sin((x * 10 - 0.75) * (2 * math.pi / bounces)) + 1
def shake(t, strength, freq=38.0, decay=0.18):     # decaying jitter, returns (dx, dy)
    if t < 0 or t > decay * 3: return 0.0, 0.0
    d = strength * math.exp(-t / decay)
    return d * math.sin(t * freq * 2 * math.pi), d * math.cos(t * freq * 1.7 * 2 * math.pi)

# ---------------------------------------------------------------- helpers
def norm(t):
    t = unicodedata.normalize("NFKD", t.lower())
    return re.sub(r"[^a-z0-9ñ]", "", "".join(c for c in t if not unicodedata.combining(c)))

def hex_rgba(h, a=1.0):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    if len(h) == 8: a *= int(h[6:8], 16) / 255
    return (r, g, b, int(255 * a))

def _axes_vals(font, st, kind):
    axes = st[f"axes_{kind}"]; vals = []
    for a in font.get_variation_axes():
        nm = a["name"].decode() if isinstance(a["name"], bytes) else a["name"]
        tag = {"Weight": "wght", "Width": "wdth", "Slant": "slnt", "Italic": "ital"}.get(nm, "")
        vals.append(axes.get(tag, a.get("default", a["minimum"])))
    return vals

def load_font(st, kind, px):
    if st.get("font_variable"):
        f = ImageFont.truetype(str(Path(st["font_variable"]).expanduser()), px)
        try: f.set_variation_by_axes(_axes_vals(f, st, kind))
        except Exception as e: print(f"warning: variation axes not set ({e})", file=sys.stderr)
        return f
    return ImageFont.truetype(str(Path(st[f"font_{kind}"]).expanduser()), px)

def pick_bold(words, bold_list):
    if bold_list is not None:
        keys = {norm(b) for b in bold_list}
        return [norm(w["text"]) in keys for w in words]
    flags = [False] * len(words)                   # heuristic: longest content word per 4 words
    for i in range(0, len(words), 4):
        cand = [(len(norm(words[j]["text"])), j) for j in range(i, min(i + 4, len(words)))
                if norm(words[j]["text"]) not in STOP and len(norm(words[j]["text"])) > 3]
        if cand: flags[max(cand)[1]] = True
    return flags

# ---------------------------------------------------------------- context given to every style
class Ctx:
    """Everything a style needs. Styles only call these methods; they never touch ffmpeg."""
    def __init__(self, words, bold_flags, width, height, fps, st):
        self.words, self.bold, self.W, self.H, self.fps, self.st = words, bold_flags, width, height, fps, st
        self.U = min(width, height)                # size unit: the short side, same for 9:16 and 16:9
        self.px = self.U / 1080                    # pixel knobs are for a 1080 short side; 1.0 at 1080p
        self.landscape = width > height
        self._fonts, self._sprites = {}, {}
        self.state = {}                            # styles can keep anything here

    # fonts and measuring
    def font(self, kind, size=None):
        px = int(self.U * (size or self.st["size"]))
        if (kind, px) not in self._fonts: self._fonts[(kind, px)] = load_font(self.st, kind, px)
        return self._fonts[(kind, px)]
    def kind(self, j): return "bold" if self.bold[j] else "thin"
    def text(self, j): return self.words[j]["text"]
    def measure(self, j, kind=None, size=None):
        return self.font(kind or self.kind(j), size).getlength(self.text(j))

    # grouping words into what appears together
    def groups(self, max_words=4, max_chars=22, pause=0.45, break_on_bold=False, merge_lonely=True):
        out, cur, W = [], [], self.words
        for i, w in enumerate(W):
            if break_on_bold and cur and (self.bold[i] or self.bold[cur[-1]]):
                out.append(cur); cur = []
            cur.append(i)
            text = " ".join(W[j]["text"] for j in cur)
            nxt = W[i + 1] if i + 1 < len(W) else None
            if (re.search(r"[.?!,;:]$", w["text"]) or len(cur) >= max_words or len(text) >= max_chars
                    or nxt is None or nxt["start"] - w["end"] > pause):
                out.append(cur); cur = []
        if cur: out.append(cur)
        if merge_lonely:
            merged = []
            for g in out:
                if merged and len(g) == 1 and len(merged[-1]) < max_words + 1 and len(W[g[0]]["text"]) <= 6 \
                        and not (break_on_bold and (self.bold[g[0]] or self.bold[merged[-1][-1]])):
                    merged[-1] = merged[-1] + g
                else: merged.append(g)
            out = merged
        return [{"idx": g, "start": W[g[0]]["start"], "end": W[g[-1]]["end"]} for g in out]

    def current(self, groups, t, lead=0.02):
        cur = None
        for i, g in enumerate(groups):
            if g["start"] - lead <= t: cur = i
            else: break
        return cur

    # drawing
    def sprite(self, j, color, kind=None, size=None):
        kind = kind or self.kind(j)
        key = (j, color, kind, size)
        if key not in self._sprites:
            self._sprites[key] = make_sprite(self.text(j), self.font(kind, size), hex_rgba(color), self.st, self.px)
        return self._sprites[key]

    def word(self, canvas, j, cx, cy, color, scale=1.0, alpha=1.0, rotate=0.0, kind=None, size=None, squash=0.0):
        """Draw word j centred on (cx, cy). squash > 0 flattens it (wider, shorter), < 0 stretches it tall."""
        if alpha <= 0.01 or scale <= 0.01: return
        img, pad, bbox = self.sprite(j, color, kind, size)
        scale_x, scale_y = scale * (1 + squash), scale * (1 - squash)
        if abs(scale_x - 1.0) > 0.01 or abs(scale_y - 1.0) > 0.01:
            img = img.resize((max(1, int(img.width * scale_x)), max(1, int(img.height * scale_y))), Image.BILINEAR)
        if abs(rotate) > 0.1:
            img = img.rotate(rotate, resample=Image.BICUBIC, expand=True)
        img = with_alpha(img, alpha)
        if img is None: return
        x, y = int(cx - img.width / 2), int(cy - img.height / 2)
        canvas.alpha_composite(img, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))

    def row(self, idx, size=None, space=0.28, max_width=None, kind=None):
        """Lay words out on one line: returns (centre-x offsets from the row centre, row scale)."""
        px = self.U * (size or self.st["size"])
        widths = [self.measure(j, kind=kind, size=size) for j in idx]
        gap = px * space
        total = sum(widths) + gap * (len(idx) - 1)
        scale = min(1.0, self.W * (max_width or self.st["max_width"]) / total) if total else 1.0
        xs, x = [], -total / 2
        for w in widths:
            xs.append((x + w / 2) * scale); x += w + gap
        return xs, scale

def make_sprite(text, font, fill, st, px=1.0):
    """px: frame scale (short side / 1080), so pixel knobs look the same at any size."""
    sh = st["shadow"]
    blur, off = sh["blur"] * px, [round(o * px) for o in sh["offset"]]
    stroke = int(round(st.get("stroke", 0) * px))
    pad = int(blur * 3) + max(abs(off[0]), abs(off[1])) + 4 + stroke
    bbox = font.getbbox(text)
    w, h = bbox[2] - bbox[0] + pad * 2, bbox[3] - bbox[1] + pad * 2
    base = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if sh["alpha"] > 0:
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).text((pad - bbox[0] + off[0], pad - bbox[1] + off[1]), text, font=font,
                               fill=int(255 * sh["alpha"]), stroke_width=stroke, stroke_fill=255)
        m = m.filter(ImageFilter.GaussianBlur(blur))
        shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0)); shadow.putalpha(m)
        base = Image.alpha_composite(base, shadow)
    ImageDraw.Draw(base).text((pad - bbox[0], pad - bbox[1]), text, font=font, fill=fill,
                              stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
    return base, pad, bbox

def with_alpha(img, a):
    if a >= 0.999: return img
    if a <= 0.001: return None
    r, g, b, al = img.split()
    return Image.merge("RGBA", (r, g, b, al.point(lambda v: int(v * a))))

# ---------------------------------------------------------------- engine
def load_style(name):
    if not re.fullmatch(r"[a-z0-9_]+", str(name)): raise CaptionsError(f"captions: bad style name {name!r}")
    try: return importlib.import_module(f"caption_styles.{name}")
    except ModuleNotFoundError: raise CaptionsError(f"captions: no style caption_styles/{name}.py")

def list_styles():
    d = Path(__file__).resolve().parent / "caption_styles"
    return sorted(p.stem for p in d.glob("*.py") if not p.stem.startswith("_"))

# ---------------------------------------------------------------- presets
def preset_name(name):
    """Preset names are file names: lowercase letters, digits, _ and -."""
    n = unicodedata.normalize("NFKD", str(name).strip().lower())
    n = re.sub(r"[^a-z0-9_-]+", "_", "".join(c for c in n if not unicodedata.combining(c))).strip("_-")
    if not n: raise CaptionsError("captions: empty preset name")
    return n[:60]

def list_presets():
    out = []
    for f in sorted(PRESETS_DIR.glob("*.json")) if PRESETS_DIR.is_dir() else []:
        try: p = json.loads(f.read_text(encoding="utf-8"))
        except ValueError: continue
        out.append({"name": f.stem, "style": p.get("style", "prompter"), "description": p.get("description", ""),
                    "params": p.get("params", {}), "updated": p.get("updated")})
    return out

def load_preset(name):
    f = PRESETS_DIR / f"{preset_name(name)}.json"
    if not f.exists(): raise CaptionsError(f"captions: no preset caption_presets/{f.name}")
    p = json.loads(f.read_text(encoding="utf-8"))
    return {"name": f.stem, "style": p.get("style", "prompter"), "description": p.get("description", ""), "params": p.get("params", {})}

def save_preset(name, style, params, description=""):
    import time
    name = preset_name(name)
    load_style(style)                              # refuses unknown styles
    PRESETS_DIR.mkdir(exist_ok=True)
    f = PRESETS_DIR / f"{name}.json"
    data = {"style": style, "description": description, "updated": time.strftime("%Y-%m-%d %H:%M"), "params": params}
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(f)
    return name

def resolve_style(style):
    """{"preset": "x", ...overrides} -> a plain style dict ({"name": <module>, ...knobs})."""
    style = dict(style or {})
    if not style.get("preset"): return style
    p = load_preset(style.pop("preset"))
    out = {"name": p["style"], **p["params"]}
    land = {**p["params"].get("landscape", {}), **style.pop("landscape", {})}
    out.update(style)
    if land: out["landscape"] = land
    return out

def style_info(name):
    """Defaults and editable knobs of one style, for the review editor."""
    mod = load_style(name)
    defaults = {**BASE_STYLE, **getattr(mod, "DEFAULTS", {}), "name": name}
    return {"name": name, "label": getattr(mod, "LABEL", ""), "doc": (mod.__doc__ or "").strip(), "defaults": defaults,
            "landscape": getattr(mod, "LANDSCAPE", {}), "params": {**BASE_PARAMS, **getattr(mod, "PARAMS", {})}}

def sample_words(text, wps=None):
    """Sample text for previews: words with made-up timings; *word* marks a key word. Returns (words, bold)."""
    words, bold, t = [], [], 0.25
    for tok in text.split():
        b = tok.startswith("*") or tok.endswith("*") or tok.rstrip(".,;:!?").endswith("*")
        w = tok.replace("*", "")
        if not w: continue
        d = 0.12 + 0.045 * len(w)
        words.append({"text": w, "start": round(t, 3), "end": round(t + d, 3)})
        if b: bold.append(w)
        t += d + (0.35 if re.search(r"[.?!]$", w) else 0.05)
    return words, bold

def style_settings(mod, style, width, height):
    """Knobs for one style module: base, its DEFAULTS, its LANDSCAPE on 16:9, then the plan's overrides."""
    st = {**BASE_STYLE, **getattr(mod, "DEFAULTS", {})}
    if width > height: st.update(getattr(mod, "LANDSCAPE", {}))
    st.update({k: v for k, v in style.items() if k != "landscape"})
    if width > height: st.update(style.get("landscape", {}))
    if not st.get("font_variable") and not (st.get("font_bold") and st.get("font_thin")):
        if (FONTS_DIR / "Inter-Black.otf").exists() and (FONTS_DIR / "Inter-Light.otf").exists():
            st["font_bold"] = st.get("font_bold") or str(FONTS_DIR / "Inter-Black.otf")
            st["font_thin"] = st.get("font_thin") or str(FONTS_DIR / "Inter-Light.otf")
        else: raise CaptionsError("captions: set font_variable, or font_bold + font_thin, in the style")
    return st

def build_ctx(mod, words, bold_flags, width, height, fps, style):
    """A ready Ctx for one style; `style` is the plan's raw overrides (kept on ctx.style for styles that nest others)."""
    st = style_settings(mod, style, width, height)
    if st["upper"]: words = [{**w, "text": w["text"].upper()} for w in words]
    ctx = Ctx(words, bold_flags, width, height, fps, st)
    ctx.style = style
    if hasattr(mod, "setup"): mod.setup(ctx)
    return ctx

def _prepare(words_json, width, height, fps, style, bold):
    style = resolve_style(style)
    mod = load_style(style.get("name", "prompter"))
    words = words_json if isinstance(words_json, list) else \
        json.loads(Path(words_json).read_text(encoding="utf-8"))["words"]
    return mod, build_ctx(mod, words, pick_bold(words, bold), width, height, fps, style)

def render(words_json, out, width, height, fps, duration, style=None, bold=None):
    mod, ctx = _prepare(words_json, width, height, fps, style, bold)
    n = int(math.ceil(duration * fps - 1e-6))  # never shorter than the timeline: Resolve fails reading past the end
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
           "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
           # PNG inside .mov: DaVinci Resolve reads its alpha; it ignored the alpha of ffmpeg's ProRes 4444
           "-c:v", "png", "-pix_fmt", "rgba", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    empty = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for fi in range(n):
        t = fi / fps
        canvas = empty.copy()
        mod.draw(ctx, canvas, t)
        proc.stdin.write(canvas.tobytes())
        if fi % int(fps * 10) == 0:
            print(f"  captions [{ctx.st['name']}] {t:5.1f}s / {duration:.1f}s", file=sys.stderr, flush=True)
    proc.stdin.close(); proc.wait()
    if proc.returncode: sys.exit("captions: ffmpeg failed")
    return out

def frames(words, width, height, fps, duration, style=None, bold=None):
    """Yield (t, RGBA frame) for a short preview; words is a list or a words.json path."""
    mod, ctx = _prepare(words, width, height, fps, style, bold)
    for fi in range(int(math.ceil(duration * fps))):
        c = Image.new("RGBA", (width, height), (0, 0, 0, 0)); mod.draw(ctx, c, fi / fps)
        yield fi / fps, c

def preview_webp(text, style, width=540, height=960, fps=15):
    """Animated WebP (transparent) of `text` in a style or preset: what the review editor shows."""
    import io
    words, bold = sample_words(text)
    if not words: raise CaptionsError("captions: no sample text")
    dur = words[-1]["end"] + 1.0
    imgs = [c for _, c in frames(words, width, height, fps, dur, style, bold or None)]
    buf = io.BytesIO()
    imgs[0].save(buf, "WEBP", save_all=True, append_images=imgs[1:], duration=int(1000 / fps), loop=0,
                 quality=75, method=0)
    return buf.getvalue()

def stills(words_json, out_png, width, height, times, style=None, bold=None):
    """A few frames side by side on grey, to check a style in seconds without rendering video."""
    mod, ctx = _prepare(words_json, width, height, 30, style, bold)
    sheet = Image.new("RGBA", (width * len(times), height), (40, 40, 48, 255))
    for i, t in enumerate(times):
        c = Image.new("RGBA", (width, height), (0, 0, 0, 0)); mod.draw(ctx, c, t)
        sheet.alpha_composite(c, (i * width, 0))
    sheet.convert("RGB").save(out_png)

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("words", nargs="?"); ap.add_argument("out", nargs="?")
    ap.add_argument("--size", default="1080x1920"); ap.add_argument("--fps", type=float, default=30)
    ap.add_argument("--duration", type=float)
    ap.add_argument("--style", help="style JSON file (\"name\" picks the module, \"preset\" a saved preset)")
    ap.add_argument("--preset", help="saved preset name from caption_presets/ (plain --style keys override it)")
    ap.add_argument("--bold", help="JSON list of words to set bold")
    ap.add_argument("--stills", help="comma-separated times: write a PNG contact sheet instead of a video")
    ap.add_argument("--list", action="store_true", help="list available styles")
    a = ap.parse_args()
    if a.list:
        print("styles:\n  " + "\n  ".join(list_styles()))
        ps = list_presets()
        print("presets:" + "".join(f"\n  {p['name']}  ({p['style']}) {p['description']}" for p in ps) if ps else "presets: (none)")
        sys.exit()
    try: w, h = map(int, a.size.split("x"))
    except ValueError: sys.exit("captions: --size is WIDTHxHEIGHT, e.g. 1080x1920")
    st = json.loads(Path(a.style).read_text()) if a.style else None
    if a.preset: st = {**(st or {}), "preset": a.preset}
    bl = json.loads(Path(a.bold).read_text()) if a.bold else None
    if not (a.words and a.out): ap.error("give <words.json> <out>")
    try:
        if a.stills: stills(a.words, a.out, w, h, [float(x) for x in a.stills.split(",")], st, bl)
        else: render(a.words, a.out, w, h, a.fps, a.duration, st, bl)
    except CaptionsError as e: sys.exit(str(e))
