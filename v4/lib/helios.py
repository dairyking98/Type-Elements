"""
v4 full-fidelity Helios Klimax body - ports v2/heliosklimax.scad's
Assemble()/TypeTest() structure directly, using the SAME origin/orientation
convention as v2 (Z=0 at the bottom face of the main disk, Z+ up through
the clip end - Baseline_Z_Offset=Element_Height, Helios's Baseline/Cutout
arrays are negative-from-clip-end, the SAME convention Blickensderfer/
Postal use, NOT Bennett/Mignon's absolute-from-bottom convention - see
v2/heliosklimax.scad's own file-header CORRECTION note).

All real-machine numbers live in config/helios.yaml, not here - call
configure(path) once before using anything else in this module (see
generate.py).

Otherwise diverges from cylinder_machine.py across essentially the whole
body-construction pipeline, same as Mignon/Bennett - confirmed by direct
comparison against v2/heliosklimax.scad: a 5-point-hull rotate_extrude()
hollow cavity (HollowingElement, true circular corner rounding via a real
shapely hull of circles - unlike cylinder_machine._hollow_space_profile's
hand-rounded point list) instead of HollowSpace()+BottomSlopedSpace(), a
plain through-hole alignment pin (AlignmentPinHole - v2's own support
boss around it, AlignmentPinSupport, is disabled by explicit user
request, commented out rather than deleted; see that function's own
comment and SESSION_LOG.md part 28) instead of a countersunk drive pin,
and a hulled-cylinder wire clip
(WireClip) instead of core_shaft.scad's WireBite() shapely-hull-and-extrude
version - structurally similar in spirit (v2's own header: "similar in
spirit to Blick2/Postal's") but never extracted to a shared lib in v2
either, so not shared here. TextRing/CalibrationTextRing/place_on_cylinder
(reused directly with angle_half_step=0 - v2's Angle_Half_Step=0 - and
placement_protrusion left at its default, Char_Protrusion; see
configure()'s placement_protrusion comment and SESSION_LOG.md part 25 for
why the raw v2 Letter_Placement_Protrusion=-.05 does NOT carry over
directly) are genuinely shared.

DELIBERATE v4-only ENHANCEMENT, not a v2 port (explicit user direction):
the shaft bore now ALSO reuses cylinder_machine.py's shared core_shaft
family - Core()/CoreChamfer()/SecondaryCore()/CoreEllipses()/
CoreGrooves(), the same "fancy core stuff" Blickensderfer/Postal/Bennett
all have - in place of the plain straight bore v2's real
`CenterShaftHole`-equivalent cylinder() call had (v2's own header still
correctly says the ORIGINAL had no SecondaryCore/CoreGrooves/CoreChamfer/
CoreEllipses system at all; this is a real, intentional deviation from
that original, not a correction of a porting mistake). See
config/helios.yaml's header for why the core_chamfer/core_bottom_offset/
core_contact_length/core_web_*/core_groove_* values are estimates, not
real-machine numbers - there is no v2 source of truth for them. Core_Top_
Z=Element_Height+Clip_Height / Core_Taper_Top_Z=Element_Height follow
Blickensderfer/Postal's "has a clip" convention (see configure()'s
Clip_Height bridging-alias comment), not Bennett/Mignon's clip-less one -
Helios's own ClipRetainer()/WireClip() put it in that same situation.

Two-stage difference (NOT a simple Additive-Subtractive split): v2's real
Assemble() nests THREE difference()s, not one - AlignmentPinSupport()/
ClipRetainer() are added AFTER the first round of cuts (HollowingElement/
MinkCleanup/IndicatorHole) and are THEN themselves cut by the second round
(AlignmentPinHole/CenterShaftHole/WireClip). Flattening this into one
"additive union minus subtractive union" (like every other machine's
FullElement) would be WRONG here even with AlignmentPinSupport() disabled
(see above): HollowingElement's cavity genuinely overlaps where
AlignmentPinSupport's boss USED to sit (radius 8.92mm falls inside the
cavity's radial span [Shaft_Diameter/2+Shell+Inside, Element_Diameter/2
-Shell-Inside], and the boss's z-range [1.5, 4.5] falls inside the
cavity's height span too - verified against v2's real x_min/x_max/y_min/
y_max formulas) - if it's ever reinstated, a flattened union would eat it
the same way. ClipRetainer() independently needs the same staging too
(it overlaps MinkCleanup's top cutting cylinder's z-range) - so the
two-stage structure stays regardless of AlignmentPinSupport's on/off
state. Additive() below reproduces the real staged construction (stage-1
cut, THEN union the bosses); FullElement's own final difference is only
the genuine outer-scope cut (AlignmentPinHole/WireClip/the core_shaft
family - see _final_cut()).

No Logo/Label engraved TEXT, no Shaft Gauge Test (v2's own header:
"Sections with no Helios equivalent (Logo, Print Tolerances, Shaft Gauge
Test) are omitted"). Logo() below IS a real feature despite that - v1's
separate SVG_Logo mark (HeliosKlimaxTester.scad:103-104/365-368, an
imported vector image cut into the top face, not engraved text) never
existed in v2 either, so it's a DELIBERATE v1-sourced, not-a-v2-port
addition, same category as the core_shaft enhancement above - see
config/helios.yaml's logo: section for the full derivation (scale_mm_
per_unit had to be re-derived against a real openscad-nightly render,
not copied from v1's raw SVG_Scale=.03 - see lib/svg_import.py's module
docstring for why). v2 also declares Resin_Support/Resin_Support_*
parameters but never builds any support geometry with them (v2's own
header, confirmed: no ResinRod/CutGroove-equivalent module anywhere in
the file) - ResinSupport()/ResinPrint() below are a no-op/alias to
FullElement(), matching that reality rather than inventing a resin-support
system that was never there.
"""

import trimesh

import glyph_poc
import char_overrides
from glyph_poc import (
    DEFAULT_CONE_SEGMENTS as GLYPH_DEFAULT_CONE_SEGMENTS,
    DEFAULT_PLATEN_FN as GLYPH_DEFAULT_PLATEN_FN,
    DEFAULT_MINKOWSKI_ENABLED as GLYPH_DEFAULT_MINKOWSKI_ENABLED,
    DEFAULT_DRAFT_ANGLE_DEG as GLYPH_DEFAULT_DRAFT_ANGLE_DEG,
)
import scad_primitives as sp
import cylinder_machine
import build_log
import svg_import

_configured = False


def configure(config_path):
    """Loads config_path (YAML) and sets this module's globals - see
    blickensderfer.configure()'s docstring for the general scheme. Helios's
    element: section has no wall-thickness/drive-pin keys (no drive pin at
    all - see the module docstring) but DOES have a core_shaft-family
    section (core_chamfer/core_bottom_offset/core_contact_length/
    core_web_*/core_groove_*) - a v4-only enhancement, not ported from v2
    (see the module docstring's "DELIBERATE v4-only ENHANCEMENT" note)."""
    global _configured
    import yaml
    with open(config_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    g = globals()
    g["CONFIG"] = cfg

    font = cfg["font"]
    g["FONT_PATH"] = font["path"]
    g["FONT_SIZE_MM"] = font["size_mm"]

    # Per-character settings - own font/size, x/y nudge, snap onto the
    # baseline/descender (lib/char_overrides.py), resolved once here.
    g["CHAR_OVERRIDES"] = char_overrides.resolve(cfg, g["FONT_PATH"], g["FONT_SIZE_MM"])

    e = cfg["element"]
    # v2/heliosklimax.scad:59 - z=.01, same magnitude as Blickensderfer/
    # Postal (not Mignon/Bennett's 0.001) - no divergence to explain.
    g["z"] = 0.01
    g["Platen_Diameter"] = e["platen_diameter"]
    g["Element_Diameter"] = e["element_diameter"]
    g["Min_Final_Character_Diameter"] = e["min_final_character_diameter"]
    g["Char_Protrusion"] = (e["min_final_character_diameter"] - e["element_diameter"]) / 2.0
    g["Element_Height"] = e["element_height"]
    g["Shaft_Diameter"] = e["shaft_diameter"]
    g["Element_Square_Hole_Position"] = e["element_square_hole_position"]
    g["Element_Square_Hole_Width"] = e["element_square_hole_width"]
    g["Element_Square_Hole_Length"] = e["element_square_hole_length"]
    g["Element_Square_Hole_Support_Height"] = e["element_square_hole_support_height"]
    g["Element_Indicator_Hole_Position"] = e["element_indicator_hole_position"]
    g["Element_Indicator_Hole_Diameter"] = e["element_indicator_hole_diameter"]
    g["Element_Shell_Thickness"] = e["element_shell_thickness"]
    g["Element_Inside_Radius"] = e["element_inside_radius"]
    g["Roof_Vault"] = float(e.get("roof_vault_deg", 0.0))      # 0 = the plain, nearly flat roof
    g["Roof_Fillet"] = float(e.get("roof_fillet_mm", 0.8))
    g["Element_Clip_Height"] = e["element_clip_height"]
    g["Element_Clip_Diameter"] = e["element_clip_diameter"]
    g["Element_Wire_Diameter"] = e["element_wire_diameter"]
    g["Element_Clip_Bite"] = e["element_clip_bite"]
    g["Element_Clip_Angle"] = e["element_clip_angle"]
    # Clip_Height: bridging alias - cylinder_machine.Core()/CoreChamfer()/
    # SecondaryCore() (reused below for the shaft bore, see the module
    # docstring's "v4-only ENHANCEMENT" note) reference the bare name
    # `Clip_Height`, not `Element_Clip_Height` - every other machine that
    # reuses those functions happens to already have a global named exactly
    # that. Set as a second name for the same value rather than renaming
    # Element_Clip_Height everywhere else in this module (which every OTHER
    # Helios-specific function - ClipRetainer/WireClip/the module docstring -
    # already refers to by its original v2-derived name).
    g["Clip_Height"] = g["Element_Clip_Height"]

    # core_shaft family (v4-only enhancement - see the module docstring and
    # config/helios.yaml's header for why these are estimates, not real
    # Helios numbers). Has a clip (like Blickensderfer/Postal), so
    # Core_Top_Z sits above the clip and Core_Taper_Top_Z sits under it -
    # NOT Bennett/Mignon's clip-less Core_Taper_Top_Z=Core_Top_Z.
    g["Core_Chamfer"] = e["core_chamfer"]
    g["Core_Bottom_Offset"] = e["core_bottom_offset"]
    g["Core_Contact_Length"] = e["core_contact_length"]
    g["Core_Web_Width"] = e["core_web_width"]
    g["Core_Web_Qty"] = e["core_web_qty"]
    g["Core_Web_Length"] = e["core_web_length"]
    g["Core_Groove_Qty"] = e["core_groove_qty"]
    g["Core_Groove_D"] = e["core_groove_d"]
    g["Core_Secondary_ID_Offset"] = e["core_groove_d"] / 2 + g["z"]
    g["Core_Top_Z"] = g["Element_Height"] + g["Element_Clip_Height"]
    g["Core_Bottom_Z"] = g["Core_Bottom_Offset"]
    g["Core_Taper_Top_Z"] = g["Element_Height"]

    q = cfg["quality"]
    g["Cyl_Fn"] = q["cyl_fn"]  # now genuinely used - Core()'s shaft-bore facet count
    # Minimum wall-band height (0 = auto, one band per angular facet
    # width). See quality.min_band_height_mm and scad_primitives.
    # square_z_segments; 0/None both mean "no clamp".
    g["Min_Band_Height_Mm"] = q.get("min_band_height_mm", 0.0)
    g["Surface_Fn"] = q["surface_fn"]
    g["Groove_Fn"] = q["groove_fn"]
    g["Platen_Fn"] = q.get("platen_fn", GLYPH_DEFAULT_PLATEN_FN)

    layout = cfg["layout"]
    g["BASELINE_ROW"] = layout["baseline_row"]
    g["CUTOUT_ROW"] = layout["cutout_row"]
    g["LATITUDE_INT"] = 360.0 / layout["latitude_columns"]
    g["BASELINE_Z_OFFSET"] = g["Element_Height"]
    g["PLACEMENT_MAP"] = layout["placement_map"]
    # Physical_Layout=LAYOUT directly in v2 (no Char_Legend remap, unlike
    # Bennett/Mignon) - layout.rows is already in physical placement order.
    g["DHIATENSOR"] = layout["rows"]

    g["PLATEN_RADIUS_MM"] = 1.0 / g["Platen_Diameter"]

    # placement_protrusion: v2/heliosklimax.scad:268 sets Letter_Placement_
    # Protrusion=-.05, but per lib/bennett.py's already-proven derivation
    # (see place_on_cylinder's own docstring), that raw v2 value does NOT
    # carry over to v4's placement_protrusion kwarg - a real bug, caught
    # after shipping (Helios's characters sat far too deep/inset - see
    # SESSION_LOG.md part 25). v2's LetterPlacement and PlatenCutout are
    # TWO INDEPENDENT transforms: Letter_Placement_Protrusion=-.05 only
    # moves where the raw pre-cutout extrusion block starts (v2's own
    # comment: "a small built-in 0.05mm radial inset that only affects
    # placement, not the platen-cutout radius"); the platen cutter that
    # actually determines the visible/physical low point is positioned
    # independently, at Element_Diameter/2+Platen_Diameter/2+Char_
    # Protrusion (this module's own docstring's "v2.0" note - the SAME
    # formula Blickensderfer/Postal use). v4's build_glyph()/
    # place_on_cylinder() have no such split - the scallop is baked into
    # ONE local mesh placed by a SINGLE radial offset - so reproducing
    # v2's real low-point radius requires placement_protrusion=Char_
    # Protrusion (the default), not the small block-only offset. Left at
    # None (omitted from the TextRing/CalibrationTextRing calls below) so
    # it defaults to Char_Protrusion, exactly like Blickensderfer/Postal/
    # Bennett.
    #
    # angle_half_step=0 (no half-column centering term, like Mignon) IS a
    # real, unrelated v2 value (Angle_Half_Step=0, a single unified
    # transform in both v2 and v4 - no two-independent-transforms issue
    # here) - still threaded through as an explicit override.
    g["Angle_Half_Step"] = 0.0

    # SVG Logo - v4-only addition, not a v2 port. See config/helios.yaml's
    # logo: section comment and the module docstring's "Logo() below" note.
    logo = cfg.get("logo", {})
    g["Logo_Enabled"] = logo.get("logo_enabled", False)
    g["Logo_Svg_File"] = logo.get("svg_file", "")
    g["Logo_Scale_Mm_Per_Unit"] = logo.get("scale_mm_per_unit", 0.01)
    g["Logo_Depth_Mm"] = logo.get("logo_depth_mm", 0.3)
    g["Logo_X_Offset_Mm"] = logo.get("x_offset_mm", -6.25)

    align = cfg["alignment"]
    g["ALIGN_KWARGS"] = {
        "mode": align["mode"],
        "center_offset_mm": align["center_offset_mm"],
        "left_offset_mm": align["left_offset_mm"],
        "char_offsets": char_overrides.offsets(g["CHAR_OVERRIDES"]),
    }

    b = cfg["build"]
    g["DEFAULT_FLATNESS_TOLERANCE_MM"] = b["flatness_tolerance_mm"]
    g["DEFAULT_PRE_MINKOWSKI_CHAR_HEIGHT_MM"] = b["pre_minkowski_char_height_mm"]
    # Draft cone height - how much of the total depth the taper sweeps.
    # None (the default) = the whole depth, i.e. the old behavior where
    # pre_minkowski_char_height_mm did both jobs. See glyph_poc.build_glyph.
    g["Minkowski_Cone_Height_Mm"] = b["minkowski_cone_height_mm"]
    # Trim each placed character to its own angular slot so its draft
    # skirt cannot bleed into the neighbour - see
    # cylinder_machine._clip_to_cell. Off by default: at the real 55
    # degree draft the overlap is entirely buried inside the wall, so
    # enabling it changes geometry for no visible gain unless the draft
    # angle or font is pushed harder.
    g["Clip_To_Cell"] = b.get("clip_to_cell", False)
    g["DEFAULT_RESIN_SUPPORT"] = b["resin_support"]
    g["DEFAULT_RENDER_CORE_GROOVE"] = b.get("render_core_groove", True)
    g["DEFAULT_CONE_SEGMENTS"] = q.get("minkowski_fn", GLYPH_DEFAULT_CONE_SEGMENTS)
    g["DEFAULT_MINKOWSKI_ENABLED"] = b.get("minkowski_enabled", GLYPH_DEFAULT_MINKOWSKI_ENABLED)
    g["DEFAULT_DRAFT_ANGLE_DEG"] = b.get("draft_angle_deg", GLYPH_DEFAULT_DRAFT_ANGLE_DEG)

    # resin.* - declared-but-unused, see the module docstring/config
    # comment. Stored only so tune.py's Resin tab has something to show;
    # no function below reads these.
    r = cfg.get("resin", {})
    g["Resin_Support_Base_Thickness"] = r.get("resin_support_base_thickness", 2.0)
    g["Resin_Support_Rod_Thickness"] = r.get("resin_support_rod_thickness", 0.4)
    g["Resin_Support_Min_Height"] = r.get("resin_support_min_height", 1.0)
    g["Resin_Support_Spacing"] = r.get("resin_support_spacing", 3.0)
    g["Resin_Support_Contact_Radius"] = r.get("resin_support_contact_radius", 0.2)

    g["OUTPUT_DIR"] = cfg["output"]["directory"]
    g["OUTPUT_STL_NAME"] = cfg["output"]["stl_name"]

    # Calibration - see blickensderfer.configure()'s matching comment /
    # cylinder_machine.CalibrationTextRing's docstring. Helios's own real
    # Testing_Offsets=[-.5,-.4,...,.6] (12 columns) is exactly
    # testSweepArray(-0.5, 0.1, 12), the same start/interval Mignon's real
    # defaults use; vary_baseline/vary_cutout both false, same as Bennett.
    calibration = cfg.get("calibration", {})
    g["Calibration_Test_Char"] = calibration.get("test_char", "H")
    g["Calibration_Vary_Baseline"] = calibration.get("vary_baseline", False)
    g["Calibration_Vary_Cutout"] = calibration.get("vary_cutout", False)
    g["Calibration_Start"] = calibration.get("start", -0.5)
    g["Calibration_Interval"] = calibration.get("interval", 0.1)

    _configured = True
    g["Logo_Draft"] = glyph_poc.logo_draft(cfg)      # logo/label V-cut angle, 0 = straight walls
    cylinder_machine._receive_config(g, "helios")


def _require_configured():
    if not _configured:
        raise RuntimeError("call helios.configure(config_path) before using this module")


# ------------------------------------------------------------------- Body

def Cylinder():
    # Wall pre-split into bands so the boolean that unions the characters
    # into it never has a full-height face to shatter into slivers - see
    # scad_primitives.cylinder_z's z_segments note. How coarse the bands
    # get is quality.min_band_height_mm (2.0 here, and the config says
    # why); this reads it rather than hardcoding a number.
    _h = Element_Height + 2 * z
    return sp.cylinder_z(Element_Diameter, _h, sections=Surface_Fn, base_z=-z,
                          z_segments=sp.square_z_segments(Element_Diameter, _h, Surface_Fn,
                                                           min_band_height_mm=Min_Band_Height_Mm))


def HollowingElement():
    """v2/heliosklimax.scad ~286-320 - a rotate_extrude() of the 2D convex
    hull of 5 circles (Element_Inside_Radius each), i.e. a true rounded
    pentagon-ish cross-section, not cylinder_machine._hollow_space_profile's
    hand-rounded point list. Built the same way cylinder_machine.WireBite()/
    mignon.AlignmentPin() build a real shapely hull before revolving/
    extruding it.

    Circle resolution=32 and the revolve's sections=Surface_Fn briefly
    got dropped to a hardcoded lower value (part 26) to work around
    generate.py's now-removed HollowSpace() diagnostic being slow against
    this mesh - reverted (part 27) once the diagnostic itself was deleted
    instead, since the actual boolean cut was never the bottleneck. See
    SESSION_LOG.md parts 26-27 for the full story - this function's
    numbers should never need to be hardcoded to work around something
    happening elsewhere."""
    from shapely.geometry import Point
    from shapely.ops import unary_union

    x_min = Shaft_Diameter / 2 + Element_Shell_Thickness + Element_Inside_Radius
    x_max = Element_Diameter / 2 - Element_Shell_Thickness - Element_Inside_Radius
    y_min = Element_Shell_Thickness + Element_Inside_Radius
    y_max = Element_Height - Element_Shell_Thickness - Element_Inside_Radius
    r = Element_Inside_Radius
    centers = [
        (x_min, y_min),               # Bottom Left
        (x_min, y_max - 0.5),         # Top Left
        (x_max, y_max - 0.5),         # Top Right
        ((x_min + x_max) / 2, y_max),  # Top
        (x_max, y_min),               # Bottom Right
    ]
    circles = [Point(px, py).buffer(r, resolution=32) for px, py in centers]
    if Roof_Vault > 0:
        # A tent, highest midway between hub and wall (this roof has no speed holes for domes), 1 mm of plate over its peak
        from shapely.geometry import box as shapely_box
        lower = unary_union([circles[0], circles[4], shapely_box(x_min - r, y_min, x_max + r, Element_Height)]).union(
            unary_union([circles[0], circles[4]]).convex_hull)
        space = sp.revolve_polygon(list(lower.exterior.coords), sections=Surface_Fn)
        return space.intersection(cylinder_machine.vaulted_space(
            x_min - r, x_max + r, Element_Height - 1.0, Roof_Vault, Roof_Fillet, ridge=(x_min + x_max) / 2), engine="manifold")
    hull_poly = unary_union(circles).convex_hull
    profile = list(hull_poly.exterior.coords)
    return sp.revolve_polygon(profile, sections=Surface_Fn)


def MinkCleanup():
    """v2 ~322-326 - top and bottom cleanup cylinders, $fn left unspecified
    in the source (defaults to OpenSCAD's low facet default) - a fixed 20,
    matching Bennett/Mignon's own precedent for this same kind of
    invisible-beyond-the-model cleanup cylinder, not a calibrated value."""
    top = sp.cylinder_z(Element_Diameter + 5, 5, sections=20, base_z=Element_Height)
    bottom = sp.cylinder_z(Element_Diameter + 5, 5, sections=20, base_z=-5)
    return sp.union_all([top, bottom])


def IndicatorHole():
    h = sp.cylinder_z(Element_Indicator_Hole_Diameter, 6, sections=Surface_Fn, center=True)
    return sp.translate(h, [Element_Indicator_Hole_Position, 0, Element_Height - Element_Shell_Thickness / 2])


# AlignmentPinSupport() - v2 ~333-335, a boss the alignment pin hole was
# cut through (see AlignmentPinHole()). Disabled by explicit user
# request (not a v2/porting correction - v2 does have this boss) -
# commented out rather than deleted so it can be reinstated later.
# Uncomment this function AND its call in _assemble() below to restore.
#
# def AlignmentPinSupport():
#     """$fn unspecified in source, same treatment as MinkCleanup() above -
#     Surface_Fn here instead of a fixed 20 since this IS visible/
#     functional model geometry, not a cleanup-only shape."""
#     c = sp.cylinder_z(Element_Square_Hole_Width + 2, Element_Square_Hole_Support_Height, sections=Surface_Fn)
#     return sp.translate(c, [-Element_Square_Hole_Position, 0, Element_Shell_Thickness - z])


def ClipRetainer():
    return sp.cylinder_z(Element_Clip_Diameter, Element_Clip_Height, sections=Surface_Fn,
                          base_z=Element_Height - z)


def AlignmentPinHole():
    return sp.box_centered(
        [Element_Square_Hole_Length, Element_Square_Hole_Width, 10],
        [-Element_Square_Hole_Position, 0, Element_Shell_Thickness / 2])


def WireClip():
    """v2 ~350-359 - hull() of two cylinders (each tipped to lie along X),
    a tapered wire-bite channel - built as trimesh.util.concatenate(...).
    convex_hull (both inputs are convex), the same technique
    cylinder_machine.CoreEllipses()/RevolverSolid() use for a hull of
    solids trimesh has no direct primitive for."""
    c1 = sp.cylinder_z(Element_Wire_Diameter, 8, sections=Surface_Fn, center=True)
    c1 = sp.scad_transform(c1, ("rotate", [0, -90, 0]))
    c2 = sp.cylinder_z(Element_Wire_Diameter + 1.0, 8, sections=Surface_Fn, center=True)
    c2 = sp.scad_transform(c2, ("translate", [0, -5, 0.5]), ("rotate", [0, -90, 0]))
    hull = trimesh.util.concatenate([c1, c2]).convex_hull
    return sp.scad_transform(
        hull,
        ("rotate", [0, 0, Element_Clip_Angle]),
        ("translate", [0, -Shaft_Diameter / 2 - Element_Wire_Diameter / 2 + Element_Clip_Bite,
                        Element_Height + Element_Wire_Diameter / 2]),
    )


# ---------------------------------------------------------------- Element
# See the module docstring's "Two-stage difference" note - _assemble()
# reproduces v2's real nested difference()s: stage-1 cuts (HollowingElement/
# MinkCleanup/IndicatorHole) happen BEFORE ClipRetainer() (and, if
# reinstated, AlignmentPinSupport()) is added, so it's never touched by
# stage-1's cuts, only by the genuine final-stage ones (AlignmentPinHole/
# WireClip/the core_shaft family - see _final_cut()). The core_shaft parts
# are all near the shaft axis (radius well under Element_Square_Hole_
# Position=8.92mm), so they don't reach back into where AlignmentPinSupport's
# boss would sit if reinstated - verified by the hard-gate watertight/
# is_volume check, not just assumed from the numbers.

def _assemble(text_ring):
    base = sp.union_all([text_ring, Cylinder()])
    stage1_cut = sp.union_all([HollowingElement(), MinkCleanup(), IndicatorHole()])
    stage1_body = base.difference(stage1_cut, engine="manifold")
    # AlignmentPinSupport() disabled - see its own (commented-out)
    # definition above. Uncomment both to restore.
    return sp.union_all([stage1_body, ClipRetainer()])


def Logo():
    """"SVG Logo" (v1/HeliosKlimax/HeliosKlimaxTester.scad:365-368,
    SVG_Logo toggle) - DELIBERATE v4-only ADDITION, not a v2 port (v2 has
    no Logo concept for Helios at all - see the module docstring and
    config/helios.yaml's logo: section). Cut into the top face, same as
    v1: `translate([x_offset,0,Element_Height-depth]) rotate([0,0,90])
    linear_extrude(depth+z) scale(...) import(svg, center=true)` - no
    Minkowski draft (v1's own SVG_Logo is a plain linear_extrude, not
    drafted like struck text)."""
    flat = svg_import.build_svg_logo_mesh_2d(
        [Logo_Svg_File], DEFAULT_FLATNESS_TOLERANCE_MM, Logo_Scale_Mm_Per_Unit)
    prism = trimesh.creation.extrude_triangulation(flat.vertices[:, :2], flat.faces, Logo_Depth_Mm + z)
    prism = glyph_poc.v_cut_flat(prism, Logo_Depth_Mm, Logo_Draft)
    return sp.scad_transform(
        prism,
        ("translate", [Logo_X_Offset_Mm, 0, Element_Height - Logo_Depth_Mm]),
        ("rotate", [0, 0, 90]),
    )


def _final_cut(render_core_groove=None):
    render_core_groove = DEFAULT_RENDER_CORE_GROOVE if render_core_groove is None else render_core_groove
    parts = [
        AlignmentPinHole(),
        WireClip(),
        cylinder_machine.Core(0),
        cylinder_machine.CoreChamfer(0),
        cylinder_machine.SecondaryCore(0),
        cylinder_machine.CoreEllipses(),
    ]
    if render_core_groove:
        parts.append(cylinder_machine.CoreGrooves(0))
    if Logo_Enabled:
        parts.append(Logo())
    return sp.union_all(parts)


def Additive(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, align_kwargs=None, cone_segments=None,
             platen_fn=None, minkowski_enabled=None,
             draft_angle_deg=None):
    text_ring, char_parts = cylinder_machine.TextRing(
        flatness_tolerance_mm=flatness_tolerance_mm, pre_minkowski_char_height_mm=pre_minkowski_char_height_mm, align_kwargs=align_kwargs,
        cone_segments=cone_segments, platen_fn=platen_fn, minkowski_enabled=minkowski_enabled, draft_angle_deg=draft_angle_deg,
        angle_half_step=Angle_Half_Step)
    return _assemble(text_ring), char_parts


def Subtractive(render_core_groove=None):
    """Not literally what's subtracted in one boolean step in FullElement
    (that's staged - see the module docstring) - unions EVERY negative/
    cutter shape from both stages together, only for generate.py's
    --cut-bodies debug visualization, which just wants to see every
    negative shape at once."""
    return sp.union_all([HollowingElement(), MinkCleanup(), IndicatorHole(), _final_cut(render_core_groove)])


def FullElement(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, render_core_groove=None, align_kwargs=None,
                 cone_segments=None, platen_fn=None, minkowski_enabled=None,
                 draft_angle_deg=None):
    _require_configured()
    additive, char_parts = Additive(flatness_tolerance_mm, pre_minkowski_char_height_mm, align_kwargs=align_kwargs,
                                     cone_segments=cone_segments,
                                     platen_fn=platen_fn, minkowski_enabled=minkowski_enabled,
                                     draft_angle_deg=draft_angle_deg)
    build_log.mesh_report(additive, "Additive")
    full = additive.difference(_final_cut(render_core_groove), engine="manifold")
    full, _, _, _ = sp.check_and_repair(full, label="FullElement")
    return full, char_parts


# ---------------------------------------------------------------- Calibration

def CalibrationAdditive(test_char=None, vary_baseline=None, vary_cutout=None, start=None, interval=None,
                         reference_baseline_row=None, reference_cutout_row=None,
                         flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, align_kwargs=None,
                         cone_segments=None, platen_fn=None,
                         minkowski_enabled=None, draft_angle_deg=None):
    text_ring, mapping_lines = cylinder_machine.CalibrationTextRing(
        test_char, vary_baseline, vary_cutout, start, interval,
        reference_baseline_row, reference_cutout_row, flatness_tolerance_mm, pre_minkowski_char_height_mm,
        align_kwargs=align_kwargs, cone_segments=cone_segments,
        platen_fn=platen_fn,
        minkowski_enabled=minkowski_enabled, draft_angle_deg=draft_angle_deg,
        angle_half_step=Angle_Half_Step)
    return _assemble(text_ring), mapping_lines


def CalibrationElement(test_char=None, vary_baseline=None, vary_cutout=None, start=None, interval=None,
                        reference_baseline_row=None, reference_cutout_row=None,
                        flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, render_core_groove=None,
                        align_kwargs=None, cone_segments=None, platen_fn=None, minkowski_enabled=None, draft_angle_deg=None):
    _require_configured()
    additive, mapping_lines = CalibrationAdditive(
        test_char, vary_baseline, vary_cutout, start, interval,
        reference_baseline_row, reference_cutout_row, flatness_tolerance_mm, pre_minkowski_char_height_mm,
        align_kwargs=align_kwargs, cone_segments=cone_segments,
        platen_fn=platen_fn,
        minkowski_enabled=minkowski_enabled, draft_angle_deg=draft_angle_deg)
    build_log.mesh_report(additive, "CalibrationAdditive")
    full = additive.difference(_final_cut(render_core_groove), engine="manifold")
    full, _, _, _ = sp.check_and_repair(full, label="CalibrationElement")
    return full, mapping_lines


# ------------------------------------------------------------- Resin support
# v2 declares Resin_Support/Resin_Support_* parameters but never builds any
# support geometry with them (see the module docstring) - ResinSupport()/
# ResinPrint() are therefore a plain no-op/alias to FullElement(), matching
# that reality rather than inventing a resin-support system that was never
# actually there. Kept as real functions (not simply omitted) so tune.py's
# always-present "Resin supports" checkbox (see tune.py's _compose_build_tab)
# does something sane for Helios instead of crashing with AttributeError.

def ResinSupport():
    return None


def ResinPrint(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, render_core_groove=None, align_kwargs=None,
               cone_segments=None, platen_fn=None, minkowski_enabled=None,
               draft_angle_deg=None):
    return FullElement(flatness_tolerance_mm, pre_minkowski_char_height_mm, render_core_groove, align_kwargs,
                        cone_segments=cone_segments,
                        platen_fn=platen_fn, minkowski_enabled=minkowski_enabled,
                        draft_angle_deg=draft_angle_deg)
