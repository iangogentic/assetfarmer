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


def emit_juice(identity: dict, out_path: Path) -> dict:
    """GSAP-ready interaction-feedback recipe (spec §1.2: juice is runtime
    transform-space, never baked art). All transforms originate at the stored
    bottom-center pivot so squash reads as mass planted on the ground.
    """
    canvas = identity.get("canvas", {})
    pivot = identity.get("pivot", {})
    w, h = canvas.get("w", 1) or 1, canvas.get("h", 1) or 1
    ox = round(100.0 * pivot.get("x", w / 2) / w, 2)
    oy = round(100.0 * pivot.get("y", h) / h, 2)
    origin = f"{ox}% {oy}%"
    recipe = {
        "object": identity.get("name"),
        "pivot": {"x": pivot.get("x"), "y": pivot.get("y"),
                  "convention": pivot.get("convention", "bottom-center")},
        "transformOrigin": origin,
        "hover": {"scale": 1.02, "filter": "brightness(1.08)",
                  "duration": 0.18, "ease": "power2.out",
                  "transformOrigin": origin},
        "press": {"scaleY": 0.92, "scaleX": 1.06,
                  "duration": 0.09, "ease": "power3.out",
                  "transformOrigin": origin},
        "release": {"scaleY": 1.0, "scaleX": 1.0,
                    "duration": 0.34, "ease": "elastic.out(1, 0.45)",
                    "transformOrigin": origin},
        "invalid": {"keyframes": {"x": [-4, 4, -2, 2, 0]},
                    "duration": 0.3, "ease": "power2.inOut"},
        "disabled": {"filter": "saturate(0.35) brightness(0.85)",
                     "duration": 0.15, "ease": "none"},
    }
    # emissive states get a pulse recipe bound to their glow overlay layer
    for state, entry in (identity.get("states") or {}).items():
        if entry.get("overlay"):
            recipe.setdefault("emissive", {})[state] = {
                "layer": entry["overlay"], "blend": entry.get("blend", "screen"),
                "pulse": {"opacity": [1.0, 0.72, 1.0], "duration": 2.4,
                          "repeat": -1, "ease": "sine.inOut"},
            }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(recipe, indent=1) + "\n")
    return recipe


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
