"""pack() manifest schema + atlas geometry + canvas-lock enforcement."""

from _helpers import REPO, rgba_object  # noqa: F401

import json
import tempfile
from pathlib import Path

from PIL import Image

from farmer.pack import pack

frames = [rgba_object(120, 200, body=(90 + 20 * i, 140, 90)) for i in range(5)]

with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp)
    manifest = pack(frames, out, name="probe", fps=10.0, loop=True)

    # required schema
    for key in ("name", "fps", "loop", "frame_size", "atlas", "frames"):
        assert key in manifest, f"manifest missing {key}"
    assert manifest["name"] == "probe"
    assert manifest["fps"] == 10.0
    assert manifest["frame_size"] == {"w": 120, "h": 200}
    assert len(manifest["frames"]) == 5
    for i, fr in enumerate(manifest["frames"]):
        for k in ("file", "x", "y", "w", "h"):
            assert k in fr, f"frame rect missing {k}"
        assert (out / fr["file"]).is_file(), f"frame file missing: {fr['file']}"
        assert fr["w"] == 120 and fr["h"] == 200
    # rects land inside the atlas
    atlas = Image.open(out / manifest["atlas"])
    for fr in manifest["frames"]:
        assert fr["x"] + fr["w"] <= atlas.width
        assert fr["y"] + fr["h"] <= atlas.height
    # manifest.json on disk matches the return value
    on_disk = json.loads((out / "manifest.json").read_text())
    assert on_disk == manifest

    # canvas-lock: mixed sizes are rejected
    try:
        pack(frames + [rgba_object(60, 100)], out, name="bad")
        raise AssertionError("mixed frame sizes should have raised")
    except ValueError:
        pass

print("test_manifest OK")
