"""Scene lighting overlay: extraction recovers a known multiply+screen rig and
application reproduces the variant; strength 0 is the day plate."""

from _helpers import REPO  # noqa: F401

import numpy as np
from PIL import Image

from farmer.composite import apply_lighting_overlay, extract_lighting_overlay

rng = np.random.default_rng(11)
H, W = 128, 192
# day plate: smooth colored gradient + texture, values kept mid-range so the
# ratio decomposition is well-conditioned (avoids near-black div noise)
yy, xx = np.mgrid[0:H, 0:W]
day = np.dstack([
    60 + 120 * xx / W,
    80 + 90 * yy / H,
    90 + 60 * ((xx + yy) % 64) / 64,
]).astype(np.float64) + rng.normal(0, 3, (H, W, 3))
day = np.clip(day, 40, 220)

# ground-truth night rig: global cool multiply + one warm screen lamp pool
mult_true = np.dstack([np.full((H, W), 0.35), np.full((H, W), 0.4),
                       np.full((H, W), 0.6)])
r = np.hypot(yy - 60, xx - 130)
pool = np.clip((40 - r) / 40, 0, 1) ** 1.5
screen_true = np.dstack([pool * 0.5, pool * 0.35, pool * 0.1])

d01 = day / 255.0
night01 = 1 - (1 - d01 * mult_true) * (1 - screen_true)
day_im = Image.fromarray(day.astype(np.uint8), "RGB")
night_im = Image.fromarray((night01 * 255).astype(np.uint8), "RGB")

mult, screen = extract_lighting_overlay(day_im, night_im, blur=0)

# reconstruction at 100% matches the variant plate
recon = apply_lighting_overlay(day_im, mult, screen, 1.0)
err = np.abs(np.asarray(recon, dtype=np.int16) -
             np.asarray(night_im, dtype=np.int16))
assert float(err.mean()) < 2.0, f"overlay reconstruction mean err {err.mean()}"
assert int(err.max()) <= 12, f"overlay reconstruction max err {err.max()}"

# strength 0 is the day plate untouched
same = apply_lighting_overlay(day_im, mult, screen, 0.0)
err0 = np.abs(np.asarray(same, dtype=np.int16) - np.asarray(day_im, dtype=np.int16))
assert int(err0.max()) <= 1, "strength 0 must return the day plate"

# 50% sits strictly between day and night in brightness where it got darker
lum = lambda im: np.asarray(im.convert("L"), dtype=np.float64)  # noqa: E731
mid = apply_lighting_overlay(day_im, mult, screen, 0.5)
dark_zone = pool < 0.05
l_day, l_mid, l_night = lum(day_im)[dark_zone], lum(mid)[dark_zone], lum(night_im)[dark_zone]
assert l_night.mean() < l_mid.mean() < l_day.mean()

# recovered maps resemble the true rig
m_err = np.abs(np.asarray(mult, dtype=np.float64) / 255.0 - mult_true)
assert float(m_err.mean()) < 0.03, f"multiply map err {m_err.mean()}"

# mismatched sizes rejected
try:
    extract_lighting_overlay(day_im, night_im.resize((90, 60)))
    raise AssertionError("size mismatch should have raised")
except ValueError:
    pass

print("test_overlay OK")
