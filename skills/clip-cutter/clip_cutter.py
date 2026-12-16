#!/usr/bin/env python3
"""
clip_cutter.py - cut a topic out of a long recording into an editable timeline.

The agent (or you) reads the transcript, picks the sentences about a topic, and
this script turns that choice into a timeline DaVinci Resolve and Premiere can
open, with every cut still trimmable. Nothing is rendered or baked.

Commands
  transcribe VIDEO            Whisper with word timestamps -> <stem>.words.json
  sentences  WORDS            Numbered sentence list (--from/--to, --search "topic")
  from-srt   SRT VIDEO       Approximate word timings from an existing .srt (no Whisper needed)
  export     PLAN             Plan JSON -> Timeline/<name>.fcpxml, .xml, .srt, .md
  stills     PLAN             A few finished-looking frames (zooms, captions, cutout) to approve before export

Outputs of `export`, in <project>/Timeline/ (or --out):
  <name>.fcpxml        DaVinci Resolve: File > Import > Timeline
  <name>.premiere.xml  Premiere Pro: File > Import (FCP7 XML)
  <name>.srt           Captions on the cut's timeline (Resolve: import into Media Pool, drag to subtitle track)
  <name>.words.json    Word timings re-timed to the cut, for the captions step
  <name>.md            Report: text kept, joins, removed pauses, total length

With "zoom" in the plan, clips where the speaker talks to camera alternate wide / tight framing at
each cut (punch-in), aimed at the face, as a Zoom/Position on each clip that the editor can change.
With "captions": {"behind": true}, <name>.cutout.mov (the speaker over transparency) goes on V3 above
the captions on V2, so the words pass behind the speaker. Both use vision.py (needs mediapipe).

Only needs Python 3.9+ and ffprobe. `transcribe` also needs faster-whisper.
"""
import argparse, json, math, re, subprocess, sys, unicodedata
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

def log(*a): print(*a, file=sys.stderr, flush=True)

# ---------------------------------------------------------------- transcribe
def cmd_transcribe(a):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("faster-whisper not found:  pip install faster-whisper")
    video = Path(a.video).resolve()
    out = Path(a.out) if a.out else default_transcription_dir(video)
    make_visible_dir(out)
    dest = out / f"{video.stem}.words.json"
    if dest.exists() and not a.force:
        log(f"Already transcribed: {dest}  (use --force to redo)"); print(dest); return
    log(f"Transcribing {video.name} with faster-whisper {a.model} ({a.language}) ...")
    m = WhisperModel(a.model, device="auto", compute_type="auto")
    segs, info = m.transcribe(str(video), language=a.language, vad_filter=True,
                              word_timestamps=True, condition_on_previous_text=False)
    words, segments = [], []
    for s in segs:
        segments.append({"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip()})
        for w in (s.words or []):
            t = w.word.strip()
            if t:
                words.append({"text": t, "start": round(w.start, 3), "end": round(w.end, 3),
                              "p": round(w.probability, 3)})
        if len(segments) % 50 == 0:
            log(f"  {fmt_tc(s.end)} ...")
    dest.write_text(json.dumps({"source": video.name, "language": a.language, "model": a.model,
                                "duration": round(info.duration, 3), "words": words,
                                "segments": segments}, ensure_ascii=False, indent=0), encoding="utf-8")
    # also the plain transcript the review editor and the clip sorter use, unless they exist already
    if not (out / f"{video.stem}.srt").exists() or a.force:
        write_srt(segments, out / f"{video.stem}.srt")
        (out / f"{video.stem}.txt").write_text(" ".join(s["text"] for s in segments) + "\n", encoding="utf-8")
    log(f"Wrote {dest}  ({len(words)} words)"); print(dest)

def default_transcription_dir(video: Path) -> Path:
    # <Project>/Clips/x.mp4 -> <Project>/Transcription
    if video.parent.name.lower() in ("clips", "b-roll"):
        return video.parent.parent / "Transcription"
    return video.parent

def load_words(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    words = d["words"] if isinstance(d, dict) else d          # also accepts [{text,start,end}]
    return d if isinstance(d, dict) else {"words": words}, words

# ---------------------------------------------------------------- sentences
END = re.compile(r"[.?!…]+[\"»”')]*$")

def sentences(words, max_gap=1.2, max_len=40):
    """Group words into sentences: end punctuation, a long pause, or max_len words."""
    out, cur = [], []
    for i, w in enumerate(words):
        if cur and (w["start"] - words[i - 1]["end"] > max_gap or len(cur) >= max_len):
            out.append(cur); cur = []
        cur.append(i)
        if END.search(w["text"]):
            out.append(cur); cur = []
    if cur: out.append(cur)
    return [{"id": n, "w0": s[0], "w1": s[-1], "start": words[s[0]]["start"], "end": words[s[-1]]["end"],
             "text": " ".join(words[j]["text"] for j in s)} for n, s in enumerate(out, 1)]

STOP = set("""a al algo ante antes asi aun bien cada como con contra cual cuando de del desde donde
dos e el ella ellas ellos en entre era eres es esa ese eso esta estan estar este esto estos fue ha
hay la las le les lo los mas me mi muy nada ni no nos o otra otro para pero poco por porque que
quien se sea ser si sin sobre son su sus tambien te tiene todo tu un una uno unos y ya yo vale
bueno entonces pues osea digamos tipo como the and of to in is it that you for on with""".split())

def norm(t):
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))

def toks(t):
    return [w for w in re.findall(r"[a-z0-9ñ]+", norm(t)) if w not in STOP and len(w) > 2]

def stem(w):  # tiny Spanish/English stemmer: enough to match animacion/animaciones/animar
    for suf in ("aciones", "acion", "amente", "mente", "idades", "idad", "ando", "iendo", "ados",
                "adas", "ado", "ada", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w

def search(sents, query, window=60.0, top=5):
    """Rank windows of ~`window` seconds by how many query terms (stemmed) they contain."""
    q = {stem(t) for t in toks(query)}
    if not q: sys.exit("Query has no searchable words.")
    df = {}
    st = [[stem(t) for t in toks(s["text"])] for s in sents]
    for ts in st:
        for t in set(ts) & q: df[t] = df.get(t, 0) + 1
    idf = {t: math.log((len(sents) + 1) / (df.get(t, 0) + 1)) + 1 for t in q}
    cands = []
    for i in range(len(sents)):
        j, hit = i, {}
        while j < len(sents) and sents[j]["end"] - sents[i]["start"] <= window:
            for t in st[j]:
                if t in q: hit[t] = hit.get(t, 0) + 1
            j += 1
        if not hit: continue
        score = sum(idf[t] * (1 + math.log(c)) for t, c in hit.items()) * (len(hit) / len(q))
        cands.append((score, i, max(i, j - 1), sorted(hit)))
    cands.sort(reverse=True)
    picked = []
    for c in cands:                       # drop windows that overlap a better one
        if all(c[2] < p[1] or c[1] > p[2] for p in picked):
            picked.append(c)
        if len(picked) >= top: break
    return picked

def cmd_sentences(a):
    _, words = load_words(a.words)
    sents = sentences(words)
    if a.search:
        for score, i, j, hit in search(sents, a.search, a.window, a.top):
            s0, s1 = sents[i], sents[j]
            print(f"## #{s0['id']}-#{s1['id']}  {fmt_tc(s0['start'])}-{fmt_tc(s1['end'])}  "
                  f"score {score:.1f}  matches: {', '.join(hit)}")
            print("   " + " ".join(s["text"] for s in sents[i:j + 1])[:400] + " ...\n")
        return
    if a.words_at:                      # word indices in a time span: "560-600" (seconds or m:ss)
        sec = lambda x: sum(float(p) * 60 ** i for i, p in enumerate(reversed(x.split(":"))))
        t0, t1 = (sec(x) for x in a.words_at.split("-"))
        line, last = [], None
        for i, w in enumerate(words):
            if t0 <= w["start"] <= t1:
                gap = w["start"] - words[i - 1]["end"] if i else 0
                if gap > 0.6 and line: print(" ".join(line)); line = []
                if not line: line.append(f"[{fmt_tc(w['start'])}]")
                line.append(f"{w['text']}/{i}")
        if line: print(" ".join(line))
        return
    for s in sents:
        if a.from_ and s["id"] < a.from_: continue
        if a.to and s["id"] > a.to: break
        print(f"#{s['id']:<5} {fmt_tc(s['start'])}  ({s['end'] - s['start']:4.1f}s)  {s['text']}")

def fmt_tc(t):
    h, r = divmod(int(t), 3600); m, s = divmod(r, 60)
    return f"{h}:{m:02}:{s:02}"

# ---------------------------------------------------------------- media probe
def probe(path: Path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if r.returncode: sys.exit(f"ffprobe failed on {path}:\n{r.stderr}")
    d = json.loads(r.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    au = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    if not v: sys.exit(f"No video stream in {path}")
    fps = Fraction(v.get("r_frame_rate") or v.get("avg_frame_rate"))
    tc = v.get("tags", {}).get("timecode") or d["format"].get("tags", {}).get("timecode")
    w, h = int(v["width"]), int(v["height"])
    rot = int(v.get("tags", {}).get("rotate", 0) or 0)
    for sd in v.get("side_data_list", []):
        rot = int(sd.get("rotation", rot) or rot)
    if abs(rot) % 180 == 90: w, h = h, w
    return {"fps": fps, "duration": float(d["format"]["duration"]), "width": w, "height": h,
            "audio": au is not None, "channels": int(au.get("channels", 2)) if au else 0,
            "rate": int(au.get("sample_rate", 48000)) if au else 48000, "timecode": tc}

_AUDIO = {}
def audio(path: Path, rate=8000):
    """Mono float samples of the first audio track (ffmpeg decodes), cached per file."""
    from array import array
    if (path, rate) not in _AUDIO:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(path), "-map", "0:a:0", "-vn", "-ac", "1",
                            "-ar", str(rate), "-f", "f32le", "-"], capture_output=True)
        samples = array("f"); samples.frombytes(r.stdout[: len(r.stdout) // 4 * 4])
        _AUDIO[(path, rate)] = samples
    return _AUDIO[(path, rate)]

def levels(path: Path, hop=0.02, rate=8000):
    """Loudness in dB every `hop` seconds (pure Python, ffmpeg decodes)."""
    a, n = audio(path, rate), int(hop * rate)
    return [10 * math.log10(sum(x * x for x in a[i:i + n]) / n + 1e-12) for i in range(0, len(a) - n, n)], hop

def pitch_hz(window, rate, low=75, high=400):
    """Voice pitch of a short window by autocorrelation; 0 when it is not voiced."""
    mean = sum(window) / len(window)
    x = [v - mean for v in window]
    energy = sum(v * v for v in x)
    if energy < 1e-6: return 0.0
    best, lag = max((sum(x[i] * x[i + lag] for i in range(len(x) - lag)), lag) for lag in range(rate // high, rate // low + 1))
    return round(rate / lag, 1) if best > 0.3 * energy else 0.0

def prosody(path: Path, words, rate=8000):
    """Adds "loud" (dB) and "pitch" (Hz, 0 = unvoiced) to each word, for the dynamic captions."""
    samples, half = audio(path, rate), int(0.032 * rate)
    for w in words:
        mid = int((w["start"] + w["end"]) / 2 * rate)
        window = samples[max(0, mid - half):mid + half]
        if len(window) < half: continue
        w["loud"] = round(10 * math.log10(sum(v * v for v in window) / len(window) + 1e-12), 1)
        w["pitch"] = pitch_hz(window, rate)
    log(f"measured loudness and pitch of {len(words)} words")

_LEVELS = {}
def silences(path: Path, noise_db=None, min_len=0.3):
    """[(start, end)] of quiet stretches. Threshold adapts to the recording:
    16 dB under the loud speech level (90th percentile), unless noise_db is given."""
    if path not in _LEVELS: _LEVELS[path] = levels(path)
    db, hop = _LEVELS[path]
    if not db: return []
    if noise_db is None:
        noise_db = sorted(db)[int(len(db) * 0.9)] - 16
    out, s = [], None
    for i, v in enumerate(db + [0.0]):
        if v < noise_db and s is None: s = i
        elif v >= noise_db and s is not None:
            if (i - s) * hop >= min_len: out.append((s * hop, i * hop))
            s = None
    log(f"silence threshold {noise_db:.1f} dB, {len(out)} quiet stretches")
    return out

# ---------------------------------------------------------------- srt -> approximate words
def parse_srt(path):
    def t(x):
        h, m, r = x.strip().split(":"); s, ms = r.split(",")
        return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
    out = []
    for b in Path(path).read_text(encoding="utf-8").strip().split("\n\n"):
        l = b.strip().split("\n")
        if len(l) >= 3 and "-->" in l[1]:
            a, z = l[1].split("-->"); out.append((t(a), t(z), " ".join(l[2:]).strip()))
    return out

def cmd_from_srt(a):
    """No word timestamps? Spread each subtitle's words over its non-silent audio.
    Good enough to cut on sentences; re-run `transcribe` for exact word timing."""
    video = Path(a.video).resolve()
    segs = parse_srt(a.srt)
    sil = silences(video, a.noise_db, 0.15)
    words = []
    for s0, s1, text in segs:
        speech, cur = [], s0                       # speech parts of [s0, s1]
        for q0, q1 in sil:
            if q1 <= s0 or q0 >= s1: continue
            if q0 > cur: speech.append((cur, q0))
            cur = max(cur, q1)
        if cur < s1: speech.append((cur, s1))
        speech = [p for p in speech if p[1] - p[0] >= 0.08] or [(s0, s1)]
        ws = text.split()
        weights = [len(w) + 2 for w in ws]
        total_t = sum(b - a_ for a_, b in speech); total_w = sum(weights)
        k, acc = 0, 0.0
        for w, wt in zip(ws, weights):
            dur = total_t * wt / total_w
            while k < len(speech) - 1 and acc + dur * 0.5 > speech[k][1] - speech[k][0]:
                acc = 0.0; k += 1                  # word would straddle a pause: start it after
            st = speech[k][0] + acc
            en = min(st + dur, speech[k][1])
            words.append({"text": w, "start": round(st, 3), "end": round(max(en, st + 0.05), 3), "approx": True})
            acc += dur
    out = Path(a.out)
    out.write_text(json.dumps({"source": video.name, "approx": True, "words": words}, ensure_ascii=False, indent=0),
                   encoding="utf-8")
    log(f"Wrote {out} ({len(words)} words, approximate timing)"); print(out)

# ---------------------------------------------------------------- plan -> clips
def resolve_range(r, sents):
    if "w0" in r:                       # word indices (from `sentences --words`)
        return r["w0"], r["w1"]
    if "from" in r:
        a = next(s for s in sents if s["id"] == r["from"])
        b = next(s for s in sents if s["id"] == r.get("to", r["from"]))
        return a["w0"], b["w1"]
    raise ValueError("range needs from/to sentence ids")

def build_clips(plan, words, sents, media, sil, fine=None):
    fps = media["fps"]
    pad = plan.get("pad", 0.12)
    tight = plan.get("tighten")                    # {"max_gap": 0.45, "keep": 0.2}
    snap = lambda t: round(t * fps)                 # seconds -> frame
    clips, removed = [], []
    for r in plan["ranges"]:
        w0, w1 = resolve_range(r, sents)
        # breaking points inside the range: word gaps longer than max_gap
        pieces, start = [], w0
        if tight:
            for k in range(w0, w1):
                gap = words[k + 1]["start"] - words[k]["end"]
                if gap > tight.get("max_gap", 0.45) and confirmed(words[k]["end"], words[k + 1]["start"], sil):
                    pieces.append((start, k)); start = k + 1
                    removed.append({"from": words[k]["end"], "to": words[k + 1]["start"],
                                    "after": words[k]["text"]})
        pieces.append((start, w1))
        keep = (tight or {}).get("keep", 0.2) / 2
        for n, (a, b) in enumerate(pieces):
            lead = pad if n == 0 else keep
            tail = pad if n == len(pieces) - 1 else keep
            prev_end = words[a - 1]["end"] if a > 0 else 0.0
            next_start = words[b + 1]["start"] if b + 1 < len(words) else media["duration"]
            t_in = max(words[a]["start"] - lead, (prev_end + words[a]["start"]) / 2, 0.0)
            t_out = min(words[b]["end"] + tail, (words[b]["end"] + next_start) / 2, media["duration"])
            if fine:                                  # land the cut in a real pause, not on sound
                reach = 1.5 if words[a].get("approx") else 0.4
                t_in, t_out = snap_to_quiet(t_in, fine, "in", reach), snap_to_quiet(t_out, fine, "out", reach)
            fi, fo = snap(t_in), max(snap(t_out), snap(t_in) + 1)
            if clips and clips[-1]["range"] == r and fi <= clips[-1]["out"]:
                clips[-1]["out"] = max(clips[-1]["out"], fo); clips[-1]["w1"] = b
            else:
                clips.append({"in": fi, "out": fo, "w0": a, "w1": b, "range": r})
    if tight and sil and tight.get("audio_pauses", True):  # pauses Whisper hides inside a word's timing
        clips = split_on_silence(clips, sil, tight, fps, removed)
    for p_, c in zip(clips, clips[1:]):            # never play the same audio twice
        if p_["in"] < c["in"] < p_["out"]:
            mid = (c["in"] + p_["out"]) // 2; p_["out"], c["in"] = mid, mid
    return clips, removed

def split_on_silence(clips, sil, tight, fps, removed):
    """Cut every pause the audio shows inside a clip, even when Whisper stretched a word over it
    (live recordings often time a word as 2-3 s long while you click around). Keeps `keep` s of air."""
    max_gap, half = tight.get("max_gap", 0.45), tight.get("keep", 0.2) / 2
    out = []
    for c in clips:
        t_in, t_out = float(c["in"] / fps), float(c["out"] / fps)
        cuts = [(s, e) for s, e in sil if e - s > max_gap and s > t_in + 0.05 and e < t_out - 0.05]
        if not cuts: out.append(c); continue
        a = t_in
        for s, e in cuts:
            out.append(dict(c, **{"in": round(a * fps) if a != t_in else c["in"], "out": round((s + half) * fps)}))
            removed.append({"from": round(s, 2), "to": round(e, 2), "after": "(pausa en el audio)"})
            a = e - half
        out.append(dict(c, **{"in": round(a * fps)}))
    return [c for c in out if c["out"] - c["in"] >= 2]

def snap_to_quiet(t, sil, side, reach=0.6):
    """Move a cut into a quiet stretch so it never lands on sound. A clip's start moves back to the
    end of the previous pause, its end moves forward to the start of the next pause (within `reach`
    s), so a word is never clipped; at worst a neighbouring word comes along, which the report flags."""
    for q0, q1 in sil:
        if q0 <= t <= q1: return t                    # already quiet
    if side == "in":
        prev = [q for q in sil if q[1] <= t and t - q[1] <= reach]
        return max(prev[-1][1] - min(0.1, (prev[-1][1] - prev[-1][0]) / 2), prev[-1][0]) if prev else t
    nxt = [q for q in sil if q[0] >= t and q[0] - t <= reach]
    return min(nxt[0][0] + min(0.1, (nxt[0][1] - nxt[0][0]) / 2), nxt[0][1]) if nxt else t

def confirmed(a, b, sil):
    """True if ffmpeg also hears silence for most of the gap (Whisper alone invents gaps)."""
    if sil is None: return True
    need = (b - a) * 0.6
    return sum(max(0.0, min(b, e) - max(a, s)) for s, e in sil) >= need

# ---------------------------------------------------------------- captions
def timeline_words(clips, words, fps):
    out, rec, seen = [], 0, set()
    for c in clips:
        t_in, t_out = float(c["in"] / fps), float(c["out"] / fps)
        base = float(rec / fps)
        for k in range(c["w0"], c["w1"] + 1):
            w = words[k]
            s, e = max(w["start"], t_in), min(w["end"], t_out)
            if e > s and (k, id(c["range"])) not in seen:  # a word split by a pause shows once
                seen.add((k, id(c["range"])))
                out.append({"text": w["text"], "start": round(base + s - t_in, 3), "end": round(base + e - t_in, 3),
                            **{k: w[k] for k in ("loud", "pitch") if k in w}})
        rec += c["out"] - c["in"]
    return out

def caption_lines(tw, max_words=5, max_chars=28):
    lines, cur = [], []
    for i, w in enumerate(tw):
        cur.append(w)
        text = " ".join(x["text"] for x in cur)
        nxt = tw[i + 1] if i + 1 < len(tw) else None
        if (END.search(w["text"]) or w["text"].endswith(",") or len(cur) >= max_words or len(text) >= max_chars
                or nxt is None or nxt["start"] - w["end"] > 0.5):
            lines.append({"start": cur[0]["start"], "end": w["end"], "text": text}); cur = []
    merged = []                                   # don't leave one short word alone on screen
    for l in lines:
        if merged and (len(l["text"].split()) == 1 or len(merged[-1]["text"].split()) == 1) \
                and l["start"] - merged[-1]["end"] < 0.8 and len(merged[-1]["text"]) + len(l["text"]) < max_chars + 8:
            merged[-1] = {"start": merged[-1]["start"], "end": l["end"], "text": merged[-1]["text"] + " " + l["text"]}
        else: merged.append(l)
    lines = merged
    for a, b in zip(lines, lines[1:]):            # close tiny flickers between lines
        if b["start"] - a["end"] < 0.2: a["end"] = b["start"]
    return lines

def srt_time(t):
    ms = int(round(t * 1000)); h, r = divmod(ms, 3600000); m, r = divmod(r, 60000); s, ms = divmod(r, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def write_srt(lines, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, l in enumerate(lines, 1):
            f.write(f"{i}\n{srt_time(l['start'])} --> {srt_time(l['end'])}\n{l['text']}\n\n")

# ---------------------------------------------------------------- FCPXML (Resolve)
def rt(frames, fps):
    """Frames -> FCPXML rational time string."""
    v = Fraction(frames) / fps
    return f"{v.numerator}/{v.denominator}s" if v.denominator != 1 else f"{v.numerator}s"

def file_url(p: Path):
    s = p.as_posix() if p.is_absolute() else p.resolve().as_posix()
    if re.match(r"^[A-Za-z]:/", s): s = "/" + s            # Windows drive letter
    return "file://" + quote(s, safe="/:")

def fcpx_transform(z, media):
    """Punch-in as FCPXML adjust-transform. Position is in % of the frame height, y up."""
    if not z: return ""
    import vision
    dx, dy = vision.zoom_shift(z)
    px, py = dx * media["width"] / media["height"] * 100, -dy * 100
    return f'<adjust-transform position="{px:.4f} {py:.4f}" scale="{z["scale"]:.4f} {z["scale"]:.4f}"/>'

TITLE_UID = ".../Titles.localized/Bumper:Opener.localized/Basic Title.localized/Basic Title.moti"

def fcpx_color(hex_color, alpha=1.0):
    h = hex_color.lstrip("#")
    return " ".join(f"{int(h[i:i + 2], 16) / 255:.3f}" for i in (0, 2, 4)) + f" {alpha:g}"

def fcpx_titles(lines, key_flags, st, media, fps, origin, lane):
    """One Basic Title per caption line, in the style's font, colours and height; Resolve imports each as
    an editable Text+ (animate it in the Inspector or the Fusion page). Returns (resources, clip elements)."""
    from PIL import ImageFont
    def font(kind):
        family, face = ImageFont.truetype(str(Path(st.get("font_variable") or st[f"font_{kind}"]).expanduser()), 20).getname()
        return family, face if not st.get("font_variable") else ("Black" if kind == "bold" else "Light")
    size, shadow = round(st["size"] * min(media["width"], media["height"])), st["shadow"]
    def text_style(kind, color):
        family, face = font(kind)
        return (f'<text-style font="{escape(family)}" fontFace="{escape(face)}" fontSize="{size}" fontColor="{fcpx_color(color)}" '
                f'shadowColor="0 0 0 {shadow["alpha"]:g}" shadowOffset="{math.hypot(*shadow["offset"]):g} 315" '
                f'shadowBlurRadius="{shadow["blur"]:g}" alignment="center"/>')
    elements, k = [], 0
    for i, line in enumerate(lines, 1):
        words = line["text"].upper().split() if st["upper"] else line["text"].split()
        keys, k = key_flags[k:k + len(words)], k + len(words)
        start, end = round(line["start"] * fps), round(line["end"] * fps)
        runs = "".join(f'<text-style ref="ts{i}{"k" if key else "n"}">{escape(word)}{" " if n < len(words) else ""}</text-style>'
                       for n, (word, key) in enumerate(zip(words, keys), 1))
        elements.append(
            f'<title ref="r6" lane="{lane}" name="{escape(" ".join(words)[:60])}" offset="{rt(origin + start, fps)}" '
            f'duration="{rt(max(1, end - start), fps)}"><text>{runs}</text>'
            f'<text-style-def id="ts{i}n">{text_style("thin", st["color"])}</text-style-def>'
            f'<text-style-def id="ts{i}k">{text_style("bold", st["bold_color"])}</text-style-def>'
            f'<adjust-transform position="0 {(0.5 - st["y"]) * 100:.3f}"/></title>')
    return [f'    <effect id="r6" name="Basic Title" uid="{TITLE_UID}"/>'], elements

def write_fcpxml(name, src, media, clips, markers, path, overlay=None, zooms=None, cutout=None, titles=None):
    fps = media["fps"]
    zooms = zooms or [None] * len(clips)
    total = sum(c["out"] - c["in"] for c in clips)
    dur_src = math.floor(media["duration"] * fps)
    x = ['<?xml version="1.0" encoding="UTF-8"?>', "<!DOCTYPE fcpxml>", '<fcpxml version="1.9">',
         "  <resources>",
         f'    <format id="r1" frameDuration="{rt(1, fps)}" width="{media["width"]}" height="{media["height"]}"/>',
         f'    <asset id="r2" name="{escape(src.stem)}" start="0s" duration="{rt(dur_src, fps)}" hasVideo="1" '
         f'hasAudio="{1 if media["audio"] else 0}" format="r1" audioSources="1" audioChannels="{media["channels"] or 2}" audioRate="{media["rate"]}">',
         f'      <media-rep kind="original-media" src="{escape(file_url(src))}"/>',
         "    </asset>"]
    if overlay:
        ofps = fps / 2 if fps > 40 else fps
        x += [f'    <format id="r4" frameDuration="{rt(1, ofps)}" width="{media["width"]}" height="{media["height"]}"/>',
              f'    <asset id="r3" name="{escape(overlay.stem)}" start="0s" duration="{rt(total, fps)}" hasVideo="1" hasAudio="0" format="r4">',
              f'      <media-rep kind="original-media" src="{escape(file_url(overlay))}"/>', "    </asset>"]
    if cutout:                                       # speaker cut out over transparency, same rate as the cut
        x += [f'    <asset id="r5" name="{escape(cutout.stem)}" start="0s" duration="{rt(total, fps)}" hasVideo="1" hasAudio="0" format="r1">',
              f'      <media-rep kind="original-media" src="{escape(file_url(cutout))}"/>', "    </asset>"]
    if titles: x += titles[0]
    x += ["  </resources>",
         f'  <library><event name="{escape(name)}"><project name="{escape(name)}">',
         f'    <sequence format="r1" duration="{rt(total, fps)}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">',
         "      <spine>"]
    rec = 0
    for i, c in enumerate(clips, 1):
        d = c["out"] - c["in"]
        x.append(f'        <asset-clip name="{escape(src.stem)} [{i}]" ref="r2" offset="{rt(rec, fps)}" '
                 f'start="{rt(c["in"], fps)}" duration="{rt(d, fps)}" format="r1" tcFormat="NDF">')
        if zooms[i - 1]: x.append("          " + fcpx_transform(zooms[i - 1], media))
        if overlay and i == 1:                       # captions overlay on V2, connected to the first clip
            x.append(f'          <asset-clip name="{escape(overlay.stem)}" ref="r3" lane="1" offset="{rt(c["in"], fps)}" '
                     f'start="0s" duration="{rt(total, fps)}" format="r4"/>')
        if cutout:                                   # V3: the matching piece of the cutout, same zoom as V1
            x.append(f'          <asset-clip name="{escape(cutout.stem)} [{i}]" ref="r5" lane="2" offset="{rt(c["in"], fps)}" '
                     f'start="{rt(rec, fps)}" duration="{rt(d, fps)}" format="r1">'
                     + fcpx_transform(zooms[i - 1], media) + "</asset-clip>")
        if titles and i == 1:                        # editable text titles on the top lane
            x += ["          " + t for t in titles[1]]
        for m in markers:
            if c["in"] <= m["frame"] < c["out"]:
                x.append(f'          <marker start="{rt(m["frame"], fps)}" duration="{rt(1, fps)}" value="{escape(m["note"])}"/>')
        x.append("        </asset-clip>")
        rec += d
    x += ["      </spine>", "    </sequence>", "  </project></event></library>", "</fcpxml>"]
    Path(path).write_text("\n".join(x) + "\n", encoding="utf-8")

# ---------------------------------------------------------------- FCP7 XML (Premiere)
def xmeml_motion(z, media):
    """Punch-in as the Basic Motion filter (scale %, centre offset as a fraction of the frame)."""
    if not z: return ""
    import vision
    dx, dy = vision.zoom_shift(z)
    return ("<filter><effect><name>Basic Motion</name><effectid>basic</effectid><effectcategory>motion</effectcategory>"
            "<effecttype>motion</effecttype><mediatype>video</mediatype>"
            f"<parameter><parameterid>scale</parameterid><name>Scale</name><value>{z['scale'] * 100:.2f}</value></parameter>"
            f"<parameter><parameterid>center</parameterid><name>Center</name><value><horiz>{dx:.5f}</horiz>"
            f"<vert>{dy:.5f}</vert></value></parameter></effect></filter>")

def write_xmeml(name, src, media, clips, markers, path, overlay=None, zooms=None, cutout=None):
    fps = media["fps"]
    zooms = zooms or [None] * len(clips)
    tb, ntsc = round(float(fps)), "TRUE" if fps.denominator == 1001 else "FALSE"
    rate = f"<rate><timebase>{tb}</timebase><ntsc>{ntsc}</ntsc></rate>"
    dur_src = math.floor(media["duration"] * fps)
    total = sum(c["out"] - c["in"] for c in clips)
    furl = escape(file_url(src))
    def file_el(first):
        if not first: return '<file id="file-1"/>'
        aud = (f"<audio><samplecharacteristics><depth>16</depth><samplerate>{media['rate']}</samplerate>"
               f"</samplecharacteristics><channelcount>{media['channels'] or 2}</channelcount></audio>") if media["audio"] else ""
        return (f'<file id="file-1"><name>{escape(src.name)}</name><pathurl>{furl}</pathurl>{rate}'
                f"<duration>{dur_src}</duration><media><video><samplecharacteristics>{rate}"
                f"<width>{media['width']}</width><height>{media['height']}</height></samplecharacteristics></video>{aud}</media></file>")
    v, a, rec = [], [], 0
    for i, c in enumerate(clips, 1):
        d = c["out"] - c["in"]
        common = (f"<name>{escape(src.stem)}</name><duration>{dur_src}</duration>{rate}<start>{rec}</start>"
                  f"<end>{rec + d}</end><in>{c['in']}</in><out>{c['out']}</out>")
        mk = "".join(f"<marker><comment>{escape(m['note'])}</comment><name>{escape(m['note'][:60])}</name>"
                     f"<in>{m['frame']}</in><out>-1</out></marker>" for m in markers if c["in"] <= m["frame"] < c["out"])
        links = (f"<link><linkclipref>v{i}</linkclipref><mediatype>video</mediatype><trackindex>1</trackindex><clipindex>{i}</clipindex></link>"
                 f"<link><linkclipref>a{i}</linkclipref><mediatype>audio</mediatype><trackindex>1</trackindex><clipindex>{i}</clipindex></link>") if media["audio"] else ""
        v.append(f'<clipitem id="v{i}">{common}{file_el(i == 1)}{xmeml_motion(zooms[i - 1], media)}{mk}{links}</clipitem>')
        if media["audio"]:
            a.append(f'<clipitem id="a{i}">{common}<file id="file-1"/><sourcetrack><mediatype>audio</mediatype>'
                     f"<trackindex>1</trackindex></sourcetrack>{links}</clipitem>")
        rec += d
    fmt = (f"<format><samplecharacteristics>{rate}<width>{media['width']}</width><height>{media['height']}</height>"
           f"<pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>")
    x = ['<?xml version="1.0" encoding="UTF-8"?>', "<!DOCTYPE xmeml>", '<xmeml version="5">',
         f'<sequence id="seq-1"><name>{escape(name)}</name><duration>{total}</duration>{rate}',
         f"<timecode>{rate}<string>00:00:00:00</string><frame>0</frame><displayformat>NDF</displayformat></timecode>",
         f"<media><video>{fmt}<track>{''.join(v)}</track>{overlay_track(overlay, rate, total, media)}"
         f"{cutout_track(cutout, rate, total, media, clips, zooms)}</video>",
         f"<audio><track>{''.join(a)}</track></audio></media>" if a else "<audio/></media>",
         "</sequence></xmeml>"]
    Path(path).write_text("\n".join(x) + "\n", encoding="utf-8")

def cutout_track(cutout, rate, total, media, clips, zooms):
    if not cutout: return ""
    items, rec = [], 0
    for i, c in enumerate(clips, 1):
        d = c["out"] - c["in"]
        f = (f'<file id="file-3"><name>{escape(cutout.name)}</name><pathurl>{escape(file_url(cutout))}</pathurl>{rate}'
             f"<duration>{total}</duration><media><video><samplecharacteristics>{rate}<width>{media['width']}</width>"
             f"<height>{media['height']}</height></samplecharacteristics></video></media></file>") if i == 1 else '<file id="file-3"/>'
        items.append(f'<clipitem id="cut-{i}"><name>{escape(cutout.stem)}</name><duration>{total}</duration>{rate}'
                     f"<start>{rec}</start><end>{rec + d}</end><in>{rec}</in><out>{rec + d}</out>{f}"
                     f"{xmeml_motion(zooms[i - 1], media)}<alphatype>straight</alphatype></clipitem>")
        rec += d
    return f"<track>{''.join(items)}</track>"

def overlay_track(overlay, rate, total, media):
    if not overlay: return ""
    return (f'<track><clipitem id="cap-1"><name>{escape(overlay.stem)}</name><duration>{total}</duration>{rate}'
            f"<start>0</start><end>{total}</end><in>0</in><out>{total}</out>"
            f'<file id="file-2"><name>{escape(overlay.name)}</name><pathurl>{escape(file_url(overlay))}</pathurl>{rate}'
            f"<duration>{total}</duration><media><video><samplecharacteristics>{rate}<width>{media['width']}</width>"
            f"<height>{media['height']}</height></samplecharacteristics></video></media></file>"
            f"<alphatype>straight</alphatype></clipitem></track>")

# ---------------------------------------------------------------- export
def load_plan(a):
    plan_path = Path(a.plan).resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    base = plan_path.parent
    src = (base / plan["source"]).resolve()
    meta, words = load_words(base / plan["words"])
    sents = sentences(words)
    media = probe(src)
    sil = silences(src, plan.get("silence_db")) if media["audio"] and not a.no_silencedetect else None
    fine = silences(src, plan.get("silence_db"), 0.08) if sil is not None else None
    clips, removed = build_clips(plan, words, sents, media, sil, fine)
    return plan, base, src, words, sents, media, clips, removed

def import_captions():
    try: import captions as cap
    except ModuleNotFoundError:   # repo layout: skills/captions/ next to skills/clip-cutter/
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "captions"))
        import captions as cap
    return cap

def caption_style(plan, base):
    style = (plan.get("captions") or {}).get("style", {})
    if isinstance(style, str): style = json.loads((base / style).read_text(encoding="utf-8"))
    return dict(style)

def look(plan, src, clips, media):
    """Faces, punch-in zooms and the behind-you caption height, when the plan asks for them."""
    cp, zc = plan.get("captions") or {}, plan.get("zoom")
    behind = bool(cp.get("behind"))
    if not (zc or behind): return None, [None] * len(clips), None
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import vision
    zc = {"scale": zc} if isinstance(zc, (int, float)) and zc is not True else (zc if isinstance(zc, dict) else {})
    log("finding the face in each clip ...")
    info = vision.analyze_clips(src, clips, media["fps"], media, zc.get("samples", 5), zc.get("min_face", 0.15))
    zooms = vision.plan_zooms(clips, info, zc) if plan.get("zoom") else [None] * len(clips)
    face_y = None
    cams = [f["face"] for f in info if f["camera"] and f.get("face")] or [f["face"] for f in info if f.get("face")]
    if cams:   # behind-you captions sit at the top of the head, so the head covers only part of the words
        face_y = max(0.12, sorted(f[1] - f[3] * zc.get("behind_lift", 0.75) for f in cams)[len(cams) // 2])
    return info, zooms, face_y

def behind_style(plan, base, face_y):
    style = caption_style(plan, base)
    if (plan.get("captions") or {}).get("behind"):
        style.setdefault("name", "behind")
        if face_y is not None and "y" not in style: style["y"] = round(face_y, 3)
    return style

def cmd_export(a):
    plan, base, src, words, sents, media, clips, removed = load_plan(a)
    fps = media["fps"]
    info, zooms, face_y = look(plan, src, clips, media)
    markers = []
    for m in plan.get("markers", []):
        if "w" in m: t = words[m["w"]]["start"]
        else:
            s = next((s for s in sents if s["id"] == m["sentence"]), None); t = s and s["start"]
        if t is not None: markers.append({"frame": round(t * fps), "note": m["note"]})
    # chapters (video essays): a range with "chapter": "Cap 1: Introducción" starts a chapter
    chapters, rec, seen = [], 0, set()
    for c in clips:
        title = c["range"].get("chapter")
        if title and id(c["range"]) not in seen:
            seen.add(id(c["range"]))
            markers.append({"frame": c["in"], "note": f"CHAPTER: {title}", "chapter": True})
            chapters.append((float(rec / fps), title))
        rec += c["out"] - c["in"]
    name = plan["name"]
    out = Path(a.out) if a.out else (base if base.name.lower() == "timeline" else default_timeline_dir(src))
    out.mkdir(parents=True, exist_ok=True)          # working files (plan, words, report)
    # files the editor opens go in a visible <Project>/Editable/ folder
    ed = Path(a.editable) if a.editable else (out.parent if out.name.lower() == "timeline" else out) / "Editable"
    make_visible_dir(ed)
    cp = plan.get("captions") or {}
    cap = import_captions() if cp else None
    style = behind_style(plan, base, face_y) if cp else {}
    dynamic = bool(cp) and cap.resolve_style(style).get("name") == "dynamic"
    if dynamic and media["audio"]:                  # the dynamic captions read the voice: loudness and pitch per word
        prosody(src, [words[k] for k in sorted({k for c in clips for k in range(c["w0"], c["w1"] + 1)})])
    tw = timeline_words(clips, words, fps)
    lines = caption_lines(tw, plan.get("caption_words", 5), plan.get("caption_chars", 28))
    link = Path(plan["link_path"]) if plan.get("link_path") else src   # media path on the editing computer
    overlay = overlay_link = cutout = cutout_link = None
    (out / f"{name}.words.json").write_text(json.dumps({"source": src.name, "fps": str(fps), "words": tw},
                                            ensure_ascii=False, indent=0), encoding="utf-8")
    if cp and not a.no_captions:
        overlay = ed / f"{name}.captions.mov"
        ofps = fps / 2 if fps > 40 else fps          # 30 fps overlay on a 60 fps cut: half the file size
        cap.render(out / f"{name}.words.json", overlay, media["width"], media["height"], float(ofps),
                   float(sum(c["out"] - c["in"] for c in clips) / fps), style, cp.get("bold"))
        overlay_link = (link.parent.parent / "Editable" / overlay.name) if plan.get("link_path") else overlay
        if cp.get("behind"):                          # V3: the speaker over the captions
            import vision
            cutout = ed / f"{name}.cutout.mov"
            co = cp.get("cutout", {})
            vision.render_cutout(src, clips, fps, media, cutout, co, co.get("region"))
            cutout_link = (link.parent.parent / "Editable" / cutout.name) if plan.get("link_path") else cutout
    titles = None
    if cp.get("titles"):                            # captions as editable Text+ titles, to animate by hand in Resolve
        mod = cap.load_style(cap.resolve_style(style).get("name", "prompter"))
        st = cap.style_settings(mod, cap.resolve_style(style), media["width"], media["height"])
        titles = fcpx_titles(lines, cap.pick_bold(tw, cp.get("bold")), st, media, fps, clips[0]["in"],
                             1 + bool(overlay_link) + bool(cutout_link))
    write_fcpxml(name, link, media, clips, markers, ed / f"{name}.fcpxml", overlay_link, zooms, cutout_link, titles)
    write_xmeml(name, link, media, clips, markers, ed / f"{name}.premiere.xml", overlay_link, zooms, cutout_link)
    write_srt(lines, ed / f"{name}.srt")
    if chapters:                                   # YouTube chapter list, paste into the description
        if chapters[0][0] > 0.5: chapters.insert(0, (0.0, "Intro"))
        (ed / f"{name}.chapters.txt").write_text(
            "".join(f"{int(t // 3600)}:{int(t % 3600 // 60):02}:{int(t % 60):02} {title}\n" if t >= 3600 else
                    f"{int(t // 60):02}:{int(t % 60):02} {title}\n" for t, title in chapters), encoding="utf-8")
    if a.preview:
        write_preview(src, clips, fps, ed / f"{name}.srt", ed / f"{name}.preview.mp4", overlay=overlay,
                      zooms=zooms, cutout=cutout, media=media)
    guide = Path(__file__).resolve().parent / "assets" / "COMO_IMPORTAR.pdf"   # editor guide, copied once
    if guide.exists() and not (ed / guide.name).exists():
        import shutil; shutil.copyfile(guide, ed / guide.name)
    total = float(sum(c["out"] - c["in"] for c in clips) / fps)
    rep = [f"# {name}", "", f"- Open in Resolve: `Editable/{name}.fcpxml` (File > Import > Timeline)", f"- Source: `{src.name}` ({media['width']}x{media['height']} @ {float(fps):.3f} fps)",
           f"- Length: **{total:.1f} s** in {len(clips)} clips"
           + (f" (target {plan['target_seconds']} s)" if plan.get("target_seconds") else ""),
           f"- Removed pauses: {len(removed)} ({sum(r['to'] - r['from'] for r in removed):.1f} s)", "",
           "## Clips", "", "| # | Source in | Source out | Length | Starts with | Ends with |", "|---|---|---|---|---|---|"]
    for i, c in enumerate(clips, 1):
        rep.append(f"| {i} | {float(c['in'] / fps):.2f} | {float(c['out'] / fps):.2f} | {float((c['out'] - c['in']) / fps):.2f} | "
                   f"{words[c['w0']]['text']} | {words[c['w1']]['text']} |")
    if chapters:
        rep += ["", "## Chapters", ""] + [f"- {int(t // 60):02}:{int(t % 60):02} {title}" for t, title in chapters]
    if info:
        rep += ["", "## Framing", "", "| # | Shot | Zoom |", "|---|---|---|"]
        rep += [f"| {i} | {'camera' if f['camera'] else 'screen / no face'} | "
                f"{'%.0f%%' % (z['scale'] * 100) if z else '100%'} |" for i, (f, z) in enumerate(zip(info, zooms), 1)]
        if cutout: rep += ["", f"Behind-you captions: `{cutout.name}` on V3 over the captions on V2."]
    if dynamic:                                     # which style each phrase got, to adjust thresholds or moods
        mod, ctx = cap._prepare(tw, media["width"], media["height"], 30, style, cp.get("bold"))
        rep += ["", "## Dynamic captions", "", "| Time | Mood | Phrase |", "|---|---|---|"]
        rep += [f"| {start:.1f} | {mood} ({ctx.st['moods'][mood]}) | {text} |" for start, _, mood, text in mod.moods(ctx)]
    if titles: rep += ["", f"Editable titles: {len(titles[1])} Text+ on the top video track (disable V2 to animate them by hand)."]
    rep += ["", "## Text on the timeline", "", " ".join(w["text"] for w in tw), ""]
    if removed:
        rep += ["## Pauses removed", ""] + [f"- {r['from']:.2f}-{r['to']:.2f} ({r['to'] - r['from']:.2f} s) after \"{r['after']}\""
                                            for r in removed] + [""]
    (out / f"{name}.md").write_text("\n".join(rep), encoding="utf-8")
    log(f"{name}: {total:.1f}s, {len(clips)} clips, {len(removed)} pauses removed -> {ed}")
    print(json.dumps({"out": str(out), "editable": str(ed), "seconds": round(total, 2), "clips": len(clips),
                      "pauses_removed": len(removed)}))

def crop_filter(z, media):
    """ffmpeg crop that shows what a punch-in looks like (empty string for no zoom)."""
    if not z or not media: return ""
    import vision
    x, y, w, h = vision.zoom_crop(z, media["width"], media["height"])
    return f"crop={int(w)}:{int(h)}:{int(x)}:{int(y)},"

def write_preview(src, clips, fps, srt, dest, height=960, overlay=None, zooms=None, cutout=None, media=None):
    """Small MP4 of the cut with captions burned in, to watch on the phone before opening Resolve.
    Shows the punch-in zooms and, with a cutout, the speaker over the captions."""
    zooms = zooms or [None] * len(clips)
    pw = (round(media["width"] * height / media["height"] / 2) * 2) if media else -2
    args, parts, ins = [], [], []
    for i, c in enumerate(clips):                  # one seeked input per clip keeps memory low
        t0, d = float(c["in"] / fps), float((c["out"] - c["in"]) / fps)
        args += ["-ss", f"{t0:.4f}", "-t", f"{d:.4f}", "-i", str(src)]
        parts.append(f"[{i}:v]{crop_filter(zooms[i], media)}scale={pw}:{height},setsar=1,fps={float(fps):.3f},setpts=PTS-STARTPTS[v{i}];"
                     f"[{i}:a]aresample=48000,asetpts=PTS-STARTPTS,afade=t=in:d=0.01,"
                     f"afade=t=out:st={max(0, d - 0.01):.4f}:d=0.01[a{i}];")
        ins.append(f"[v{i}][a{i}]")
    sub = str(srt).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    graph = "".join(parts) + "".join(ins) + f"concat=n={len(clips)}:v=1:a=1[cv][ca];"
    if overlay:                                    # animated captions clip on top
        args += ["-i", str(overlay)]
        graph += f"[{len(clips)}:v]scale={pw}:{height}[cap];[cv][cap]overlay=eof_action=pass[ov]"
    else:
        graph += f"[cv]subtitles='{sub}':force_style='Fontsize=14,Outline=2,MarginV=60'[ov]"
    if cutout:                                     # speaker over the captions, each piece zoomed like V1
        k = len(clips) + (1 if overlay else 0)
        args += ["-i", str(cutout)]
        graph += f";[{k}:v]split={len(clips)}" + "".join(f"[s{i}]" for i in range(len(clips))) + ";"
        rec = 0
        for i, c in enumerate(clips):
            n = c["out"] - c["in"]
            graph += (f"[s{i}]trim=start_frame={rec}:end_frame={rec + n},setpts=PTS-STARTPTS,"
                      f"{crop_filter(zooms[i], media)}scale={pw}:{height},setsar=1[q{i}];")
            rec += n
        graph = graph.replace("[ov]", "[ov0]", 1)
        graph += "".join(f"[q{i}]" for i in range(len(clips))) + f"concat=n={len(clips)}:v=1:a=0[co];[ov0][co]overlay=eof_action=pass[ov]"
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args, "-filter_complex", graph,
                        "-map", "[ov]", "-map", "[ca]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                        "-c:a", "aac", "-b:a", "128k", str(dest)], capture_output=True, text=True)
    log(f"preview -> {dest}" if r.returncode == 0 else f"preview failed ({r.returncode}): {r.stderr[-400:]}")

def cmd_stills(a):
    """Finished-looking frames (zoom, captions, cutout) side by side, to approve before the full export."""
    import numpy as np
    from PIL import Image
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import vision
    plan, base, src, words, sents, media, clips, removed = load_plan(a)
    fps, W, H = media["fps"], media["width"], media["height"]
    info, zooms, face_y = look(plan, src, clips, media)
    cp = plan.get("captions") or {}
    cap = import_captions() if cp else None
    style = behind_style(plan, base, face_y) if cp else {}
    dynamic = bool(cp) and cap.resolve_style(style).get("name") == "dynamic"
    if dynamic and media["audio"]:                  # the dynamic captions read the voice: loudness and pitch per word
        prosody(src, [words[k] for k in sorted({k for c in clips for k in range(c["w0"], c["w1"] + 1)})])
    tw = timeline_words(clips, words, fps)
    starts, rec = [], 0
    for c in clips: starts.append(rec); rec += c["out"] - c["in"]
    total = rec / fps
    if a.at: times = [float(x) for x in a.at.split(",")]
    else:       # default: shortly after the first cuts, so the zoom changes and captions both show
        times = [float(starts[i] / fps) + 0.6 for i in range(min(len(clips), a.count))]
    mod = ctx = None
    if plan.get("captions"):
        cap = import_captions()
        tmp = Path(a.out).with_suffix(".words.json")
        tmp.write_text(json.dumps({"words": tw}, ensure_ascii=False), encoding="utf-8")
        mod, ctx = cap._prepare(tmp, W, H, 30, behind_style(plan, base, face_y), plan["captions"].get("bold"))
        tmp.unlink()
    behind = bool((plan.get("captions") or {}).get("behind"))
    seg = vision.Cutout(W > H, (plan.get("captions") or {}).get("cutout")) if behind else None
    region = ((plan.get("captions") or {}).get("cutout") or {}).get("region")
    k = a.height / H
    tiles = []
    for t in times:
        i = max(j for j in range(len(clips)) if starts[j] / fps <= t + 1e-6)
        st = float(clips[i]["in"] / fps) + t - float(starts[i] / fps)
        rgb = vision.grab(src, st, (W, H))
        if rgb is None: continue
        z = zooms[i]
        zoom = (lambda im: im.crop(tuple(int(v) for v in (lambda x, y, w, h: (x, y, x + w, y + h))(*vision.zoom_crop(z, W, H))))
                .resize((W, H), Image.BICUBIC)) if z else (lambda im: im)
        frame = zoom(Image.fromarray(rgb).convert("RGBA"))     # V1, zoomed like the timeline
        if mod:                                                  # V2 captions, never zoomed
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0)); mod.draw(ctx, layer, t); frame.alpha_composite(layer)
        if seg:                                                  # V3 cutout, zoomed like V1
            seg.reset()
            if region:
                x, y, w, h = region; box = (int(x * W), int(y * H), int((x + w) * W), int((y + h) * H))
                al = Image.new("L", (W, H), 0); al.paste(seg.alpha(np.ascontiguousarray(rgb[box[1]:box[3], box[0]:box[2]])), box[:2])
            else: al = seg.alpha(rgb)
            person = Image.fromarray(rgb).convert("RGBA"); person.putalpha(al); frame.alpha_composite(zoom(person))
        frame = frame.convert("RGB").resize((max(2, int(W * k)), a.height))
        from PIL import ImageDraw
        ImageDraw.Draw(frame).text((8, 6), f"{t:.1f}s  clip {i + 1}  zoom {int((z['scale'] if z else 1) * 100)}%", fill=(255, 255, 0))
        tiles.append(frame)
    if seg: seg.close()
    sheet = Image.new("RGB", (sum(f.width for f in tiles) + 8 * (len(tiles) - 1), a.height), (20, 20, 24))
    x = 0
    for f in tiles: sheet.paste(f, (x, 0)); x += f.width + 8
    sheet.save(a.out)
    log(f"stills -> {a.out} ({len(tiles)} frames, cut is {total:.1f}s)")
    print(json.dumps({"out": a.out, "times": times, "zooms": [z["scale"] if z else 1.0 for z in zooms],
                      "camera": [f["camera"] for f in info] if info else None}))

def make_visible_dir(d: Path):
    """Create the output folder as a normal folder the editor can see in Finder / Explorer."""
    d.mkdir(parents=True, exist_ok=True)
    try: d.chmod(0o755)
    except OSError: pass
    if sys.platform == "darwin":                  # clear a Finder "hidden" flag if one was set
        subprocess.run(["chflags", "nohidden", str(d)], capture_output=True)
    elif sys.platform == "win32":
        subprocess.run(["attrib", "-h", str(d)], capture_output=True)

def default_timeline_dir(src: Path) -> Path:
    if src.parent.name.lower() in ("clips", "b-roll"):
        return src.parent.parent / "Timeline"
    return src.parent / "Timeline"

# ---------------------------------------------------------------- cli
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    t = sp.add_parser("transcribe"); t.add_argument("video"); t.add_argument("--out")
    t.add_argument("--model", default="small"); t.add_argument("--language", default="es")
    t.add_argument("--force", action="store_true")
    s = sp.add_parser("sentences"); s.add_argument("words")
    s.add_argument("--from", dest="from_", type=int); s.add_argument("--to", type=int)
    s.add_argument("--search"); s.add_argument("--window", type=float, default=60.0)
    s.add_argument("--top", type=int, default=5)
    s.add_argument("--words-at", help="print word/index pairs between two times, e.g. 8:55-9:10")
    f = sp.add_parser("from-srt"); f.add_argument("srt"); f.add_argument("video"); f.add_argument("--out", required=True)
    f.add_argument("--noise-db", type=float)
    e = sp.add_parser("export"); e.add_argument("plan"); e.add_argument("--out")
    e.add_argument("--no-silencedetect", action="store_true")
    e.add_argument("--editable", help="folder for the files the editor opens (default <Project>/Editable)")
    e.add_argument("--no-captions", action="store_true", help="skip rendering the animated captions clip")
    e.add_argument("--preview", action="store_true", help="also render a small MP4 with captions to check the cut")
    st = sp.add_parser("stills", help="finished-looking frames to approve before export")
    st.add_argument("plan"); st.add_argument("--out", required=True, help="PNG contact sheet")
    st.add_argument("--at", help="comma-separated times on the cut, in seconds (default: just after the first cuts)")
    st.add_argument("--count", type=int, default=6); st.add_argument("--height", type=int, default=640)
    st.add_argument("--no-silencedetect", action="store_true")
    a = p.parse_args()
    {"transcribe": cmd_transcribe, "sentences": cmd_sentences, "export": cmd_export,
     "from-srt": cmd_from_srt, "stills": cmd_stills}[a.cmd](a)

if __name__ == "__main__":
    main()
