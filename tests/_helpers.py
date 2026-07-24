"""Shared fixtures for the plain-assert tests. Synthetic images only — no AI."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np                       # noqa: E402
from PIL import Image, ImageDraw         # noqa: E402

MAGENTA = (255, 0, 255)


def magenta_sheet(w: int, h: int, blobs: list[tuple[tuple[int, int, int, int],
                                                    tuple[int, int, int]]],
                  aa: int = 4) -> Image.Image:
    """Solid-magenta sheet with antialiased ellipse blobs.

    blobs: [(bbox(x0,y0,x1,y1), fill_rgb), ...]. Drawn at `aa`x supersampling
    then downscaled, so blob edges are genuine magenta/subject blend pixels —
    the case the soft-alpha unmix pass exists for.
    """
    big = Image.new("RGB", (w * aa, h * aa), MAGENTA)
    d = ImageDraw.Draw(big)
    for (x0, y0, x1, y1), rgb in blobs:
        d.ellipse([x0 * aa, y0 * aa, x1 * aa, y1 * aa], fill=rgb)
    return big.resize((w, h), Image.Resampling.LANCZOS)


def rgba_object(w: int, h: int, *, body=(90, 140, 90), size=0.6) -> Image.Image:
    """Transparent-canvas test object: rounded body + base, alpha-clean."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    bw, bh = int(w * size), int(h * size)
    x0, y0 = (w - bw) // 2, h - bh - h // 10
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=min(bw, bh) // 5,
                        fill=(*body, 255))
    d.ellipse([x0 + bw // 4, y0 - bh // 3, x0 + 3 * bw // 4, y0 + bh // 6],
              fill=(150, 120, 60, 255))
    return im


def assert_images_equal(a: Image.Image, b: Image.Image, msg: str = "") -> None:
    aa = np.asarray(a.convert("RGBA"))
    bb = np.asarray(b.convert("RGBA"))
    assert aa.shape == bb.shape, f"shape mismatch {aa.shape} vs {bb.shape} {msg}"
    diff = int((aa != bb).sum())
    assert diff == 0, f"images differ in {diff} channel values {msg}"
