#!/usr/bin/env python3
"""V2 strip processor: FFT cross-correlation alignment + fine scale search.

Aligns every frame to frame 0 by maximizing masked-grayscale correlation,
searching scale 0.95..1.05 step 0.01. Crops the sequence to frame-0's cat
bbox (+pad) so the output box hugs the visible character consistently.
"""
import json, os, sys
import numpy as np
from PIL import Image
from scipy import ndimage
from numpy.fft import fft2, ifft2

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
    if abs(s - 1) < 5e-3:
        return f
    im = Image.fromarray(f)
    w, h = im.size
    im2 = im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.paste(im2, ((w - im2.width) // 2, (h - im2.height) // 2), im2)
    return np.array(canvas)

def gray_masked(f):
    g = f[..., :3].mean(axis=2)
    a = f[..., 3] / 255.0
    g = (g - g[a > 0.4].mean() if (a > 0.4).any() else g) * a
    return g

def xcorr_shift(ref_g, g):
    """peak of cross-correlation → (dx, dy), limited to ±60 px"""
    F = fft2(ref_g) * np.conj(fft2(g))
    c = np.real(ifft2(F / (np.abs(F) + 1e-8)))
    c = np.fft.fftshift(c)
    H, W = c.shape
    cy, cx = H // 2, W // 2
    win = c[cy - 60:cy + 61, cx - 60:cx + 61]
    iy, ix = np.unravel_index(np.argmax(win), win.shape)
    return ix - 60, iy - 60, win.max()

def main(sheet_path, name):
    sheet = np.array(Image.open(sheet_path).convert("RGB"))
    frames, cw, ch = cells(sheet)
    ref = frames[0]
    ref_g = gray_masked(ref)
    outs = [ref]
    for i, f in enumerate(frames[1:], 1):
        best = (-1e9, 0, 0, 1.0)
        for s in np.arange(0.95, 1.051, 0.01):
            g = rescale(f, float(s))
            dx, dy, score = xcorr_shift(ref_g, gray_masked(g))
            if score > best[0]:
                best = (score, dx, dy, float(s))
        _, dx, dy, s = best
        g = rescale(f, s)
        g = np.roll(np.roll(g, dy, 0), dx, 1)
        outs.append(g)
        print(f"{name} f{i}: shift ({dx},{dy}) scale {s:.2f}")
    # crop to frame-0 cat bbox (+pad) — box hugs the visible character
    m0 = ref[..., 3] > 100
    ys, xs = np.where(m0)
    pad = 8
    x0 = max(0, xs.min() - pad); x1 = min(cw, xs.max() + 1 + pad)
    y0 = max(0, ys.min() - pad); y1 = min(ch, ys.max() + 1 + pad)
    for i, f in enumerate(outs):
        Image.fromarray(f[y0:y1, x0:x1]).save(os.path.join(OUT, f"{name}_{i}.png"), optimize=True)
    mpath = os.path.join(OUT, "anim.json")
    man = json.load(open(mpath)) if os.path.exists(mpath) else {}
    man[name] = dict(frames=len(outs), w=int(x1 - x0), h=int(y1 - y0))
    json.dump(man, open(mpath, "w"), indent=1)
    print(f"{name}: {len(outs)} frames {x1-x0}x{y1-y0}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
