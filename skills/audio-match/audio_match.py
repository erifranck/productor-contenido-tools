#!/usr/bin/env python3
"""
audio_match.py - put the audio interface recording into each camera / PC clip.

Your best audio is often a separate WAV from the audio interface, while the camera
or screen recorder only has a scratch track. This finds which interface recording
belongs to each clip by comparing the waveforms, lines it up (offset + clock drift),
and rewrites the clip as a .mov with:

  audio track 1  interface audio, aligned, stereo (Whisper, Resolve and ffmpeg use this one)
  audio track 2  the original camera / PC audio, untouched in timing (backup / reference)

The video stream is copied bit for bit (no re-encode). Run it BEFORE clip_sorter.py
scan (or index), so transcripts, descriptions and captions come from the good audio.

  python audio_match.py                     inbox from ~/.clip_sorter.json (ClipInbox)
  python audio_match.py "<folder>"          any folder of clips, or a project folder (has Clips/)
  python audio_match.py --dry-run           only show which interface file matches each clip

Where the interface recordings go:
  inbox mode     ClipInbox/Interface/*.wav, or audio-only files dropped loose in ClipInbox
                 (a loose audio file that matches a video is moved into Interface/; one that
                 matches nothing stays put and is treated as a normal clip, e.g. a voice over)
  project mode   <Project>/Clips/Interface/*.wav

Nothing is overwritten or deleted: each original clip is moved to <folder>/.audio-match/originals/,
and transcripts made from the old audio are moved to <folder>/.audio-match/stale/ so the next
scan / index transcribes the new audio. A JSON report per clip (<stem>.audiomatch.json) records
which file matched, the offset, the drift and the confidence.

Needs ffmpeg/ffprobe and numpy (numpy comes with faster-whisper).
"""
import argparse, json, os, shutil, subprocess, sys, time
from pathlib import Path

try:
    import numpy as np
except ImportError:
    sys.exit("numpy not found. Run with the clip-sorter venv (~/clip-sorter/.venv), or: pip install numpy")

MEDIA_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".webm", ".wav", ".mp3", ".m4a",
             ".aif", ".aiff", ".flac"}
COARSE_SR, HOP = 4000, 40                # envelope: 10 ms frames
FINE_SR = 16000
OUT_SR = 48000
TAG = "Interface"                        # title of audio track 1 in a synced clip
STALE_EXT = (".txt", ".srt", ".json", ".words.json", ".vtt", ".tsv", ".description.md", ".vision.json")
CONFIG = Path.home() / ".clip_sorter.json"

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8")
    except Exception: pass

def log(*a): print(*a, file=sys.stderr, flush=True)

# ---------------------------------------------------------------- ffmpeg helpers
def probe(path: Path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if r.returncode: return None
    j = json.loads(r.stdout or "{}")
    st = j.get("streams", [])
    vid = [s for s in st if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")]
    aud = [s for s in st if s.get("codec_type") == "audio"]
    return {"duration": float(j.get("format", {}).get("duration") or 0), "video": vid, "audio": aud}

def decode(path: Path, sr, start=0.0, dur=None, channel=None):
    """Mono float32 samples. start may be negative (pads with silence)."""
    pad = max(0.0, -start); start = max(0.0, start)
    if dur is not None: dur -= pad
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error"]
    if start: cmd += ["-ss", f"{start:.6f}"]
    cmd += ["-i", str(path)]
    if dur is not None: cmd += ["-t", f"{max(dur, 0.01):.6f}"]
    cmd += ["-map", "0:a:0", "-vn"]
    if channel is not None: cmd += ["-af", f"pan=mono|c0=c{channel}"]
    else: cmd += ["-ac", "1"]
    cmd += ["-ar", str(sr), "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode: raise RuntimeError(f"ffmpeg could not decode {path.name}: {r.stderr.decode(errors='ignore')[-300:]}")
    x = np.frombuffer(r.stdout, dtype=np.float32)
    if pad: x = np.concatenate([np.zeros(int(round(pad * sr)), np.float32), x])
    return x

# ---------------------------------------------------------------- matching
def envelope(x):
    """Loudness contour every 10 ms, detrended and clipped. Mic EQ, gain and room barely change it."""
    n = len(x) // HOP
    if n < 50: return np.zeros(0, np.float32)
    e = 10 * np.log10(np.mean(x[:n * HOP].reshape(n, HOP).astype(np.float64) ** 2, axis=1) + 1e-10)
    e = np.maximum(e, np.percentile(e, 20))                      # ignore each mic's own noise floor
    k = 50                                                        # 0.5 s moving average
    trend = np.convolve(np.pad(e, k, mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="same")[k:-k]
    d = e - trend
    d = (d - d.mean()) / (d.std() + 1e-9)
    return np.clip(d, -3, 3).astype(np.float32)

def xcorr(long, short):
    """Correlation for every lag L (short[t] ~ long[t+L]), L in [-(len(short)-1), len(long)-1]."""
    n = len(long) + len(short)
    N = 1 << (n - 1).bit_length()
    r = np.fft.irfft(np.fft.rfft(long, N) * np.conj(np.fft.rfft(short, N)), N)
    lags = np.concatenate([np.arange(len(long)), np.arange(-(len(short) - 1), 0)])
    vals = np.concatenate([r[:len(long)], r[N - (len(short) - 1):]]) if len(short) > 1 else r[:len(long)]
    # normalise by how many frames overlap, so a match near the edges is not penalised
    ov = np.minimum(len(short), np.minimum(len(long) - lags, len(short) + lags)).astype(np.float64)
    ok = ov >= min(len(short), len(long)) * 0.3
    vals = np.where(ok, vals / np.maximum(ov, 1), 0)
    return lags, vals

def coarse_match(clip_env, ref_env):
    """Best lag in seconds and a confidence score (peak over the next-best peak and over noise)."""
    if len(clip_env) < 100 or len(ref_env) < 100: return None
    lags, v = xcorr(ref_env, clip_env)
    i = int(np.argmax(v)); peak = float(v[i])
    if peak <= 0: return None
    mask = np.abs(lags - lags[i]) > 100                          # outside +-1 s of the peak
    second = float(v[mask].max()) if mask.any() else 0.0
    noise = float(np.median(np.abs(v[v != 0]))) if (v != 0).any() else 1e-9
    return {"offset": lags[i] * HOP / COARSE_SR, "corr": peak,
            "ratio": peak / max(second, 1e-6), "snr": peak / max(noise, 1e-6)}

def gcc_phat(a, b, max_lag):
    """Where b starts inside a (0..max_lag samples), and how sharp that peak is."""
    n = len(a) + len(b)
    N = 1 << (n - 1).bit_length()
    R = np.fft.rfft(a, N) * np.conj(np.fft.rfft(b, N))
    R /= np.abs(R) + 1e-12
    r = np.fft.irfft(R, N)
    i = int(np.argmax(r[:max_lag + 1]))
    sharp = float(r[i] / (np.median(np.abs(r)) + 1e-12))
    return i, sharp

def refine(clip: Path, ref: Path, offset, clip_dur, ref_dur, channel, windows=5, win=8.0, margin=0.15):
    """Sample-accurate offset at several points along the clip; fit offset(t) = a + b*t (b = drift)."""
    lo, hi = max(0.0, -offset), min(clip_dur, ref_dur - offset)
    if hi - lo < 1.0: return offset, 0.0, []
    win = min(win, hi - lo)
    centers = np.linspace(lo + win / 2, hi - win / 2, max(1, min(windows, int((hi - lo) // win))))
    pts = []
    for c in centers:
        s = c - win / 2
        a = decode(ref, FINE_SR, s + offset - margin, win + 2 * margin, channel)
        b = decode(clip, FINE_SR, s, win)
        if len(b) < FINE_SR or not np.any(b) or not np.any(a): continue
        lag, sharp = gcc_phat(a, b, int(2 * margin * FINE_SR))
        if sharp >= 8:
            pts.append((float(c), offset - margin + lag / FINE_SR, sharp))
    if not pts: return offset, 0.0, []
    t = np.array([p[0] for p in pts]); o = np.array([p[1] for p in pts])
    if len(pts) >= 3 and t.max() - t.min() > 30:
        b, a = np.polyfit(t, o, 1)
        res = np.abs(o - (a + b * t))
        keep = res < 0.004                                        # drop windows that disagree
        if keep.sum() >= 2 and (t[keep].max() - t[keep].min()) > 30:
            b, a = np.polyfit(t[keep], o[keep], 1)
        else:
            a, b = float(np.median(o)), 0.0
    else:
        a, b = float(np.median(o)), 0.0
    if abs(b) > 2e-4: a, b = float(np.median(o)), 0.0            # >200 ppm is not clock drift
    return float(a), float(b), pts

# ---------------------------------------------------------------- writing the synced clip
def write_synced(clip: Path, ref: Path, info, a, b, channel, out: Path):
    dur = info["duration"]
    chain = [f"aresample={OUT_SR}"]
    chain.append(f"pan=mono|c0=c{channel}" if channel is not None else "aformat=channel_layouts=mono")
    if a >= 0:
        chain += [f"atrim=start={a:.6f}", "asetpts=PTS-STARTPTS"]
    else:
        chain.append(f"adelay={-a * 1000:.3f}:all=1")
    if b and abs(b * dur) > 0.005:
        # interface_time = a + (1+b)*clip_time: play the interface (1+b) faster. Resample to
        # 192 kHz first so the integer asetrate keeps ~5 ppm precision.
        hi = 192000
        chain += [f"aresample={hi}", f"asetrate={int(round(hi * (1 + b)))}", f"aresample={OUT_SR}"]
    chain += [f"apad=whole_dur={dur:.6f}", f"atrim=0:{dur:.6f}", "pan=stereo|c0=c0|c1=c0"]
    graph = f"[1:a:0]{','.join(chain)}[ia]"
    cmd = ["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
           "-i", str(clip), "-i", str(ref), "-filter_complex", graph,
           "-map", "0:v", "-map", "[ia]", "-map", "0:a?",
           "-map_metadata", "0", "-c:v", "copy", "-c:a", "pcm_s24le", "-ar", str(OUT_SR),
           "-metadata:s:a:0", f"title={TAG}", "-metadata:s:a:0", f"handler_name={TAG}",
           "-disposition:a:0", "default"]
    for i in range(len(info["audio"])):
        cmd += [f"-metadata:s:a:{i + 1}", "title=Camera", f"-metadata:s:a:{i + 1}", "handler_name=Camera",
                f"-disposition:a:{i + 1}", "0"]
    cmd += ["-f", "mov", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr[-500:])
    p = probe(out)
    if not p or not p["video"] or len(p["audio"]) < 1 or abs(p["duration"] - dur) > 0.5:
        raise RuntimeError("the written file did not verify (missing streams or wrong duration)")

def already_synced(info):
    t = info["audio"][0].get("tags", {}) if info["audio"] else {}
    return TAG in (t.get("title"), t.get("handler_name"))     # .mov keeps only handler_name

# ---------------------------------------------------------------- main
def unique(path: Path) -> Path:
    if not path.exists(): return path
    i = 2
    while (p := path.with_name(f"{path.stem} ({i}){path.suffix}")).exists(): i += 1
    return p

def layout(folder, cfg_path):
    """(clips_dir, interface_dir, report_dir, [stale transcript dirs], mode)."""
    if folder is None:
        if not cfg_path.exists():
            sys.exit(f"No folder given and no {cfg_path}. Pass the folder of clips.")
        c = json.loads(cfg_path.read_text(encoding="utf-8"))
        inbox = Path(os.path.expanduser(c["inbox"]))
        work = Path(os.path.expanduser(c["staging"])) / ".work"
        return inbox, inbox / "Interface", work, [work], "inbox"
    folder = Path(folder).expanduser()
    if not folder.is_dir(): sys.exit(f"Not a folder: {folder}")
    if (folder / "Clips").is_dir():
        return folder / "Clips", folder / "Clips" / "Interface", folder / "Descriptions", \
               [folder / "Transcription", folder / "Descriptions"], "project"
    return folder, folder / "Interface", folder / ".audio-match", [], "folder"

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", help="folder of clips or a project folder (default: ClipInbox)")
    ap.add_argument("--interface", help="folder with the interface recordings (default: <folder>/Interface)")
    ap.add_argument("--clip", action="append", help="only these clip file names (repeatable)")
    ap.add_argument("--channel", type=int, help="use only this channel of the interface file (0 = input 1)")
    ap.add_argument("--min-ratio", type=float, default=2.0, help="peak / next-best peak needed to accept a match")
    ap.add_argument("--min-snr", type=float, default=6.0, help="peak / noise needed to accept a match")
    ap.add_argument("--min-coverage", type=float, default=0.9,
                    help="share of the clip the interface recording must cover (lower it to accept partial takes)")
    ap.add_argument("--dry-run", action="store_true", help="report matches, write nothing")
    ap.add_argument("--config", type=Path, default=CONFIG)
    a = ap.parse_args()

    clips_dir, iface_dir, report_dir, stale_dirs, mode = layout(a.folder, a.config)
    if a.interface: iface_dir = Path(a.interface).expanduser()
    root = clips_dir.parent if mode == "project" else clips_dir
    keep = root / ".audio-match"

    def media(d):
        return sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXT
                      and not p.name.startswith(".")) if d.is_dir() else []
    infos = {p: probe(p) for p in media(clips_dir) + media(iface_dir)}
    infos = {p: i for p, i in infos.items() if i and i["audio"]}
    videos = [p for p in media(clips_dir) if p in infos and infos[p]["video"]]
    if a.clip: videos = [p for p in videos if p.name in a.clip]
    loose_audio = [p for p in media(clips_dir) if p in infos and not infos[p]["video"]] if mode != "project" else []
    refs = [p for p in media(iface_dir) if p in infos] + loose_audio
    todo = [v for v in videos if not already_synced(infos[v])]
    for v in videos:
        if v not in todo: log(f"{v.name}: already has interface audio, skipped")
    if not refs: sys.exit(f"No interface recordings found in {iface_dir}" + (" or loose in the folder." if loose_audio == [] and mode != "project" else "."))
    if not todo: log("No clips to match."); return
    log(f"{len(todo)} clip(s), {len(refs)} interface recording(s). Comparing waveforms ...")

    ref_env = {}
    for r in refs:
        ref_env[r] = envelope(decode(r, COARSE_SR, channel=a.channel))
    results, used = [], set()
    for v in todo:
        info = infos[v]
        env = envelope(decode(v, COARSE_SR))
        best = None
        for r in refs:
            m = coarse_match(env, ref_env[r])
            if m and (best is None or m["snr"] * m["ratio"] > best[1]["snr"] * best[1]["ratio"]):
                best = (r, m)
        row = {"clip": v.name, "duration": round(info["duration"], 3), "status": "no match"}
        if best:
            r, m = best
            rd = infos[r]["duration"]
            cover = (min(info["duration"], rd - m["offset"]) - max(0.0, -m["offset"])) / max(info["duration"], 1e-6)
            row.update({"interface": r.name, "coarse_offset": round(m["offset"], 3), "ratio": round(m["ratio"], 2),
                        "snr": round(m["snr"], 1), "coverage": round(max(cover, 0), 3)})
            if m["ratio"] < a.min_ratio or m["snr"] < a.min_snr:
                row["status"] = "weak match (not used)"
            elif cover < a.min_coverage:
                row["status"] = f"interface covers only {cover:.0%} of the clip (not used; see --min-coverage)"
            else:
                off, drift, pts = refine(v, r, m["offset"], info["duration"], rd, a.channel)
                row.update({"offset": round(off, 5), "drift_ppm": round(drift * 1e6, 1),
                            "fine_windows": len(pts), "status": "matched"})
                row["_ref"], row["_a"], row["_b"] = r, off, drift
        results.append(row)
        where = f"{row.get('interface', '-')} @ {row.get('offset', row.get('coarse_offset', 0)):+.3f}s" if "interface" in row else ""
        log(f"  {v.name}: {row['status']} {where} (ratio {row.get('ratio', '-')}, snr {row.get('snr', '-')}"
            + (f", drift {row['drift_ppm']} ppm" if 'drift_ppm' in row else "") + ")")

    if a.dry_run:
        print(json.dumps([{k: x for k, x in r.items() if not k.startswith("_")} for r in results], indent=2, ensure_ascii=False))
        log("Dry run: nothing written."); return

    for row in results:
        if row["status"] != "matched": continue
        v = clips_dir / row["clip"]; r = row["_ref"]
        out = clips_dir / f"{v.stem}.mov"
        tmp = clips_dir / f".{v.stem}.audiomatch-tmp.mov"
        log(f"Writing {out.name} (interface audio on track 1, camera audio on track 2) ...")
        try:
            write_synced(v, r, infos[v], row["_a"], row["_b"], a.channel, tmp)
        except RuntimeError as e:
            tmp.unlink(missing_ok=True); row["status"] = f"failed: {e}"; log(f"  FAILED: {e}"); continue
        (keep / "originals").mkdir(parents=True, exist_ok=True)
        orig = unique(keep / "originals" / v.name)
        shutil.move(str(v), str(orig))
        if out.exists(): out = unique(out)                         # a different file already had this name
        tmp.rename(out)
        used.add(r)
        moved = []
        for d in stale_dirs:                                       # transcripts made from the old audio
            for ext in STALE_EXT:
                f = d / f"{v.stem}{ext}"
                if f.exists():
                    (keep / "stale").mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), str(unique(keep / "stale" / f.name))); moved.append(f.name)
        rep = {k: x for k, x in row.items() if not k.startswith("_")}
        rep.update({"output": out.name, "original_kept_at": str(orig), "interface_path": str(r),
                    "stale_moved": moved, "made": time.strftime("%Y-%m-%d %H:%M")})
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / f"{out.stem}.audiomatch.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
        row.update(rep)

    for r in used:                                                 # loose interface files go into Interface/
        if r.parent == clips_dir and mode != "project":
            iface_dir.mkdir(parents=True, exist_ok=True)
            dst = unique(iface_dir / r.name); shutil.move(str(r), str(dst))
            log(f"Moved {r.name} into {iface_dir.name}/ so it is not sorted as a clip")
            for row in results:
                if row.get("_ref") == r:
                    row["interface_path"] = str(dst)
                    f = report_dir / f"{Path(row.get('output', row['clip'])).stem}.audiomatch.json"
                    if f.exists():
                        j = json.loads(f.read_text(encoding="utf-8")); j["interface_path"] = str(dst)
                        f.write_text(json.dumps(j, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps([{k: x for k, x in r.items() if not k.startswith("_")} for r in results], indent=2, ensure_ascii=False))
    n = sum(r["status"] == "matched" for r in results)
    log(f"Done: {n} of {len(results)} clip(s) now carry the interface audio. Originals kept in {keep / 'originals'}.")

if __name__ == "__main__":
    main()
