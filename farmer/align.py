"""Frame registration + canvas-lock packing.

Torso-weighted registration (sprite-gen's strategy): find the integer shift
maximizing alpha overlap of the UPPER 65% of each frame vs frame 0 — legs and
gesture arms are excluded from the vote, so a raised arm can't drag the body.
Then one global alpha-centroid x-centering (applied to all frames equally so
relative registration survives). Canvas-lock: all frames of all actions of a
character share one canvas size, so on-screen scale is constant.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

TORSO_FRACTION = 0.65
MAX_SHIFT = 32
MIN_ALPHA = 16


@dataclass
class AlignResult:
    frames: list[Image.Image]        # aligned, canvas-locked RGBA frames
    work_frames: list[Image.Image]   # aligned full working-canvas frames (pre-crop)
    shifts: list[tuple[int, int]]    # (dx, dy) applied per frame
    canvas_box: tuple[int, int, int, int]
    torso_jitter_px: list[float]     # residual torso-centroid distance vs frame 0


def _alpha(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("RGBA"), dtype=np.uint8)[..., 3]


def _paste_initial(frames: list[Image.Image], canvas_w: int, canvas_h: int,
                   baseline: int) -> list[np.ndarray]:
    """Initial placement: alpha-centroid x at canvas center, bbox bottom on baseline."""
    placed = []
    for f in frames:
        arr = np.asarray(f.convert("RGBA"), dtype=np.uint8)
        a = arr[..., 3].astype(np.float64)
        total = a.sum()
        cx = float((a.sum(axis=0) * (np.arange(arr.shape[1]) + 0.5)).sum() / total) if total else arr.shape[1] / 2
        x0 = int(round(canvas_w / 2 - cx))
        y0 = baseline - arr.shape[0]
        canvas = np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)
        # clip-safe paste
        sy0, sx0 = max(0, -y0), max(0, -x0)
        dy0, dx0 = max(0, y0), max(0, x0)
        hh = min(arr.shape[0] - sy0, canvas_h - dy0)
        ww = min(arr.shape[1] - sx0, canvas_w - dx0)
        if hh > 0 and ww > 0:
            canvas[dy0:dy0 + hh, dx0:dx0 + ww] = arr[sy0:sy0 + hh, sx0:sx0 + ww]
        placed.append(canvas)
    return placed


def _torso_mask(canvas: np.ndarray) -> np.ndarray:
    """Alpha mask restricted to the upper TORSO_FRACTION of the subject's rows."""
    a = canvas[..., 3] > MIN_ALPHA
    rows = np.nonzero(a.any(axis=1))[0]
    if len(rows) == 0:
        return a
    y0, y1 = rows[0], rows[-1] + 1
    cut = y0 + int((y1 - y0) * TORSO_FRACTION)
    out = a.copy()
    out[cut:] = False
    return out


def _best_shift(ref_mask: np.ndarray, mask: np.ndarray, max_shift: int = MAX_SHIFT) -> tuple[int, int]:
    """(dx, dy) maximizing overlap(ref, shift(mask)) via FFT cross-correlation."""
    a = ref_mask.astype(np.float64)
    b = mask.astype(np.float64)
    corr = np.real(np.fft.ifft2(np.fft.fft2(a) * np.conj(np.fft.fft2(b))))
    corr = np.fft.fftshift(corr)
    cy, cx = corr.shape[0] // 2, corr.shape[1] // 2
    win = corr[cy - max_shift:cy + max_shift + 1, cx - max_shift:cx + max_shift + 1]
    iy, ix = np.unravel_index(np.argmax(win), win.shape)
    return int(ix - max_shift), int(iy - max_shift)


def _shift_canvas(canvas: np.ndarray, dx: int, dy: int) -> np.ndarray:
    out = np.zeros_like(canvas)
    h, w = canvas.shape[:2]
    sy0, sx0 = max(0, -dy), max(0, -dx)
    dy0, dx0 = max(0, dy), max(0, dx)
    hh, ww = h - abs(dy), w - abs(dx)
    if hh > 0 and ww > 0:
        out[dy0:dy0 + hh, dx0:dx0 + ww] = canvas[sy0:sy0 + hh, sx0:sx0 + ww]
    return out


def _torso_centroid(canvas: np.ndarray) -> tuple[float, float]:
    m = _torso_mask(canvas)
    ys, xs = np.nonzero(m)
    if len(xs) == 0:
        return (canvas.shape[1] / 2, canvas.shape[0] / 2)
    return (float(xs.mean()), float(ys.mean()))


def align_frames(frames: list[Image.Image], cell_w: int, cell_h: int,
                 *, pad: int = 12) -> AlignResult:
    """Register frames to frame 0, x-center globally, crop to a shared box."""
    canvas_w, canvas_h = cell_w + 2 * MAX_SHIFT, cell_h + 2 * MAX_SHIFT
    baseline = canvas_h - MAX_SHIFT - 4
    placed = _paste_initial(frames, canvas_w, canvas_h, baseline)

    ref_mask = _torso_mask(placed[0])
    shifts = [(0, 0)]
    aligned = [placed[0]]
    for canvas in placed[1:]:
        dx, dy = _best_shift(ref_mask, _torso_mask(canvas))
        aligned.append(_shift_canvas(canvas, dx, dy))
        shifts.append((dx, dy))

    # Global x-centering on frame 0's full alpha centroid (same offset for all).
    a0 = aligned[0][..., 3].astype(np.float64)
    total = a0.sum()
    cx0 = float((a0.sum(axis=0) * (np.arange(canvas_w) + 0.5)).sum() / total) if total else canvas_w / 2
    gdx = int(round(canvas_w / 2 - cx0))
    if gdx:
        aligned = [_shift_canvas(c, gdx, 0) for c in aligned]

    # Residual torso jitter vs frame 0.
    ref_c = _torso_centroid(aligned[0])
    jitter = [float(np.hypot(_torso_centroid(c)[0] - ref_c[0],
                             _torso_centroid(c)[1] - ref_c[1])) for c in aligned]

    canvas_box = union_bbox(aligned, pad, canvas_w, canvas_h)
    x0, y0, x1, y1 = canvas_box
    out = [Image.fromarray(c[y0:y1, x0:x1], "RGBA") for c in aligned]
    work = [Image.fromarray(c, "RGBA") for c in aligned]
    return AlignResult(frames=out, work_frames=work, shifts=shifts,
                       canvas_box=canvas_box, torso_jitter_px=jitter)


def union_bbox(canvases: list[np.ndarray], pad: int, w: int, h: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = w, h, 0, 0
    for c in canvases:
        ys, xs = np.nonzero(c[..., 3] > MIN_ALPHA)
        if len(xs) == 0:
            continue
        x0, y0 = min(x0, int(xs.min())), min(y0, int(ys.min()))
        x1, y1 = max(x1, int(xs.max()) + 1), max(y1, int(ys.max()) + 1)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("all frames empty — cannot compute canvas box")
    return (max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad))


# --- canvas lock across actions ----------------------------------------------

def load_canvas_lock(char_dir: Path) -> dict | None:
    p = Path(char_dir) / "canvas.json"
    return json.loads(p.read_text()) if p.is_file() else None


def save_canvas_lock(char_dir: Path, cell_w: int, cell_h: int,
                     canvas_box: tuple[int, int, int, int]) -> None:
    p = Path(char_dir) / "canvas.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"cell_w": cell_w, "cell_h": cell_h,
                             "canvas_box": list(canvas_box)}, indent=1))


def merge_canvas_box(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
