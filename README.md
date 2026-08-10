# assetfarmer

**One system for growing game/web-ready visual assets — characters, live
objects, environments, layered game UI — where the agent does the creative work and
deterministic Python does the pixel work.**

An AI agent (Claude Code, Codex, anything that can look at a contact sheet)
writes the choreography, drives the generations, and judges every artifact.
The Python package (Pillow + numpy, nothing else) does the parts that must
never be left to a model: chroma keying, slicing, sub-pixel registration,
composite-back guarantees, atlas packing. Image generation is
provider-agnostic with native Codex imagegen as the default.

<p align="center">
  <img src="docs/media/lab-plate.jpg" alt="Lab scene master plate (day)" width="46%">
  <img src="docs/media/lab-night.jpg" alt="Lab scene night variant" width="46%">
</p>
<p align="center">
  <img src="docs/media/guide-gesture.gif" alt="guide gesture-presenting loop" height="260">
  &nbsp;&nbsp;
  <img src="docs/media/guide-idle.gif" alt="guide idle-breathing loop" height="260">
  &nbsp;&nbsp;
  <img src="docs/media/receptionist-idle.gif" alt="receptionist idle loop" height="260">
  &nbsp;&nbsp;
  <img src="docs/media/lamp-flicker.gif" alt="lamp flicker loop" height="260">
</p>
<p align="center">
  <em>Every frame above came out of one keyed-background grid generation each —
  despilled, sliced, registered, and packed by code, judged by the agent.</em>
</p>

<p align="center">
  <img src="docs/media/lamp-state-check.png" alt="lamp idle vs on state with diff" width="55%">
</p>
<p align="center">
  <em>Semantic states with a code guarantee: <code>farmer state lamp --to on</code>.
  Outside the change region, the "on" lamp is <strong>bit-identical</strong> to
  the anchor — asserted, not hoped.</em>
</p>

<p align="center">
  <img src="docs/media/lab-overlay-check.jpg" alt="day anchor, overlay at 50%, overlay at 100%, generated night" width="95%">
</p>
<p align="center">
  <em><code>farmer scenevar lab night</code> — one edit-with-reference generation
  yields the baked night plate AND a reusable multiply + screen overlay rig:
  day → overlay@50% (a free dusk) → overlay@100% ≈ generated night, tweenable
  at runtime.</em>
</p>

## Why

The core trick — generate N consistent frames in a single keyed-background
grid image — was independently discovered by half a dozen projects, each of
which solved one piece well (see [credits](#credits)). assetfarmer combines
them into one pipeline and adds the pieces none of them had: durable asset
registries with identity files, semantic states with composite-back
guarantees, endpoint-locked transitions, scene lighting variants that yield
reusable overlay maps, and interaction "juice" recipes that are never baked
into the art.

## Quickstart

```bash
git clone https://github.com/iangogentic/assetfarmer && cd assetfarmer
python3 -m pip install -e .   # installs pillow + numpy and the `farmer` command
# (no install? `python3 -m pip install pillow numpy` and use `python3 -m farmer`
#  instead of `farmer` everywhere — the two are interchangeable)

# deterministic self-test (no AI calls, ~4s)
python3 -m farmer selfcheck

# point at an image-generation backend (default: codex imagegen dispatch)
export FARMER_CODEX_IMAGE_SCRIPT=/path/to/codex-image.mjs
# ...or use --provider openai / fal / gemini (see provider matrix below)

# 1. anchor (master frame): generate on #FF00FF, auto-despill to RGBA
python3 -m farmer cutout --name hero --out out/hero/anchor \
  --subject "a full-body clay figurine of a man: dark curly hair, round glasses, navy tee" \
  --style "handcrafted claymation miniature style" --style-ref style.png

# 2. animated action: one generation -> 6 registered frames + atlas + GIF
python3 -m farmer character --name hero --action "idle breathing" --frames 6 \
  --anchor out/hero/anchor/hero.png --out out --subject "..." --style "..."

# 3. adopt into the durable registry, then grow states/transitions
python3 -m farmer adopt character hero --anchor out/hero/anchor/hero.png --runs out/hero
```

## Pipeline

```
              agent writes choreography + judges every artifact
              ────────────────────────────────────────────────
 action ──► choreograph ──► prompts ─┐
                                     ▼
 anchor ──► grids (anchor-tiled ──► provider ──► despill ──► slice ──► align ──► qa ──► pack
            magenta sheet,          raw grid     4-pass      components torso-    checks  atlas
            2x2/2x3/3x3)            image        chroma      no-silent- weighted  + GIF   manifest
                                                 engine      fallback   + canvas          frames/
                                                                        lock              juice
```

Environments run a different path: `layers.py` cuts a plate into RGBA
parallax planes (feathered rects, or `--refine silhouette` for a color-model
edge carve), inpaint-fills the holes, and emits `planes.json` with z-order +
parallax speeds plus a recomposite diff check.

## Features

| Capability | Command | What you get |
|---|---|---|
| Character actions | `farmer character` | anchor-tiled grid gen → 4-8 registered RGBA frames, atlas, manifest, GIF, validation.json |
| Live-object loops | `farmer object` | 2-4 frame ambient loops (flicker/pulse/sway/steam presets) |
| Static props | `farmer cutout` | one generation → despilled RGBA cutout |
| Environments | `farmer environment` | plate → parallax planes + inpainted fill + planes.json |
| Registries | `farmer adopt` | durable `characters/` `objects/` `scenes/` with per-asset `identity.json` (pivot, footprint, canvas lock, ledger) |
| Semantic states | `farmer state` | `on/off/open/broken…` with **composite-back**: bit-identical outside the change region, verified by code |
| Emissive overlays | `farmer state --emissive` | glow separated into a screen-blend layer (`solve screen(off, glow) = on`) so runtimes can pulse it |
| Transitions | `farmer transition` | endpoint-locked strips — first/last frames are the *actual* state pixels |
| Scene variants | `farmer scenevar` | night/dusk plate + reusable multiply/screen overlay maps (one gen → baked plate AND a tweenable lighting rig) |
| Layered UI | `farmer ui-compose` | one runtime-shared geometry manifest → assembled object, layer bounds, safe-zone and hit-target overlays, state previews, contact sheet, validation JSON |
| UI component kits | `farmer ui-kit` | one despilled chroma-key atlas → strict named RGBA assets + source bboxes/hashes; count mismatch fails before publish |
| Juice | automatic | `juice.json`: GSAP-ready hover/press/release/invalid/disabled anchored to the pivot; interaction states never baked as art |
| Review loop | `farmer apply-curation` | self-contained `review.html` per run: keep/reject checkboxes → curation.json → repack + re-validate |
| Locomotion | `farmer brief` | walk/run are *rejected* by the grid path and routed to an image-to-video brief (grids empirically fail here) |
| Self-test | `farmer selfcheck` | 14 plain-assert test files, no AI calls, pillow+numpy only |

## Provider matrix

| Provider | Backend | Needs | Notes |
|---|---|---|---|
| `codex` (default) | Codex CLI native imagegen via dispatch script | `FARMER_CODEX_IMAGE_SCRIPT` + logged-in Codex CLI | exercised live end-to-end; free on a ChatGPT plan |
| `openai` | Images API (`gpt-image-1`), stdlib HTTP | `OPENAI_API_KEY` | edit-with-reference capable |
| `fal` | fal.ai (`nano-banana` by default), stdlib HTTP | `FAL_KEY` | model overridable via `FARMER_FAL_MODEL` |
| `gemini` | local `gemini` CLI (nano-banana) | `gemini` on PATH or `FARMER_GEMINI_CLI` | covered by a mock-CLI test |
| `auto` | first available in the order above | — | availability checked at **selection time**, fail-fast, never mid-pipeline |

## Key design rules

- **Anchors own identity; a generation owns motion only.** Every sheet is
  generated against an anchor-tiled template (master frame repeated in every
  cell at fixed scale/foot-line).
- **Never 1xN grids** — single rows drift. 4f→2x2, 6f→2x3, 9f→3x3.
- **No silent fallback**: declared frame count not recovered from connected
  components → hard error listing what was found.
- **Canvas lock**: all actions of an asset share one canvas, so scale is
  identical across animations.
- **Code guarantees over model trust**: composite-back for states, endpoint
  locking for transitions, recomposite diffs for scenes — each asserted, with
  the check artifact saved next to the output.
- **One UI geometry contract**: schema-2 layered UI manifests own canvas,
  typed component parentage/layout, anchors, z-order, safe zones, bindings,
  controls, breakpoints, hit targets, and state overrides. Preview/QC and the
  runtime consume the same coordinates and typography so authored art cannot
  silently drift away from interactive controls.

### Layered UI assembly

`farmer ui-compose` is for interfaces built from text-free generated parts.
Keep live text/data out of the PNGs, declare the physical construction once,
and inspect the four-up verification sheet before runtime integration:

```bash
python3 -m farmer ui-compose --manifest ui/notifications.json \
  --out out/notifications --all-states
```

When ImageGen supplies several isolated UI parts on one chroma-key atlas, run
`farmer cutout` first, then split the resulting RGBA image transactionally:

```bash
python3 -m farmer ui-kit --sheet out/kit/kit.png --out out/kit/assets \
  --names base,slip,footer,title,selected,inactive,seal,severity,chevron
```

Names use descending component area by default. The command hard-fails if the
atlas does not contain exactly that many connected components, and a failed run
does not replace the last good kit.

CI/release verification should regenerate into a temporary directory and
byte-compare the runtime lockfiles:

```bash
python3 -m farmer ui-compose --manifest ui/notifications.json \
  --out "$TMPDIR/notifications-ui" --all-states \
  --compare-runtime-dir path/to/product/runtime-layouts
```

The command compiles schema-2 `raster`, `absolute`, `flex`, `scroll`,
`repeater`, `text`, and `control` nodes into both a nested tree and a flat
parent/child index. Fixed game panels may additionally author a `render_plan`;
its emitted fixed canvas, ordered draw operations, repeat template, exact text
slots, attachment socket, and separate visual/hit/focus control rectangles are
runtime-authoritative and require no Yoga/layout reconstruction. It fails when a visible layer leaves the canvas or its
declared safe zone, when an interaction target leaves the canvas/safe zone, or when a target
is smaller than its minimum size (44px by default). It writes the fully
assembled preview plus layer-bound, safe-zone, and hit-target overlays and a
machine-readable runtime layout and validation report. It also rejects
undeclared visible-pixel overlaps, duplicate ids/depths, unknown state
overrides, and non-uniform raster scaling by default. Anchor placement is
supported with `source_anchor` + `target_anchor`; parent groups and live-text
content slots keep related geometry together. Use `--all-states` to emit one
contact sheet for the default and every declared state. All-state output is a
directory transaction: failed compilation preserves the current bundle, while
a successful replacement retains it as `<out>.last-good`. The runtime index
contains per-state hashes plus one canonical `bundle_sha256`.

Start new surfaces from [`templates/ui-composition.json`](templates/ui-composition.json).
The complete no-drift handoff, hard-failure rules, and runtime acceptance loop
are documented in [`docs/SPEC-UI-COMPOSITION.md`](docs/SPEC-UI-COMPOSITION.md).

Full rationale, reference-repo study, and architecture: [DESIGN.md](DESIGN.md) ·
objects/scenes research spec: [docs/SPEC-P2.5-objects-scenes.md](docs/SPEC-P2.5-objects-scenes.md) ·
history: [CHANGELOG.md](CHANGELOG.md)

Agent skill wrappers live in `skills/claude/SKILL.md` and `skills/codex/SKILL.md`.

## Honest limitations

- Environment plane cutting defaults to bbox rectangles with feathered edges.
  `--refine silhouette` (edge-blocked flood-carve with kmeans color models,
  pure numpy) is a real improvement but **not SAM-quality**: foreground
  occluders inside the bbox survive, and when object and surroundings share
  color statistics it degrades gracefully back toward the rectangle.
- Object state auto-regions can grow large: co-generated states re-render the
  whole object, so global shading shifts push the detected region toward the
  full silhouette. The composite-back guarantee still holds; pass
  `--region x,y,w,h` for surgical regions.
- A subject that is both emissive *and* genuinely pink defeats the despill
  halo-retry (unresolvable with color alone); regenerate with a stricter
  no-glow prompt instead. The retry is guarded — it reports why it skipped.
- The inpainted base plate behind large cut regions is a smooth blur, not a
  plausible reconstruction — fine when hidden behind planes, visible if a
  plane moves far.
- Identity consistency is as good as the generator honors the anchor sheet —
  expect occasional drift (accessory details, small faces); the QA loop
  (contact sheet + regenerate) is the mitigation. Jitter <3px is measured on
  the torso, not on gesturing limbs.
- Frames that touch/fuse across cells kill component slicing (by design);
  regenerate or use explicit `--slice-mode grid`.
- Only the codex provider has been exercised live end-to-end; openai/fal/
  gemini are implemented and unit-tested (selection, mock CLI) but not
  battle-tested.

## Credits

| Source | License | What assetfarmer took |
|---|---|---|
| [aldegad/sprite-gen](https://github.com/aldegad/sprite-gen) | Apache-2.0 | the 4-pass despill engine (ported, see [NOTICE](NOTICE)), torso-weighted alignment, anchor/motion identity split, codex session-jsonl image recovery |
| [0x0funky/agent-sprite-forge](https://github.com/0x0funky/agent-sprite-forge) | MIT | hardened prompt invariants, anchor-tiled layout sheets, never-single-row rule |
| fal.ai sprite-sheet-creator | — | per-cell pose-script prompting, edit-endpoint identity pattern |
| falsprite | — | LLM choreography pre-stage concept |
| LayrKits/Sprite-Pipeline | — | canvas-lock packing, machine-readable validation reports |
| ai-game-spritesheets | — | the locomotion boundary finding (grids fail for walk/run → i2v) |

## License

MIT (see [LICENSE](LICENSE)). Portions ported from Apache-2.0 code — see
[NOTICE](NOTICE).
