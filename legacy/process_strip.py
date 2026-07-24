#!/usr/bin/env python3
"""Slice + chroma-key + scale/translation-align a 3x2 micro-delta strip sheet.

Usage: process_strip.py <sheet.png> <name>
Outputs assets/world/anim/<name>_<i>.png and updates assets/world/anim/anim.json
"""
import json, os, sys
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets/world/anim")
os.makedirs(OUT, exist_ok=True)

def chroma(a):
    r, g, b = a[..., 0].astype(int), a[..., 1].astype(int), a[..., 2].astype(int)
    return (r > 140) & (b > 140) & (g < 130)

def largest(m):
    lab, n = ndimage.label(m)
    if n <= 1:
        return m
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    return lab == (np.argmax(sizes) + 1)

def cells(sheet):
    H, W = sheet.shape[:2]
    cw, ch = W // 3, H // 2
    out = []
    for row in range(2):
        for col in range(3):
            cell = sheet[row * ch:(row + 1) * ch, col * cw:(col + 1) * cw]
            m = largest(ndimage.binary_erosion(~chroma(cell), iterations=1))
            out.append(np.dstack([cell, np.where(m, 255, 0).astype(np.uint8)]))
    return out, cw, ch

def rescale(f, s):
    if abs(s - 1) < 1e-3:
        return f
    im = Image.fromarray(f)
    w, h = im.size
    im2 = im.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.paste(im2, ((w - im2.width) // 2, (h - im2.height) // 2), im2)
    return np.array(canvas)

def align(f, refmask, zone):
    best = (-1, 0, 0, 1.0)
    for s in [0.94, 0.97, 1.0, 1.03, 1.06]:
        g = rescale(f, s)
        gm = g[..., 3] > 100
        for dy in range(-40, 41, 4):
            for dx in range(-40, 41, 4):
                sh = np.roll(np.roll(gm, dy, 0), dx, 1)
                sc = (sh[zone] & refmask[zone]).sum()
                if sc > best[0]:
                    best = (sc, dx, dy, s)
    _, bdx, bdy, bs = best
    g = rescale(f, bs)
    gm = g[..., 3] > 100
    for dy in range(bdy - 3, bdy + 4):
        for dx in range(bdx - 3, bdx + 4):
            sh = np.roll(np.roll(gm, dy, 0), dx, 1)
            sc = (sh[zone] & refmask[zone]).sum()
            if sc > best[0]:
                best = (sc, dx, dy, bs)
    _, bdx, bdy, bs = best
    g = rescale(f, bs)
    return np.roll(np.roll(g, bdy, 0), bdx, 1), (bdx, bdy, bs)

def main(sheet_path, name):
    sheet = np.array(Image.open(sheet_path).convert("RGB"))
    frames, cw, ch = cells(sheet)
    ref = frames[0]
    refmask = ref[..., 3] > 100
    ys, xs = np.where(refmask)
    y0r, y1r = ys.min(), ys.max()
    # static zone = bottom 45% of the character (feet / seat stay put)
    zone = slice(int(y0r + (y1r - y0r) * 0.55), int(y1r) + 1)
    outs = []
    for i, f in enumerate(frames):
        if i == 0:
            outs.append(f); print(f"{name} f0 ref"); continue
        g, (dx, dy, s) = align(f, refmask, zone)
        outs.append(g)
        print(f"{name} f{i}: shift ({dx},{dy}) scale {s}")
    union = np.zeros((ch, cw), bool)
    for f in outs:
        union |= f[..., 3] > 40
    ys, xs = np.where(union)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    for i, f in enumerate(outs):
        Image.fromarray(f[y0:y1, x0:x1]).save(os.path.join(OUT, f"{name}_{i}.png"), optimize=True)
    mpath = os.path.join(OUT, "anim.json")
    man = json.load(open(mpath)) if os.path.exists(mpath) else {}
    man[name] = dict(frames=len(outs), w=int(x1 - x0), h=int(y1 - y0))
    json.dump(man, open(mpath, "w"), indent=1)
    print(f"{name}: {len(outs)} frames {x1-x0}x{y1-y0}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
