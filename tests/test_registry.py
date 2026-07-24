"""Registry + adopt: identity.json schema, bottom-center pivot, footprint,
run migration, find_asset, scene adoption with layer manifest."""

from _helpers import REPO, rgba_object  # noqa: F401

import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from farmer import registry
from farmer.pack import pack

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    # source material: an anchor + a packed run (as the pipeline would leave it)
    anchor_path = root / "src" / "thing.png"
    anchor_path.parent.mkdir(parents=True)
    obj = rgba_object(200, 340)
    obj.save(anchor_path)
    runs = root / "src" / "runs" / "thing"
    (runs / "flicker").mkdir(parents=True)
    (runs / "canvas.json").write_text(json.dumps(
        {"cell_w": 512, "cell_h": 512, "canvas_box": [10, 20, 210, 360]}))
    pack([rgba_object(200, 340) for _ in range(3)], runs / "flicker",
         name="thing-flicker", fps=8.0)

    ident_path = registry.adopt_object(root, "thing", anchor_path, runs,
                                       style="styles/test")
    asset = registry.find_asset(root, "thing")
    assert asset == root / "objects" / "thing"
    identity = registry.load_identity(asset)

    # schema
    for key in ("name", "kind", "anchor", "canvas", "pivot", "footprint",
                "sockets", "style", "states", "transitions", "juice"):
        assert key in identity, f"identity missing {key}"
    assert identity["kind"] == "object"
    assert identity["style"] == "styles/test"
    assert (asset / identity["anchor"]).is_file()
    assert (asset / "juice.json").is_file()

    # canvas spec carries the canvas lock
    assert identity["canvas"]["w"] == 200 and identity["canvas"]["h"] == 340
    assert identity["canvas"]["canvas_box"] == [10, 20, 210, 360]

    # pivot: bottom-center of the subject's alpha bbox
    arr = np.asarray(obj)
    ys, xs = np.nonzero(arr[..., 3] > 16)
    assert identity["pivot"]["y"] == int(ys.max()) + 1
    assert abs(identity["pivot"]["x"] - (int(xs.min()) + int(xs.max()) + 1) // 2) <= 1
    assert identity["pivot"]["convention"] == "bottom-center"

    # footprint: ground band inside the sprite bounds
    fp = identity["footprint"]
    assert fp["y"] + fp["h"] == identity["pivot"]["y"]
    assert fp["w"] > 0 and fp["h"] > 0

    # states: idle -> anchor; loops migrated with their artifacts
    assert identity["states"]["idle"]["file"] == "anchor.png"
    assert identity["loops"]["flicker"]["frames"] == 3
    assert (asset / "runs" / "flicker" / "manifest.json").is_file()
    assert len(list((asset / "runs" / "flicker" / "frames").glob("*.png"))) == 3

    # resolve_state_image + unknown state error
    im = registry.resolve_state_image(asset, identity, "idle")
    assert im.size == (200, 340)
    try:
        registry.resolve_state_image(asset, identity, "warp")
        raise AssertionError("unknown state should have raised")
    except KeyError:
        pass

    # character adoption
    registry.adopt_character(root, "guy", anchor_path, None)
    cid = registry.load_identity(root / "characters" / "guy")
    assert cid["kind"] == "character" and cid["animations"] == {}

    # scene adoption with a planes manifest
    plate = root / "src" / "plate.png"
    Image.new("RGB", (300, 200), (90, 100, 120)).save(plate)
    planes_src = root / "src" / "env"
    (planes_src / "planes").mkdir(parents=True)
    Image.new("RGBA", (60, 40)).save(planes_src / "planes" / "02-thing.png")
    Image.new("RGB", (300, 200)).save(planes_src / "base-plate.png")
    (planes_src / "planes.json").write_text(json.dumps({
        "source": str(plate), "base": "base-plate.png",
        "planes": [{"name": "thing", "file": "planes/02-thing.png",
                    "x": 0, "y": 0, "w": 60, "h": 40, "z": 2, "parallax": 0.5}]}))
    registry.adopt_scene(root, "lab", plate, planes_src)
    sid = registry.load_identity(root / "scenes" / "lab")
    assert sid["kind"] == "scene"
    assert sid["layers"] == "layers/planes.json"
    assert (root / "scenes" / "lab" / "layers" / "planes" / "02-thing.png").is_file()
    assert sid["styleContract"]["keepClauses"], "scene needs default keep clauses"
    assert sid["variants"] == {} and sid["slots"] == []

    # find_asset errors
    try:
        registry.find_asset(root, "ghost")
        raise AssertionError("missing asset should have raised")
    except FileNotFoundError:
        pass

print("test_registry OK")
