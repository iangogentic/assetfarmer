"""assetfarmer — game/web-ready visual asset pipeline.

Characters, live objects, environments: agent intelligence does the creative
work, deterministic Pillow+numpy code does the pixel work.
"""

__version__ = "0.1.0"

MAGENTA = (255, 0, 255)


def portable_path(p) -> str:
    """Path string safe to write into tracked artifacts: relative to cwd when
    inside it, else just the final component (never an absolute machine path)."""
    from pathlib import Path
    p = Path(p)
    try:
        return str(p.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return p.name
