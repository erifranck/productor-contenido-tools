#!/usr/bin/env python3
"""
review.py - review and correct Whisper transcripts and vision descriptions next to the video.

Runs on macOS and Windows with plain Python 3.9+ (no packages needed). It starts a small web
server on this computer only (127.0.0.1) and opens the page in your browser.

  python review.py                       # projects from ~/.clip_sorter.json (staging + Drive)
  python review.py "<project folder>"    # one project (a folder that has Clips/)
  python review.py "<any folder>"        # every project found inside it (2 levels deep)

Options: --port 8765   --no-browser

What it edits (same formats clip_sorter.py writes):
  Transcription/<clip>.srt   timings kept to the millisecond unless you change them
  Transcription/<clip>.txt   rebuilt from the SRT text
  Descriptions/<clip>.vision.json      summary + shots (embedding left untouched)
  Descriptions/<clip>.description.md   rebuilt in the same layout
The first save of each file copies the untouched Whisper/vision version to a hidden
.originals/ folder next to it. Review status lives in <project>/.review.json.

The "Animaciones" button opens the caption animation editor: it lists the caption styles and
saved presets (captions.py, caption_presets/*.json), edits their knobs with a live preview, and
saves presets. It needs captions.py next to this file (or in ../captions/) and Pillow.
"""
import argparse, hashlib, json, mimetypes, os, re, shutil, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".webm", ".wav", ".mp3", ".m4a"}
CONFIG = Path.home() / ".clip_sorter.json"
CACHE = Path.home() / ".clip_review_cache"
INPROGRESS = "InProgress (Not Editor Selected)"
EDITOR_RE = re.compile(r"^Proyectos?_(.+?)_editora?$", re.I)
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8")
    except Exception: pass

def log(*a): print(*a, file=sys.stderr, flush=True)
def rd(p: Path): return p.read_text(encoding="utf-8", errors="replace")

def wr(p: Path, text: str):
    """Atomic write: never leaves a half-written file in Drive."""
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:   # works on Python 3.9 (macOS)
        fh.write(text)
    os.replace(tmp, p)

def backup(p: Path):
    if p.exists():
        d = p.parent / ".originals"; d.mkdir(exist_ok=True)
        if not (d / p.name).exists(): shutil.copy2(p, d / p.name)

# ---------------------------------------------------------------- SRT (same as clip_sorter.py)
TIME_RE = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{1,3})")

def to_ms(h, m, s, ms): return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms.ljust(3, "0"))

def srt_time(ms):
    ms = max(0, int(round(ms)))
    h, r = divmod(ms, 3600000); m, r = divmod(r, 60000); s, r = divmod(r, 1000)
    return f"{h:02}:{m:02}:{s:02},{r:03}"

def parse_srt(text):
    segs = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\ufeff", "").strip()):
        lines = block.split("\n")
        for i, line in enumerate(lines):
            m = TIME_RE.search(line)
            if m:
                g = m.groups()
                segs.append({"start": to_ms(*g[:4]), "end": to_ms(*g[4:]), "text": "\n".join(lines[i + 1:]).strip()})
                break
    return segs

def write_srt(segs):
    return "".join(f"{i}\n{srt_time(s['start'])} --> {srt_time(s['end'])}\n{s['text'].strip()}\n\n"
                   for i, s in enumerate(segs, 1))

# ---------------------------------------------------------------- description (same layout as clip_sorter.py)
def description_md(clip_name, dur, summary, shots, transcript=""):
    lines = [f"# {clip_name}", "", f"Duración: {dur:.1f} s", "", "## Resumen", summary or "(sin descripción)", "",
             "## Planos (timestamp → qué se ve)"]
    lines += [f"- {int(s['t'] // 60):02}:{s['t'] % 60:04.1f} — {s['caption']}" for s in shots]
    lines += ["", "## Audio", (transcript.strip() or "(sin diálogo: apto para voz en off)")[:2000], ""]
    return "\n".join(lines)

def parse_description_md(text):
    """Fallback when there is no .vision.json: read summary, shots and duration back from the .md."""
    dur = re.search(r"Duración:\s*([\d.]+)", text)
    summ = re.search(r"## Resumen\n(.*?)\n\n## ", text, re.S)
    shots = [{"t": int(m.group(1)) * 60 + float(m.group(2)), "caption": m.group(3).strip()}
             for m in re.finditer(r"^- (\d+):([\d.]+) — (.*)$", text, re.M)]
    s = summ.group(1).strip() if summ else ""
    return {"description": "" if s == "(sin descripción)" else s, "shots": shots, "duration": float(dur.group(1)) if dur else 0}

# ---------------------------------------------------------------- projects
def roots_from_args(paths):
    if paths: return [Path(os.path.expanduser(p)).resolve() for p in paths]
    if not CONFIG.exists():
        sys.exit(f"No folder given and no {CONFIG}. Run:  python review.py \"<project or Drive folder>\"")
    c = json.loads(CONFIG.read_text(encoding="utf-8"))
    return [Path(os.path.expanduser(c[k])).resolve() for k in ("staging", "drive_root") if c.get(k)]

def find_projects(roots):
    out = []
    def stage_of(p: Path):
        m = EDITOR_RE.match(p.parent.name)
        return m.group(1) if m else ("InProgress" if p.parent.name == INPROGRESS else p.parent.name)
    for r in roots:
        if not r.is_dir(): continue
        if (r / "Clips").is_dir(): out.append((stage_of(r), r)); continue
        for a in sorted(r.iterdir()):
            if not a.is_dir() or a.name.startswith("."): continue
            if (a / "Clips").is_dir(): out.append(("Staging" if r.name == "ClipStaging" else r.name, a)); continue
            try:
                for b in sorted(a.iterdir()):
                    if b.is_dir() and not b.name.startswith(".") and (b / "Clips").is_dir(): out.append((stage_of(b), b))
            except OSError: pass
    return out

class Store:
    def __init__(self, roots):
        self.roots = roots; self.lock = threading.Lock()

    def project(self, p):
        """Only folders inside the given roots that have Clips/ are allowed."""
        pp = Path(p).resolve()
        if not (pp / "Clips").is_dir() or not any(pp == r or r in pp.parents for r in self.roots):
            raise PermissionError("not a project")
        return pp

    def clip(self, p, c):
        pp = self.project(p)
        if not c or Path(c).name != c: raise PermissionError("bad clip name")
        f = pp / "Clips" / c
        if not f.is_file(): raise FileNotFoundError(c)
        return pp, f

    def review_state(self, pp):
        f = pp / ".review.json"
        try: return json.loads(rd(f)) if f.exists() else {}
        except ValueError: return {}

    def list_projects(self):
        res = []
        for stage, p in find_projects(self.roots):
            clips = [c for c in p.glob("Clips/*") if c.suffix.lower() in VIDEO_EXT]
            st = self.review_state(p)
            res.append({"id": str(p), "name": p.name, "stage": stage, "clips": len(clips),
                        "reviewed": sum(1 for c in clips if st.get(c.name, {}).get("transcript") and st.get(c.name, {}).get("description"))})
        return res

    def list_clips(self, p):
        pp = self.project(p); st = self.review_state(pp); out = []
        for c in sorted(pp.glob("Clips/*"), key=lambda x: x.name.lower()):
            if c.suffix.lower() not in VIDEO_EXT or not c.is_file(): continue
            r = st.get(c.name, {})
            out.append({"name": c.name, "srt": (pp / "Transcription" / f"{c.stem}.srt").exists(),
                        "desc": (pp / "Descriptions" / f"{c.stem}.vision.json").exists() or (pp / "Descriptions" / f"{c.stem}.description.md").exists(),
                        "audio_only": c.suffix.lower() in {".wav", ".mp3", ".m4a"},
                        "transcript_ok": bool(r.get("transcript")), "description_ok": bool(r.get("description"))})
        return out

    def load(self, p, c):
        pp, f = self.clip(p, c); stem = f.stem
        srt = pp / "Transcription" / f"{stem}.srt"
        vj, md = pp / "Descriptions" / f"{stem}.vision.json", pp / "Descriptions" / f"{stem}.description.md"
        desc, source = None, None
        if vj.exists():
            v = json.loads(rd(vj)); source = "json"
            desc = {"description": v.get("description", ""), "shots": v.get("shots", []), "duration": v.get("duration", 0)}
        elif md.exists():
            desc, source = parse_description_md(rd(md)), "md"
        r = self.review_state(pp).get(c, {})
        return {"segments": parse_srt(rd(srt)) if srt.exists() else None, "desc": desc, "desc_source": source,
                "transcript_ok": bool(r.get("transcript")), "description_ok": bool(r.get("description")),
                "originals": {"srt": (srt.parent / ".originals" / srt.name).exists()}}

    def save(self, body):
        pp, f = self.clip(body["p"], body["c"]); stem = f.stem
        tdir, ddir = pp / "Transcription", pp / "Descriptions"
        saved = []
        with self.lock:
            if body.get("segments") is not None:
                segs = sorted(({"start": int(s["start"]), "end": int(s["end"]), "text": str(s["text"])} for s in body["segments"]),
                              key=lambda s: s["start"])
                for s in segs:
                    if s["end"] <= s["start"]: raise ValueError(f"segment at {srt_time(s['start'])} ends before it starts")
                tdir.mkdir(exist_ok=True)
                srt, txt = tdir / f"{stem}.srt", tdir / f"{stem}.txt"
                backup(srt); backup(txt)
                wr(srt, write_srt(segs))
                wr(txt, " ".join(re.sub(r"\s+", " ", s["text"]).strip() for s in segs) + "\n")
                saved += [srt.name, txt.name]
            d = body.get("desc")
            transcript_changed = body.get("segments") is not None
            vj, md = ddir / f"{stem}.vision.json", ddir / f"{stem}.description.md"
            if d is not None or (transcript_changed and md.exists()):
                ddir.mkdir(exist_ok=True)
                if vj.exists(): v = json.loads(rd(vj))
                elif md.exists(): v = parse_description_md(rd(md))
                else: v = {"description": "", "shots": [], "duration": 0, "embedding": None}
                if d is not None:
                    v["description"] = str(d.get("description", "")).strip()
                    v["shots"] = sorted(({"t": round(float(s["t"]), 1), "caption": str(s["caption"]).strip()} for s in d.get("shots", [])),
                                        key=lambda s: s["t"])
                    if vj.exists():
                        backup(vj); wr(vj, json.dumps(v, ensure_ascii=False)); saved.append(vj.name)
                txt = tdir / f"{stem}.txt"
                backup(md)
                wr(md, description_md(f.name, float(v.get("duration") or 0), v["description"], v["shots"],
                                      rd(txt) if txt.exists() else ""))
                saved.append(md.name)
            if "transcript_ok" in body or "description_ok" in body:
                st = self.review_state(pp); r = st.setdefault(body["c"], {})
                for k, key in (("transcript_ok", "transcript"), ("description_ok", "description")):
                    if k in body: r[key] = time.strftime("%Y-%m-%d %H:%M") if body[k] else None
                wr(pp / ".review.json", json.dumps(st, ensure_ascii=False, indent=2))
        return {"saved": saved}

# ---------------------------------------------------------------- preview copies (for codecs the browser can't play)
PROXY_JOBS = {}

def proxy_path(f: Path):
    st = f.stat()
    return CACHE / (hashlib.sha1(f"{f}|{st.st_size}|{st.st_mtime}".encode()).hexdigest()[:16] + ".mp4")

def make_proxy(f: Path, out: Path):
    tmp = out.with_suffix(".part.mp4")
    ff = shutil.which("ffmpeg")
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        if not ff: raise RuntimeError("ffmpeg is not installed on this computer")
        # Same start time and duration as the original, so SRT timings line up exactly.
        r = subprocess.run([ff, "-y", "-v", "error", "-i", str(f), "-map", "0:v:0?", "-map", "0:a:0?",
                            "-vf", "scale=-2:'min(720,ih)'", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)],
                           capture_output=True, text=True)
        if r.returncode: raise RuntimeError(r.stderr.strip()[-400:])
        os.replace(tmp, out); PROXY_JOBS[str(f)] = "done"
    except Exception as e:
        PROXY_JOBS[str(f)] = f"error: {e}"
        if tmp.exists(): tmp.unlink()

# ---------------------------------------------------------------- caption animations (captions.py)
_CAP = None

def cap():
    """captions.py, imported on first use: next to this file (installed) or in ../captions (repo)."""
    global _CAP
    if _CAP is None:
        here = Path(__file__).resolve().parent
        for d in (here, here.parent / "captions"):
            if (d / "captions.py").exists():
                if str(d) not in sys.path: sys.path.insert(0, str(d))
                break
        try: import captions as c
        except ModuleNotFoundError as e:
            raise RuntimeError("Para editar animaciones hace falta captions.py junto a review.py y Pillow "
                               f"(abre el editor con la .venv del clip sorter). Detalle: {e}")
        _CAP = c
    return _CAP

def captions_catalog():
    c = cap()
    return {"styles": [c.style_info(n) for n in c.list_styles()], "presets": c.list_presets(),
            "folder": str(c.PRESETS_DIR)}

def clean_style(body):
    st = body.get("style")
    if not isinstance(st, dict) or not st.get("name"): raise ValueError("missing style")
    return {k: v for k, v in st.items() if k != "preset"}

def caption_preview(body):
    land = body.get("aspect") == "16:9"
    return cap().preview_webp(str(body.get("text") or "")[:400], clean_style(body),
                              960 if land else 540, 540 if land else 960)

def caption_save_preset(body):
    c = cap(); name = c.preset_name(body.get("name", ""))
    style = clean_style(body); params = {k: v for k, v in style.items() if k != "name"}
    if (c.PRESETS_DIR / f"{name}.json").exists() and not body.get("overwrite"):
        raise FileExistsError(name)
    c.preview_webp("Prueba", style, 108, 192, fps=2)        # refuses knobs that break the style before saving
    return {"name": c.save_preset(name, style["name"], params, str(body.get("description", "")).strip())}

def caption_delete_preset(body):
    c = cap(); f = c.PRESETS_DIR / f"{c.preset_name(body.get('name', ''))}.json"
    if not f.exists(): raise FileNotFoundError(f.name)
    trash = c.PRESETS_DIR / ".deleted"; trash.mkdir(exist_ok=True)   # recoverable: moved, not erased
    os.replace(f, trash / f"{f.stem}.{time.strftime('%Y%m%d-%H%M%S')}.json")
    return {"deleted": f.stem}

# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    store: Store = None
    protocol_version = "HTTP/1.1"

    def log_message(self, *a): pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(b)

    def guard(self):
        # Only pages served by this tool may call it (blocks other websites from reaching it).
        host = self.headers.get("Host", "")
        if not re.match(r"^(127\.0\.0\.1|localhost)(:\d+)?$", host): return False
        origin = self.headers.get("Origin")
        return not origin or re.match(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$", origin)

    def do_GET(self):
        if not self.guard(): return self.send_json({"error": "forbidden"}, 403)
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/":
                b = PAGE.encode(); self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b)))
                self.end_headers(); self.wfile.write(b)
            elif u.path == "/api/projects": self.send_json(self.store.list_projects())
            elif u.path == "/api/captions": self.send_json(captions_catalog())
            elif u.path == "/api/clips": self.send_json(self.store.list_clips(q["p"]))
            elif u.path == "/api/clip": self.send_json(self.store.load(q["p"], q["c"]))
            elif u.path == "/api/proxy":
                _, f = self.store.clip(q["p"], q["c"]); out = proxy_path(f)
                if out.exists(): return self.send_json({"state": "done"})
                st = PROXY_JOBS.get(str(f))
                if q.get("start") and (st is None or st.startswith("error")):
                    PROXY_JOBS[str(f)] = "running"; threading.Thread(target=make_proxy, args=(f, out), daemon=True).start()
                self.send_json({"state": PROXY_JOBS.get(str(f), "none")})
            elif u.path == "/media":
                _, f = self.store.clip(q["p"], q["c"])
                if q.get("proxy"):
                    f = proxy_path(f)
                    if not f.exists(): raise FileNotFoundError("no preview copy yet")
                self.send_file(f)
            else: self.send_json({"error": "not found"}, 404)
        except (PermissionError, KeyError) as e: self.send_json({"error": str(e)}, 403)
        except FileNotFoundError as e: self.send_json({"error": f"missing: {e}"}, 404)
        except (BrokenPipeError, ConnectionResetError): pass
        except Exception as e: self.send_json({"error": str(e)}, 500)

    def send_file(self, f: Path):
        size = f.stat().st_size
        ctype = {".mts": "video/mp2t", ".mkv": "video/x-matroska", ".m4a": "audio/mp4", ".mov": "video/mp4"}.get(
            f.suffix.lower()) or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m:
            if m.group(1): start = int(m.group(1)); end = int(m.group(2)) if m.group(2) else size - 1
            elif m.group(2): start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            self.send_response(206); self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else: self.send_response(200)
        self.send_header("Content-Type", ctype); self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1)); self.end_headers()
        with open(f, "rb") as fh:          # reading an online-only Drive file makes Drive download it
            fh.seek(start); left = end - start + 1
            while left > 0:
                chunk = fh.read(min(1 << 20, left))
                if not chunk: break
                self.wfile.write(chunk); left -= len(chunk)

    def do_POST(self):
        if not self.guard(): return self.send_json({"error": "forbidden"}, 403)
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            path = urlparse(self.path).path
            if path == "/api/save": self.send_json(self.store.save(body))
            elif path == "/api/captions/preview":
                b = caption_preview(body); self.send_response(200)
                self.send_header("Content-Type", "image/webp"); self.send_header("Content-Length", str(len(b)))
                self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)
            elif path == "/api/captions/preset": self.send_json(caption_save_preset(body))
            elif path == "/api/captions/delete": self.send_json(caption_delete_preset(body))
            else: self.send_json({"error": "not found"}, 404)
        except FileExistsError as e: self.send_json({"error": f"ya existe un preset llamado {e}", "exists": True}, 409)
        except FileNotFoundError as e: self.send_json({"error": f"no existe: {e}"}, 404)
        except (BrokenPipeError, ConnectionResetError): pass
        except (PermissionError, KeyError) as e: self.send_json({"error": str(e)}, 403)
        except Exception as e: self.send_json({"error": str(e)}, 400)

PAGE = (Path(__file__).with_name("review.html")).read_text(encoding="utf-8") if Path(__file__).with_name("review.html").exists() else "<h1>review.html is missing; keep it next to review.py</h1>"

def already_running(port):
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/projects", timeout=2) as r: return r.status == 200
    except Exception: return False

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="*", help="project folder(s) or folders that contain projects")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    roots = roots_from_args(a.folders)
    Handler.store = Store(roots)
    n = len(find_projects(roots))
    port = a.port
    while True:
        try: srv = ThreadingHTTPServer(("127.0.0.1", port), Handler); break
        except OSError:
            if already_running(port):
                # The editor is already open in another window: just show it again.
                log(f"The editor is already running at http://127.0.0.1:{port}/")
                if not a.no_browser: webbrowser.open(f"http://127.0.0.1:{port}/")
                return
            port += 1
            if port > a.port + 20: sys.exit("No free port found.")
    url = f"http://127.0.0.1:{port}/"
    log(f"{n} project(s) found in: " + "; ".join(map(str, roots)))
    log(f"Open {url}   (Ctrl+C to stop)")
    if not a.no_browser: threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try: srv.serve_forever()
    except KeyboardInterrupt: log("Stopped.")

if __name__ == "__main__":
    main()
