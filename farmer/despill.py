"""4-pass chroma-key removal engine.

Port of the RGB-path despill engine from sprite-gen (aldegad/sprite-gen,
sprite_gen/extract.py, Apache-2.0 — attribution retained; see also the
project's NOTICE). Re-expressed with numpy for speed; the four passes and the
blend model are the original's:

  1. hard key cut     — color-distance ball around the key -> alpha 0
  2. depth map        — chebyshev distance from the keyed region (BFS/dilation)
  3. soft-alpha unmix — near-key blend pixels are solved with
                        observed = (1-k)*subject + k*key  ->  despilled RGB +
                        partial alpha (antialiased coverage survives instead of
                        collapsing into a binary staircase)
  4. trapped spill    — small strongly key-tinted clusters buried inside the
                        subject at full alpha get color-corrected in place
                        (color only — alpha untouched, no pinholes)
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from . import MAGENTA

# sprite-gen defaults
KEY_THRESHOLD = 96.0        # hard-cut distance ball radius
FRINGE_KEY_THRESHOLD = 180.0  # in-band vs out-of-band blend split
FRINGE_DELTA = 18.0         # minimum key-tint to count as a blend at all
UNMIX_REACH = 4             # max depth from keyed region for unmixing
IN_BAND_UNMIX_KEY_DEPTH = 2  # in-band blends only in the nearest AA band
SPILL_MIN_TINT = 40.0       # a trapped cluster needs one strongly tinted pixel
SPILL_MAX_FRACTION = 0.005  # cluster size limit as fraction of subject


def _key_tint_score(rgb: np.ndarray, key: tuple[int, int, int]) -> np.ndarray:
    """Linear key-tint score: mean(keyed channels) - mean(unkeyed channels)."""
    keyed = [i for i, v in enumerate(key) if v >= 192]
    unkeyed = [i for i, v in enumerate(key) if v < 64]
    if not keyed or not unkeyed:
        return np.zeros(rgb.shape[:2], dtype=np.float64)
    return rgb[..., keyed].mean(axis=-1) - rgb[..., unkeyed].mean(axis=-1)


def _chebyshev_depth(keyed: np.ndarray, max_reach: int) -> np.ndarray:
    """Chebyshev distance to keyed region, capped at max_reach (255 = farther)."""
    depth = np.full(keyed.shape, 255, dtype=np.uint8)
    depth[keyed] = 0
    frontier = keyed.copy()
    for d in range(1, max_reach + 1):
        # 3x3 max-dilation of the frontier
        p = np.pad(frontier, 1)
        dil = np.zeros_like(frontier)
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                dil |= p[dy:dy + frontier.shape[0], dx:dx + frontier.shape[1]]
        newly = dil & (depth == 255)
        depth[newly] = d
        frontier = dil
        if not newly.any():
            break
    return depth


def remove_chroma_background(
    image: Image.Image,
    key: tuple[int, int, int] = MAGENTA,
    threshold: float = KEY_THRESHOLD,
    fringe_threshold: float = FRINGE_KEY_THRESHOLD,
    fringe_delta: float = FRINGE_DELTA,
    unmix_reach: int = UNMIX_REACH,
    spill_max_fraction: float = SPILL_MAX_FRACTION,
    in_band_unmix_depth: int = IN_BAND_UNMIX_KEY_DEPTH,
) -> Image.Image:
    rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8).copy()
    rgb = rgba[..., :3].astype(np.float64)
    alpha = rgba[..., 3].astype(np.float64)
    key_arr = np.array(key, dtype=np.float64)

    dist = np.sqrt(((rgb - key_arr) ** 2).sum(axis=-1))
    tint = _key_tint_score(rgb, key)
    key_tint = float(_key_tint_score(key_arr[None, None, :], key)[0, 0])

    # Pass 1: hard key cut (plus already-transparent input)
    keyed = (alpha == 0) | (dist <= threshold)
    rgba[keyed] = 0
    rgb[keyed] = 0
    alpha[keyed] = 0

    subject_like = ~keyed & (tint < fringe_delta)
    blend_in_band = ~keyed & ~subject_like & (dist <= fringe_threshold)
    blend_out_of_band = ~keyed & ~subject_like & ~blend_in_band

    # Pass 2: chebyshev depth from the keyed region — the walk is not blocked
    # by subject pixels, so blends locked inside hair gaps still get a depth.
    max_reach = unmix_reach if key_tint > 0 else 0
    if max_reach > 0 and keyed.any():
        depth = _chebyshev_depth(keyed, max_reach)
    else:
        depth = np.full(keyed.shape, 255, dtype=np.uint8)

    # Pass 3: soft-alpha unmix near the keyed region.
    if key_tint > 0 and unmix_reach > 0:
        eligible = (depth > 0) & (depth <= unmix_reach) & (
            blend_out_of_band | (blend_in_band & (depth <= in_band_unmix_depth)))
        if eligible.any():
            k = np.clip(tint[eligible] / key_tint, 0.0, 1.0)
            coverage = 1.0 - k
            safe = coverage > 0
            new_rgb = np.zeros((eligible.sum(), 3))
            with np.errstate(divide="ignore", invalid="ignore"):
                unmixed = (rgb[eligible] - k[:, None] * key_arr) / coverage[:, None]
            new_rgb[safe] = np.clip(np.round(unmixed[safe]), 0, 255)
            new_alpha = np.where(safe, np.round(alpha[eligible] * coverage), 0)
            zero = new_alpha <= 0
            new_rgb[zero] = 0
            rgba[..., :3][eligible] = new_rgb.astype(np.uint8)
            rgba[..., 3][eligible] = new_alpha.astype(np.uint8)
            rgb[eligible] = new_rgb
            alpha[eligible] = new_alpha

    # Pass 4: trapped-spill correction — color-only, alpha untouched.
    if key_tint > 0 and keyed.any() and spill_max_fraction > 0:
        subject_count = int((~keyed).sum())
        spill_limit = max(32, round(subject_count * spill_max_fraction))
        tint_now = _key_tint_score(rgba[..., :3].astype(np.float64), key)
        tinted = (rgba[..., 3] > 0) & (tint_now >= fringe_delta)
        if tinted.any():
            _correct_trapped_spill(rgba, tinted, tint_now, key_arr, key_tint, spill_limit)

    return Image.fromarray(rgba, "RGBA")


def _correct_trapped_spill(rgba: np.ndarray, tinted: np.ndarray, tint: np.ndarray,
                           key_arr: np.ndarray, key_tint: float, spill_limit: int) -> None:
    """8-connected clusters of still-tinted pixels: small + strongly tinted -> despill."""
    h, w = tinted.shape
    coords = np.argwhere(tinted)
    tinted_set = set(map(tuple, coords))
    visited: set[tuple[int, int]] = set()
    for start in map(tuple, coords):
        if start in visited:
            continue
        stack = [start]
        visited.add(start)
        cluster = []
        while stack:
            y, x = stack.pop()
            cluster.append((y, x))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    n = (y + dy, x + dx)
                    if n in tinted_set and n not in visited:
                        visited.add(n)
                        stack.append(n)
        if len(cluster) > spill_limit:
            continue
        if max(tint[y, x] for y, x in cluster) <= SPILL_MIN_TINT:
            continue
        for y, x in cluster:
            t = tint[y, x]
            k = min(t / key_tint, 1.0)
            coverage = 1.0 - k
            if coverage <= 0:
                continue
            despilled = np.clip(np.round(
                (rgba[y, x, :3].astype(np.float64) - k * key_arr) / coverage), 0, 255)
            rgba[y, x, :3] = despilled.astype(np.uint8)


HALO_UNMIX_REACH = 48
MAGENTA_HUE_BAND = (280.0, 340.0)   # degrees; key-adjacent hues
MAGENTA_SUBJECT_FRACTION = 0.02     # >2% of clean subject px in-band => genuine color


def subject_magenta_fraction(image: Image.Image,
                             key: tuple[int, int, int] = MAGENTA) -> float:
    """Fraction of CLEAN subject pixels whose hue is magenta-adjacent.

    "Clean" = visible (alpha > 128) and NOT strongly key-tinted (those are the
    residual halo itself and must not vote). A subject that genuinely wears
    pink/magenta shows up here; an emissive halo artifact does not.
    """
    rgba = np.asarray(image.convert("RGBA"), dtype=np.float64)
    tint = _key_tint_score(rgba[..., :3], key)
    clean = (rgba[..., 3] > 128) & (tint < SPILL_MIN_TINT)
    if not clean.any():
        return 0.0
    rgb = rgba[..., :3][clean] / 255.0
    mx = rgb.max(axis=-1)
    mn = rgb.min(axis=-1)
    delta = mx - mn
    sat = np.where(mx > 0, delta / np.maximum(mx, 1e-9), 0.0)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    hue = np.zeros(len(rgb))
    nz = delta > 1e-9
    rmax = nz & (mx == r)
    gmax = nz & (mx == g) & ~rmax
    bmax = nz & (mx == b) & ~rmax & ~gmax
    hue[rmax] = (60.0 * ((g - b)[rmax] / delta[rmax])) % 360.0
    hue[gmax] = 60.0 * ((b - r)[gmax] / delta[gmax]) + 120.0
    hue[bmax] = 60.0 * ((r - g)[bmax] / delta[bmax]) + 240.0
    # sat threshold is LOW on purpose: genuinely pink subjects at sat high
    # enough to matter are usually already above the strong-tint cut (and thus
    # excluded from "clean"); what remains of a pink shirt is its lower-sat
    # gradation, which is exactly the signal that the color is content
    in_band = ((hue >= MAGENTA_HUE_BAND[0]) & (hue <= MAGENTA_HUE_BAND[1])
               & (sat > 0.15) & (mx > 0.20))
    return float(in_band.mean())


def remove_chroma_background_adaptive(
    image: Image.Image,
    key: tuple[int, int, int] = MAGENTA,
    residual_limit: int = 400,
) -> tuple[Image.Image, dict]:
    """Default 4-pass despill, with an observable halo-retry fallback.

    Emissive subjects (lamps, fires) often get their glow painted over the
    keyed background; that key/glow blend sits far beyond the normal unmix
    reach and survives as a pink halo. When the default pass leaves more than
    `residual_limit` strongly-tinted pixels, retry with a deep unmix reach and
    no in-band depth guard — the blend model then converts the halo into
    despilled color + partial alpha (a translucent glow), which is usually
    what the artist wanted.

    Edge-case guard: the deep reach would also EAT a subject that genuinely
    wears magenta-adjacent colors (pink shirt, purple neon). The retry only
    triggers when the clean-subject histogram lacks magenta-adjacent hues;
    otherwise it is skipped and reported — never silent either way.
    """
    out = remove_chroma_background(image, key)
    residual = residual_key_pixels(out, key)
    info = {"mode": "default", "residual": residual}
    if residual > residual_limit:
        magenta_frac = subject_magenta_fraction(out, key)
        if magenta_frac > MAGENTA_SUBJECT_FRACTION:
            print(f"[despill] halo retry SKIPPED: {magenta_frac:.1%} of the clean "
                  f"subject is magenta-adjacent (genuine subject color, deep unmix "
                  f"would eat it); residual stays {residual}")
            info.update({"halo_retry": "skipped",
                         "reason": "subject contains magenta-adjacent hues",
                         "subject_magenta_fraction": round(magenta_frac, 4)})
            return out, info
        retry = remove_chroma_background(
            image, key, unmix_reach=HALO_UNMIX_REACH,
            in_band_unmix_depth=HALO_UNMIX_REACH)
        retry_residual = residual_key_pixels(retry, key)
        if retry_residual < residual:
            print(f"[despill] halo retry: residual {residual} -> {retry_residual} "
                  f"(deep unmix reach {HALO_UNMIX_REACH})")
            return retry, {"mode": "halo-retry", "residual": retry_residual,
                           "default_residual": residual,
                           "subject_magenta_fraction": round(magenta_frac, 4)}
    return out, info


def residual_key_pixels(image: Image.Image, key: tuple[int, int, int] = MAGENTA,
                        min_tint: float = SPILL_MIN_TINT, min_alpha: int = 32) -> int:
    """QA metric: visible pixels still strongly tinted toward the key."""
    rgba = np.asarray(image.convert("RGBA"), dtype=np.float64)
    tint = _key_tint_score(rgba[..., :3], key)
    return int(((rgba[..., 3] > min_alpha) & (tint > min_tint)).sum())
