"""Environment plane cutter (P2).

Given a plate PNG + named regions (bbox hints), cut each region to a
full-plate-size RGBA layer with a feathered alpha edge, inpaint-fill the holes
in the base plate (iterative neighbor-mean fill — PIL/numpy only), and export
planes/ + planes.json with z-order and parallax speed suggestions.

Regions JSON format (list):
  [{"name": "racks", "bbox": [x, y, w, h], "z": 2, "parallax": 0.6}, ...]
z: higher = nearer the camera (drawn later). parallax: suggested scroll factor
(0 = locked to background, 1 = full foreground speed); auto-derived from z if
omitted.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

FEATHER_PX = 2


def _feathered_mask(w: int, h: int, bbox: tuple[int, int, int, int]) -> np.ndarray:
    """Float mask 0..1: 1 inside bbox, ramping to 0 over FEATHER_PX at the border."""
    x, y, bw, bh = bbox
    mask = np.zeros((h, w), dtype=np.float32)
    mask[y:y + bh, x:x + bw] = 1.0
    im = Image.fromarray((mask * 255).astype(np.uint8))
    im = im.filter(ImageFilter.GaussianBlur(FEATHER_PX / 2))
    out = np.asarray(im, dtype=np.float32) / 255.0
    # keep the interior fully opaque (blur softens both sides; clamp inside)
    inner = FEATHER_PX
    if bw > 2 * inner and bh > 2 * inner:
        out[y + inner:y + bh - inner, x + inner:x + bw - inner] = 1.0
    return out


def inpaint(plate: np.ndarray, hole: np.ndarray, *, blur: float = 1.5,
            max_iters: int = 4000) -> np.ndarray:
    """Iterative neighbor-mean fill of `hole` (boolean) in plate RGB (uint8)."""
    def _shift(arr: np.ndarray, dy: int, dx: int) -> np.ndarray:
        """Shift with zero fill (no wraparound)."""
        out = np.zeros_like(arr)
        h, w = arr.shape[:2]
        sy0, sx0 = max(0, -dy), max(0, -dx)
        dy0, dx0 = max(0, dy), max(0, dx)
        hh, ww = h - abs(dy), w - abs(dx)
        out[dy0:dy0 + hh, dx0:dx0 + ww] = arr[sy0:sy0 + hh, sx0:sx0 + ww]
        return out

    img = plate.astype(np.float32).copy()
    known = ~hole
    img[hole] = 0.0
    kf = known.astype(np.float32)
    it = 0
    while not kf.all() and it < max_iters:
        it += 1
        acc = np.zeros_like(img)
        cnt = np.zeros_like(kf)
        weighted = img * kf[..., None]
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            acc += _shift(weighted, dy, dx)
            cnt += _shift(kf, dy, dx)
        newly = (kf == 0) & (cnt > 0)
        if not newly.any():
            break
        img[newly] = acc[newly] / cnt[newly][..., None]
        kf[newly] = 1.0
    out = np.clip(img, 0, 255).astype(np.uint8)
    # The neighbor-mean fill leaves directional streaks over large holes.
    # Blend a heavily blurred version into the hole INTERIOR (edges keep the
    # neighbor-matched fill so the seam stays invisible).
    if blur > 0 and hole.any():
        big = np.asarray(Image.fromarray(out).filter(ImageFilter.GaussianBlur(18)),
                         dtype=np.float32)
        interior = Image.fromarray((hole * 255).astype(np.uint8)).filter(
            ImageFilter.MinFilter(9))  # erode ~4px
        w = np.asarray(interior.filter(ImageFilter.GaussianBlur(6)),
                       dtype=np.float32) / 255.0
        w[~hole] = 0.0
        blended = out.astype(np.float32) * (1 - w[..., None]) + big * w[..., None]
        out = np.clip(blended, 0, 255).astype(np.uint8)
    return out


def cut_planes(plate_path: Path, regions: list[dict], out_dir: Path) -> dict:
    plate_img = Image.open(plate_path).convert("RGB")
    plate = np.asarray(plate_img, dtype=np.uint8)
    h, w = plate.shape[:2]
    out_dir = Path(out_dir)
    planes_dir = out_dir / "planes"
    planes_dir.mkdir(parents=True, exist_ok=True)

    entries = []
    hole_total = np.zeros((h, w), dtype=bool)
    zs = [r.get("z", i + 1) for i, r in enumerate(regions)]
    zmax = max(zs) if zs else 1
    for i, region in enumerate(regions):
        name = region["name"]
        x, y, bw, bh = [int(v) for v in region["bbox"]]
        x, y = max(0, x), max(0, y)
        bw, bh = min(bw, w - x), min(bh, h - y)
        if bw <= 0 or bh <= 0:
            raise ValueError(f"region {name!r} bbox out of plate bounds")
        z = int(region.get("z", i + 1))
        parallax = float(region.get("parallax", round(0.2 + 0.8 * z / zmax, 2)))
        mask = _feathered_mask(w, h, (x, y, bw, bh))
        layer = np.dstack([plate, (mask * 255).astype(np.uint8)])
        # crop layer to bbox + feather margin to keep files small
        m = FEATHER_PX * 2
        cx0, cy0 = max(0, x - m), max(0, y - m)
        cx1, cy1 = min(w, x + bw + m), min(h, y + bh + m)
        crop = layer[cy0:cy1, cx0:cx1]
        fname = f"{z:02d}-{name}.png"
        Image.fromarray(crop, "RGBA").save(planes_dir / fname, optimize=True)
        hole_total |= mask > 0.5
        entries.append({"name": name, "file": f"planes/{fname}",
                        "x": int(cx0), "y": int(cy0),
                        "w": int(cx1 - cx0), "h": int(cy1 - cy0),
                        "bbox": [x, y, bw, bh], "z": z, "parallax": parallax})

    base = inpaint(plate, hole_total)
    Image.fromarray(base).save(out_dir / "base-plate.png", optimize=True)

    manifest = {
        "source": str(plate_path),
        "plate_size": {"w": w, "h": h},
        "base": "base-plate.png",
        "base_parallax": 0.1,
        "planes": sorted(entries, key=lambda e: e["z"]),
    }
    (out_dir / "planes.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def composite_check(out_dir: Path) -> dict:
    """Recomposite base + planes and diff against the source plate."""
    out_dir = Path(out_dir)
    manifest = json.loads((out_dir / "planes.json").read_text())
    src = np.asarray(Image.open(manifest["source"]).convert("RGB"), dtype=np.int16)
    comp = Image.open(out_dir / manifest["base"]).convert("RGBA")
    for e in manifest["planes"]:
        layer = Image.open(out_dir / e["file"]).convert("RGBA")
        comp.alpha_composite(layer, (e["x"], e["y"]))
    comp_arr = np.asarray(comp.convert("RGB"), dtype=np.int16)
    diff = np.abs(comp_arr - src)
    report = {
        "mean_abs_diff": round(float(diff.mean()), 3),
        "max_abs_diff": int(diff.max()),
        "pct_pixels_off_by_8+": round(float((diff.max(axis=-1) >= 8).mean() * 100), 2),
    }
    Image.fromarray(np.clip(diff * 4, 0, 255).astype(np.uint8)).save(out_dir / "composite-diff.png")
    comp.convert("RGB").save(out_dir / "composite-check.png")
    return report
