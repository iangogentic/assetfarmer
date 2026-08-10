"""Deterministic layered UI assembly and geometry verification.

Generated UI art is useful only when the production runtime can reproduce the
approved composition. This module makes one JSON manifest the geometry source
of truth for preview/QC and runtime integration: named raster layers, anchors,
z order, safe zones, interaction bounds, and optional state variants.
"""

from __future__ import annotations

import json
import hashlib
import os
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @classmethod
    def parse(cls, value: Any, label: str) -> "Rect":
        if not isinstance(value, (list, tuple)) or len(value) != 4:
            raise ValueError(f"{label} must be [x, y, width, height]")
        rect = cls(*(int(v) for v in value))
        if rect.w <= 0 or rect.h <= 0:
            raise ValueError(f"{label} width and height must be positive")
        return rect

    def inside(self, width: int, height: int) -> bool:
        return self.x >= 0 and self.y >= 0 and self.x + self.w <= width and self.y + self.h <= height

    def contains(self, other: "Rect") -> bool:
        return (other.x >= self.x and other.y >= self.y and
                other.x + other.w <= self.x + self.w and
                other.y + other.h <= self.y + self.h)

    def as_list(self) -> list[int]:
        return [self.x, self.y, self.w, self.h]

    def intersection_area(self, other: "Rect") -> int:
        width = max(0, min(self.x + self.w, other.x + other.w) - max(self.x, other.x))
        height = max(0, min(self.y + self.h, other.y + other.h) - max(self.y, other.y))
        return width * height

    def center(self) -> tuple[float, float]:
        return self.x + self.w / 2.0, self.y + self.h / 2.0


def _font(size: int, weight: int = 400) -> ImageFont.ImageFont:
    try:
        name = "Arial Bold.ttf" if weight >= 600 else "Arial.ttf"
        return ImageFont.truetype(f"/System/Library/Fonts/Supplemental/{name}", size)
    except OSError:
        return ImageFont.load_default()


def _wrap_lines(text: str, font: ImageFont.ImageFont, width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines() or [""]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            bbox = font.getbbox(candidate)
            if bbox[2] - bbox[0] <= width:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def _alpha_bbox(image: Image.Image, x: int, y: int) -> Rect | None:
    bbox = image.getchannel("A").getbbox()
    if bbox is None:
        return None
    return Rect(x + bbox[0], y + bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])


def _absolute_rect(value: Any, label: str, parent: Rect | None = None) -> Rect:
    rect = Rect.parse(value, label)
    if parent is None:
        return rect
    return Rect(parent.x + rect.x, parent.y + rect.y, rect.w, rect.h)


def _resolve_groups(data: dict, canvas_w: int, canvas_h: int) -> tuple[dict[str, Rect], list[str]]:
    raw_groups = data.get("groups", [])
    pending = {str(item.get("id", "")): item for item in raw_groups}
    errors: list[str] = []
    if "" in pending or len(pending) != len(raw_groups):
        errors.append("group ids must be nonempty and unique")
        pending.pop("", None)
    resolved: dict[str, Rect] = {}
    while pending:
        progressed = False
        for group_id, group in list(pending.items()):
            parent_id = group.get("parent")
            if parent_id and str(parent_id) not in resolved:
                continue
            parent = resolved.get(str(parent_id)) if parent_id else None
            rect = _absolute_rect(group.get("rect"), f"group {group_id}", parent)
            if not rect.inside(canvas_w, canvas_h):
                errors.append(f"group {group_id} leaves canvas")
            resolved[group_id] = rect
            del pending[group_id]
            progressed = True
        if not progressed:
            errors.append("group parent graph contains an unknown parent or cycle: " +
                          ", ".join(sorted(pending)))
            break
    return resolved, errors


def _resolve_layer_rect(layer: dict, source: Image.Image,
                        parent: Rect | None = None) -> Rect:
    size = layer.get("size", [source.width, source.height])
    if not isinstance(size, (list, tuple)) or len(size) != 2:
        raise ValueError(f"layer {layer.get('id')} size must be [width, height]")
    width, height = int(size[0]), int(size[1])
    if width <= 0 or height <= 0:
        raise ValueError(f"layer {layer.get('id')} has invalid size")
    if "position" in layer:
        position = layer["position"]
        if not isinstance(position, (list, tuple)) or len(position) != 2:
            raise ValueError(f"layer {layer.get('id')} position must be [x, y]")
        x, y = int(position[0]), int(position[1])
        if parent is not None:
            x += parent.x
            y += parent.y
        return Rect(x, y, width, height)
    source_anchor = layer.get("source_anchor")
    target_anchor = layer.get("target_anchor")
    if source_anchor is None or target_anchor is None:
        raise ValueError(f"layer {layer.get('id')} needs position or source_anchor + target_anchor")
    if len(source_anchor) != 2 or len(target_anchor) != 2:
        raise ValueError(f"layer {layer.get('id')} anchors must be [x, y]")
    sx = float(source_anchor[0]) * width / source.width
    sy = float(source_anchor[1]) * height / source.height
    x = round(float(target_anchor[0]) - sx)
    y = round(float(target_anchor[1]) - sy)
    if parent is not None:
        x += parent.x
        y += parent.y
    return Rect(x, y, width, height)


def _alpha_overlap(a: dict, b: dict, canvas_w: int, canvas_h: int) -> int:
    aa = np.zeros((canvas_h, canvas_w), dtype=bool)
    bb = np.zeros((canvas_h, canvas_w), dtype=bool)
    ar: Rect = a["_rect"]
    br: Rect = b["_rect"]
    ai: Image.Image = a["_image"]
    bi: Image.Image = b["_image"]
    aa[ar.y:ar.y + ar.h, ar.x:ar.x + ar.w] = np.asarray(ai.getchannel("A")) > 16
    bb[br.y:br.y + br.h, br.x:br.x + br.w] = np.asarray(bi.getchannel("A")) > 16
    return int((aa & bb).sum())


def _load_manifest(path: Path) -> tuple[dict, Path]:
    data = json.loads(path.read_text())
    if data.get("schema_version") not in {1, 2}:
        raise ValueError("ui-compose schema_version must be 1 or 2")
    if not isinstance(data.get("layers", []), list):
        raise ValueError("ui-compose layers must be an array")
    if data.get("schema_version") == 1 and not data.get("layers"):
        raise ValueError("ui-compose schema 1 manifest needs at least one layer")
    if data.get("schema_version") == 2 and not data.get("component_tree"):
        raise ValueError("ui-compose schema 2 manifest needs component_tree")
    data.setdefault("layers", [])
    return data, path.parent


_COMPONENT_TYPES = {"raster", "absolute", "flex", "scroll", "repeater", "text", "control"}
_SIZE_MODES = {"fixed", "min", "max", "intrinsic", "fill", "auto"}
_TEXT_ALIGNS = {"left", "center", "right"}
_TEXT_OVERFLOWS = {"clip", "ellipsis", "wrap"}


def _point(value: Any, label: str, errors: list[str]) -> list[int]:
    if (not isinstance(value, (list, tuple)) or len(value) != 2 or
            any(not isinstance(number, (int, float)) for number in value)):
        errors.append(f"{label} must be [x, y]")
        return [0, 0]
    return [int(value[0]), int(value[1])]


def _deep_merge(base: dict, override: dict) -> dict:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _normalize_axis_size(value: Any, label: str, errors: list[str]) -> dict:
    if isinstance(value, (int, float)):
        value = {"mode": "fixed", "value": value}
    elif isinstance(value, str):
        value = {"mode": value}
    if not isinstance(value, dict):
        errors.append(f"{label} sizing must be a number, mode string, or object")
        return {"mode": "auto"}
    mode = str(value.get("mode", "auto"))
    if mode not in _SIZE_MODES:
        errors.append(f"{label} sizing mode {mode!r} is unsupported")
        mode = "auto"
    normalized: dict[str, Any] = {"mode": mode}
    if mode in {"fixed", "min", "max"}:
        number = value.get("value")
        if not isinstance(number, (int, float)) or number <= 0:
            errors.append(f"{label} {mode} sizing needs a positive value")
        else:
            normalized["value"] = number
    for bound in ("min", "max"):
        number = value.get(bound)
        if number is not None:
            if not isinstance(number, (int, float)) or number < 0:
                errors.append(f"{label} {bound} must be a nonnegative number")
            else:
                normalized[bound] = number
    if normalized.get("min", 0) > normalized.get("max", float("inf")):
        errors.append(f"{label} min exceeds max")
    return normalized


def _normalize_binding(value: Any, label: str, errors: list[str]) -> dict | None:
    if value is None:
        return None
    if isinstance(value, str) and value:
        return {"path": value}
    if isinstance(value, dict) and isinstance(value.get("path"), str) and value["path"]:
        return dict(value)
    errors.append(f"{label} must be a nonempty path string or object with path")
    return None


def _normalize_color(value: Any, label: str, errors: list[str]) -> list[int]:
    if value is None:
        return [255, 255, 255, 255]
    if (not isinstance(value, (list, tuple)) or len(value) != 4 or
            any(not isinstance(channel, (int, float)) or channel < 0 or channel > 255
                for channel in value)):
        errors.append(f"{label} must be RGBA channels in the range 0..255")
        return [255, 255, 255, 255]
    return [int(channel) for channel in value]


def _compile_component_tree(data: dict, base_dir: Path, state: str,
                            canvas_w: int, canvas_h: int) -> tuple[dict | None, list[dict], list[dict], list[str]]:
    """Validate and normalize the schema-v2 runtime component contract."""
    if data.get("schema_version") != 2:
        return None, [], [], []
    errors: list[str] = []
    flat: list[dict] = []
    seen: set[str] = set()
    layer_sources = {str(layer.get("id", "")): layer for layer in data.get("layers", [])
                     if isinstance(layer, dict)}
    state_data = data.get("states", {}).get(state, {}) if state != "default" else {}
    overrides = state_data.get("components", {}) if isinstance(state_data, dict) else {}
    if not isinstance(overrides, dict):
        errors.append(f"state {state} components override must be an object")
        overrides = {}

    # Resolve legacy geometry before compiling the tree. These maps include
    # hidden entries because typed components must be loadable in every state.
    groups, _ = _resolve_groups(data, canvas_w, canvas_h)
    layer_overrides = state_data.get("layers", {}) if isinstance(state_data, dict) else {}
    slot_overrides = state_data.get("content_slots", {}) if isinstance(state_data, dict) else {}
    target_overrides = state_data.get("hit_targets", {}) if isinstance(state_data, dict) else {}
    layer_rects: dict[str, Rect] = {}
    for raw_layer in data.get("layers", []):
        layer_override = layer_overrides.get(str(raw_layer.get("id", "")), {})
        layer = (_deep_merge(raw_layer, layer_override)
                 if isinstance(layer_override, dict) else dict(raw_layer))
        layer_id = str(layer.get("id", ""))
        source_value = layer.get("file")
        source_path = (base_dir / str(source_value)).resolve() if source_value else None
        if not layer_id or source_path is None or not source_path.is_file():
            continue
        with Image.open(source_path) as source:
            try:
                layer_rects[layer_id] = _resolve_layer_rect(
                    layer, source, groups.get(str(layer.get("parent"))) if layer.get("parent") else None)
            except (TypeError, ValueError):
                pass
    slot_rects: dict[str, Rect] = {}
    for raw_slot in data.get("content_slots", []):
        slot_override = slot_overrides.get(str(raw_slot.get("id", "")), {})
        slot = (_deep_merge(raw_slot, slot_override)
                if isinstance(slot_override, dict) else dict(raw_slot))
        slot_id = str(slot.get("id", ""))
        if not slot_id:
            continue
        try:
            slot_rects[slot_id] = _absolute_rect(
                slot.get("rect"), f"content slot {slot_id}",
                groups.get(str(slot.get("parent"))) if slot.get("parent") else None)
        except (TypeError, ValueError):
            pass
    target_rects: dict[str, Rect] = {}
    for raw_target in data.get("hit_targets", []):
        target_override = target_overrides.get(str(raw_target.get("id", "")), {})
        target = (_deep_merge(raw_target, target_override)
                  if isinstance(target_override, dict) else dict(raw_target))
        target_id = str(target.get("id", ""))
        if not target_id:
            continue
        try:
            target_rects[target_id] = _absolute_rect(
                target.get("rect"), f"hit target {target_id}",
                groups.get(str(target.get("parent"))) if target.get("parent") else None)
        except (TypeError, ValueError):
            pass

    def visit(raw: Any, parent: str | None, parent_origin: tuple[int, int],
              template_owner: str | None = None) -> dict:
        if not isinstance(raw, dict):
            errors.append("component_tree nodes must be objects")
            raw = {}
        node_id = str(raw.get("id", ""))
        if not node_id or node_id in seen:
            errors.append(f"component ids must be nonempty and unique: {node_id!r}")
            node_id = node_id or f"invalid-{len(flat)}"
        seen.add(node_id)
        merged = _deep_merge(raw, overrides.get(node_id, {}))
        node_type = str(merged.get("type", ""))
        if node_type not in _COMPONENT_TYPES:
            errors.append(f"component {node_id} has unsupported type {node_type!r}")
        sizing = merged.get("sizing", {})
        if not isinstance(sizing, dict):
            errors.append(f"component {node_id} sizing must be an object")
            sizing = {}
        normalized_sizing = {
            "width": _normalize_axis_size(sizing.get("width", "auto"),
                                          f"component {node_id} width", errors),
            "height": _normalize_axis_size(sizing.get("height", "auto"),
                                           f"component {node_id} height", errors),
        }
        overflow = str(merged.get("overflow", "visible"))
        if overflow not in {"visible", "clip", "scroll", "hidden"}:
            errors.append(f"component {node_id} overflow {overflow!r} is unsupported")
        position = merged.get("position")
        if position is not None and (
                not isinstance(position, (list, tuple)) or len(position) != 2):
            errors.append(f"component {node_id} position must be [x, y]")
        rect = merged.get("rect")
        if rect is not None:
            try:
                parsed = Rect.parse(rect, f"component {node_id} rect")
                if parent is None and not parsed.inside(canvas_w, canvas_h):
                    errors.append(f"component {node_id} rect leaves canvas")
            except (TypeError, ValueError) as exc:
                errors.append(str(exc))
        binding = _normalize_binding(merged.get("binding"),
                                     f"component {node_id} binding", errors)
        visible_when = merged.get("visible_when")
        if visible_when is not None and not isinstance(visible_when, (str, dict)):
            errors.append(f"component {node_id} visible_when must be a state string or predicate")
        enabled_when = _normalize_binding(merged.get("enabled_when"),
                                          f"component {node_id} enabled_when", errors)
        selected_when = _normalize_binding(merged.get("selected_when"),
                                           f"component {node_id} selected_when", errors)
        if node_type == "raster":
            asset = merged.get("asset")
            layer = merged.get("layer")
            if not asset and not layer:
                errors.append(f"raster component {node_id} needs asset or layer")
        if node_type == "flex":
            direction = str(merged.get("direction", "column"))
            if direction not in {"row", "column"}:
                errors.append(f"flex component {node_id} direction must be row or column")
        if node_type == "scroll" and str(merged.get("axis", "vertical")) not in {
                "horizontal", "vertical", "both"}:
            errors.append(f"scroll component {node_id} has invalid axis")
        if node_type == "repeater":
            if binding is None:
                errors.append(f"repeater component {node_id} needs binding")
            if not isinstance(merged.get("item_template"), dict):
                errors.append(f"repeater component {node_id} needs object item_template")
            if not isinstance(merged.get("item_key"), str) or not merged.get("item_key"):
                errors.append(f"repeater component {node_id} needs item_key")
            max_items = merged.get("max_items")
            if not isinstance(max_items, int) or isinstance(max_items, bool) or max_items <= 0:
                errors.append(f"repeater component {node_id} needs positive integer max_items")
        if node_type == "text" and binding is None and "text" not in merged:
            errors.append(f"text component {node_id} needs text or binding")
        if node_type == "control":
            if not isinstance(merged.get("role"), str) or not merged.get("role"):
                errors.append(f"control component {node_id} needs string role")
            label = merged.get("label")
            if not isinstance(label, (str, dict)) or not label:
                errors.append(f"control component {node_id} needs label text or binding")
            elif isinstance(label, dict):
                _normalize_binding(label, f"control component {node_id} label", errors)
            action = merged.get("action")
            if not isinstance(action, (str, dict)) or not action:
                errors.append(f"control component {node_id} needs action name or binding")
            elif isinstance(action, dict):
                _normalize_binding(action, f"control component {node_id} action", errors)
            if not merged.get("visual_layer"):
                errors.append(f"control component {node_id} needs visual_layer")
            for flag in ("enabled", "selected"):
                if flag in merged and not isinstance(merged[flag], bool):
                    errors.append(f"control component {node_id} {flag} must be boolean")
            if str(merged.get("interaction", "none")) not in {
                    "none", "focus", "hover", "pressed", "disabled"}:
                errors.append(f"control component {node_id} interaction is unsupported")

        font_size = merged.get("font_size", 14)
        if not isinstance(font_size, (int, float)) or font_size <= 0:
            errors.append(f"component {node_id} font_size must be positive")
            font_size = 14
        font_weight = merged.get("font_weight", 400)
        if not isinstance(font_weight, int) or isinstance(font_weight, bool) or not 1 <= font_weight <= 1000:
            errors.append(f"component {node_id} font_weight must be an integer from 1 to 1000")
            font_weight = 400
        text_align = str(merged.get("text_align", "left"))
        if text_align not in _TEXT_ALIGNS:
            errors.append(f"component {node_id} text_align {text_align!r} is unsupported")
            text_align = "left"
        max_lines = merged.get("max_lines", 0)
        if not isinstance(max_lines, int) or isinstance(max_lines, bool) or max_lines < 0:
            errors.append(f"component {node_id} max_lines must be a nonnegative integer")
            max_lines = 0
        text_overflow = str(merged.get("text_overflow", "clip"))
        if text_overflow not in _TEXT_OVERFLOWS:
            errors.append(f"component {node_id} text_overflow {text_overflow!r} is unsupported")
            text_overflow = "clip"

        raw_children = merged.get("children", [])
        if not isinstance(raw_children, list):
            errors.append(f"component {node_id} children must be an array")
            raw_children = []
        visible_children = [child for child in raw_children
                            if isinstance(child, dict) and child.get("visible", True) is not False]
        has_geometry_reference = bool(
            merged.get("content_slot") or merged.get("hit_target") or
            (node_type == "raster" and merged.get("layer")) or
            merged.get("visual_layer") in layer_rects)
        if (not has_geometry_reference and
                normalized_sizing["height"]["mode"] == "auto" and visible_children and
                all(str(child.get("type", "")) == "absolute" or
                    str(child.get("positioning", "")) == "absolute"
                    for child in visible_children)):
            errors.append(
                f"component {node_id} has auto height with visible absolute-only descendants")
        normalized = {
            "id": node_id,
            "type": node_type,
            "parent": parent,
            "children": [],
            "sizing": normalized_sizing,
            "overflow": overflow,
            "clip": bool(merged.get("clip", overflow in {"clip", "hidden", "scroll"})),
            "visible": bool(merged.get("visible", True)),
            "positioning": str(merged.get("positioning", "flow")),
            "color": _normalize_color(merged.get("color"),
                                      f"component {node_id} color", errors),
            "font_size": font_size,
            "font_weight": font_weight,
            "text_align": text_align,
            "max_lines": max_lines,
            "text_overflow": text_overflow,
        }
        if template_owner is not None:
            normalized["template_owner"] = template_owner
        if normalized["positioning"] not in {"flow", "absolute"}:
            errors.append(f"component {node_id} positioning must be flow or absolute")
        defaults = {
            "direction": "column", "gap": 0, "align": "start", "justify": "start",
            "axis": "vertical", "role": "button", "label": "", "action": "",
            "visual_layer": "", "item_key": "id", "max_items": 1,
            "enabled": True, "selected": False, "interaction": "none",
        }
        for key in ("position", "rect", "direction", "gap", "align", "justify", "axis",
                    "visible_when", "asset", "layer", "text",
                    "role", "action", "label",
                    "visual_layer", "item_key", "max_items", "enabled", "selected",
                    "interaction"):
            if key in merged:
                normalized[key] = merged[key]
            elif ((node_type == "flex" and key in {"direction", "gap", "align", "justify"}) or
                  (node_type == "scroll" and key == "axis") or
                  (node_type == "control" and key in {"role", "label", "action", "visual_layer",
                                                       "enabled", "selected", "interaction"}) or
                  (node_type == "repeater" and key in {"direction", "gap", "align", "justify",
                                                        "item_key", "max_items"})):
                normalized[key] = defaults[key]
        if binding is not None:
            normalized["binding"] = binding
        if enabled_when is not None:
            normalized["enabled_when"] = enabled_when
        if selected_when is not None:
            normalized["selected_when"] = selected_when

        reference_rect: Rect | None = None
        reference_label = ""
        content_slot = merged.get("content_slot")
        hit_target = merged.get("hit_target")
        if content_slot is not None:
            reference_label = f"content_slot {content_slot}"
            reference_rect = slot_rects.get(str(content_slot))
            if reference_rect is None:
                errors.append(f"component {node_id} references unknown {reference_label}")
        elif hit_target is not None:
            reference_label = f"hit_target {hit_target}"
            reference_rect = target_rects.get(str(hit_target))
            if reference_rect is None:
                errors.append(f"component {node_id} references unknown {reference_label}")
        elif node_type == "raster" and merged.get("layer"):
            reference_label = f"layer {merged['layer']}"
            reference_rect = layer_rects.get(str(merged["layer"]))
        elif merged.get("visual_layer") in layer_rects:
            reference_label = f"visual_layer {merged['visual_layer']}"
            reference_rect = layer_rects[str(merged["visual_layer"])]

        if content_slot is not None:
            normalized["content_slot"] = str(content_slot)
        if hit_target is not None:
            normalized["hit_target"] = str(hit_target)
        node_origin = parent_origin
        if reference_rect is not None:
            derived = Rect(reference_rect.x - parent_origin[0],
                           reference_rect.y - parent_origin[1],
                           reference_rect.w, reference_rect.h)
            if rect is not None:
                try:
                    explicit = Rect.parse(rect, f"component {node_id} rect")
                    if explicit != derived:
                        errors.append(
                            f"component {node_id} rect {explicit.as_list()} mismatches "
                            f"{reference_label} derived {derived.as_list()}")
                except (TypeError, ValueError):
                    pass
            authored_sizing = merged.get("sizing", {})
            if isinstance(authored_sizing, dict):
                for axis, expected in (("width", derived.w), ("height", derived.h)):
                    authored = authored_sizing.get(axis)
                    if isinstance(authored, (int, float)) and authored != expected:
                        errors.append(
                            f"component {node_id} {axis} {authored:g} mismatches "
                            f"{reference_label} derived {expected}")
                    elif isinstance(authored, dict) and authored.get("mode") == "fixed" and \
                            authored.get("value") != expected:
                        errors.append(
                            f"component {node_id} {axis} {authored.get('value')} mismatches "
                            f"{reference_label} derived {expected}")
            normalized["rect"] = derived.as_list()
            normalized["sizing"] = {
                "width": {"mode": "fixed", "value": derived.w},
                "height": {"mode": "fixed", "value": derived.h},
            }
            node_origin = (reference_rect.x, reference_rect.y)
        elif rect is not None:
            try:
                local = Rect.parse(rect, f"component {node_id} rect")
                node_origin = (parent_origin[0] + local.x, parent_origin[1] + local.y)
            except (TypeError, ValueError):
                pass
        if node_type == "raster" and (merged.get("asset") or merged.get("layer")):
            source_value = merged.get("asset")
            if not source_value:
                layer_source = layer_sources.get(str(merged.get("layer")))
                if layer_source is None:
                    errors.append(
                        f"raster component {node_id} references unknown layer {merged.get('layer')}")
                else:
                    source_value = layer_source.get("file")
            asset_path = (base_dir / str(source_value)).resolve() if source_value else None
            if asset_path is None or not asset_path.is_file():
                errors.append(f"raster component {node_id} missing asset: {asset_path}")
            else:
                # Schema-2 hosts must not depend on the state-filtered legacy
                # layer list to discover art for a currently hidden component.
                # Preserve `layer` as provenance, but always emit its file too.
                normalized["asset"] = str(source_value)
                normalized["asset_sha256"] = hashlib.sha256(asset_path.read_bytes()).hexdigest()
                with Image.open(asset_path) as image:
                    normalized["intrinsic_size"] = [image.width, image.height]
        flat_index = len(flat)
        flat.append({key: value for key, value in normalized.items() if key != "children"} |
                    {"children": []})
        children = [visit(child, node_id, node_origin, template_owner) for child in raw_children]
        normalized["children"] = children
        flat[flat_index]["children"] = [child["id"] for child in children]
        if node_type == "repeater" and isinstance(merged.get("item_template"), dict):
            item_template = visit(merged["item_template"], node_id, node_origin, node_id)
            normalized["item_template"] = item_template
            normalized["template_component"] = item_template["id"]
            flat[flat_index]["item_template"] = item_template
            flat[flat_index]["template_component"] = item_template["id"]
        return normalized

    tree = visit(data.get("component_tree"), None, (0, 0))
    for override_id in overrides:
        if override_id not in seen:
            errors.append(f"state {state} overrides unknown component {override_id}")

    breakpoints: list[dict] = []
    seen_breakpoints: set[str] = set()
    for raw in data.get("breakpoints", []):
        if not isinstance(raw, dict):
            errors.append("breakpoints must be objects")
            continue
        bp_id = str(raw.get("id", ""))
        if not bp_id or bp_id in seen_breakpoints:
            errors.append(f"breakpoint ids must be nonempty and unique: {bp_id!r}")
            continue
        seen_breakpoints.add(bp_id)
        minimum = raw.get("min_width")
        maximum = raw.get("max_width")
        if minimum is not None and (not isinstance(minimum, (int, float)) or minimum < 0):
            errors.append(f"breakpoint {bp_id} min_width must be nonnegative")
        if maximum is not None and (not isinstance(maximum, (int, float)) or maximum <= 0):
            errors.append(f"breakpoint {bp_id} max_width must be positive")
        if minimum is not None and maximum is not None and minimum > maximum:
            errors.append(f"breakpoint {bp_id} min_width exceeds max_width")
        bp_overrides = raw.get("overrides", {})
        if not isinstance(bp_overrides, dict):
            errors.append(f"breakpoint {bp_id} overrides must be an object")
            bp_overrides = {}
        for component_id in bp_overrides:
            if component_id not in seen:
                errors.append(f"breakpoint {bp_id} overrides unknown component {component_id}")
        breakpoints.append({"id": bp_id, "min_width": minimum, "max_width": maximum,
                            "overrides": bp_overrides})
    return tree, flat, breakpoints, errors


def _compile_render_plan(data: dict, base_dir: Path, state: str,
                         canvas_w: int, canvas_h: int, source_hash: str,
                         components: list[dict], layers: list[dict],
                         content_slots: list[dict], hit_targets: list[dict]) -> tuple[dict | None, list[str]]:
    """Resolve the optional fixed-canvas plan consumed by lightweight hosts.

    The component tree remains useful authoring validation, but this output is
    intentionally free of flow/flex/layout instructions. Every draw and input
    rectangle is final canvas or repeat-template geometry.
    """
    authored = data.get("render_plan")
    if authored is None:
        return None, []
    if not isinstance(authored, dict):
        return None, ["render_plan must be an object"]
    errors: list[str] = []
    component_by_id = {str(item.get("id", "")): item for item in components}
    layer_by_id = {str(item.get("id", "")): item for item in layers}
    slot_by_id = {str(item.get("id", "")): item for item in content_slots}
    target_by_id = {str(item.get("id", "")): item for item in hit_targets}

    def unique_refs(key: str) -> list[str]:
        values = authored.get(key, [])
        if not isinstance(values, list):
            errors.append(f"render_plan {key} must be an array")
            return []
        normalized = [str(value) for value in values]
        duplicates = sorted({value for value in normalized if normalized.count(value) > 1})
        if duplicates:
            errors.append(f"render_plan {key} has duplicate refs: {', '.join(duplicates)}")
        return normalized

    def effective_visible(component: dict) -> bool:
        current: dict | None = component
        visited: set[str] = set()
        while current is not None:
            current_id = str(current.get("id", ""))
            if current_id in visited:
                errors.append(f"render_plan component parent cycle at {current_id}")
                return False
            visited.add(current_id)
            if current.get("visible", True) is False:
                return False
            parent_id = current.get("parent")
            current = component_by_id.get(str(parent_id)) if parent_id else None
        return True

    predicates: list[dict] = []
    for component in components:
        for source_key, property_name in (("visible_when", "visible"),
                                          ("enabled_when", "enabled"),
                                          ("selected_when", "selected")):
            if source_key in component:
                predicates.append({"component_id": component["id"],
                                   "property": property_name,
                                   "predicate": component[source_key]})

    anchor_data = authored.get("anchor", {})
    if not isinstance(anchor_data, dict):
        errors.append("render_plan anchor must be an object")
        anchor_data = {}
    anchor_id = str(anchor_data.get("id", ""))
    socket = str(anchor_data.get("socket", ""))
    if not anchor_id or not socket:
        errors.append("render_plan anchor needs nonempty id and socket")
    anchor = {
        "id": anchor_id,
        "socket": socket,
        "align": str(anchor_data.get("align", "anchor_to_socket")),
        "anchor": _point(anchor_data.get("anchor"), "render_plan anchor anchor", errors),
        "offset": _point(anchor_data.get("offset", [0, 0]),
                         "render_plan anchor offset", errors),
        "resolved_local_origin": [0, 0],
    }
    safe_edge = anchor_data.get("safe_edge", {})
    if not isinstance(safe_edge, dict):
        errors.append("render_plan anchor safe_edge must be an object")
        safe_edge = {}
    minimum_left = int(safe_edge.get("left_minimum", 0))
    visible_alpha_edges = [item.get("alpha_bbox", [])[0] for item in layers
                           if item.get("visible", True) and item.get("alpha_bbox")]
    resolved_left = min(visible_alpha_edges) if visible_alpha_edges else canvas_w
    if resolved_left < minimum_left:
        errors.append(f"render_plan visible art left edge {resolved_left}px is below "
                      f"safe minimum {minimum_left}px")
    anchor["safe_edge"] = {"left_minimum": minimum_left,
                           "resolved_visible_left": resolved_left,
                           "passes": resolved_left >= minimum_left}

    reference_data = authored.get("reference")
    reference = None
    if reference_data is not None:
        if not isinstance(reference_data, dict):
            errors.append("render_plan reference must be an object")
        else:
            reference_value = reference_data.get("file")
            reference_path = ((base_dir / str(reference_value)).resolve()
                              if reference_value else None)
            if reference_path is None or not reference_path.is_file():
                errors.append(f"render_plan reference missing file: {reference_path}")
            else:
                with Image.open(reference_path) as image:
                    reference_size = [image.width, image.height]
                reference_hash = hashlib.sha256(reference_path.read_bytes()).hexdigest()
                expected_hash = reference_data.get("sha256")
                if expected_hash and str(expected_hash) != reference_hash:
                    errors.append("render_plan reference sha256 does not match file")
                reference = {"file": str(reference_value), "sha256": reference_hash,
                             "size": reference_size, "usage": "art_direction_only"}

    repeat_data = authored.get("repeat_slot")
    repeat_layer_ids: list[str] = []
    repeat_op: dict | None = None
    clip_rect: Rect | None = None
    if not isinstance(repeat_data, dict):
        errors.append("render_plan needs one repeat_slot object")
    else:
        repeat_id = str(repeat_data.get("id", ""))
        component_id = str(repeat_data.get("component", ""))
        template_component_id = str(repeat_data.get("template_component", ""))
        repeat_component = component_by_id.get(component_id)
        template_component = component_by_id.get(template_component_id)
        if not repeat_id:
            errors.append("render_plan repeat_slot needs id")
        if repeat_component is None or repeat_component.get("type") != "repeater":
            errors.append(f"render_plan repeat_slot references missing repeater {component_id}")
        if template_component is None:
            errors.append(f"render_plan repeat_slot references missing template {template_component_id}")
        repeat_layer_ids = [str(value) for value in repeat_data.get("raster_layers", [])]
        if not repeat_layer_ids or len(set(repeat_layer_ids)) != len(repeat_layer_ids):
            errors.append("render_plan repeat_slot raster_layers must be nonempty and unique")
        repeat_layers = [layer_by_id.get(layer_id) for layer_id in repeat_layer_ids]
        for layer_id, layer in zip(repeat_layer_ids, repeat_layers):
            if layer is None:
                errors.append(f"render_plan repeat_slot references missing layer {layer_id}")
        available_layers = [layer for layer in repeat_layers if layer is not None]
        capacity = repeat_data.get("capacity")
        if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity <= 0:
            errors.append("render_plan repeat_slot capacity must be a positive integer")
            capacity = 1
        if len(repeat_layer_ids) != capacity:
            errors.append("render_plan repeat_slot raster layer count must equal capacity")
        origin = [0, 0]
        stride = [0, 0]
        template_size = [0, 0]
        if available_layers:
            first_rect = Rect.parse(available_layers[0]["rect"], "render_plan repeat origin")
            origin = [first_rect.x, first_rect.y]
            template_size = [first_rect.w, first_rect.h]
            if len(available_layers) > 1:
                second_rect = Rect.parse(available_layers[1]["rect"], "render_plan repeat stride")
                stride = [second_rect.x - first_rect.x, second_rect.y - first_rect.y]
            for index, layer in enumerate(available_layers):
                layer_rect = Rect.parse(layer["rect"], f"render_plan repeat layer {index}")
                expected = [origin[0] + stride[0] * index,
                            origin[1] + stride[1] * index,
                            template_size[0], template_size[1]]
                if layer_rect.as_list() != expected:
                    errors.append(f"render_plan repeat layer {layer['id']} rect "
                                  f"{layer_rect.as_list()} breaks origin/stride {expected}")
        clip_value = repeat_data.get("clip_rect")
        try:
            clip_rect = Rect.parse(clip_value, "render_plan repeat_slot clip_rect")
            if not clip_rect.inside(canvas_w, canvas_h):
                errors.append("render_plan repeat_slot clip_rect leaves canvas")
        except (TypeError, ValueError) as exc:
            errors.append(str(exc))

        template_raster_ops: list[dict] = []
        template_rasters = repeat_data.get("template_rasters", [])
        if not isinstance(template_rasters, list):
            errors.append("render_plan repeat_slot template_rasters must be an array")
            template_rasters = []
        for index, item in enumerate(template_rasters):
            if not isinstance(item, dict):
                errors.append("render_plan repeat template rasters must be objects")
                continue
            raster_id = str(item.get("id", ""))
            asset_value = item.get("file")
            asset_path = ((base_dir / str(asset_value)).resolve()
                          if asset_value else None)
            if not raster_id or asset_path is None or not asset_path.is_file():
                errors.append(f"render_plan repeat template raster {raster_id!r} "
                              f"has missing file {asset_path}")
                continue
            try:
                local_rect = Rect.parse(item.get("rect"),
                                        f"render_plan repeat raster {raster_id}")
            except (TypeError, ValueError) as exc:
                errors.append(str(exc))
                continue
            if (local_rect.x < 0 or local_rect.y < 0 or
                    local_rect.x + local_rect.w > template_size[0] or
                    local_rect.y + local_rect.h > template_size[1]):
                errors.append(f"render_plan repeat raster {raster_id} leaves template")
            with Image.open(asset_path) as raster_image:
                intrinsic = [raster_image.width, raster_image.height]
            template_raster_ops.append({
                "id": raster_id, "kind": "raster", "order": index + 1,
                "asset": str(asset_value),
                "asset_sha256": hashlib.sha256(asset_path.read_bytes()).hexdigest(),
                "intrinsic_size": intrinsic, "rect": local_rect.as_list(),
                "opacity": float(item.get("opacity", 1.0)),
                "visible": bool(item.get("visible", True)),
                "visible_when": item.get("visible_when"),
            })

        template_text_ops: list[dict] = []
        text_defs = repeat_data.get("text_slots", [])
        if not isinstance(text_defs, list):
            errors.append("render_plan repeat_slot text_slots must be an array")
            text_defs = []
        text_ids = [str(item.get("id", "")) for item in text_defs if isinstance(item, dict)]
        duplicates = sorted({value for value in text_ids if value and text_ids.count(value) > 1})
        if duplicates:
            errors.append("render_plan repeat_slot has duplicate text slots: " + ", ".join(duplicates))
        for index, item in enumerate(text_defs):
            if not isinstance(item, dict):
                errors.append("render_plan repeat_slot text slots must be objects")
                continue
            slot_id = str(item.get("id", ""))
            source_component_id = str(item.get("component", ""))
            source_component = component_by_id.get(source_component_id)
            if not slot_id:
                errors.append("render_plan repeat text slot needs id")
            if source_component is None or source_component.get("type") != "text":
                errors.append(f"render_plan repeat text slot references missing text component "
                              f"{source_component_id}")
                continue
            try:
                local_rect = Rect.parse(item.get("rect"),
                                        f"render_plan repeat text slot {slot_id}")
            except (TypeError, ValueError) as exc:
                errors.append(str(exc))
                continue
            if (local_rect.x < 0 or local_rect.y < 0 or
                    local_rect.x + local_rect.w > template_size[0] or
                    local_rect.y + local_rect.h > template_size[1]):
                errors.append(f"render_plan repeat text slot {slot_id} leaves template")
            template_text_ops.append({
                "id": slot_id, "kind": "text",
                "order": len(template_raster_ops) + index + 1,
                "rect": local_rect.as_list(),
                "binding": source_component.get("binding"),
                "text": source_component.get("text"),
                "style": {key: source_component[key] for key in
                          ("color", "font_size", "font_weight", "text_align",
                           "max_lines", "text_overflow") if key in source_component},
                "visible": effective_visible(source_component),
            })
        template_raster = None
        if available_layers:
            first = available_layers[0]
            template_raster = {
                "id": "notification_slip_art", "kind": "raster", "order": 0,
                "asset": first["file"], "asset_sha256": first["asset_sha256"],
                "intrinsic_size": first["intrinsic_size"],
                "rect": [0, 0, template_size[0], template_size[1]],
                "opacity": first.get("opacity", 1.0), "visible": True,
            }
        template_control = None
        if template_component is not None:
            focus_outset = int(repeat_data.get("focus_outset", 2))
            hit_rect = Rect(0, 0, template_size[0], template_size[1])
            template_control = {
                "id": template_component_id, "role": template_component.get("role", "list_option"),
                "label": template_component.get("label"), "action": template_component.get("action"),
                "hit_rect": hit_rect.as_list(), "visual_rect": hit_rect.as_list(),
                "focus_rect": [-focus_outset, -focus_outset,
                               hit_rect.w + 2 * focus_outset, hit_rect.h + 2 * focus_outset],
                "enabled": bool(template_component.get("enabled", True)),
                "enabled_when": template_component.get("enabled_when"),
            }
        if repeat_component is not None:
            repeat_op = {
                "id": repeat_id, "kind": "repeat", "order": 0,
                "binding": repeat_component.get("binding"),
                "item_key": repeat_component.get("item_key"),
                "origin": origin, "stride": stride, "capacity": capacity,
                "visible_count": min(capacity, int(repeat_component.get("max_items", capacity))),
                "visible": effective_visible(repeat_component),
                "template": {"size": template_size,
                             "draw_ops": ([template_raster] if template_raster else []) +
                                         template_raster_ops + template_text_ops,
                             "control": template_control},
            }

    draw_ops: list[dict] = []
    order = 0
    for layer in sorted(layers, key=lambda item: (int(item.get("z", 0)), str(item.get("id", "")))):
        if layer.get("id") in repeat_layer_ids:
            continue
        draw_ops.append({
            "id": layer["id"], "kind": "raster", "order": order,
            "asset": layer["file"], "asset_sha256": layer["asset_sha256"],
            "intrinsic_size": layer["intrinsic_size"], "rect": layer["rect"],
            "opacity": layer.get("opacity", 1.0), "visible": bool(layer.get("visible", True)),
            "visible_when": layer.get("visible_when"),
        })
        order += 1

    for component_id in unique_refs("text_components"):
        component = component_by_id.get(component_id)
        if component is None or component.get("type") != "text":
            errors.append(f"render_plan references missing text component {component_id}")
            continue
        slot_id = str(component.get("content_slot", ""))
        slot = slot_by_id.get(slot_id)
        if slot is None:
            errors.append(f"render_plan text component {component_id} has missing content slot {slot_id}")
            continue
        draw_ops.append({
            "id": component_id, "kind": "text", "order": order, "slot_id": slot_id,
            "rect": slot["rect"], "binding": component.get("binding"),
            "text": component.get("text"),
            "style": {key: component[key] for key in
                      ("color", "font_size", "font_weight", "text_align",
                       "max_lines", "text_overflow") if key in component},
            "visible": effective_visible(component) and bool(slot.get("visible", True)),
        })
        order += 1
    if repeat_op is not None and clip_rect is not None:
        draw_ops.append({"id": "notifications_clip", "kind": "clip", "order": order,
                         "rect": clip_rect.as_list(), "draw_ops": [repeat_op]})

    controls: list[dict] = []
    for component_id in unique_refs("control_components"):
        component = component_by_id.get(component_id)
        if component is None or component.get("type") != "control":
            errors.append(f"render_plan references missing control component {component_id}")
            continue
        target_id = str(component.get("hit_target", ""))
        target = target_by_id.get(target_id)
        visual_id = str(component.get("visual_layer", ""))
        visual = layer_by_id.get(visual_id)
        if target is None:
            errors.append(f"render_plan control {component_id} has missing hit target {target_id}")
            continue
        if visual is None:
            errors.append(f"render_plan control {component_id} has missing visual layer {visual_id}")
            continue
        controls.append({
            "id": component_id, "hit_target_id": target_id,
            "role": component.get("role"), "label": component.get("label"),
            "action": component.get("action"), "hit_rect": target["rect"],
            "visual_rect": visual["rect"], "focus_rect": target["focus_rect"],
            "nav": target.get("neighbors", {}),
            "visible": (effective_visible(component) and bool(target.get("visible", True)) and
                        bool(visual.get("visible", True))),
            "enabled": bool(component.get("enabled", True)) and bool(target.get("enabled", True)),
            "selected": bool(component.get("selected", False)) or bool(target.get("selected", False)),
            "visible_when": component.get("visible_when"),
            "enabled_when": component.get("enabled_when"),
            "selected_when": component.get("selected_when"),
        })

    plan = {
        "version": 1, "state": state,
        "canvas": {"size": [canvas_w, canvas_h],
                   "dpr": int(data.get("canvas", {}).get("dpr", 1)),
                   "background": data.get("canvas", {}).get("background", [0, 0, 0, 0])},
        "reference": reference, "anchor": anchor, "draw_ops": draw_ops,
        "controls": controls, "predicates": predicates,
        "hashes": {"source_manifest_sha256": source_hash},
    }
    canonical = json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()
    plan["hashes"]["render_plan_sha256"] = hashlib.sha256(canonical).hexdigest()
    return plan, errors


def compose_ui(manifest_path: Path, out_dir: Path, *, state: str = "default",
               publish_runtime: bool = True) -> dict:
    """Assemble and validate one UI state described by ``manifest_path``."""
    manifest_path = manifest_path.resolve()
    data, base_dir = _load_manifest(manifest_path)
    canvas_data = data.get("canvas", {})
    canvas_w = int(canvas_data.get("width", 0))
    canvas_h = int(canvas_data.get("height", 0))
    if canvas_w <= 0 or canvas_h <= 0:
        raise ValueError("canvas width and height must be positive")
    background = tuple(canvas_data.get("background", [0, 0, 0, 0]))
    if len(background) != 4:
        raise ValueError("canvas background must be RGBA")
    canvas = Image.new("RGBA", (canvas_w, canvas_h), background)
    layer_overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer_draw = ImageDraw.Draw(layer_overlay)
    safe_overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    safe_draw = ImageDraw.Draw(safe_overlay)
    hit_overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    hit_draw = ImageDraw.Draw(hit_overlay)
    label_font = _font(12)

    errors: list[str] = []
    warnings: list[str] = []
    component_tree, components, breakpoints, component_errors = _compile_component_tree(
        data, base_dir, state, canvas_w, canvas_h)
    errors.extend(component_errors)
    referenced_slot_ids = {str(node["content_slot"]) for node in components
                           if node.get("content_slot")}
    referenced_target_ids = {str(node["hit_target"]) for node in components
                             if node.get("hit_target")}
    declared_layer_ids = {str(item.get("id", "")) for item in data.get("layers", [])}
    referenced_layer_ids = {
        str(value) for node in components for value in (node.get("layer"), node.get("visual_layer"))
        if value and str(value) in declared_layer_ids
    }
    authored_repeat = data.get("render_plan", {}).get("repeat_slot", {})
    if isinstance(authored_repeat, dict):
        referenced_layer_ids.update(
            str(value) for value in authored_repeat.get("raster_layers", [])
            if str(value) in declared_layer_ids)
    groups, group_errors = _resolve_groups(data, canvas_w, canvas_h)
    errors.extend(group_errors)
    safe_zones: dict[str, Rect] = {}
    for zone in data.get("safe_zones", []):
        zone_id = str(zone.get("id", ""))
        if not zone_id or zone_id in safe_zones:
            errors.append(f"invalid or duplicate safe zone id: {zone_id!r}")
            continue
        parent_id = zone.get("parent")
        if parent_id and str(parent_id) not in groups:
            errors.append(f"safe zone {zone_id} references unknown group {parent_id}")
        rect = _absolute_rect(zone.get("rect"), f"safe zone {zone_id}",
                              groups.get(str(parent_id)) if parent_id else None)
        safe_zones[zone_id] = rect
        if not rect.inside(canvas_w, canvas_h):
            errors.append(f"safe zone {zone_id} leaves canvas")
        safe_draw.rectangle([rect.x, rect.y, rect.x + rect.w - 1, rect.y + rect.h - 1],
                            outline=(45, 220, 255, 235), width=2)
        safe_draw.text((rect.x + 3, rect.y + 2), zone_id, fill=(0, 70, 90, 255), font=label_font)

    avoid_zones: dict[str, Rect] = {}
    for zone in data.get("avoid_zones", []):
        zone_id = str(zone.get("id", ""))
        if not zone_id or zone_id in avoid_zones:
            errors.append(f"invalid or duplicate avoid zone id: {zone_id!r}")
            continue
        parent_id = zone.get("parent")
        if parent_id and str(parent_id) not in groups:
            errors.append(f"avoid zone {zone_id} references unknown group {parent_id}")
        rect = _absolute_rect(zone.get("rect"), f"avoid zone {zone_id}",
                              groups.get(str(parent_id)) if parent_id else None)
        avoid_zones[zone_id] = rect
        if not rect.inside(canvas_w, canvas_h):
            errors.append(f"avoid zone {zone_id} leaves canvas")
        safe_draw.rectangle([rect.x, rect.y, rect.x + rect.w - 1, rect.y + rect.h - 1],
                            outline=(235, 70, 85, 235), width=2)
        safe_draw.text((rect.x + 3, rect.y + 2), zone_id,
                       fill=(120, 10, 20, 255), font=label_font)

    states = data.get("states", {})
    if state != "default" and state not in states:
        errors.append(f"unknown state: {state}")
    state_data = states.get(state, {})
    layer_overrides = state_data.get("layers", {}) if isinstance(state_data, dict) else {}
    declared_layer_ids = {str(item.get("id", "")) for item in data["layers"]}
    for override_id in layer_overrides:
        if override_id not in declared_layer_ids:
            errors.append(f"state {state} overrides unknown layer {override_id}")
    prepared_layers: list[dict] = []
    for raw in data["layers"]:
        layer = dict(raw)
        layer_id = str(layer.get("id", ""))
        if layer_id in layer_overrides:
            override = layer_overrides[layer_id]
            if isinstance(override, dict):
                layer.update(override)
        prepared_layers.append(layer)
    seen_ids: set[str] = set()
    seen_z: set[int] = set()
    rendered: list[dict] = []
    rendered_internal: list[dict] = []
    sorted_layers = sorted(prepared_layers,
                           key=lambda item: (int(item.get("z", 0)), str(item.get("id", ""))))
    for raw in sorted_layers:
        layer = dict(raw)
        layer_id = str(layer.get("id", ""))
        if not layer_id or layer_id in seen_ids:
            errors.append(f"invalid or duplicate layer id: {layer_id!r}")
            continue
        seen_ids.add(layer_id)
        if layer_id in layer_overrides and not isinstance(layer_overrides[layer_id], dict):
            errors.append(f"state override for {layer_id} must be an object")
            continue
        layer_visible = layer.get("visible", True) is not False
        if not layer_visible and layer_id not in referenced_layer_ids:
            continue
        layer_z = int(layer.get("z", 0))
        if layer_z in seen_z and not data.get("allow_shared_z", False):
            errors.append(f"duplicate z order {layer_z}; every layer needs an explicit depth")
        seen_z.add(layer_z)
        file_value = layer.get("file")
        if not file_value:
            errors.append(f"layer {layer_id} has no file")
            continue
        source_path = (base_dir / str(file_value)).resolve()
        if not source_path.is_file():
            errors.append(f"layer {layer_id} missing file: {source_path}")
            continue
        source = Image.open(source_path).convert("RGBA")
        intrinsic_size = [source.width, source.height]
        asset_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        parent_id = layer.get("parent")
        if parent_id and str(parent_id) not in groups:
            errors.append(f"layer {layer_id} references unknown group {parent_id}")
        rect = _resolve_layer_rect(layer, source,
                                   groups.get(str(parent_id)) if parent_id else None)
        if not rect.inside(canvas_w, canvas_h):
            errors.append(f"layer {layer_id} rect {rect.as_list()} leaves canvas")
        if source.size != (rect.w, rect.h):
            sx = rect.w / source.width
            sy = rect.h / source.height
            distortion = abs(sx - sy) / max(sx, sy)
            limit = float(layer.get("max_aspect_distortion", data.get("max_aspect_distortion", 0.02)))
            if distortion > limit and not layer.get("allow_nonuniform_scale", False):
                errors.append(
                    f"layer {layer_id} non-uniform scale {sx:.3f}x{sy:.3f} "
                    f"distorts aspect by {distortion:.3f} (limit {limit:.3f})")
            max_upscale = float(layer.get("max_upscale", data.get("max_upscale", 1.0)))
            if max(sx, sy) > max_upscale:
                errors.append(f"layer {layer_id} upscales {max(sx, sy):.3f}x "
                              f"beyond policy {max_upscale:.3f}x")
            source = source.resize((rect.w, rect.h), Image.Resampling.LANCZOS)
        opacity = max(0.0, min(1.0, float(layer.get("opacity", 1.0))))
        if opacity < 1.0:
            alpha = np.asarray(source.getchannel("A"), dtype=np.float32)
            source.putalpha(Image.fromarray(np.rint(alpha * opacity).astype(np.uint8), "L"))
        if layer_visible:
            canvas.alpha_composite(source, (rect.x, rect.y))
        alpha_rect = _alpha_bbox(source, rect.x, rect.y)
        required_zone = layer.get("inside_safe_zone")
        if required_zone:
            zone = safe_zones.get(str(required_zone))
            if zone is None:
                errors.append(f"layer {layer_id} references unknown safe zone {required_zone}")
            elif alpha_rect and not zone.contains(alpha_rect):
                errors.append(f"layer {layer_id} visible pixels leave safe zone {required_zone}")
        for avoid_id in layer.get("outside_avoid_zones", []):
            zone = avoid_zones.get(str(avoid_id))
            if zone is None:
                errors.append(f"layer {layer_id} references unknown avoid zone {avoid_id}")
            elif alpha_rect and alpha_rect.intersection_area(zone) > 0:
                errors.append(f"layer {layer_id} visible pixels enter avoid zone {avoid_id}")
        rendered.append({"id": layer_id, "z": layer_z,
                         "file": str(file_value), "resolved_file": str(source_path),
                         "asset_sha256": asset_hash,
                         "intrinsic_size": intrinsic_size,
                         "fit": layer.get("fit", "exact"), "opacity": opacity,
                         "visible": layer_visible,
                         "visible_when": layer.get("visible_when"),
                         "rect": rect.as_list(),
                         "alpha_bbox": alpha_rect.as_list() if alpha_rect else None})
        rendered_internal.append({"id": layer_id, "z": layer_z,
                                  "_rect": rect, "_image": source,
                                  "visible": layer_visible,
                                  "visible_when": layer.get("visible_when"),
                                  "is_background": bool(layer.get("is_background", False))})
        if layer_visible:
            layer_draw.rectangle([rect.x, rect.y, rect.x + rect.w - 1, rect.y + rect.h - 1],
                                 outline=(255, 78, 198, 220), width=2)
            layer_draw.text((rect.x + 3, rect.y + 2), f"{layer_id} z{layer_z}",
                            fill=(255, 255, 255, 255), stroke_width=2,
                            stroke_fill=(50, 0, 35, 255), font=label_font)

    allowed_overlaps = {frozenset((str(pair[0]), str(pair[1])))
                        for pair in data.get("allowed_overlaps", [])
                        if isinstance(pair, (list, tuple)) and len(pair) == 2}
    overlap_report: list[dict] = []
    occupancy = np.zeros((canvas_h, canvas_w), dtype=np.uint16)
    for item in rendered_internal:
        if item["is_background"] or not item.get("visible", True):
            continue
        rect = item["_rect"]
        occupancy[rect.y:rect.y + rect.h, rect.x:rect.x + rect.w] += (
            np.asarray(item["_image"].getchannel("A")) > 16).astype(np.uint16)
    for index, first in enumerate(rendered_internal):
        if first["is_background"] or not first.get("visible", True):
            continue
        for second in rendered_internal[index + 1:]:
            if second["is_background"] or not second.get("visible", True):
                continue
            pixels = _alpha_overlap(first, second, canvas_w, canvas_h)
            if pixels <= 0:
                continue
            pair = frozenset((first["id"], second["id"]))
            declared = pair in allowed_overlaps
            overlap_report.append({"layers": sorted(pair), "pixels": pixels,
                                   "declared": declared})
            if not declared:
                errors.append(f"layers {first['id']} and {second['id']} overlap by "
                              f"{pixels} visible pixels without allowed_overlaps")
    for pair in allowed_overlaps:
        if not pair.issubset(declared_layer_ids):
            errors.append("allowed_overlaps references unknown layer: " + ", ".join(sorted(pair)))

    slot_overrides = state_data.get("content_slots", {}) if isinstance(state_data, dict) else {}
    declared_slot_ids = {str(item.get("id", "")) for item in data.get("content_slots", [])}
    for override_id in slot_overrides:
        if override_id not in declared_slot_ids:
            errors.append(f"state {state} overrides unknown content slot {override_id}")
    content_slots: list[dict] = []
    seen_slot_ids: set[str] = set()
    for raw_slot in data.get("content_slots", []):
        slot = dict(raw_slot)
        slot_id = str(slot.get("id", ""))
        if slot_id in slot_overrides and isinstance(slot_overrides[slot_id], dict):
            slot.update(slot_overrides[slot_id])
        slot_visible = slot.get("visible", True) is not False
        if not slot_visible and slot_id not in referenced_slot_ids:
            continue
        if not slot_id or slot_id in seen_slot_ids:
            errors.append(f"invalid or duplicate content slot id: {slot_id!r}")
            continue
        seen_slot_ids.add(slot_id)
        parent_id = slot.get("parent")
        if parent_id and str(parent_id) not in groups:
            errors.append(f"content slot {slot_id} references unknown group {parent_id}")
        rect = _absolute_rect(slot.get("rect"), f"content slot {slot_id}",
                              groups.get(str(parent_id)) if parent_id else None)
        if not rect.inside(canvas_w, canvas_h):
            errors.append(f"content slot {slot_id} leaves canvas")
        target_zone = slot.get("inside_safe_zone")
        if target_zone:
            zone = safe_zones.get(str(target_zone))
            if zone is None:
                errors.append(f"content slot {slot_id} references unknown safe zone {target_zone}")
            elif not zone.contains(rect):
                errors.append(f"content slot {slot_id} leaves safe zone {target_zone}")
        minimum_font = float(slot.get("minimum_font_size", 13))
        if minimum_font < 12:
            errors.append(f"content slot {slot_id} minimum font {minimum_font:g}px is below 12px")
        max_lines = int(slot.get("max_lines", 1))
        font_family = str(slot.get("font_family", "system-ui"))
        font_weight = int(slot.get("font_weight", 400))
        text_align = str(slot.get("text_align", "left"))
        if text_align not in {"left", "center", "right"}:
            errors.append(f"content slot {slot_id} has invalid text_align {text_align}")
        sample_texts = [str(value) for value in slot.get("sample_texts", [])]
        preview_text = str(slot.get("preview_text", ""))
        sample_font = _font(max(1, round(minimum_font)), font_weight)
        for sample in sample_texts:
            wrapped = _wrap_lines(sample, sample_font, rect.w)
            if len(wrapped) > max_lines:
                errors.append(f"content slot {slot_id} sample needs {len(wrapped)} lines "
                              f"but allows {max_lines}: {sample!r}")
        preview_lines = preview_text.splitlines()
        if preview_text and len(preview_lines) > max_lines:
            errors.append(f"content slot {slot_id} preview exceeds {max_lines} lines")
        for sample in preview_lines:
            bbox = sample_font.getbbox(sample)
            sample_width = bbox[2] - bbox[0]
            sample_height = bbox[3] - bbox[1]
            if sample_width > rect.w:
                errors.append(f"content slot {slot_id} sample text does not fit: {sample!r} "
                              f"is {sample_width}px wide for {rect.w}px")
            if sample_height > rect.h:
                errors.append(f"content slot {slot_id} sample text is {sample_height}px tall "
                              f"for {rect.h}px")
        content_slots.append({"id": slot_id, "rect": rect.as_list(),
                              "visible": slot_visible,
                              "minimum_font_size": minimum_font,
                              "max_lines": max_lines,
                              "role": slot.get("role", "text"),
                              "font_family": font_family,
                              "font_weight": font_weight,
                              "text_align": text_align,
                              "sample_texts": sample_texts,
                              "preview_text": preview_text,
                              "preview_color": slot.get("preview_color", [23, 59, 79, 255])})
        safe_draw.rectangle([rect.x, rect.y, rect.x + rect.w - 1, rect.y + rect.h - 1],
                            outline=(165, 75, 230, 235), width=2)
        safe_draw.text((rect.x + 3, rect.y + 2), slot_id,
                       fill=(80, 25, 120, 255), font=label_font)

    # The assembled/contact-sheet preview includes representative live copy so
    # title baselines, filter labels, footer actions, and long text fixtures are
    # reviewed with the physical art instead of as empty rectangles.
    content_draw = ImageDraw.Draw(canvas)
    for slot in content_slots:
        if not slot.get("visible", True):
            continue
        preview = slot.get("preview_text", "")
        if not preview:
            continue
        rect = Rect.parse(slot["rect"], f"content slot {slot['id']} preview")
        font = _font(max(1, round(float(slot["minimum_font_size"]))),
                     int(slot.get("font_weight", 400)))
        color = tuple(slot.get("preview_color", [23, 59, 79, 255]))
        align = slot.get("text_align", "left")
        bbox = content_draw.multiline_textbbox((0, 0), preview, font=font,
                                               spacing=2, align=align)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        if align == "center":
            x = rect.x + (rect.w - text_width) / 2.0
        elif align == "right":
            x = rect.x + rect.w - text_width
        else:
            x = rect.x
        y = rect.y + (rect.h - text_height) / 2.0 - bbox[1]
        content_draw.multiline_text((x, y), preview, font=font, fill=color,
                                    spacing=2, align=align)

    target_overrides = state_data.get("hit_targets", {}) if isinstance(state_data, dict) else {}
    declared_target_ids = {str(item.get("id", "")) for item in data.get("hit_targets", [])}
    for override_id in target_overrides:
        if override_id not in declared_target_ids:
            errors.append(f"state {state} overrides unknown hit target {override_id}")
    rendered_by_id = {item["id"]: item for item in rendered_internal}
    targets: list[dict] = []
    target_rects: dict[str, Rect] = {}
    target_visibility: dict[str, bool] = {}
    seen_target_ids: set[str] = set()
    for raw_target in data.get("hit_targets", []):
        target = dict(raw_target)
        target_id = str(target.get("id", ""))
        if target_id in target_overrides and isinstance(target_overrides[target_id], dict):
            target.update(target_overrides[target_id])
        target_visible = target.get("visible", True) is not False
        if not target_visible and target_id not in referenced_target_ids:
            continue
        if not target_id or target_id in seen_target_ids:
            errors.append(f"invalid or duplicate hit target id: {target_id!r}")
            continue
        seen_target_ids.add(target_id)
        parent_id = target.get("parent")
        if parent_id and str(parent_id) not in groups:
            errors.append(f"hit target {target_id} references unknown group {parent_id}")
        rect = _absolute_rect(target.get("rect"), f"hit target {target_id}",
                              groups.get(str(parent_id)) if parent_id else None)
        if not rect.inside(canvas_w, canvas_h):
            errors.append(f"hit target {target_id} leaves canvas")
        minimum = int(target.get("minimum", 44))
        if rect.w < minimum or rect.h < minimum:
            errors.append(f"hit target {target_id} is {rect.w}x{rect.h}, below {minimum}x{minimum}")
        target_zone = target.get("inside_safe_zone")
        if target_zone:
            zone = safe_zones.get(str(target_zone))
            if zone is None:
                errors.append(f"hit target {target_id} references unknown safe zone {target_zone}")
            elif not zone.contains(rect):
                errors.append(f"hit target {target_id} leaves safe zone {target_zone}")
        visual_id = target.get("visual_layer")
        if visual_id:
            visual = rendered_by_id.get(str(visual_id))
            if visual is None:
                errors.append(f"hit target {target_id} references missing visual layer {visual_id}")
            else:
                vcx, vcy = visual["_rect"].center()
                tcx, tcy = rect.center()
                drift = ((vcx - tcx) ** 2 + (vcy - tcy) ** 2) ** 0.5
                maximum = float(target.get("max_center_drift", 2.0))
                if drift > maximum:
                    errors.append(f"hit target {target_id} center drifts {drift:.2f}px "
                                  f"from visual {visual_id} (limit {maximum:.2f}px)")
        focus_outset = int(target.get("focus_outset", 4))
        focus_rect = Rect(rect.x - focus_outset, rect.y - focus_outset,
                          rect.w + focus_outset * 2, rect.h + focus_outset * 2)
        if not focus_rect.inside(canvas_w, canvas_h):
            errors.append(f"hit target {target_id} focus bounds leave canvas")
        target_rects[target_id] = rect
        target_visibility[target_id] = target_visible
        targets.append({"id": target_id, "rect": rect.as_list(),
                        "visible": target_visible,
                        "role": target.get("role", "button"),
                        "label": target.get("label", ""),
                        "enabled": bool(target.get("enabled", True)),
                        "selected": bool(target.get("selected", False)),
                        "preview_interaction": str(target.get("preview_interaction", "")),
                        "focus_rect": focus_rect.as_list(),
                        "visual_layer": visual_id,
                        "neighbors": target.get("neighbors", {})})
        if target_visible:
            hit_draw.rectangle([rect.x, rect.y, rect.x + rect.w - 1, rect.y + rect.h - 1],
                               fill=(255, 205, 50, 45), outline=(255, 175, 0, 255), width=2)
            hit_draw.text((rect.x + 3, rect.y + 2), target_id,
                          fill=(70, 38, 0, 255), font=label_font)
        if not target_visible:
            continue
        visual = rendered_by_id.get(str(visual_id)) if visual_id else None
        preview_rect = visual["_rect"] if visual else rect
        selected = bool(target.get("selected", False))
        interaction = str(target.get("preview_interaction", ""))
        if selected:
            content_draw.rounded_rectangle(
                [preview_rect.x - 1, preview_rect.y - 1,
                 preview_rect.x + preview_rect.w, preview_rect.y + preview_rect.h],
                radius=8, outline=(255, 194, 71, 255), width=3)
        if interaction == "focus":
            content_draw.rounded_rectangle(
                [focus_rect.x, focus_rect.y,
                 focus_rect.x + focus_rect.w - 1, focus_rect.y + focus_rect.h - 1],
                radius=9, outline=(255, 235, 154, 255), width=3)
        elif interaction == "hover":
            content_draw.rounded_rectangle(
                [preview_rect.x, preview_rect.y,
                 preview_rect.x + preview_rect.w - 1,
                 preview_rect.y + preview_rect.h - 1],
                radius=8, fill=(255, 229, 138, 45), outline=(255, 213, 105, 190), width=2)
        elif interaction == "pressed":
            content_draw.rounded_rectangle(
                [preview_rect.x, preview_rect.y + 2,
                 preview_rect.x + preview_rect.w - 1,
                 preview_rect.y + preview_rect.h + 1],
                radius=8, fill=(23, 59, 79, 55), outline=(106, 90, 67, 210), width=2)

    allowed_hit_overlaps = {frozenset((str(pair[0]), str(pair[1])))
                            for pair in data.get("allowed_hit_overlaps", [])
                            if isinstance(pair, (list, tuple)) and len(pair) == 2}
    target_ids = list(target_rects)
    for index, first_id in enumerate(target_ids):
        first_rect = target_rects[first_id]
        for second_id in target_ids[index + 1:]:
            if not target_visibility[first_id] or not target_visibility[second_id]:
                continue
            area = first_rect.intersection_area(target_rects[second_id])
            if area and frozenset((first_id, second_id)) not in allowed_hit_overlaps:
                errors.append(f"hit targets {first_id} and {second_id} overlap by {area}px")
    for target in targets:
        for direction, neighbor in target.get("neighbors", {}).items():
            if direction not in {"left", "right", "up", "down"}:
                errors.append(f"hit target {target['id']} has invalid neighbor direction {direction}")
            if str(neighbor) not in target_rects:
                errors.append(f"hit target {target['id']} references unavailable neighbor {neighbor}")

    # Interaction washes are drawn over the hardware, then representative
    # live copy is redrawn so pressed/hovered controls move and tint as one
    # object without obscuring their labels.
    for slot in content_slots:
        if not slot.get("visible", True):
            continue
        preview = slot.get("preview_text", "")
        if not preview:
            continue
        rect = Rect.parse(slot["rect"], f"content slot {slot['id']} preview")
        font = _font(max(1, round(float(slot["minimum_font_size"]))),
                     int(slot.get("font_weight", 400)))
        color = tuple(slot.get("preview_color", [23, 59, 79, 255]))
        align = slot.get("text_align", "left")
        bbox = content_draw.multiline_textbbox((0, 0), preview, font=font,
                                               spacing=2, align=align)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        x = (rect.x + (rect.w - text_width) / 2.0 if align == "center" else
             rect.x + rect.w - text_width if align == "right" else rect.x)
        y = rect.y + (rect.h - text_height) / 2.0 - bbox[1]
        content_draw.multiline_text((x, y), preview, font=font, fill=color,
                                    spacing=2, align=align)

    golden_report = None
    golden_data = data.get("golden")
    if golden_data:
        golden_path = (base_dir / str(golden_data.get("file", ""))).resolve()
        if not golden_path.is_file():
            errors.append(f"golden image missing: {golden_path}")
        else:
            golden = Image.open(golden_path).convert("RGBA")
            if golden.size != canvas.size:
                errors.append(f"golden image size {golden.size} != canvas {canvas.size}")
            else:
                diff = np.abs(np.asarray(canvas, dtype=np.int16) -
                              np.asarray(golden, dtype=np.int16))
                rmse = float(np.sqrt(np.mean(diff.astype(np.float64) ** 2)))
                changed = int((diff.max(axis=-1) > int(golden_data.get("pixel_tolerance", 0))).sum())
                golden_report = {"file": str(golden_path), "rmse": rmse,
                                 "changed_pixels": changed}
                if rmse > float(golden_data.get("max_rmse", 0.0)):
                    errors.append(f"assembled image differs from golden: rmse {rmse:.3f}")

    out_dir.mkdir(parents=True, exist_ok=True)
    assembled_path = out_dir / f"assembled-{state}.png"
    layers_path = out_dir / f"layer-bounds-{state}.png"
    safe_path = out_dir / f"safe-zones-{state}.png"
    hits_path = out_dir / f"hit-targets-{state}.png"
    occlusion_path = out_dir / f"occlusion-heatmap-{state}.png"
    canvas.save(assembled_path)
    Image.alpha_composite(canvas, layer_overlay).save(layers_path)
    Image.alpha_composite(canvas, safe_overlay).save(safe_path)
    Image.alpha_composite(canvas, hit_overlay).save(hits_path)
    heat = np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)
    heat[..., 0] = np.where(occupancy > 1, 255, np.where(occupancy == 1, 50, 0))
    heat[..., 1] = np.where(occupancy > 1, 45, np.where(occupancy == 1, 180, 0))
    heat[..., 3] = np.where(occupancy > 0, 180, 0)
    Image.fromarray(heat, "RGBA").save(occlusion_path)
    sheet = Image.new("RGBA", (canvas_w * 2, canvas_h * 2), (26, 33, 45, 255))
    sheet.alpha_composite(canvas, (0, 0))
    sheet.alpha_composite(Image.alpha_composite(canvas, layer_overlay), (canvas_w, 0))
    sheet.alpha_composite(Image.alpha_composite(canvas, safe_overlay), (0, canvas_h))
    sheet.alpha_composite(Image.alpha_composite(canvas, hit_overlay), (canvas_w, canvas_h))
    sheet_path = out_dir / f"verification-sheet-{state}.png"
    sheet.save(sheet_path)

    if not data.get("hit_targets"):
        warnings.append("manifest has no hit_targets")
    source_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    runtime_layers = [{key: value for key, value in item.items()
                       if key != "resolved_file"}
                      for item in rendered]
    emitted_layer_ids = {item["id"] for item in runtime_layers}
    for layer in prepared_layers:
        layer_id = str(layer.get("id", ""))
        if layer_id not in referenced_layer_ids or layer_id in emitted_layer_ids:
            continue
        source_value = layer.get("file")
        source_path = (base_dir / str(source_value)).resolve() if source_value else None
        if source_path is None or not source_path.is_file():
            errors.append(f"referenced hidden layer {layer_id} missing file: {source_path}")
            continue
        with Image.open(source_path) as hidden_source:
            intrinsic_size = [hidden_source.width, hidden_source.height]
            rect = _resolve_layer_rect(
                layer, hidden_source,
                groups.get(str(layer.get("parent"))) if layer.get("parent") else None)
        runtime_layers.append({
            "id": layer_id,
            "z": int(layer.get("z", 0)),
            "file": str(source_value),
            "asset_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
            "intrinsic_size": intrinsic_size,
            "fit": str(layer.get("fit", "exact")),
            "opacity": max(0.0, min(1.0, float(layer.get("opacity", 1.0)))),
            "rect": rect.as_list(),
            "alpha_bbox": None,
            "visible": False,
        })
    runtime_layers.sort(key=lambda item: (int(item.get("z", 0)), str(item.get("id", ""))))
    runtime_manifest = {
        "schema_version": data["schema_version"], "name": data.get("name", manifest_path.stem),
        "source_manifest_sha256": source_hash, "state": state,
        "source_manifest": data.get("runtime_source_manifest", manifest_path.name),
        "canvas": [canvas_w, canvas_h],
        "groups": {key: value.as_list() for key, value in groups.items()},
        "layers": runtime_layers,
        "safe_zones": {key: value.as_list() for key, value in safe_zones.items()},
        "content_slots": content_slots, "hit_targets": targets,
    }
    render_plan, render_plan_errors = _compile_render_plan(
        data, base_dir, state, canvas_w, canvas_h, source_hash,
        components, runtime_layers, content_slots, targets)
    errors.extend(render_plan_errors)
    if render_plan is not None:
        runtime_manifest["render_plan"] = render_plan
    if data["schema_version"] == 2:
        runtime_manifest.update({
            "component_tree": component_tree,
            "components": components,
            "breakpoints": breakpoints,
        })
    runtime_path = out_dir / f"runtime-layout-{state}.json"
    if not errors and publish_runtime:
        temporary = runtime_path.with_suffix(runtime_path.suffix + ".tmp")
        temporary.write_text(json.dumps(runtime_manifest, indent=2) + "\n")
        os.replace(temporary, runtime_path)
    report = {
        "pass": not errors, "schema_version": data["schema_version"],
        "name": data.get("name", manifest_path.stem), "state": state,
        "manifest": str(manifest_path), "canvas": [canvas_w, canvas_h],
        "source_manifest_sha256": source_hash, "groups": runtime_manifest["groups"],
        "layers": rendered, "overlaps": overlap_report,
        "safe_zones": {key: value.as_list() for key, value in safe_zones.items()},
        "avoid_zones": {key: value.as_list() for key, value in avoid_zones.items()},
        "content_slots": content_slots, "hit_targets": targets,
        "component_tree": component_tree, "components": components,
        "breakpoints": breakpoints,
        "render_plan": render_plan,
        "golden": golden_report, "errors": errors, "warnings": warnings,
        "outputs": {"assembled": str(assembled_path), "layer_bounds": str(layers_path),
                    "safe_zones": str(safe_path), "hit_targets": str(hits_path),
                    "occlusion_heatmap": str(occlusion_path),
                    "verification_sheet": str(sheet_path),
                    "runtime_layout": str(runtime_path) if not errors else None},
        "_runtime_manifest": runtime_manifest,
    }
    public_report = {key: value for key, value in report.items()
                     if not key.startswith("_")}
    (out_dir / f"validation-{state}.json").write_text(
        json.dumps(public_report, indent=2) + "\n")
    return report


def _replace_path_prefix(value: Any, old: Path, new: Path) -> Any:
    """Rewrite report-only staging paths without mutating runtime contracts."""
    if isinstance(value, str) and value.startswith(str(old)):
        return str(new) + value[len(str(old)):]
    if isinstance(value, list):
        return [_replace_path_prefix(item, old, new) for item in value]
    if isinstance(value, dict):
        return {key: _replace_path_prefix(item, old, new) for key, item in value.items()}
    return value


def _safe_bundle_target(manifest_path: Path, out_dir: Path) -> Path:
    requested = out_dir.expanduser()
    normalized = Path(os.path.abspath(requested))
    resolved_target = normalized.resolve(strict=False)
    protected = {
        Path(resolved_target.anchor),
        Path.home().resolve(),
        Path.cwd().resolve(),
        manifest_path.parent.resolve(),
    }
    if resolved_target in protected:
        raise ValueError(f"refusing broad ui-compose bundle target: {normalized}")
    if normalized.exists() and normalized.is_symlink():
        raise ValueError(f"refusing symlinked ui-compose bundle target: {normalized}")
    return normalized


def compose_all_states(manifest_path: Path, out_dir: Path) -> dict:
    """Compile and transactionally publish a complete, hash-bound UI bundle."""
    manifest_path = manifest_path.resolve()
    out_dir = _safe_bundle_target(manifest_path, out_dir)
    data, _ = _load_manifest(manifest_path)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(tempfile.mkdtemp(
        prefix=f".{out_dir.name}.staging-", dir=out_dir.parent))
    state_names = ["default", *sorted(data.get("states", {}).keys())]
    reports = [compose_ui(manifest_path, staging_dir, state=state,
                          publish_runtime=False) for state in state_names]
    images = [Image.open(report["outputs"]["assembled"]).convert("RGBA") for report in reports]
    width, height = images[0].size
    cols = min(3, len(images))
    rows = (len(images) + cols - 1) // cols
    header = 24
    sheet = Image.new("RGBA", (width * cols, (height + header) * rows), (26, 33, 45, 255))
    draw = ImageDraw.Draw(sheet)
    for index, (state, image) in enumerate(zip(state_names, images)):
        x = (index % cols) * width
        y = (index // cols) * (height + header)
        draw.text((x + 8, y + 4), state, fill=(255, 255, 255, 255), font=_font(14))
        sheet.alpha_composite(image, (x, y + header))
    sheet_path = staging_dir / "all-states-contact-sheet.png"
    sheet.save(sheet_path)
    passed = all(report["pass"] for report in reports)
    index_path = staging_dir / "runtime-layout-index.json"
    if passed:
        state_files = {}
        for state, report in zip(state_names, reports):
            runtime_path = Path(report["outputs"]["runtime_layout"])
            runtime_path.write_text(json.dumps(report["_runtime_manifest"], indent=2) + "\n")
            state_files[state] = {
                "file": runtime_path.name,
                "sha256": hashlib.sha256(runtime_path.read_bytes()).hexdigest(),
            }
        bundle_payload = {
            "source_manifest_sha256": reports[0]["source_manifest_sha256"],
            "states": state_files,
        }
        bundle_hash = hashlib.sha256(json.dumps(
            bundle_payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        index = {
            "schema_version": data["schema_version"],
            "name": data.get("name", manifest_path.stem),
            "source_manifest": data.get("runtime_source_manifest", manifest_path.name),
            "source_manifest_sha256": reports[0]["source_manifest_sha256"],
            "bundle_sha256": bundle_hash,
            "states": state_files,
        }
        index_path.write_text(json.dumps(index, indent=2) + "\n")
    public_reports = [{key: value for key, value in report.items()
                       if not key.startswith("_")} for report in reports]
    summary = {"pass": passed,
               "states": state_names, "reports": public_reports,
               "contact_sheet": str(sheet_path),
               "runtime_index": str(index_path) if passed else None}
    if not passed:
        (staging_dir / "all-states-validation.json").write_text(
            json.dumps(summary, indent=2) + "\n")
        failure_path = out_dir.with_name(f"{out_dir.name}.failed-validation.json")
        temporary = failure_path.with_suffix(failure_path.suffix + ".tmp")
        temporary.write_text(json.dumps(summary, indent=2) + "\n")
        os.replace(temporary, failure_path)
        summary["failed_staging_dir"] = str(staging_dir)
        return summary

    # Reports should refer to the final bundle, not the private staging path.
    final_summary = _replace_path_prefix(summary, staging_dir, out_dir)
    for state, report in zip(state_names, final_summary["reports"]):
        (staging_dir / f"validation-{state}.json").write_text(
            json.dumps(report, indent=2) + "\n")
    (staging_dir / "all-states-validation.json").write_text(
        json.dumps(final_summary, indent=2) + "\n")

    last_good = out_dir.with_name(f"{out_dir.name}.last-good")
    archived_last_good: Path | None = None
    moved_current = False
    try:
        if last_good.exists():
            archived_last_good = last_good.with_name(
                f"{last_good.name}.{uuid.uuid4().hex[:12]}")
            os.replace(last_good, archived_last_good)
        if out_dir.exists():
            os.replace(out_dir, last_good)
            moved_current = True
        os.replace(staging_dir, out_dir)
    except Exception:
        if moved_current and last_good.exists() and not out_dir.exists():
            os.replace(last_good, out_dir)
        if archived_last_good is not None and archived_last_good.exists() and not last_good.exists():
            os.replace(archived_last_good, last_good)
        raise
    return final_summary


def compare_runtime_artifacts(generated_dir: Path, checked_dir: Path) -> list[str]:
    """Return exact byte-level drift between generated and checked-in layouts."""
    names = {path.name for path in generated_dir.glob("runtime-layout-*.json")}
    names.add("runtime-layout-index.json")
    checked_names = {path.name for path in checked_dir.glob("runtime-layout-*.json")}
    if (checked_dir / "runtime-layout-index.json").is_file():
        checked_names.add("runtime-layout-index.json")
    errors: list[str] = []
    for name in sorted(names | checked_names):
        generated = generated_dir / name
        checked = checked_dir / name
        if not generated.is_file():
            errors.append(f"unexpected checked-in runtime artifact: {name}")
        elif not checked.is_file():
            errors.append(f"missing checked-in runtime artifact: {name}")
        elif generated.read_bytes() != checked.read_bytes():
            errors.append(f"checked-in runtime artifact is stale: {name}")
    return errors
