"""Grid math, layout guides, and anchor-tiled sheets.

Anchor-tiled sheets (from agent-sprite-forge's make_anchor_layout.py, MIT):
tile an accepted master frame into every cell of the grid at a fixed scale and
foot line, so the generator only has to change the pose — the anchor owns
identity, camera distance, scale, and ground contact.

Grid rule: NEVER 1xN for animated bodies (single rows drift horizontally).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from . import MAGENTA

# frames -> (rows, cols). Multi-row always.
_GRIDS = {2: (2, 2), 3: (2, 2), 4: (2, 2), 5: (2, 3), 6: (2, 3),
          7: (3, 3), 8: (3, 3), 9: (3, 3), 10: (3, 4), 11: (3, 4), 12: (3, 4), 16: (4, 4)}


def grid_for_frames(frames: int) -> tuple[int, int]:
    if frames < 2:
        raise ValueError("grid sheets need >= 2 frames (use cutout mode for 1)")
    if frames in _GRIDS:
        return _GRIDS[frames]
    if frames > 16:
        raise ValueError(f"{frames} frames unsupported; max 16 per sheet")
    return _GRIDS[frames + 1]


def sheet_size_for_grid(rows: int, cols: int) -> tuple[int, int]:
    """Pick the codex-native canvas whose aspect best fits rows x cols square-ish cells."""
    if cols > rows:
        return (1536, 1024)
    if rows > cols:
        return (1024, 1536)
    return (1024, 1024)


def cell_size(sheet_w: int, sheet_h: int, rows: int, cols: int) -> tuple[int, int]:
    return sheet_w // cols, sheet_h // rows


def build_layout_guide(rows: int, cols: int, cell_w: int, cell_h: int,
                       safe_margin: float = 0.15, out_path: Path | None = None) -> Image.Image:
    """Geometry-only guide: grid boxes + inner safe-area boxes. Never creative."""
    img = Image.new("RGB", (cols * cell_w, rows * cell_h), MAGENTA)
    d = ImageDraw.Draw(img)
    mx, my = int(cell_w * safe_margin), int(cell_h * safe_margin)
    for r in range(rows):
        for c in range(cols):
            x0, y0 = c * cell_w, r * cell_h
            d.rectangle([x0, y0, x0 + cell_w - 1, y0 + cell_h - 1], outline=(255, 255, 255), width=3)
            d.rectangle([x0 + mx, y0 + my, x0 + cell_w - mx, y0 + cell_h - my],
                        outline=(180, 180, 180), width=2)
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path)
    return img


def build_anchor_sheet(master: Image.Image, rows: int, cols: int,
                       cell_w: int, cell_h: int, *,
                       subject_height_ratio: float = 0.66,
                       subject_width_ratio: float = 0.72,
                       feet_ratio: float = 0.84,
                       out_path: Path | None = None) -> Image.Image:
    """Tile an accepted RGBA master frame into every cell on solid magenta.

    The master must already be background-free (RGBA with clean alpha).
    Scale is fixed: subject fits subject_height_ratio of cell height (and
    width ratio), feet sit on the feet_ratio line — identical in every cell.
    """
    master = master.convert("RGBA")
    bbox = master.getbbox()
    if not bbox:
        raise ValueError("anchor master has no visible subject (empty alpha)")
    subject = master.crop(bbox)

    scale = min((cell_h * subject_height_ratio) / subject.height,
                (cell_w * subject_width_ratio) / subject.width)
    sw = max(1, round(subject.width * scale))
    sh = max(1, round(subject.height * scale))
    subject = subject.resize((sw, sh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (cols * cell_w, rows * cell_h), (*MAGENTA, 255))
    feet_y = round(cell_h * feet_ratio)
    px = (cell_w - sw) // 2
    py = feet_y - sh
    if px < 0 or py < 0:
        raise ValueError("subject ratios place the anchor outside the cell")
    for r in range(rows):
        for c in range(cols):
            canvas.alpha_composite(subject, (c * cell_w + px, r * cell_h + py))
    result = canvas.convert("RGB")
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        result.save(out_path)
    return result
