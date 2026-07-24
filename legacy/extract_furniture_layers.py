#!/usr/bin/env python3
"""Extract the remaining baked furniture from the approved room painting.

This is a deterministic segmentation pass: SAM supplies object masks, original
painting pixels become transparent PNG layers, and the union mask is saved for
LaMa foundation repair. No object is redrawn or restyled.
"""

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage
from ultralytics import SAM


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "site-world" / "assets" / "world" / "room.png"
OUT = ROOT / "site-game" / "assets" / "world" / "objects"
WEIGHTS = ROOT / "sam2.1_b.pt"

# Object-only boxes in 1536x1024 room coordinates. Architectural walls, rails,
# floor, pipes, and the window remain foundation art rather than runtime props.
OBJECTS = {
    "window-planter": (0, 238, 125, 438),
    "upper-plant": (1315, 125, 1437, 255),
    "focus-mug": (1310, 210, 1435, 329),
    "robot-figure": (1420, 104, 1535, 326),
    "upper-display-shelf": (1265, 270, 1535, 372),
    "research-cabinet": (1160, 320, 1500, 560),
    "left-bench": (20, 430, 320, 548),
    "right-side-console": (955, 810, 1255, 970),
    "right-wall-sign": (1432, 605, 1535, 785),
    "right-storage-bench": (1345, 835, 1518, 1018),
    "right-planter": (1450, 830, 1535, 1024),
}


def clean_mask(mask: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    x1, y1, x2, y2 = box
    bounded = np.zeros_like(mask, dtype=bool)
    bounded[y1:y2, x1:x2] = mask[y1:y2, x1:x2]
    labels, count = ndimage.label(bounded)
    if count:
        sizes = ndimage.sum(bounded, labels, range(1, count + 1))
        bounded = labels == (int(np.argmax(sizes)) + 1)
    bounded = ndimage.binary_fill_holes(bounded)
    return ndimage.binary_dilation(bounded, iterations=1)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    image = Image.open(SOURCE).convert("RGBA")
    pixels = np.array(image)
    height, width = pixels.shape[:2]
    names = list(OBJECTS)
    boxes = [OBJECTS[name] for name in names]

    model = SAM(str(WEIGHTS))
    result = model(str(SOURCE), bboxes=[list(box) for box in boxes], verbose=False)[0]
    masks = result.masks.data.cpu().numpy() > 0.5
    if len(masks) != len(names):
        raise RuntimeError(f"Expected {len(names)} masks, received {len(masks)}")

    union = np.zeros((height, width), dtype=bool)
    manifest = {"canvas": [width, height], "objects": []}
    contact = Image.new("RGB", (width, height), (255, 0, 255))
    draw = ImageDraw.Draw(contact)
    for x in range(0, width, 32):
        draw.line([(x, 0), (x, height)], fill=(224, 0, 224))
    for y in range(0, height, 32):
        draw.line([(0, y), (width, y)], fill=(224, 0, 224))

    cleaned_masks = {}
    for name, box, raw_mask in zip(names, boxes, masks):
        if raw_mask.shape != (height, width):
            raw_mask = np.array(Image.fromarray(raw_mask.astype(np.uint8) * 255).resize((width, height))) > 127
        cleaned_masks[name] = clean_mask(raw_mask, box)

    # Keep already-separated foreground pieces independent instead of baking
    # them into a second larger object mask.
    couch_layer = Image.open(ROOT / "site-world" / "assets" / "world" / "layers" / "couch.png").convert("RGBA")
    couch_mask = np.zeros((height, width), dtype=bool)
    couch_alpha = np.array(couch_layer)[..., 3] > 12
    couch_mask[457:457 + couch_layer.height, 59:59 + couch_layer.width] = couch_alpha
    cleaned_masks["left-bench"] &= ~ndimage.binary_dilation(couch_mask, iterations=2)
    cleaned_masks["right-storage-bench"] &= ~ndimage.binary_dilation(cleaned_masks["right-planter"], iterations=2)

    for name, box in zip(names, boxes):
        mask = cleaned_masks[name]
        ys, xs = np.where(mask)
        if not len(xs):
            raise RuntimeError(f"Empty mask for {name}")
        x1, x2, y1, y2 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        cut = pixels[y1:y2, x1:x2].copy()
        alpha = Image.fromarray((mask[y1:y2, x1:x2] * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.55))
        cut[..., 3] = np.minimum(np.array(alpha), np.where(mask[y1:y2, x1:x2], 255, 0))
        layer = Image.fromarray(cut)
        layer.save(OUT / f"{name}.png", optimize=True)
        contact.paste(layer, (int(x1), int(y1)), layer)
        union |= ndimage.binary_dilation(mask, iterations=3)
        coverage = float(mask.sum()) / max(1, (box[2] - box[0]) * (box[3] - box[1]))
        manifest["objects"].append({"id": name, "x": int(x1), "y": int(y1), "w": int(x2 - x1), "h": int(y2 - y1), "coverage": round(coverage, 3)})
        print(f"{name}: {x1},{y1} {x2-x1}x{y2-y1} coverage={coverage:.3f}")

    union |= ndimage.binary_dilation(couch_mask, iterations=4)
    Image.fromarray((union * 255).astype(np.uint8)).save(OUT / "furniture-mask.png")
    contact.save(OUT / "furniture-contact.png")
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
