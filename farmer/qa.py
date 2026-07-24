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
            "torso_jitter_px": round(torso_jitter_px[i], 2) if i < len(torso_jitter_px) else None,
            "residual_key_pixels": res,
        })
    max_jitter = max(torso_jitter_px) if torso_jitter_px else 0.0
    report = {
        "name": name,
        "frames_declared": declared,
        "frames_found": len(frames),
        "canvas": list(frames[0].size),
        "fps": fps,
        "per_frame": per_frame,
        "max_torso_jitter_px": round(max_jitter, 2),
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
