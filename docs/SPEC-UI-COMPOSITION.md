# Layered UI composition contract

`farmer ui-compose` prevents the common failure where generated interface art
looks correct in isolation but the application independently guesses where to
place titles, seals, buttons, text, and hit targets.

## Single source of truth

The authoring manifest owns:

- canvas size, DPR, and transparent background;
- parent groups and local coordinate spaces;
- text-free raster layers, deterministic z-order, anchors, fit policy, and
  declared intentional overlaps;
- safe zones and live-text slots with minimum font size and line limits;
- visual bounds separately from semantic hit bounds (44px minimum), focus
  expansion, enabled state, labels, roles, and directional neighbors;
- every visible state and its layer/content/interaction overrides.

Schema 2 adds a typed `component_tree` for runtime layout. Schema 1 remains
accepted for existing raster-only compositions. The seven node types are
`raster`, `absolute`, `flex`, `scroll`, `repeater`, `text`, and `control`.
Every node has a unique `id`, nested `children`, resolved `parent`, explicit
width/height sizing (`fixed`, `min`, `max`, `intrinsic`, `fill`, or `auto`),
`overflow`, `clip`, `visible`, and `positioning`. A node may bind live data with
`binding` and gate itself with `visible_when`; controls may additionally use
normalized `{path, ...predicate}` `enabled_when` and `selected_when` fields so
availability and selection derive from live model truth. `states.<state>.components`
deep-merges per-state component overrides before compilation; `breakpoints`
carry min/max viewport width and component override maps.

For fixed game panels, an optional authored `render_plan` selects the typed
text/control components and declares exactly one bounded repeat slot. The
compiler then emits a state-resolved `render_plan` as the runtime-authoritative
contract. It contains a fixed canvas, named HUD socket/attachment anchor,
safe-edge result, ordered raster/text/clip/repeat draw operations, exact text
rectangles and styles, semantic controls with separate visual/hit/focus rects
and directional navigation, declarative predicates, and hashes. A host executes
these coordinates directly; it must not reconstruct flex, Yoga, intrinsic, or
scroll layout from the authoring tree.

The repeat plan has one origin, stride, capacity, clip, and local template.
Its template carries hashed raster art, exact item text slots, and one semantic
item control. The declared raster layer count must equal capacity and every
layer must follow the compiled origin/stride. This keeps the maximum mounted
item count explicit and prevents per-row geometry drift.

Typed nodes should reference legacy authoring geometry instead of copying it:
`content_slot` derives live-copy bounds, `hit_target` derives semantic control
bounds, and raster `layer` or a layer-backed `visual_layer` derives art bounds.
References resolve after state overrides and emit parent-local `rect` plus fixed
resolved sizing. An explicit duplicate rect or fixed size is allowed only when
it exactly matches the state-derived geometry; drift is a compiler error.

Runtime-visible style is data, never a host-side guess. Every emitted node has
normalized RGBA `color`, `font_size`, `font_weight`, `text_align`, `max_lines`,
and `text_overflow`. Raster nodes name `asset` or legacy `layer`. Controls name
their semantic `role`, `label`, `action`, `visual_layer`, `enabled`, `selected`,
and interaction state. Accessibility `label` is not visible copy: icon-only
controls need no text child, while labeled hardware must contain an explicit
text child. Bindings supplied
as strings are normalized to `{ "path": "..." }`; label/action may themselves
be binding objects.

A repeater requires a data `binding`, `item_key`, positive `max_items`, and an
object `item_template`. The emitted `item_template` is a fully normalized
nested node. Its nodes also appear in the top-level flat `components` array,
carry `template_owner`, and are not ordinary repeater `children`; the repeater
record exposes `template_component` for runtimes that consume only the flat
index.

`ui-compose --all-states` resolves the default plus every declared state. It
emits assembled previews, layer/safe/hit overlays, occlusion heatmaps,
verification sheets, an all-state contact sheet, validation JSON, and a
runtime layout for each state. The complete bundle directory publishes only
after the entire state set passes. A failed run leaves every byte of the
current bundle untouched and records its rejected staging directory beside the
failure report. On success, the previous directory becomes `<out>.last-good`
before the staged directory is swapped into place.

## Runtime handoff

The product must consume the emitted `runtime-layout-<state>.json` rather than
copying geometry into source code. Each resolved layout includes:

- the SHA-256 of the authoring manifest;
- the authoring manifest path relative to the runtime artifact;
- every referenced asset's SHA-256 and intrinsic size;
- every schema-2 raster's explicit `asset` path, even when authoring used a
  legacy `layer` reference and that layer is hidden/absent in the current state;
- absolute resolved layer, content-slot, focus, and hit rectangles.
- for schema 2, a nested normalized `component_tree`, a preorder flat
  `components` index with parent/child ids, and validated `breakpoints`.
- when authored, a `render_plan` with its own canonical SHA-256. Its
  `draw_ops` are the production drawing order and its `controls` are the
  production interaction geometry; the component tree is validation and
  provenance only for that surface.

An ImageGen screen may be attached as `render_plan.reference` with
`usage: "art_direction_only"` and an exact reference hash. It is not a pixel
golden. A conformance golden may be locked only from the first approved real
offscreen/runtime render.

`runtime-layout-index.json` binds every state file by SHA-256 and includes a
`bundle_sha256` over the canonical compact JSON object
`{"source_manifest_sha256":...,"states":...}` with sorted keys. Runtime loading
must verify the source hash, bundle hash, and each state hash before trusting
derived geometry. Release checks
regenerate with `--compare-runtime-dir` and require byte-for-byte equality.

At startup the product verifies those hashes and fails closed when the
composition is stale or an asset changed. Offscreen/live capture semantics
should expose the manifest SHA used for the frame.

## Hard failures

- unknown state or unknown state override;
- duplicate layer, content-slot, hit-target, or z identity;
- missing asset, stale manifest hash, or changed asset hash;
- canvas/safe-zone containment failure;
- undeclared visible-pixel overlap or colliding hit targets;
- nonuniform resize unless an explicit stretch/nine-slice policy permits it;
- upscale beyond declared policy;
- hit target below its minimum or drifting away from its visual layer;
- focus bounds leaving the canvas;
- neighbor references to an unavailable target;
- live-text minimum below 12px.
- schema-2 duplicate/unknown component identities, malformed bindings or
  breakpoints, missing semantic control fields, or invalid text styles;
- a repeater without a bounded item count, stable item key, or typed template;
- duplicate or missing render-plan component/layer references, zero-sized
  text/clip geometry, non-uniform repeat layers, or a failed safe-edge rule;
- an auto-height container whose visible children are exclusively absolute
  positioned (those descendants cannot contribute intrinsic height).

## Required acceptance loop

1. Generate text-free parts with a solid `#FF00FF` key using native Codex
   ImageGen or the selected provider.
2. Despill/cut out and visually inspect each production part.
3. Author from `templates/ui-composition.json`.
4. Run `ui-compose --all-states`; fix every validation error.
5. Inspect all verification artifacts, including empty/error/disabled/focused
   and long-copy states.
6. Integrate the resolved runtime layouts and verify source/asset hashes.
7. Capture the canonical product runtime at its real viewport and compare it
   with the approved Asset Farmer state. Runtime capture is the final visual
   truth; a component preview is not.

Generated whole-panel mockups remain reference images. Production surfaces are
assembled from separable rasters, live text/data, and semantic interactions.
