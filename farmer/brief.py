"""Image-to-video handoff briefs for locomotion & cinemagraphs.

Grid sheets empirically fail for walk/run cycles (the ai-game-spritesheets
boundary finding). Instead of pretending, emit a Dreamina/Seedance-ready
brief: a start-frame PNG + a prompt file the human (or an agent with video
tooling) pastes into the i2v tool. Deterministic text only — no API calls.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image


def write_brief(*, start_frame: Path, action: str, out_dir: Path,
                subject: str = "the character shown in the start frame",
                style: str = "", seconds: int = 5, camera: str = "locked-off static camera",
                notes: str = "") -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    start_frame = Path(start_frame)
    if not start_frame.is_file():
        raise FileNotFoundError(f"start frame missing: {start_frame}")
    # copy the start frame in (flatten alpha onto neutral gray if RGBA)
    im = Image.open(start_frame)
    dest = out_dir / "start-frame.png"
    if im.mode == "RGBA":
        base = Image.new("RGB", im.size, (128, 128, 128))
        base.paste(im, (0, 0), im)
        base.save(dest)
    else:
        im.convert("RGB").save(dest)

    prompt = (
        f"{subject} performing: {action}. "
        f"{'Art style: ' + style + '. ' if style else ''}"
        f"Perfect seamless loop: the last frame matches the first frame exactly. "
        f"{camera}, no camera motion, no zoom, no cuts. "
        f"The subject stays in place (treadmill-style {action} if locomotion) — centered, "
        f"constant scale, feet on a constant baseline. "
        f"Plain unchanging background exactly as in the start frame. "
        f"Natural weight and secondary motion; no morphing, no identity drift, no added objects."
        f"{' ' + notes if notes else ''}"
    )
    brief = {
        "tool": "Dreamina / Seedance (image-to-video)",
        "start_frame": "start-frame.png",
        "duration_seconds": seconds,
        "prompt": prompt,
        "post": ("Downstream: sample frames from the returned video at the target fps, "
                 "then run `farmer cutout`/align/pack on the sampled frames if a sprite "
                 "strip is needed, or ship the video loop directly."),
    }
    (out_dir / "brief.json").write_text(json.dumps(brief, indent=1))
    (out_dir / "brief.txt").write_text(prompt + "\n")
    return brief
