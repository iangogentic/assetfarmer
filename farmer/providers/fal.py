"""fal.ai provider (nano-banana via fal's synchronous REST endpoints).

Activates only when FAL_KEY is set — else ProviderUnavailable at selection
time, never mid-pipeline. Pure stdlib HTTP. Reference images are shipped as
data: URIs (fal accepts them in image_urls), so no upload step is needed.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from .base import Capabilities, GenerationError, Provider, ProviderUnavailable

TXT2IMG_MODEL = os.environ.get("FARMER_FAL_MODEL", "fal-ai/nano-banana")
EDIT_MODEL = os.environ.get("FARMER_FAL_EDIT_MODEL", "fal-ai/nano-banana/edit")
SYNC_BASE = "https://fal.run"


def _data_uri(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


class FalProvider(Provider):
    name = "fal"
    capabilities = Capabilities(refs=True, edit=True, transparent=False, max_refs=4,
                                sizes=())

    def __init__(self, api_key: str | None = None, timeout_s: int = 300):
        self.api_key = api_key or os.environ.get("FAL_KEY")
        self.timeout_s = timeout_s
        if not self.api_key:
            raise ProviderUnavailable(
                "fal: FAL_KEY is not set — export it or pick another provider.")

    def _request(self, model: str, payload: dict) -> dict:
        req = urllib.request.Request(
            f"{SYNC_BASE}/{model}", data=json.dumps(payload).encode(),
            headers={"Authorization": f"Key {self.api_key}",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")[:800]
            raise GenerationError(f"fal: HTTP {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:
            raise GenerationError(f"fal: request failed: {exc}") from exc

    def _fetch_image(self, entry: dict, out_path: Path) -> None:
        url = entry.get("url", "")
        if url.startswith("data:"):
            b64 = url.split(",", 1)[1]
            out_path.write_bytes(base64.b64decode(b64))
            return
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            out_path.write_bytes(resp.read())

    def _call_once(self, prompt: str, out_path: Path, size: tuple[int, int],
                   refs: list[Path]) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        w, h = size
        if refs:
            payload = {"prompt": prompt,
                       "image_urls": [_data_uri(r) for r in refs],
                       "num_images": 1, "output_format": "png"}
            result = self._request(EDIT_MODEL, payload)
        else:
            payload = {"prompt": prompt, "num_images": 1, "output_format": "png",
                       "image_size": {"width": w, "height": h}}
            result = self._request(TXT2IMG_MODEL, payload)
        images = result.get("images") or []
        if not images:
            raise GenerationError(f"fal: no images in response: "
                                  f"{json.dumps(result)[:400]}")
        self._fetch_image(images[0], out_path)
        self.verify_png(out_path)
        return out_path

    def generate(self, prompt: str, out_path: Path, size: tuple[int, int],
                 refs: list[Path] | None = None) -> Path:
        refs = [Path(r) for r in (refs or [])][: self.capabilities.max_refs]
        for r in refs:
            if not r.is_file():
                raise GenerationError(f"fal: reference image missing: {r}")
        try:
            return self._call_once(prompt, Path(out_path), size, refs)
        except GenerationError as exc:
            print(f"[fal] first attempt failed ({exc}); retrying once...")
            time.sleep(5)
            return self._call_once(prompt, Path(out_path), size, refs)
