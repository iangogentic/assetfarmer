"""Layered UI composition: anchor placement, state overrides, and hard gates."""

from _helpers import REPO  # noqa: F401

import json
import hashlib
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from farmer.ui_compose import compare_runtime_artifacts, compose_all_states, compose_ui


with tempfile.TemporaryDirectory() as raw_tmp:
    root = Path(raw_tmp)
    Image.new("RGBA", (120, 100), (15, 80, 100, 255)).save(root / "base.png")
    plaque = Image.new("RGBA", (50, 20), (0, 0, 0, 0))
    ImageDraw.Draw(plaque).rounded_rectangle([0, 0, 49, 19], 5, fill=(240, 195, 65, 255))
    plaque.save(root / "plaque.png")
    Image.new("RGBA", (20, 20), (210, 55, 35, 255)).save(root / "seal.png")

    manifest = {
        "schema_version": 1, "name": "test-panel",
        "canvas": {"width": 120, "height": 100, "background": [0, 0, 0, 0]},
        "groups": [{"id": "panel", "rect": [0, 0, 120, 100]}],
        "safe_zones": [
            {"id": "header", "rect": [10, 5, 100, 35]},
            {"id": "footer", "rect": [10, 45, 100, 50]},
        ],
        "layers": [
            {"id": "base", "file": "base.png", "position": [0, 0], "z": 0,
             "is_background": True},
            {"id": "title", "file": "plaque.png", "source_anchor": [25, 10],
             "target_anchor": [60, 20], "z": 2, "inside_safe_zone": "header"},
            {"id": "seal", "file": "seal.png", "position": [85, 12], "z": 3,
             "inside_safe_zone": "header"},
        ],
        "content_slots": [
            {"id": "title_text", "rect": [40, 12, 40, 16],
             "inside_safe_zone": "header", "minimum_font_size": 13},
        ],
        "hit_targets": [
            {"id": "close", "rect": [70, 5, 44, 44], "minimum": 44,
             "role": "button", "label": "Close"},
            {"id": "primary", "rect": [20, 51, 80, 44], "minimum": 44,
             "inside_safe_zone": "footer", "role": "button", "label": "Continue"},
        ],
        "states": {"closed": {"layers": {"seal": {"visible": False}}}},
    }
    manifest_path = root / "ui.json"
    manifest_path.write_text(json.dumps(manifest))
    report = compose_ui(manifest_path, root / "out")
    assert report["pass"], report
    assert len(report["layers"]) == 3
    assert report["layers"][1]["rect"] == [35, 10, 50, 20]
    assert report["content_slots"][0]["id"] == "title_text"
    assert len(report["source_manifest_sha256"]) == 64
    for output in report["outputs"].values():
        assert Path(output).is_file(), output
    assert Image.open(report["outputs"]["verification_sheet"]).size == (240, 200)

    closed = compose_ui(manifest_path, root / "closed", state="closed")
    assert closed["pass"], closed
    assert [item["id"] for item in closed["layers"]] == ["base", "title"]

    broken = dict(manifest)
    broken["hit_targets"] = [{"id": "tiny", "rect": [5, 5, 20, 20]}]
    broken_path = root / "broken.json"
    broken_path.write_text(json.dumps(broken))
    bad = compose_ui(broken_path, root / "bad")
    assert not bad["pass"]
    assert any("below 44x44" in message for message in bad["errors"])

    unknown = compose_ui(manifest_path, root / "unknown", state="does-not-exist")
    assert not unknown["pass"]
    assert any("unknown state" in message for message in unknown["errors"])

    override = json.loads(json.dumps(manifest))
    override["states"]["bad"] = {"layers": {"missing": {"visible": False}}}
    override_path = root / "override.json"
    override_path.write_text(json.dumps(override))
    bad_override = compose_ui(override_path, root / "bad-override", state="bad")
    assert not bad_override["pass"]
    assert any("unknown layer" in message for message in bad_override["errors"])

    stretched = json.loads(json.dumps(manifest))
    stretched["layers"][1]["size"] = [10, 100]
    stretched["layers"][1].pop("source_anchor")
    stretched["layers"][1].pop("target_anchor")
    stretched["layers"][1]["position"] = [20, 0]
    stretched["layers"][1].pop("inside_safe_zone")
    stretched_path = root / "stretched.json"
    stretched_path.write_text(json.dumps(stretched))
    bad_stretch = compose_ui(stretched_path, root / "bad-stretch")
    assert not bad_stretch["pass"]
    assert any("non-uniform scale" in message for message in bad_stretch["errors"])

    duplicate = json.loads(json.dumps(manifest))
    duplicate["hit_targets"].append(dict(duplicate["hit_targets"][0]))
    duplicate_path = root / "duplicate.json"
    duplicate_path.write_text(json.dumps(duplicate))
    bad_duplicate = compose_ui(duplicate_path, root / "bad-duplicate")
    assert not bad_duplicate["pass"]
    assert any("duplicate hit target" in message for message in bad_duplicate["errors"])

    duplicate_z = json.loads(json.dumps(manifest))
    duplicate_z["layers"][2]["z"] = duplicate_z["layers"][1]["z"]
    duplicate_z_path = root / "duplicate-z.json"
    duplicate_z_path.write_text(json.dumps(duplicate_z))
    bad_duplicate_z = compose_ui(duplicate_z_path, root / "bad-duplicate-z")
    assert not bad_duplicate_z["pass"]
    assert any("duplicate z order" in message for message in bad_duplicate_z["errors"])

    bad_neighbor = json.loads(json.dumps(manifest))
    bad_neighbor["hit_targets"][0]["neighbors"] = {"right": "missing"}
    bad_neighbor_path = root / "bad-neighbor.json"
    bad_neighbor_path.write_text(json.dumps(bad_neighbor))
    bad_neighbor_report = compose_ui(bad_neighbor_path, root / "bad-neighbor")
    assert not bad_neighbor_report["pass"]
    assert any("unavailable neighbor" in message
               for message in bad_neighbor_report["errors"])

    bad_visual = json.loads(json.dumps(manifest))
    bad_visual["hit_targets"][0]["visual_layer"] = "missing"
    bad_visual_path = root / "bad-visual.json"
    bad_visual_path.write_text(json.dumps(bad_visual))
    bad_visual_report = compose_ui(bad_visual_path, root / "bad-visual")
    assert not bad_visual_report["pass"]
    assert any("missing visual layer" in message
               for message in bad_visual_report["errors"])

    avoid = json.loads(json.dumps(manifest))
    avoid["avoid_zones"] = [{"id": "bell", "rect": [30, 5, 60, 30]}]
    avoid["layers"][1]["outside_avoid_zones"] = ["bell"]
    avoid_path = root / "avoid.json"
    avoid_path.write_text(json.dumps(avoid))
    bad_avoid = compose_ui(avoid_path, root / "bad-avoid")
    assert not bad_avoid["pass"]
    assert any("enter avoid zone bell" in message for message in bad_avoid["errors"])

    transactional_out = root / "transactional"
    published = compose_all_states(manifest_path, transactional_out)
    assert published["pass"], published
    index_path = transactional_out / "runtime-layout-index.json"
    layout_path = transactional_out / "runtime-layout-default.json"
    original_index = index_path.read_bytes()
    original_layout = layout_path.read_bytes()
    assert compare_runtime_artifacts(transactional_out, transactional_out) == []
    drift_copy = root / "drift-copy"
    drift_copy.mkdir()
    for artifact in transactional_out.glob("runtime-layout-*.json"):
        (drift_copy / artifact.name).write_bytes(artifact.read_bytes())
    (drift_copy / "runtime-layout-index.json").write_bytes(original_index)
    (drift_copy / "runtime-layout-default.json").write_text("{}\n")
    assert any("runtime-layout-default.json" in error
               for error in compare_runtime_artifacts(transactional_out, drift_copy))
    transaction_broken = json.loads(json.dumps(manifest))
    transaction_broken["states"]["bad"] = {
        "hit_targets": {"primary": {"rect": [20, 51, 10, 10]}}
    }
    transaction_broken_path = root / "transaction-broken.json"
    transaction_broken_path.write_text(json.dumps(transaction_broken))
    failed_publish = compose_all_states(transaction_broken_path, transactional_out)
    assert not failed_publish["pass"]
    assert index_path.read_bytes() == original_index
    assert layout_path.read_bytes() == original_layout

    try:
        compose_all_states(manifest_path, root)
    except ValueError as exc:
        assert "refusing broad" in str(exc)
    else:
        raise AssertionError("manifest directory must not be a bundle swap target")

    real_bundle = root / "real-bundle"
    real_bundle.mkdir()
    symlink_bundle = root / "symlink-bundle"
    symlink_bundle.symlink_to(real_bundle, target_is_directory=True)
    try:
        compose_all_states(manifest_path, symlink_bundle)
    except ValueError as exc:
        assert "symlinked" in str(exc)
    else:
        raise AssertionError("symlink bundle target must be rejected")

    typed = json.loads(json.dumps(manifest))
    typed["schema_version"] = 2
    typed["layers"][0]["visible_when"] = {
        "path": "notification.show_base", "equals": True}
    typed["content_slots"].append(
        {"id": "hidden_text", "rect": [5, 80, 30, 16], "visible": False,
         "minimum_font_size": 12})
    typed["hit_targets"].append(
        {"id": "hidden_action", "rect": [73, 0, 44, 44], "visible": False,
         "minimum": 44, "role": "button", "label": "Hidden action",
         "visual_layer": "seal", "max_center_drift": 1, "focus_outset": 0})
    typed["component_tree"] = {
        "id": "surface", "type": "absolute", "role": "region", "label": "Test surface",
        "rect": [0, 0, 120, 100],
        "sizing": {"width": 120, "height": 100}, "overflow": "clip",
        "children": [
            {"id": "backdrop", "type": "raster", "layer": "base",
             "sizing": {"width": "intrinsic", "height": "intrinsic"}},
            {"id": "hidden-art", "type": "raster", "layer": "seal", "visible": False,
             "sizing": {"width": 20, "height": 20}},
            {"id": "hidden-copy", "type": "text", "text": "Hidden",
             "content_slot": "hidden_text", "visible": False},
            {"id": "hidden-control", "type": "control", "role": "button",
             "label": "Hidden action", "action": "hidden.action",
             "visual_layer": "seal", "hit_target": "hidden_action", "visible": False},
            {"id": "header-row", "type": "flex", "direction": "row", "gap": 6,
             "align": "center", "justify": "space-between",
             "sizing": {"width": {"mode": "fill", "min": 44, "max": 120},
                        "height": 44},
             "children": [
                 {"id": "title-copy", "type": "text",
                  "binding": "notification.title", "content_slot": "title_text",
                  "color": [23, 59, 79, 255],
                  "font_size": 16, "font_weight": 700, "text_align": "left",
                  "max_lines": 2, "text_overflow": "ellipsis",
                  "sizing": {"width": "fill", "height": "auto"}},
                 {"id": "close-control", "type": "control", "role": "button",
                  "label": {"path": "notification.close_label"},
                  "action": {"path": "actions.dismiss"}, "visual_layer": "seal",
                  "hit_target": "close",
                  "enabled_when": {"path": "notification.can_close", "equals": True},
                  "selected_when": "notification.close_selected",
                  "sizing": {"width": 44, "height": 44}},
             ]},
            {"id": "feed-scroll", "type": "scroll", "axis": "vertical",
             "sizing": {"width": "fill", "height": 56}, "overflow": "scroll",
             "children": [
                 {"id": "feed", "type": "repeater", "binding": "notification.items",
                  "item_key": "id", "max_items": 7,
                  "sizing": {"width": "fill", "height": 56},
                  "item_template": {
                      "id": "feed-item", "type": "flex", "direction": "column",
                      "sizing": {"width": "fill", "height": {"mode": "min", "value": 44}},
                      "children": [
                          {"id": "feed-item-label", "type": "text",
                           "binding": {"path": "$item.label"},
                           "font_size": 14, "font_weight": 400,
                           "sizing": {"width": "fill", "height": "auto"}}
                      ]}
                 }
             ]},
        ]
    }
    typed["breakpoints"] = [
        {"id": "narrow", "max_width": 80,
         "overrides": {"header-row": {"direction": "column"}}}
    ]
    typed["states"]["closed"]["components"] = {
        "feed-scroll": {"visible": False},
        "close-control": {"enabled": False, "selected": True, "interaction": "disabled"},
    }
    typed["render_plan"] = {
        "anchor": {"id": "panel-hook", "socket": "hud.test.bottom_center",
                   "anchor": [60, 0], "offset": [0, 10],
                   "safe_edge": {"left_minimum": 0}},
        "text_components": ["title-copy"],
        "control_components": ["close-control"],
        "repeat_slot": {
            "id": "feed", "component": "feed", "template_component": "feed-item",
            "raster_layers": ["title"], "clip_rect": [0, 0, 120, 100],
            "capacity": 1,
            "text_slots": [
                {"id": "label", "component": "feed-item-label", "rect": [0, 0, 40, 16]}
            ],
        },
    }
    typed_path = root / "typed.json"
    typed_path.write_text(json.dumps(typed))
    typed_report = compose_ui(typed_path, root / "typed-out")
    assert typed_report["pass"], typed_report
    runtime = json.loads(Path(typed_report["outputs"]["runtime_layout"]).read_text())
    assert runtime["schema_version"] == 2
    assert runtime["component_tree"]["id"] == "surface"
    flat = {node["id"]: node for node in runtime["components"]}
    assert set(node["type"] for node in flat.values()) == {
        "absolute", "raster", "flex", "scroll", "repeater", "text", "control"
    }
    assert flat["title-copy"]["binding"] == {"path": "notification.title"}
    assert flat["title-copy"]["content_slot"] == "title_text"
    assert flat["title-copy"]["rect"] == [40, 12, 40, 16]
    assert flat["title-copy"]["sizing"] == {
        "width": {"mode": "fixed", "value": 40},
        "height": {"mode": "fixed", "value": 16},
    }
    assert flat["surface"]["role"] == "region"
    assert flat["surface"]["label"] == "Test surface"
    assert flat["title-copy"]["color"] == [23, 59, 79, 255]
    assert flat["title-copy"]["font_size"] == 16
    assert flat["title-copy"]["text_overflow"] == "ellipsis"
    assert flat["hidden-art"]["asset"] == "seal.png"
    assert len(flat["hidden-art"]["asset_sha256"]) == 64
    assert flat["hidden-art"]["intrinsic_size"] == [20, 20]
    assert flat["close-control"]["visual_layer"] == "seal"
    assert flat["close-control"]["hit_target"] == "close"
    assert flat["close-control"]["rect"] == [70, 5, 44, 44]
    assert flat["close-control"]["action"] == {"path": "actions.dismiss"}
    assert flat["close-control"]["enabled_when"] == {
        "path": "notification.can_close", "equals": True}
    assert flat["close-control"]["selected_when"] == {
        "path": "notification.close_selected"}
    assert flat["feed"]["template_component"] == "feed-item"
    assert flat["feed-item"]["template_owner"] == "feed"
    assert flat["feed-item-label"]["parent"] == "feed-item"
    assert flat["feed"]["item_template"]["children"][0]["id"] == "feed-item-label"
    assert flat["header-row"]["sizing"]["width"] == {
        "mode": "fill", "min": 44, "max": 120}
    assert runtime["breakpoints"][0]["overrides"]["header-row"]["direction"] == "column"
    plan = runtime["render_plan"]
    assert plan["version"] == 1
    assert plan["canvas"]["size"] == [120, 100]
    assert plan["anchor"]["socket"] == "hud.test.bottom_center"
    assert plan["anchor"]["offset"] == [0, 10]
    assert plan["anchor"]["safe_edge"]["passes"]
    base_op = next(op for op in plan["draw_ops"] if op.get("id") == "base")
    assert base_op["visible_when"] == {
        "path": "notification.show_base", "equals": True}
    plan_controls = {control["id"]: control for control in plan["controls"]}
    # A 44px semantic target stays distinct from its smaller physical seal.
    assert plan_controls["close-control"]["hit_rect"] == [70, 5, 44, 44]
    assert plan_controls["close-control"]["visual_rect"] == [85, 12, 20, 20]
    clip_op = next(op for op in plan["draw_ops"] if op["kind"] == "clip")
    repeat_op = clip_op["draw_ops"][0]
    assert repeat_op["origin"] == [35, 10]
    assert repeat_op["stride"] == [0, 0]
    assert repeat_op["capacity"] == 1
    assert repeat_op["template"]["draw_ops"][1]["rect"] == [0, 0, 40, 16]
    assert len(plan["hashes"]["render_plan_sha256"]) == 64

    typed_closed = compose_ui(typed_path, root / "typed-closed", state="closed")
    assert typed_closed["pass"], typed_closed
    closed_flat = {node["id"]: node for node in typed_closed["components"]}
    assert not closed_flat["feed-scroll"]["visible"]
    assert not closed_flat["close-control"]["enabled"]
    assert closed_flat["close-control"]["selected"]
    assert closed_flat["close-control"]["interaction"] == "disabled"
    closed_layers = {layer["id"]: layer for layer in typed_closed["layers"]}
    assert "seal" in closed_layers
    assert not closed_layers["seal"]["visible"]
    assert not closed_flat["hidden-art"]["visible"]
    assert closed_flat["hidden-art"]["asset"] == "seal.png"
    assert len(closed_flat["hidden-art"]["asset_sha256"]) == 64
    closed_runtime = typed_closed["_runtime_manifest"]
    closed_slots = {slot["id"]: slot for slot in closed_runtime["content_slots"]}
    closed_targets = {target["id"]: target for target in closed_runtime["hit_targets"]}
    assert not closed_slots["hidden_text"]["visible"]
    assert not closed_targets["hidden_action"]["visible"]

    absolute_only = json.loads(json.dumps(typed))
    absolute_only["component_tree"] = {
        "id": "bad-auto", "type": "flex",
        "sizing": {"width": "fill", "height": "auto"},
        "children": [{"id": "floating", "type": "absolute", "rect": [0, 0, 20, 20],
                      "sizing": {"width": 20, "height": 20}}]
    }
    absolute_path = root / "absolute-only.json"
    absolute_path.write_text(json.dumps(absolute_only))
    absolute_report = compose_ui(absolute_path, root / "absolute-only")
    assert not absolute_report["pass"]
    assert any("auto height with visible absolute-only descendants" in error
               for error in absolute_report["errors"])

    bad_breakpoint = json.loads(json.dumps(typed))
    bad_breakpoint["breakpoints"][0]["overrides"] = {"ghost": {"visible": False}}
    bad_breakpoint_path = root / "bad-breakpoint.json"
    bad_breakpoint_path.write_text(json.dumps(bad_breakpoint))
    bad_breakpoint_report = compose_ui(bad_breakpoint_path, root / "bad-breakpoint")
    assert not bad_breakpoint_report["pass"]
    assert any("overrides unknown component ghost" in error
               for error in bad_breakpoint_report["errors"])

    bad_selected = json.loads(json.dumps(typed))
    bad_header = next(node for node in bad_selected["component_tree"]["children"]
                      if node["id"] == "header-row")
    next(node for node in bad_header["children"]
         if node["id"] == "close-control")["selected_when"] = 7
    bad_selected_path = root / "bad-selected.json"
    bad_selected_path.write_text(json.dumps(bad_selected))
    bad_selected_report = compose_ui(bad_selected_path, root / "bad-selected")
    assert not bad_selected_report["pass"]
    assert any("selected_when must be a nonempty path string or object with path" in error
               for error in bad_selected_report["errors"])

    duplicate_plan_ref = json.loads(json.dumps(typed))
    duplicate_plan_ref["render_plan"]["text_components"].append("title-copy")
    duplicate_plan_path = root / "duplicate-plan-ref.json"
    duplicate_plan_path.write_text(json.dumps(duplicate_plan_ref))
    duplicate_plan_report = compose_ui(duplicate_plan_path, root / "duplicate-plan-ref")
    assert not duplicate_plan_report["pass"]
    assert any("duplicate refs" in error for error in duplicate_plan_report["errors"])

    missing_plan_ref = json.loads(json.dumps(typed))
    missing_plan_ref["render_plan"]["control_components"] = ["ghost-control"]
    missing_plan_path = root / "missing-plan-ref.json"
    missing_plan_path.write_text(json.dumps(missing_plan_ref))
    missing_plan_report = compose_ui(missing_plan_path, root / "missing-plan-ref")
    assert not missing_plan_report["pass"]
    assert any("missing control component ghost-control" in error
               for error in missing_plan_report["errors"])

    zero_plan_slot = json.loads(json.dumps(typed))
    zero_plan_slot["render_plan"]["repeat_slot"]["text_slots"][0]["rect"] = [0, 0, 0, 16]
    zero_plan_path = root / "zero-plan-slot.json"
    zero_plan_path.write_text(json.dumps(zero_plan_slot))
    zero_plan_report = compose_ui(zero_plan_path, root / "zero-plan-slot")
    assert not zero_plan_report["pass"]
    assert any("width and height must be positive" in error
               for error in zero_plan_report["errors"])

    unknown_plan_state = compose_ui(typed_path, root / "unknown-plan-state",
                                    state="unknown-plan-state")
    assert not unknown_plan_state["pass"]
    assert any("unknown state" in error for error in unknown_plan_state["errors"])

    mismatched_geometry = json.loads(json.dumps(typed))
    mismatch_header = next(node for node in mismatched_geometry["component_tree"]["children"]
                           if node["id"] == "header-row")
    mismatch_title = next(node for node in mismatch_header["children"]
                          if node["id"] == "title-copy")
    mismatch_title["rect"] = [0, 0, 40, 16]
    mismatch_title["sizing"] = {"width": 41, "height": 16}
    mismatch_path = root / "mismatched-geometry.json"
    mismatch_path.write_text(json.dumps(mismatched_geometry))
    mismatch_report = compose_ui(mismatch_path, root / "mismatched-geometry")
    assert not mismatch_report["pass"]
    assert any("rect [0, 0, 40, 16] mismatches content_slot title_text" in error
               for error in mismatch_report["errors"])
    assert any("width 41 mismatches content_slot title_text derived 40" in error
               for error in mismatch_report["errors"])

    before_failed_publish = {
        path.relative_to(transactional_out): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in transactional_out.rglob("*") if path.is_file()
    }
    typed_broken = json.loads(json.dumps(typed))
    broken_scroll = next(node for node in typed_broken["component_tree"]["children"]
                         if node["id"] == "feed-scroll")
    next(node for node in broken_scroll["children"]
         if node["id"] == "feed").pop("max_items")
    typed_broken_path = root / "typed-broken.json"
    typed_broken_path.write_text(json.dumps(typed_broken))
    failed_typed_publish = compose_all_states(typed_broken_path, transactional_out)
    assert not failed_typed_publish["pass"]
    after_failed_publish = {
        path.relative_to(transactional_out): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in transactional_out.rglob("*") if path.is_file()
    }
    assert after_failed_publish == before_failed_publish

    typed_published = compose_all_states(typed_path, transactional_out)
    assert typed_published["pass"], typed_published
    typed_index = json.loads((transactional_out / "runtime-layout-index.json").read_text())
    assert typed_index["schema_version"] == 2
    assert len(typed_index["bundle_sha256"]) == 64
    assert (root / "transactional.last-good" / "runtime-layout-index.json").read_bytes() == original_index

print("test_ui_compose OK")
