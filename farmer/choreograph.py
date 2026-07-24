"""Action name -> per-cell limb script (the falsprite pre-stage, as templates).

The calling agent is the creative brain: for anything not in the template
library it writes its own per-cell script and passes it through (JSON file or
list of strings). No LLM is called from inside the CLI.

Locomotion (walk/run/etc.) is NOT here on purpose — grid sheets empirically
fail for locomotion; route those to brief.py (image-to-video handoff).
"""

from __future__ import annotations

import json
from pathlib import Path

LOCOMOTION_WORDS = {"walk", "walking", "run", "running", "jog", "sprint", "stride",
                    "locomotion", "crawl", "climb", "swim", "fly", "flying"}


def is_locomotion(action: str) -> bool:
    return bool(set(action.lower().replace("-", " ").split()) & LOCOMOTION_WORDS)


def _idle_breathing(n: int) -> list[str]:
    phases = [
        "neutral relaxed stance, shoulders level, arms hanging naturally, chest at rest",
        "inhale begins: chest and shoulders rise very slightly (2-3% of body height), head lifts a hair",
        "inhale peak: chest fully lifted, shoulders at their highest, spine slightly extended",
        "exhale begins: chest and shoulders ease back down, head settles",
        "exhale trough: chest at its lowest, shoulders softly dropped, knees micro-bend",
        "settle: returning to the neutral stance, ready to loop back to frame 1",
    ]
    return _resample(phases, n)


def _gesture_presenting(n: int) -> list[str]:
    phases = [
        "neutral stance, both arms relaxed at the sides, looking forward",
        "right arm begins to rise, elbow bending, palm starting to open and turn upward",
        "right arm extended to the side at chest height, open palm up in a presenting gesture, slight lean toward the presented side",
        "presenting hold at full extension: palm fully open, head turned slightly toward the open hand",
        "arm begins to lower, palm relaxing, head turning back to center",
        "arm back at the side, neutral stance again, ready to loop",
    ]
    return _resample(phases, n)


def _stamp_letter(n: int) -> list[str]:
    phases = [
        "holding a rubber stamp in the right hand raised to shoulder height, letter flat on an invisible surface at waist height in front",
        "stamp lifted to its highest point, slight backward lean, focused look down at the letter",
        "stamp driving down toward the letter, arm extending, body leaning in",
        "impact: stamp pressed firmly onto the letter, shoulders dropped into the press, slight squash of the body",
        "stamp lifting back off the letter revealing a red mark, body rebounding upward slightly",
        "stamp returned to shoulder height, satisfied posture, ready to loop",
    ]
    return _resample(phases, n)


def _wave(n: int) -> list[str]:
    phases = [
        "neutral stance, arms at sides",
        "right arm rising, hand starting to open",
        "hand raised beside the head, palm forward, fingers spread",
        "hand tilted to one side mid-wave",
        "hand tilted to the other side mid-wave",
        "arm lowering back to the side, ready to loop",
    ]
    return _resample(phases, n)


# --- object loop presets (2-4 frames) ---------------------------------------

def _flicker(n: int) -> list[str]:
    phases = [
        "the light source at its normal steady brightness, warm glow at normal radius",
        "the light dimmed noticeably: glow radius smaller, core less bright, slightly warmer color",
        "the light at its brightest flare: glow radius largest, core hottest and lightest",
        "the light just below normal brightness, glow settling back, ready to loop",
    ]
    return _resample(phases, n)


def _pulse(n: int) -> list[str]:
    phases = [
        "the object at rest, normal size and brightness",
        "the object gently swollen/brightened by about 4%, glow slightly stronger",
        "the object at peak pulse: brightest, subtly expanded",
        "the object easing back toward rest, ready to loop",
    ]
    return _resample(phases, n)


def _sway(n: int) -> list[str]:
    phases = [
        "the object upright at rest",
        "the object leaning/tipping slightly to the left (2-4 degrees), top moving more than base",
        "the object upright passing through center",
        "the object leaning slightly to the right (2-4 degrees), ready to loop",
    ]
    return _resample(phases, n)


def _steam(n: int) -> list[str]:
    phases = [
        "a small steam wisp just emerging from the object, low and compact",
        "the wisp risen halfway, curling to one side",
        "the wisp near the top of its rise, thinning and dispersing",
        "the wisp almost fully faded at the top while a new wisp starts at the source, ready to loop",
    ]
    return _resample(phases, n)


TEMPLATES = {
    "idle breathing": _idle_breathing,
    "idle": _idle_breathing,
    "gesture presenting": _gesture_presenting,
    "presenting": _gesture_presenting,
    "stamp letter": _stamp_letter,
    "stamping": _stamp_letter,
    "wave": _wave,
    "waving": _wave,
    "flicker": _flicker,
    "pulse": _pulse,
    "sway": _sway,
    "steam": _steam,
}


def _resample(phases: list[str], n: int) -> list[str]:
    """Spread n cells over the phase list (n may be < or > len(phases))."""
    if n <= 0:
        raise ValueError("frame count must be positive")
    if n == len(phases):
        return list(phases)
    return [phases[round(i * (len(phases) - 1) / max(1, n - 1))] for i in range(n)]


def choreograph(action: str, frames: int, script: list[str] | str | Path | None = None) -> list[str]:
    """Return per-cell pose lines for `action`.

    `script` overrides the template library: a list of strings, or a path to a
    JSON file containing a list of strings (one per frame).
    """
    if script is not None:
        if isinstance(script, (str, Path)):
            script = json.loads(Path(script).read_text())
        if not isinstance(script, list) or not all(isinstance(s, str) for s in script):
            raise ValueError("choreography script must be a JSON list of strings")
        if len(script) != frames:
            raise ValueError(f"script has {len(script)} entries but {frames} frames declared")
        return script
    if is_locomotion(action):
        raise ValueError(
            f"action {action!r} is locomotion — grid sheets empirically fail for walk/run "
            f"cycles. Use `farmer brief` to emit an image-to-video handoff instead.")
    key = action.lower().strip()
    if key in TEMPLATES:
        return TEMPLATES[key](frames)
    for name, fn in TEMPLATES.items():
        if name in key:
            return fn(frames)
    raise ValueError(
        f"no choreography template for {action!r}. Templates: {sorted(set(TEMPLATES))}. "
        f"Write your own per-frame script (JSON list of {frames} strings) and pass --script.")
