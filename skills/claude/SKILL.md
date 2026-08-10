---
name: assetfarmer
description: "Generate game/web-ready animated sprites, live-object loops, single cutouts, parallax environment planes, and verified layered UI compositions with the assetfarmer CLI. The agent does the creative work and visual judgment; the CLI does deterministic pixel work and exports runtime-shared UI geometry."
---

# assetfarmer

Run from the assetfarmer repo root. Set the generation dispatcher once per session:

```bash
export FARMER_CODEX_IMAGE_SCRIPT=<path to codex-image.mjs>
```

Every generation costs 2-6 minutes of wall time and real quota. Plan grids so a
character action = ONE generation. Inspect outputs visually after every stage —
`Read` the contact sheet and preview GIF; never claim success without looking.

## The five production workflows

**1. Anchor first.** A character needs one accepted master frame (the anchor)
before any animation. Generate + despill in one step:

```bash
python3 -m farmer cutout --name hero --out out/hero/anchor \
  --subject "<full identity description: body, hair, outfit, colors>" \
  --pose "standing idle facing the viewer, arms at sides" \
  --style "<art style text>" --style-ref <style-image.png>
```

Look at the result. Clean alpha? Identity right? If not, regenerate with a
sharper subject description. Only an ACCEPTED anchor goes into step 2.

**2. Character actions** (idle, gesture, attack — NOT walk/run):

```bash
python3 -m farmer character --name hero --action "idle breathing" --frames 6 \
  --anchor out/hero/anchor/hero.png --out out/hero \
  --subject "<same identity description>" --style "<same style>" \
  --style-ref <style-image.png> --fps 8
```

- Frame counts: 4 (2x2 grid), 6 (2x3), 9 (3x3). Never ask for 1xN.
- Built-in choreography: "idle breathing", "gesture presenting", "stamp letter",
  "wave". For anything else YOU write the choreography: a JSON list of N
  strings, one explicit limb/pose description per frame, and pass `--script poses.json`.
  Describe deltas from the anchor pose, keep motion small, and make the last
  frame return toward frame 1 so the loop closes.
- The run dir gets: raw-sheet.png, sheet-transparent.png, contact-sheet.png,
  preview.gif, validation.json, frames/, manifest.json. READ the contact sheet
  and GIF. Check validation.json: `pass`, `max_torso_jitter_px` (< 3), residual
  key pixels.
- If frames fused (SliceError) → regenerate; the sheet broke containment.
  `--slice-mode grid` is an explicit fallback when components merge but the
  grid itself is clean.
- All actions of one character share one canvas (canvas.json lock) so scale is
  constant. Use the same anchor + ratios for every action.

**3. Objects** (ambient life as sprites, 2-4 frames):

```bash
python3 -m farmer object --name lamp --preset flicker --out out/props \
  --anchor out/props/lamp-anchor/lamp.png \
  --subject "<object description>" --style "<style>" --fps 6
```

Presets: flicker (3f), pulse (4f), sway (4f), steam (4f).

**4. Environments** — cut a plate into parallax planes:

```bash
python3 -m farmer environment --plate scene.png --regions regions.json --out out/scene
```

regions.json: `[{"name":"racks","bbox":[x,y,w,h],"z":3,"parallax":0.7}, ...]`
(z: higher = nearer). YOU pick the regions by looking at the plate: occluders
and hero objects get their own plane; z-order must match scene depth. Outputs
planes/, base-plate.png (inpainted), planes.json, composite-check.png +
composite-diff.png — read the diff and the base plate to verify no visible holes.

**5. Layered UI** — assemble text-free generated hardware around live content:

```bash
cp templates/ui-composition.json ui/my-surface.json
python3 -m farmer ui-compose --manifest ui/my-surface.json \
  --out out/my-surface --all-states
```

The schema-2 manifest is the single geometry source for Asset Farmer and the
product runtime. It owns the canvas, typed raster/absolute/flex/scroll/
repeater/text/control parentage, sizing, overflow, bindings, live enabled and
selected predicates, breakpoints,
layers/z, safe zones, >=44px hit bounds, focus expansion, neighbors, and every
declared state. Inspect `all-states-contact-sheet.png`, each verification sheet,
the occlusion heatmap, and validation JSON. The runtime consumes the emitted
nested tree plus flat `components` index and verifies the source-manifest,
bundle, state, and asset SHAs. Failed all-state compiles preserve the published
directory; successful replacement keeps it as `<out>.last-good`. Never
hand-copy geometry or typography constants into application code.

## Locomotion routing rule (hard)

Walk/run/climb/fly cycles DO NOT work as grid sheets. Route them to
image-to-video instead:

```bash
python3 -m farmer brief --start-frame out/hero/anchor/hero.png \
  --action "walking left to right" --out out/hero/walk-brief --style "<style>"
```

This emits a Dreamina/Seedance-ready prompt + start frame. The CLI enforces
this: locomotion action words are rejected by `character`.

## Judgment loop

After every run: Read contact-sheet.png (frame separation, eaten edges,
identity drift) and preview.gif (does the motion read?). A failed check means
regenerate with a better prompt/choreography — never ship a failed validation.

For layered UI, visual approval also requires a product-runtime capture and a
perceptual comparison against Asset Farmer's approved assembled state. Pillow
preview alone cannot prove Skia/browser font, blend, focus, or hit geometry.
