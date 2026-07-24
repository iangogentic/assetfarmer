# P2.5 Adaptation Spec — Objects & Scenes

# ADAPTATION SPEC — Objects & Environments for assetfarmer

Grounded against the current repo (`/Users/iangreenberg/Desktop/assetfarmer/DESIGN.md` §4B/§4C, `farmer/layers.py`, `farmer/pack.py`, `styles/` registry). Confidence tiers: **[HIGH]** = multiple independent production sources agree; **[MED]** = strong single-source or convergent-but-thin evidence; **[LOW]** = plausible extrapolation, validate in P2.

---

## 1. OBJECT IDENTITY MODEL

### 1.1 What an object's saved anchor consists of **[HIGH]**

An object identity = **anchor frame + manifest**, exactly the character model plus placement metadata:

- **Anchor = the `idle` semantic state** (lamp off, door closed, machine dormant), canvas-locked, despilled alpha PNG. The anchor is what every future state pass references — never variant-of-variant ([Together/Kontext](https://www.together.ai/blog/flux-1-kontext), [Scenario reskin](https://www.scenario.com/blog/reskin-game-assets-ai-isometric-art)).
- **Pivot = bottom-center**, stored explicitly. This is the industry convention for y-sorting and ground placement ([Unity sort-point](https://docs.unity3d.com/6000.1/Documentation/Manual/sprite/renderer/set-sort-point-sprite.html), [Godot proposal #9222](https://github.com/godotengine/godot-proposals/issues/9222)) AND the transformOrigin GSAP needs for squash/stretch juice.
- **Footprint separate from sprite bounds** — Stardew's display-size vs bounding-box split ([Modding:Furniture](https://stardewvalleywiki.com/Modding:Furniture)): the visual can overhang the collision/click region.
- **Sockets** — named attachment points ("seat", "screen", "glow-origin") authored **once on the anchor** and inherited by all states, because canvas-lock guarantees registration. Model on Aseprite slices (named rect + optional pivot + optional 9-slice center — one mechanism covers both) ([Aseprite slices](https://www.aseprite.org/docs/slices/)).
- **Style pointer** — reference to the `styles/` entry used, so states regenerate under the same world bible.

### 1.2 Standard state set **[HIGH]**

Two orthogonal axes; never conflate them:

- **Semantic states (baked art)**: `idle` (required) + as applicable `on/off`, `open/closed`, `broken`, `active-loop` (2–4 frame ambient anim — DESIGN.md §4B's flicker/pulse presets already cover this). Plus **transitions** (`closed→open`: 2–6 frames) — packs that ship only endpoints force snapping, so a transition strip is a first-class deliverable. **Variants** (recolor/material) are a separate axis from states (Spine skins analogue — [Felgo](https://felgo.com/doc/how-to-add-spine-animations-to-your-felgo-game/)).
- **Interaction states (NOT baked)**: hover/focus/pressed/disabled are runtime treatment everywhere in modern practice — CSS pseudo-classes on web ([MDN](https://developer.mozilla.org/en-US/docs/Web/CSS/Pseudo-classes)), outline shader/tint/cursor in games ([EgoVenture](https://github.com/deep-entertainment/egoventure-docs/blob/develop/docs/hotspots.md)). assetfarmer emits a **juice recipe**, not art: hover = glow + 2% scale; press = squash 0.92y/1.06x from bottom-center pivot; invalid = x-shake; disabled = desaturate ([Design Lab](https://thedesignlab.blog/2025/01/06/making-gameplay-irresistibly-satisfying-using-game-juice/), [GameAnalytics](https://www.gameanalytics.com/blog/squeezing-more-juice-out-of-your-game-design)). One exception: **emissive states get a separate screen-blend glow layer PNG** (lamp light spill IS content, but shipping it as its own layer lets the runtime pulse it).

### 1.3 Adding a state later ("generate the door OPEN") **[HIGH]**

Same anchor-tiled grid trick as characters, and *easier* (silhouette barely moves): anchor tiled into cells, instruction "same object, change only: door open", magenta-keyed, despill → slice → align → **composite-back**. Composite-back is the load-bearing addition: after alignment, **mechanically paste the anchor's pixels everywhere outside the declared state region**, so `lamp_on.png`/`lamp_off.png` differ only where they should. Rationale: gpt-image mask edits regenerate the entire image ([OpenAI community](https://community.openai.com/t/image-editing-inpainting-with-a-mask-for-gpt-image-1-replaces-the-entire-image/1244275)), and even good edit models drift a few px — but a lamp that shifts 2px on toggle reads as a bug. Composite-back turns model-trust into a code guarantee and gives free diff-based hover effects.

### 1.4 Generation technique per state type **[MED–HIGH]**

| State type | Technique | Why |
|---|---|---|
| on/off, open/closed endpoints | anchor-tiled grid, one gen for all states | co-generation in one canvas forces identity ([In-Context-LoRA premise](https://github.com/ali-vilab/In-Context-LoRA), Seedream sequence results) **[HIGH]** |
| transition frames (open→close) | grid strip, choreographed per-cell (existing `choreograph.py` path) | same as gesture anims **[HIGH]** |
| broken/damaged | edit-with-reference (openai_api/fal provider) + composite-back | content change too large for grid cells to stay honest **[MED]** |
| emissive on-state | grid for the lit object + `night/day`-style pixel diff to extract the glow as screen-blend overlay | glow must be separable to animate **[MED]** |
| hover/pressed/disabled | never generated — juice recipe in manifest | uniform across all sources **[HIGH]** |
| recolor variants | edit-with-reference "change only material/palette, keep everything else" ([Kontext discipline](https://www.together.ai/blog/flux-1-kontext)) | **[HIGH]** |

---

## 2. SCENE IDENTITY MODEL

### 2.1 What persists per environment **[HIGH]**

1. **Master plate** — the approved flattened composite. This is the anchor; ALL variants and layer regenerations reference it, never each other.
2. **Layer stack** — full-canvas transparent PNGs, all identical dimensions (zero offset math — the industry norm), each inpainted-complete behind occluders. Canonical roles: `sky` → `far` → `mid` → `playfield` → `fg`; 4–6 layers modal ([GameMaker](https://gamemaker.io/en/blog/creating-depth-and-immersion-parallax), itch pack survey). **Generate layers conditioned on the plate rather than cutting-then-inpainting where possible** — cut-then-inpaint is where quality dies ([Pat David 2.5D](https://patdavid.net/2014/02/25d-parallax-animated-photo-tutorial/)) — but keep SAM-cut as fallback (existing `layers.py`). **[MED]** on generate-per-layer vs SAM-cut ranking; run both in P2 and gate.
3. **Canvas lock** — dimensions, horizon Y, camera/vanishing description, grid unit for kit scenes.
4. **Structure maps** — depth + canny extracted from the plate, stored for future structure-conditioned regeneration on any model stack ([WaveSpeed](https://wavespeed.ai/blog/posts/blog-z-image-turbo-controlnet-guide/)). Cheap insurance. **[MED]**
5. **Style contract** — prompt, palette hexes, provider+settings ID, and explicit **keep-clauses** ("keep window layout, roofline, prop positions") reused verbatim in every variant prompt ([Scenario](https://www.scenario.com/blog/reskin-game-assets-ai-isometric-art)). **[HIGH]**
6. **Variant ledger** — named states (`day` canonical), each recording technique + prompt-delta + anchor-derivation rule.
7. **Light rig** — lamp positions/colors/radii + derived multiply/screen overlay pair (see 2.3).
8. **Slot map** — named mount points for interactable objects (door at x,y). This is the objects↔scenes bridge: object state-swaps and scene variants stay independently regenerable. **[HIGH]** — directly serves both GPU Cats rooms and the GSAP diorama.

### 2.2 Variant passes ("night version of the Lab floor") **[HIGH]**

Anchor + instruction-edit: day plate in, "turn this scene into night; keep [keep-clauses verbatim]" — the exact generalization of "change only the pose" ([Kontext](https://bfl.ai/models/flux-kontext), [Scenario villa-in-8-conditions](https://www.scenario.com/blog/seedream-sequence-mode-use-cases)). Rules: (a) every variant derives from the canonical anchor, never variant-of-variant; (b) pin provider+settings for the whole variant set; (c) **variant per layer, not on the flattened composite**, so layer boundaries stay registered across variants — regenerate the set together, since independently-regenerated layers clash in style. Per-floor consistency in GPU Cats = one anchor per floor referencing the shared `styles/gpucats` block; for the room-heavy case, promote a **kit anchor sheet** (wall/floor/door-frame/console modules on a shared grid cell) and assemble floors from it ([Level Design Book](https://book.leveldesignbook.com/process/env-art)). **[MED]** on the kit path — more speculative, defer behind painted-plates-per-floor.

### 2.3 Lighting-pass separation vs regeneration **[HIGH]** — the decision rule

- **Overlays win** for continuous/animated states: multiply wash (night) + screen radial pools (lamps), tweened by GSAP `mix-blend-mode` divs on the site, blend modes in-engine for GPU Cats ([GameMaker blend modes](https://manual.gamemaker.io/lts/en/Additional_Information/Guide_To_Using_Blendmodes.htm), Stardew ambient-tint pattern). ~0 extra generations, and animated day↔night transitions are *impossible* with baked plates.
- **Regeneration wins** when the variant changes *content*: snow, damage, lit interior windows, different props.
- **The hybrid trick worth building [MED]**: generate the night variant via edit-ref anyway, then compute `night/day` per-pixel to extract a reusable multiply map — one generation yields both the baked variant and the animatable overlay.

---

## 3. CONCRETE ASSETFARMER ADDITIONS

### 3.1 Registry structure (siblings of `styles/`)

```
objects/<name>/
  anchor.png                 # idle state, canvas-locked, alpha
  object.json                # manifest (schema below)
  states/{on,open,broken}.png
  states/open_transition/    # frame strips
  overlays/on_glow.png       # screen-blend emissive layers
  variants/<variant>/        # recolor axis, mirrors states/
scenes/<name>/
  plate.png                  # master composite anchor
  scene.json
  layers/{00_sky,01_far,02_mid,03_play,04_fg}.png
  structure/{depth,canny}.png
  variants/night/            # plate + full layer set, same filenames
  overlays/{night_multiply,lamp_*_screen}.png
```

### 3.2 CLI verbs (extend `farmer/cli.py`)

- `farmer object anchor <name>` — generate/approve idle anchor, write manifest skeleton
- `farmer object state <name> <state>` — anchor-tiled grid → despill/slice/align → **composite-back** → register in manifest
- `farmer object socket <name> <socket> x,y` — author sockets/footprint/pivot
- `farmer scene plate <name>` — style-anchored plate gen + approval
- `farmer scene layers <name>` — plate → layer stack (generate-conditioned or SAM-cut fallback) + structure maps
- `farmer scene variant <name> <variant>` — per-layer edit-ref pass with keep-clauses; `--overlay-extract` computes the multiply map
- `farmer scene slots <name>` — slot map authoring
- `farmer pack` grows `--target gsap|game` dual export: Aseprite-convention JSON (frameTags+slices) as source of truth → TexturePacker-style atlas for Pixi/web ([TexturePacker exporter](https://www.codeandweb.com/texturepacker/documentation/custom-exporter))

### 3.3 Manifest schemas

`object.json`:
```json
{ "canvas": [W,H], "pivot": "bottom-center", "footprint": {"x":0,"y":0,"w":2,"h":1},
  "states": {"idle":{"file":"anchor.png"}, "on":{"file":"states/on.png","region":[x,y,w,h],"overlay":"overlays/on_glow.png","blend":"screen"}},
  "transitions": {"closed>open":{"frames":"states/open_transition/","fps":12}},
  "variants": ["brass","rusted"],
  "sockets": [{"name":"seat","x":31,"y":18}],
  "nineSlice": {"center":[x,y,w,h]},
  "juice": {"hover":"glow+scale1.02","press":"squash0.92","invalid":"shakeX","disabled":"desat"},
  "style": "styles/gpucats", "provider": {"id":"codex","settings":"..."} }
```
`scene.json`: `canvas`, `horizonY`, `camera`, `layers:[{name, role, depth, scrollFactor, tileableX, blend}]`, `styleContract:{prompt, palette[], keepClauses[]}`, `variants:{night:{technique:"edit-ref-per-layer","delta":"...", "derivedFrom":"day"}}`, `lightRig:[{x,y,color,radius}]`, `slots:[{name,object?,x,y}]`. Note: no cross-engine manifest standard exists — this is a gap assetfarmer gets to own **[HIGH]**.

### 3.4 Pipeline additions to `farmer/`
- `composite.py` — composite-back + night/day overlay extraction (the one genuinely new pixel op)
- `layers.py` — add generate-conditioned layer mode alongside SAM-cut; per-layer variant batching
- `qa.py` — new checks: state-region diff bounded (pixels outside region must be identical), layer-registration across variants, socket-inside-bounds

---

## 4. WHAT DOES NOT CARRY OVER (and why)

1. **Choreography stage (`choreograph.py`) is mostly irrelevant for objects/scenes** — objects need state deltas, not limb scripts; only transition strips use a degenerate 2–6 frame version. **[HIGH]**
2. **The i2v locomotion routing rule** — no equivalent; object ambient loops are short grid strips (flicker/sway), never image-to-video. Cinemagraph briefs remain for scenes only. **[HIGH]**
3. **Torso-weighted alignment** — meaningless for rigid objects; replace with whole-silhouette registration + composite-back, which is *stronger* (exact-pixel, not statistical). **[HIGH]**
4. **Interaction feedback as generated art** — characters bake all their states as sprites; objects must NOT bake hover/pressed/disabled (runtime juice instead). Biggest conceptual divergence. **[HIGH]**
5. **Single-image identity** — a scene's identity is a *bundle* (plate + layers + structure maps + light rig), not one PNG; approval is per-layer, and regeneration granularity is per-layer. **[HIGH]**
6. **Skeletal/Spine rigging** — considered and rejected for the raster pipeline (overkill for furniture); only the *ideas* survive: skins→variants axis, named attachments→sockets ([GameMaker Spine](https://gamemaker.io/en/help/articles/spine-an-introduction-to-skeletal-animation)). **[MED]**
7. **Model-trust in edits** — the character pipeline can tolerate small drift between animation frames; object state swaps and layer variants cannot. Hence composite-back and per-layer batch rules as code-level guarantees, specifically because the default codex/gpt-image provider has documented whole-image-regeneration behavior on masked edits ([OpenAI community](https://community.openai.com/t/dall-e-gpt-image-1-edits-entire-image-instead-of-only-masked-area/1271182)). **[HIGH]**

**Priority order for P2**: composite-back + object state grids (highest confidence, unblocks GPU Cats interactables) → scene plate/layer/manifest (unblocks site v2) → variant passes with overlay extraction → kit-anchor sheets (lowest confidence, defer until a floor count forces it).

---

# Research: Object Conventions

# Interactable Object Asset Conventions — Research Findings

## 1. Object state conventions (how many visual states interactables ship)

**Two orthogonal state axes exist, and 2020s practice keeps them separate:**

**A. Semantic/world states** (the object IS in this state — baked as distinct sprites):
- Commercial cozy-game furniture packs converge on a small vocabulary: **on/off** (lamps, stoves, TVs), **open/closed** (fridges, doors, closets, chests), **lit/extinguished** (lanterns), plus **color/material recolors** as variants. Examples: [Pixel Art Furniture Pack](https://sierrassets.itch.io/pixel-art-furniture-pack) (520+ sprites; stoves ship on/off AND open/closed simultaneously — states multiply), [Pixel Home Bundle](https://egale-core-studio.itch.io/pixel-home-bundle) (TV with off + multiple "on-screen" states, lamps on/off), [PixelMeadow Furniture Set](https://pixelmeadow.itch.io/pixelmeadow-furniture-set-wood) (doors open/closed, lanterns lit/unlit).
- Stardew Valley's furniture format ([Modding:Furniture wiki](https://stardewvalleywiki.com/Modding:Furniture), [CP furniture tutorial](https://stardewmodding.wiki.gg/wiki/Tutorial:_Making_Custom_Furniture_With_CP)) is the canonical cozy-game data model: each furniture item = index into a tilesheet; the default sprite sits at the index and additional sprites lie **to the right of it** for "rotations, light on/off, or other reasons." Rotations come in **1, 2, or 4** (front / front+side / all four facings). Furniture also declares a **display size** (sprite tiles) separate from a **bounding box** (floor collision tiles, anchored bottom-left) — the sprite is bigger than its footprint.
- Broken/damaged states are common for machines/props in game packs but are just another semantic state, not a separate system.

**B. Interaction/feedback states** (hover/focus/pressed/disabled — NOT baked as art in modern practice; applied at runtime):
- The web already standardizes these as CSS pseudo-classes — [:hover, :focus, :active, :disabled](https://developer.mozilla.org/en-US/docs/Web/CSS/Pseudo-classes) ([:active](https://developer.mozilla.org/en-US/docs/Web/CSS/:active)) — i.e., the canonical interaction-state set is **idle / hover / focus / active(pressed) / disabled**, and it's layered on top of whatever semantic state the element is in.
- Point-and-click convention ([Adventure Creator forums](https://adventurecreator.org/forum/discussion/8523/is-a-one-click-streamlined-cursor-interaction-possible-that-avoids-choosing-look-use-talk-to), [EgoVenture hotspot docs](https://github.com/deep-entertainment/egoventure-docs/blob/develop/docs/hotspots.md), [Echoes of Somewhere UI writeup](https://echoesofsomewhere.com/2023/06/12/ui-systems/)): interactivity is signaled by **cursor change per verb** + optional **hover label** + optional **outline/glow highlight**, plus a "highlight all hotspots" key that overlays markers on every interactable. None of this is per-object art — it's engine-side treatment (outline shader, tint, cursor swap).

**Extracted standard state set a furniture/object asset should ship:**
- `idle` (required — the anchor)
- semantic states as applicable: `on/off`, `open/closed`, `broken` (optional), `active-loop` (short idle animation for "alive" machines: flicker, hum, screen scroll)
- **transitions** between semantic states (open→close is a 2–6 frame anim, not a crossfade) — packs that ship only endpoint states force snapping
- **variants** (recolor/material) as a separate axis from states
- Hover/pressed/disabled: DO NOT bake; deliver as runtime treatment (glow, scale, tint, outline). Exception: pixel-art games sometimes ship a 1px-outline "highlight" duplicate, but shader/filter outlines have largely replaced that.

## 2. Sprite formats, pivots, 9-slice, attachment points

- **State sheets vs strips**: dominant practice is **one sheet per object with tagged regions**, not per-state files. Aseprite's tag system is the de facto authoring convention: tags name frame ranges ("open", "burn"), exported via `--list-tags` into JSON `meta.frameTags` `{name, from, to, direction}` ([Aseprite CLI docs](https://www.aseprite.org/docs/cli/), [community thread on JSON format](https://community.aseprite.org/t/sprite-sheet-data-format-improvements-frames-in-exported-json-are-not-very-convenient-to-use/10158), [peachy LÖVE loader README](https://github.com/josh-perry/peachy/blob/master/README.md) — loaders require ≥1 tag; json-array format preferred over hash). Stardew instead uses positional convention (fixed-size cells right of the base index) — simpler but brittle; tag-based JSON is the better model to adopt.
- **Pivot/origin**: for objects sitting in a world, the convention is **bottom-center pivot** so y-sorting and "sits on the ground" placement are trivial — Unity explicitly supports sorting by pivot instead of center for this ([Unity 2D renderer sorting](https://docs.unity3d.com/6000.2/Documentation/Manual/2d-renderer-sorting.html), [sort-point docs](https://docs.unity3d.com/6000.1/Documentation/Manual/sprite/renderer/set-sort-point-sprite.html), [Godot proposal to add bottom-center pivot preset](https://github.com/godotengine/godot-proposals/issues/9222), [pivot-vs-center sorting bug writeup](https://bugnet.io/blog/how-to-fix-unity-sprite-sort-point-pivot-vs-center)).
- **9-slice**: standard for resizable panels/counters/shelves — 4 fixed corners, 4 single-axis edges, stretch/tile center ([Wikipedia](https://en.wikipedia.org/wiki/9-slice_scaling), [Unity 9-slicing manual](https://docs.unity3d.com/6000.4/Documentation/Manual/sprite/9-slice/9-slicing.html)). Caveat: frameworks disagree on the spec — Unity wants border widths, Phaser wants the inner rect ([TexturePacker 9-scale-borders KB](https://www.codeandweb.com/texturepacker/knowledgebase/nine-scale-borders)) — so store `center` rect + derive. Relevant mostly for UI-like furniture (counters, shelving, signage), not organic props.
- **Attachment points ("where the cat sits")**: two established encodings. (a) **Aseprite slices** — named rects per frame with `bounds`, optional 9-patch `center`, and `pivot`, exported in JSON `meta.slices` ([Aseprite slices docs](https://www.aseprite.org/docs/slices/), [docs/slices.md](https://github.com/aseprite/docs/blob/main/slices.md)) — this single mechanism covers 9-slice AND named anchor points in one authoring tool. (b) Game-data offsets, e.g. Stardew's seat tiles/player offsets defined in furniture data, which is fiddly enough that a whole [Furniture Framework mod](https://www.nexusmods.com/stardewvalley/mods/23458) exists to declare seats properly ([sitting tutorial](https://stardewmodding.wiki.gg/wiki/Tutorial:_Adding_Sitting_to_Custom_Map_Chairs)). Adopt (a): named slice = named socket.
- **Spine/DragonBones for objects**: used when props deform (bouncy chest lid, swinging sign) — skeleton + swappable **skins** (same rig, different texture sets — a direct analogue of assetfarmer variants) and named **attachments** ([GameMaker Spine intro](https://gamemaker.io/en/help/articles/spine-an-introduction-to-skeletal-animation), [Felgo Spine skins doc](https://felgo.com/doc/how-to-add-spine-animations-to-your-felgo-game/)). Verdict for an AI-raster pipeline: overkill; frame-based states + runtime transforms cover furniture. The reusable *idea* is skins-as-variants and named attachments.

## 3. Feedback animation ("juice") conventions

- Core doctrine (from the "Juice it or lose it" lineage): juice = abundant non-functional feedback; a juicy element "bounces, wiggles, squirts and makes a little noise when touched" — response to minimal input ([GameJuice library](https://gamejuice.co.uk/browse), [Brad Woods' juice notes](https://garden.bradwoods.io/notes/design/juice), [Design Lab on game juice](https://thedesignlab.blog/2025/01/06/making-gameplay-irresistibly-satisfying-using-game-juice/)).
- Grounded in Disney's squash & stretch: deform on impact, **preserve volume** (wider = shorter) so the eye reads mass ([hackread Juice Factor](https://hackread.com/the-juice-factor-designing-game-feel/)).
- Conventional per-interaction vocabulary: **hover** = pulse/glow/slight scale-up + cursor change; **press** = squash (scale y down, x up); **release/interact** = stretch overshoot + elastic settle, particle puff, sound; **disabled** = desaturate/no response; **invalid click** = horizontal shake/wobble. Every UI element treated as a feedback surface ([Design Lab](https://thedesignlab.blog/2025/01/06/making-gameplay-irresistibly-satisfying-using-game-juice/), [GameAnalytics juice guide](https://www.gameanalytics.com/blog/squeezing-more-juice-out-of-your-game-design)). The same vocabulary is now explicitly ported to websites ([valdemird: Game feel on the web](https://valdemird.com/blog/game-feel-on-the-web/) — squash/shake/juice with CSS/JS; 403s to fetchers but the search abstract confirms scope).
- Key implication: **juice is transform/shader-space, not sprite-space** — scale, skew, tint, glow applied to the whole quad. GSAP does this natively (scale with transformOrigin at the bottom-center pivot = free squash). Assets only need to ship art for states the runtime *can't* synthesize.

## 4. How engines/web runtimes consume these

- **Aseprite JSON** (json-array + frameTags + slices) is directly consumed by LÖVE/Godot/Unity importers and easy to consume from JS ([Aseprite CLI](https://www.aseprite.org/docs/cli/), [ggez aseprite parser](https://github.com/ggez/aseprite/blob/master/README.md)).
- **TexturePacker-style atlas JSON** is the lingua franca for web runtimes (PixiJS/Phaser): per-frame `frame {x,y,w,h}`, `rotated`, `trimmed`, `spriteSourceSize`, `sourceSize`, `pivot` (normalized 0–1, default 0.5/0.5) ([custom exporter docs](https://www.codeandweb.com/texturepacker/documentation/custom-exporter), [Phaser pivot issue](https://github.com/photonstorm/phaser/issues/3288), [free-tex-packer](https://github.com/odrick/free-tex-packer)). Trimming matters: `spriteSourceSize` offsets let you crop transparent padding while preserving registration — exactly the property assetfarmer's canvas-lock already guarantees at generation time.

## Recommendations for assetfarmer (mapping to the anchor model)

**Objects = anchor + state grid.** The character model generalizes almost unchanged:
1. **Anchor = `idle` state**, canvas-locked, pivot at bottom-center. Saved identity per object.
2. **Manifest per object** (JSON): `states: {on, off, open, closed, broken…}` each mapping to frames/tags; `transitions: {open→closed: [frames]}`; `variants: [recolors]` as a separate axis (Spine-skin analogue); `sockets: [{name:"seat", x, y}]` named anchor points (Aseprite-slice analogue) authored once on the anchor and inherited by all states because canvas-lock guarantees registration; optional `nineSlice: {center rect}` for stretchables.
3. **Generation prompts**: same tiled-grid trick — "same object, change only: door open" — states are *easier* than character poses because silhouette barely moves.
4. **Don't generate hover/pressed/disabled art.** Emit a juice recipe instead (per-object or per-class): hover = glow+2% scale, press = squash 0.92y/1.06x from bottom-center pivot, invalid = shake. On the GSAP site these are timeline snippets keyed to the pivot; in GPU Cats they're shader/transform params. Baked-state art only for things transforms can't fake (light spill when a lamp turns on — that IS the `on` state).
5. **Export dual-target**: Aseprite-convention JSON (frameTags + slices) as source of truth → trivially transformed to TexturePacker-style atlas JSON for Pixi/Phaser/web.

**Backgrounds**: parallax practice is 3–8 layers, canonically **foreground / midground / background / sky-static** ([GameMaker parallax blog](https://gamemaker.io/en/blog/creating-depth-and-immersion-parallax), [Ludolib 2D parallax](https://ludolib.net/en/game-design--and--art/art-styles/2d-parallax)); packs sell day/night as full-layer recolor variants. Anchor-model mapping: the approved **full composed scene is the anchor**; layers are derived cuts (generate scene → segment/outpaint into layers with overdraw behind occluders); day/night = "change only lighting/palette" edit passes against the anchor, which is the same identity-preservation problem as character poses; per-floor consistency = one anchor per floor referencing a shared style anchor. Layer manifest: `layers: [{name, depth, scrollFactor, loopable}]`, `variants: [day, night]` at the scene level so all layers re-derive together (per-layer independent regeneration breaks seams — the "layers must not clash in style" failure mode noted in parallax art guidance).

Sources: [Pixel Art Furniture Pack](https://sierrassets.itch.io/pixel-art-furniture-pack) · [Pixel Home Bundle](https://egale-core-studio.itch.io/pixel-home-bundle) · [PixelMeadow Furniture](https://pixelmeadow.itch.io/pixelmeadow-furniture-set-wood) · [Stardew Modding:Furniture](https://stardewvalleywiki.com/Modding:Furniture) · [Stardew CP furniture tutorial](https://stardewmodding.wiki.gg/wiki/Tutorial:_Making_Custom_Furniture_With_CP) · [Stardew sitting tutorial](https://stardewmodding.wiki.gg/wiki/Tutorial:_Adding_Sitting_to_Custom_Map_Chairs) · [Furniture Framework](https://www.nexusmods.com/stardewvalley/mods/23458) · [MDN pseudo-classes](https://developer.mozilla.org/en-US/docs/Web/CSS/Pseudo-classes) · [MDN :active](https://developer.mozilla.org/en-US/docs/Web/CSS/:active) · [EgoVenture hotspots](https://github.com/deep-entertainment/egoventure-docs/blob/develop/docs/hotspots.md) · [Echoes of Somewhere UI](https://echoesofsomewhere.com/2023/06/12/ui-systems/) · [Adventure Creator forum](https://adventurecreator.org/forum/discussion/8523/is-a-one-click-streamlined-cursor-interaction-possible-that-avoids-choosing-look-use-talk-to) · [Aseprite CLI docs](https://www.aseprite.org/docs/cli/) · [Aseprite slices docs](https://www.aseprite.org/docs/slices/) · [aseprite/docs slices.md](https://github.com/aseprite/docs/blob/main/slices.md) · [Aseprite JSON format thread](https://community.aseprite.org/t/sprite-sheet-data-format-improvements-frames-in-exported-json-are-not-very-convenient-to-use/10158) · [peachy loader](https://github.com/josh-perry/peachy/blob/master/README.md) · [ggez/aseprite](https://github.com/ggez/aseprite/blob/master/README.md) · [Wikipedia 9-slice](https://en.wikipedia.org/wiki/9-slice_scaling) · [Unity 9-slicing](https://docs.unity3d.com/6000.4/Documentation/Manual/sprite/9-slice/9-slicing.html) · [TexturePacker 9-scale borders](https://www.codeandweb.com/texturepacker/knowledgebase/nine-scale-borders) · [TexturePacker custom exporter](https://www.codeandweb.com/texturepacker/documentation/custom-exporter) · [Phaser pivot issue](https://github.com/photonstorm/phaser/issues/3288) · [free-tex-packer](https://github.com/odrick/free-tex-packer) · [Unity 2D sorting](https://docs.unity3d.com/6000.2/Documentation/Manual/2d-renderer-sorting.html) · [Unity sort point](https://docs.unity3d.com/6000.1/Documentation/Manual/sprite/renderer/set-sort-point-sprite.html) · [Godot pivot proposal](https://github.com/godotengine/godot-proposals/issues/9222) · [bugnet pivot sorting](https://bugnet.io/blog/how-to-fix-unity-sprite-sort-point-pivot-vs-center) · [GameMaker Spine intro](https://gamemaker.io/en/help/articles/spine-an-introduction-to-skeletal-animation) · [Felgo Spine skins](https://felgo.com/doc/how-to-add-spine-animations-to-your-felgo-game/) · [GameJuice](https://gamejuice.co.uk/browse) · [Brad Woods juice](https://garden.bradwoods.io/notes/design/juice) · [Design Lab game juice](https://thedesignlab.blog/2025/01/06/making-gameplay-irresistibly-satisfying-using-game-juice/) · [hackread Juice Factor](https://hackread.com/the-juice-factor-designing-game-feel/) · [GameAnalytics juice](https://www.gameanalytics.com/blog/squeezing-more-juice-out-of-your-game-design) · [valdemird game feel on the web](https://valdemird.com/blog/game-feel-on-the-web/) · [GameMaker parallax](https://gamemaker.io/en/blog/creating-depth-and-immersion-parallax) · [Ludolib 2D parallax](https://ludolib.net/en/game-design--and--art/art-styles/2d-parallax)

---

# Research: Environment Systems

## ENVIRONMENT/BACKGROUND ASSET RESEARCH — findings

### 1. Parallax scene conventions (web/2D games)

**Layer counts.** Consensus across engine docs and tutorials: 2 layers is minimum viable, **3–4 is the sweet spot**, 5+ is diminishing returns except for showcase scenes ([GameMaker parallax blog](https://gamemaker.io/en/blog/creating-depth-and-immersion-parallax), [Ludolib 2D Parallax](https://ludolib.net/en/game-design--and--art/art-styles/2d-parallax)). Commercial itch.io packs ship anywhere from 2 to 7 layers; 4–6 is the modal count ([RavenTale](https://raventale.itch.io/parallax-background), [Admurin Caves](https://admurin.itch.io/parallax-backgrounds-caves), [Free Game Assets](https://free-game-assets.itch.io/free-parallax-2d-backgrounds)).

**Canonical naming** (near-universal): `sky/static` → `background` (far: distant mountains, skyline) → `midground` (behind-play dressing) → `playfield/gameplay` → `foreground` (in front of player). Some kits add `far-background`/`near-background` splits.

**Speed ratios.** Expressed as a scroll multiplier vs camera: sky 0.01–0.05, far background 0.1–0.3, near background/midground 0.4–0.8, gameplay 1.0, foreground 1.2–1.5 (moves *faster* than camera because it's nearer). Depth = monotonically increasing multiplier; behind-play layers <1, in-front >1 ([GameMaker blog](https://gamemaker.io/en/blog/creating-depth-and-immersion-parallax), [Godot Parallax2D guide](https://yelzkizi.org/creating-parallax-effect-with-godot-parallax2d-setup-infinite-backgrounds-and-common-fixes/)).

**Storage/manifest.** De facto standard is **one transparent PNG per layer, full canvas size, all same dimensions** (so layer N composites over layer N+1 with zero offset math), plus often a flattened composite PNG and sometimes the source PSD. Layers meant to scroll horizontally are made **seamlessly tileable on X**. Engines then attach the speed ratio in scene config, not in the asset (Godot `Parallax2D.scroll_scale`, Unity per-layer script multiplier). There is no widely-adopted cross-engine manifest format — packs rely on filename ordering (`layer_0.png`…`layer_5.png` or `sky/far/mid/near/fg`). This is a gap assetfarmer can own: a `scene.json` manifest per scene (layer order, depth multiplier, tileable axis, anchor Y-horizon) would be *more* structured than industry norm and trivially consumable by both GSAP (scrub `x` by `scrollY * ratio`) and a game engine.

**Cutting a painted plate into layers.** The standard 2.5D workflow: cut major planes first, and **immediately inpaint the occluded region behind each extracted plane** so parallax motion never reveals holes; 4–8 planes is the recommended band ([Image to Layers / animator prep](https://www.imagetolayers.com/solutions/animator-prep), [Pat David 2.5D parallax tutorial](https://patdavid.net/2014/02/25d-parallax-animated-photo-tutorial/), [DEV: AI layer split](https://dev.to/aivideotool/ai-layer-split-extract-5-game-ready-assets-fast-h4l)). Key implication: **generating layers separately from the start beats cutting a finished plate**, because cut-then-inpaint is where quality dies. Best AI-native approach: generate the full painted plate for approval (that's the anchor), then generate each layer as its own full-canvas image *conditioned on the plate* ("render only the far mountains from this scene, everything else transparent/magenta"), which fits assetfarmer's magenta-key pipeline exactly.

### 2. Modular kits vs painted plates

- **Modular kits** ("LEGO for environments" — snap-together wall/floor/prop modules on a grid): win when you need **many rooms/levels from one style**, regular structural repetition (buildings, corridors, ship interiors), and layout that changes during design. Standard discipline: agree a grid unit, build the smallest reusable set, use trim/tileable textures, break up repetition with unique "hero" props and decals ([Level Design Book: Environment Art](https://book.leveldesignbook.com/process/env-art), [Lugher3D modular workflow](https://www.lugher3d.com/modular-environment-workflow-3d-build-faster-stay-consistent-ship-cleaner/), [Beyond Extent: balancing modularity and uniqueness](https://www.beyondextent.com/articles/balancing-modularity-and-uniqueness-in-environment-art)).
- **Single painted plates**: win for **one-off, high-composition scenes** — vistas, title/menu backdrops, story moments, portfolio dioramas — where repetition is fatal and camera coverage is fixed. Cost: every variant/change is a repaint.
- **Industry answer is hybrid**: painted (or tiled) large surfaces + modular structure + unique hero props ([80.lv tileable textures](https://80.lv/articles/using-tileable-textures-in-game-environments)).
- **Mapping to assetfarmer**: the GSAP portfolio (fixed camera per scene, hero composition) → painted-plate-in-layers per scene. GPU Cats (many rooms/floors) → a **kit identity**: one approved "style anchor sheet" of modules (wall, floor, door frame, console…) generated on a shared grid cell size, then scenes assembled from kit pieces. Per-floor consistency = every floor's kit derives from the same anchor sheet via edit-with-reference, changing only the theme delta.

### 3. Scene variants (day/night, seasons, damaged/clean)

**Traditional studio practice** (for grounding): variants are kept consistent by (a) sharing linework/geometry and only redoing the color/light pass, (b) palette-swapping tilesheets (Stardew-style seasonal tilesheets; tiles swap only within the same sheet — [Nexus seasonal tilesheet mods](https://www.nexusmods.com/stardewvalley/mods/30675)), or (c) not making art variants at all and using runtime tinting (see §4).

**AI techniques, ranked by structure preservation:**

1. **Instruction-edit with the original as input (the current winner, 2025–26).** FLUX.1 Kontext, GPT-Image edit, Gemini/Nano-Banana, Seedream: "turn this scene into night" against the approved image; these models explicitly market composition/lighting/perspective preservation across day↔night, summer↔winter, clear↔storm ([Black Forest Labs Kontext](https://bfl.ai/models/flux-kontext), [Kontext paper](https://arxiv.org/html/2506.15742v2), [Together.ai on Kontext consistency without fine-tuning](https://www.together.ai/blog/flux-1-kontext), [Runware Kontext writeup](https://runware.ai/blog/introducing-flux1-kontext-instruction-based-image-editing-with-ai)). This is the direct generalization of assetfarmer's character anchor: **anchor image + prompt-delta edit**, same as "change only the pose" but "change only the lighting/season."
2. **Real production workflow writeup — Scenario's reskinning pipeline** ([Scenario blog](https://www.scenario.com/blog/reskin-game-assets-ai-isometric-art)): base asset → edit model (Kontext/GPT-Image/Seedream) with prompts containing explicit **"keep" clauses** ("keep window layout and roofline"); or img2img + **ControlNet structure lock**; batch all variants with **identical model + identical influence settings** so a whole set stays cohesive. They demo exactly the target case: "fantasy house in three seasons." The "keep clause" pattern is directly portable to assetfarmer prompts.
3. **ControlNet/structure conditioning**: extract depth + canny from the anchor, regenerate freely with a new lighting prompt; combining canny AND depth retains the most structure; rule of thumb: *ControlNet owns structure, prompt owns lighting/vibe* ([WaveSpeed ControlNet guide](https://wavespeed.ai/blog/posts/blog-z-image-turbo-controlnet-guide/), [MonAI depth/canny](https://wiki.monai.art/en/tutorials/controlnet_depth)). Useful when the edit model drifts; requires an SD/Flux stack rather than gpt-image.
4. **Region inpainting**: mask only sky + windows + light sources, regenerate those; guarantees untouched pixels elsewhere. Best for *damaged/clean* variants (mask the damage zones) where global relight isn't wanted.
5. **Seed + prompt-delta**: same seed/params, tweak prompt tokens ("noon" → "midnight") ([getimg seed guide](https://getimg.ai/guides/guide-to-seed-parameter-in-stable-diffusion), [Aituts](https://aituts.com/stable-diffusion-seed/)). Weakest guarantee — layout similarity, not identity — and unavailable on gpt-image (no seed control). Treat as legacy technique; edit-with-reference has superseded it.
6. **Composed pipelines**: Segmind ships a packaged "AI Day-Night Changer" pixelflow (auto prompt-from-image → structured edit) ([Segmind template](https://www.segmind.com/pixelflows/ai-day-night-changer)).

**Key variant-consistency rules extracted from all of the above**: always edit from the *same* anchor (never variant-of-variant — drift compounds); pin the model + settings for the whole variant set; state what to keep explicitly, not only what to change; generate variants **per layer, not on the flattened composite**, so parallax layer boundaries stay aligned across variants.

### 4. Lighting-pass separation (the cheap alternative)

Long-established 2D practice: keep **one base plate** and apply lighting as runtime overlays instead of new art:

- **Multiply layer** (dark blue-purple wash) = night; **screen/add layers** = light pools around lamps/windows; a 0.5-gray multiply lightmap can both darken and lighten from one texture ([GameMaker blend-mode guide](https://manual.gamemaker.io/lts/en/Additional_Information/Guide_To_Using_Blendmodes.htm), [Gleaner Heights 2D lighting devlog](http://gleanerheights.blogspot.com/2017/05/lighting-in-2d-games-shader-glsl.html), [DeviantArt day→night painting tutorial](https://www.deviantart.com/annewipf/journal/HOW-TO-CREATE-A-NIGHT-FROM-DAY-SCENE-596112490) — same multiply/screen recipe artists use in Photoshop).
- Stardew Valley and its mod ecosystem show the production pattern at scale: **ambient color tint interpolated over time** + per-lamp light sprites + seasonal tilesheet swaps only where tint can't fake it ([Ambient Light mod](https://www.nexusmods.com/stardewvalley/mods/4639), [Dynamic Night Time](https://www.nexusmods.com/stardewvalley/mods/2072)).
- On the web this is nearly free: a full-canvas tint div with `mix-blend-mode: multiply` + per-lamp radial-gradient divs with `mix-blend-mode: screen`, all tweened by GSAP — smooth *animated* day↔night transitions, impossible with baked variant plates.
- **AI hybrid**: IC-Light ("Imposing Consistent Light") relights an image via diffusion with foreground/background-conditioned models and is consistent enough that its outputs merge like normal maps — i.e., AI can *author* the light pass itself ([lllyasviel/IC-Light](https://github.com/lllyasviel/IC-Light), [IC-Light V2 Flux guide](https://apatero.com/blog/ic-light-v2-flux-complete-relighting-guide-2025)). A practical assetfarmer trick: generate the night variant via edit-with-reference (§3), then **compute `night / day` per pixel to extract a reusable multiply map**, giving both a baked variant AND an animatable overlay from one generation.

**When each wins**: overlays win for *continuous/animated* states (time-of-day cycles, hover glow, mood shifts) and cost ~0 extra generations; regenerated variants win when the variant changes *content*, not just light — snow cover, foliage, damage, lit interior windows with visible rooms, different props. Studios use both: tint for the cycle, art swaps for content deltas.

### Interactable OBJECTS (generalizing the character anchor)

Convention from sprite practice: an object = a small **state machine of sprites** — `door_closed / door_opening_1..n / door_open`, `lamp_off / lamp_on` — one uniquely-named state per frame set, collision/solidity driven by the same state variable ([Tuts+ doors and locks](https://code.tutsplus.com/how-to-code-doors-and-locks--cms-20333t), [Lazy Foo state machines](https://lazyfoo.net/articles/article06/index.php)). Hover/click feedback is conventionally **not baked into art**: it's a runtime outline shader, brightness/tint bump, or scale pulse, so any object gets it for free. So an object identity = anchor frame + **enumerated named states** (each generated via the character-style grid: "change only the state: door now open"), canvas-locked like characters so states swap in place with zero repositioning — this is exactly why canvas-lock matters even more for objects than characters (a lamp that shifts 2px when toggled reads as a bug). Emissive states (lamp on, console active) should additionally emit a **screen-blend glow overlay layer** rather than baking glow into the sprite, so the glow can animate/pulse at runtime.

### What a SCENE IDENTITY should persist (synthesis)

Mirroring the character anchor, a scene's saved identity should contain:

1. **Master plate** — the single approved flattened composite (the visual anchor; all edits reference it).
2. **Layer stack** — per-layer full-canvas transparent PNGs (magenta-keyed in generation), each *individually approved*, each inpainted-complete behind occluders; ordered manifest with per-layer: name (sky/far/mid/near/fg role), depth/scroll multiplier, tileable axis, blend mode (normal vs screen for glow layers).
3. **Canvas lock** — dimensions, horizon Y, camera/vanishing-point description, grid unit (for kit scenes). Same role as character canvas-lock: every variant and every layer regenerated later must land pixel-compatible.
4. **Structure maps** — depth + edge (canny) maps extracted from the master plate, stored so future variants can be structure-conditioned even on a different model stack.
5. **Style contract** — the prompt that made it, palette (exact hexes), model + settings ID, and explicit **keep-clauses** ("keep window layout, roofline, prop positions") reused verbatim in every variant prompt.
6. **Variant ledger** — named states (`day` is canonical; `night`, `winter`, `damaged` are deltas), each recording: technique used (edit-ref / inpaint-mask / overlay), the prompt-delta, and the rule that **every variant derives from the canonical anchor, never from another variant**.
7. **Light rig** — positions/colors/radii of light sources + a derived multiply/screen overlay pair, so time-of-day can be animated at runtime (GSAP or shader) without any new generation; regeneration reserved for content-level deltas.
8. **Slot map** (bridges objects↔scenes) — named anchor points where interactable objects mount (door at x,y, lamp at x,y), so object state-swaps and scene variants stay independently regenerable.

This makes scene variants the exact analog of animation passes: anchor + "change only the lighting/season/damage, keep everything else," with canvas-lock guaranteeing layer registration forever.

Sources: [GameMaker parallax](https://gamemaker.io/en/blog/creating-depth-and-immersion-parallax) · [Ludolib](https://ludolib.net/en/game-design--and--art/art-styles/2d-parallax) · [Godot Parallax2D](https://yelzkizi.org/creating-parallax-effect-with-godot-parallax2d-setup-infinite-backgrounds-and-common-fixes/) · [itch parallax packs](https://itch.io/game-assets/tag-parallax) · [Level Design Book env art](https://book.leveldesignbook.com/process/env-art) · [Beyond Extent modularity](https://www.beyondextent.com/articles/balancing-modularity-and-uniqueness-in-environment-art) · [80.lv tileables](https://80.lv/articles/using-tileable-textures-in-game-environments) · [Scenario reskin workflow](https://www.scenario.com/blog/reskin-game-assets-ai-isometric-art) · [BFL Flux Kontext](https://bfl.ai/models/flux-kontext) · [Kontext paper](https://arxiv.org/html/2506.15742v2) · [Together.ai Kontext](https://www.together.ai/blog/flux-1-kontext) · [WaveSpeed ControlNet](https://wavespeed.ai/blog/posts/blog-z-image-turbo-controlnet-guide/) · [Segmind day-night pixelflow](https://www.segmind.com/pixelflows/ai-day-night-changer) · [getimg seed guide](https://getimg.ai/guides/guide-to-seed-parameter-in-stable-diffusion) · [IC-Light](https://github.com/lllyasviel/IC-Light) · [GameMaker blend modes](https://manual.gamemaker.io/lts/en/Additional_Information/Guide_To_Using_Blendmodes.htm) · [Gleaner Heights 2D lighting](http://gleanerheights.blogspot.com/2017/05/lighting-in-2d-games-shader-glsl.html) · [Stardew Ambient Light mod](https://www.nexusmods.com/stardewvalley/mods/4639) · [Image to Layers animator prep](https://www.imagetolayers.com/solutions/animator-prep) · [Pat David 2.5D tutorial](https://patdavid.net/2014/02/25d-parallax-animated-photo-tutorial/) · [Tuts+ doors](https://code.tutsplus.com/how-to-code-doors-and-locks--cms-20333t)

---

# Research: AI Consistency

## Findings: Consistency techniques for NON-character assets (2024–2026)

### 1. Object/prop consistency across generations

**Instruction-edit models with native identity preservation are now the production standard** — the same "anchor" pattern assetfarmer uses for characters transfers directly to props:

- **Nano Banana (Gemini 2.5 Flash Image / Nano Banana 2 = Gemini 3.1 Flash Image, Feb 2026)**: because image gen is native to the LLM, it *edits* an input image rather than redrawing it; holds a stable latent "fingerprint" of identity across edits. Nano Banana 2 claims fidelity of **up to 14 objects** simultaneously in one workflow — explicitly objects, not just faces. ([Google prompting guide](https://cloud.google.com/blog/products/ai-machine-learning/ultimate-prompting-guide-for-nano-banana), [consistency guide](https://www.nenobanana.com/blogs/how-nano-banana-maintains-character-consistency-across-edits))
- **FLUX.1 Kontext (BFL, via fal/Replicate/Together)**: preserves "unique characters, objects, or styles across scenes without fine-tuning"; documented prompt discipline is *"change X while keeping everything else the same"* — say what to keep, not just what to change; supports iterative edit chains without drift. ([Together blog](https://www.together.ai/blog/flux-1-kontext), [fal model page](https://fal.ai/models/fal-ai/flux-pro/kontext), [Replicate blog](https://replicate.com/blog/flux-kontext))
- **Seedream 4.0/4.5 (ByteDance)**: up to **10 reference images in, up to 15 consistent images out** in one call ("sequence mode"). Scenario's production writeup shows non-character use: same villa in 8 weather/time conditions preserving architecture; same sneaker in 5 environments; same scene under 7 lighting treatments "maintaining all scene elements and camera angle." This is the closest thing to a batch "state matrix" generator. ([Scenario sequence-mode use cases](https://www.scenario.com/blog/seedream-sequence-mode-use-cases), [Seedream 4.0 paper](https://arxiv.org/pdf/2509.20427))

**Multi-view/turnaround for props**: grid/panel-layout prompting ("four-panel reference sheet") is the reliable trick — same as assetfarmer's tiled grids. Scenario does turnarounds via edit-with-prompts + ControlNet; Tripo 3.1 consumes 4 orthographic views (front/left/back/right) to build a 3D mesh — meaning a turnaround sheet doubles as 3D input. Research track: ViewMask-1-to-3 rotates an object by a given angle **while preserving the original background** (training-free, inspired by Adobe Project Turn Style). ([Scenario turnarounds](https://www.scenario.com/blog/generate-character-turnarounds-scenario), [Tripo 3.1](https://www.scenario.com/blog/tripo-31-multi-view-examples-88ebdd2), [ViewMask-1-to-3](https://arxiv.org/pdf/2512.14099))

### 2. Style anchor / "world bible" practices at 100+ asset scale

Consensus across 2025-26 production writeups: **lock the art bible before generating anything** — canvas size, camera angle, palette family, lighting/shadow direction, proportions, material rules, negative prompts, naming convention — plus an **acceptance checklist every asset must pass**. AI is used for divergence (options), humans gate convergence; paintover is a standard pipeline stage, not a failure mode. ([Seeles workflow guide](https://www.seeles.ai/resources/blogs/consistent-ai-game-assets-workflow), [Inkration studio survey](https://inkration.com/ai-art-tools-for-game-studios-in-2026-what-actually-works-for-production/), [Sunstrike](https://sunstrikestudios.com/en/blog/ai-in-game-art/))

**LoRA vs reference-image** split, per the same sources:
- Reference-image editing (Kontext/nano-banana/Seedream) wins for **identity of a specific object** and small asset counts — zero training, instant iteration.
- A trained **style LoRA / custom checkpoint** (Flux-based, typically via Scenario or Civitai) wins for **style at scale** — "style consistency across 200 assets requires careful LoRA training, which is its own discipline." Studios run both: LoRA for the world's look, reference edits for each object's identity. ([Inkration](https://inkration.com/ai-art-tools-for-game-studios-in-2026-what-actually-works-for-production/), [Civitai/indie workflow](https://flowith.io/blog/how-indie-game-studios-use-civitai-custom-ai-art-styles/), [ComfyUI game-asset playbook](https://www.strayspark.studio/blog/comfyui-game-asset-pipeline-indie-2026))
- Shared "style element/block" libraries (Scenario Elements, getimg brand styles) let multiple contributors produce on-style output — the shared-prompt-block equivalent. ([getimg](https://getimg.ai/blog/how-to-generate-images-in-consistent-brand-style-with-ai))

### 3. Tools/repos for environments & props

- **[ali-vilab/In-Context-LoRA](https://github.com/ali-vilab/In-Context-LoRA)** — concatenates related images into one composite so the DiT learns cross-set consistency; 10 pretrained task LoRAs (visual identity, storyboard, product design). Same core idea as assetfarmer's tiled-grid trick, formalized.
- **[akatz-ai/ComfyUI-Depthflow-Nodes](https://github.com/akatz-ai/ComfyUI-Depthflow-Nodes)** — image + depth map → parallax animation (the standard ComfyUI path for turning a single illustration into parallax layers); also [diceyecid/Parallax-Background-Generation](https://github.com/diceyecid/Parallax-Background-Generation) (layered 2D side-scroller backgrounds) and the RunComfy anime **layer-decomposition-to-PSD** workflow for cutting a scene into editable layers. ([RunComfy](https://www.runcomfy.com/comfyui-workflows/see-through-workflow-in-comfyui-anime-layer-decomposition-psd))
- **Scenario** is the commercial pipeline most aligned with this problem (custom models + Seedream sequence mode + retexturing for cohesive asset sets). ([Scenario retexturing](https://www.scenario.com/blog/scaling-3d-asset-libraries-ai-retexturing))
- Day/night research track: relighting-as-conditional-generation ([Latent Intrinsics](https://arxiv.org/html/2412.00177), [DiLightNet](https://arxiv.org/pdf/2402.11929)) — but in practice Seedream sequence mode / Kontext "same scene at night" edits are what production uses.

### 4. Inpainting-based state changes — reliability ranking

- **CAUTION on gpt-image-1 (relevant: assetfarmer's current backend)**: mask-based edits are documented by multiple OpenAI community threads to **regenerate the ENTIRE image**, not just the masked region — OpenAI's own docs describe it as "soft mask with total image recreation," and `input_fidelity`+mask has an open bug (falls back to dall-e-2). Pixel-perfect region preservation is NOT guaranteed. ([thread 1](https://community.openai.com/t/dall-e-gpt-image-1-edits-entire-image-instead-of-only-masked-area/1271182), [thread 2](https://community.openai.com/t/image-editing-inpainting-with-a-mask-for-gpt-image-1-replaces-the-entire-image/1244275), [docs complaint](https://community.openai.com/t/recommend-updating-gpt-image-1-masking-documentation/1262190)). GPT Image 1.5 Edit improves this (mask inpainting + `input_fidelity: high` "preserves fine details in unmasked regions reliably" per fal's 2026 tools roundup), but the safest pattern with any gpt-image model is **composite mechanically**: generate the changed region, then paste the original pixels back outside the state-region in code.
- **Most reliable region edits today**: (a) **Nano Banana Pro Inpaint** — "everything outside the mask is protected with pixel-level precision," context-aware blending ([Higgsfield](https://higgsfield.ai/blog/Top-Editing-Tool-in-2025-Nano-Banana-Pro-Inpaint)); (b) **FLUX Fill / Kontext** for mask-free instruction edits; (c) mask best practice everywhere: white=edit black=keep grayscale, 1-3px feathered edge ([fal tools guide](https://fal.ai/learn/tools/ai-image-editing-tools)).

## The 2-3 most reliable consistency mechanisms (evidence-backed)

1. **Anchor + instruction-edit ("change only X, keep everything else")** — one approved master image per object; every state (lamp on/off, door open/closed, hover glow) is an *edit of the anchor*, never a fresh generation, via Kontext/nano-banana/Seedream edit endpoints. This is the same mechanism as assetfarmer's character anchor and is the single best-evidenced technique (BFL/Together/Google all document it as the intended usage). For guaranteed pixel stability at runtime, belt-and-suspenders: **programmatic composite** — keep original pixels everywhere outside the state region, since only the state region should ever differ between `lamp_on.png`/`lamp_off.png` (also gives free cross-fade/diff-based hover effects).
2. **Batch/grid co-generation** — generating all states or views *in one image/one call* (tiled grid, sequence mode, IC-LoRA concatenation) forces the model to keep identity because inconsistency is visible within a single canvas. Evidence: Seedream sequence mode's villa-in-8-conditions and scene-under-7-lightings results; IC-LoRA's whole design premise; assetfarmer's own grid cells. For backgrounds this means: generate day+night (or per-floor set) as one multi-panel output, then split.
3. **Style anchor separate from identity anchor** — a locked "world bible" (palette hexes, lighting direction, camera, material language, negative prompts) injected as a shared prompt block + 1-3 style reference images into *every* generation; upgrade to a trained style LoRA only past ~100+ assets. Evidence: uniform across studio writeups (Seeles, Inkration, Sunstrike, Civitai indie workflows) — reference-first for identity, bible/LoRA for style, human acceptance checklist as gate.

**Mapping to assetfarmer**: (a) Objects = character anchor model verbatim, plus canvas-lock is *more* important (state swaps must be pixel-registered for hover/click) — enforce via composite-back, not model trust; (b) Backgrounds = one master scene as anchor → parallax layers via depth decomposition (Depthflow/layer-decomposition PSD workflow) → variants (night, per-floor) as whole-scene instruction edits of the master or one-call sequence batches, with the world-bible block keeping cross-scene coherence.

Sources: [Google nano-banana prompting guide](https://cloud.google.com/blog/products/ai-machine-learning/ultimate-prompting-guide-for-nano-banana) · [Together on Kontext](https://www.together.ai/blog/flux-1-kontext) · [fal Kontext](https://fal.ai/models/fal-ai/flux-pro/kontext) · [Replicate Kontext](https://replicate.com/blog/flux-kontext) · [Scenario Seedream sequence mode](https://www.scenario.com/blog/seedream-sequence-mode-use-cases) · [Seedream 4.0 paper](https://arxiv.org/pdf/2509.20427) · [Scenario turnarounds](https://www.scenario.com/blog/generate-character-turnarounds-scenario) · [Tripo 3.1](https://www.scenario.com/blog/tripo-31-multi-view-examples-88ebdd2) · [ViewMask-1-to-3](https://arxiv.org/pdf/2512.14099) · [In-Context-LoRA](https://github.com/ali-vilab/In-Context-LoRA) · [ComfyUI-Depthflow-Nodes](https://github.com/akatz-ai/ComfyUI-Depthflow-Nodes) · [RunComfy layer decomposition](https://www.runcomfy.com/comfyui-workflows/see-through-workflow-in-comfyui-anime-layer-decomposition-psd) · [Inkration studio survey](https://inkration.com/ai-art-tools-for-game-studios-in-2026-what-actually-works-for-production/) · [Seeles workflow](https://www.seeles.ai/resources/blogs/consistent-ai-game-assets-workflow) · [Civitai indie workflows](https://flowith.io/blog/how-indie-game-studios-use-civitai-custom-ai-art-styles/) · [getimg brand styles](https://getimg.ai/blog/how-to-generate-images-in-consistent-brand-style-with-ai) · [OpenAI community: mask edits regenerate whole image](https://community.openai.com/t/image-editing-inpainting-with-a-mask-for-gpt-image-1-replaces-the-entire-image/1244275) ([also](https://community.openai.com/t/dall-e-gpt-image-1-edits-entire-image-instead-of-only-masked-area/1271182), [docs issue](https://community.openai.com/t/recommend-updating-gpt-image-1-masking-documentation/1262190)) · [fal image-editing tools 2026](https://fal.ai/learn/tools/ai-image-editing-tools) · [Higgsfield nano-banana inpaint](https://higgsfield.ai/blog/Top-Editing-Tool-in-2025-Nano-Banana-Pro-Inpaint) · [Latent Intrinsics relighting](https://arxiv.org/html/2412.00177) · [DiLightNet](https://arxiv.org/pdf/2402.11929)