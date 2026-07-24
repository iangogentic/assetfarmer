"""End-to-end orchestration for character/object runs.

generate sheet (anchor-tiled) -> despill -> slice -> align (canvas-locked) ->
QA -> pack. Every stage's output lands in the run directory for inspection.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from . import MAGENTA
from . import portable_path as _portable_path
from .align import (align_frames, load_canvas_lock, merge_canvas_box, save_canvas_lock)
from .choreograph import choreograph, is_locomotion
from .despill import remove_chroma_background, remove_chroma_background_adaptive
from .grids import build_anchor_sheet, cell_size, grid_for_frames, sheet_size_for_grid
from .pack import export_site_runtime, pack
from .prompts import build_master_prompt, build_sheet_prompt
from .qa import validate
from .slice import slice_by_grid, slice_frames


def run_cutout(*, provider, image: Path | None, prompt_subject: str | None,
               style: str, out_dir: Path, name: str,
               style_ref: Path | None = None, pose: str | None = None) -> Path:
    """Single-frame path: (optionally generate) -> despill -> RGBA PNG."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if image is None:
        if not prompt_subject:
            raise ValueError("cutout needs --image or --subject (to generate)")
        raw = out_dir / f"{name}-raw.png"
        prompt = build_master_prompt(
            subject=prompt_subject, style=style,
            **({"pose": pose} if pose else {}),
            ref_notes=("Use the reference image for art style, material language, and "
                       "rendering only — it does not define the pose or background."
                       if style_ref else ""))
        provider.generate(prompt, raw, (1024, 1024),
                          refs=[style_ref] if style_ref else None)
        image = raw
    cleaned = remove_chroma_background(Image.open(image))
    bbox = cleaned.getbbox()
    if not bbox:
        raise RuntimeError("cutout produced empty alpha — inspect the raw image")
    out = out_dir / f"{name}.png"
    cleaned.save(out, optimize=True)
    return out


def run_strip(*, provider, name: str, action: str, frames: int,
              anchor: Path, out_root: Path, subject: str, style: str = "",
              style_ref: Path | None = None, script=None, fps: float = 8.0,
              slice_mode: str = "components", site_export: Path | None = None,
              feet_ratio: float = 0.84, subject_height_ratio: float = 0.62) -> dict:
    """Full grid-sheet pipeline for one action of one character/object."""
    if is_locomotion(action) and script is None:
        raise ValueError(f"{action!r} is locomotion — use `farmer brief` (i2v) instead")

    char_dir = Path(out_root) / name
    action_slug = action.lower().replace(" ", "-")
    run_dir = char_dir / action_slug
    run_dir.mkdir(parents=True, exist_ok=True)

    rows, cols = grid_for_frames(frames)
    sheet_w, sheet_h = sheet_size_for_grid(rows, cols)
    cell_w, cell_h = cell_size(sheet_w, sheet_h, rows, cols)
    scripts = choreograph(action, frames, script)

    # 1. anchor-tiled sheet
    master = Image.open(anchor).convert("RGBA")
    anchor_sheet_path = run_dir / "anchor-sheet.png"
    build_anchor_sheet(master, rows, cols, cell_w, cell_h,
                       feet_ratio=feet_ratio, subject_height_ratio=subject_height_ratio,
                       out_path=anchor_sheet_path)

    # 2. generate
    prompt = build_sheet_prompt(
        subject=subject, action=action, rows=rows, cols=cols, cell_scripts=scripts,
        style=style, anchor=True,
        ref_notes=("The first reference image defines the overall art style and rendering. "
                   if style_ref else ""))
    (run_dir / "prompt.txt").write_text(prompt)
    refs = ([style_ref] if style_ref else []) + [Path(anchor), anchor_sheet_path]
    raw_path = run_dir / "raw-sheet.png"
    provider.generate(prompt, raw_path, (sheet_w, sheet_h), refs=refs)

    # 3. despill
    raw = Image.open(raw_path)
    if raw.size != (sheet_w, sheet_h):
        # model sometimes returns a different canvas; scale to the declared grid
        raw = raw.resize((sheet_w, sheet_h), Image.Resampling.LANCZOS)
    cleaned, despill_info = remove_chroma_background_adaptive(raw)
    cleaned.save(run_dir / "sheet-transparent.png", optimize=True)

    # 4. slice (declare the full cell count when cells were padded with repeats)
    n_cells = rows * cols
    declared = n_cells if frames < n_cells else frames
    if slice_mode == "grid":
        sliced = slice_by_grid(cleaned, rows, cols, declared)
    else:
        sliced = slice_frames(cleaned, declared, rows, cols)
    sliced = sliced[:frames]  # drop loop-return filler cells

    # 5. align + canvas lock
    result = align_frames(sliced, cell_w, cell_h)
    lock = load_canvas_lock(char_dir)
    box = result.canvas_box
    if lock and tuple(lock["canvas_box"]) != tuple(box):
        box = merge_canvas_box(tuple(lock["canvas_box"]), box)
        _recrop_sibling_actions(char_dir, box, exclude=action_slug)
    save_canvas_lock(char_dir, cell_w, cell_h, box)
    x0, y0, x1, y1 = box
    frames_out = [w.crop((x0, y0, x1, y1)) for w in result.work_frames]
    # keep full working canvases so later actions can re-crop us
    work_dir = run_dir / "work"
    work_dir.mkdir(exist_ok=True)
    for i, wf in enumerate(result.work_frames):
        wf.save(work_dir / f"work_{i}.png", optimize=True)

    # 6. QA
    report = validate(frames_out, result.torso_jitter_px, frames, run_dir,
                      fps=fps, name=f"{name}/{action_slug}")

    # 7. pack + review page (P3)
    manifest = pack(frames_out, run_dir, name=f"{name}-{action_slug}", fps=fps, loop=True)
    from .qa import write_review_page
    write_review_page(run_dir, manifest)
    if site_export:
        export_site_runtime(frames_out, site_export, f"{name}_{action_slug}")

    report["despill"] = despill_info
    report["manifest"] = manifest["name"]
    report["run_dir"] = _portable_path(run_dir)
    return report


def _recrop_sibling_actions(char_dir: Path, box, exclude: str) -> None:
    """Canvas lock grew: re-crop every other action's frames from stored work canvases."""
    x0, y0, x1, y1 = box
    for action_dir in Path(char_dir).iterdir():
        if not action_dir.is_dir() or action_dir.name == exclude:
            continue
        work_dir = action_dir / "work"
        if not work_dir.is_dir():
            continue
        works = sorted(work_dir.glob("work_*.png"),
                       key=lambda p: int(p.stem.split("_")[1]))
        if not works:
            continue
        frames = [Image.open(p).convert("RGBA").crop((x0, y0, x1, y1)) for p in works]
        frames_dir = action_dir / "frames"
        if frames_dir.is_dir():
            name_prefix = None
            for old in frames_dir.glob("*.png"):
                name_prefix = old.stem.rsplit("_", 1)[0]
                old.unlink()
            if name_prefix:
                for i, f in enumerate(frames):
                    f.save(frames_dir / f"{name_prefix}_{i}.png", optimize=True)
        # refresh manifest frame size if present
        mpath = action_dir / "manifest.json"
        if mpath.is_file():
            man = json.loads(mpath.read_text())
            man["frame_size"] = {"w": x1 - x0, "h": y1 - y0}
            mpath.write_text(json.dumps(man, indent=1))
