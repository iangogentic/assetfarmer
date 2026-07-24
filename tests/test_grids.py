"""Grid math: frame->grid mapping (never 1xN), sheet/cell sizes, tiled sheets."""

from _helpers import REPO, rgba_object  # noqa: F401

from PIL import Image

from farmer.grids import (build_anchor_sheet, build_tiled_sheet, cell_size,
                          grid_for_frames, sheet_size_for_grid)

# never a single row or column (single rows drift — the core grid rule)
for n in range(2, 17):
    rows, cols = grid_for_frames(n)
    assert rows >= 2 and cols >= 2, f"{n} frames -> {rows}x{cols} is a strip"
    assert rows * cols >= n, f"{n} frames does not fit {rows}x{cols}"

assert grid_for_frames(13) == (4, 4)   # gap counts round up to the next grid

assert grid_for_frames(4) == (2, 2)
assert grid_for_frames(6) == (2, 3)
assert grid_for_frames(9) == (3, 3)
assert grid_for_frames(3) == (2, 2)      # odd counts pad
assert grid_for_frames(5) == (2, 3)

for bad in (0, 1, 17, 100):
    try:
        grid_for_frames(bad)
        raise AssertionError(f"grid_for_frames({bad}) should have raised")
    except ValueError:
        pass

# sheet sizes follow codex-native canvases; cells divide evenly
assert sheet_size_for_grid(2, 3) == (1536, 1024)
assert sheet_size_for_grid(3, 2) == (1024, 1536)
assert sheet_size_for_grid(2, 2) == (1024, 1024)
assert cell_size(1536, 1024, 2, 3) == (512, 512)
assert cell_size(1024, 1024, 2, 2) == (512, 512)

# anchor sheet: magenta background, subject in every cell
obj = rgba_object(200, 340)
sheet = build_anchor_sheet(obj, 2, 2, 512, 512)
assert sheet.size == (1024, 1024)
assert sheet.getpixel((3, 3)) == (255, 0, 255), "corner must be pure magenta"

# tiled sheet: one shared transform, same-canvas enforcement
tiled, placement = build_tiled_sheet([obj] * 4, 2, 2, 512, 512)
assert tiled.size == (1024, 1024)
assert placement["scale"] > 0
try:
    build_tiled_sheet([obj, obj.resize((100, 170))] + [obj] * 2, 2, 2, 512, 512)
    raise AssertionError("mixed-canvas cells should have raised")
except ValueError:
    pass
try:
    build_tiled_sheet([obj] * 3, 2, 2, 512, 512)
    raise AssertionError("wrong cell count should have raised")
except ValueError:
    pass

# empty-alpha anchor rejected
try:
    build_anchor_sheet(Image.new("RGBA", (64, 64), (0, 0, 0, 0)), 2, 2, 512, 512)
    raise AssertionError("empty anchor should have raised")
except ValueError:
    pass

print("test_grids OK")
