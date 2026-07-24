"""Despill engine on synthetic magenta sheets (generated in-code, no AI):
background removal, edge unmix, halo retry, and the emissive edge-case guard.
"""

from _helpers import REPO, magenta_sheet  # noqa: F401

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from farmer.despill import (remove_chroma_background,
                            remove_chroma_background_adaptive,
                            residual_key_pixels, subject_magenta_fraction)

# --- 1. basic synthetic sheet: 2 blobs on magenta, AA edges -------------------
sheet = magenta_sheet(512, 256, [
    ((40, 40, 200, 200), (80, 130, 200)),
    ((280, 60, 460, 220), (60, 160, 90)),
])
out = remove_chroma_background(sheet)
arr = np.asarray(out)
# background fully removed
assert arr[5, 5, 3] == 0, "background corner should be transparent"
assert arr[128, 250, 3] == 0, "gap between blobs should be transparent"
# blob interiors intact at full alpha and original color
assert arr[120, 120, 3] == 255
assert abs(int(arr[120, 120, 0]) - 80) <= 2
assert arr[140, 370, 3] == 255
# no residual key tint anywhere visible
assert residual_key_pixels(out) == 0, f"residual: {residual_key_pixels(out)}"
# edge pixels got partial alpha (soft unmix), not a binary staircase
edge_band = arr[115:125, 195:205, 3]
partial = ((edge_band > 0) & (edge_band < 255)).sum()
assert partial > 0, "expected antialiased partial-alpha edge pixels"

# --- 2. emissive halo: glow painted over the background -----------------------
# a warm glow feathering out over magenta: near the subject it is warm (kept),
# far out it is magenta (hard-keyed), and in between lives a WIDE ring of
# warm/key blends beyond the normal unmix reach — the classic pink halo
halo = magenta_sheet(256, 256, [((78, 78, 178, 178), (200, 170, 90))])
h = np.asarray(halo).astype(np.float64)
yy, xx = np.mgrid[0:256, 0:256]
r = np.hypot(yy - 128, xx - 128)
glow_w = np.clip((110 - r) / 64, 0, 1) * np.clip((r - 40) / 6, 0, 1)  # ring only
warm = np.array([255, 230, 160], dtype=np.float64)
h = h * (1 - glow_w[..., None]) + warm[None, None, :] * glow_w[..., None]
halo_img = Image.fromarray(np.clip(h, 0, 255).astype(np.uint8))
out2, info2 = remove_chroma_background_adaptive(halo_img)
assert info2["mode"] == "halo-retry", f"expected halo retry, got {info2}"
assert info2["residual"] < info2["default_residual"]

# --- 3. edge-case guard: subject genuinely wears magenta-adjacent color -------
# same painted halo, but the subject also has a large dusty-pink area that the
# default pass keeps (weak tint, magenta hue). Deep unmix would eat it, so the
# retry must be skipped and reported.
pink = magenta_sheet(256, 256, [((58, 58, 198, 198), (185, 140, 170))])
p = np.asarray(pink).astype(np.float64)
p = p * (1 - glow_w[..., None]) + warm[None, None, :] * glow_w[..., None]
pink_img = Image.fromarray(np.clip(p, 0, 255).astype(np.uint8))
base = remove_chroma_background(pink_img)
frac = subject_magenta_fraction(base)
assert frac > 0.02, f"synthetic pink subject should read magenta-adjacent, got {frac}"
out3, info3 = remove_chroma_background_adaptive(pink_img)
assert info3.get("halo_retry") == "skipped", f"expected skipped retry, got {info3}"
assert info3["mode"] == "default"

# and the non-pink halo subject reads as lacking magenta content
base2 = remove_chroma_background(halo_img)
assert subject_magenta_fraction(base2) <= 0.02

print("test_despill OK")
