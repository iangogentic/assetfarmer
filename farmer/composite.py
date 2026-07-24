"""Composite-back + overlay extraction (the P2.5 pixel ops).

Composite-back is the code-level identity guarantee for object states: after a
state generation is registered to the anchor, the anchor's pixels are pasted
back everywhere OUTSIDE the declared/detected change region, so two states of
one object are pixel-identical except where they should differ (a lamp that
shifts 2px on toggle reads as a bug; edit models drift a few px — code doesn't).

Also here: emissive glow separation (screen-blend layer PNG) and day/night
lighting-overlay extraction (per-pixel ratio -> multiply map + screen map),
so one generated variant yields both a baked plate and an animatable overlay.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

MIN_ALPHA = 16


def _rgba(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("RGBA"), dtype=np.uint8)


def _alpha_bbox(arr: np.ndarray) -> tuple[int, int, int, int] | None:
    ys, xs = np.nonzero(arr[..., 3] > MIN_ALPHA)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _best_shift_masks(ref: np.ndarray, mov: np.ndarray, max_shift: int = 48) -> tuple[int, int]:
    """(dx, dy) maximizing overlap via FFT cross-correlation (whole silhouette)."""
    a = ref.astype(np.float64)
    b = mov.astype(np.float64)
    corr = np.real(np.fft.ifft2(np.fft.fft2(a) * np.conj(np.fft.fft2(b))))
    corr = np.fft.fftshift(corr)
    cy, cx = corr.shape[0] // 2, corr.shape[1] // 2
    y0, y1 = max(0, cy - max_shift), cy + max_shift + 1
    x0, x1 = max(0, cx - max_shift), cx + max_shift + 1
    win = corr[y0:y1, x0:x1]
    iy, ix = np.unravel_index(np.argmax(win), win.shape)
    return int(ix + x0 - cx), int(iy + y0 - cy)


def register_to_anchor(anchor: Image.Image, candidate: Image.Image,
                       *, max_shift: int = 48, rescale: bool = True) -> Image.Image:
    """Place `candidate` on the anchor's canvas, whole-silhouette registered.

    Rigid-object registration (spec §4.3): torso weighting is meaningless for a
    lamp — use the full alpha silhouette. If `rescale`, the candidate is scaled
    so its alpha bbox height matches the anchor's (guards against cell-scale
    vs anchor-scale mismatch), then shifted to maximum silhouette overlap.
    """
    a_arr = _rgba(anchor)
    H, W = a_arr.shape[:2]
    cand = candidate.convert("RGBA")
    c_bbox = cand.getbbox()
    a_bbox = _alpha_bbox(a_arr)
    if c_bbox is None or a_bbox is None:
        raise ValueError("register_to_anchor: empty alpha in anchor or candidate")

    sub = cand.crop(c_bbox)
    if rescale:
        target_h = a_bbox[3] - a_bbox[1]
        scale = target_h / sub.height
        # only correct GROSS scale mismatch (cross-canvas adoption). Small
        # deltas are usually a legitimate silhouette change (a glow extending
        # the bbox) — rescaling on those would distort the object.
        if abs(scale - 1.0) > 0.10:
            sub = sub.resize((max(1, round(sub.width * scale)),
                              max(1, round(sub.height * scale))),
                             Image.Resampling.LANCZOS)

    # initial placement: bbox centers coincide
    ax = (a_bbox[0] + a_bbox[2]) // 2
    ay = (a_bbox[1] + a_bbox[3]) // 2
    px = ax - sub.width // 2
    py = ay - sub.height // 2
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.paste(sub, (px, py))

    ref_mask = a_arr[..., 3] > MIN_ALPHA
    mov_mask = _rgba(canvas)[..., 3] > MIN_ALPHA
    dx, dy = _best_shift_masks(ref_mask, mov_mask, max_shift)
    if dx or dy:
        shifted = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        shifted.paste(sub, (px + dx, py + dy))
        canvas = shifted
    return canvas


def _dilate(mask: np.ndarray, px: int) -> np.ndarray:
    out = mask.copy()
    for _ in range(px):
        p = np.pad(out, 1)
        d = np.zeros_like(out)
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                d |= p[dy:dy + out.shape[0], dx:dx + out.shape[1]]
        out = d
    return out


def _components(mask: np.ndarray) -> list[np.ndarray]:
    """4-connected boolean components (scanline flood fill)."""
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    comps = []
    idx = np.argwhere(mask)
    cur = 0
    for sy, sx in idx:
        if labels[sy, sx]:
            continue
        cur += 1
        stack = [(int(sy), int(sx))]
        labels[sy, sx] = cur
        pix = []
        while stack:
            y, x = stack.pop()
            pix.append((y, x))
            if y > 0 and mask[y - 1, x] and not labels[y - 1, x]:
                labels[y - 1, x] = cur; stack.append((y - 1, x))
            if y < h - 1 and mask[y + 1, x] and not labels[y + 1, x]:
                labels[y + 1, x] = cur; stack.append((y + 1, x))
            if x > 0 and mask[y, x - 1] and not labels[y, x - 1]:
                labels[y, x - 1] = cur; stack.append((y, x - 1))
            if x < w - 1 and mask[y, x + 1] and not labels[y, x + 1]:
                labels[y, x + 1] = cur; stack.append((y, x + 1))
        m = np.zeros((h, w), dtype=bool)
        ys = np.array([p[0] for p in pix]); xs = np.array([p[1] for p in pix])
        m[ys, xs] = True
        comps.append(m)
    return comps


def _erode(mask: np.ndarray, px: int) -> np.ndarray:
    return ~_dilate(~mask, px)


def auto_change_region(anchor: Image.Image, state: Image.Image, *,
                       tol: int = 16, alpha_tol: int = 32, dilate_px: int = 3,
                       min_area: int = 24, rim_px: int = 2,
                       open_px: int = 1) -> tuple[np.ndarray, tuple[int, int, int, int] | None]:
    """Detect where a state genuinely differs from the anchor.

    diff mask = (any RGB channel differs > tol on visible pixels) OR (alpha
    differs > alpha_tol), minus a `rim_px` band around the anchor's silhouette
    edge (double-resampled AA rims shimmer hard and are never a semantic
    change), morphologically OPENED by `open_px` (kills 1px shimmer lines
    along interior color boundaries), then dilated `dilate_px` with components
    under `min_area` px dropped. Returns (mask, bbox) where bbox is
    [x, y, w, h] of the union of surviving components (None if no real change
    was found). A real change loses at most its thinnest rim to these filters
    — and the dilation gives it back.
    """
    a = _rgba(anchor).astype(np.int16)
    s = _rgba(state).astype(np.int16)
    if a.shape != s.shape:
        raise ValueError("auto_change_region requires same-canvas images")
    both_visible = (a[..., 3] > MIN_ALPHA) & (s[..., 3] > MIN_ALPHA)
    rgb_diff = (np.abs(a[..., :3] - s[..., :3]).max(axis=-1) > tol) & both_visible
    alpha_diff = np.abs(a[..., 3] - s[..., 3]) > alpha_tol
    raw = rgb_diff | alpha_diff
    if rim_px > 0:
        a_vis = a[..., 3] > MIN_ALPHA
        rim = _dilate(a_vis, rim_px) & ~_erode(a_vis, rim_px)
        raw &= ~rim
    if open_px > 0 and raw.any():
        raw = _dilate(_erode(raw, open_px), open_px)
    if not raw.any():
        return np.zeros(raw.shape, dtype=bool), None
    grown = _dilate(raw, dilate_px)
    keep = np.zeros(raw.shape, dtype=bool)
    for comp in _components(grown):
        if int(comp.sum()) >= min_area:
            keep |= comp
    if not keep.any():
        return keep, None
    ys, xs = np.nonzero(keep)
    x0, y0 = int(xs.min()), int(ys.min())
    bbox = (x0, y0, int(xs.max()) + 1 - x0, int(ys.max()) + 1 - y0)
    return keep, bbox


def composite_back(anchor: Image.Image, state: Image.Image,
                   region: tuple[int, int, int, int]) -> Image.Image:
    """Paste anchor pixels everywhere outside `region` [x, y, w, h].

    Inside the region the state's pixels are kept verbatim. Outside it the
    result is the anchor, bit-for-bit — the guarantee QA asserts.
    """
    a = _rgba(anchor).copy()
    s = _rgba(state)
    if a.shape != s.shape:
        raise ValueError("composite_back requires same-canvas images")
    x, y, w, h = [int(v) for v in region]
    H, W = a.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"composite_back: empty/out-of-bounds region {region}")
    a[y0:y1, x0:x1] = s[y0:y1, x0:x1]
    return Image.fromarray(a, "RGBA")


def verify_outside_region(anchor: Image.Image, state: Image.Image,
                          region: tuple[int, int, int, int]) -> dict:
    """Count pixels outside `region` that differ at all (must be 0 post composite-back)."""
    a = _rgba(anchor).astype(np.int16)
    s = _rgba(state).astype(np.int16)
    x, y, w, h = [int(v) for v in region]
    mask = np.ones(a.shape[:2], dtype=bool)
    H, W = a.shape[:2]
    mask[max(0, y):min(H, y + h), max(0, x):min(W, x + w)] = False
    diff = (np.abs(a - s).max(axis=-1) > 0) & mask
    return {"outside_pixels_checked": int(mask.sum()),
            "outside_pixels_different": int(diff.sum()),
            "identical_outside_region": bool(not diff.any())}


# --- emissive glow separation -------------------------------------------------

def extract_glow(on: Image.Image, off: Image.Image, *,
                 threshold: int = 10, blur: float = 2.0) -> Image.Image:
    """Separate the emissive glow of `on` vs `off` into a screen-blend layer.

    Solves screen(off, glow) == on per channel: glow = (on - off) / (1 - off),
    clipped to [0, 1] (only brightening is representable in screen blend).
    Values under `threshold` (of 255) are zeroed, then softened with a small
    gaussian so the runtime can pulse the layer without banding. Returned as
    RGBA: RGB = screen layer (black = no effect), alpha = per-pixel intensity
    (max channel) so normal-blend runtimes get a usable falloff too.
    """
    n = _rgba(on).astype(np.float64) / 255.0
    d = _rgba(off).astype(np.float64) / 255.0
    if n.shape != d.shape:
        raise ValueError("extract_glow requires same-canvas images")
    # premultiply against transparent black so alpha differences (a glow that
    # extends past the off-state silhouette) contribute correctly
    n_rgb = n[..., :3] * n[..., 3:4]
    d_rgb = d[..., :3] * d[..., 3:4]
    denom = np.clip(1.0 - d_rgb, 1e-4, 1.0)
    glow = np.clip((n_rgb - d_rgb) / denom, 0.0, 1.0)
    glow_u8 = (glow * 255).astype(np.uint8)
    glow_u8[glow_u8 < threshold] = 0
    im = Image.fromarray(glow_u8, "RGB")
    if blur > 0:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    arr = np.asarray(im, dtype=np.uint8)
    alpha = arr.max(axis=-1)
    return Image.fromarray(np.dstack([arr, alpha]), "RGBA")


def apply_glow(base: Image.Image, glow: Image.Image, strength: float = 1.0) -> Image.Image:
    """Screen-blend `glow` (RGB layer) over `base` at `strength` (preview/QA)."""
    b = _rgba(base).astype(np.float64) / 255.0
    g = np.asarray(glow.convert("RGB"), dtype=np.float64) / 255.0 * strength
    out_rgb = 1.0 - (1.0 - b[..., :3]) * (1.0 - g)
    out_a = np.maximum(b[..., 3], g.max(axis=-1))
    out = np.dstack([out_rgb, out_a])
    return Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "RGBA")


# --- scene lighting overlay extraction ---------------------------------------

def extract_lighting_overlay(day: Image.Image, night: Image.Image, *,
                             blur: float = 2.0) -> tuple[Image.Image, Image.Image]:
    """Decompose a variant plate into multiply + screen maps over the day plate.

    Per pixel (0..1): where night <= day the change is a darkening,
    multiply = night/day; where night > day it is a brightening,
    screen = (night - day) / (1 - day). Applying both reproduces the night
    plate: out = 1 - (1 - day*multiply) * (1 - screen). Both maps are clipped
    and lightly gaussian-smoothed (kills ratio speckle on near-black pixels)
    so they tween cleanly at runtime; exact reproduction is traded for that
    smoothness and measured by the caller.
    """
    d = np.asarray(day.convert("RGB"), dtype=np.float64) / 255.0
    n = np.asarray(night.convert("RGB"), dtype=np.float64) / 255.0
    if d.shape != n.shape:
        raise ValueError("extract_lighting_overlay requires same-size plates")
    eps = 1.0 / 255.0
    mult = np.clip(n / np.clip(d, eps, 1.0), 0.0, 1.0)
    mult[d < eps] = 1.0          # ratio undefined on black — neutral
    screen = np.clip((n - d) / np.clip(1.0 - d, eps, 1.0), 0.0, 1.0)
    mult_im = Image.fromarray((mult * 255).astype(np.uint8), "RGB")
    screen_im = Image.fromarray((screen * 255).astype(np.uint8), "RGB")
    if blur > 0:
        mult_im = mult_im.filter(ImageFilter.GaussianBlur(blur))
        screen_im = screen_im.filter(ImageFilter.GaussianBlur(blur))
    return mult_im, screen_im


def apply_lighting_overlay(day: Image.Image, mult: Image.Image,
                           screen: Image.Image, strength: float = 1.0) -> Image.Image:
    """Apply extracted maps at `strength` in [0, 1] (0 = day, 1 = full variant)."""
    d = np.asarray(day.convert("RGB"), dtype=np.float64) / 255.0
    m = np.asarray(mult.convert("RGB"), dtype=np.float64) / 255.0
    s = np.asarray(screen.convert("RGB"), dtype=np.float64) / 255.0
    t = float(strength)
    m_t = 1.0 + (m - 1.0) * t
    s_t = s * t
    out = 1.0 - (1.0 - d * m_t) * (1.0 - s_t)
    return Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8), "RGB")


def save_png(im: Image.Image, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, optimize=True)
    return path
