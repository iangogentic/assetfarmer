"""Codex provider — wraps the codex-image dispatch script (native Codex imagegen).

The dispatch script prints ``SAVED: <path>`` lines. We never trust the model's
own idea of where it saved anything (sprite-gen's hard-won rule): we parse the
SAVED line, verify the file is a real PNG via PIL, and copy it to the requested
out_path if it landed elsewhere. One retry on any failure.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .base import Capabilities, GenerationError, Provider, ProviderUnavailable

DEFAULT_SCRIPT = os.environ.get(
    "FARMER_CODEX_IMAGE_SCRIPT",
    str(Path.home() / ".claude" / "plugins" / "codex-image" / "scripts" / "codex-image.mjs"),
)

_SAVED_RE = re.compile(r"^SAVED:\s*(.+)$", re.MULTILINE)


class CodexProvider(Provider):
    name = "codex"
    capabilities = Capabilities(refs=True, edit=False, transparent=False, max_refs=5,
                                sizes=("1024x1024", "1536x1024", "1024x1536"))

    def __init__(self, script: str | None = None, timeout_s: int = 560):
        self.script = script or DEFAULT_SCRIPT
        self.timeout_s = timeout_s
        if not Path(self.script).is_file():
            raise ProviderUnavailable(
                f"codex: dispatch script not found at {self.script} — set "
                f"FARMER_CODEX_IMAGE_SCRIPT or pick another provider.")

    def _call_once(self, prompt: str, out_path: Path, size: tuple[int, int],
                   refs: list[Path]) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        w, h = size
        full_prompt = (
            f"{prompt}\n\n"
            f"Output image size: exactly {w}x{h} pixels.\n"
            f"Save the output image to this exact path: {out_path}"
        )
        cmd = ["node", self.script, "generate"]
        for ref in refs[: self.capabilities.max_refs]:
            if not Path(ref).is_file():
                raise GenerationError(f"codex: reference image missing: {ref}")
            cmd += ["--ref", str(ref)]
        cmd.append(full_prompt)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout_s)
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        saved = _SAVED_RE.findall(output)
        if proc.returncode != 0 and not saved:
            raise GenerationError(
                f"codex-image exited {proc.returncode}; tail: {output.strip()[-800:]}")
        if not saved:
            raise GenerationError(
                f"codex-image printed no SAVED line; tail: {output.strip()[-800:]}")
        actual = Path(saved[-1].strip())
        self.verify_png(actual)
        if actual.resolve() != out_path.resolve():
            shutil.copyfile(actual, out_path)
        self.verify_png(out_path)
        return out_path

    def generate(self, prompt: str, out_path: Path, size: tuple[int, int],
                 refs: list[Path] | None = None) -> Path:
        refs = [Path(r) for r in (refs or [])]
        try:
            return self._call_once(prompt, Path(out_path), size, refs)
        except GenerationError as exc:
            print(f"[codex] first attempt failed ({exc}); retrying once...")
            time.sleep(5)
            return self._call_once(prompt, Path(out_path), size, refs)
