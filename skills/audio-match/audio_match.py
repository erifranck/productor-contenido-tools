#!/usr/bin/env python3
"""
audio_match.py - put the audio interface recording into each camera / PC clip.

Finds which interface recording belongs to each clip by comparing waveforms, aligns it
(offset + clock drift) and rewrites the clip as a .mov:
  audio track 1  interface audio, aligned (Whisper, Resolve and ffmpeg use this one)
  audio track 2  the original camera / PC audio
The video is copied untouched. Run it BEFORE clip_sorter.py scan / index.

  python audio_match.py               inbox from ~/.clip_sorter.json, WAVs in ClipInbox/Interface/
  python audio_match.py "<Project>"   project folder, WAVs in <Project>/Clips/Interface/
  python audio_match.py --dry-run     only show which recording matches each clip

Loose audio files in the inbox are also tried as interface recordings; one that matches is
moved into Interface/, one that matches nothing stays as a normal clip (e.g. a voice over).
Nothing is deleted: originals go to .audio-match/originals/, transcripts of the old audio to
.audio-match/stale/, and <clip>.audiomatch.json records the match. Needs ffmpeg and numpy.
"""
import argparse, json, os, shutil, subprocess, sys, time
from pathlib import Path

try:
    import numpy as np
except ImportError:
    sys.exit("numpy not found. Run with the clip-sorter venv (~/clip-sorter/.venv), or: pip install numpy")

MEDIA_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".webm", ".wav", ".mp3", ".m4a", ".aif", ".aiff", ".flac"}
CONTOUR_RATE, FRAME = 4000, 40           # loudness contour: one value per 10 ms
FINE_RATE, OUTPUT_RATE = 16000, 48000
TRACK_NAME = "Interface"
STALE_SUFFIXES = (".txt", ".srt", ".json", ".words.json", ".vtt", ".tsv", ".description.md", ".vision.json")
INTERNAL_KEYS = ("take", "start", "drift")   # kept on a row while running, left out of reports
CONFIG = Path.home() / ".clip_sorter.json"

def log(*parts): print(*parts, file=sys.stderr, flush=True)

def unique_path(path: Path) -> Path:
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}"); number += 1
    return candidate

def move(src: Path, dst_dir: Path) -> Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    return Path(shutil.move(str(src), str(unique_path(dst_dir / src.name))))

# ---------------------------------------------------------------- ffmpeg
def probe(path: Path):
    result = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                            capture_output=True, text=True)
    if result.returncode: return None
    data = json.loads(result.stdout or "{}")
    streams = data.get("streams", [])
    return {"duration": float(data.get("format", {}).get("duration") or 0),
            "video": [s for s in streams if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")],
            "audio": [s for s in streams if s["codec_type"] == "audio"]}

def decode(path: Path, rate, start=0.0, duration=None, channel=None):
    """First audio stream as mono float32. A negative start is padded with silence."""
    silence = max(0.0, -start)
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-ss", f"{max(start, 0):.6f}", "-i", str(path)]
    if duration is not None: cmd += ["-t", f"{max(duration - silence, 0.01):.6f}"]
    cmd += ["-map", "0:a:0", "-af", f"pan=mono|c0=c{channel}" if channel is not None else "aformat=channel_layouts=mono",
            "-ar", str(rate), "-f", "f32le", "-"]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode: raise RuntimeError(f"could not decode {path.name}: {result.stderr.decode(errors='ignore')[-300:]}")
    samples = np.frombuffer(result.stdout, dtype=np.float32)
    return np.concatenate([np.zeros(int(silence * rate), np.float32), samples]) if silence else samples

# ---------------------------------------------------------------- matching
def loudness_contour(samples):
    """Detrended loudness every 10 ms: barely changed by mic EQ, gain or room."""
    frames = len(samples) // FRAME
    if frames < 100: return np.zeros(0, np.float32)
    power = np.mean(samples[:frames * FRAME].reshape(frames, FRAME).astype(np.float64) ** 2, axis=1)
    db = 10 * np.log10(power + 1e-10)
    db = np.maximum(db, np.percentile(db, 20))                    # ignore each mic's noise floor
    half_second = 50
    kernel = np.ones(2 * half_second + 1) / (2 * half_second + 1)
    trend = np.convolve(np.pad(db, half_second, mode="edge"), kernel, mode="same")[half_second:-half_second]
    contour = db - trend
    return np.clip((contour - contour.mean()) / (contour.std() + 1e-9), -3, 3).astype(np.float32)

def find_offset(clip_contour, take_contour):
    """Where the clip starts inside the take (seconds), with best peak / next-best peak as confidence."""
    clip_len, take_len = len(clip_contour), len(take_contour)
    if min(clip_len, take_len) < 100: return None
    size = 1 << (clip_len + take_len).bit_length()
    corr = np.fft.irfft(np.fft.rfft(take_contour, size) * np.conj(np.fft.rfft(clip_contour, size)), size)
    lags = np.arange(-(clip_len - 1), take_len)
    corr = np.concatenate([corr[size - clip_len + 1:], corr[:take_len]])
    # normalise by the frames that overlap, so a match near either end is not penalised
    overlap = np.minimum.reduce([np.full(len(lags), clip_len), take_len - lags, clip_len + lags])
    corr = np.where(overlap >= 0.3 * min(clip_len, take_len), corr / np.maximum(overlap, 1), 0)
    best = int(np.argmax(corr))
    if corr[best] <= 0: return None
    far_from_best = np.abs(lags - lags[best]) > 100              # more than 1 s away
    runner_up = corr[far_from_best].max() if far_from_best.any() else 0
    return {"offset": lags[best] * FRAME / CONTOUR_RATE, "ratio": float(corr[best] / max(runner_up, 1e-6))}

def gcc_phat(reference, segment, max_lag):
    """Sample where `segment` starts inside `reference` (0..max_lag) and how sharp that peak is."""
    size = 1 << (len(reference) + len(segment)).bit_length()
    cross = np.fft.rfft(reference, size) * np.conj(np.fft.rfft(segment, size))
    corr = np.fft.irfft(cross / (np.abs(cross) + 1e-12), size)
    lag = int(np.argmax(corr[:max_lag + 1]))
    return lag, float(corr[lag] / (np.median(np.abs(corr)) + 1e-12))

def refine(clip: Path, take: Path, offset, clip_length, take_length, channel, points=5, window=8.0, margin=0.15):
    """Sample-accurate offset at several points along the clip, fitted as offset(t) = start + drift * t."""
    first, last = max(0.0, -offset), min(clip_length, take_length - offset)
    if last - first < 1: return offset, 0.0
    window = min(window, last - first)
    times, offsets = [], []
    for center in np.linspace(first + window / 2, last - window / 2, max(1, min(points, int((last - first) // window)))):
        clip_start = center - window / 2
        reference = decode(take, FINE_RATE, clip_start + offset - margin, window + 2 * margin, channel)
        segment = decode(clip, FINE_RATE, clip_start, window)
        if len(segment) < FINE_RATE or not segment.any() or not reference.any(): continue
        lag, sharpness = gcc_phat(reference, segment, int(2 * margin * FINE_RATE))
        if sharpness >= 8:
            times.append(center); offsets.append(offset - margin + lag / FINE_RATE)
    if not offsets: return offset, 0.0
    times, offsets = np.array(times), np.array(offsets)
    if len(times) >= 3 and np.ptp(times) > 30:
        drift, start = np.polyfit(times, offsets, 1)
        agrees = np.abs(offsets - (start + drift * times)) < 0.004   # drop windows that disagree
        if agrees.sum() >= 2 and np.ptp(times[agrees]) > 30:
            drift, start = np.polyfit(times[agrees], offsets[agrees], 1)
            if abs(drift) < 2e-4: return float(start), float(drift)  # >200 ppm is not clock drift
    return float(np.median(offsets)), 0.0

def match_clip(clip: Path, clip_info, contours, args):
    row = {"clip": clip.name, "duration": round(clip_info["duration"], 3), "status": "no match"}
    clip_contour = loudness_contour(decode(clip, CONTOUR_RATE))
    candidates = [(take, find_offset(clip_contour, take_contour)) for take, take_contour in contours.items()]
    candidates = [(take, found) for take, found in candidates if found]
    if not candidates: return row
    take, found = max(candidates, key=lambda candidate: candidate[1]["ratio"])
    clip_length, take_length = clip_info["duration"], probe(take)["duration"]
    coverage = (min(clip_length, take_length - found["offset"]) - max(0.0, -found["offset"])) / clip_length
    row.update(interface=take.name, coarse_offset=round(found["offset"], 3), ratio=round(found["ratio"], 2),
               coverage=round(max(coverage, 0), 3))
    if found["ratio"] < args.min_ratio:
        row["status"] = "weak match (not used)"
    elif coverage < args.min_coverage:
        row["status"] = f"interface covers only {coverage:.0%} of the clip (not used; see --min-coverage)"
    else:
        start, drift = refine(clip, take, found["offset"], clip_length, take_length, args.channel)
        row.update(status="matched", offset=round(start, 5), drift_ppm=round(drift * 1e6, 1),
                   take=take, start=start, drift=drift)
    return row

# ---------------------------------------------------------------- output
def write_synced(clip: Path, take: Path, clip_info, start, drift, channel, out: Path):
    length = clip_info["duration"]
    chain = [f"aresample={OUTPUT_RATE}", f"pan=mono|c0=c{channel}" if channel is not None else "aformat=channel_layouts=mono"]
    chain += [f"atrim=start={start:.6f}", "asetpts=PTS-STARTPTS"] if start >= 0 else [f"adelay={-start * 1000:.3f}:all=1"]
    if abs(drift * length) > 0.005:
        # take time = start + (1 + drift) * clip time, so play the take (1 + drift) faster.
        # Resampling to 192 kHz first keeps the integer asetrate within ~5 ppm.
        chain += ["aresample=192000", f"asetrate={round(192000 * (1 + drift))}", f"aresample={OUTPUT_RATE}"]
    chain += [f"apad=whole_dur={length:.6f}", f"atrim=0:{length:.6f}", "pan=stereo|c0=c0|c1=c0"]
    cmd = ["ffmpeg", "-nostdin", "-y", "-hide_banner", "-loglevel", "error", "-i", str(clip), "-i", str(take),
           "-filter_complex", f"[1:a:0]{','.join(chain)}[take]", "-map", "0:v", "-map", "[take]", "-map", "0:a?",
           "-map_metadata", "0", "-c:v", "copy", "-c:a", "pcm_s24le", "-ar", str(OUTPUT_RATE),
           "-metadata:s:a:0", f"handler_name={TRACK_NAME}", "-disposition:a:0", "default"]
    for track in range(1, len(clip_info["audio"]) + 1):
        cmd += [f"-metadata:s:a:{track}", "handler_name=Camera", f"-disposition:a:{track}", "0"]
    result = subprocess.run(cmd + ["-f", "mov", str(out)], capture_output=True, text=True)
    if result.returncode: raise RuntimeError(result.stderr[-500:])
    written = probe(out)
    if not written or not written["video"] or abs(written["duration"] - length) > 0.5:
        raise RuntimeError("the written file did not verify (missing streams or wrong duration)")

def already_synced(clip_info):
    tags = clip_info["audio"][0].get("tags", {}) if clip_info["audio"] else {}
    return TRACK_NAME in (tags.get("title"), tags.get("handler_name"))   # .mov keeps only handler_name

def sync(clip: Path, row, clip_info, channel, keep_dir, reports_dir, stale_dirs):
    out = unique_path(clip.with_suffix(".mov")) if clip.suffix.lower() != ".mov" else clip
    temp = clip.with_name(f".{clip.stem}.audiomatch-tmp.mov")
    log(f"Writing {out.name} (interface audio on track 1, camera audio on track 2) ...")
    try:
        write_synced(clip, row["take"], clip_info, row["start"], row["drift"], channel, temp)
    except RuntimeError as error:
        temp.unlink(missing_ok=True); row["status"] = f"failed: {error}"; log(f"  FAILED: {error}"); return
    original = move(clip, keep_dir / "originals")
    temp.rename(out)
    stale = []
    for folder in stale_dirs:                                     # transcripts made from the old audio
        for suffix in STALE_SUFFIXES:
            transcript = folder / f"{clip.stem}{suffix}"
            if transcript.exists(): stale.append(move(transcript, keep_dir / "stale").name)
    row.update(output=out.name, original_kept_at=str(original), interface_path=str(row["take"]),
               stale_moved=stale, made=time.strftime("%Y-%m-%d %H:%M"))
    reports_dir.mkdir(parents=True, exist_ok=True)
    report = {key: value for key, value in row.items() if key not in INTERNAL_KEYS}
    (reports_dir / f"{out.stem}.audiomatch.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

# ---------------------------------------------------------------- run
def folders(folder, config):
    """(clips, interface recordings, reports, stale transcript folders, project mode?)"""
    if folder is None:
        if not config.exists(): sys.exit(f"No folder given and no {config}. Pass the folder of clips.")
        settings = json.loads(config.read_text(encoding="utf-8"))
        inbox = Path(os.path.expanduser(settings["inbox"]))
        work = Path(os.path.expanduser(settings["staging"])) / ".work"
        return inbox, inbox / "Interface", work, [work], False
    folder = Path(folder).expanduser()
    if (folder / "Clips").is_dir():
        return folder / "Clips", folder / "Clips" / "Interface", folder / "Descriptions", \
               [folder / "Transcription", folder / "Descriptions"], True
    if not folder.is_dir(): sys.exit(f"Not a folder: {folder}")
    return folder, folder / "Interface", folder / ".audio-match", [], False

def media_in(folder: Path):
    if not folder.is_dir(): return []
    return sorted(f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in MEDIA_EXT and not f.name.startswith("."))

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", nargs="?", help="folder of clips or a project folder (default: ClipInbox)")
    parser.add_argument("--interface", help="folder with the interface recordings (default: <folder>/Interface)")
    parser.add_argument("--clip", action="append", help="only these clip file names (repeatable)")
    parser.add_argument("--channel", type=int, help="use only this input of the interface file (0 = input 1)")
    parser.add_argument("--min-ratio", type=float, default=2.0, help="best peak / next-best peak to accept a match")
    parser.add_argument("--min-coverage", type=float, default=0.9, help="share of the clip the recording must cover")
    parser.add_argument("--dry-run", action="store_true", help="report matches, write nothing")
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args()

    clips_dir, interface_dir, reports_dir, stale_dirs, project_mode = folders(args.folder, args.config)
    if args.interface: interface_dir = Path(args.interface).expanduser()
    keep_dir = (clips_dir.parent if project_mode else clips_dir) / ".audio-match"

    media_info = {f: probe(f) for f in media_in(clips_dir) + media_in(interface_dir)}
    media_info = {f: info for f, info in media_info.items() if info and info["audio"]}
    videos = [f for f in media_in(clips_dir) if f in media_info and media_info[f]["video"]
              and (not args.clip or f.name in args.clip)]
    loose_audio = [] if project_mode else [f for f in media_in(clips_dir) if f in media_info and not media_info[f]["video"]]
    takes = [f for f in media_in(interface_dir) if f in media_info] + loose_audio
    for video in videos:
        if already_synced(media_info[video]): log(f"{video.name}: already has interface audio, skipped")
    videos = [video for video in videos if not already_synced(media_info[video])]
    if not takes: sys.exit(f"No interface recordings found in {interface_dir}.")
    if not videos: log("No clips to match."); return

    log(f"{len(videos)} clip(s), {len(takes)} interface recording(s). Comparing waveforms ...")
    contours = {take: loudness_contour(decode(take, CONTOUR_RATE, channel=args.channel)) for take in takes}
    rows = []
    for video in videos:
        row = match_clip(video, media_info[video], contours, args)
        rows.append(row)
        log(f"  {video.name}: {row['status']} {row.get('interface', '')} {row.get('offset', '')} "
            f"(ratio {row.get('ratio', '-')}, drift {row.get('drift_ppm', '-')} ppm)")
    matched = [row for row in rows if row["status"] == "matched"]

    if not args.dry_run:
        for take in {row["take"] for row in matched} & set(loose_audio):   # keep loose takes out of scan
            new_path = move(take, interface_dir)
            for row in matched:
                if row["take"] == take: row["take"] = new_path
            log(f"Moved {take.name} into {interface_dir.name}/ so it is not sorted as a clip")
        for row in matched:
            clip = clips_dir / row["clip"]
            sync(clip, row, media_info[clip], args.channel, keep_dir, reports_dir, stale_dirs)

    print(json.dumps([{key: value for key, value in row.items() if key not in INTERNAL_KEYS} for row in rows],
                     indent=2, ensure_ascii=False))
    if args.dry_run:
        log("Dry run: nothing written.")
    else:
        synced = sum(row["status"] == "matched" for row in rows)
        log(f"Done: {synced} of {len(rows)} clip(s) now carry the interface audio. Originals kept in {keep_dir / 'originals'}.")

if __name__ == "__main__":
    main()
