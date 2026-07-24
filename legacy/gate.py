#!/usr/bin/env python3
"""Hard gate: compose mockup vs build screenshot side-by-side for judgment."""
import sys
from PIL import Image

shot = Image.open(sys.argv[1]).convert("RGB")
ref = Image.open("../mockups/world-hero.png").convert("RGB")
h = 640
ref2 = ref.resize((int(ref.width * h / ref.height), h))
shot2 = shot.resize((int(shot.width * h / shot.height), h))
out = Image.new("RGB", (ref2.width + shot2.width + 12, h + 30), (20, 16, 10))
out.paste(ref2, (0, 30))
out.paste(shot2, (ref2.width + 12, 30))
from PIL import ImageDraw
d = ImageDraw.Draw(out)
d.text((10, 8), "REFERENCE (world-hero)", fill=(245, 195, 60))
d.text((ref2.width + 22, 8), "BUILD", fill=(245, 195, 60))
out.save(sys.argv[2])
print("gate image:", sys.argv[2])
