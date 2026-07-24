"""Packing/export: atlas PNG + manifest.json + per-frame PNGs + site-runtime export.

Site-runtime mode matches the existing CatPlayer format:
  {name}_{i}.png  +  anim.json  with  {name: {frames, w, h}}  (merged, not clobbered).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image


def pack(frames: list[Image.Image], out_dir: Path, *, name: str,
         fps: float = 8.0, loop: bool = True) -> dict:
    out_dir = Path(out_dir)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    w, h = frames[0].size
    for f in frames:
        if f.size != (w, h):
            raise ValueError("pack requires canvas-locked frames (uniform size)")

    # per-frame PNGs
    for i, f in enumerate(frames):
        f.save(frames_dir / f"{name}_{i}.png", optimize=True)

    # atlas: near-square grid, row-major
    n = len(frames)
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    atlas = Image.new("RGBA", (cols * w, rows * h), (0, 0, 0, 0))
    rects = []
    for i, f in enumerate(frames):
        x, y = (i % cols) * w, (i // cols) * h
        atlas.paste(f, (x, y))
        rects.append({"file": f"frames/{name}_{i}.png", "x": x, "y": y, "w": w, "h": h})
    atlas.save(out_dir / f"{name}-atlas.png", optimize=True)

    manifest = {"name": name, "fps": fps, "loop": loop,
                "frame_size": {"w": w, "h": h},
                "atlas": f"{name}-atlas.png",
                "frames": rects}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def export_site_runtime(frames: list[Image.Image], site_dir: Path, name: str) -> dict:
    """CatPlayer-format export: {name}_{i}.png + merged anim.json {frames,w,h}."""
    site_dir = Path(site_dir)
    site_dir.mkdir(parents=True, exist_ok=True)
    w, h = frames[0].size
    for i, f in enumerate(frames):
        f.save(site_dir / f"{name}_{i}.png", optimize=True)
    mpath = site_dir / "anim.json"
    man = json.loads(mpath.read_text()) if mpath.is_file() else {}
    man[name] = {"frames": len(frames), "w": w, "h": h}
    mpath.write_text(json.dumps(man, indent=1))
    return man
