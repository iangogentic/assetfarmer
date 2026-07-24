"""QA artifacts: validation.json, contact sheet (+onion overlay), GIF preview."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .despill import residual_key_pixels

CHECKER = ((70, 70, 70), (95, 95, 95))
JITTER_LIMIT_PX = 3.0
RESIDUAL_LIMIT = 400  # strongly key-tinted visible pixels across all frames
FEET_BAND_FRACTION = 0.15


def anchor_jitter(frames: list[Image.Image]) -> list[float]:
    """Ground-anchor stability: centroid drift of the feet/base band.

    The band is fixed in canvas coordinates from frame 0's subject bbox, so a
    choreographed torso lean or a raised arm cannot pollute the measurement —
    only actual translation of the standing base registers (the artifact the
    eye reads as jitter/sliding).
    """
    a0 = np.asarray(frames[0].convert("RGBA"), dtype=np.uint8)[..., 3] > 16
    rows = np.nonzero(a0.any(axis=1))[0]
    if len(rows) == 0:
        return [0.0] * len(frames)
    y0, y1 = int(rows[0]), int(rows[-1]) + 1
    band = (max(y0, int(y1 - (y1 - y0) * FEET_BAND_FRACTION)), y1)
    ref = None
    out = []
    for f in frames:
        a = np.asarray(f.convert("RGBA"), dtype=np.uint8)[..., 3]
        m = a[band[0]:band[1]] > 16
        ys, xs = np.nonzero(m)
        if len(xs) == 0:
            out.append(float("inf"))
            continue
        c = (float(xs.mean()), float(ys.mean()))
        if ref is None:
            ref = c
        out.append(float(np.hypot(c[0] - ref[0], c[1] - ref[1])))
    return out


def _checkerboard(w: int, h: int, sq: int = 16) -> Image.Image:
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    yy, xx = np.mgrid[0:h, 0:w]
    m = ((yy // sq) + (xx // sq)) % 2 == 0
    arr[m] = CHECKER[0]
    arr[~m] = CHECKER[1]
    return Image.fromarray(arr)


def contact_sheet(frames: list[Image.Image], out_path: Path, label: str = "") -> Image.Image:
    """Frames side by side on checkerboard + a 50%-opacity onion overlay panel."""
    w, h = frames[0].size
    gap = 6
    n = len(frames)
    total_w = (n + 1) * (w + gap) + gap
    sheet = Image.new("RGB", (total_w, h + 2 * gap + 20), (25, 25, 28))
    d = ImageDraw.Draw(sheet)
    for i, f in enumerate(frames):
        x = gap + i * (w + gap)
        bg = _checkerboard(w, h)
        bg.paste(f, (0, 0), f)
        sheet.paste(bg, (x, gap + 20))
        d.text((x + 2, 4), f"f{i}", fill=(240, 220, 120))
    # onion overlay: every frame at 50% over frame 0
    onion = _checkerboard(w, h).convert("RGBA")
    onion.alpha_composite(frames[0])
    for f in frames[1:]:
        faded = f.copy()
        a = faded.getchannel("A").point(lambda v: v // 2)
        faded.putalpha(a)
        onion.alpha_composite(faded)
    x = gap + n * (w + gap)
    sheet.paste(onion.convert("RGB"), (x, gap + 20))
    d.text((x + 2, 4), "onion", fill=(120, 220, 240))
    if label:
        d.text((gap, h + gap + 22), label, fill=(200, 200, 200))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return sheet


def gif_preview(frames: list[Image.Image], out_path: Path, fps: float = 8.0,
                bg: tuple[int, int, int] = (34, 34, 38)) -> None:
    """Animated GIF at declared fps, composited on a dark background."""
    flat = []
    for f in frames:
        base = Image.new("RGB", f.size, bg)
        base.paste(f, (0, 0), f)
        flat.append(base)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    flat[0].save(out_path, save_all=True, append_images=flat[1:],
                 duration=max(20, round(1000 / fps)), loop=0)


def validate(frames: list[Image.Image], torso_jitter_px: list[float],
             declared: int, out_dir: Path, *, fps: float = 8.0,
             name: str = "run", note: str = "") -> dict:
    """Write validation.json + contact sheet + GIF; return the report dict."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    anchor = anchor_jitter(frames)
    per_frame = []
    residual_total = 0
    for i, f in enumerate(frames):
        arr = np.asarray(f.convert("RGBA"), dtype=np.uint8)
        ys, xs = np.nonzero(arr[..., 3] > 16)
        bbox = ([int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
                if len(xs) else None)
        res = residual_key_pixels(f)
        residual_total += res
        per_frame.append({
            "index": i, "alpha_bbox": bbox,
            "alpha_pixels": int((arr[..., 3] > 16).sum()),
            "anchor_jitter_px": round(anchor[i], 2),
            "torso_motion_px": round(torso_jitter_px[i], 2) if i < len(torso_jitter_px) else None,
            "residual_key_pixels": res,
        })
    max_jitter = max(anchor) if anchor else 0.0
    max_motion = max(torso_jitter_px) if torso_jitter_px else 0.0
    report = {
        "name": name,
        "frames_declared": declared,
        "frames_found": len(frames),
        "canvas": list(frames[0].size),
        "fps": fps,
        "per_frame": per_frame,
        "max_anchor_jitter_px": round(max_jitter, 2),
        "max_torso_motion_px": round(max_motion, 2),  # informational: includes choreographed motion
        "residual_key_pixels_total": residual_total,
        "checks": {
            "frame_count": len(frames) == declared,
            "jitter_under_limit": max_jitter <= JITTER_LIMIT_PX,
            "residual_key_under_limit": residual_total <= RESIDUAL_LIMIT,
        },
    }
    report["pass"] = all(report["checks"].values())
    if note:
        report["note"] = note
    (out_dir / "validation.json").write_text(json.dumps(report, indent=1))
    label = (f"{name} | jitter {max_jitter:.1f}px | residual {residual_total}px | "
             f"{'PASS' if report['pass'] else 'FAIL'}")
    if note:
        label += f" | {note}"
    contact_sheet(frames, out_dir / "contact-sheet.png", label=label)
    gif_preview(frames, out_dir / "preview.gif", fps=fps)
    return report


# --- P3: human/agent review page + curation ----------------------------------

_REVIEW_TEMPLATE = """<!doctype html>
<meta charset="utf-8">
<title>review — __NAME__</title>
<style>
  :root { color-scheme: dark; }
  body { background:#1b1b1f; color:#ddd; font:14px/1.45 system-ui, sans-serif;
         margin:24px; }
  h1 { font-size:18px; } h2 { font-size:15px; margin-top:28px; color:#aaa; }
  .frames { display:flex; flex-wrap:wrap; gap:14px; }
  .frame { background:
      repeating-conic-gradient(#464646 0% 25%, #5f5f5f 0% 50%) 0 0/24px 24px;
      border:2px solid #333; border-radius:6px; padding:6px; text-align:center; }
  .frame.rejected { outline:3px solid #c33; opacity:.45; }
  .frame img { display:block; max-width:220px; image-rendering:auto; }
  .frame label { display:flex; gap:6px; justify-content:center; padding-top:6px;
      color:#111; background:#ddd; border-radius:4px; margin-top:6px;
      cursor:pointer; user-select:none; }
  .wide img { max-width:100%; border:1px solid #333; border-radius:6px; }
  button { background:#2d6cdf; color:#fff; border:0; border-radius:6px;
      padding:10px 16px; font-size:14px; cursor:pointer; margin-top:14px; }
  button:active { transform:translateY(1px); }
  pre { background:#111; padding:12px; border-radius:6px; overflow-x:auto; }
  .ok { color:#6c6; }
</style>
<h1>__NAME__ — frame review</h1>
<p>Untick a frame to reject it, then copy <code>curation.json</code> and run:
<code>python3 -m farmer apply-curation &lt;run_dir&gt; curation.json</code></p>
<div class="frames" id="frames">__FRAME_CELLS__</div>
<h2>animation preview</h2>
<div class="wide"><img src="preview.gif" alt="gif preview"></div>
<h2>contact sheet</h2>
<div class="wide"><img src="contact-sheet.png" alt="contact sheet"></div>
<button id="copy">copy curation.json</button> <span id="status"></span>
<pre id="out"></pre>
<script>
  const cells = [...document.querySelectorAll('.frame')];
  function curation() {
    const keep = [], reject = [];
    cells.forEach((c, i) =>
      (c.querySelector('input').checked ? keep : reject).push(i));
    return JSON.stringify({name: "__NAME__", keep, reject}, null, 1);
  }
  function refresh() {
    cells.forEach(c => c.classList.toggle(
      'rejected', !c.querySelector('input').checked));
    document.getElementById('out').textContent = curation();
  }
  cells.forEach(c => c.querySelector('input').addEventListener('change', refresh));
  document.getElementById('copy').addEventListener('click', async () => {
    const text = curation();
    const status = document.getElementById('status');
    try { await navigator.clipboard.writeText(text);
          status.textContent = 'copied'; status.className = 'ok'; }
    catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; document.body.appendChild(ta); ta.select();
      document.execCommand('copy'); ta.remove();
      status.textContent = 'copied (fallback)'; status.className = 'ok';
    }
  });
  refresh();
</script>
"""


def write_review_page(run_dir: Path, manifest: dict) -> Path:
    """P3 review page: all frames with keep/reject checkboxes + contact sheet +
    GIF + a client-side 'copy curation.json' button. No server, no deps."""
    run_dir = Path(run_dir)
    cells = []
    for i, fr in enumerate(manifest.get("frames", [])):
        cells.append(
            f'<div class="frame"><img src="{fr["file"]}" alt="frame {i}">'
            f'<label><input type="checkbox" checked> keep f{i}</label></div>')
    html = (_REVIEW_TEMPLATE
            .replace("__NAME__", manifest.get("name", "run"))
            .replace("__FRAME_CELLS__", "\n".join(cells)))
    out = run_dir / "review.html"
    out.write_text(html)
    return out


def apply_curation(run_dir: Path, curation_path: Path) -> dict:
    """Drop rejected frames per curation.json ({"reject":[i,...]}) and repack."""
    from PIL import Image as _Image
    from .pack import pack
    run_dir = Path(run_dir)
    man_path = run_dir / "manifest.json"
    if not man_path.is_file():
        raise FileNotFoundError(f"no manifest.json in {run_dir}")
    manifest = json.loads(man_path.read_text())
    curation = json.loads(Path(curation_path).read_text())
    reject = set(int(i) for i in curation.get("reject", []))
    if not reject:
        return {"name": manifest["name"], "kept": len(manifest["frames"]),
                "rejected": 0, "note": "nothing rejected — no changes made"}
    n = len(manifest["frames"])
    bad = [i for i in reject if not 0 <= i < n]
    if bad:
        raise ValueError(f"curation rejects out-of-range frames {bad} (run has {n})")
    keep_frames = [
        _Image.open(run_dir / fr["file"]).convert("RGBA")
        for i, fr in enumerate(manifest["frames"]) if i not in reject]
    if not keep_frames:
        raise ValueError("curation rejects every frame — refusing to produce an "
                         "empty animation")
    # clear stale frame files, then repack under the same name
    for fr in manifest["frames"]:
        p = run_dir / fr["file"]
        if p.is_file():
            p.unlink()
    fps = manifest.get("fps", 8.0)
    new_manifest = pack(keep_frames, run_dir, name=manifest["name"],
                        fps=fps, loop=manifest.get("loop", True))
    # re-validate the curated set so validation.json / contact-sheet / preview
    # never describe the pre-curation frames (torso motion is carried over from
    # the original report — it is informational and not recomputable post-hoc)
    torso = [0.0] * len(keep_frames)
    val_path = run_dir / "validation.json"
    if val_path.is_file():
        try:
            old = json.loads(val_path.read_text())
            per = old.get("per_frame", [])
            if len(per) == n:
                torso = [float(per[i].get("torso_motion_px") or 0.0)
                         for i in range(n) if i not in reject]
        except (json.JSONDecodeError, ValueError, TypeError):
            pass
    report = validate(keep_frames, torso, len(keep_frames), run_dir, fps=fps,
                      name=manifest["name"],
                      note=f"curated: kept {len(keep_frames)}/{n}")
    write_review_page(run_dir, new_manifest)
    result = {"name": manifest["name"], "kept": len(keep_frames),
              "rejected": sorted(reject), "frames_before": n,
              "revalidated_pass": report["pass"]}
    (run_dir / "curation-applied.json").write_text(json.dumps(result, indent=1))
    return result
