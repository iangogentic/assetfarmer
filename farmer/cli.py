"""assetfarmer CLI.

Subcommands:
  character    grid-sheet animation pipeline for a character action
  object       same pipeline with 2-4 frame loop presets (flicker/pulse/sway/steam)
  environment  cut a plate into parallax planes + inpainted base
  cutout       single frame: (generate ->) despill -> RGBA PNG
  brief        emit a Dreamina/Seedance i2v handoff for locomotion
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
    manifest = cut_planes(Path(args.plate), regions, Path(args.out))
    check = composite_check(Path(args.out))
    _print({"planes": [p["name"] for p in manifest["planes"]],
            "out": args.out, "composite_check": check})
    return 0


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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="farmer", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, provider=True):
        if provider:
            sp.add_argument("--provider", default="codex")
        sp.add_argument("--out", required=True, help="output root directory")
        sp.add_argument("--style", default="", help="art style text for the prompt")
        sp.add_argument("--style-ref", default=None, help="style reference image path")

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
    sp.set_defaults(fn=cmd_environment)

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
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
