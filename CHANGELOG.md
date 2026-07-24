# Changelog

## P4.1 — verification fixes (2026-07)

- `pyproject.toml` with a `farmer` console script (`pip install -e .` installs
  pillow+numpy and the command); `python3 -m farmer` still works dep-only.
- `farmer apply-curation` now **re-validates** the curated set: fresh
  validation.json / contact sheet / preview for the kept frames (torso motion
  carried over, informational), `revalidated_pass` in the result. Previously
  the pre-curation validation.json survived the repack, stale.
- `review.html` instruction uses the always-runnable `python3 -m farmer …`
  form; README quickstart uses `python3 -m pip` (stock-macOS-safe).
- Repository made public at github.com/iangogentic/assetfarmer.

## P4 — packaging (2026-07)

- Public-repo polish: README with embedded demos (`docs/media/`), MIT LICENSE,
  NOTICE for the Apache-2.0 sprite-gen port, this changelog.
- Lamp registry finalized: `idle` = unlit anchor, `on` = emissive semantic
  state with screen-blend glow overlay, `idle>on` transition strip, night
  scene variant with reusable lighting overlay maps.

## P3 — review loop (2026-07)

- Self-contained `review.html` per packed run: frames on checkerboard,
  keep/reject checkboxes, contact sheet + GIF, client-side "copy
  curation.json" (no server).
- `farmer apply-curation <run_dir> curation.json` — drop rejects, repack
  atlas/manifest/GIF.

## P2.5 — objects, states, scenes (2026-07)

- Durable registries (`characters/`, `objects/`, `scenes/`) + `farmer adopt`;
  per-asset `identity.json` (anchor, canvas lock, bottom-center pivot,
  footprint, sockets, states/transitions/variants ledger).
- `farmer state`: semantic object states via anchor-tiled 2x2 co-generation
  with **composite-back** — anchor pixels mechanically pasted outside the
  change region, verified bit-identical by code.
- `farmer transition`: endpoint-locked transition strips (first/last frames
  replaced with the true state pixels after slicing).
- `farmer scenevar`: scene lighting variants via edit-with-reference +
  keep-clauses; per-pixel ratio decomposition into reusable multiply +
  screen overlay maps (one generation -> baked plate AND a tweenable rig).
- Emissive states get `overlays/<state>_glow.png` (screen-blend separation);
  `juice.json` per object: GSAP-ready hover/press/release/invalid/disabled +
  glow pulse recipes anchored to the pivot. Interaction states never baked
  as art.
- Silhouette refinement for environment planes (`--refine silhouette`):
  edge-blocked background flood-carve with kmeans color models, pure numpy;
  rectangle fallback by design.
- Providers 2-4: gemini (CLI), openai (stdlib HTTP), fal (stdlib HTTP) +
  `--provider auto` selection chain with fail-fast availability checks.
- Test suite: 13 plain-assert test files, `farmer selfcheck` runner. No AI
  calls, pillow+numpy only.

## P2 — objects + environments (2026-07)

- `farmer object`: live-object ambient loops (2-4 frames; flicker, pulse,
  sway, steam presets) + single-frame `cutout` mode.
- `farmer environment` / `layers.py`: plate -> RGBA parallax planes with
  feathered edges, iterative inpaint-fill behind cuts, `planes.json`
  (z-order + parallax speeds), recomposite diff check.
- Adaptive despill halo-retry for emissive subjects (deep-reach unmix with
  magenta-content guard).

## P1 — character pipeline (2026-07)

- Provider abstraction with native Codex imagegen default (`codex exec
  --json` session-jsonl image recovery).
- Choreography stage (action -> per-cell pose scripts), anchor-tiled magenta
  grid sheets (never 1xN), 4-pass despill engine (sprite-gen port),
  no-silent-fallback component slicing, torso-weighted alignment + canvas
  lock, QA (validation.json, contact sheet, onion overlay, GIF), atlas +
  manifest packing, i2v briefs for locomotion.
- Legacy July-2026 pipeline tools preserved under `legacy/`.
