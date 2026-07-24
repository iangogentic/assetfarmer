"""Composite-back guarantees: outside-region pixels bit-identical, auto-region
detection with min-area noise filtering, whole-silhouette registration, glow
extraction round-trip."""

from _helpers import REPO, rgba_object, assert_images_equal  # noqa: F401

import numpy as np
from PIL import Image, ImageDraw

from farmer.composite import (apply_glow, auto_change_region, composite_back,
                              extract_glow, register_to_anchor,
                              verify_outside_region)

anchor = rgba_object(200, 340)

# --- state image: real change in a known region + global 1-value drift -------
state = np.asarray(anchor).astype(np.int16).copy()
vis = state[..., 3] > 0
state[..., :3][vis] += 1                       # simulate model drift everywhere
sd = Image.fromarray(np.clip(state, 0, 255).astype(np.uint8), "RGBA")
d = ImageDraw.Draw(sd)
d.ellipse([80, 120, 140, 180], fill=(255, 240, 120, 255))   # the actual change
REGION = (75, 115, 72, 72)

# auto-region finds the change and ignores the 1-value drift (under tol)
mask, bbox = auto_change_region(anchor, sd)
assert bbox is not None
bx, by, bw, bh = bbox
assert bx <= 80 and by <= 120 and bx + bw >= 140 and by + bh >= 180, bbox
assert bw < 120 and bh < 120, f"auto region exploded: {bbox}"

# min-area filter: 2px of speckle noise elsewhere must NOT enter the region
speck = np.asarray(anchor).copy()
speck[300, 40, :3] = (255, 0, 0)
speck[40, 160, :3] = (0, 0, 255)
sp = Image.fromarray(speck, "RGBA")
m2, b2 = auto_change_region(anchor, sp)
assert b2 is None, f"speckle noise should be filtered, got {b2}"

# composite-back: outside the region the result IS the anchor, bit for bit
composited = composite_back(anchor, sd, REGION)
check = verify_outside_region(anchor, composited, REGION)
assert check["identical_outside_region"], check
assert check["outside_pixels_different"] == 0
# and inside the region the change survived
assert composited.getpixel((110, 150)) == (255, 240, 120, 255)
# a state made from scratch differs; the raw drifted state would NOT pass
raw_check = verify_outside_region(anchor, sd, REGION)
assert not raw_check["identical_outside_region"], "drift should be detectable pre-composite"

# invalid regions rejected
for bad in ((500, 500, 10, 10), (0, 0, 0, 0)):
    try:
        composite_back(anchor, sd, bad)
        raise AssertionError(f"region {bad} should have raised")
    except ValueError:
        pass

# --- registration: recover a known integer shift ------------------------------
arr = np.asarray(anchor)
shifted = np.zeros_like(arr)
shifted[7:, :-5] = arr[:-7, 5:]                # shift down 7, left 5
cand = Image.fromarray(shifted, "RGBA")
reg = register_to_anchor(anchor, cand, rescale=False)
m3, b3 = auto_change_region(anchor, reg)
assert b3 is None or m3.sum() < 200, f"registration failed: {m3.sum()} px differ"

# --- glow extraction round-trip ----------------------------------------------
off = rgba_object(200, 340)
glow_true = Image.new("RGB", (200, 340), (0, 0, 0))
dg = ImageDraw.Draw(glow_true)
dg.ellipse([70, 60, 130, 120], fill=(140, 110, 40))
off_a = np.asarray(off).astype(np.float64) / 255.0
g_a = np.asarray(glow_true).astype(np.float64) / 255.0
on_rgb = 1 - (1 - off_a[..., :3] * off_a[..., 3:4]) * (1 - g_a)
on_alpha = np.maximum(off_a[..., 3], g_a.max(axis=-1))
on = Image.fromarray(
    (np.dstack([on_rgb, on_alpha]) * 255).astype(np.uint8), "RGBA")
glow = extract_glow(on, off, threshold=4, blur=0)
g_out = np.asarray(glow.convert("RGB"), dtype=np.int16)
g_ref = np.asarray(glow_true, dtype=np.int16)
err = np.abs(g_out - g_ref)
assert float(err.mean()) < 3.0, f"glow extraction mean err {err.mean()}"
# applying the glow over the off state reproduces the on state
recon = apply_glow(off, glow)
r = np.abs(np.asarray(recon.convert("RGB"), dtype=np.int16) -
           np.asarray(on.convert("RGB"), dtype=np.int16))
assert float(r.mean()) < 3.0, f"glow apply mean err {r.mean()}"

print("test_composite OK")
