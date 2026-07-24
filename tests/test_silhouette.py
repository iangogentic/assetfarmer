"""Silhouette refinement: color-guided region growing recovers a synthetic
object silhouette (IoU vs ground truth), rect mode stays the fallback, and
cut_planes honors global + per-region refine modes."""

from _helpers import REPO  # noqa: F401

import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from farmer.layers import composite_check, cut_planes, refine_silhouette

# synthetic plate: textured background + an irregular warm-colored object
rng = np.random.default_rng(5)
H, W = 240, 320
plate = np.dstack([
    90 + 30 * np.sin(np.linspace(0, 6, W))[None, :] * np.ones((H, 1)),
    110 + rng.normal(0, 6, (H, W)),
    150 + 25 * np.cos(np.linspace(0, 4, H))[:, None] * np.ones((1, W)),
]).clip(0, 255).astype(np.uint8)
im = Image.fromarray(plate)
d = ImageDraw.Draw(im)
# object: a lamp-ish silhouette (pole + head) with distinct color
d.rectangle([150, 90, 166, 200], fill=(200, 120, 60))
d.ellipse([120, 50, 196, 110], fill=(215, 130, 70))
d.rectangle([130, 195, 186, 210], fill=(190, 110, 55))
plate = np.asarray(im)

truth = ((np.abs(plate[..., 0].astype(int) - 200) < 30) &
         (np.abs(plate[..., 1].astype(int) - 120) < 30) &
         (plate[..., 2] < 100))

BBOX = (110, 40, 96, 180)  # x, y, w, h around the object
mask = refine_silhouette(plate, BBOX)
inter = (mask & truth).sum()
union = (mask | truth).sum()
iou = inter / union
assert iou > 0.75, f"silhouette IoU too low: {iou:.2f}"
# and clearly better than the rectangle at matching the true silhouette
rect = np.zeros_like(truth)
x, y, w, h = BBOX
rect[y:y + h, x:x + w] = True
rect_iou = (rect & truth).sum() / (rect | truth).sum()
assert iou > rect_iou + 0.2, f"silhouette ({iou:.2f}) must beat rect ({rect_iou:.2f})"

with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp)
    plate_path = out / "plate.png"
    Image.fromarray(plate).save(plate_path)
    regions = [
        {"name": "lamp", "bbox": list(BBOX), "z": 2},
        {"name": "band", "bbox": [10, 200, 300, 30], "z": 3, "refine": "rect"},
    ]
    # global silhouette mode; per-region override keeps 'band' rectangular
    man = cut_planes(plate_path, regions, out / "sil", refine="silhouette")
    modes = {e["name"]: e["refine"] for e in man["planes"]}
    assert modes == {"lamp": "silhouette", "band": "rect"}
    lamp_layer = Image.open(out / "sil" / man["planes"][0]["file"])
    a = np.asarray(lamp_layer)[..., 3]
    assert (a == 0).any(), "silhouette layer must carve inside its bbox"
    # recomposite still reproduces the source plate
    check = composite_check(out / "sil", source=plate_path)
    assert check["mean_abs_diff"] < 1.0, check

    # pure rect mode unchanged (fallback flag)
    man2 = cut_planes(plate_path, [{"name": "lamp", "bbox": list(BBOX), "z": 2}],
                      out / "rect", refine="rect")
    assert man2["planes"][0]["refine"] == "rect"
    layer2 = np.asarray(Image.open(out / "rect" / man2["planes"][0]["file"]))
    inner = layer2[8:-8, 8:-8, 3]
    assert (inner == 255).mean() > 0.95, "rect layer should be a solid rectangle"

    # bad mode rejected
    try:
        cut_planes(plate_path, regions, out / "bad", refine="magic")
        raise AssertionError("bad refine mode should have raised")
    except ValueError:
        pass

print("test_silhouette OK")
