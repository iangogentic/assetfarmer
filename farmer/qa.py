"""QA artifacts: validation.json, contact sheet (+onion overlay), GIF preview."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .despill import residual_key_pixels

CHECKER = ((70, 70, 70), (95, 95, 95))
JITTER_LIMIT_PX = 3.0
RESIDUAL_LIMIT = 400  # strongly key-tinted visible pixels across all frames
FEET_BAND_FRACTION = 0.15


def anchor_jitter(frames: list[Image.Image]) -> list[float]:
    """Ground-anchor stability: centroid drift of the feet/base band.

    The band is fixed in canvas coordinates from frame 0's subject bbox, so a
    choreographed torso lean or a raised arm cannot pollute the measurement —
    only actual translation of the standing base registers (the artifact the
    eye reads as jitter/sliding).
    """
    a0 = np.asarray(frames[0].convert("RGBA"), dtype=np.uint8)[..., 3] > 16
    rows = np.nonzero(a0.any(axis=1))[0]
    if len(rows) == 0:
        return [0.0] * len(frames)
    y0, y1 = int(rows[0]), int(rows[-1]) + 1
    band = (max(y0, int(y1 - (y1 - y0) * FEET_BAND_FRACTION)), y1)
    ref = None
    out = []
    for f in frames:
        a = np.asarray(f.convert("RGBA"), dtype=np.uint8)[..., 3]
        m = a[band[0]:band[1]] > 16
        ys, xs = np.nonzero(m)
        if len(xs) == 0:
            out.append(float("inf"))
            continue
        c = (float(xs.mean()), float(ys.mean()))
        if ref is None:
            ref = c
        out.append(float(np.hypot(c[0] - ref[0], c[1] - ref[1])))
    return out


def _checkerboard(w: int, h: int, sq: int = 16) -> Image.Image:
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    yy, xx = np.mgrid[0:h, 0:w]
    m = ((yy // sq) + (xx // sq)) % 2 == 0
    arr[m] = CHECKER[0]
    arr[~m] = CHECKER[1]
    return Image.fromarray(arr)


def contact_sheet(frames: list[Image.Image], out_path: Path, label: str = "") -> Image.Image:
    """Frames side by side on checkerboard + a 50%-opacity onion overlay panel."""
    w, h = frames[0].size
    gap = 6
    n = len(frames)
    total_w = (n + 1) * (w + gap) + gap
    sheet = Image.new("RGB", (total_w, h + 2 * gap + 20), (25, 25, 28))
    d = ImageDraw.Draw(sheet)
    for i, f in enumerate(frames):
        x = gap + i * (w + gap)
        bg = _checkerboard(w, h)
        bg.paste(f, (0, 0), f)
        sheet.paste(bg, (x, gap + 20))
        d.text((x + 2, 4), f"f{i}", fill=(240, 220, 120))
    # onion overlay: every frame at 50% over frame 0
    onion = _checkerboard(w, h).convert("RGBA")
    onion.alpha_composite(frames[0])
    for f in frames[1:]:
        faded = f.copy()
        a = faded.getchannel("A").point(lambda v: v // 2)
        faded.putalpha(a)
        onion.alpha_composite(faded)
    x = gap + n * (w + gap)
    sheet.paste(onion.convert("RGB"), (x, gap + 20))
    d.text((x + 2, 4), "onion", fill=(120, 220, 240))
    if label:
        d.text((gap, h + gap + 22), label, fill=(200, 200, 200))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return sheet


def gif_preview(frames: list[Image.Image], out_path: Path, fps: float = 8.0,
                bg: tuple[int, int, int] = (34, 34, 38)) -> None:
    """Animated GIF at declared fps, composited on a dark background."""
    flat = []
    for f in frames:
        base = Image.new("RGB", f.size, bg)
        base.paste(f, (0, 0), f)
        flat.append(base)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    flat[0].save(out_path, save_all=True, append_images=flat[1:],
                 duration=max(20, round(1000 / fps)), loop=0)


def validate(frames: list[Image.Image], torso_jitter_px: list[float],
             declared: int, out_dir: Path, *, fps: float = 8.0,
             name: str = "run") -> dict:
    """Write validation.json + contact sheet + GIF; return the report dict."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    anchor = anchor_jitter(frames)
    per_frame = []
    residual_total = 0
    for i, f in enumerate(frames):
        arr = np.asarray(f.convert("RGBA"), dtype=np.uint8)
        ys, xs = np.nonzero(arr[..., 3] > 16)
        bbox = ([int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
                if len(xs) else None)
        res = residual_key_pixels(f)
        residual_total += res
        per_frame.append({
            "index": i, "alpha_bbox": bbox,
            "alpha_pixels": int((arr[..., 3] > 16).sum()),
            "anchor_jitter_px": round(anchor[i], 2),
            "torso_motion_px": round(torso_jitter_px[i], 2) if i < len(torso_jitter_px) else None,
            "residual_key_pixels": res,
        })
    max_jitter = max(anchor) if anchor else 0.0
    max_motion = max(torso_jitter_px) if torso_jitter_px else 0.0
    report = {
        "name": name,
        "frames_declared": declared,
        "frames_found": len(frames),
        "canvas": list(frames[0].size),
        "fps": fps,
        "per_frame": per_frame,
        "max_anchor_jitter_px": round(max_jitter, 2),
        "max_torso_motion_px": round(max_motion, 2),  # informational: includes choreographed motion
        "residual_key_pixels_total": residual_total,
        "checks": {
            "frame_count": len(frames) == declared,
            "jitter_under_limit": max_jitter <= JITTER_LIMIT_PX,
            "residual_key_under_limit": residual_total <= RESIDUAL_LIMIT,
        },
    }
    report["pass"] = all(report["checks"].values())
    (out_dir / "validation.json").write_text(json.dumps(report, indent=1))
    contact_sheet(frames, out_dir / "contact-sheet.png",
                  label=f"{name} | jitter {max_jitter:.1f}px | residual {residual_total}px | "
                        f"{'PASS' if report['pass'] else 'FAIL'}")
    gif_preview(frames, out_dir / "preview.gif", fps=fps)
    return report
