"""Templated prompt builder.

Combines: agent-sprite-forge's hardened grid invariants (MIT) + per-cell pose
scripts (sprite-sheet-creator pattern) + sprite-gen's anchor-lock language
("anchors own identity, this generation owns motion only").
"""

from __future__ import annotations

_ORDINALS = ["first", "second", "third", "fourth"]


def _cell_lines(rows: int, cols: int, cell_scripts: list[str]) -> str:
    lines = []
    i = 0
    for r in range(rows):
        for c in range(cols):
            if i >= len(cell_scripts):
                break
            lines.append(f"- Row {r + 1}, column {c + 1} (frame {i + 1}): {cell_scripts[i]}")
            i += 1
    return "\n".join(lines)


def build_sheet_prompt(*, subject: str, action: str, rows: int, cols: int,
                       cell_scripts: list[str], style: str = "",
                       anchor: bool = True, ref_notes: str = "") -> str:
    """Build the full generation prompt for one animation grid sheet."""
    n_cells = rows * cols
    n_frames = len(cell_scripts)
    if n_frames > n_cells:
        raise ValueError(f"{n_frames} scripts but only {n_cells} cells")
    scripts = list(cell_scripts)
    # Pad unused cells with loop-return repeats of frame 1 (never leave a cell empty).
    for pad in range(n_cells - n_frames):
        scripts.append("EXACT repeat of frame 1's pose (loop-return filler frame)")

    parts = [
        f"A sprite animation sheet: a {rows}x{cols} grid ({rows} rows, {cols} columns, "
        f"{n_cells} equal invisible cells) of the SAME subject in {n_cells} consecutive "
        f"animation frames of the action: {action}.",
        f"Subject: {subject}.",
    ]
    if style:
        parts.append(f"Art style: {style}.")
    if ref_notes:
        parts.append(ref_notes)
    if anchor:
        parts.append(
            "The reference images own the subject's identity and geometry — this generation "
            "owns MOTION ONLY. The last reference image is a scale-and-root template: the same "
            "accepted master frame repeated in every cell at the exact intended position. "
            "Preserve its exact cell locations, camera distance, standing-equivalent anatomical "
            "scale, body proportions, foot-contact line, and padding. Change ONLY the pose in "
            "each cell per the frame list below. Never zoom, resize, restyle, or redesign the "
            "subject. Never reproduce guide boxes, borders, labels, or separators.")
    parts.append("Frame-by-frame (read row by row, left to right):\n" + _cell_lines(rows, cols, scripts))
    parts.append(
        "STRICT RULES:\n"
        "- The background is 100% solid flat magenta #FF00FF everywhere. No gradients, no "
        "vignette, no shadows on the background, no floor, no props other than those described.\n"
        f"- Exactly {rows}x{cols} = {n_cells} cells. No borders, lines, or frames between cells. "
        "The cells are invisible; only the magenta background separates the subjects.\n"
        "- Identical subject identity, colors, materials, outfit, and details in every cell.\n"
        "- Same camera angle and camera distance in every cell; the subject's anatomical scale "
        "is constant — natural pose changes may alter the silhouette but never the body size.\n"
        "- The subject stays centered in its cell inside the central 70% safe area with generous "
        "magenta margin on all four sides. Nothing — no limb, hair, prop, glow, or particle — "
        "may touch or cross a cell edge.\n"
        "- No light bloom, halo, glow gradient, cast light, or shadow may be painted onto the "
        "magenta background. Brightness changes happen only on the subject's own surfaces; the "
        "background stays pure flat #FF00FF right up to the subject's silhouette.\n"
        "- Every cell's subject is fully separated from its neighbors by pure magenta.\n"
        "- No text, no labels, no watermarks, no UI, no speech bubbles.")
    return "\n\n".join(parts)


_STRICT_SHEET_RULES = (
    "STRICT RULES:\n"
    "- The background is 100% solid flat magenta #FF00FF everywhere. No gradients, no "
    "vignette, no shadows on the background, no floor.\n"
    "- No borders, lines, or frames between cells; the cells are invisible.\n"
    "- Identical object identity, colors, materials, and details in every cell.\n"
    "- Same camera angle and camera distance in every cell; the object's scale, position "
    "within its cell, and silhouette outline stay EXACTLY as in the reference template.\n"
    "- Nothing may touch or cross a cell edge.\n"
    "- No light bloom, halo, glow gradient, cast light, or shadow may be painted onto the "
    "magenta background. Brightness changes happen only on the object's own surfaces "
    "(a lit bulb glows on the bulb and shade surfaces, never onto the background).\n"
    "- No text, labels, watermarks, or UI.")


def build_state_prompt(*, subject: str, state: str, delta: str,
                       rows: int, cols: int, style: str = "",
                       ref_notes: str = "") -> str:
    """Prompt for an object semantic-state sheet: every cell = the SAME new state.

    Co-generating the state in all cells of one canvas forces identity; the
    pipeline then picks the best cell and composites the anchor back outside
    the change region.
    """
    n = rows * cols
    parts = [
        f"An object state sheet: a {rows}x{cols} grid ({n} equal invisible cells) showing "
        f"the SAME object in the SAME new state in every cell.",
        f"Object: {subject}.",
        f"New state: {state} — {delta}.",
    ]
    if style:
        parts.append(f"Art style: {style}.")
    if ref_notes:
        parts.append(ref_notes)
    parts.append(
        "The last reference image is the object's current state tiled into every cell at "
        "the exact intended scale and position. Repaint each cell with ONLY this change: "
        f"{delta}. Everything else — outline, proportions, materials, colors, camera, "
        "position in the cell — must stay EXACTLY as in the reference template. "
        "Do not move, rotate, resize, restyle, or redesign the object.")
    parts.append(_STRICT_SHEET_RULES)
    return "\n\n".join(parts)


def build_transition_prompt(*, subject: str, from_state: str, to_state: str,
                            rows: int, cols: int, frames: int,
                            cell_scripts: list[str], style: str = "",
                            ref_notes: str = "") -> str:
    """Prompt for a transition strip: first cell = from-state, last = to-state,
    middle cells = the choreographed in-betweens."""
    n = rows * cols
    lines = []
    for i, script in enumerate(cell_scripts):
        r, c = divmod(i, cols)
        lines.append(f"- Row {r + 1}, column {c + 1} (frame {i + 1}): {script}")
    parts = [
        f"An object transition sheet: a {rows}x{cols} grid ({n} equal invisible cells) of "
        f"the SAME object animating from state '{from_state}' to state '{to_state}' in "
        f"{frames} consecutive frames.",
        f"Object: {subject}.",
    ]
    if style:
        parts.append(f"Art style: {style}.")
    if ref_notes:
        parts.append(ref_notes)
    parts.append(
        "The last reference image is a template with the actual endpoint states already "
        "placed: the FIRST cell shows the true starting state and the LAST cell shows the "
        "true ending state, each at the exact intended scale and position. Reproduce those "
        "two endpoint cells EXACTLY as given, and paint only the in-between cells as a "
        "smooth, evenly spaced progression between them. The object never moves, rotates, "
        "or changes scale — only the transitioning parts change.")
    parts.append("Frame-by-frame (read row by row, left to right):\n" + "\n".join(lines))
    parts.append(_STRICT_SHEET_RULES)
    return "\n\n".join(parts)


def build_scene_variant_prompt(*, variant: str, delta: str,
                               keep_clauses: list[str], style: str = "",
                               size: tuple[int, int] | None = None) -> str:
    """Prompt for an edit-ref scene variant pass (anchor plate as reference)."""
    parts = [
        "Repaint the referenced scene image as a variant of itself. The reference image "
        "is the canonical master plate; this generation is an edit of it, not a new scene.",
        f"Variant: {variant} — {delta}.",
    ]
    if style:
        parts.append(f"Art style: {style}.")
    keep = "\n".join(f"- {c}" for c in keep_clauses)
    parts.append("KEEP (verbatim requirements):\n" + keep)
    if size:
        parts.append(f"The output canvas is exactly {size[0]}x{size[1]} pixels, "
                     "framed identically to the reference.")
    parts.append("No text, labels, watermarks, or UI. Do not add, remove, or move any "
                 "object; only the lighting, palette, and mood change.")
    return "\n\n".join(parts)


def build_master_prompt(*, subject: str, style: str = "", pose: str = "standing idle, "
                        "relaxed neutral stance, arms at sides, facing the viewer",
                        ref_notes: str = "") -> str:
    """Prompt for a single master/anchor frame on solid magenta."""
    parts = [
        f"A single full-body character/asset frame for a sprite pipeline: {subject}.",
        f"Pose: {pose}.",
    ]
    if style:
        parts.append(f"Art style: {style}.")
    if ref_notes:
        parts.append(ref_notes)
    parts.append(
        "STRICT RULES:\n"
        "- The background is 100% solid flat magenta #FF00FF. No gradients, no shadow on the "
        "ground, no floor, no environment.\n"
        "- One single subject, whole body fully visible, centered, occupying about 65-75% of "
        "the image height, generous magenta margin on all sides.\n"
        "- No light bloom, halo, glow gradient, cast light, or shadow on the magenta background; "
        "brightness lives only on the subject's own surfaces.\n"
        "- Nothing touches the image edges.\n"
        "- No text, labels, watermarks, or UI.")
    return "\n\n".join(parts)
