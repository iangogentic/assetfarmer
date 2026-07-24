"""Provider abstraction: generate(prompt, refs, size, out_path) -> verified PNG path."""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from pathlib import Path


class GenerationError(RuntimeError):
    pass


class ProviderUnavailable(GenerationError):
    """Raised at provider SELECTION time (constructor) when a provider's
    prerequisites are missing — CLI absent, API key env var unset. Never raised
    mid-pipeline: if you got a Provider instance, it is usable."""


@dataclass
class Capabilities:
    refs: bool = False          # can attach reference images
    edit: bool = False          # has a true edit endpoint (in-place edit semantics)
    transparent: bool = False   # can emit transparent PNGs natively
    max_refs: int = 0
    sizes: tuple = field(default_factory=tuple)  # allowed "WxH" strings; empty = any


class Provider(abc.ABC):
    name = "base"
    capabilities = Capabilities()

    @abc.abstractmethod
    def generate(self, prompt: str, out_path: Path, size: tuple[int, int],
                 refs: list[Path] | None = None) -> Path:
        """Generate one image. Must return the path of a verified, readable PNG
        saved at out_path. Raise GenerationError on failure (after any retry)."""

    def verify_png(self, path: Path) -> None:
        from PIL import Image
        if not Path(path).is_file():
            raise GenerationError(f"{self.name}: output file missing: {path}")
        try:
            with Image.open(path) as im:
                im.verify()
            with Image.open(path) as im:  # verify() invalidates; reopen to load
                im.load()
        except Exception as exc:  # noqa: BLE001
            raise GenerationError(f"{self.name}: invalid image at {path}: {exc}") from exc
