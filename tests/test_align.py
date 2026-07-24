"""Alignment + canvas lock: registration recovers known shifts; canvas boxes
merge monotonically; lock survives a save/load round trip."""

from _helpers import REPO, rgba_object  # noqa: F401

import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from farmer.align import (align_frames, load_canvas_lock, merge_canvas_box,
                          save_canvas_lock)

obj = rgba_object(180, 300)
arr = np.asarray(obj)

# frames: identical subject shifted by known offsets (as if sliced off-center)
def shifted(dx, dy):
    canvas = np.zeros((320, 220, 4), dtype=np.uint8)
    canvas[10 + dy:310 + dy, 20 + dx:200 + dx] = arr
    return Image.fromarray(canvas, "RGBA")

frames = [shifted(0, 0), shifted(9, 4), shifted(-7, -6), shifted(3, -8)]
result = align_frames(frames, 220, 320)
assert max(result.torso_jitter_px) < 1.5, f"jitter {result.torso_jitter_px}"
# all output frames share the canvas box
w0, h0 = result.frames[0].size
assert all(f.size == (w0, h0) for f in result.frames)
x0, y0, x1, y1 = result.canvas_box
assert x1 > x0 and y1 > y0

# canvas-lock merge is a union (never shrinks)
a, b = (10, 20, 100, 200), (5, 30, 120, 180)
m = merge_canvas_box(a, b)
assert m == (5, 20, 120, 200)
assert merge_canvas_box(m, a) == m

# save/load round trip
with tempfile.TemporaryDirectory() as tmp:
    save_canvas_lock(Path(tmp), 512, 512, m)
    lock = load_canvas_lock(Path(tmp))
    assert lock == {"cell_w": 512, "cell_h": 512, "canvas_box": list(m)}
    assert load_canvas_lock(Path(tmp) / "nope") is None

print("test_align OK")
