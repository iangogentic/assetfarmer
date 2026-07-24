"""Asset registries: characters/ objects/ scenes/ (siblings of styles/).

Each registered asset owns an identity.json — the durable contract every later
generation references:

  object:    anchor path (idle state), canvas spec, pivot (bottom-center),
             footprint rect, named sockets, style pointer, states, transitions
  character: same skeleton, with animations instead of semantic states
  scene:     master plate, canvas, layer manifest pointer, style contract
             (keep-clauses), variants ledger, light rig, slot map

`farmer adopt` migrates existing pipeline output (selftest/verify runs) into
registry form; state/transition/scenevar commands then extend the registry.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

KIND_DIRS = {"character": "characters", "object": "objects", "scene": "scenes"}
IDENTITY = "identity.json"


def asset_dir(root: Path, kind: str, name: str) -> Path:
    if kind not in KIND_DIRS:
        raise ValueError(f"unknown asset kind {kind!r}; one of {sorted(KIND_DIRS)}")
    return Path(root) / KIND_DIRS[kind] / name


def load_identity(asset: Path) -> dict:
    p = Path(asset) / IDENTITY
    if not p.is_file():
        raise FileNotFoundError(
            f"no {IDENTITY} in {asset} — run `farmer adopt` (or check the path)")
    return json.loads(p.read_text())


def save_identity(asset: Path, identity: dict) -> Path:
    p = Path(asset) / IDENTITY
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(identity, indent=1) + "\n")
    return p


def find_asset(root: Path, name: str) -> Path:
    """Locate a registered asset by name across the three registries."""
    hits = [Path(root) / d / name for d in KIND_DIRS.values()
            if (Path(root) / d / name / IDENTITY).is_file()]
    if not hits:
        raise FileNotFoundError(f"no registered asset named {name!r} under {root}")
    if len(hits) > 1:
        raise ValueError(f"ambiguous asset {name!r}: {[str(h) for h in hits]}")
    return hits[0]


def _pivot_and_footprint(anchor: Image.Image) -> tuple[dict, dict]:
    """Bottom-center pivot + ground footprint from the anchor's alpha bbox.

    Footprint = the bottom 12% band of the subject bbox (visual can overhang
    the collision region — Stardew's display-size vs bounding-box split).
    """
    arr = np.asarray(anchor.convert("RGBA"), dtype=np.uint8)
    ys, xs = np.nonzero(arr[..., 3] > 16)
    if len(xs) == 0:
        raise ValueError("anchor has empty alpha — cannot derive pivot/footprint")
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    pivot = {"x": (x0 + x1) // 2, "y": y1, "convention": "bottom-center"}
    band_y = max(y0, y1 - max(1, round((y1 - y0) * 0.12)))
    band = arr[band_y:y1, :, 3] > 16
    bys, bxs = np.nonzero(band)
    fx0, fx1 = (int(bxs.min()), int(bxs.max()) + 1) if len(bxs) else (x0, x1)
    footprint = {"x": fx0, "y": band_y, "w": fx1 - fx0, "h": y1 - band_y}
    return pivot, footprint


def _canvas_spec(anchor: Image.Image, canvas_lock: dict | None) -> dict:
    spec = {"w": anchor.width, "h": anchor.height}
    if canvas_lock:
        spec.update({k: canvas_lock[k] for k in ("cell_w", "cell_h", "canvas_box")
                     if k in canvas_lock})
    return spec


def _base_identity(kind: str, name: str, anchor: Image.Image,
                   canvas_lock: dict | None, style: str | None) -> dict:
    pivot, footprint = _pivot_and_footprint(anchor)
    return {
        "name": name,
        "kind": kind,
        "anchor": "anchor.png",
        "canvas": _canvas_spec(anchor, canvas_lock),
        "pivot": pivot,
        "footprint": footprint,
        "sockets": [],
        "style": style,
    }


def _adopt_runs(src_root: Path, dest: Path) -> dict:
    """Copy packed animation runs (dirs holding manifest.json) into runs/."""
    found = {}
    src_root = Path(src_root)
    for run_dir in sorted(p for p in src_root.iterdir() if p.is_dir()):
        man_path = run_dir / "manifest.json"
        frames_dir = run_dir / "frames"
        if not (man_path.is_file() and frames_dir.is_dir()):
            continue
        man = json.loads(man_path.read_text())
        dest_run = dest / "runs" / run_dir.name
        dest_run.mkdir(parents=True, exist_ok=True)
        shutil.copy2(man_path, dest_run / "manifest.json")
        dest_frames = dest_run / "frames"
        if dest_frames.is_dir():
            shutil.rmtree(dest_frames)
        shutil.copytree(frames_dir, dest_frames)
        for extra in ("preview.gif", "contact-sheet.png", "validation.json"):
            if (run_dir / extra).is_file():
                shutil.copy2(run_dir / extra, dest_run / extra)
        found[run_dir.name] = {
            "dir": f"runs/{run_dir.name}",
            "frames": len(man.get("frames", [])),
            "fps": man.get("fps"),
            "frame_size": man.get("frame_size"),
        }
    return found


def adopt_character(root: Path, name: str, anchor_path: Path,
                    runs_dir: Path | None = None, style: str | None = None) -> Path:
    dest = asset_dir(root, "character", name)
    dest.mkdir(parents=True, exist_ok=True)
    anchor = Image.open(anchor_path).convert("RGBA")
    lock = None
    if runs_dir and (Path(runs_dir) / "canvas.json").is_file():
        lock = json.loads((Path(runs_dir) / "canvas.json").read_text())
    identity = _base_identity("character", name, anchor, lock, style)
    anchor.save(dest / "anchor.png", optimize=True)
    identity["animations"] = _adopt_runs(runs_dir, dest) if runs_dir else {}
    return save_identity(dest, identity)


def adopt_object(root: Path, name: str, anchor_path: Path,
                 runs_dir: Path | None = None, style: str | None = None,
                 idle_state: str = "idle") -> Path:
    dest = asset_dir(root, "object", name)
    dest.mkdir(parents=True, exist_ok=True)
    anchor = Image.open(anchor_path).convert("RGBA")
    lock = None
    if runs_dir and (Path(runs_dir) / "canvas.json").is_file():
        lock = json.loads((Path(runs_dir) / "canvas.json").read_text())
    identity = _base_identity("object", name, anchor, lock, style)
    anchor.save(dest / "anchor.png", optimize=True)
    identity["states"] = {idle_state: {"file": "anchor.png"}}
    identity["transitions"] = {}
    identity["loops"] = _adopt_runs(runs_dir, dest) if runs_dir else {}
    from .pack import emit_juice  # late import: pack depends on nothing here
    emit_juice(identity, dest / "juice.json")
    identity["juice"] = "juice.json"
    return save_identity(dest, identity)


DEFAULT_KEEP_CLAUSES = [
    "keep the exact camera angle, framing, and canvas composition",
    "keep every wall, window, floor plane, and piece of furniture in its exact position and shape",
    "keep all object silhouettes, proportions, and outlines pixel-registered to the original",
    "change only the lighting, palette, and mood described",
]


def adopt_scene(root: Path, name: str, plate_path: Path,
                planes_dir: Path | None = None, style: str | None = None,
                keep_clauses: list[str] | None = None) -> Path:
    dest = asset_dir(root, "scene", name)
    dest.mkdir(parents=True, exist_ok=True)
    plate = Image.open(plate_path).convert("RGB")
    plate.save(dest / "plate.png", optimize=True)
    identity = {
        "name": name,
        "kind": "scene",
        "plate": "plate.png",
        "canvas": {"w": plate.width, "h": plate.height},
        "style": style,
        "styleContract": {"prompt": None, "palette": [],
                          "keepClauses": keep_clauses or list(DEFAULT_KEEP_CLAUSES)},
        "layers": None,
        "variants": {},
        "lightRig": [],
        "slots": [],
    }
    if planes_dir:
        planes_dir = Path(planes_dir)
        man_path = planes_dir / "planes.json"
        if man_path.is_file():
            layers_dest = dest / "layers"
            if layers_dest.is_dir():
                shutil.rmtree(layers_dest)
            layers_dest.mkdir(parents=True)
            man = json.loads(man_path.read_text())
            for entry in man.get("planes", []):
                src = planes_dir / entry["file"]
                if src.is_file():
                    (layers_dest / "planes").mkdir(exist_ok=True)
                    shutil.copy2(src, layers_dest / entry["file"])
            if (planes_dir / man.get("base", "")).is_file():
                shutil.copy2(planes_dir / man["base"], layers_dest / man["base"])
            (layers_dest / "planes.json").write_text(json.dumps(man, indent=1))
            identity["layers"] = "layers/planes.json"
    return save_identity(dest, identity)


def resolve_state_image(asset: Path, identity: dict, state: str) -> Image.Image:
    states = identity.get("states", {})
    if state not in states:
        raise KeyError(f"object {identity.get('name')!r} has no state {state!r}; "
                       f"known: {sorted(states)}")
    return Image.open(Path(asset) / states[state]["file"]).convert("RGBA")
