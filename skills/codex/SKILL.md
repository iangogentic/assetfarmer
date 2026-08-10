---
name: assetfarmer
description: "Drive the assetfarmer CLI to produce animated sprite strips, live-object loops, transparent cutouts, parallax environment planes, and verified layered UI compositions. The agent writes choreography and judges outputs; the CLI does deterministic pixel work and runtime-shared UI assembly."
---

# assetfarmer (Codex)

Same CLI as the Claude skill; generation goes through codex-image dispatch
(`FARMER_CODEX_IMAGE_SCRIPT` env var must point at codex-image.mjs).

Workflow per character:

1. `python3 -m farmer cutout` — generate the anchor (master frame) on solid
   #FF00FF, auto-despilled to RGBA. View the PNG; accept or regenerate.
2. `python3 -m farmer character --action <name> --frames 4|6|9 --anchor <png>`
   — one generation per action. Grids only (2x2/2x3/3x3), never 1xN. Built-in
   choreography: "idle breathing", "gesture presenting", "stamp letter",
   "wave"; otherwise write a JSON list of per-frame pose strings and pass
   `--script`. Small deltas, loop-closing last frame.
3. View contact-sheet.png + preview.gif in the run dir; check validation.json
   (`pass: true`, jitter < 3px, residual key ~0). Regenerate on failure.
4. Objects: `python3 -m farmer object --preset flicker|pulse|sway|steam`.
5. Environments: `python3 -m farmer environment --plate <png> --regions
   <json>` where you choose named bboxes + z-order by looking at the plate.
   Verify base-plate.png (no visible holes) and composite-diff.png (near-black).
6. Layered UI: start from `templates/ui-composition.json`, keep all variable
   copy/data out of PNGs, then run `python3 -m farmer ui-compose --manifest
   <composition.json> --out <verification-dir> --all-states`. The authoring
   schema-2 manifest owns canvas, typed raster/absolute/flex/scroll/repeater/
   text/control parentage, sizing, overflow, bindings, live enabled/selected
   predicates, breakpoints, layers, z,
   safe zones, >=44px hit bounds, focus bounds, navigation, and every state.
   Preview and the product runtime must consume the emitted resolved layouts;
   never copy coordinates into runtime code. Check the all-state contact sheet,
   validation JSON, occlusion heatmap, manifest SHA, per-state/asset hashes,
   and bundle SHA. Treat a compile failure as a rejected bundle; the output
   directory and its `.last-good` predecessor are publication boundaries.

Hard rule: walk/run/locomotion never as grid sheets — emit an i2v brief with
`python3 -m farmer brief` and hand it to Dreamina/Seedance.

All actions of one character share a canvas lock (canvas.json in the character
out dir) so scale stays constant across animations. Use one anchor for all.

For UI, a generated whole-panel screenshot is reference art only. Production
uses separable text-free rasters plus live text and semantic controls declared
in one composition manifest. Unknown states, undeclared overlaps, unbounded
repeaters, auto-height absolute-only containers, anisotropic stretching, stale
manifests, and missing/changed assets are hard failures.
