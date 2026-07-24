"""Object semantic states + transition strips (P2.5).

State pass:  anchor-tiled 2x2 sheet (same new state in every cell — co-
generation forces identity) -> despill -> slice -> whole-silhouette register
to the base state -> pick best cell -> COMPOSITE-BACK (anchor pixels pasted
outside the change region) -> register in identity.json. Emissive states also
get a screen-blend glow layer (diff vs the non-emissive base).

Transition pass: grid strip with the two endpoint states tiled into the first
and last cells (actual pixels), in-betweens choreographed; after slicing the
endpoints are REPLACED with the true state images and mid frames are
composited back inside the transition region — endpoints are exact by code.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import portable_path as _portable

from .composite import (auto_change_region, composite_back, extract_glow,
                        register_to_anchor, save_png, verify_outside_region)
from .despill import remove_chroma_background_adaptive
from .grids import build_tiled_sheet, cell_size, grid_for_frames, sheet_size_for_grid
from .pack import emit_juice, pack
from .prompts import build_state_prompt, build_transition_prompt
from .qa import contact_sheet, gif_preview, write_review_page
from .registry import load_identity, resolve_state_image, save_identity
from .slice import slice_by_grid, slice_frames

MIN_CHANGE_PX = 40   # a state that changed fewer pixels than this didn't happen


def _rgba(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("RGBA"), dtype=np.uint8)


def _diff_heat(a: Image.Image, b: Image.Image) -> Image.Image:
    d = np.abs(_rgba(a).astype(np.int16) - _rgba(b).astype(np.int16)).max(axis=-1)
    return Image.fromarray(np.clip(d * 4, 0, 255).astype(np.uint8), "L").convert("RGB")


def _check_strip(images: list[tuple[str, Image.Image]], out_path: Path) -> None:
    """Labelled side-by-side strip on dark background for visual judgment."""
    h = max(im.height for _, im in images)
    gap = 8
    w_total = sum(im.width for _, im in images) + gap * (len(images) + 1)
    strip = Image.new("RGB", (w_total, h + 26), (25, 25, 28))
    d = ImageDraw.Draw(strip)
    x = gap
    for label, im in images:
        flat = Image.new("RGB", im.size, (48, 48, 52))
        if im.mode == "RGBA":
            flat.paste(im, (0, 0), im)
        else:
            flat.paste(im.convert("RGB"), (0, 0))
        strip.paste(flat, (x, 22))
        d.text((x + 2, 5), label, fill=(240, 220, 120))
        x += im.width + gap
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    strip.save(out_path)


def run_state(*, provider, asset: Path, to_state: str, delta: str,
              from_state: str = "idle", subject: str = "", style: str = "",
              style_ref: Path | None = None, region: tuple | None = None,
              emissive: bool = False, pick: int | None = None,
              slice_mode: str = "components") -> dict:
    """Generate semantic state `to_state` for a registered object."""
    asset = Path(asset)
    identity = load_identity(asset)
    base = resolve_state_image(asset, identity, from_state)
    subject = subject or f"the object shown in the reference images ({identity['name']})"

    run_dir = asset / "runs" / f"state-{to_state}"
    run_dir.mkdir(parents=True, exist_ok=True)

    rows, cols = 2, 2
    sheet_w, sheet_h = sheet_size_for_grid(rows, cols)
    cw, ch = cell_size(sheet_w, sheet_h, rows, cols)
    sheet, _ = build_tiled_sheet([base] * (rows * cols), rows, cols, cw, ch,
                                 out_path=run_dir / "anchor-sheet.png")

    prompt = build_state_prompt(subject=subject, state=to_state, delta=delta,
                                rows=rows, cols=cols, style=style,
                                ref_notes=("The first reference image defines the art style. "
                                           if style_ref else ""))
    (run_dir / "prompt.txt").write_text(prompt)
    base_path = asset / identity["states"][from_state]["file"]
    refs = ([style_ref] if style_ref else []) + [base_path, run_dir / "anchor-sheet.png"]
    raw_path = run_dir / "raw-sheet.png"
    provider.generate(prompt, raw_path, (sheet_w, sheet_h), refs=refs)

    raw = Image.open(raw_path)
    if raw.size != (sheet_w, sheet_h):
        raw = raw.resize((sheet_w, sheet_h), Image.Resampling.LANCZOS)
    cleaned, despill_info = remove_chroma_background_adaptive(raw)
    cleaned.save(run_dir / "sheet-transparent.png", optimize=True)

    n = rows * cols
    if slice_mode == "grid":
        sliced = slice_by_grid(cleaned, rows, cols, n)
    else:
        sliced = slice_frames(cleaned, n, rows, cols)

    # register every candidate to the base canvas, measure its change
    candidates = []
    for i, cand in enumerate(sliced):
        reg = register_to_anchor(base, cand)
        mask, bbox = auto_change_region(base, reg)
        changed = int(mask.sum())
        candidates.append({"index": i, "image": reg, "auto_bbox": bbox,
                           "changed_px": changed})
    _check_strip([(f"cand {c['index']} ({c['changed_px']}px)", c["image"])
                  for c in candidates], run_dir / "candidates.png")

    valid = [c for c in candidates if c["auto_bbox"] and c["changed_px"] >= MIN_CHANGE_PX]
    if pick is not None:
        chosen = candidates[pick]
        if not chosen["auto_bbox"]:
            raise RuntimeError(f"--pick {pick}: that candidate shows no detectable change")
    else:
        if not valid:
            raise RuntimeError(
                f"no candidate cell changed >= {MIN_CHANGE_PX}px vs state "
                f"{from_state!r} — the generation did not produce the state. "
                f"Inspect {run_dir / 'candidates.png'} and regenerate.")
        # median changed-pixels: robust against both a cell that barely changed
        # and a cell that drifted everywhere
        valid.sort(key=lambda c: c["changed_px"])
        chosen = valid[len(valid) // 2]

    use_region = tuple(int(v) for v in region) if region else chosen["auto_bbox"]
    state_img = composite_back(base, chosen["image"], use_region)
    state_rel = f"states/{to_state}.png"
    save_png(state_img, asset / state_rel)

    verify = verify_outside_region(base, state_img, use_region)
    if not verify["identical_outside_region"]:
        raise RuntimeError(f"composite-back guarantee violated: {verify}")

    entry = {"file": state_rel, "region": list(use_region),
             "derivedFrom": from_state, "pickedCell": chosen["index"]}
    if emissive:
        glow = extract_glow(state_img, base)
        glow_rel = f"overlays/{to_state}_glow.png"
        save_png(glow, asset / glow_rel)
        entry["overlay"] = glow_rel
        entry["blend"] = "screen"
        entry["emissive"] = True
    identity.setdefault("states", {})[to_state] = entry
    save_identity(asset, identity)
    emit_juice(identity, asset / "juice.json")

    _check_strip([(from_state, base), (to_state, state_img),
                  ("diff x4", _diff_heat(base, state_img))],
                 run_dir / "state-check.png")
    report = {
        "object": identity["name"], "state": to_state, "from": from_state,
        "file": state_rel, "region": list(use_region),
        "picked_cell": chosen["index"], "changed_px": chosen["changed_px"],
        "candidates_changed_px": [c["changed_px"] for c in candidates],
        "outside_region": verify, "despill": despill_info,
        "emissive": emissive, "run_dir": _portable(run_dir),
        "pass": verify["identical_outside_region"],
    }
    (run_dir / "state-report.json").write_text(json.dumps(report, indent=1))
    return report


def _transition_region(identity: dict, from_state: str, to_state: str,
                       a: Image.Image, b: Image.Image) -> tuple[int, int, int, int]:
    """Fixed change-window for a transition: union of the two states' stored
    regions, else the auto-detected diff between the endpoints."""
    boxes = []
    for s in (from_state, to_state):
        r = identity.get("states", {}).get(s, {}).get("region")
        if r:
            boxes.append(tuple(int(v) for v in r))
    if not boxes:
        _, bbox = auto_change_region(a, b)
        if bbox is None:
            raise RuntimeError(f"states {from_state!r} and {to_state!r} are identical — "
                               "nothing to transition")
        boxes.append(bbox)
    x0 = min(bx for bx, _, _, _ in boxes)
    y0 = min(by for _, by, _, _ in boxes)
    x1 = max(bx + bw for bx, _, bw, _ in boxes)
    y1 = max(by + bh for _, by, _, bh in boxes)
    return (x0, y0, x1 - x0, y1 - y0)


def run_transition(*, provider, asset: Path, from_state: str, to_state: str,
                   frames: int = 4, fps: float = 12.0, delta: str = "",
                   subject: str = "", style: str = "",
                   style_ref: Path | None = None,
                   slice_mode: str = "components") -> dict:
    """Generate the in-between strip from_state -> to_state, endpoints locked."""
    if not 2 <= frames <= 6:
        raise ValueError("transition strips are 2-6 frames (spec §1.2)")
    asset = Path(asset)
    identity = load_identity(asset)
    a = resolve_state_image(asset, identity, from_state)
    b = resolve_state_image(asset, identity, to_state)
    if a.size != b.size:
        raise ValueError("endpoint states are not canvas-locked — re-register them")
    subject = subject or f"the object shown in the reference images ({identity['name']})"
    delta = delta or f"the change from {from_state} to {to_state}"

    slug = f"{from_state}_to_{to_state}"
    run_dir = asset / "runs" / f"transition-{slug}"
    run_dir.mkdir(parents=True, exist_ok=True)

    rows, cols = grid_for_frames(frames)
    n_cells = rows * cols
    sheet_w, sheet_h = sheet_size_for_grid(rows, cols)
    cw, ch = cell_size(sheet_w, sheet_h, rows, cols)

    # template: first cell = actual A, last frame cell = actual B; middle cells
    # carry the nearer endpoint; padded cells repeat B
    cells = []
    for i in range(n_cells):
        if i == 0:
            cells.append(a)
        elif i >= frames - 1:
            cells.append(b)
        else:
            cells.append(a if i < frames / 2 else b)
    build_tiled_sheet(cells, rows, cols, cw, ch, out_path=run_dir / "anchor-sheet.png")

    scripts = []
    for i in range(n_cells):
        if i == 0:
            scripts.append(f"EXACTLY the starting state '{from_state}' as shown in the "
                           "template cell — reproduce it unchanged")
        elif i == frames - 1:
            scripts.append(f"EXACTLY the ending state '{to_state}' as shown in the "
                           "template cell — reproduce it unchanged")
        elif i > frames - 1:
            scripts.append(f"EXACT repeat of the ending state '{to_state}' (filler cell)")
        else:
            pct = round(100 * i / (frames - 1))
            scripts.append(f"the object {pct}% of the way through {delta}")
    prompt = build_transition_prompt(subject=subject, from_state=from_state,
                                     to_state=to_state, rows=rows, cols=cols,
                                     frames=frames, cell_scripts=scripts, style=style,
                                     ref_notes=("The first reference image defines the "
                                                "art style. " if style_ref else ""))
    (run_dir / "prompt.txt").write_text(prompt)
    refs = ([style_ref] if style_ref else []) + [run_dir / "anchor-sheet.png"]
    raw_path = run_dir / "raw-sheet.png"
    provider.generate(prompt, raw_path, (sheet_w, sheet_h), refs=refs)

    raw = Image.open(raw_path)
    if raw.size != (sheet_w, sheet_h):
        raw = raw.resize((sheet_w, sheet_h), Image.Resampling.LANCZOS)
    cleaned, despill_info = remove_chroma_background_adaptive(raw)
    cleaned.save(run_dir / "sheet-transparent.png", optimize=True)

    if slice_mode == "grid":
        sliced = slice_by_grid(cleaned, rows, cols, n_cells)
    else:
        sliced = slice_frames(cleaned, n_cells, rows, cols)
    sliced = sliced[:frames]

    region = _transition_region(identity, from_state, to_state, a, b)
    out_frames: list[Image.Image] = []
    for i, cand in enumerate(sliced):
        if i == 0:
            out_frames.append(a.copy())        # endpoint locked: actual pixels
        elif i == frames - 1:
            out_frames.append(b.copy())
        else:
            reg = register_to_anchor(a, cand)
            out_frames.append(composite_back(a, reg, region))

    # code guarantee: every frame identical to A outside the transition region
    checks = [verify_outside_region(a, f, region) for f in out_frames]
    if not all(c["identical_outside_region"] for c in checks):
        raise RuntimeError(f"transition composite-back violated: {checks}")

    strip_dir = asset / "states" / f"{slug}"
    strip_dir.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(out_frames):
        save_png(f, strip_dir / f"frame_{i}.png")
    manifest = pack(out_frames, run_dir, name=f"{identity['name']}-{slug}",
                    fps=fps, loop=False)
    contact_sheet(out_frames, run_dir / "contact-sheet.png",
                  label=f"{identity['name']} {from_state}->{to_state} {frames}f")
    gif_preview(out_frames, run_dir / "preview.gif", fps=fps)
    write_review_page(run_dir, manifest)

    identity.setdefault("transitions", {})[f"{from_state}>{to_state}"] = {
        "frames": f"states/{slug}/", "fps": fps, "count": frames,
        "region": list(region),
    }
    save_identity(asset, identity)

    report = {
        "object": identity["name"], "transition": f"{from_state}>{to_state}",
        "frames": frames, "fps": fps, "region": list(region),
        "endpoints_locked": True,
        "outside_region_ok": all(c["identical_outside_region"] for c in checks),
        "despill": despill_info, "run_dir": _portable(run_dir),
        "pass": True,
    }
    (run_dir / "transition-report.json").write_text(json.dumps(report, indent=1))
    return report
