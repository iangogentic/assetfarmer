# ASSETFARMER — Design

One system for generating game/web-ready visual assets — **characters, live objects, environments** — with agent intelligence doing the creative work and deterministic Python doing the pixel work. Provider-agnostic image generation with **native Codex imagegen as the first-class default** (free on Ian's ChatGPT plan via the codex-image dispatch pattern).

## 1. Why this exists (state of the world)

Ian's capability is currently scattered across four half-pipelines:

| Where | What it has | Status |
|---|---|---|
| `ianwebsite` room (July 2026) | The validated "micro-delta magenta grid" recipe: one generation = 3×2 frame grid, `despill_magenta.py`, `process_strip2.py` (FFT align), SAM furniture layer-cutting, `gate.py` judgment | Proven, undocumented, project-locked (copies in `legacy/`) |
| `sprite2gif` (public repo) | Sheets → GIFs with QC | Output-side only |
| `assetgen` (private repo) | Older AI asset platform | Superseded |
| codex-image plugin (installed) | Free generation through Codex's native image tool | Generation only, no pipeline |

Meanwhile the OSS ecosystem (cloned into `reference/`) independently converged on the same grid trick and each solved one piece better than we did. Nobody has the whole thing. Assetfarmer absorbs the best of each.

## 2. What each reference solved (and what we take)

| Source | License | Their best idea | We take |
|---|---|---|---|
| **sprite-gen** (aldegad) | Apache-2.0 | Idle-anchor identity split ("anchors own identity, rows own motion"); 4-pass despill with **soft-alpha unmix** + trapped-spill fix + YCbCr keyer; **torso-weighted alignment** (upper 65% registration, legs excluded) + alpha-centroid x-lock; curation webview; No-Silent-Fallback extraction; codex `--json` session-jsonl image recovery ("never trust the model-reported path") | The despill engine (vendor/port, Apache-compatible), alignment strategy, anchor architecture, codex output-recovery trick, the negative result on flow-based interpolation (don't retry RIFE) |
| **agent-sprite-forge** (0x0funky) | MIT | 3 months of hardened prompt invariants; **anchor-tiled layout sheets** (master frame tiled into every cell: "change only the pose"); never single-row rule; FX split from body; silhouette-envelope contracts | The prompt rulebook (adapt into `prompts/`), anchor-tiled sheets as the default anti-drift device |
| **sprite-sheet-creator** (fal.ai) | — | Identity via **edit-endpoint + character reference**; rigid per-cell pose scripts in prompts | Per-cell pose-script prompt structure; edit-endpoint pattern for the fal/openai providers |
| **falsprite** | — | **LLM choreography pre-stage**: rewrites "walk" into explicit per-frame limb direction | Stage 1 of our pipeline, verbatim concept |
| **LayrKits/Sprite-Pipeline** | — | **Canvas-lock packing** (preserve source canvas so scale is identical across animations); machine-readable JSON validation report | Both, in pack + QA stages |
| **ai-game-spritesheets** | — | The boundary finding: **grid sheets work for idle/attack/gesture; walk/run cycles only work via image-to-video**; neutral-anchor reset; foot-baseline normalization | The routing rule (locomotion → i2v brief), anchor discipline |
| Ian's July pipeline | — | The recipe itself was right; SAM layer-cutting for occluders/parallax; `gate.py` side-by-side judgment habit | Keep as the skeleton; upgrade each organ |

**Verdict on "different vs the one we made":** they are all the *same core trick* (consistent frames in one keyed-background generation) at different maturity levels. Ours was validated first but shallowest in post-processing; sprite-gen is deepest in pixel ops; sprite-forge is deepest in prompting. Assetfarmer = our skeleton + their organs.

## 3. Architecture

**Thesis (from sprite-forge, correct):** *the agent is the creative brain; scripts only do repeatable pixel ops.* So assetfarmer is a Python package + CLI of deterministic operations, with thin per-agent skill wrappers that let any agent drive it intelligently.

```
assetfarmer/
├── farmer/                     # Python package (Pillow + numpy only; no framework)
│   ├── providers/              # image generation abstraction
│   │   ├── codex.py            # DEFAULT: codex exec --json → session jsonl → b64 PNG
│   │   ├── openai_api.py       # gpt-image edit endpoint (identity-by-reference)
│   │   ├── fal.py              # nano-banana / bria via fal
│   │   ├── gemini.py           # nano-banana via gemini CLI (Ian's existing skill)
│   │   └── base.py             # generate(prompt, refs[], size, n) -> [png]; capability flags
│   ├── choreograph.py          # action word -> per-cell limb/pose script (LLM via provider-agnostic text call or the calling agent itself)
│   ├── grids.py                # layout-guide + anchor-tiled sheet builders; grid math (never 1×N)
│   ├── despill.py              # 4-pass chroma engine (hard cut → depth map → soft-alpha unmix → trapped-spill); YCbCr option
│   ├── slice.py                # connected-component extraction, No-Silent-Fallback
│   ├── align.py                # torso-weighted registration + alpha-centroid x-lock; canvas-lock packing
│   ├── layers.py               # environment side: SAM cutting, inpaint-behind, parallax plane export
│   ├── qa.py                   # frame count / jitter / leftover-key checks → validation.json; review page generator
│   ├── pack.py                 # atlas + manifest.json (absolute rects, fps, loop) + GIF previews + per-consumer exports
│   └── brief.py                # i2v handoff briefs (Dreamina/Seedance prompt + start frame) for locomotion & cinemagraphs
├── styles/                     # style anchor registry: per-project master style block + reference images
│   ├── clay-building/          # site v2: master prompt block + v4/v5 refs
│   └── gpucats/                # game style refs
├── prompts/                    # the rulebook (adapted from sprite-forge + ours), templated
├── skills/
│   ├── claude/SKILL.md         # Claude Code plugin skill: /assetfarmer:*
│   └── codex/SKILL.md          # Codex skill (drop into ~/.codex/skills)
├── reference/                  # cloned upstream repos (read-only study copies)
├── legacy/                     # Ian's July tools (being ported)
└── DESIGN.md
```

**Provider policy:** default `codex` (free, native, already validated at both generation *and* the July pipeline's original recipe). Fallbacks by capability: need edit-with-reference → `openai_api`/`fal`; need bulk cheap → `gemini`. Providers declare capabilities (refs?, edit?, transparent?, max-size) and the pipeline adapts (e.g. keyed-background path when no edit endpoint, edit-reference path when available).

**Skill layer:** the same CLI is wrapped for both agents. Claude Code gets a plugin (marketplace-installable, like codex-image); Codex gets a skills-dir drop-in. The *calling agent* performs the judgment loops (look at QA contact sheet → regenerate worst) — assetfarmer provides the deterministic ops and the artifacts to judge.

## 4. The three asset pipelines

**A. Characters** (`farmer character`):
choreograph → generate idle **anchor** (accepted by human/agent) → per-action anchor-tiled magenta grids → despill → slice → align → QA gate → pack.
Routing rule: idle/gesture/attack = grids; **walk/run/locomotion = `brief.py` → i2v** (empirically grids fail here).

**B. Live objects** (`farmer object`):
same strip pipeline with object presets — fewer frames (2–4), loop-emphasis choreography (flicker, pulse, sway, steam), or single-frame cutout mode (one generation → despill → alpha PNG) for static props. This is how the building's lamps, gauges, and machines get their ambient life as *sprites* instead of full-frame video.

**C. Environments** (`farmer environment`):
master plate generation (style-anchored, from `styles/`) → `layers.py`: SAM-cut into parallax planes (bg / mid / hero / foreground occluder) with inpainted fill behind each cut → plane manifest for GSAP/site runtime → optional cinemagraph `brief.py` per plane.
This is the July SAM occluder work, generalized into the parallax-plane factory the site v2 build needs.

## 5. Build phases

1. **P1 — character pipeline on codex provider** (port legacy scripts with the upgrade list: anchor-tiled sheets, soft-alpha unmix, torso alignment, choreography stage, validation.json). Acceptance: one clay-building character (the guide) gets idle + gesture strips that survive `gate.py` judgment.
2. **P2 — objects + environments** (`layers.py` port of SAM cutting + plane export; object presets). Acceptance: Lab floor cut into 5 planes + 2 live objects.
3. **P3 — review UX + QA loop** (contact-sheet review page, regenerate-worst).
4. **P4 — providers 2-4 + skills packaging** (Claude plugin + Codex skill, public repo, README with demo GIFs → portfolio piece).

## 6. Open decisions

- License: MIT (compatible with vendored Apache-2.0 despill port with attribution)
- Public from day one vs public at P4 polish (leaning: public at P4)
- Whether `sprite2gif`'s GIF/QC code gets absorbed into `pack.py` (probably yes)
