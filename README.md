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

Environments run a different path: `layers.py` cuts a plate into feathered
RGBA parallax planes, inpaint-fills the holes (iterative neighbor-mean +
smooth interior blend), and emits `planes.json` with z-order + parallax
speeds, plus a recomposite diff check.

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

- Environment plane cutting is **bbox-hint rectangles with feathered edges**,
  not segmentation — planes include their rectangular surroundings, which is
  fine for parallax bands but not for tight occluder silhouettes (SAM-quality
  cutting is future work; the July SAM scripts remain in `legacy/`).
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
