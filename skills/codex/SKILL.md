---
name: assetfarmer
description: "Drive the assetfarmer CLI to produce animated sprite strips, live-object loops, transparent cutouts, and parallax environment planes. The agent writes choreography and judges outputs; the CLI does deterministic pixel work (despill, slice, align, QA, pack)."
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

Hard rule: walk/run/locomotion never as grid sheets — emit an i2v brief with
`python3 -m farmer brief` and hand it to Dreamina/Seedance.

All actions of one character share a canvas lock (canvas.json in the character
out dir) so scale stays constant across animations. Use one anchor for all.
