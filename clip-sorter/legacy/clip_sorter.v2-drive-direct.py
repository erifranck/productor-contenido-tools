#!/usr/bin/env python3
"""
clip_sorter.py - sort raw clips into projects for "Proyectos para Editores".

Runs on your computer, against the Google Drive for desktop sync folder.
Nothing is ever deleted or overwritten. Moves only happen in `apply` and `assign`.

  scan    Transcribe loose videos in the drop folder with local Whisper,
          group them by topic, match groups to existing projects,
          and write plan.json for you to review.
  apply   Read plan.json (after you fill in names for new projects),
          create project folders from the template, move clips into Clips/
          and transcripts into Transcription/, descriptions into Descriptions/.
  index   Transcribe + describe clips already inside a project (so new clips can match it).
  assign  Move a whole project from InProgress to an editor's folder.
  status  Show every project and which stage it is in.

Example:
  python3 clip_sorter.py --root "~/Library/CloudStorage/GoogleDrive-XXX/My Drive/Proyectos para Editores" scan
"""
import argparse, json, math, os, re, shutil, sys, time
from collections import Counter
from pathlib import Path

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".webm", ".wav", ".mp3", ".m4a"}
INPROGRESS = "InProgress (Not Editor Selected)"
TEMPLATE = ["Clips", "B-Roll", "SFX", "Music", "Transcription", "Descriptions", "Animations", "Guion"]
EDITOR_RE = re.compile(r"^Proyectos?_(.+?)_editora?$", re.I)
WORK = ".clip_sorter"          # hidden staging folder inside the drop folder

STOP = set("""a al algo algunos ante antes como con contra cual cuando de del desde donde
durante e el ella ellas ellos en entre era es esa ese eso esta este esto estos fue ha hay
la las le les lo los mas me mi mis mucho muy nada ni no nos o otra otro para pero poco por
porque que se sea ser si sin sobre son su sus tambien te tiene todo tu un una uno unos y ya
yo eh este pues bueno entonces vale okay ok asi aqui ahi alla bien va voy vamos hacer hace
the and to of a in is it that this for you with on be are was so just like i we they
""".split())

# ---------------------------------------------------------------- helpers
def log(*a): print(*a, file=sys.stderr, flush=True)

def tokens(text):
    words = re.findall(r"[a-záéíóúñü0-9]+", text.lower())
    return [w for w in words if len(w) > 2 and w not in STOP]

def tfidf(docs):
    df = Counter(t for d in docs for t in set(d))
    n = len(docs)
    vecs = []
    for d in docs:
        tf = Counter(d)
        v = {t: (c / max(len(d), 1)) * math.log((1 + n) / (1 + df[t]) + 1) for t, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        vecs.append({t: x / norm for t, x in v.items()})
    return vecs

def cos(a, b):
    if len(a) > len(b): a, b = b, a
    return sum(x * b.get(t, 0) for t, x in a.items())

def top_terms(vec, k=8):
    return [t for t, _ in sorted(vec.items(), key=lambda kv: -kv[1])[:k]]

def unique_dest(path: Path) -> Path:
    if not path.exists(): return path
    i = 2
    while True:
        p = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not p.exists(): return p
        i += 1

def safe_move(src: Path, dst_dir: Path, dry):
    dst = unique_dest(dst_dir / src.name)
    log(("  [dry] " if dry else "  ") + f"move {src.name} -> {dst_dir.parent.name}/{dst_dir.name}/")
    if not dry:
        dst_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
    return dst

# ---------------------------------------------------------------- layout
def stages(root: Path):
    """Return {stage_name: folder} for InProgress and every editor folder."""
    out = {"InProgress": root / INPROGRESS}
    for d in sorted(root.iterdir()):
        if d.is_dir():
            m = EDITOR_RE.match(d.name)
            if m: out[m.group(1)] = d
    return out

def projects(root: Path):
    """[(stage, project_dir)] for every project folder."""
    res = []
    for stage, folder in stages(root).items():
        if folder.exists():
            for p in sorted(folder.iterdir()):
                if p.is_dir() and not p.name.startswith("."):
                    res.append((stage, p))
    return res

def project_text(p: Path):
    """Text that describes an existing project: its name + any transcripts/guion."""
    parts = [p.name.replace("_", " ")] * 3
    for sub in ("Transcription", "Descriptions", "Guion"):
        d = p / sub
        if d.exists():
            for f in [*d.glob("*.txt"), *d.glob("*.md")]:
                try: parts.append(f.read_text(errors="ignore")[:20000])
                except OSError: pass
    return " ".join(parts)

def project_embeddings(p: Path):
    out = []
    for f in [*(p / "Descriptions").glob("*.vision.json"), *(p / "Transcription").glob("*.vision.json")]:
        if True:
            try:
                e = json.loads(f.read_text()).get("embedding")
                if e: out.append(e)
            except (OSError, ValueError): pass
    return out

def ensure_template(p: Path, dry):
    for sub in TEMPLATE:
        if not (p / sub).exists():
            log(("  [dry] " if dry else "  ") + f"mkdir {p.name}/{sub}")
            if not dry: (p / sub).mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- whisper
def load_transcriber(model_name, language):
    try:
        from faster_whisper import WhisperModel
        m = WhisperModel(model_name, device="auto", compute_type="auto")
        def run(path):
            segs, _ = m.transcribe(str(path), language=language, vad_filter=True)
            return [(s.start, s.end, s.text.strip()) for s in segs]
        log(f"Using faster-whisper ({model_name})")
        return run
    except ImportError:
        pass
    try:
        import whisper
        m = whisper.load_model(model_name)
        def run(path):
            r = m.transcribe(str(path), language=language, fp16=False)
            return [(s["start"], s["end"], s["text"].strip()) for s in r["segments"]]
        log(f"Using openai-whisper ({model_name})")
        return run
    except ImportError:
        sys.exit("Whisper not found. Install one:  pip install faster-whisper   (or)   pip install openai-whisper")

def srt_time(t):
    h, r = divmod(int(t * 1000), 3600000); m, r = divmod(r, 60000); s, ms = divmod(r, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def write_transcript(segs, stem, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    text = " ".join(s[2] for s in segs)
    (out_dir / f"{stem}.txt").write_text(text + "\n")
    with open(out_dir / f"{stem}.srt", "w") as f:
        for i, (a, b, t) in enumerate(segs, 1):
            f.write(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{t}\n\n")
    return text


# ---------------------------------------------------------------- vision (local, optional)
def extract_frames(path: Path, n=6, size=512):
    """Grab n evenly spaced frames as JPEG bytes using PyAV (installed with faster-whisper)."""
    import av, io
    out = []
    with av.open(str(path)) as c:
        vs = c.streams.video[0]
        dur = float(c.duration / av.time_base) if c.duration else 0
        for k in range(n):
            t = dur * (k + 0.5) / n
            c.seek(int(t / vs.time_base), stream=vs, any_frame=False)
            for fr in c.decode(vs):
                img = fr.to_image(); img.thumbnail((size, size))
                b = io.BytesIO(); img.save(b, "JPEG", quality=85); out.append((t, b.getvalue()))
                break
    return out, dur

def ollama(model, prompt, images, host="http://localhost:11434"):
    import base64, urllib.request
    body = json.dumps({"model": model, "stream": False, "options": {"temperature": 0.2},
                       "prompt": prompt, "images": [base64.b64encode(f).decode() for f in images]}).encode()
    req = urllib.request.Request(f"{host}/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read())["response"].strip()

REFUSAL = re.compile(r"(lo siento|no puedo|i'm sorry|i cannot|can't help)", re.I)

def describe_frames(frames, model, context=""):
    """One caption per sampled frame (timestamped shot list), then a text-only summary built
    from those captions. Small models refuse multi-image prompts, so every image call has 1 frame."""
    hint = f" Context: this clip belongs to a video project called '{context}'." if context else ""
    shots = []
    for t, f in frames:
        cap = ""
        for _ in range(2):
            cap = ollama(model, ("Describe this video frame in one short sentence for a video editor: subject, "
                                 "action, framing (close-up/wide/top-down), any readable text. "
                                 "Only state what is clearly visible. Answer in Spanish."), [f])
            if not REFUSAL.search(cap): break
        shots.append({"t": round(t, 1), "caption": "" if REFUSAL.search(cap) else cap})
    caps = "\n".join(f"- {s['t']}s: {s['caption']}" for s in shots if s["caption"])
    summary = ""
    if caps:
        summary = ollama(model, ("These are captions of frames from one short video clip, in order:\n" + caps +
                                 "\nWrite a 1-2 sentence summary of what the clip shows overall, using only what the captions say. "
                                 "Answer in Spanish."), [])
        if REFUSAL.search(summary): summary = ""
    return summary, shots

def description_md(clip_name, dur, summary, shots, transcript=""):
    lines = [f"# {clip_name}", "", f"Duración: {dur:.1f} s", "", "## Resumen", summary or "(sin descripción)", "",
             "## Planos (timestamp → qué se ve)"]
    lines += [f"- {int(s['t'] // 60):02}:{s['t'] % 60:04.1f} — {s['caption']}" for s in shots]
    lines += ["", "## Audio", (transcript.strip() or "(sin diálogo: apto para voz en off)")[:2000], ""]
    return "\n".join(lines)

_CLIP = None
def clip_embed(frames):
    """Mean CLIP image embedding (normalized) if open_clip is installed, else None."""
    global _CLIP
    try:
        import open_clip, torch, io
        from PIL import Image
    except ImportError:
        return None
    if _CLIP is None:
        m, _, pre = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
        _CLIP = (m.eval(), pre)
    m, pre = _CLIP
    with torch.no_grad():
        x = torch.stack([pre(Image.open(io.BytesIO(f)).convert("RGB")) for f in frames])
        e = m.encode_image(x); e = e / e.norm(dim=-1, keepdim=True); e = e.mean(0)
        return (e / e.norm()).tolist()

def vcos(a, b):
    return sum(x * y for x, y in zip(a, b)) if a and b else None

def analyze_visual(path: Path, work: Path, a):
    """Cache description + embedding in work/<stem>.vision.json."""
    cache = work / f"{path.stem}.vision.json"
    if cache.exists() and not a.retranscribe:
        return json.loads(cache.read_text())
    if path.suffix.lower() in {".wav", ".mp3", ".m4a"}:
        return {"description": "", "shots": [], "duration": 0, "embedding": None}
    frames, dur = extract_frames(path)
    res = {"description": "", "shots": [], "duration": dur, "embedding": None}
    if a.vision_model:
        try: res["description"], res["shots"] = describe_frames(frames, a.vision_model, getattr(a, "context", ""))
        except Exception as e: log(f"  vision model failed ({e}); is Ollama running?")
    res["embedding"] = clip_embed([f for _, f in frames])
    work.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(res, ensure_ascii=False))
    return res

# ---------------------------------------------------------------- scan
def cmd_scan(root: Path, a):
    work = root / WORK / "transcripts"
    clips = sorted(p for p in root.iterdir()
                   if p.is_file() and p.suffix.lower() in VIDEO_EXT and not p.name.startswith("."))
    if not clips:
        log("No loose clips in the drop folder. Nothing to do."); return
    log(f"Found {len(clips)} new clip(s).")

    run = None
    texts = {}
    for c in clips:
        txt = work / f"{c.stem}.txt"
        if txt.exists() and not a.retranscribe:
            texts[c.name] = txt.read_text(errors="ignore"); continue
        run = run or load_transcriber(a.model, a.language)
        log(f"Transcribing {c.name} ...")
        t0 = time.time()
        texts[c.name] = write_transcript(run(c), c.stem, work)
        log(f"  done in {time.time() - t0:.0f}s")

    vis = {}
    if not a.no_vision:
        for c in clips:
            log(f"Looking at {c.name} ...")
            vis[c.name] = analyze_visual(c, work, a)
            if vis[c.name]["description"]: log("  " + vis[c.name]["description"][:160])
            v = vis[c.name]
            (work / f"{c.stem}.description.md").write_text(
                description_md(c.name, v.get("duration", 0), v["description"], v.get("shots", []), texts.get(c.name, "")))

    # --- group clips: text (transcript + visual description) TF-IDF, CLIP image similarity,
    #     and a small bonus for clips recorded in the same session
    names = list(texts)
    for n in names:
        if n in vis and vis[n]["description"]:
            texts[n] = (texts[n] + " " + vis[n]["description"]).strip()
    existing = projects(root)
    docs = [tokens(texts[n]) for n in names] + [tokens(project_text(p)) for _, p in existing]
    vecs = tfidf(docs)
    cv, pv = vecs[:len(names)], vecs[len(names):]
    mtimes = {n: (root / n).stat().st_mtime for n in names}

    groups = []   # each: list of indices
    for i, n in enumerate(names):
        best, score = None, 0
        for g in groups:
            def pair(j):
                t = cos(cv[i], cv[j])
                v = vcos(vis.get(n, {}).get("embedding"), vis.get(names[j], {}).get("embedding"))
                if v is not None:   # CLIP sim ~0.6 unrelated, ~0.9 same scene -> map to 0..1
                    t = max(t, (v - 0.6) / 0.3)
                return t + (0.15 if abs(mtimes[n] - mtimes[names[j]]) < a.session_gap * 60 else 0)
            s = max(pair(j) for j in g)
            if s > score: best, score = g, s
        if best is not None and score >= a.group_threshold: best.append(i)
        else: groups.append([i])

    plan = {"root": str(root), "created": time.strftime("%Y-%m-%d %H:%M"), "groups": []}
    for gi, g in enumerate(groups, 1):
        centroid = Counter()
        for j in g:
            for t, x in cv[j].items(): centroid[t] += x / len(g)
        gemb = [vis[names[j]]["embedding"] for j in g if vis.get(names[j], {}).get("embedding")]
        match, mscore = None, 0
        for (stage, p), v in zip(existing, pv):
            s = cos(dict(centroid), v)
            pemb = project_embeddings(p)
            if gemb and pemb:
                best = max(vcos(x, y) for x in gemb for y in pemb)
                s = max(s, (best - 0.6) / 0.3)
            if s > mscore: match, mscore = (stage, p), s
        entry = {
            "group": gi,
            "clips": [names[j] for j in g],
            "keywords": top_terms(dict(centroid)),
            "preview": texts[names[g[0]]][:300],
            "descriptions": {names[j]: vis.get(names[j], {}).get("description", "") for j in g},
            "suggested_existing": None,
            "project": None,       # <-- fill in: existing project folder name, or a NEW name
            "is_new": None,        # <-- true if this creates a new project
        }
        if match and mscore >= a.match_threshold:
            entry["suggested_existing"] = {"stage": match[0], "project": match[1].name, "score": round(mscore, 3)}
        plan["groups"].append(entry)

    out = root / WORK / "plan.json"
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    log(f"\nPlan written to {out}\nFill in 'project' (and 'is_new') for each group, then run: apply")

# ---------------------------------------------------------------- apply
def cmd_apply(root: Path, a):
    plan = json.loads((root / WORK / "plan.json").read_text())
    work = root / WORK / "transcripts"
    by_name = {p.name: (s, p) for s, p in projects(root)}
    missing = [g["group"] for g in plan["groups"] if not g.get("project")]
    if missing: sys.exit(f"Groups without a project name: {missing}. Nothing moved.")
    for g in plan["groups"]:
        name = g["project"].strip()
        if name in by_name:
            stage, p = by_name[name]
            log(f"Group {g['group']} -> existing project '{name}' ({stage})")
        else:
            if not g.get("is_new"):
                sys.exit(f"'{name}' is not an existing project and is_new is not true (group {g['group']}). Nothing more moved.")
            p = root / INPROGRESS / name
            log(f"Group {g['group']} -> NEW project '{name}' in {INPROGRESS}")
        ensure_template(p, a.dry_run)
        for clip in g["clips"]:
            src = root / clip
            if not src.exists(): log(f"  skip {clip} (not in drop folder anymore)"); continue
            safe_move(src, p / "Clips", a.dry_run)
            for ext, sub in ((".txt", "Transcription"), (".srt", "Transcription"),
                             (".description.md", "Descriptions"), (".vision.json", "Descriptions")):
                t = work / (Path(clip).stem + ext)
                if t.exists(): safe_move(t, p / sub, a.dry_run)
    if not a.dry_run:
        (root / WORK / "plan.json").rename(root / WORK / f"plan-applied-{time.strftime('%Y%m%d-%H%M%S')}.json")
    log("Done." if not a.dry_run else "Dry run only, nothing moved.")

# ---------------------------------------------------------------- index existing project
def cmd_index(root: Path, a):
    """Transcribe + describe clips already inside a project, writing into its Transcription/."""
    hit = [(s, p) for s, p in projects(root) if p.name == a.project]
    if not hit: sys.exit(f"No project named '{a.project}'.")
    p = hit[0][1]
    ensure_template(p, False)
    out, desc = p / "Transcription", p / "Descriptions"
    a.context = p.name
    run = None
    for c in sorted((p / "Clips").iterdir()):
        if not (c.is_file() and c.suffix.lower() in VIDEO_EXT): continue
        log(f"{c.name}")
        if not (out / f"{c.stem}.txt").exists():
            run = run or load_transcriber(a.model, a.language)
            write_transcript(run(c), c.stem, out)
        if not a.no_vision:
            v = analyze_visual(c, desc, a)
            tr = (out / f"{c.stem}.txt").read_text(errors="ignore") if (out / f"{c.stem}.txt").exists() else ""
            (desc / f"{c.stem}.description.md").write_text(
                description_md(c.name, v.get("duration", 0), v["description"], v.get("shots", []), tr))

# ---------------------------------------------------------------- assign / status
def cmd_assign(root: Path, a):
    st = stages(root)
    editor = next((k for k in st if k.lower() == a.editor.lower()), None)
    if not editor or editor == "InProgress":
        sys.exit(f"Unknown editor '{a.editor}'. Known: {[k for k in st if k != 'InProgress']}")
    src = root / INPROGRESS / a.project
    if not src.is_dir(): sys.exit(f"'{a.project}' is not in {INPROGRESS}.")
    dst = st[editor] / a.project
    if dst.exists(): sys.exit(f"{dst} already exists. Nothing moved.")
    log(("[dry] " if a.dry_run else "") + f"move project '{a.project}' -> {st[editor].name}/")
    if not a.dry_run: shutil.move(str(src), str(dst))

def cmd_status(root: Path, a):
    rows = []
    for stage, p in projects(root):
        n = len([f for f in (p / "Clips").glob("*") if f.is_file()]) if (p / "Clips").exists() else 0
        t = len(list((p / "Transcription").glob("*.txt"))) if (p / "Transcription").exists() else 0
        miss = [s for s in TEMPLATE if not (p / s).exists()]
        rows.append({"stage": stage, "project": p.name, "clips": n, "transcripts": t, "missing_folders": miss})
    loose = [f.name for f in root.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXT]
    print(json.dumps({"loose_clips": loose, "projects": rows}, ensure_ascii=False, indent=2))

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True, help="Local path of 'Proyectos para Editores' (Drive for desktop)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("scan")
    s.add_argument("--model", default="small", help="Whisper model: tiny/base/small/medium/large-v3")
    s.add_argument("--language", default="es")
    s.add_argument("--retranscribe", action="store_true")
    s.add_argument("--group-threshold", type=float, default=0.18)
    s.add_argument("--match-threshold", type=float, default=0.15)
    s.add_argument("--vision-model", default="qwen2.5vl:7b", help="Ollama vision model for clip descriptions ('' to skip)")
    s.add_argument("--no-vision", action="store_true", help="transcripts only")
    s.add_argument("--session-gap", type=float, default=30, help="minutes; clips recorded this close get a grouping bonus")
    s = sp.add_parser("index", help="transcribe + describe clips already in a project")
    s.add_argument("project"); s.add_argument("--model", default="small"); s.add_argument("--language", default="es")
    s.add_argument("--vision-model", default="qwen2.5vl:7b"); s.add_argument("--no-vision", action="store_true")
    s.add_argument("--retranscribe", action="store_true")
    s = sp.add_parser("apply"); s.add_argument("--dry-run", action="store_true")
    s = sp.add_parser("assign"); s.add_argument("project"); s.add_argument("editor"); s.add_argument("--dry-run", action="store_true")
    sp.add_parser("status")
    a = ap.parse_args()
    root = Path(os.path.expanduser(a.root)).resolve()
    if not root.is_dir(): sys.exit(f"Not a folder: {root}")
    {"scan": cmd_scan, "index": cmd_index, "apply": cmd_apply, "assign": cmd_assign, "status": cmd_status}[a.cmd](root, a)

if __name__ == "__main__":
    main()
