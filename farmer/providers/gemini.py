"""Gemini provider — shells to the local `gemini` CLI (nano-banana setup).

Availability is detected at selection time: the `gemini` executable must be on
PATH (or FARMER_GEMINI_CLI must point at it), else ProviderUnavailable.

The nanobanana extension writes generated images to the working directory and
prints the path; we never trust printed paths alone — we run in a private
temp directory, scan stdout for path-like tokens AND diff the directory for
new image files, then PIL-verify whatever we found (the sprite-gen rule).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .base import Capabilities, GenerationError, Provider, ProviderUnavailable

_PATH_RE = re.compile(r"[\w./~-]+\.(?:png|jpg|jpeg|webp)", re.IGNORECASE)


def find_gemini_cli() -> str | None:
    override = os.environ.get("FARMER_GEMINI_CLI")
    if override:
        return override if Path(override).is_file() else None
    return shutil.which("gemini")


class GeminiProvider(Provider):
    name = "gemini"
    capabilities = Capabilities(refs=True, edit=True, transparent=False, max_refs=3,
                                sizes=())

    def __init__(self, cli: str | None = None, timeout_s: int = 300):
        self.cli = cli or find_gemini_cli()
        self.timeout_s = timeout_s
        if not self.cli:
            raise ProviderUnavailable(
                "gemini: `gemini` CLI not found on PATH (and FARMER_GEMINI_CLI unset). "
                "Install the Gemini CLI + nanobanana extension, or pick another provider.")

    def _command(self, prompt: str, refs: list[Path]) -> list[str]:
        # /edit takes an input image + instruction; /generate is text-to-image.
        # The nanobanana slash commands accept one primary image; extra refs are
        # appended as @file mentions which the CLI attaches as context.
        if refs:
            slash = f"/edit {refs[0]} '{prompt}'"
            for extra in refs[1:]:
                slash += f" @{extra}"
        else:
            slash = f"/generate '{prompt}'"
        return [self.cli, "--yolo", slash]

    def _call_once(self, prompt: str, out_path: Path, size: tuple[int, int],
                   refs: list[Path]) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        w, h = size
        full_prompt = f"{prompt} (output image size: exactly {w}x{h} pixels)"
        full_prompt = full_prompt.replace("'", "’")  # keep the slash-cmd quoting intact
        with tempfile.TemporaryDirectory(prefix="farmer-gemini-") as tmp:
            tmpdir = Path(tmp)
            before = set(tmpdir.iterdir())
            proc = subprocess.run(self._command(full_prompt, refs),
                                  capture_output=True, text=True,
                                  timeout=self.timeout_s, cwd=tmpdir)
            output = (proc.stdout or "") + "\n" + (proc.stderr or "")
            candidates: list[Path] = []
            # 1. any new image file in the working directory
            for p in set(tmpdir.iterdir()) - before:
                if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    candidates.append(p)
            # 2. path-like tokens in the output
            for token in _PATH_RE.findall(output):
                p = Path(token).expanduser()
                if not p.is_absolute():
                    p = tmpdir / p
                if p.is_file():
                    candidates.append(p)
            if proc.returncode != 0 and not candidates:
                raise GenerationError(
                    f"gemini exited {proc.returncode}; tail: {output.strip()[-800:]}")
            if not candidates:
                raise GenerationError(
                    f"gemini produced no image file; tail: {output.strip()[-800:]}")
            newest = max(candidates, key=lambda p: p.stat().st_mtime)
            self.verify_png(newest)
            from PIL import Image
            with Image.open(newest) as im:
                im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(
                    out_path, format="PNG")
        self.verify_png(out_path)
        return out_path

    def generate(self, prompt: str, out_path: Path, size: tuple[int, int],
                 refs: list[Path] | None = None) -> Path:
        refs = [Path(r) for r in (refs or [])][: self.capabilities.max_refs]
        for r in refs:
            if not r.is_file():
                raise GenerationError(f"gemini: reference image missing: {r}")
        try:
            return self._call_once(prompt, Path(out_path), size, refs)
        except GenerationError as exc:
            print(f"[gemini] first attempt failed ({exc}); retrying once...")
            time.sleep(5)
            return self._call_once(prompt, Path(out_path), size, refs)
