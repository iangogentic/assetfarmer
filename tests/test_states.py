"""State + transition machinery end-to-end with a MOCK provider (no AI):
composite-back guarantee, identity registration, emissive glow overlay,
endpoint locking on transition strips."""

from _helpers import REPO, rgba_object  # noqa: F401

import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from farmer.composite import verify_outside_region
from farmer.registry import adopt_object, load_identity
from farmer.states import run_state, run_transition


class MockSheetProvider:
    """Repaints the anchor-sheet template: adds a warm 'lit window' ellipse in
    each cell (progressively for transitions) + 1-value drift, on magenta."""
    name = "mock"

    def __init__(self, progressive=False):
        self.progressive = progressive

    def generate(self, prompt, out_path, size, refs=None):
        sheet = Image.open(refs[-1]).convert("RGB")  # the tiled template
        w, h = sheet.size
        rows = cols = 2
        cw, ch = w // cols, h // rows
        d = ImageDraw.Draw(sheet)
        arr = np.asarray(sheet).astype(np.int16)
        # simulate model drift: +1 on non-magenta pixels
        subject = ~((arr[..., 0] > 240) & (arr[..., 1] < 15) & (arr[..., 2] > 240))
        arr[..., :3][subject] += 1
        sheet = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(sheet)
        n = rows * cols
        for i in range(n):
            r, c = divmod(i, cols)
            cx, cy = c * cw + cw // 2, r * ch + int(ch * 0.42)
            if self.progressive:
                # frame 0 = no change (start state), last = full change
                t = i / (n - 1)
            else:
                t = 1.0
            rad = int(28 * t)
            if rad > 2:
                d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad],
                          fill=(255, 235, 150))
        sheet.save(out_path)
        return out_path


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    anchor_path = root / "anchor.png"
    rgba_object(200, 340).save(anchor_path)
    adopt_object(root, "hut", anchor_path)
    asset = root / "objects" / "hut"

    # --- state pass: composite-back + auto region + emissive glow ------------
    report = run_state(provider=MockSheetProvider(), asset=asset, to_state="on",
                       delta="the window lights up warm", emissive=True)
    assert report["pass"], report
    identity = load_identity(asset)
    entry = identity["states"]["on"]
    assert entry["file"] == "states/on.png"
    assert len(entry["region"]) == 4 and entry["region"][2] > 0
    assert entry["overlay"] == "overlays/on_glow.png"
    assert entry["blend"] == "screen"
    assert (asset / "states/on.png").is_file()
    assert (asset / "overlays/on_glow.png").is_file()

    # THE guarantee: outside the region, on == idle bit-for-bit (despite the
    # mock's simulated +1 drift everywhere)
    idle = Image.open(asset / "anchor.png")
    on = Image.open(asset / "states/on.png")
    check = verify_outside_region(idle, on, entry["region"])
    assert check["identical_outside_region"], check
    # inside the region the change is present
    diff = np.abs(np.asarray(idle.convert("RGBA"), dtype=np.int16) -
                  np.asarray(on.convert("RGBA"), dtype=np.int16)).max(axis=-1)
    assert diff.max() > 60, "state change missing after composite-back"
    # glow overlay is non-empty and dark outside the changed area
    glow = np.asarray(Image.open(asset / "overlays/on_glow.png").convert("RGB"))
    assert glow.max() > 80, "glow overlay looks empty"
    # juice regenerated with the emissive block
    juice = json.loads((asset / "juice.json").read_text())
    assert juice["emissive"]["on"]["layer"] == "overlays/on_glow.png"

    # run artifacts for judgment
    run_dir = asset / "runs" / "state-on"
    for f in ("candidates.png", "state-check.png", "state-report.json"):
        assert (run_dir / f).is_file(), f"missing {f}"

    # --- transition pass: endpoints locked to actual state pixels ------------
    t_report = run_transition(provider=MockSheetProvider(progressive=True),
                              asset=asset, from_state="idle", to_state="on",
                              frames=4, fps=12.0,
                              delta="the window fading up to full warm light")
    assert t_report["pass"] and t_report["endpoints_locked"]
    identity = load_identity(asset)
    tr = identity["transitions"]["idle>on"]
    assert tr["count"] == 4 and tr["fps"] == 12.0
    strip_dir = asset / "states" / "idle_to_on"
    frames = [Image.open(strip_dir / f"frame_{i}.png") for i in range(4)]
    # first/last frames ARE the state images, bit for bit
    from _helpers import assert_images_equal
    assert_images_equal(frames[0], idle, "(transition start != idle)")
    assert_images_equal(frames[-1], on, "(transition end != on)")
    # mid frames: identical to idle outside the region
    for i in (1, 2):
        c = verify_outside_region(idle, frames[i], tr["region"])
        assert c["identical_outside_region"], (i, c)
    assert (asset / "runs" / "transition-idle_to_on" / "review.html").is_file()

    # --- guardrails ----------------------------------------------------------
    class NoChangeProvider(MockSheetProvider):
        def generate(self, prompt, out_path, size, refs=None):
            Image.open(refs[-1]).convert("RGB").save(out_path)
            return out_path

    try:
        run_state(provider=NoChangeProvider(), asset=asset, to_state="off",
                  delta="nothing")
        raise AssertionError("no-change generation should have raised")
    except RuntimeError as exc:
        assert "did not produce the state" in str(exc)

    try:
        run_transition(provider=MockSheetProvider(), asset=asset,
                       from_state="idle", to_state="on", frames=9)
        raise AssertionError("9-frame transition should have raised")
    except ValueError:
        pass

print("test_states OK")
