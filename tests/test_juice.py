"""juice.json schema: GSAP-ready recipe with bottom-center pivot origin and
emissive pulse entries for glow-overlay states."""

from _helpers import REPO  # noqa: F401

import json
import tempfile
from pathlib import Path

from farmer.pack import emit_juice

identity = {
    "name": "lamp",
    "canvas": {"w": 200, "h": 400},
    "pivot": {"x": 100, "y": 400, "convention": "bottom-center"},
    "states": {
        "idle": {"file": "anchor.png"},
        "on": {"file": "states/on.png", "overlay": "overlays/on_glow.png",
               "blend": "screen"},
    },
}

with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp) / "juice.json"
    recipe = emit_juice(identity, out)
    on_disk = json.loads(out.read_text())
    assert on_disk == recipe

    # schema
    for key in ("object", "pivot", "transformOrigin", "hover", "press",
                "release", "invalid", "disabled"):
        assert key in recipe, f"juice missing {key}"
    # bottom-center pivot -> 50% 100%
    assert recipe["transformOrigin"] == "50.0% 100.0%"
    assert recipe["pivot"]["convention"] == "bottom-center"
    # press is a volume-preserving squash from the pivot
    assert recipe["press"]["scaleY"] < 1.0 < recipe["press"]["scaleX"]
    assert recipe["press"]["transformOrigin"] == recipe["transformOrigin"]
    assert recipe["hover"]["scale"] > 1.0
    assert "duration" in recipe["hover"] and "ease" in recipe["hover"]
    assert isinstance(recipe["invalid"]["keyframes"]["x"], list)
    assert "saturate" in recipe["disabled"]["filter"]
    # emissive state got a pulse bound to its overlay
    assert recipe["emissive"]["on"]["layer"] == "overlays/on_glow.png"
    assert recipe["emissive"]["on"]["blend"] == "screen"
    assert recipe["emissive"]["on"]["pulse"]["repeat"] == -1

    # off-center pivot math
    ident2 = {"name": "x", "canvas": {"w": 400, "h": 200},
              "pivot": {"x": 100, "y": 150}}
    r2 = emit_juice(ident2, Path(tmp) / "j2.json")
    assert r2["transformOrigin"] == "25.0% 75.0%"

print("test_juice OK")
