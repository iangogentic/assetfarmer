"""assetfarmer CLI.

Subcommands:
  character    grid-sheet animation pipeline for a character action
  object       same pipeline with 2-4 frame loop presets (flicker/pulse/sway/steam)
  environment  cut a plate into parallax planes + inpainted base
  cutout       single frame: (generate ->) despill -> RGBA PNG
  brief        emit a Dreamina/Seedance i2v handoff for locomotion
  adopt        migrate pipeline output into the characters/objects/scenes registry
  state        generate a semantic state for a registered object (composite-back)
  transition   generate an endpoint-locked transition strip between two states
  scenevar     generate a scene variant plate + extract its lighting overlay
  ui-compose   assemble and verify layered UI from one geometry manifest
  ui-kit       split one despilled UI atlas into named production assets
  apply-curation  drop review-rejected frames from a run and repack
  selfcheck    run the deterministic test suite (tests/run_tests.py)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _provider(args):
    from .providers import get_provider
    return get_provider(args.provider)


def _print(report: dict) -> None:
    json.dump(report, sys.stdout, indent=1)
    print()


def cmd_character(args) -> int:
    from .pipeline import run_strip
    report = run_strip(
        provider=_provider(args), name=args.name, action=args.action,
        frames=args.frames, anchor=Path(args.anchor), out_root=Path(args.out),
        subject=args.subject, style=args.style,
        style_ref=Path(args.style_ref) if args.style_ref else None,
        script=args.script, fps=args.fps, slice_mode=args.slice_mode,
        site_export=Path(args.site_export) if args.site_export else None,
        feet_ratio=args.feet_ratio, subject_height_ratio=args.subject_height_ratio)
    _print(report)
    return 0 if report["pass"] else 2


OBJECT_PRESETS = {"flicker": 3, "pulse": 4, "sway": 4, "steam": 4}


def cmd_object(args) -> int:
    from .pipeline import run_strip
    frames = args.frames or OBJECT_PRESETS[args.preset]
    if not 2 <= frames <= 4:
        raise SystemExit("object loops are 2-4 frames; use `character` for longer actions")
    report = run_strip(
        provider=_provider(args), name=args.name, action=args.preset,
        frames=frames, anchor=Path(args.anchor), out_root=Path(args.out),
        subject=args.subject, style=args.style,
        style_ref=Path(args.style_ref) if args.style_ref else None,
        script=args.script, fps=args.fps, slice_mode=args.slice_mode,
        site_export=Path(args.site_export) if args.site_export else None,
        feet_ratio=args.feet_ratio, subject_height_ratio=args.subject_height_ratio)
    _print(report)
    return 0 if report["pass"] else 2


def cmd_environment(args) -> int:
    from .layers import composite_check, cut_planes
    regions = json.loads(Path(args.regions).read_text())
    manifest = cut_planes(Path(args.plate), regions, Path(args.out), refine=args.refine)
    check = composite_check(Path(args.out), source=Path(args.plate))
    _print({"planes": [p["name"] for p in manifest["planes"]],
            "out": args.out, "refine": args.refine, "composite_check": check})
    return 0


def cmd_adopt(args) -> int:
    from . import registry
    root = Path(args.root)
    if args.kind == "character":
        p = registry.adopt_character(root, args.name, Path(args.anchor),
                                     Path(args.runs) if args.runs else None, args.style)
    elif args.kind == "object":
        p = registry.adopt_object(root, args.name, Path(args.anchor),
                                  Path(args.runs) if args.runs else None, args.style,
                                  idle_state=args.idle_state)
    else:
        p = registry.adopt_scene(root, args.name, Path(args.plate),
                                 Path(args.planes) if args.planes else None, args.style)
    _print({"adopted": args.name, "kind": args.kind, "identity": str(p)})
    return 0


def _find_asset(args):
    from .registry import find_asset
    return find_asset(Path(args.root), args.name)


def cmd_state(args) -> int:
    from .states import run_state
    region = tuple(int(v) for v in args.region.split(",")) if args.region else None
    report = run_state(
        provider=_provider(args), asset=_find_asset(args), to_state=args.to,
        delta=args.delta or f"the object switched to its {args.to} state",
        from_state=getattr(args, "from"), subject=args.subject or "",
        style=args.style, style_ref=Path(args.style_ref) if args.style_ref else None,
        region=region, emissive=args.emissive, pick=args.pick,
        slice_mode=args.slice_mode)
    _print(report)
    return 0 if report["pass"] else 2


def cmd_transition(args) -> int:
    from .states import run_transition
    report = run_transition(
        provider=_provider(args), asset=_find_asset(args),
        from_state=args.from_state, to_state=args.to_state,
        frames=args.frames, fps=args.fps, delta=args.delta or "",
        subject=args.subject or "", style=args.style,
        style_ref=Path(args.style_ref) if args.style_ref else None,
        slice_mode=args.slice_mode)
    _print(report)
    return 0 if report["pass"] else 2


def cmd_scenevar(args) -> int:
    from .scenes import run_scenevar
    report = run_scenevar(
        provider=_provider(args), asset=_find_asset(args), variant=args.variant,
        delta=args.delta or "", style=args.style,
        strengths=tuple(float(s) for s in args.strengths.split(",")))
    _print(report)
    return 0 if report["pass"] else 2


def cmd_apply_curation(args) -> int:
    from .qa import apply_curation
    _print(apply_curation(Path(args.run_dir), Path(args.curation)))
    return 0


def cmd_selfcheck(args) -> int:
    import subprocess
    runner = Path(__file__).resolve().parent.parent / "tests" / "run_tests.py"
    if not runner.is_file():
        raise SystemExit(f"test runner not found: {runner}")
    proc = subprocess.run([sys.executable, str(runner)])
    return proc.returncode


def cmd_cutout(args) -> int:
    from .pipeline import run_cutout
    out = run_cutout(
        provider=_provider(args) if not args.image else None,
        image=Path(args.image) if args.image else None,
        prompt_subject=args.subject, style=args.style,
        out_dir=Path(args.out), name=args.name,
        style_ref=Path(args.style_ref) if args.style_ref else None,
        pose=args.pose)
    _print({"cutout": str(out)})
    return 0


def cmd_brief(args) -> int:
    from .brief import write_brief
    brief = write_brief(start_frame=Path(args.start_frame), action=args.action,
                        out_dir=Path(args.out), subject=args.subject,
                        style=args.style, seconds=args.seconds, notes=args.notes)
    _print(brief)
    return 0


def cmd_ui_compose(args) -> int:
    from .ui_compose import compare_runtime_artifacts, compose_all_states, compose_ui
    report = (compose_all_states(Path(args.manifest), Path(args.out))
              if args.all_states else
              compose_ui(Path(args.manifest), Path(args.out), state=args.state))
    if report["pass"] and args.compare_runtime_dir:
        drift = compare_runtime_artifacts(Path(args.out),
                                          Path(args.compare_runtime_dir))
        report["runtime_compare"] = {
            "directory": args.compare_runtime_dir,
            "pass": not drift,
            "errors": drift,
        }
        if drift:
            report["pass"] = False
    _print(report)
    return 0 if report["pass"] else 2


def cmd_ui_kit(args) -> int:
    from .ui_kit import extract_ui_kit
    names = [name.strip() for name in args.names.split(",") if name.strip()]
    report = extract_ui_kit(Path(args.sheet), Path(args.out), names, args.order)
    _print(report)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="farmer", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, provider=True):
        if provider:
            sp.add_argument("--provider", default="auto",
                            help="codex|gemini|openai|fal|auto (auto = first available "
                                 "in that chain; availability checked at selection time)")
        sp.add_argument("--out", required=True, help="output root directory")
        sp.add_argument("--style", default="", help="art style text for the prompt")
        sp.add_argument("--style-ref", default=None, help="style reference image path")

    def registry_common(sp):
        sp.add_argument("--provider", default="auto")
        sp.add_argument("--root", default=".", help="registry root (holds characters/ objects/ scenes/)")
        sp.add_argument("--style", default="", help="art style text for the prompt")
        sp.add_argument("--style-ref", default=None, help="style reference image path")
        sp.add_argument("--subject", default=None, help="subject description override")
        sp.add_argument("--slice-mode", choices=["components", "grid"], default="components")

    def strip_common(sp):
        common(sp)
        sp.add_argument("--name", required=True)
        sp.add_argument("--subject", required=True, help="subject description for the prompt")
        sp.add_argument("--anchor", required=True, help="accepted master frame (clean RGBA)")
        sp.add_argument("--script", default=None, help="JSON file: per-frame pose script (overrides templates)")
        sp.add_argument("--fps", type=float, default=8.0)
        sp.add_argument("--slice-mode", choices=["components", "grid"], default="components")
        sp.add_argument("--site-export", default=None, help="CatPlayer-format export dir")
        sp.add_argument("--feet-ratio", type=float, default=0.84)
        sp.add_argument("--subject-height-ratio", type=float, default=0.62)

    sp = sub.add_parser("character", help="animated character action (grid sheet)")
    strip_common(sp)
    sp.add_argument("--action", required=True)
    sp.add_argument("--frames", type=int, required=True)
    sp.set_defaults(fn=cmd_character)

    sp = sub.add_parser("object", help="live object loop (2-4 frames)")
    strip_common(sp)
    sp.add_argument("--preset", choices=sorted(OBJECT_PRESETS), required=True)
    sp.add_argument("--frames", type=int, default=None)
    sp.set_defaults(fn=cmd_object)

    sp = sub.add_parser("environment", help="cut plate into parallax planes")
    sp.add_argument("--plate", required=True)
    sp.add_argument("--regions", required=True, help="JSON file of named bbox regions")
    sp.add_argument("--out", required=True)
    sp.add_argument("--refine", choices=["rect", "silhouette"], default="rect",
                    help="cut mode: feathered rectangle (fallback) or color-guided "
                         "silhouette; per-region 'refine' key overrides")
    sp.set_defaults(fn=cmd_environment)

    sp = sub.add_parser("adopt", help="migrate pipeline output into the registry")
    sp.add_argument("kind", choices=["character", "object", "scene"])
    sp.add_argument("name")
    sp.add_argument("--root", default=".", help="registry root")
    sp.add_argument("--anchor", default=None, help="accepted RGBA anchor (character/object)")
    sp.add_argument("--runs", default=None, help="existing run dir (canvas.json + action subdirs)")
    sp.add_argument("--plate", default=None, help="master plate (scene)")
    sp.add_argument("--planes", default=None, help="existing planes output dir (scene)")
    sp.add_argument("--style", default=None, help="style pointer, e.g. styles/clay-building")
    sp.add_argument("--idle-state", default="idle", help="name for the anchor's state")
    sp.set_defaults(fn=cmd_adopt)

    sp = sub.add_parser("state", help="generate a semantic object state (composite-back)")
    sp.add_argument("name", help="registered object name")
    sp.add_argument("--to", required=True, help="new state name (on/off/open/broken...)")
    sp.add_argument("--from", dest="from", default="idle", help="base state (default idle)")
    sp.add_argument("--delta", default=None, help="what changes, e.g. 'the bulb is lit...'")
    sp.add_argument("--region", default=None, help="declared change region x,y,w,h "
                                                   "(default: auto-detected diff region)")
    sp.add_argument("--emissive", action="store_true",
                    help="also extract a screen-blend glow overlay vs the base state")
    sp.add_argument("--pick", type=int, default=None, help="force candidate cell index")
    registry_common(sp)
    sp.set_defaults(fn=cmd_state)

    sp = sub.add_parser("transition", help="endpoint-locked transition strip")
    sp.add_argument("name", help="registered object name")
    sp.add_argument("from_state")
    sp.add_argument("to_state")
    sp.add_argument("--frames", type=int, default=4)
    sp.add_argument("--fps", type=float, default=12.0)
    sp.add_argument("--delta", default=None, help="describe the physical change")
    registry_common(sp)
    sp.set_defaults(fn=cmd_transition)

    sp = sub.add_parser("scenevar", help="scene variant plate + lighting overlay")
    sp.add_argument("name", help="registered scene name")
    sp.add_argument("variant", help="variant name (night/dusk/...)")
    sp.add_argument("--delta", default=None, help="variant description override")
    sp.add_argument("--strengths", default="0.5,1.0",
                    help="overlay strengths for the comparison strip")
    registry_common(sp)
    sp.set_defaults(fn=cmd_scenevar)

    sp = sub.add_parser("apply-curation", help="drop rejected frames + repack")
    sp.add_argument("run_dir")
    sp.add_argument("curation", help="curation.json copied from review.html")
    sp.set_defaults(fn=cmd_apply_curation)

    sp = sub.add_parser("selfcheck", help="run the deterministic test suite")
    sp.set_defaults(fn=cmd_selfcheck)

    sp = sub.add_parser("cutout", help="single-frame despilled RGBA")
    common(sp)
    sp.add_argument("--name", required=True)
    sp.add_argument("--image", default=None, help="existing magenta-bg image (skip generation)")
    sp.add_argument("--subject", default=None, help="subject description (generate mode)")
    sp.add_argument("--pose", default=None)
    sp.set_defaults(fn=cmd_cutout)

    sp = sub.add_parser("brief", help="i2v handoff brief for locomotion/cinemagraph")
    sp.add_argument("--start-frame", required=True)
    sp.add_argument("--action", required=True)
    sp.add_argument("--out", required=True)
    sp.add_argument("--subject", default="the character shown in the start frame")
    sp.add_argument("--style", default="")
    sp.add_argument("--seconds", type=int, default=5)
    sp.add_argument("--notes", default="")
    sp.set_defaults(fn=cmd_brief)

    sp = sub.add_parser("ui-compose", help="assemble + verify layered UI geometry")
    sp.add_argument("--manifest", required=True,
                    help="JSON layout manifest shared with the runtime")
    sp.add_argument("--out", required=True, help="verification output directory")
    sp.add_argument("--state", default="default", help="named manifest state")
    sp.add_argument("--all-states", action="store_true",
                    help="render default + every declared state into one contact sheet")
    sp.add_argument("--compare-runtime-dir", default=None,
                    help="byte-compare generated runtime layouts/index with a checked-in directory")
    sp.set_defaults(fn=cmd_ui_compose)

    sp = sub.add_parser("ui-kit", help="split a despilled UI atlas into named assets")
    sp.add_argument("--sheet", required=True, help="despilled RGBA component atlas")
    sp.add_argument("--out", required=True, help="transactional output directory")
    sp.add_argument("--names", required=True,
                    help="comma-separated names in the selected component order")
    sp.add_argument("--order", choices=["area", "row-major"], default="area")
    sp.set_defaults(fn=cmd_ui_kit)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
