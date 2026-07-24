"""OpenAI Images API provider (gpt-image edit endpoint, identity-by-reference).

Activates only when OPENAI_API_KEY is set — else ProviderUnavailable at
selection time, never mid-pipeline. Pure stdlib HTTP (urllib + hand-rolled
multipart) so the package keeps its pillow+numpy-only dependency rule.

With reference images the /images/edits endpoint is used (the first ref is the
edited image, additional refs ride along as extra image[] parts — gpt-image
accepts multiple). Without refs, /images/generations. NOTE (spec §4.7): the
edit endpoint regenerates the whole canvas; pixel stability is enforced by the
pipeline's composite-back, never by trusting this provider.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .base import Capabilities, GenerationError, Provider, ProviderUnavailable

API_BASE = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
MODEL = os.environ.get("FARMER_OPENAI_IMAGE_MODEL", "gpt-image-1")
SIZES = ((1024, 1024), (1536, 1024), (1024, 1536))


def _closest_size(size: tuple[int, int]) -> str:
    w, h = size
    ratio = w / h
    best = min(SIZES, key=lambda s: abs((s[0] / s[1]) - ratio))
    return f"{best[0]}x{best[1]}"


def _multipart(fields: list[tuple[str, str]], files: list[tuple[str, Path]]) -> tuple[bytes, str]:
    boundary = f"farmer-{uuid.uuid4().hex}"
    out = bytearray()
    for name, value in fields:
        out += (f"--{boundary}\r\nContent-Disposition: form-data; "
                f"name=\"{name}\"\r\n\r\n{value}\r\n").encode()
    for name, path in files:
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; "
                f"filename=\"{path.name}\"\r\nContent-Type: image/png\r\n\r\n").encode()
        out += path.read_bytes()
        out += b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


class OpenAIProvider(Provider):
    name = "openai"
    capabilities = Capabilities(refs=True, edit=True, transparent=True, max_refs=4,
                                sizes=tuple(f"{w}x{h}" for w, h in SIZES))

    def __init__(self, api_key: str | None = None, timeout_s: int = 300):
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self.timeout_s = timeout_s
        if not self.api_key:
            raise ProviderUnavailable(
                "openai: OPENAI_API_KEY is not set — export it or pick another provider.")

    def _request(self, url: str, data: bytes, content_type: str) -> dict:
        req = urllib.request.Request(
            url, data=data,
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": content_type})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")[:800]
            raise GenerationError(f"openai: HTTP {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:
            raise GenerationError(f"openai: request failed: {exc}") from exc

    def _call_once(self, prompt: str, out_path: Path, size: tuple[int, int],
                   refs: list[Path]) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        size_s = _closest_size(size)
        if refs:
            body, ctype = _multipart(
                fields=[("model", MODEL), ("prompt", prompt), ("size", size_s),
                        ("n", "1"), ("input_fidelity", "high")],
                files=[("image[]", r) for r in refs])
            payload = self._request(f"{API_BASE}/images/edits", body, ctype)
        else:
            body = json.dumps({"model": MODEL, "prompt": prompt,
                               "size": size_s, "n": 1}).encode()
            payload = self._request(f"{API_BASE}/images/generations", body,
                                    "application/json")
        data = payload.get("data") or []
        if not data or "b64_json" not in data[0]:
            raise GenerationError(f"openai: unexpected response shape: "
                                  f"{json.dumps(payload)[:400]}")
        out_path.write_bytes(base64.b64decode(data[0]["b64_json"]))
        self.verify_png(out_path)
        return out_path

    def generate(self, prompt: str, out_path: Path, size: tuple[int, int],
                 refs: list[Path] | None = None) -> Path:
        refs = [Path(r) for r in (refs or [])][: self.capabilities.max_refs]
        for r in refs:
            if not r.is_file():
                raise GenerationError(f"openai: reference image missing: {r}")
        try:
            return self._call_once(prompt, Path(out_path), size, refs)
        except GenerationError as exc:
            print(f"[openai] first attempt failed ({exc}); retrying once...")
            time.sleep(5)
            return self._call_once(prompt, Path(out_path), size, refs)
