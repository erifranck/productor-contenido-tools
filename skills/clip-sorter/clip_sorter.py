#!/usr/bin/env python3
"""
clip_sorter.py - local-first clip sorter for "Proyectos para Editores".
Works on macOS and Windows. Each computer has its own local inbox; Drive only
receives finished, sorted project folders.

  init     Create ~/.clip_sorter.json for this computer (inbox, staging, Drive path, machine name).
  scan     Transcribe (Whisper) + describe (local vision model) clips in the local inbox,
           group them by topic, match groups to projects already in Drive (using only the
           small transcript/description files, never downloading video), write plan.json.
  apply    After you fill in project names in plan.json: build each project locally in
           staging with the template folders, moving clips + transcripts + descriptions in.
  push     Copy staged projects into Drive (new -> InProgress, existing -> where it already is),
           verify every file by size, then clear the verified local copies.
  index    Transcribe + describe clips already inside a Drive project.
  assign   Move a whole project from InProgress to an editor's folder in Drive.
  status   Show inbox, staging and Drive projects.

Nothing is ever overwritten. A name clash gets the machine name appended.
"""
import argparse, glob, json, math, os, platform, re, shutil, string, sys, time
from collections import Counter
from pathlib import Path

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".webm", ".wav", ".mp3", ".m4a"}
INPROGRESS = "InProgress (Not Editor Selected)"
TEMPLATE = ["Clips", "B-Roll", "SFX", "Music", "Transcription", "Descriptions", "Animations", "Guion"]
EDITOR_RE = re.compile(r"^Proyectos?_(.+?)_editora?$", re.I)
# UTF-8 everywhere (Windows defaults to cp1252)
_rt, _wt = Path.read_text, Path.write_text
Path.read_text = lambda self, encoding="utf-8", errors=None, **kw: _rt(self, encoding=encoding, errors=errors, **kw)
Path.write_text = lambda self, data, encoding="utf-8", errors=None, **kw: _wt(self, data, encoding=encoding, errors=errors, **kw)
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8")
    except Exception: pass

CONFIG = Path.home() / ".clip_sorter.json"
DRIVE_FOLDER = "Proyectos para Editores"
# Must match the Notion "Video Projects" database options
STATE_UNASSIGNED, STATE_ASSIGNED = "Unassigned", "Assigned"      # also: "In review", "Done" (set in Notion)
RECORDED_ON = ["Windows PC", "Mac 1", "Mac 2"]

STOP = set("""a al algo algunos ante antes como con contra cual cuando de del desde donde
durante e el ella ellas ellos en entre era es esa ese eso esta este esto estos fue ha hay
la las le les lo los mas me mi mis mucho muy nada ni no nos o otra otro para pero poco por
porque que se sea ser si sin sobre son su sus tambien te tiene todo tu un una uno unos y ya
yo eh este pues bueno entonces vale okay ok asi aqui ahi alla bien va voy vamos hacer hace
the and to of a in is it that this for you with on be are was so just like i we they
más está estoy están estás también así aquí ahí allá qué cómo cuál dónde cuándo sí tú él mí
entonces porque solamente cosa cosas digo dice decir tengo tienes puede pueden hacer creo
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
    with open(out_dir / f"{stem}.srt", "w", encoding="utf-8") as f:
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


# ---------------------------------------------------------------- config
def find_drive_root():
    cands = []
    if platform.system() == "Darwin":
        for base in glob.glob(os.path.expanduser("~/Library/CloudStorage/GoogleDrive-*")):
            cands += [Path(base) / d / DRIVE_FOLDER for d in ("My Drive", "Mi unidad")]
    elif platform.system() == "Windows":
        for L in string.ascii_uppercase[3:]:
            cands += [Path(f"{L}:/") / d / DRIVE_FOLDER for d in ("My Drive", "Mi unidad")]
    return next((c for c in cands if c.is_dir()), None)

def load_config(path):
    if not path.exists(): sys.exit(f"No config at {path}. Run: clip_sorter.py init")
    c = json.loads(path.read_text())
    cfg = {k: Path(os.path.expanduser(c[k])) for k in ("inbox", "staging", "drive_root")}
    cfg["machine"] = c["machine"]
    cfg["recorded_on"] = c.get("recorded_on")
    cfg["work"] = cfg["staging"] / ".work"
    return cfg

def cmd_init(a):
    drive = Path(os.path.expanduser(a.drive_root)) if a.drive_root else find_drive_root()
    if not drive or not drive.is_dir():
        sys.exit("Could not find the Drive folder. Pass --drive-root \"<path to Proyectos para Editores>\"")
    c = {"inbox": a.inbox or str(Path.home() / "ClipInbox"),
         "staging": a.staging or str(Path.home() / "ClipStaging"),
         "drive_root": str(drive),
         "machine": a.machine or re.sub(r"[^A-Za-z0-9-]", "", platform.node().split(".")[0]).lower() or "pc",
         "recorded_on": a.recorded_on}
    for k in ("inbox", "staging"): Path(c[k]).mkdir(parents=True, exist_ok=True)
    a.config.write_text(json.dumps(c, ensure_ascii=False, indent=2))
    print(json.dumps(c, ensure_ascii=False, indent=2)); log(f"Saved {a.config}")

# ---------------------------------------------------------------- manifest (Notion-compatible)
def write_manifest(p: Path, cfg, status=None, editor=None, dry=False):
    """project.json mirrors the Notion 'Video Projects' row: name, folder_state, editor, recorded_on, clips, path."""
    f = p / "project.json"
    m = json.loads(f.read_text()) if f.exists() else {"name": p.name, "created": time.strftime("%Y-%m-%d"),
                                                       "folder_state": STATE_UNASSIGNED, "editor": None,
                                                       "recorded_on": []}
    if status: m["folder_state"] = status
    if editor is not None: m["editor"] = editor
    ro = cfg.get("recorded_on")
    if ro and ro not in m["recorded_on"]: m["recorded_on"].append(ro)
    m["clips"] = len([x for x in (p / "Clips").glob("*") if x.is_file()]) if (p / "Clips").exists() else 0
    m["path"] = str(p.relative_to(cfg["drive_root"])) if str(p).startswith(str(cfg["drive_root"])) else None
    m["updated"] = time.strftime("%Y-%m-%d %H:%M")
    if not dry: f.write_text(json.dumps(m, ensure_ascii=False, indent=2))
    return m

def find_project(cfg, name):
    return next(((s, p) for s, p in projects(cfg["drive_root"]) if p.name == name), None)

# ---------------------------------------------------------------- scan
def cmd_scan(cfg, a):
    root, work = cfg["inbox"], cfg["work"]
    clips = sorted(p for p in root.iterdir()
                   if p.is_file() and p.suffix.lower() in VIDEO_EXT and not p.name.startswith("."))
    if not clips:
        log(f"Inbox {root} is empty. Nothing to do."); return
    log(f"Found {len(clips)} clip(s) in {root}.")

    run, texts = None, {}
    for c in clips:
        txt = work / f"{c.stem}.txt"
        if txt.exists() and not a.retranscribe:
            texts[c.name] = txt.read_text(errors="ignore"); continue
        run = run or load_transcriber(a.model, a.language)
        log(f"Transcribing {c.name} ..."); t0 = time.time()
        texts[c.name] = write_transcript(run(c), c.stem, work)
        log(f"  done in {time.time() - t0:.0f}s")

    vis = {}
    if not a.no_vision:
        for c in clips:
            log(f"Looking at {c.name} ..."); t0 = time.time()
            v = vis[c.name] = analyze_visual(c, work, a)
            (work / f"{c.stem}.description.md").write_text(
                description_md(c.name, v.get("duration", 0), v["description"], v.get("shots", []), texts.get(c.name, "")))
            log(f"  {time.time() - t0:.0f}s  {v['description'][:140]}")

    names = list(texts)
    for n in names:
        if vis.get(n, {}).get("description"):
            texts[n] = (texts[n] + " " + vis[n]["description"]).strip()
    existing = projects(cfg["drive_root"])          # reads only .txt/.md/.json, never video
    docs = [tokens(texts[n]) for n in names] + [tokens(project_text(p)) for _, p in existing]
    vecs = tfidf(docs)
    cv, pv = vecs[:len(names)], vecs[len(names):]
    mtimes = {n: (root / n).stat().st_mtime for n in names}

    groups = []
    for i, n in enumerate(names):
        best, score = None, 0
        for g in groups:
            def pair(j):
                t = cos(cv[i], cv[j])
                v = vcos(vis.get(n, {}).get("embedding"), vis.get(names[j], {}).get("embedding"))
                if v is not None: t = max(t, (v - 0.6) / 0.3)
                return t + (0.15 if abs(mtimes[n] - mtimes[names[j]]) < a.session_gap * 60 else 0)
            s = max(pair(j) for j in g)
            if s > score: best, score = g, s
        if best is not None and score >= a.group_threshold: best.append(i)
        else: groups.append([i])

    plan = {"machine": cfg["machine"], "created": time.strftime("%Y-%m-%d %H:%M"), "groups": []}
    for gi, g in enumerate(groups, 1):
        centroid = Counter()
        for j in g:
            for t, x in cv[j].items(): centroid[t] += x / len(g)
        gemb = [vis[names[j]]["embedding"] for j in g if vis.get(names[j], {}).get("embedding")]
        match, mscore = None, 0
        for (stage, p), v in zip(existing, pv):
            s = cos(dict(centroid), v)
            pemb = project_embeddings(p)
            if gemb and pemb: s = max(s, (max(vcos(x, y) for x in gemb for y in pemb) - 0.6) / 0.3)
            if s > mscore: match, mscore = (stage, p), s
        entry = {"group": gi, "clips": [names[j] for j in g], "keywords": top_terms(dict(centroid)),
                 "preview": texts[names[g[0]]][:300],
                 "descriptions": {names[j]: vis.get(names[j], {}).get("description", "") for j in g},
                 "suggested_existing": None, "project": None, "is_new": None}
        if match and mscore >= a.match_threshold:
            entry["suggested_existing"] = {"stage": match[0], "project": match[1].name, "score": round(mscore, 3)}
        plan["groups"].append(entry)

    out = work / "plan.json"
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    log(f"\nPlan written to {out}. Fill in 'project' (and 'is_new') per group, then run: apply")

# ---------------------------------------------------------------- apply (local)
def move_interface_audio(report: Path, p: Path, dry):
    """A clip synced by audio_match.py: bring its interface recording along into Clips/Interface/."""
    if not report.exists(): return
    try: src = Path(json.loads(report.read_text()).get("interface_path") or "")
    except (OSError, ValueError): return
    if src.is_file(): safe_move(src, p / "Clips" / "Interface", dry)
    elif src.name and not (p / "Clips" / "Interface" / src.name).exists():
        log(f"  {src.name} (interface audio) was already moved with another project")

def cmd_apply(cfg, a):
    work = cfg["work"]
    plan = json.loads((work / "plan.json").read_text())
    missing = [g["group"] for g in plan["groups"] if not g.get("project")]
    if missing: sys.exit(f"Groups without a project name: {missing}. Nothing moved.")
    for g in plan["groups"]:
        name = g["project"].strip()
        if not find_project(cfg, name) and not g.get("is_new") and not (cfg["staging"] / name).exists():
            sys.exit(f"'{name}' is not an existing project and is_new is not true (group {g['group']}). Nothing moved.")
    for g in plan["groups"]:
        name = g["project"].strip()
        p = cfg["staging"] / name
        log(f"Group {g['group']} -> staging/{name}" + (" (exists in Drive, will merge on push)" if find_project(cfg, name) else " (new)"))
        ensure_template(p, a.dry_run)
        for clip in g["clips"]:
            src = cfg["inbox"] / clip
            if not src.exists(): log(f"  skip {clip} (not in inbox)"); continue
            safe_move(src, p / "Clips", a.dry_run)
            move_interface_audio(work / (Path(clip).stem + ".audiomatch.json"), p, a.dry_run)
            for ext, sub in ((".txt", "Transcription"), (".srt", "Transcription"),
                             (".description.md", "Descriptions"), (".vision.json", "Descriptions"),
                             (".audiomatch.json", "Descriptions")):
                t = work / (Path(clip).stem + ext)
                if t.exists(): safe_move(t, p / sub, a.dry_run)
    if not a.dry_run:
        (work / "plan.json").rename(work / f"plan-applied-{time.strftime('%Y%m%d-%H%M%S')}.json")
    log("Done. Review staging, then run: push" if not a.dry_run else "Dry run only, nothing moved.")

# ---------------------------------------------------------------- push (staging -> Drive)
def cmd_push(cfg, a):
    staged = [p for p in sorted(cfg["staging"].iterdir()) if p.is_dir() and not p.name.startswith(".")]
    if a.project: staged = [p for p in staged if p.name == a.project]
    if not staged: log("Nothing staged."); return
    for sp in staged:
        hit = find_project(cfg, sp.name)
        dst = hit[1] if hit else cfg["drive_root"] / INPROGRESS / sp.name
        log(f"{sp.name} -> {dst.relative_to(cfg['drive_root'])}" + (" (merge)" if hit else " (new)"))
        ensure_template(dst, a.dry_run)
        ok, total = [], 0
        # a clip whose name already exists in Drive with different content gets the machine
        # name appended; its transcript/description files get the same new stem
        rename = {}
        for c in (sp / "Clips").glob("*") if (sp / "Clips").exists() else []:
            if not c.is_file(): continue                    # Clips/Interface/ (audio_match.py)
            t = dst / "Clips" / c.name
            if t.exists() and t.stat().st_size != c.stat().st_size:
                new = f"{c.stem}_{cfg['machine']}"
                while (dst / "Clips" / f"{new}{c.suffix}").exists(): new += "_"
                rename[c.stem] = new
        for f in sorted(x for x in sp.rglob("*") if x.is_file()):
            rel = f.relative_to(sp)
            if rel.name == "project.json": continue
            stem, _, tail = rel.name.partition(".")
            target = dst / rel.parent / (rename[stem] + "." + tail if stem in rename else rel.name)
            if target.exists():
                if target.stat().st_size == f.stat().st_size:
                    log(f"  same file already in Drive: {rel}"); ok.append(f); continue
                target = unique_dest(target.with_name(f"{target.stem}_{cfg['machine']}{target.suffix}"))
            total += f.stat().st_size
            log(("  [dry] " if a.dry_run else "  ") + f"copy {rel} -> {target.relative_to(dst)}")
            if a.dry_run: continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            if target.stat().st_size == f.stat().st_size: ok.append(f)
            else: log(f"  SIZE MISMATCH for {rel}; keeping local copy")
        if a.dry_run: continue
        ed = hit[0] if hit and hit[0] != "InProgress" else None
        m = write_manifest(dst, cfg, status=STATE_ASSIGNED if ed else None, editor=ed)
        log(f"  copied {total / 1e6:.1f} MB; manifest: folder_state={m['folder_state']} clips={m['clips']}")
        if a.keep_local: continue
        for f in ok: f.unlink()
        for d in sorted((x for x in sp.rglob("*") if x.is_dir()), key=lambda x: -len(x.parts)):
            if not any(d.iterdir()): d.rmdir()
        if sp.exists() and not any(sp.iterdir()): sp.rmdir()
        log("  local staging cleared" if not sp.exists() else "  some local files kept (see above)")
    log("Drive for desktop will upload in the background.")

# ---------------------------------------------------------------- index existing Drive project
def cmd_index(cfg, a):
    hit = find_project(cfg, a.project)
    if not hit: sys.exit(f"No project named '{a.project}'.")
    p = hit[1]; ensure_template(p, False)
    out, desc = p / "Transcription", p / "Descriptions"
    a.context = p.name; run = None
    for c in sorted((p / "Clips").iterdir()):
        if not (c.is_file() and c.suffix.lower() in VIDEO_EXT): continue
        log(c.name)
        if not (out / f"{c.stem}.txt").exists():
            run = run or load_transcriber(a.model, a.language)
            write_transcript(run(c), c.stem, out)
        if not a.no_vision:
            v = analyze_visual(c, desc, a)
            tr = (out / f"{c.stem}.txt").read_text(errors="ignore") if (out / f"{c.stem}.txt").exists() else ""
            (desc / f"{c.stem}.description.md").write_text(
                description_md(c.name, v.get("duration", 0), v["description"], v.get("shots", []), tr))
    write_manifest(p, cfg, status=STATE_ASSIGNED if hit[0] != "InProgress" else None,
                   editor=hit[0] if hit[0] != "InProgress" else None)

# ---------------------------------------------------------------- assign / status
def cmd_assign(cfg, a):
    root = cfg["drive_root"]; st = stages(root)
    editor = next((k for k in st if k.lower() == a.editor.lower()), None)
    if not editor or editor == "InProgress":
        sys.exit(f"Unknown editor '{a.editor}'. Known: {[k for k in st if k != 'InProgress']}")
    src = root / INPROGRESS / a.project
    if not src.is_dir(): sys.exit(f"'{a.project}' is not in {INPROGRESS}.")
    dst = st[editor] / a.project
    if dst.exists(): sys.exit(f"{dst} already exists. Nothing moved.")
    log(("[dry] " if a.dry_run else "") + f"move project '{a.project}' -> {st[editor].name}/")
    if not a.dry_run:
        shutil.move(str(src), str(dst)); write_manifest(dst, cfg, status=STATE_ASSIGNED, editor=editor)

def cmd_status(cfg, a):
    rows = []
    for stage, p in projects(cfg["drive_root"]):
        n = len([f for f in (p / "Clips").glob("*") if f.is_file()]) if (p / "Clips").exists() else 0
        rows.append({"stage": stage, "project": p.name, "clips": n,
                     "transcripts": len(list((p / "Transcription").glob("*.txt"))),
                     "descriptions": len(list((p / "Descriptions").glob("*.description.md"))),
                     "missing_folders": [s for s in TEMPLATE if not (p / s).exists()]})
    inbox = [f.name for f in cfg["inbox"].iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXT]
    staged = [p.name for p in cfg["staging"].iterdir() if p.is_dir() and not p.name.startswith(".")]
    print(json.dumps({"machine": cfg["machine"], "inbox": inbox, "staged": staged, "drive_projects": rows},
                     ensure_ascii=False, indent=2))

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=CONFIG)
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("init")
    s.add_argument("--inbox"); s.add_argument("--staging"); s.add_argument("--drive-root"); s.add_argument("--machine")
    s.add_argument("--recorded-on", required=True, choices=RECORDED_ON, help="Notion 'Recorded on' value for this computer")
    def ai(s):
        s.add_argument("--model", default="small", help="Whisper: tiny/base/small/medium/large-v3")
        s.add_argument("--language", default="es")
        s.add_argument("--vision-model", default="qwen2.5vl:7b", help="Ollama vision model ('' to skip)")
        s.add_argument("--no-vision", action="store_true")
        s.add_argument("--retranscribe", action="store_true")
    s = sp.add_parser("scan"); ai(s)
    s.add_argument("--group-threshold", type=float, default=0.18)
    s.add_argument("--match-threshold", type=float, default=0.15)
    s.add_argument("--session-gap", type=float, default=30, help="minutes; clips recorded this close get a grouping bonus")
    s = sp.add_parser("index"); s.add_argument("project"); ai(s)
    s = sp.add_parser("apply"); s.add_argument("--dry-run", action="store_true")
    s = sp.add_parser("push"); s.add_argument("project", nargs="?"); s.add_argument("--dry-run", action="store_true")
    s.add_argument("--keep-local", action="store_true")
    s = sp.add_parser("assign"); s.add_argument("project"); s.add_argument("editor"); s.add_argument("--dry-run", action="store_true")
    sp.add_parser("status")
    a = ap.parse_args()
    if a.cmd == "init": return cmd_init(a)
    cfg = load_config(a.config)
    for k in ("inbox", "staging", "work"): cfg[k].mkdir(parents=True, exist_ok=True)
    if not cfg["drive_root"].is_dir(): sys.exit(f"Drive folder not found: {cfg['drive_root']}")
    {"scan": cmd_scan, "index": cmd_index, "apply": cmd_apply, "push": cmd_push,
     "assign": cmd_assign, "status": cmd_status}[a.cmd](cfg, a)

if __name__ == "__main__":
    main()
