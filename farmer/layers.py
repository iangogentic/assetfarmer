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


# --- silhouette refinement (P2.5 hardening) -----------------------------------
#
# Color-guided region growing in pure numpy, GrabCut-style in spirit: seed a
# foreground color model from the bbox interior and a background model from the
# ring OUTSIDE the bbox, then iterate {assign by color likelihood + spatial
# smoothing -> refit models}. No graph cut — smoothing is a blurred-label
# prior, which is cruder than a min-cut but has no dependencies.

def _kmeans(X: np.ndarray, k: int, iters: int = 12, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    k = min(k, len(X))
    centers = X[rng.choice(len(X), size=k, replace=False)].astype(np.float64)
    for _ in range(iters):
        d = ((X[:, None, :] - centers[None]) ** 2).sum(-1)
        lab = d.argmin(1)
        for j in range(k):
            sel = X[lab == j]
            if len(sel):
                centers[j] = sel.mean(0)
    return centers


def _min_dist2(X: np.ndarray, centers: np.ndarray) -> np.ndarray:
    return ((X[:, None, :] - centers[None]) ** 2).sum(-1).min(1)


def _sample(X: np.ndarray, n: int = 4000, seed: int = 7) -> np.ndarray:
    if len(X) <= n:
        return X
    rng = np.random.default_rng(seed)
    return X[rng.choice(len(X), size=n, replace=False)]


def refine_silhouette(plate: np.ndarray, bbox: tuple[int, int, int, int], *,
                      margin: int = 16, k: int = 5, iters: int = 3,
                      carve_thresh: float = 0.38) -> np.ndarray:
    """Boolean full-plate mask: the object silhouette inside `bbox` [x,y,w,h].

    Strategy (conservative, GrabCut-inspired, pure numpy): fit foreground and
    background color models (kmeans; fg seeded from the bbox interior, bg from
    the margin ring OUTSIDE the bbox), EM-refine them, then CARVE from the
    rectangle only the pixels that are (a) confidently background by color
    (likelihood < carve_thresh) AND (b) connected to the bbox border — i.e.
    background intruding from outside the object. Interior pockets and
    ambiguous pixels stay foreground, so the object body is never eaten.

    Honest scope: this removes background corners/slivers around the object's
    silhouette; it does NOT recover see-through gaps or fine structure, and
    when object and surroundings share color statistics (wood rack in a wood
    room) it degrades gracefully toward the rectangle instead of shredding
    the object. Rectangle mode stays available as the explicit fallback.
    """
    H, W = plate.shape[:2]
    x, y, bw, bh = [int(v) for v in bbox]
    ex0, ey0 = max(0, x - margin), max(0, y - margin)
    ex1, ey1 = min(W, x + bw + margin), min(H, y + bh + margin)
    crop = plate[ey0:ey1, ex0:ex1].astype(np.float64)
    ch, cw = crop.shape[:2]
    # local bbox coords inside the crop
    bx0, by0 = x - ex0, y - ey0
    bx1, by1 = bx0 + bw, by0 + bh

    inside = np.zeros((ch, cw), dtype=bool)
    inside[by0:by1, bx0:bx1] = True
    ring = ~inside                          # margin ring = definite background
    # foreground seed: central 40% patch of the bbox
    fy0 = by0 + int(bh * 0.30); fy1 = by0 + int(bh * 0.70)
    fx0 = bx0 + int(bw * 0.30); fx1 = bx0 + int(bw * 0.70)
    fg_seed = np.zeros((ch, cw), dtype=bool)
    fg_seed[max(by0, fy0):min(by1, fy1), max(bx0, fx0):min(bx1, fx1)] = True

    pix = crop.reshape(-1, 3)
    if not ring.any():                       # bbox covers the whole plate
        return _rect_mask_full(H, W, bbox)
    bg_sample = _sample(pix[ring.reshape(-1)])
    bg_c = _kmeans(bg_sample, k)
    # background model self-fit error: how far a TRUE background pixel
    # typically sits from its nearest bg center (noise floor)
    bg_floor = float(np.mean(_min_dist2(bg_sample, bg_c))) + 1e-6

    # fg model from the central patch. Two variants: "pruned" drops centers
    # the bg model already owns (bbox interiors often show background through
    # gaps — carving needs to treat those colors as background), "full" keeps
    # them (objects genuinely made of surrounding materials — wood rack in a
    # wood room — must keep their wood). Pruned is tried first; if it shreds
    # the object the full model is the retry, then the rectangle.
    patch_px = _sample(pix[fg_seed.reshape(-1)])
    fg_full = _kmeans(patch_px, k)
    d_centers = ((fg_full[:, None, :] - bg_c[None]) ** 2).sum(-1).min(1)
    keep_c = d_centers >= 4.0 * bg_floor
    if keep_c.any() and not keep_c.all():
        fg_variants = [fg_full[keep_c], fg_full]
    else:
        fg_variants = [fg_full]

    # edge map: carving may not cross strong edges (GrabCut-smoothness
    # stand-in) unless the color is overwhelmingly background
    gray = crop.mean(axis=-1)
    gy, gx = np.gradient(gray)
    grad = np.hypot(gx, gy)
    edge_thresh = max(10.0, 2.5 * float(np.median(grad)))
    edge_low = grad < edge_thresh

    border = inside.copy()
    border[by0 + 2:by1 - 2, bx0 + 2:bx1 - 2] = False   # 2px inner frame

    def _dil(m: np.ndarray) -> np.ndarray:
        p = np.pad(m, 1)
        out = np.zeros_like(m)
        out |= p[0:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, 0:-2] | p[1:-1, 2:]
        return out | m

    t_grow, t_sure = carve_thresh, 0.05
    center_kernel = np.zeros((ch, cw), dtype=bool)
    ky0 = by0 + int(bh * 0.45); ky1 = by0 + int(bh * 0.55)
    kx0 = bx0 + int(bw * 0.45); kx1 = bx0 + int(bw * 0.55)
    center_kernel[ky0:ky1, kx0:kx1] = True

    def _attempt(fg_c: np.ndarray) -> np.ndarray:
        bgc = bg_c
        mask = inside.copy()
        for _ in range(iters):
            dfg = _min_dist2(pix, fg_c)
            dbg = _min_dist2(pix, bgc)
            like = (dbg / np.maximum(dfg + dbg, 1e-9)).reshape(ch, cw)  # 1=>fg
            # background floods inward from the bbox border through smooth
            # background-colored pixels; strong edges stop it unless the pixel
            # is near-certain background
            cand = inside & ((like < t_grow) & edge_low | (like < t_sure))
            carve = cand & border
            for _step in range(ch + cw):
                nxt = _dil(carve) & cand
                if nxt.sum() == carve.sum():
                    break
                carve = nxt
            mask = inside & ~carve
            # refit ONLY the background model (ring + carved intrusions); the
            # fg model stays anchored to the seed so EM cannot drift into
            # relabeling ambiguous object parts
            bg_px = pix[(ring | carve).reshape(-1)]
            if len(bg_px):
                bgc = _kmeans(_sample(bg_px), k)
        return _largest_component_with(mask, center_kernel)

    for fg_c in fg_variants:
        kept = _attempt(fg_c)
        if kept.sum() >= 0.25 * inside.sum():    # coherent object survived
            mask = _fill_small_holes(kept, max_fraction=0.02)
            full = np.zeros((H, W), dtype=bool)
            full[ey0:ey1, ex0:ex1] = mask
            return full
    return _rect_mask_full(H, W, bbox)           # honest fallback


def _rect_mask_full(H: int, W: int, bbox) -> np.ndarray:
    x, y, bw, bh = [int(v) for v in bbox]
    m = np.zeros((H, W), dtype=bool)
    m[y:y + bh, x:x + bw] = True
    return m


def _label_bool(mask: np.ndarray) -> list[np.ndarray]:
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    comps = []
    cur = 0
    for sy, sx in np.argwhere(mask):
        if labels[sy, sx]:
            continue
        cur += 1
        stack = [(int(sy), int(sx))]
        labels[sy, sx] = cur
        pts = []
        while stack:
            yy, xx = stack.pop()
            pts.append((yy, xx))
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = yy + dy, xx + dx
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not labels[ny, nx]:
                    labels[ny, nx] = cur
                    stack.append((ny, nx))
        m = np.zeros((h, w), dtype=bool)
        ys = np.array([p[0] for p in pts]); xs = np.array([p[1] for p in pts])
        m[ys, xs] = True
        comps.append(m)
    return comps


def _largest_component_with(mask: np.ndarray, must_touch: np.ndarray) -> np.ndarray:
    comps = [c for c in _label_bool(mask) if (c & must_touch).any()]
    if not comps:
        comps = _label_bool(mask)
    if not comps:
        return mask
    return max(comps, key=lambda c: int(c.sum()))


def _fill_small_holes(mask: np.ndarray, max_fraction: float = 0.02) -> np.ndarray:
    """Fill enclosed background pockets smaller than max_fraction of the mask."""
    if not mask.any():
        return mask
    limit = max(16, int(mask.sum() * max_fraction))
    out = mask.copy()
    h, w = mask.shape
    for hole in _label_bool(~mask):
        ys, xs = np.nonzero(hole)
        touches_border = (ys.min() == 0 or xs.min() == 0 or
                          ys.max() == h - 1 or xs.max() == w - 1)
        if not touches_border and int(hole.sum()) <= limit:
            out |= hole
    return out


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


def cut_planes(plate_path: Path, regions: list[dict], out_dir: Path,
               *, refine: str = "rect") -> dict:
    """Cut regions into RGBA planes. `refine` is the default cut mode:
    "rect" (feathered rectangle, the original behavior — safe fallback) or
    "silhouette" (color-guided region growing inside the bbox). A per-region
    "refine" key overrides the global mode."""
    if refine not in ("rect", "silhouette"):
        raise ValueError(f"unknown refine mode {refine!r}")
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
        mode = region.get("refine", refine)
        if mode == "silhouette":
            sil = refine_silhouette(plate, (x, y, bw, bh))
            soft = Image.fromarray((sil * 255).astype(np.uint8)).filter(
                ImageFilter.GaussianBlur(FEATHER_PX / 2))
            mask = np.asarray(soft, dtype=np.float32) / 255.0
            mask[sil & (mask < 1.0)] = np.maximum(mask[sil & (mask < 1.0)], 0.85)
            hole_total |= sil
        else:
            mask = _feathered_mask(w, h, (x, y, bw, bh))
            hole_total |= mask > 0.5
        layer = np.dstack([plate, (mask * 255).astype(np.uint8)])
        # crop layer to bbox + feather margin to keep files small
        m = FEATHER_PX * 2
        cx0, cy0 = max(0, x - m), max(0, y - m)
        cx1, cy1 = min(w, x + bw + m), min(h, y + bh + m)
        crop = layer[cy0:cy1, cx0:cx1]
        fname = f"{z:02d}-{name}.png"
        Image.fromarray(crop, "RGBA").save(planes_dir / fname, optimize=True)
        entries.append({"name": name, "file": f"planes/{fname}",
                        "x": int(cx0), "y": int(cy0),
                        "w": int(cx1 - cx0), "h": int(cy1 - cy0),
                        "bbox": [x, y, bw, bh], "z": z, "parallax": parallax,
                        "refine": mode})

    base = inpaint(plate, hole_total)
    Image.fromarray(base).save(out_dir / "base-plate.png", optimize=True)

    # keep the manifest portable: no absolute paths from this machine
    try:
        src_portable = str(Path(plate_path).resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        src_portable = Path(plate_path).name
    manifest = {
        "source": src_portable,
        "plate_size": {"w": w, "h": h},
        "base": "base-plate.png",
        "base_parallax": 0.1,
        "planes": sorted(entries, key=lambda e: e["z"]),
    }
    (out_dir / "planes.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def composite_check(out_dir: Path, source: Path | None = None) -> dict:
    """Recomposite base + planes and diff against the source plate."""
    out_dir = Path(out_dir)
    manifest = json.loads((out_dir / "planes.json").read_text())
    src_path = Path(source) if source else Path(manifest["source"])
    if not src_path.exists():
        raise FileNotFoundError(
            f"source plate {src_path} not found — pass source= explicitly "
            "(planes.json stores a portable, not absolute, path)")
    src = np.asarray(Image.open(src_path).convert("RGB"), dtype=np.int16)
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
