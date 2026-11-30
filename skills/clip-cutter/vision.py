#!/usr/bin/env python3
"""
vision.py - face detection and person cutout for clip_cutter.py (punch-in zooms, behind-you captions).

Two small Google MediaPipe models, CPU only, Apache-2.0 (free for commercial use):
  - BlazeFace short range (230 KB): where the face is, to aim punch-in zooms and to tell a
    talking-to-camera shot from a screen share (no face, or a small webcam bubble).
  - Selfie segmenter (250 KB): a person mask per frame, for the cutout clip that sits above the
    captions so the words pass behind the speaker. Resolve free has no Magic Mask; this replaces it.

The models download once to ~/clip-sorter/models/ (or $CLIP_MODELS). Needs: pip install mediapipe numpy pillow.
Frames are read with ffmpeg, so no OpenCV.
"""
import json, os, subprocess, sys, urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

MODELS = {
    "face": "https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/latest/blaze_face_short_range.tflite",
    "selfie": "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite",
    "selfie_landscape": "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter_landscape/float16/latest/selfie_segmenter_landscape.tflite",
}

def log(*a): print(*a, file=sys.stderr, flush=True)

def model_path(key):
    d = Path(os.environ.get("CLIP_MODELS") or Path.home() / "clip-sorter" / "models")
    p = d / Path(MODELS[key]).name
    if not p.exists():
        d.mkdir(parents=True, exist_ok=True)
        log(f"downloading {p.name} (once) ...")
        tmp = p.with_suffix(".part")
        urllib.request.urlretrieve(MODELS[key], tmp); tmp.replace(p)
    return str(p)

def _mp():
    os.environ.setdefault("GLOG_minloglevel", "2"); os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    try:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        return mp, BaseOptions, vision
    except ImportError:
        sys.exit("vision: needs MediaPipe. Install it with:  python3 -m pip install mediapipe")

# ---------------------------------------------------------------- frames via ffmpeg
def frames(src, t0, dur, fps, size):
    """Yield RGB uint8 arrays (h, w, 3) from src between t0 and t0+dur at fps, scaled to size=(w, h)."""
    w, h = size
    cmd = ["ffmpeg", "-v", "quiet", "-ss", f"{t0:.4f}", "-t", f"{dur:.4f}", "-i", str(src),
           "-vf", f"fps={fps},scale={w}:{h}:flags=bicubic", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    n = w * h * 3
    try:
        while True:
            buf = p.stdout.read(n)
            if len(buf) < n: break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close(); p.wait()

def grab(src, t, size):
    w, h = size
    r = subprocess.run(["ffmpeg", "-v", "quiet", "-ss", f"{t:.4f}", "-i", str(src), "-frames:v", "1",
                        "-vf", f"scale={w}:{h}:flags=bicubic", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    if len(r.stdout) < w * h * 3: return None
    return np.frombuffer(r.stdout[:w * h * 3], np.uint8).reshape(h, w, 3)

# ---------------------------------------------------------------- faces
class Faces:
    def __init__(self, min_score=0.5):
        mp, BaseOptions, vision = _mp()
        self.mp = mp
        self.det = vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
            base_options=BaseOptions(model_asset_path=model_path("face")), min_detection_confidence=min_score))

    def close(self):
        try: self.det.close()
        except Exception: pass

    def biggest(self, rgb):
        """Largest face as normalized (cx, cy, w, h) in 0..1 of the frame, or None."""
        H, W = rgb.shape[:2]
        res = self.det.detect(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
        best = None
        for d in res.detections:
            b = d.bounding_box
            if best is None or b.width * b.height > best[2] * best[3] * W * H:
                best = ((b.origin_x + b.width / 2) / W, (b.origin_y + b.height / 2) / H, b.width / W, b.height / H)
        return best

def analyze_clips(src, clips, fps, media, samples=5, min_face=0.15):
    """For each clip: is it a talking-to-camera shot, and where is the face.
    Camera shot = a face in most sampled frames, at least `min_face` of the frame height tall.
    A screen share with a small webcam bubble, or no face, is not a camera shot."""
    W, H = media["width"], media["height"]
    k = 640 / max(W, H)                                    # detect on a small copy: faster, same answer
    size = (max(2, int(W * k) // 2 * 2), max(2, int(H * k) // 2 * 2))
    faces = Faces()
    out = []
    for c in clips:
        t0, t1 = float(c["in"] / fps), float(c["out"] / fps)
        hits = []
        for i in range(samples):
            t = t0 + (t1 - t0) * (i + 0.5) / samples
            f = grab(src, t, size)
            b = faces.biggest(f) if f is not None else None
            if b and b[3] >= min_face: hits.append(b)
        cam = len(hits) >= max(1, round(samples * 0.6))
        info = {"camera": cam, "face_hits": len(hits), "samples": samples}
        if hits:
            info["face"] = [round(float(np.median([h[i] for h in hits])), 4) for i in range(4)]   # cx, cy, w, h
        out.append(info)
    faces.close()
    return out

# ---------------------------------------------------------------- punch-in zooms
def plan_zooms(clips, info, cfg):
    """Alternate wide / tight framing at every cut between camera shots, aimed at the face.
    Returns per clip None (leave as is) or {"scale", "ax", "ay"}: zoom by scale around the anchor
    point (ax, ay) in 0..1 of the frame, so the face stays where it was and the frame stays filled."""
    levels = cfg.get("levels") or [1.0, cfg.get("scale", 1.2)]
    out, k = [], 0
    for c, f in zip(clips, info):
        r = c["range"]
        if r.get("zoom") is False or not (f["camera"] or r.get("zoom")):
            out.append(None); k = 0; continue            # screen share or turned off: no zoom, restart pattern
        s = float(r["zoom"]) if isinstance(r.get("zoom"), (int, float)) and r["zoom"] is not True else levels[k % len(levels)]
        k += 1
        ax, ay = (f["face"][0], f["face"][1]) if f.get("face") else (0.5, 0.4)
        ay = max(0.0, ay - f["face"][3] * cfg.get("headroom", 0.15)) if f.get("face") else ay   # a bit above the eyes
        out.append({"scale": round(s, 3), "ax": round(ax, 4), "ay": round(ay, 4)} if s > 1.001 else None)
    return out

def zoom_shift(z):
    """Centre-scale then shift (fraction of W, H, image axes, y down) equal to zooming around the anchor."""
    return (0.5 - z["ax"]) * (z["scale"] - 1), (0.5 - z["ay"]) * (z["scale"] - 1)

def zoom_crop(z, W, H):
    """The source rectangle (x, y, w, h) in px that fills the frame after the zoom (for ffmpeg previews)."""
    s = z["scale"]; cw, ch = W / s, H / s
    return z["ax"] * W * (1 - 1 / s), z["ay"] * H * (1 - 1 / s), cw, ch

# ---------------------------------------------------------------- person cutout
class Cutout:
    """Person mask per frame with soft edges and a little temporal smoothing against flicker."""
    def __init__(self, landscape=False, cfg=None):
        mp, BaseOptions, vision = _mp()
        self.mp, self.cfg = mp, {"low": 0.35, "high": 0.75, "feather": 1.5, "smooth": 0.35, "choke": 1, **(cfg or {})}
        self.seg = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=model_path("selfie_landscape" if landscape else "selfie")),
            output_confidence_masks=True, output_category_mask=False))
        self.prev = None

    def reset(self): self.prev = None

    def close(self):
        try: self.seg.close()
        except Exception: pass

    def alpha(self, rgb):
        H, W = rgb.shape[:2]
        res = self.seg.segment(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
        m = res.confidence_masks[-1].numpy_view().astype(np.float32)   # last channel = person
        if m.ndim == 3: m = m[..., 0]
        if self.prev is not None and self.prev.shape == m.shape:        # light temporal smoothing
            m = m * (1 - self.cfg["smooth"]) + self.prev * self.cfg["smooth"]
        self.prev = m
        c = self.cfg
        m = np.clip((m - c["low"]) / (c["high"] - c["low"]), 0, 1)
        im = Image.fromarray((m * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR)
        if c["choke"]: im = im.filter(ImageFilter.MinFilter(c["choke"] * 2 + 1))   # pull the edge in: no background halo
        if c["feather"]: im = im.filter(ImageFilter.GaussianBlur(c["feather"] * min(W, H) / 1080))
        return im

def render_cutout(src, clips, fps, media, out, cfg=None, region=None):
    """Write the speaker cut out over transparency, the same length and frame rate as the cut, as
    PNG-in-MOV (Resolve reads its alpha). Frames are unzoomed; the timeline gives each piece the same
    zoom as the clip under it. `region` (x, y, w, h in 0..1) limits the cutout to part of the frame,
    e.g. the webcam box of a stream layout."""
    W, H = media["width"], media["height"]
    cut = Cutout(landscape=W > H, cfg=cfg)
    # PNG-in-MOV by default (Resolve reads its alpha everywhere; big: ~2-3 GB a minute at 720p60).
    # "codec": "hevc" uses the Mac's HEVC-with-alpha encoder instead (~30x smaller; needs macOS).
    codec = ["-c:v", "png", "-pix_fmt", "rgba"]
    if (cfg or {}).get("codec") == "hevc":
        codec = ["-c:v", "hevc_videotoolbox", "-alpha_quality", "0.9", "-b:v", "25M", "-tag:v", "hvc1", "-pix_fmt", "bgra"]
    enc = subprocess.Popen(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
                            "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", *codec, str(out)], stdin=subprocess.PIPE)
    box = None
    if region:
        x, y, w, h = region; box = (int(x * W), int(y * H), int((x + w) * W), int((y + h) * H))
    total = sum(c["out"] - c["in"] for c in clips); done = 0
    for c in clips:
        cut.reset()                                        # new shot: don't smooth across the cut
        n = c["out"] - c["in"]
        got = 0
        for rgb in frames(src, float(c["in"] / fps), float(n / fps), float(fps), (W, H)):
            if got >= n: break
            if box:
                sub = rgb[box[1]:box[3], box[0]:box[2]]
                a = Image.new("L", (W, H), 0); a.paste(cut.alpha(sub), box[:2])
            else:
                a = cut.alpha(rgb)
            al = np.asarray(a)
            px = np.dstack([rgb, al]); px[al == 0] = 0        # blank RGB under full transparency: ~10x smaller file
            enc.stdin.write(px.tobytes()); got += 1
        blank = Image.new("RGBA", (W, H), (0, 0, 0, 0)).tobytes()
        for _ in range(n - got): enc.stdin.write(blank)   # keep sync if the decoder came up short
        done += n
        log(f"  cutout {done / fps:5.1f}s / {total / fps:.1f}s")
    enc.stdin.close(); enc.wait(); cut.close()
    if enc.returncode: sys.exit("vision: ffmpeg failed writing the cutout")
    return out

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Check a frame: face box and person mask.")
    ap.add_argument("video"); ap.add_argument("t", type=float); ap.add_argument("out_png")
    a = ap.parse_args()
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "json", a.video], capture_output=True, text=True)
    s = json.loads(r.stdout)["streams"][0]; W, H = s["width"], s["height"]
    f = grab(a.video, a.t, (W, H))
    print("face:", Faces().biggest(f))
    al = Cutout(W > H).alpha(f)
    im = Image.fromarray(f).convert("RGBA"); bg = Image.new("RGBA", im.size, (0, 200, 80, 255))
    im.putalpha(al); bg.alpha_composite(im); bg.convert("RGB").save(a.out_png)
