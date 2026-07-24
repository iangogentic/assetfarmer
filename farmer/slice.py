"""Connected-component frame extraction with No-Silent-Fallback.

If the declared frame count cannot be recovered from the components found,
this is a HARD ERROR listing what was found — never a silent guess (the
sprite-gen rule). Small noise components are attached to their nearest seed;
frames are ordered row-major (row band, then x) for grids, plain x for rows.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image

MIN_ALPHA = 16


class SliceError(RuntimeError):
    pass


@dataclass
class Component:
    mask: np.ndarray  # boolean, full-sheet size
    area: int
    bbox: tuple[int, int, int, int]  # x0, y0, x1, y1 (exclusive)
    cx: float
    cy: float


def _label(alpha: np.ndarray) -> list[Component]:
    """4-connected components of alpha > MIN_ALPHA (two-pass BFS, numpy-assisted)."""
    on = alpha > MIN_ALPHA
    h, w = on.shape
    labels = np.zeros((h, w), dtype=np.int32)
    current = 0
    comps: list[Component] = []
    on_idx = np.argwhere(on)
    for y0, x0 in on_idx:
        if labels[y0, x0]:
            continue
        current += 1
        stack = [(int(y0), int(x0))]
        labels[y0, x0] = current
        pix = []
        while stack:
            y, x = stack.pop()
            pix.append((y, x))
            if y > 0 and on[y - 1, x] and not labels[y - 1, x]:
                labels[y - 1, x] = current; stack.append((y - 1, x))
            if y < h - 1 and on[y + 1, x] and not labels[y + 1, x]:
                labels[y + 1, x] = current; stack.append((y + 1, x))
            if x > 0 and on[y, x - 1] and not labels[y, x - 1]:
                labels[y, x - 1] = current; stack.append((y, x - 1))
            if x < w - 1 and on[y, x + 1] and not labels[y, x + 1]:
                labels[y, x + 1] = current; stack.append((y, x + 1))
        ys = np.array([p[0] for p in pix]); xs = np.array([p[1] for p in pix])
        mask = np.zeros((h, w), dtype=bool)
        mask[ys, xs] = True
        comps.append(Component(mask=mask, area=len(pix),
                               bbox=(int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1),
                               cx=float(xs.mean()), cy=float(ys.mean())))
    return comps


def slice_frames(sheet: Image.Image, declared: int, rows: int, cols: int,
                 *, min_seed_fraction: float = 0.10) -> list[Image.Image]:
    """Extract `declared` frames from a despilled RGBA sheet.

    Seeds = the `declared` largest components (each must be at least
    min_seed_fraction of the largest — otherwise a real frame is probably
    fused/missing -> hard error). Noise components attach to the nearest seed.
    Returned frames are full-cell-sized crops? No — full-subject crops packed
    later; here each frame keeps the sheet coordinate system via its mask.
    """
    rgba = np.asarray(sheet.convert("RGBA"), dtype=np.uint8)
    comps = _label(rgba[..., 3])
    if not comps:
        raise SliceError("no visible components at all after despill")
    comps.sort(key=lambda c: -c.area)
    if len(comps) < declared:
        listing = ", ".join(f"area={c.area} bbox={c.bbox}" for c in comps)
        raise SliceError(
            f"declared {declared} frames but only {len(comps)} components found "
            f"(frames touching/fused?). Components: [{listing}]. "
            f"Regenerate the sheet or fix containment — no silent fallback.")
    seeds = comps[:declared]
    smallest = seeds[-1].area
    largest = seeds[0].area
    if smallest < largest * min_seed_fraction:
        listing = ", ".join(f"area={c.area} bbox={c.bbox}" for c in comps[:declared + 3])
        raise SliceError(
            f"declared {declared} frames but the {declared}-th largest component "
            f"(area {smallest}) is <{min_seed_fraction:.0%} of the largest ({largest}) — "
            f"likely fused frames plus noise. Components: [{listing}]. No silent fallback.")

    # Attach noise to nearest seed (centroid distance).
    for noise in comps[declared:]:
        nearest = min(seeds, key=lambda s: (s.cx - noise.cx) ** 2 + (s.cy - noise.cy) ** 2)
        nearest.mask |= noise.mask
        x0, y0, x1, y1 = nearest.bbox
        nx0, ny0, nx1, ny1 = noise.bbox
        nearest.bbox = (min(x0, nx0), min(y0, ny0), max(x1, nx1), max(y1, ny1))

    # Order row-major: bucket by row band (cell height), then x.
    sheet_h = rgba.shape[0]
    cell_h = sheet_h / rows
    seeds.sort(key=lambda s: (int(s.cy // cell_h), s.cx))

    frames = []
    for s in seeds:
        x0, y0, x1, y1 = s.bbox
        crop = rgba[y0:y1, x0:x1].copy()
        crop[~s.mask[y0:y1, x0:x1]] = 0
        frames.append(Image.fromarray(crop, "RGBA"))
    return frames


def slice_by_grid(sheet: Image.Image, rows: int, cols: int, declared: int) -> list[Image.Image]:
    """Explicit fallback the agent may choose: cut by grid lines, keep each
    cell's largest component (+ attached noise). Not silent — caller opts in."""
    rgba = np.asarray(sheet.convert("RGBA"), dtype=np.uint8)
    h, w = rgba.shape[:2]
    ch, cw = h // rows, w // cols
    frames: list[Image.Image] = []
    for r in range(rows):
        for c in range(cols):
            if len(frames) >= declared:
                break
            cell = rgba[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw].copy()
            comps = _label(cell[..., 3])
            if not comps:
                raise SliceError(f"grid cell (row {r + 1}, col {c + 1}) is empty")
            comps.sort(key=lambda cc: -cc.area)
            keep = comps[0].mask.copy()
            for noise in comps[1:]:
                if noise.area >= comps[0].area * 0.02:
                    keep |= noise.mask  # significant detached part (glow, prop)
            cell[~keep] = 0
            ys, xs = np.nonzero(cell[..., 3] > MIN_ALPHA)
            crop = cell[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            frames.append(Image.fromarray(crop, "RGBA"))
    if len(frames) < declared:
        raise SliceError(f"grid slicing produced {len(frames)} frames, declared {declared}")
    return frames
