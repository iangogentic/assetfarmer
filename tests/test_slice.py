"""Slice No-Silent-Fallback: missing/fused/undersized components are HARD
errors listing what was found; grid mode is an explicit opt-in fallback."""

from _helpers import REPO  # noqa: F401

import numpy as np
from PIL import Image, ImageDraw

from farmer.slice import SliceError, slice_by_grid, slice_frames


def sheet_with_blobs(centers, r=30, size=(512, 512)):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for cx, cy in centers:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(120, 90, 200, 255))
    return im


# happy path: 4 blobs in a 2x2 layout, row-major order preserved
quad = sheet_with_blobs([(128, 128), (384, 128), (128, 384), (384, 384)])
frames = slice_frames(quad, 4, 2, 2)
assert len(frames) == 4
assert all(f.getbbox() is not None for f in frames)

# declared 4 but only 3 components -> hard error naming the count
tri = sheet_with_blobs([(128, 128), (384, 128), (128, 384)])
try:
    slice_frames(tri, 4, 2, 2)
    raise AssertionError("missing frame should have raised SliceError")
except SliceError as exc:
    assert "3 components" in str(exc), str(exc)

# fused frames: two blobs merged into one giant component + tiny noise
fused = sheet_with_blobs([(128, 128), (384, 384)], r=40)
d = ImageDraw.Draw(fused)
d.rectangle([128, 100, 384, 160], fill=(120, 90, 200, 255))  # bridge = fuse
d.ellipse([250, 380, 258, 388], fill=(120, 90, 200, 255))    # noise blob
try:
    slice_frames(fused, 3, 2, 2)
    raise AssertionError("fused frames should have raised SliceError")
except SliceError:
    pass

# empty sheet
try:
    slice_frames(Image.new("RGBA", (256, 256), (0, 0, 0, 0)), 2, 2, 2)
    raise AssertionError("empty sheet should have raised SliceError")
except SliceError:
    pass

# grid fallback: explicit, and errors on an empty cell
gframes = slice_by_grid(quad, 2, 2, 4)
assert len(gframes) == 4
try:
    slice_by_grid(tri, 2, 2, 4)
    raise AssertionError("empty grid cell should have raised SliceError")
except SliceError as exc:
    assert "empty" in str(exc)

print("test_slice OK")
