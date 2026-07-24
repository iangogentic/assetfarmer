# assetfarmer

One system for generating game/web-ready visual assets — **characters, live
objects, environments** — with agent intelligence doing the creative work and
deterministic Python (Pillow + numpy, nothing else) doing the pixel work.
Provider-agnostic image generation with native Codex imagegen as the default.

See [DESIGN.md](DESIGN.md) for the full rationale and what was absorbed from
each studied reference repo.

## Install / requirements

- Python 3.10+ with `pillow` and `numpy` (`pip install pillow numpy`)
- Node 18+ with the codex-image dispatch script (Codex CLI logged in);
  point `FARMER_CODEX_IMAGE_SCRIPT` at `codex-image.mjs`

## Pipeline

```
                    agent writes choreography + judges every artifact
                    ──────────────────────────────────────────────────
 action name ──► choreograph.py ──► prompts.py ─┐
                                                ▼
 accepted anchor ──► grids.py (anchor-tiled ──► provider (codex imagegen)
 (cutout mode)       magenta sheet, 2x2/2x3/3x3)        │ raw-sheet.png
                                                        ▼
                                    despill.py  4-pass chroma engine
                                    (hard cut → depth → soft-alpha unmix
                                     → trapped-spill fix; adaptive deep-reach
                                     halo retry for emissive subjects)
                                                        ▼
                                    slice.py    components, No-Silent-Fallback
                                                        ▼
                                    align.py    torso-weighted registration
                                                + canvas lock across actions
                                                        ▼
                                    qa.py       validation.json, contact sheet,
                                                onion overlay, GIF preview
                                                        ▼
                                    pack.py     atlas + manifest + frames/
                                                + CatPlayer site export
```

Environments run a different path: `layers.py` cuts a plate into RGBA parallax
planes (feathered rectangles, or `--refine silhouette` for an edge-blocked
color-model carve of the object outline), inpaint-fills the holes (iterative
neighbor-mean + smooth interior blend), and emits `planes.json` with z-order +
parallax speeds, plus a recomposite diff check.

## Registries (P2.5)

Approved assets graduate from `out/` runs into durable registries —
`characters/`, `objects/`, `scenes/` — via `farmer adopt`. Each asset owns an
`identity.json`: anchor path (the `idle` semantic state), canvas spec
(dimensions + canvas lock), **bottom-center pivot**, footprint rect, named
sockets, style pointer, and its states/transitions/variants ledger.

Objects grow **semantic states** and **transition strips** from there:

```bash
# semantic state: anchor-tiled 2x2 co-generation -> despill -> register ->
# COMPOSITE-BACK (anchor pixels pasted outside the change region, so pixels
# outside the region are guaranteed bit-identical — asserted, not hoped)
farmer state lamp --to on --emissive --delta "the bulb glows warm..."

# transition strip: first/last cells carry the ACTUAL state images; after
# slicing, the endpoints are replaced with the true state pixels (locked by
# code) and mid frames are composited back inside the transition region
farmer transition lamp idle on --frames 4 --fps 12

# scene variant: edit-ref against the day plate with keep-clauses, then the
# hybrid trick — night/day per-pixel ratio -> reusable multiply + screen
# overlay maps, so one generation yields a baked plate AND a GSAP-tweenable
# lighting rig (variants/<v>/overlay-check.png shows 50%/100% vs generated)
farmer scenevar lab night
```

States flagged `--emissive` also get `overlays/<state>_glow.png` — the glow
separated into a screen-blend layer (solve `screen(off, glow) = on`) so
runtimes can pulse it; `juice.json` (emitted per object) carries GSAP-ready
hover/press/release/invalid/disabled configs anchored to the stored pivot,
plus a pulse recipe per emissive overlay. Interaction states are never baked
as art (spec rule).

## Review loop (P3)

Every packed run gets a self-contained `review.html`: all frames on
checkerboard with keep/reject checkboxes, the contact sheet, the GIF, and a
client-side "copy curation.json" button (no server). Apply with:

```bash
farmer apply-curation <run_dir> curation.json   # drops rejects, repacks
```

## Providers

`--provider codex|gemini|openai|fal|auto` (default `auto`: first available in
that order). Availability is checked at **selection time** — a missing CLI or
API key raises `ProviderUnavailable` immediately, never mid-pipeline. codex
wraps the codex-image dispatch script; gemini shells to a local `gemini` CLI
(nano-banana) when present; openai/fal are stdlib-HTTP implementations gated
on `OPENAI_API_KEY` / `FAL_KEY`.

## Selfcheck

`farmer selfcheck` runs `tests/run_tests.py` — 13 plain-assert test files
(grid math, despill on synthetic magenta sheets, composite-back guarantees,
slice no-silent-fallback, alignment/canvas-lock, manifest + juice schemas,
lighting overlays, provider selection, registry adoption, silhouette IoU,
curation, state/transition machinery on a mock provider). No AI calls, no
test framework, pillow+numpy only.

## Usage

```bash
export FARMER_CODEX_IMAGE_SCRIPT=/path/to/codex-image.mjs

# 1. anchor (master frame): generate on #FF00FF, auto-despill to RGBA
python3 -m farmer cutout --name guide --out out/guide/anchor \
  --subject "a full-body clay figurine of a man: dark curly hair, round glasses, navy tee" \
  --style "handcrafted claymation miniature style" --style-ref style.png

# 2. animated actions (idle/gesture/attack — one generation each)
python3 -m farmer character --name guide --action "idle breathing" --frames 6 \
  --anchor out/guide/anchor/guide.png --out out --subject "..." --style "..."

# 3. live objects (2-4 frame ambient loops)
python3 -m farmer object --name lamp --preset flicker \
  --anchor out/props/lamp/lamp.png --out out/props --subject "..." --style "..."

# 4. environment parallax planes
python3 -m farmer environment --plate scene.png --regions regions.json --out out/scene

# 5. locomotion → image-to-video brief (grids empirically fail for walk/run)
python3 -m farmer brief --start-frame anchor.png --action "walking" --out out/walk
```

Custom choreography: pass `--script poses.json` (a JSON list of N per-frame
pose strings). The template library covers: idle breathing, gesture
presenting, stamp letter, wave, flicker, pulse, sway, steam.

Agent skill wrappers live in `skills/claude/SKILL.md` and `skills/codex/SKILL.md`.

## Key design rules

- **Anchors own identity; a generation owns motion only.** Every action sheet
  is generated against an anchor-tiled template (the accepted master frame
  repeated in every cell at fixed scale/foot-line).
- **Never 1xN grids** — single rows drift. 4f→2x2, 6f→2x3, 9f→3x3. Odd counts
  pad the last cell with a loop-return repeat that is dropped at pack time.
- **No silent fallback**: declared frame count not recovered from connected
  components → hard error listing what was found. `--slice-mode grid` exists
  as an explicit, agent-chosen fallback.
- **Canvas lock**: all actions of a character share one canvas (canvas.json),
  so scale is identical across animations; growing the union re-crops sibling
  actions from stored work frames.
- **Locomotion routing**: walk/run/climb are rejected by `character` and routed
  to `brief` (i2v handoff) — the boundary finding from ai-game-spritesheets.

## Attribution

- Despill engine: port of the 4-pass RGB chroma engine from
  [aldegad/sprite-gen](https://github.com/aldegad/sprite-gen) (Apache-2.0);
  torso-weighted alignment strategy also follows sprite-gen.
- Anchor-tiled layout sheets + prompt invariants: adapted from
  [0x0funky/agent-sprite-forge](https://github.com/0x0funky/agent-sprite-forge) (MIT).
- Per-cell pose-script prompting: pattern from fal.ai's sprite-sheet-creator.

## Honest limitations

- Environment plane cutting defaults to **bbox-hint rectangles with feathered
  edges**. `--refine silhouette` (edge-blocked background flood-carve with
  kmeans color models, pure numpy) is a real improvement — on the Lab
  gpu-racks plane it removes the wall/window/gap background while keeping the
  rack intact — but it is **partial, not SAM-quality**: overlapping
  *foreground* occluders inside the bbox (a hand, a head) survive because a
  color model has no depth, thin structures connected to the border can drag
  fragments along, and when object and surroundings share color statistics it
  degrades gracefully toward the rectangle (by design; rect stays the
  fallback flag).
- Object state auto-regions can grow large: co-generated states re-render the
  whole object, so subtle global shading shifts push the detected change
  region toward the full silhouette (the lamp off-state did this). The
  composite-back guarantee still holds — pixels outside the region are
  bit-identical by code — but for surgical regions pass `--region x,y,w,h`
  explicitly.
- The despill halo-retry is now guarded: it only fires when the clean subject
  histogram lacks magenta-adjacent hues (>2% pinkish content skips the deep
  unmix and reports why). A subject that is BOTH emissive over the background
  AND genuinely pink keeps its pink and keeps the halo — that combination is
  unresolvable with color alone; regenerate with a stricter no-glow prompt
  instead.
- gemini/openai/fal providers are implemented but only the codex path has
  been exercised live end-to-end (gemini CLI absent on this machine — its
  provider is covered by a mock-CLI test; openai/fal activate on their env
  keys and are covered by selection/unit tests, not live calls).
- The inpainted base plate behind large cut regions is a smooth blur, not a
  plausible reconstruction — acceptable when mostly hidden behind planes,
  visible if a plane moves far.
- Identity consistency across frames is as good as the generator honors the
  anchor sheet — expect occasional drift (accessory details, face at small
  sizes); the QA loop (contact sheet + regenerate) is the mitigation, and
  jitter <3px is measured on the torso, not on gesturing limbs.
- Frames that touch/fuse across cells kill component slicing (by design);
  regeneration or explicit grid slicing is the recovery path.
- One provider implemented (codex). The base class carries capability flags
  for the planned openai/fal/gemini providers (P4).
