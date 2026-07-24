#!/usr/bin/env python3
"""Remove chroma-key color spill from antialiased sprite silhouettes."""

from pathlib import Path
import sys

from PIL import Image


def magenta_score(pixel):
    red, green, blue, alpha = pixel
    return min(red, blue) - green if alpha else -255


def despill(source: Path, destination: Path):
    image = Image.open(source).convert("RGBA")
    pixels = image.load()
    width, height = image.size
    original = image.copy()
    source_pixels = original.load()
    changed = 0
    for y in range(height):
        for x in range(width):
            red, green, blue, alpha = source_pixels[x, y]
            if alpha == 0 or magenta_score((red, green, blue, alpha)) < 24 or (red + blue) < 130:
                continue
            replacement = None
            best_distance = 99
            for radius in (1, 2, 3):
                for ny in range(max(0, y - radius), min(height, y + radius + 1)):
                    for nx in range(max(0, x - radius), min(width, x + radius + 1)):
                        candidate = source_pixels[nx, ny]
                        distance = abs(nx - x) + abs(ny - y)
                        if candidate[3] > 180 and magenta_score(candidate) < 18 and distance < best_distance:
                            replacement = candidate
                            best_distance = distance
                if replacement:
                    break
            if replacement:
                pixels[x, y] = (replacement[0], replacement[1], replacement[2], alpha)
            else:
                neutral = max(green, min(red, blue))
                pixels[x, y] = (min(red, neutral + 18), green, min(blue, neutral + 18), alpha)
            changed += 1
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination)
    print(f"{source} -> {destination}: {changed} spill pixels corrected")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: despill_magenta.py INPUT OUTPUT")
    despill(Path(sys.argv[1]), Path(sys.argv[2]))
