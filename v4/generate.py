#!/usr/bin/env python3
"""
v4 generation entry point. Usage:

    python3 generate.py config/blickensderfer.yaml
    python3 generate.py config/blickensderfer.yaml --flatness-tolerance-mm 0.01 --pre-minkowski-char-height-mm 1.5

All real-machine parameters live in the config file, not in code - see
config/blickensderfer.yaml for the full parameter set and comments.
"""

import argparse
import importlib
import math
import os
import sys

import numpy as np
import trimesh
import yaml

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

import build_log  # noqa: E402 - needs the lib/ sys.path.insert above first
import overhang  # noqa: E402


def _apply_cross_section(mesh, angle_deg):
    """Debug-only: clips mesh to one side of a vertical plane through the
    machine's central (Z) axis at angle_deg (degrees, measured in the XY
    plane) - a cutaway view for inspecting internal geometry (hollow
    space, drive pin, resin supports, ...) without printing/viewing the
    whole opaque part. angle_deg=None (the default, nothing passed on the
    CLI) is a no-op - this never changes output for a normal build.

    Uses manifold3d's own Manifold.trim_by_plane rather than
    trimesh.intersections.slice_mesh_plane - tried that first, but its
    triangulated cap left FullElement (no resin supports) non-watertight/
    non-volume after the cut even off-axis, while manifold3d's native
    half-space trim (the same engine scad_primitives.union_all() already
    uses for real assembly booleans, per CLAUDE.md) produced a clean
    watertight result in the same case."""
    if angle_deg is None:
        return mesh
    from manifold3d import Manifold, Mesh as ManifoldMesh

    angle_rad = math.radians(angle_deg)
    normal = (math.cos(angle_rad), math.sin(angle_rad), 0.0)
    manifold = Manifold(mesh=ManifoldMesh(
        vert_properties=np.array(mesh.vertices, dtype=np.float32),
        tri_verts=np.array(mesh.faces, dtype=np.uint32)))
    trimmed = manifold.trim_by_plane(normal, 0.0)
    result = trimmed.to_mesh()
    return trimesh.Trimesh(vertices=result.vert_properties, faces=result.tri_verts, process=False)


def _load_machine(config_path):
    """Peeks the config's `machine:` key (blickensderfer/postal/...) and
    imports the matching module - see lib/cylinder_machine.py's docstring
    for how the two machine modules share code. Defaults to
    "blickensderfer" when absent, so pre-Postal configs need no changes."""
    with open(config_path) as f:
        cfg = yaml.safe_load(f)
    return importlib.import_module(cfg.get("machine", "blickensderfer"))


def _print_orientation(bd, mesh):
    """build.print_upside_down: turned over the way that machine's ResinPrint()
    does it, for supports from the slicer (built-in ones come turned over)."""
    if not (getattr(bd, "CONFIG", None) or {}).get("build", {}).get("print_upside_down", False):
        return mesh
    import scad_primitives as sp
    print("print_upside_down: STL turned over, top face down", flush=True)
    return sp.scad_transform(mesh, ("translate", [0, 0, bd.Element_Height]), ("rotate", [0, 180, 0]))


def _report_glyph_problems():
    """WARNING for every character a font didn't have (glyph_poc.GLYPH_
    PROBLEMS) - printed after `wrote ...` like the overhang report, so a
    build with a blank or boxed slot can't pass unnoticed. Font Coverage's
    CHECK CURRENT FONT finds replacements."""
    import glyph_poc
    for font_path, chars in glyph_poc.GLYPH_PROBLEMS.items():
        missing = "".join(c for c, k in chars.items() if k == "missing")
        blank = "".join(c for c, k in chars.items() if k == "blank")
        detail = []
        if missing:
            detail.append(f"not in font: {missing}")
        if blank:
            detail.append(f"in font but empty: {blank}")
        build_log.warn("Characters not found",
                       f"{os.path.basename(font_path)} - {'; '.join(detail)} - those slots are "
                       f"empty or a placeholder box. Font Coverage > CHECK CURRENT FONT finds a replacement.")


def _report_overhangs(bd, args, mesh, label, has_supports, rows=False):
    """lib/overhang.py's print-orientation report, printed AFTER `wrote
    ...` so the mesh_report line stays the last line before it (the hard-
    gate convention). Skipped for a cross-section view - half a part's
    overhangs aren't the part's overhangs. rows=True adds the spherical
    per-row table (Selectric family only - detected by the machine module
    re-exporting spherical_machine, the same test generate_supports.py
    uses)."""
    if args.cross_section_angle_deg is not None:
        return
    with open(args.config) as f:
        cfg = yaml.safe_load(f)
    warn_deg = (cfg.get("resin") or {}).get("overhang_warn_deg")
    sm = getattr(bd, "spherical_machine", None)
    if rows and sm is not None:
        mink = sm.DEFAULT_MINKOWSKI_ENABLED if args.minkowski_enabled is None else args.minkowski_enabled
        draft = sm.Mink_Draft_Angle if args.draft_angle_deg is None else args.draft_angle_deg
        # The row table predicts the PRINTED element, so it always uses the
        # configured draft - a Preview (no Minkowski) mesh has straight
        # walls, but reporting draft 0 there raised island warnings for a
        # geometry nobody prints. The mesh check below still reports the
        # mesh as built.
        if not mink:
            build_log.note("Overhang rows", "preview mesh has no draft; table below is for the real render")
        overhang.report_spherical_rows(sm.Row_Latitudes, draft, warn_deg)
    overhang.report_mesh(mesh, label, warn_deg, has_supports)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config", help="path to a YAML config, e.g. config/blickensderfer.yaml")
    parser.add_argument("--flatness-tolerance-mm", type=float, default=None,
                         help="override build.flatness_tolerance_mm from the config")
    parser.add_argument("--pre-minkowski-char-height-mm", type=float, default=None,
                         help="override build.pre_minkowski_char_height_mm from the config")
    parser.add_argument("--cone-segments", type=int, default=None,
                         help="override build.cone_segments from the config - circular "
                              "segments for the draft's Minkowski cone kernel, trades "
                              "roundness for generation speed")
    parser.add_argument("--platen-fn", type=int, default=None,
                         help="override quality.platen_fn from the config - circular "
                              "segments for the real platen cutout cylinder")
    parser.add_argument("--draft-angle-deg", type=float, default=None,
                         help="override build.draft_angle_deg from the config - half-angle "
                              "of the Minkowski draft cone each character is swept with "
                              "(real machine value 55deg)")
    parser.add_argument("--minkowski", dest="minkowski_enabled", action="store_true", default=None,
                         help="force the Minkowski draft sweep on, regardless of the config")
    parser.add_argument("--no-minkowski", dest="minkowski_enabled", action="store_false",
                         help="skip the Minkowski draft sweep (fast, undrafted preview - "
                              "correct platen curve/placement, no taper) regardless of "
                              "the config")
    parser.add_argument("--minkowski-text", dest="minkowski_text", action="store_true", default=None,
                         help="force Mignon's Logo/Label draft-cone text on, regardless of the "
                              "config (logo.minkowski_text) - no-op for machines without this "
                              "option")
    parser.add_argument("--no-minkowski-text", dest="minkowski_text", action="store_false",
                         help="force Mignon's Logo/Label text to the plain flat extrude "
                              "(fast), regardless of the config - no-op for machines without "
                              "this option")
    parser.add_argument("--no-core-groove", action="store_true",
                         help="skip CoreGrooves (slow) regardless of the config")
    parser.add_argument("--resin-support", dest="resin_support", action="store_true", default=None,
                         help="add ResinPrint()'s support rods/breakaway ring, regardless of the config")
    parser.add_argument("--no-resin-support", dest="resin_support", action="store_false",
                         help="skip resin supports, regardless of the config")
    parser.add_argument("--gauge", action="store_true",
                         help="build the Shaft Gauge Test set (a small calibration test "
                              "print for finding element.core_id_offset) instead of the "
                              "real element - see blickensderfer.GaugeTestSet")
    parser.add_argument("--no-gauge-supports", action="store_true",
                        help="--gauge without the built-in rods + raft, for the slicer's "
                             "auto supports (same as gauge.gauge_supports: false)")
    parser.add_argument("--gauge-offset-start", type=float, default=None,
                        help="--gauge: override gauge.offset_start (first outer pocket's offset "
                             "from the centre bore, mm)")
    parser.add_argument("--gauge-offset-int", type=float, default=None,
                        help="--gauge: override gauge.offset_int (step between outer pockets, mm)")
    parser.add_argument("--calibrate", action="store_true",
                         help="build a Calibration element (sweeps baseline or platen "
                              "cutout per physical column, same test character struck "
                              "everywhere) instead of the real element, for empirically "
                              "finding layout.baseline_row/cutout_row - see calibration.* "
                              "in the config and cylinder_machine.CalibrationTextRing")
    parser.add_argument("--calibration-char", default=None,
                         help="override calibration.test_char from the config")
    parser.add_argument("--calibration-vary-baseline", dest="calibration_vary_baseline",
                         action="store_true", default=None,
                         help="override calibration.vary_baseline from the config (force on)")
    parser.add_argument("--calibration-no-vary-baseline", dest="calibration_vary_baseline",
                         action="store_false",
                         help="override calibration.vary_baseline from the config (force off)")
    parser.add_argument("--calibration-vary-cutout", dest="calibration_vary_cutout",
                         action="store_true", default=None,
                         help="override calibration.vary_cutout from the config (force on)")
    parser.add_argument("--calibration-no-vary-cutout", dest="calibration_vary_cutout",
                         action="store_false",
                         help="override calibration.vary_cutout from the config (force off)")
    parser.add_argument("--calibration-start", type=float, default=None,
                         help="override calibration.start from the config")
    parser.add_argument("--calibration-interval", type=float, default=None,
                         help="override calibration.interval from the config")
    parser.add_argument("--calibration-reference-config", default=None,
                         help="load layout.baseline_row/cutout_row from THIS config as the "
                              "calibration sweep's fixed reference/anchor, instead of the "
                              "config being built (which may have already-edited, in-progress "
                              "values) - pass the MASTER config here so repeated calibration "
                              "passes always sweep around the same fixed point, not a moving "
                              "target that shifts every time you dial in a value")
    parser.add_argument("--out", default=None,
                         help="override output.directory/output.stl_name from the config "
                              "(full path to the .stl to write)")
    parser.add_argument("--cross-section-angle-deg", type=float, default=None,
                         help="debug: clip the final mesh to one side of a vertical plane "
                              "through the machine's central axis at this angle (degrees) - "
                              "applies to any build target (element/gauge/calibration); "
                              "omit to disable (default)")
    parser.add_argument("--hammond-part", default=None,
                         choices=["rib_only"],
                         help="Hammond only: export just the rib+pin-support assembly by "
                              "itself (hammond.RibOnly()), no resin supports, meant to be "
                              "printed separately and glued to a Shuttle build (with the "
                              "Rib checkbox off) afterward. This used to be one of three "
                              "FDM-part-export choices ('shuttle_minus_rib'/'shuttle_plus_rib'"
                              "/'rib_only') - the other two are now redundant with a normal "
                              "Shuttle build (element.groove/the Build tab's Rib checkbox "
                              "already selects the with-rib/without-rib shell variant, and "
                              "Resin supports off already skips resin geometry), so only "
                              "'rib_only' remains as its own dedicated flag.")
    parser.add_argument("--hammond-split-normal", action="store_true",
                         help="Hammond Split only: build the flat, un-rotated, no-resin-"
                              "support layout (hammond_split.NormalElement()) instead of the "
                              "vertical resin-print layout - v2's real Render_Mode==0 'Normal' "
                              "target (v1/HammondSplitShuttle.scad's GenStyle 0/4/5 'Normal'/"
                              "NormalL/NormalR), a genuine second render target alongside "
                              "ResinPrint/FullElement, not a debug/preview mode. Render Left/"
                              "Right (build.render_left/render_right) still pick which half(es) "
                              "are included, same as the vertical layout. Ignores --resin-"
                              "support/--no-resin-support - the real Normal target never has "
                              "resin supports.")
    parser.add_argument("--cut-bodies", action="store_true",
                         help="debug: export the union of Subtractive()'s negative/cutter "
                              "tool bodies (HollowSpace, DrivePin, core grooves, ...) "
                              "instead of doing the real additive-subtractive difference - "
                              "lets you verify what's actually about to be removed. Only "
                              "applies to the plain Element/Resin build path (ignored with "
                              "--gauge/--calibrate/--hammond-split-normal); composes with "
                              "--cross-section-angle-deg")
    args = parser.parse_args()

    bd = _load_machine(args.config)
    bd.configure(args.config)
    import glyph_poc
    with open(args.config) as f:
        glyph_poc.configure_weight(yaml.safe_load(f))   # Font adjustment

    # Minkowski_Text is a plain module global (like Logo_Text/Cylinder_Shape/
    # etc.), not threaded through build_fn's kwargs the way minkowski_enabled
    # is - overriding it here directly, same effect. hasattr guards machines
    # without this option (everything but Mignon) as a no-op.
    if args.minkowski_text is not None and hasattr(bd, "Minkowski_Text"):
        bd.Minkowski_Text = args.minkowski_text

    render_core_groove = False if args.no_core_groove else None  # None = use config default

    out_path = args.out
    if out_path is None:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), bd.OUTPUT_DIR)
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, bd.OUTPUT_STL_NAME)

    if args.gauge:
        # not part of the real element at all - no char placement
        supports = False if args.no_gauge_supports else None   # None = config gauge.gauge_supports
        full = bd.GaugeTestSet(render_core_groove=render_core_groove,
                               gauge_offset_start=args.gauge_offset_start,
                               gauge_offset_int=args.gauge_offset_int, supports=supports)
        with_supports = getattr(bd, "Gauge_Supports", True) if supports is None else supports
        full = _apply_cross_section(full, args.cross_section_angle_deg)
        build_log.mesh_report(full, "GaugeTestSet")
        build_log.atomic_export(full, out_path)
        print(f"wrote {out_path}", flush=True)
        # a second copy whose name carries the centre bore (Shaft_Diameter =
        # bare shaft + core_id_offset, the current fit), so a printed gauge
        # can be told apart later; the plain stl_name stays for tune.py/v5's
        # viewer, which open that path after every build
        shaft = getattr(bd, "Shaft_Diameter", None)
        if args.out is None and shaft is not None:
            import shutil
            tag = "" if with_supports else "_nosupports"
            draft = getattr(bd, "Gauge_Label_Draft", 0.0) or 0.0
            tag += "_slot" if getattr(bd, "Gauge_Label_Panel", False) else ""
            tag += f"_draft{draft:g}" if draft > 0 else ""
            named = f"{os.path.splitext(out_path)[0]}_gauge_center-{shaft:.3f}mm{tag}.stl"
            shutil.copyfile(out_path, named)
            print(f"wrote {named}", flush=True)
        _report_glyph_problems()
        # rods on: the check cannot tell whether they reach every spot -> neutral (None)
        _report_overhangs(bd, args, full, "GaugeTestSet", has_supports=None if with_supports else False)
        return

    if args.calibrate:
        # a real element (Additive-Subtractive, same hollow-out as a
        # normal build), just with CalibrationTextRing() swapped in for
        # TextRing() - see cylinder_machine.CalibrationElement. Same
        # build-quality kwargs as the normal build_fn call below - this
        # DOES go through build_glyph/TextRing's real draft/placement
        # pipeline (unlike --gauge), so --minkowski/--no-minkowski etc.
        # need to actually reach it, not just be parsed and dropped.
        reference_baseline_row = reference_cutout_row = None
        if args.calibration_reference_config:
            with open(args.calibration_reference_config) as f:
                ref_cfg = yaml.safe_load(f)
            reference_baseline_row = ref_cfg["layout"]["baseline_row"]
            reference_cutout_row = ref_cfg["layout"]["cutout_row"]
        full, mapping_lines = bd.CalibrationElement(
            test_char=args.calibration_char,
            vary_baseline=args.calibration_vary_baseline,
            vary_cutout=args.calibration_vary_cutout,
            start=args.calibration_start,
            interval=args.calibration_interval,
            reference_baseline_row=reference_baseline_row,
            reference_cutout_row=reference_cutout_row,
            flatness_tolerance_mm=args.flatness_tolerance_mm,
            pre_minkowski_char_height_mm=args.pre_minkowski_char_height_mm,
            render_core_groove=render_core_groove,
            cone_segments=args.cone_segments,
            platen_fn=args.platen_fn,
            minkowski_enabled=args.minkowski_enabled,
            draft_angle_deg=args.draft_angle_deg,
        )
        full = _print_orientation(bd, full)
        full = _apply_cross_section(full, args.cross_section_angle_deg)
        build_log.mesh_report(full, "CalibrationElement")
        build_log.atomic_export(full, out_path)
        print(f"wrote {out_path}", flush=True)
        # .txt sidecar - the user's explicit ask: a durable keyboard-key/
        # position -> tested-value mapping alongside the STL, not just a
        # console scrollback you have to have caught live
        mapping_path = os.path.splitext(out_path)[0] + "_mapping.txt"
        with open(mapping_path, "w") as f:
            f.write("\n".join(mapping_lines) + "\n")
        print(f"wrote {mapping_path}", flush=True)
        _report_glyph_problems()
        _report_overhangs(bd, args, full, "CalibrationElement", has_supports=None)
        return

    if args.hammond_part:
        if not hasattr(bd, "RibOnly"):
            print(f"--hammond-part is only meaningful for hammond (got machine={bd.__name__!r})",
                  file=sys.stderr, flush=True)
            sys.exit(1)
        full = bd.RibOnly()
        char_parts = []
        label = f"hammond --hammond-part {args.hammond_part}"
        full = _apply_cross_section(full, args.cross_section_angle_deg)
        build_log.mesh_report(full, label)
        build_log.atomic_export(full, out_path)
        print(f"wrote {out_path}", flush=True)
        _report_glyph_problems()
        _report_overhangs(bd, args, full, "RibOnly", has_supports=None)
        return

    if args.hammond_split_normal:
        if not hasattr(bd, "NormalElement"):
            print(f"--hammond-split-normal is only meaningful for hammond_split "
                  f"(got machine={bd.__name__!r})", file=sys.stderr, flush=True)
            sys.exit(1)
        full, char_parts = bd.NormalElement(
            flatness_tolerance_mm=args.flatness_tolerance_mm,
            pre_minkowski_char_height_mm=args.pre_minkowski_char_height_mm,
            render_core_groove=render_core_groove,
            cone_segments=args.cone_segments,
            platen_fn=args.platen_fn,
            minkowski_enabled=args.minkowski_enabled,
            draft_angle_deg=args.draft_angle_deg,
        )
        full = _apply_cross_section(full, args.cross_section_angle_deg)
        build_log.mesh_report(full, "NormalElement")
        build_log.atomic_export(full, out_path)
        print(f"wrote {out_path}", flush=True)
        _report_glyph_problems()
        _report_overhangs(bd, args, full, "NormalElement", has_supports=None)
        return

    if args.cut_bodies:
        # Subtractive() alone is fully independent of Additive()/TextRing
        # character placement (see cylinder_machine.Subtractive() and its
        # per-machine equivalents in mignon.py/bennett.py) - skipping the
        # glyph pipeline entirely also makes this debug view fast.
        full = bd.Subtractive(render_core_groove)
        char_parts = []
        label = "Subtractive (cut bodies)"
    else:
        resin_support = args.resin_support if args.resin_support is not None else bd.DEFAULT_RESIN_SUPPORT
        build_fn = bd.ResinPrint if resin_support else bd.FullElement
        full, char_parts = build_fn(
            flatness_tolerance_mm=args.flatness_tolerance_mm,
            pre_minkowski_char_height_mm=args.pre_minkowski_char_height_mm,
            render_core_groove=render_core_groove,
            cone_segments=args.cone_segments,
            platen_fn=args.platen_fn,
            minkowski_enabled=args.minkowski_enabled,
            draft_angle_deg=args.draft_angle_deg,
        )
        label = "ResinPrint" if resin_support else "FullElement"
        if not resin_support:
            full = _print_orientation(bd, full)
    full = _apply_cross_section(full, args.cross_section_angle_deg)

    build_log.mesh_report(full, label)

    build_log.atomic_export(full, out_path)
    print(f"wrote {out_path}", flush=True)
    if not args.cut_bodies:
        _report_glyph_problems()
        _report_overhangs(bd, args, full, label, has_supports=resin_support, rows=True)


if __name__ == "__main__":
    main()
