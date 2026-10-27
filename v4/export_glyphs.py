#!/usr/bin/env python3
"""
Exports every character in the configured layout as its own STL file, for
visual inspection one-by-one - not part of generate.py's normal flow.
Uses the same build_glyph() call TextRing() makes (real per-row
radius_y_offset_mm/platen_radius_mm from the config, real alignment), so
what you see here matches what ends up on the actual element.

Usage:
    python3 export_glyphs.py config/blickensderfer.yaml
    python3 export_glyphs.py config/blickensderfer.yaml --out-dir output/glyphs --flatness-tolerance-mm 0.005 --cone-segments 12
    python3 export_glyphs.py config/blickensderfer.yaml --char A --no-minkowski --out-dir example_renders
"""

import argparse
import importlib
import os
import sys

import yaml

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

from glyph_poc import build_glyph  # noqa: E402
import char_overrides  # noqa: E402
import build_log  # noqa: E402


def _load_machine(config_path):
    """See generate.py's copy of this helper - peeks the config's
    `machine:` key and imports the matching module."""
    with open(config_path) as f:
        cfg = yaml.safe_load(f)
    return importlib.import_module(cfg.get("machine", "blickensderfer"))


def safe_name(ch):
    return ch if ch.isalnum() else f"u{ord(ch):04x}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config")
    parser.add_argument("--out-dir", default="output/glyphs")
    parser.add_argument("--flatness-tolerance-mm", type=float, default=None)
    parser.add_argument("--pre-minkowski-char-height-mm", type=float, default=None)
    parser.add_argument("--cone-segments", type=int, default=None)
    parser.add_argument("--platen-fn", type=int, default=None)
    parser.add_argument("--no-minkowski", dest="minkowski_enabled", action="store_false", default=None)
    parser.add_argument("--char", default=None,
                         help="export only this one character (its first occurrence in the layout) "
                              "instead of every character - names the output <char>.stl with no "
                              "row/col prefix")
    args = parser.parse_args()

    bd = _load_machine(args.config)
    bd.configure(args.config)
    flatness_tolerance_mm = args.flatness_tolerance_mm or bd.DEFAULT_FLATNESS_TOLERANCE_MM
    pre_minkowski_char_height_mm = args.pre_minkowski_char_height_mm or bd.DEFAULT_PRE_MINKOWSKI_CHAR_HEIGHT_MM
    cone_segments = args.cone_segments or bd.DEFAULT_CONE_SEGMENTS
    platen_fn = args.platen_fn or bd.Platen_Fn
    minkowski_enabled = (args.minkowski_enabled if args.minkowski_enabled is not None
                          else bd.DEFAULT_MINKOWSKI_ENABLED)

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    if args.char is not None:
        targets = []
        for row, row_chars in enumerate(bd.DHIATENSOR):
            for col, ch in enumerate(row_chars):
                if ch == args.char:
                    targets.append((row, col, ch))
                    break
            if targets:
                break
        if not targets:
            raise SystemExit(f"{args.char!r} not found in {args.config}'s layout")
    else:
        targets = [(row, col, ch) for row, row_chars in enumerate(bd.DHIATENSOR)
                   for col, ch in enumerate(row_chars)]

    total = len(targets)
    done = 0
    for row, col, ch in targets:
        done += 1
        fname = f"{safe_name(ch)}.stl" if args.char is not None else f"row{row}_col{col:02d}_{safe_name(ch)}.stl"
        fp, fs = char_overrides.font_for(bd.CHAR_OVERRIDES, ch, bd.FONT_PATH, bd.FONT_SIZE_MM)
        try:
            mesh = build_glyph(
                ch, flatness_tolerance_mm, pre_minkowski_char_height_mm=pre_minkowski_char_height_mm, row=row,
                align_kwargs=bd.ALIGN_KWARGS, font_path=fp, font_size_mm=fs,
                radius_y_offset_mm=bd.CUTOUT_ROW[row] - bd.BASELINE_ROW[row],
                platen_radius_mm=bd.PLATEN_RADIUS_MM, cone_segments=cone_segments,
                platen_fn=platen_fn, minkowski_enabled=minkowski_enabled)
        except Exception as e:
            build_log.progress_line("export_glyphs", done, total, f"{fname} SKIPPED: {e}")
            continue
        build_log.atomic_export(mesh, os.path.join(out_dir, fname))
        flag = "" if mesh.is_watertight and mesh.is_volume else " <-- NOT watertight/is_volume!"
        build_log.mesh_report(mesh, f"[{done}/{total}] {fname}{flag}")

    print(f"\nwrote {total} files to {out_dir}", flush=True)


if __name__ == "__main__":
    main()
