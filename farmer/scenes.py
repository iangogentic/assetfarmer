"""Scene variant passes (P2.5 §2.2/2.3).

`farmer scenevar <scene> night`: edit-ref generation of the variant plate
against the canonical day anchor (keep-clauses verbatim), then the hybrid
trick: compute per-pixel night/day to extract a reusable lighting overlay
(multiply map + screen map) so one generation yields BOTH the baked variant
and an animatable runtime overlay. A comparison strip (day | overlay@50% |
overlay@100% | generated variant) is rendered for judgment.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .composite import apply_lighting_overlay, extract_lighting_overlay, save_png
from .prompts import build_scene_variant_prompt
from .registry import load_identity, save_identity

VARIANT_DELTAS = {
    "night": ("deep night: dark blue-purple ambient wash over everything, windows and "
              "lamps glowing warmly as the only light sources, cool moonlit rim light"),
    "dusk": ("golden-hour dusk: warm low-angle orange light, long soft shadows, "
             "sky glow through windows"),
    "dawn": ("pale dawn: cool pink-grey early light, muted colors, gentle haze"),
}


def run_scenevar(*, provider, asset: Path, variant: str, delta: str = "",
                 style: str = "", strengths: tuple[float, ...] = (0.5, 1.0)) -> dict:
    asset = Path(asset)
    identity = load_identity(asset)
    if identity.get("kind") != "scene":
        raise ValueError(f"{identity.get('name')!r} is not a scene asset")
    plate_path = asset / identity["plate"]
    day = Image.open(plate_path).convert("RGB")
    delta = delta or VARIANT_DELTAS.get(variant, f"the scene as its {variant} variant")
    keep = identity.get("styleContract", {}).get("keepClauses", [])

    var_dir = asset / "variants" / variant
    var_dir.mkdir(parents=True, exist_ok=True)

    prompt = build_scene_variant_prompt(variant=variant, delta=delta,
                                        keep_clauses=keep, style=style,
                                        size=day.size)
    (var_dir / "prompt.txt").write_text(prompt)
    raw_path = var_dir / "plate-raw.png"
    provider.generate(prompt, raw_path, day.size, refs=[plate_path])
    night = Image.open(raw_path).convert("RGB")
    if night.size != day.size:
        night = night.resize(day.size, Image.Resampling.LANCZOS)
    night.save(var_dir / "plate.png", optimize=True)

    # hybrid trick: extract the reusable lighting overlay from this one gen
    mult, screen = extract_lighting_overlay(day, night)
    mult_rel = f"overlays/{variant}_multiply.png"
    screen_rel = f"overlays/{variant}_screen.png"
    save_png(mult, asset / mult_rel)
    save_png(screen, asset / screen_rel)

    # reconstruction fidelity of overlay@100% vs the generated plate
    recon = apply_lighting_overlay(day, mult, screen, 1.0)
    d = np.abs(np.asarray(recon, dtype=np.int16) -
               np.asarray(night, dtype=np.int16))
    fidelity = {"mean_abs_diff": round(float(d.mean()), 3),
                "max_abs_diff": int(d.max()),
                "pct_pixels_off_by_8+": round(float((d.max(axis=-1) >= 8).mean() * 100), 2)}

    # comparison strip for judgment: day | each strength | generated variant
    tiles = [("day (anchor)", day)]
    for s in strengths:
        tiles.append((f"overlay @{int(s * 100)}%",
                      apply_lighting_overlay(day, mult, screen, s)))
    tiles.append((f"generated {variant}", night))
    _strip(tiles, var_dir / "overlay-check.png")

    identity.setdefault("variants", {})[variant] = {
        "plate": f"variants/{variant}/plate.png",
        "technique": "edit-ref",
        "delta": delta,
        "derivedFrom": "day",
        "overlays": {"multiply": mult_rel, "screen": screen_rel},
        "overlay_fidelity": fidelity,
    }
    save_identity(asset, identity)

    report = {"scene": identity["name"], "variant": variant,
              "plate": f"variants/{variant}/plate.png",
              "overlays": {"multiply": mult_rel, "screen": screen_rel},
              "overlay_fidelity": fidelity,
              "check": str(var_dir / "overlay-check.png"), "pass": True}
    (var_dir / "variant-report.json").write_text(json.dumps(report, indent=1))
    return report


def _strip(tiles: list[tuple[str, Image.Image]], out_path: Path,
           max_tile_w: int = 640) -> None:
    scaled = []
    for label, im in tiles:
        if im.width > max_tile_w:
            r = max_tile_w / im.width
            im = im.resize((max_tile_w, round(im.height * r)), Image.Resampling.LANCZOS)
        scaled.append((label, im))
    gap = 8
    h = max(im.height for _, im in scaled)
    w = sum(im.width for _, im in scaled) + gap * (len(scaled) + 1)
    strip = Image.new("RGB", (w, h + 26), (25, 25, 28))
    d = ImageDraw.Draw(strip)
    x = gap
    for label, im in scaled:
        strip.paste(im, (x, 22))
        d.text((x + 2, 5), label, fill=(240, 220, 120))
        x += im.width + gap
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    strip.save(out_path)
