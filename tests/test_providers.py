"""Provider selection: ProviderUnavailable at SELECTION time (never
mid-pipeline), auto fallback chain, unknown-name error, gemini mock CLI."""

from _helpers import REPO  # noqa: F401

import os
import stat
import tempfile
from pathlib import Path

from PIL import Image

# force a hermetic environment BEFORE importing the providers
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("FAL_KEY", None)
os.environ["FARMER_GEMINI_CLI"] = "/nonexistent/gemini-cli"

from farmer.providers import (AUTO_CHAIN, GenerationError, ProviderUnavailable,
                              get_provider)
from farmer.providers.codex import CodexProvider
from farmer.providers.fal import FalProvider
from farmer.providers.gemini import GeminiProvider
from farmer.providers.openai_api import OpenAIProvider

assert AUTO_CHAIN == ("codex", "gemini", "openai", "fal")

# key-gated providers refuse construction without their env var
for cls, label in ((OpenAIProvider, "OPENAI_API_KEY"), (FalProvider, "FAL_KEY")):
    try:
        cls()
        raise AssertionError(f"{cls.__name__} should be unavailable without {label}")
    except ProviderUnavailable as exc:
        assert label in str(exc), str(exc)

# ...and become available the moment the key exists (no network call happens)
assert OpenAIProvider(api_key="sk-test").name == "openai"
assert FalProvider(api_key="fal-test").name == "fal"

# gemini unavailable when the CLI is missing
try:
    GeminiProvider()
    raise AssertionError("gemini should be unavailable without the CLI")
except ProviderUnavailable as exc:
    assert "gemini" in str(exc)

# codex unavailable when the dispatch script path is bogus
try:
    CodexProvider(script="/nonexistent/codex-image.mjs")
    raise AssertionError("codex should be unavailable without its script")
except ProviderUnavailable:
    pass

# unknown provider name is a clear error
try:
    get_provider("midjourney")
    raise AssertionError("unknown provider should have raised")
except GenerationError as exc:
    assert "midjourney" in str(exc) and "available" in str(exc)

# auto chain: when nothing is available, the error lists why each was skipped
prev = os.environ.pop("FARMER_CODEX_IMAGE_SCRIPT", None)
import farmer.providers.codex as codex_mod
old_default = codex_mod.DEFAULT_SCRIPT
codex_mod.DEFAULT_SCRIPT = "/nonexistent/codex-image.mjs"
try:
    get_provider("auto")
    raise AssertionError("auto with nothing available should have raised")
except ProviderUnavailable as exc:
    msg = str(exc)
    for frag in ("codex", "gemini", "OPENAI_API_KEY", "FAL_KEY"):
        assert frag in msg, f"auto error should mention {frag}: {msg}"
finally:
    codex_mod.DEFAULT_SCRIPT = old_default
    if prev:
        os.environ["FARMER_CODEX_IMAGE_SCRIPT"] = prev

# auto falls through to the first available provider (fal via key here)
os.environ["FAL_KEY"] = "fal-test"
codex_mod.DEFAULT_SCRIPT = "/nonexistent/codex-image.mjs"
try:
    p = get_provider("auto")
    assert p.name == "fal", f"expected fal from auto chain, got {p.name}"
finally:
    codex_mod.DEFAULT_SCRIPT = old_default
    os.environ.pop("FAL_KEY", None)

# --- gemini live path via a mock CLI -----------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    tmpd = Path(tmp)
    fixture = tmpd / "fixture.png"
    Image.new("RGB", (32, 32), (10, 200, 90)).save(fixture)
    mock = tmpd / "gemini"
    mock.write_text(f"""#!/bin/sh
# mock nanobanana: writes an image into the working directory, prints its path
cp "{fixture}" ./generated_image.png
echo "Saved image to generated_image.png"
""")
    mock.chmod(mock.stat().st_mode | stat.S_IEXEC)
    os.environ["FARMER_GEMINI_CLI"] = str(mock)
    g = GeminiProvider()
    out = g.generate("a test image", tmpd / "out.png", (32, 32))
    assert out.is_file()
    with Image.open(out) as im:
        assert im.size == (32, 32)
        assert im.getpixel((5, 5))[:3] == (10, 200, 90)

print("test_providers OK")
