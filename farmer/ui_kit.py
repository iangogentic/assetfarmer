"""Extract a text-free UI component atlas into named production PNGs.

The atlas must already be a despilled RGBA image.  Extraction is strict: the
number of connected components must exactly match the declared names, so a
fused/missing asset cannot silently shift every later name.
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np
from PIL import Image

from .slice import _label


def _file_sha(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_ui_kit(sheet_path: Path, out_dir: Path, names: list[str],
                   order: str = "area") -> dict:
    if not names or any(not name or "/" in name or "\\" in name for name in names):
        raise ValueError("ui-kit names must be nonempty filename-safe tokens")
    if len(set(names)) != len(names):
        raise ValueError("ui-kit names must be unique")
    if order not in {"area", "row-major"}:
        raise ValueError("ui-kit order must be area or row-major")

    sheet = Image.open(sheet_path).convert("RGBA")
    rgba = np.asarray(sheet, dtype=np.uint8)
    components = _label(rgba[..., 3])
    if len(components) != len(names):
        found = ", ".join(f"area={item.area} bbox={item.bbox}" for item in
                          sorted(components, key=lambda item: -item.area))
        raise ValueError(
            f"ui-kit declared {len(names)} assets but found {len(components)} "
            f"connected components: [{found}]")
    if order == "area":
        components.sort(key=lambda item: (-item.area, item.cy, item.cx))
    else:
        components.sort(key=lambda item: (item.cy, item.cx))

    out_dir = out_dir.resolve()
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{out_dir.name}.staging-",
                                  dir=out_dir.parent))
    assets = []
    try:
        for name, component in zip(names, components):
            x0, y0, x1, y1 = component.bbox
            crop = rgba[y0:y1, x0:x1].copy()
            crop[~component.mask[y0:y1, x0:x1]] = 0
            output = stage / f"{name}.png"
            Image.fromarray(crop, "RGBA").save(output, optimize=True)
            assets.append({
                "name": name,
                "file": output.name,
                "source_bbox": [x0, y0, x1 - x0, y1 - y0],
                "intrinsic_size": [x1 - x0, y1 - y0],
                "alpha_pixels": int(component.area),
                "sha256": _file_sha(output),
            })
        manifest = {
            "schema_version": 1,
            "kind": "assetfarmer.ui_component_kit",
            "source": str(sheet_path.resolve()),
            "source_sha256": _file_sha(sheet_path),
            "canvas": list(sheet.size),
            "order": order,
            "assets": assets,
            "pass": True,
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        backup = out_dir.with_name(out_dir.name + ".last-good")
        if backup.exists():
            shutil.rmtree(backup)
        if out_dir.exists():
            out_dir.rename(backup)
        stage.rename(out_dir)
        return manifest
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
