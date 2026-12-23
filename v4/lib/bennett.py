"""
v4 full-fidelity Bennett body - ports v2/bennett.scad's Assemble()/
ResinPrint() structure directly, using the SAME origin/orientation
convention as v2 (Z=0 at the bottom face of the main disk, Z+ up through
the top face - Baseline_Z_Offset=0, Bennett's Baseline/Cutout arrays are
already absolute heights from the bottom face, same convention Mignon
uses, unlike Blickensderfer/Postal's negative-from-clip-end convention).

All real-machine numbers live in config/bennett.yaml, not here - call
configure(path) once before using anything else in this module (see
generate.py).

Bennett shares the glyph placement/text pipeline (TextRing/
CalibrationTextRing, place_on_cylinder with the DEFAULT placement_
protrusion=Char_Protrusion - same as Blickensderfer/Postal, deliberately
NOT the placement_protrusion=0 place_on_cylinder's own docstring names
Bennett/Mignon/Helios for. That guidance is a straight copy of v2's
Letter_Placement_Protrusion=0, which does not survive translation: v2
applies Char_Protrusion via a SEPARATE transform (PlatenCutout's cutting-
cylinder position, independent of LetterPlacement's block origin), while
v4 bakes the platen scallop into one local mesh placed by a single
placement_protrusion offset - passing 0 here silently pins every
character's real-world "low point" (what a caliper measures across two
opposing characters as Min_Final_Character_Diameter) to Element_Diameter/
2 no matter what min_final_character_diameter is configured to, instead
of Element_Diameter/2+Char_Protrusion like v2 actually produces - see
configure()'s comment for the full derivation) and lib/core_shaft.scad's
shared SecondaryCore/CoreGrooves/CoreChamfer/
CoreEllipses (Core_Taper_Top_Z=Core_Top_Z - no clip, so the taper's own
top landmark coincides with the absolute top instead of sitting under a
clip like Blickensderfer/Postal, matching lib/core_shaft.scad's own
documented default for exactly this case) with cylinder_machine.py.
DEVIATES from v1/v2 on one point: CoreChamfer's top chamfer, which v1/v2
never call (Core_Chamfer_Top=False - no clip to chamfer under, so the
original author skipped it), is enabled here (chamfer_top=True) with a
sized-up chamfer that meets bennett.RoofTaper()'s cone exactly where
their two surfaces cross - see configure()'s Core_Chamfer_Top_Size
derivation and _subtractive_parts() below.
Unlike Mignon, Bennett does NOT override Angle_Half_Step (v2 never sets
it, so it stays at the shared lib's default 0.5 - verified algebraically:
Bennett's own Theta=-(360/28*col+360/(2*28)) reduces to exactly
(0.5+col)*Latitude_Int, the same formula shape as Blickensderfer/Postal,
just with LATITUDE_INT negative instead of positive - a sign difference,
not a structural one).

Everything else is fully bespoke - confirmed by direct comparison against
v2/bennett.scad: two positioner pins with a small top chamfer
(PositionerPins) instead of a wire clip, a 9-point rotate_extrude()
polygon shaft bore (HollowBody) instead of core_shaft.scad's
HollowSpace()+BottomSlopedSpace() combination, a full 3-row x 28-column
grid of physical alignment/screw holes (AlignmentHoles) with no
Blickensderfer/Postal equivalent at all, two independent flat
whole-string engraved-text groups cut into the bottom face near the shaft
(LabelText - v2 calls text() directly per whole string with
halign=valign="center", not a ring of individually angle-placed
characters like Blickensderfer/Postal's LogoText or Mignon's
ElementLogo/ElementLabel), a simple fixed 8-hole SpeedHoles ring (own
diameter/radius names, no core-groove-family relationship), top+bottom
countersinks and an indicator hole/roof taper (TopCountersink/
BottomCountersink/RoofTaper/IndicatorHole), and fully bespoke
resin-support placement (own ring+groove+raft rotate_extrude, 8+8+4
ResinRod() calls at three different radii/heights - no CutGroove/
SpeedHoleSupport/DrivePinSupport/BottomSupports concepts at all, though it
DOES reuse cylinder_machine._resin_rod() for the rod primitive itself,
same as Mignon - see lib/resin_rod.scad's header comment).

No Shaft Gauge Test (v2/bennett.scad:24 - "Sections with no Bennett
equivalent (Print Tolerances, Shaft Gauge Test) are omitted rather than
left empty" - confirmed, Blickensderfer/Postal-only, same as Mignon).
"""

import numpy as np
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

_configured = False


END_RELIEF = 1.0       # mm, bore widened behind the chamfer at each end


def configure(config_path):
    """Loads config_path (YAML) and sets this module's globals - see
    blickensderfer.configure()'s docstring for the general scheme."""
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

    label = cfg["label"]
    g["LABEL_FONT_PATH"] = label["font_path"]
    g["Shuttle_Label1a"] = label["label1a"]
    g["Shuttle_Label1b"] = label["label1b"]
    g["Shuttle_Label2"] = label["label2"]
    g["Shuttle_Label_Size"] = label["label_size_mm"]
    g["Shuttle_Label_Depth"] = label["depth_mm"]
    g["Shuttle_Label1a_Radial"] = label["label1a_radial_mm"]
    g["Shuttle_Label1b_Radial"] = label["label1b_radial_mm"]
    g["Shuttle_Label2_Radial"] = label["label2_radial_mm"]

    from roof_surface import with_preset
    e = with_preset("bennett", cfg["element"])
    g["z"] = 0.001
    g["Platen_Diameter"] = e["platen_diameter"]
    g["Element_Diameter"] = e["element_diameter"]
    g["Min_Final_Character_Diameter"] = e["min_final_character_diameter"]
    g["Char_Protrusion"] = (e["min_final_character_diameter"] - e["element_diameter"]) / 2.0
    g["Element_Height"] = e["element_height"]
    g["Shaft_Diameter"] = e["shaft_diameter"]
    g["Element_Positioner_Pin_Diameter"] = e["positioner_pin_diameter"]
    g["Element_Positioner_Pin_Radius"] = e["positioner_pin_radius"]
    g["Positioner_Pin_Slot"] = float(e.get("positioner_pin_slot_mm", 0.0))
    g["Indicator_Diameter"] = e["indicator_diameter"]
    g["Alignment_Hole_Diameter"] = e["alignment_hole_diameter"]
    g["Alignment_Hole_Depth"] = e["alignment_hole_depth"]
    g["Alignment_Hole_Chamfer"] = e["alignment_hole_chamfer"]
    g["Alignment_Hole"] = e["alignment_hole_height"]
    g["Speed_Hole_Diameter"] = e["speed_hole_diameter"]
    g["Speed_Hole_Radius"] = e["speed_hole_radius"]
    g["Speed_Hole_Quantity"] = e["speed_hole_quantity"]
    g["Countersink_Diameter"] = e["countersink_diameter"]
    g["Top_Countersink_Depth"] = e["top_countersink_depth"]
    g["Bottom_Countersink_Depth"] = e["bottom_countersink_depth"]
    g["Shell_Size"] = e["shell_size"]
    g["Roof_Vault"] = float(e.get("roof_vault_deg", 0.0))      # 0 = the plain shallow roof
    # the plate that is the ceiling while printing: the bottom one when the element is printed top face down
    g["Roof_Is_Bottom"] = bool(cfg["build"].get("print_upside_down", False) or cfg["build"]["resin_support"])
    g["Roof_Fillet"] = float(e.get("roof_fillet_mm", 0.5))
    g["Roof_Style"] = str(e.get("roof_style", "arched"))        # steepen = the tested roof (roof_surface.PRESETS); see the yaml for the others
    g["Floor_Fillet"] = float(e.get("floor_fillet_mm", 0.0))    # steepen only: round the hollow's other end into hub and wall
    g["Core_Web_Reach"] = float(e.get("core_web_reach_mm", 5.0))
    g["Core_Web_Peak"] = bool(e.get("core_web_peak", False))
    g["Core_Groove_Qty"] = e["core_groove_qty"]
    g["Core_Groove_D"] = e["core_groove_d"]
    g["Core_Chamfer"] = e["core_chamfer"]
    g["Core_Bottom_Offset"] = e["core_bottom_offset"]
    g["Core_Contact_Length"] = e["core_contact_length"]
    g["Core_Web_Width"] = e["core_web_width"]
    g["Core_Web_Qty"] = e["core_web_qty"]
    if g["Roof_Vault"] > 0:                                    # hub slots lower, clear of the roof webs' feet
        g["Core_Web_Lower"] = -1.9 if g["Roof_Is_Bottom"] else 2.0
        _q = e["speed_hole_quantity"]                          # and each in line with a speed hole or a pin hole, never a web
        g["Core_Web_Bearings"] = [90.0] + [(np.floor((90.0 + 360.0 * n / e["core_web_qty"]) * _q / 360.0) + 0.5) * 360.0 / _q
                                           for n in range(1, e["core_web_qty"])]
    g["Core_Web_Length"] = e["core_web_length"]
    g["Core_Secondary_ID_Offset"] = e["core_groove_d"] / 2.0 + g["z"]

    # Core_Top_Z used to carry an unexplained "-1+s" (v1/v2's own literal,
    # BennettElement.scad:417) - traced that "-1" to RoofTaper()'s base_z
    # (Element_Height-Top_Countersink_Depth-1, see RoofTaper() below):
    # RoofTaper() carves a cone from d=0 at its base_z widening to the
    # full Countersink_Diameter at the countersink mouth (base_z+1), only
    # when Generate_Support is on. Core_Top_Z is now explicitly coupled to
    # that same toggle instead of unconditionally assuming the roof cut
    # exists - with no resin support, there's no roof cone to stay clear
    # of, so the core/shaft taper's top landmark sits right at the
    # countersink mouth instead of dropping under it.
    #
    # When Generate_Support IS on, rather than a fixed-margin fudge factor
    # (the old "+s"), the top core-chamfer is extended UPWARD past
    # Core_Top_Z, past where an un-extended chamfer would flat-cap, until
    # its cone's opening radius exactly coincides with RoofTaper's cone -
    # the two carved surfaces blend smoothly with no gap and no arbitrary
    # safety margin (see TopCoreChamfer() below, which builds this
    # directly rather than through cylinder_machine.CoreChamfer()'s
    # built-in top branch - that helper pins the WIDE end at Core_Top_Z
    # and lets the NARROW end drift as its chamfer size grows, the
    # opposite of what's needed: the narrow end must stay put at the
    # normal unmodified position while the wide end extends upward).
    # Both cones are lines in (height above Core_Top_Z, radius) space:
    #   chamfer: r = (Shaft_Diameter/2 + Core_Secondary_ID_Offset/4 + Core_Chamfer) + h
    #     (h = how far the wide end is pushed above Core_Top_Z; the cone's
    #     slope is ~1 - CoreChamferShape's d1 radius grows by exactly
    #     Core_Chamfer over a height of Core_Chamfer+z)
    #   roof:    r = (Countersink_Diameter/2) * h
    # Solving r_chamfer(h)=r_roof(h) for h gives Core_Chamfer_Top_Size
    # (the chamfer's new overall size, narrow end anchored, wide end
    # pushed out to the crossing point) and Core_Chamfer_Top_Anchor_Z
    # (=Core_Top_Z+h, where TopCoreChamfer() places the wide end).
    generate_support = cfg["build"]["resin_support"]
    if generate_support:
        g["Core_Top_Z"] = g["Element_Height"] - g["Top_Countersink_Depth"] - 1
        _chamfer_flat_r = g["Shaft_Diameter"] / 2.0 + g["Core_Secondary_ID_Offset"] / 4.0
        _roof_slope = g["Countersink_Diameter"] / 2.0
        _crossing_h = (_chamfer_flat_r + g["Core_Chamfer"]) / (_roof_slope - 1.0)
    else:
        g["Core_Top_Z"] = g["Element_Height"] - g["Top_Countersink_Depth"]
        _crossing_h = 0.0
    g["Core_Chamfer_Top_Size"] = g["Core_Chamfer"] + _crossing_h
    g["Core_Chamfer_Top_Anchor_Z"] = g["Core_Top_Z"] + _crossing_h
    g["Core_Bottom_Z"] = g["Bottom_Countersink_Depth"] + END_RELIEF     # where the tight bore starts
    # Both openings are the Blickensderfer/Postal top one: chamfer, then a
    # stretch of bore widened to the grooves' depth, then the tight bore. Theirs
    # is as long as the clip collar; there is none here, so 1 mm. (It used to
    # have none at all, and the chamfer looked undersized next to theirs.)
    # _subtractive_parts() passes chamfer_top=False to
    # cylinder_machine.CoreChamfer() (bottom only) and adds the top piece
    # separately via TopCoreChamfer() below instead (DEVIATES from v1/v2's
    # Core_Chamfer_Top=False - see this module's docstring and
    # TopCoreChamfer() for why).
    g["Core_Taper_Top_Z"] = g["Core_Top_Z"] - END_RELIEF

    q = cfg["quality"]
    g["Cyl_Fn"] = q["cyl_fn"]
    # Minimum wall-band height (0 = auto, one band per angular facet
    # width). See quality.min_band_height_mm and scad_primitives.
    # square_z_segments; 0/None both mean "no clamp".
    g["Min_Band_Height_Mm"] = q.get("min_band_height_mm", 0.0)
    g["Surface_Fn"] = q["surface_fn"]
    g["Groove_Fn"] = q["groove_fn"]
    g["Alignment_Hole_Fn"] = q["alignment_hole_fn"]
    g["Platen_Fn"] = q.get("platen_fn", GLYPH_DEFAULT_PLATEN_FN)

    layout = cfg["layout"]
    g["BASELINE_ROW"] = layout["baseline_row"]
    g["CUTOUT_ROW"] = layout["cutout_row"]
    # v2/bennett.scad:112 - Latitude_Int=-360/28 - NEGATIVE, same sign
    # convention as Mignon (see this module's docstring for the algebraic
    # verification against Bennett's own Theta formula).
    g["LATITUDE_INT"] = -360.0 / layout["latitude_columns"]
    g["BASELINE_Z_OFFSET"] = 0.0
    g["PLACEMENT_MAP"] = layout["placement_map"]
    # v2/bennett.scad:290-293 - Physical_Layout=[for (row) [for (col)
    # Layout[row][Char_Legend[col]]]] - same keyboard-legend-order storage
    # + Char_Legend content remap scheme config/mignon.yaml's layout.
    # char_legend already uses (see lib/mignon.py's configure() for the
    # full explanation) - applied once here rather than baked into the
    # stored data.
    char_legend = layout.get("char_legend", list(range(layout["latitude_columns"])))
    g["CHAR_LEGEND"] = char_legend
    g["DHIATENSOR"] = [[row[char_legend[c]] for c in range(len(char_legend))] for row in layout["rows"]]

    g["PLATEN_RADIUS_MM"] = 1.0 / g["Platen_Diameter"]

    # v2/bennett.scad:309 sets Letter_Placement_Protrusion=0, but that does
    # NOT mean cylinder_machine.place_on_cylinder's placement_protrusion
    # kwarg should be 0 - the two live at different levels of the
    # pipeline. In v2, LetterPlacement (block origin) and PlatenCutout
    # (the scallop-cutting cylinder's position) are two INDEPENDENT
    # world-space transforms - Blickensderfer/Postal add Char_Protrusion
    # to both (redundant but consistent), Bennett/Mignon add it only to
    # PlatenCutout (Letter_Placement_Protrusion=0), relying on
    # Letter_Extrude_Offset to still reach the cutout surface. Either way,
    # PlatenCutout ALWAYS positions its cutting cylinder at
    # Element_Diameter/2+Platen_Diameter/2+Char_Protrusion, so the
    # resulting "low point" (the scallop's shallowest point, i.e. what a
    # caliper measures as Min_Final_Character_Diameter across two opposing
    # characters) always ends up at Element_Diameter/2+Char_Protrusion,
    # regardless of Letter_Placement_Protrusion.
    #
    # v4's build_glyph()/place_on_cylinder() don't have two independent
    # transforms - the scallop is baked into ONE local mesh (via
    # pre_minkowski_char_height_mm) that then gets radially placed by a SINGLE offset,
    # placement_protrusion. place_on_cylinder's own docstring proves the
    # low point (mesh z_local=pre_minkowski_char_height_mm) lands at exactly
    # Element_Diameter/2+placement_protrusion - so placement_protrusion
    # must equal Char_Protrusion to reproduce v2's real low-point radius,
    # NOT 0 (0 pins the low point to Element_Diameter/2 no matter what
    # min_final_character_diameter is set to - confirmed empirically: it
    # was a dead config field). This differs from the (incorrect) guidance
    # in place_on_cylinder's own docstring, which named Bennett/Mignon/
    # Helios as machines that should pass 0 - a straight copy of v2's
    # Letter_Placement_Protrusion value that doesn't survive v4's
    # different transform structure. Simplest fix: don't override at all -
    # omit placement_protrusion from the TextRing/CalibrationTextRing
    # calls below, so it defaults to Char_Protrusion, exactly like
    # Blickensderfer/Postal.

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
    g["DEFAULT_RENDER_CORE_GROOVE"] = b.get("render_core_groove", True)
    g["DEFAULT_RESIN_SUPPORT"] = b["resin_support"]
    g["DEFAULT_CONE_SEGMENTS"] = q.get("minkowski_fn", GLYPH_DEFAULT_CONE_SEGMENTS)
    g["DEFAULT_MINKOWSKI_ENABLED"] = b.get("minkowski_enabled", GLYPH_DEFAULT_MINKOWSKI_ENABLED)
    g["DEFAULT_DRAFT_ANGLE_DEG"] = b.get("draft_angle_deg", GLYPH_DEFAULT_DRAFT_ANGLE_DEG)
    # Generate_Support - Bennett's own name for the same real toggle every
    # other machine calls build.resin_support - also gates RoofTaper()'s
    # cut (v2/bennett.scad:465-469's `if (Generate_Support==true)`), not
    # just whether ResinPrint() itself gets built.
    g["Generate_Support"] = g["DEFAULT_RESIN_SUPPORT"]

    r = cfg["resin"]
    g["Resin_Fn"] = r["resin_fn"]
    g["Resin_Support_Wire_Thickness"] = r["rod_od"]
    g["Resin_Rod_OD"] = r["rod_od"]
    g["Resin_Tip_OD"] = r["tip_od"]
    g["Resin_Tip_L"] = r["tip_l"]
    g["Resin_Inset"] = r["inset"]
    g["Resin_Raft_OD"] = r["raft_od"]
    g["Resin_Support_Height"] = r["support_height"]
    g["Resin_Support_Thickness"] = r["support_thickness"]
    # Resin_Raft_Thickness=Resin_Support_Thickness, Resin_Min_Rod_Height=
    # -Resin_Raft_Thickness (v2/bennett.scad:363-364) - two derived names
    # for one config value, not independently stored.
    g["Resin_Raft_Thickness"] = r["support_thickness"]
    g["Resin_Min_Rod_Height"] = -g["Resin_Raft_Thickness"]
    # v2/bennett.scad:354 - Resin_Rod_Raft=true (unlike Mignon's false) -
    # Bennett's own ring/raft only reaches the outer edge, so every rod
    # still needs its own small individual raft.
    g["Resin_Rod_Raft"] = True
    g["Resin_Support_Cut_Groove_Diameter"] = r["cut_groove_diameter"]
    g["Resin_Support_Cut_Groove_Thickness"] = r["cut_groove_thickness"]
    g["Pyramidzoffset"] = 1.0 / np.cos(np.arctan(2.0 / g["Countersink_Diameter"]))

    g["OUTPUT_DIR"] = cfg["output"]["directory"]
    g["OUTPUT_STL_NAME"] = cfg["output"]["stl_name"]

    # Calibration - see blickensderfer.configure()'s matching comment /
    # cylinder_machine.CalibrationTextRing's docstring. Bennett's real
    # Testing_Offsets=[-.65,-.6,...,.7] (28 columns) is exactly
    # testSweepArray(-0.65, 0.05, 28); unlike every other machine, v2's
    # own real Testing_Baseline/Testing_Cutout defaults are BOTH false.
    calibration = cfg.get("calibration", {})
    g["Calibration_Test_Char"] = calibration.get("test_char", "H")
    g["Calibration_Vary_Baseline"] = calibration.get("vary_baseline", False)
    g["Calibration_Vary_Cutout"] = calibration.get("vary_cutout", False)
    g["Calibration_Start"] = calibration.get("start", -0.65)
    g["Calibration_Interval"] = calibration.get("interval", 0.05)

    _configured = True
    g["Logo_Draft"] = glyph_poc.logo_draft(cfg)      # logo/label V-cut angle, 0 = straight walls
    cylinder_machine._receive_config(g, "bennett")


def _require_configured():
    if not _configured:
        raise RuntimeError("call bennett.configure(config_path) before using this module")


# ------------------------------------------------------------------- Body

def Cylinder():
    return sp.cylinder_z(Element_Diameter, Element_Height, sections=Surface_Fn,
                          z_segments=sp.square_z_segments(Element_Diameter,
                                                           Element_Height, Surface_Fn,
                                                           Min_Band_Height_Mm))


def PositionerPins():
    """v2/bennett.scad:372-383 - two positioner pins (opposite each other,
    theta=90/270deg) with a small chamfer cone to clean up print artifacts
    that would otherwise drag on the alignment pins.

    DEVIATES from v2/v1 here: the original places the chamfer at the
    bottom mouth (Bottom_Countersink_Depth+Shell_Size), smooth end facing
    down toward the floor. Confirmed with Leonard these pins actually mate
    from the top, so the chamfer is mirrored to the top mouth
    (Element_Height-Top_Countersink_Depth-Shell_Size) with its taper
    direction flipped to match: the smooth end (matching the plain pin
    diameter) faces the top/roof mouth, the abrupt step faces down into
    the body - the same relationship the original had to the bottom
    mouth, just mirrored."""
    parts = []
    half = Positioner_Pin_Slot / 2
    for n in (0, 1):
        theta_deg = 180 * n + 90
        c, s_ = np.cos(np.radians(theta_deg)), np.sin(np.radians(theta_deg))
        pin = sp.cylinder_z(Element_Positioner_Pin_Diameter, Element_Height + 2 * z, sections=Cyl_Fn)
        chamfer = sp.frustum_z(Element_Positioner_Pin_Diameter + 1, Element_Positioner_Pin_Diameter, 2,
                                sections=Cyl_Fn,
                                base_z=Element_Height - Top_Countersink_Depth - Shell_Size - 2)
        if half > 0:   # Positioner_Pin_Slot: a slot along the radius, centred on the pin's place (Leonard 2026-12-22)
            pin, chamfer = (trimesh.util.concatenate([sp.translate(m, [d * c, d * s_, 0]) for d in (-half, half)]).convex_hull
                            for m in (pin, chamfer))
        group = sp.union_all([pin, chamfer])
        r = Element_Positioner_Pin_Radius
        parts.append(sp.translate(group, [r * c, r * s_, -z]))
    return sp.union_all(parts)


def HollowBody():
    """v2/bennett.scad:386-395 - a 9-point rotate_extrude() polygon shaft
    bore, built from two small landmark arrays (XArray/YArray) and an
    index pattern (XYPattern) rather than a literal point list - ported
    mechanically (same arrays/pattern), not hand-simplified. Asd/Drop are
    Bennett's own unexposed plain top-level constants (v2/bennett.scad:
    384-385, never customizer sliders), kept as code literals here, same
    treatment as s/z."""
    Asd = 1.0
    Drop = 0.5
    roof_slope = 1.0 / (Countersink_Diameter / 2.0)
    x_array = [
        Shaft_Diameter / 2 + Shell_Size + Core_Secondary_ID_Offset,
        Shaft_Diameter / 2 + Shell_Size + Core_Secondary_ID_Offset + Asd,
        ((Element_Diameter / 2 - Shell_Size) + (Shaft_Diameter / 2 + Shell_Size + Core_Secondary_ID_Offset)) / 2,
        Element_Diameter / 2 - Shell_Size - Asd,
        Element_Diameter / 2 - Shell_Size,
    ]
    y_array = [
        Bottom_Countersink_Depth + Shell_Size,
        Bottom_Countersink_Depth + Shell_Size + Drop,
        Bottom_Countersink_Depth + Shell_Size + Drop + Asd,
        Element_Height - Top_Countersink_Depth - Shell_Size - Asd,
        Element_Height - Top_Countersink_Depth - Shell_Size,
        Element_Height - Top_Countersink_Depth - Shell_Size - Asd - roof_slope * (Countersink_Diameter / 2 - x_array[0]),
        Element_Height - Top_Countersink_Depth - Shell_Size - roof_slope * (Countersink_Diameter / 2 - x_array[0]),
    ]
    xy_pattern = [(0, 2), (0, 5), (1, 6), (3, 4), (4, 3), (4, 2), (3, 1), (2, 0), (1, 1)]
    profile = [(x_array[xi], y_array[yi]) for xi, yi in xy_pattern]
    if Roof_Vault > 0:
        if Roof_Is_Bottom:
            profile = [(x_array[0], 0.0)] + profile[1:5] + [(x_array[4], 0.0)]
        else:
            profile = [(x_array[0], y_array[2]), (x_array[0], Element_Height), (x_array[4], Element_Height)] + profile[5:]
        if Roof_Style == "steepen" and Floor_Fillet > 0:        # the rounded floor below is the whole other end
            profile = [(x_array[0], 0.0), (x_array[0], Element_Height), (x_array[4], Element_Height), (x_array[4], 0.0)]
            ends = ([(x_array[1], Element_Height - y_array[6]), (x_array[3], Element_Height - y_array[4])] if Roof_Is_Bottom
                    else [(x_array[1], y_array[1]), (x_array[2], y_array[0]), (x_array[3], y_array[1])])     # (r, z) as printed
            return sp.revolve_polygon(profile, sections=Surface_Fn).intersection(_roof_vault(ends), engine="manifold")
        hollow = sp.revolve_polygon(profile, sections=Surface_Fn).intersection(_roof_vault(), engine="manifold")
        return hollow if Roof_Is_Bottom else sp.union_all([hollow, *_teardrops()])
    return sp.revolve_polygon(profile, sections=Surface_Fn)


def _teardrops():
    """Pointed tops over the top row of alignment holes, only inside the hollow:
    where such a hole runs through a roof web its round top would overhang."""
    from shapely.geometry import Polygon as ShapelyPolygon
    r, z0 = Alignment_Hole_Diameter / 2, max(Alignment_Hole)
    q, tip = r / np.sqrt(2), r * np.sqrt(2)
    inner, outer = Element_Diameter / 2 - Alignment_Hole_Depth + r, Element_Diameter / 2 - Shell_Size     # from the hole's round end
    parts = []
    for n in range(len(PLACEMENT_MAP)):
        prism = trimesh.creation.extrude_polygon(ShapelyPolygon([(-q, 0), (q, 0), (q, q), (0, tip), (-q, q)]), outer - inner)
        parts.append(sp.scad_transform(prism, ("rotate", [0, 0, (0.5 + n) * LATITUDE_INT]), ("translate", [inner, 0, z0]), ("rotate", [90, 0, 90])))
    return parts


def roof_openings():
    """(x, y, radius) of everything that goes through the roof: speed holes, then the two positioner pin holes."""
    a = 2 * np.pi / Speed_Hole_Quantity * (np.arange(Speed_Hole_Quantity) + 0.5)
    return ([(Speed_Hole_Radius * np.cos(t), Speed_Hole_Radius * np.sin(t), Speed_Hole_Diameter / 2) for t in a]
            + [_pin_opening(s) for s in (1, -1)])


def _pin_opening(s):
    """A positioner pin hole as roof_surface sees it: round, or (Positioner_Pin_Slot > 0) a radial slot."""
    o = (0.0, s * Element_Positioner_Pin_Radius, Element_Positioner_Pin_Diameter / 2)
    return o + (Positioner_Pin_Slot,) if Positioner_Pin_Slot > 0 else o


def _roof_vault(floor_line=None):
    """The space under Bennett's vaulted roof, one smooth surface (lib/
    roof_surface.py): domes round the speed holes and the positioner pin holes,
    an arched web between each two speed holes. The two webs on the pin holes'
    line fork round them; the others run straight from hub to wall. Outwards an
    arch passes between the rows of alignment holes, some of which open right at
    a web: below the top row, or (printed upside down, when the bottom plate is
    the roof and this whole space is mirrored) short of the middle one."""
    sag = -0.2 if Roof_Is_Bottom else 1.1
    from roof_surface import arch, ceiling, curve, line, space_below
    ri, ro = Shaft_Diameter / 2 + Shell_Size + Core_Secondary_ID_Offset, Element_Diameter / 2 - Shell_Size
    half, pin, pin_r = np.pi / Speed_Hole_Quantity, Element_Positioner_Pin_Radius, Element_Positioner_Pin_Diameter / 2
    peak = Speed_Hole_Radius * np.cos(half)                     # midway between two speed holes
    depth = np.tan(np.radians(Roof_Vault)) * (Speed_Hole_Radius * np.sin(half) - Speed_Hole_Diameter / 2)
    openings = [(Speed_Hole_Radius * np.cos(a), Speed_Hole_Radius * np.sin(a), Speed_Hole_Diameter / 2)
                for a in 2 * half * (np.arange(Speed_Hole_Quantity) + 0.5)] + [_pin_opening(1), _pin_opening(-1)]
    webs = []
    for a in 2 * half * np.arange(Speed_Hole_Quantity):
        to = np.array([np.cos(a), np.sin(a)])
        web = [arch(line(peak * to, (ro + 0.5) * to), depth, Roof_Vault, sag)]
        if abs(to[0]) > 1e-6:
            web.append(arch(line(peak * to, (ri - 0.4) * to), depth, Roof_Vault, -0.3))
        else:
            wide, land = pin_r + 0.9 + Positioner_Pin_Slot / 2, np.radians(52)            # widest beside the pin hole; where it meets the hub
            fork = curve([(0, peak), (0, (peak + pin + 2.7) / 2 + 0.3), (0.42, pin + 2.6), (0.86 * wide, pin + 1.1), (wide, pin - 0.1),
                          ((ri - 0.4) * np.cos(land), (ri - 0.4) * np.sin(land))], (0, -1.6))
            fork[:, 0] = np.maximum(fork[:, 0], 0)
            web += [arch(fork * [side, np.sign(to[1])], depth, Roof_Vault, -0.3) for side in (1, -1)]
        webs.append(web)
    crown = Element_Height - (Bottom_Countersink_Depth if Roof_Is_Bottom else Top_Countersink_Depth) - Shell_Size
    if Roof_Style == "steepen":
        from roof_surface import rounded_floor, steepen
        floor = rounded_floor(ri, ro, floor_line, None, Floor_Fillet, roof_openings()[:Speed_Hole_Quantity],
                              roof_openings()[Speed_Hole_Quantity:]) if floor_line else None
        space = space_below(steepen(roof_openings()[:Speed_Hole_Quantity], Roof_Vault, piers=roof_openings()[Speed_Hole_Quantity:],
                                    wall_holes=(Element_Diameter / 2 - Alignment_Hole_Depth + Alignment_Hole_Diameter / 2,
                                                crown - (Element_Height - min(Alignment_Hole) if Roof_Is_Bottom else max(Alignment_Hole)),
                                                Alignment_Hole_Diameter / 2)), ri, ro, crown, Roof_Fillet, floor=floor)
    else:
        space = space_below(ceiling(openings, webs, Roof_Vault), ri, ro, crown, Roof_Fillet)
    if Roof_Is_Bottom:
        space = trimesh.Trimesh(space.vertices * [1, 1, -1] + [0, 0, Element_Height], space.faces[:, ::-1], process=False)
    return space


def AlignmentHoles():
    """v2/bennett.scad:397-416 - a full 3-row x 28-column grid of physical
    alignment/screw holes (no Blickensderfer/Postal equivalent at all),
    each a straight bore + a hull()-chamfer at the outer face + a small
    sphere at the inner end. theta uses the SAME (0.5+col)*Latitude_Int
    formula place_on_cylinder uses (verified algebraically - see this
    module's docstring), over every physical column regardless of which
    character (if any) is assigned there."""
    parts = []
    n_rows = len(DHIATENSOR)
    n_cols = len(PLACEMENT_MAP)
    scale_y = (Alignment_Hole_Diameter + 2 * Alignment_Hole_Chamfer) / Alignment_Hole_Diameter
    for row in range(n_rows):
        for n in range(n_cols):
            theta_deg = (0.5 + n) * LATITUDE_INT
            ca, sa = np.cos(np.radians(theta_deg)), np.sin(np.radians(theta_deg))

            hole = sp.cylinder_z(Alignment_Hole_Diameter, Alignment_Hole_Depth - Alignment_Hole_Diameter / 2,
                                  sections=Alignment_Hole_Fn)
            disk_a = sp.cylinder_z(Alignment_Hole_Diameter, z, sections=Alignment_Hole_Fn,
                                    base_z=Alignment_Hole_Chamfer)
            disk_b = sp.cylinder_z(Alignment_Hole_Diameter, 1.0, sections=Alignment_Hole_Fn, base_z=-1.0)
            disk_b.vertices[:, 1] *= scale_y
            chamfer_hull = trimesh.util.concatenate([disk_a, disk_b]).convex_hull
            group = sp.union_all([hole, chamfer_hull])
            group = sp.scad_transform(
                group,
                ("translate", [Element_Diameter / 2 * ca, Element_Diameter / 2 * sa, Alignment_Hole[row]]),
                ("rotate", [0, -90, theta_deg]),
            )
            parts.append(group)

            ball_r = Element_Diameter / 2 - Alignment_Hole_Depth + Alignment_Hole_Diameter / 2
            ball = trimesh.creation.icosphere(subdivisions=2, radius=Alignment_Hole_Diameter / 2)
            ball = sp.translate(ball, [ball_r * ca, ball_r * sa, Alignment_Hole[row]])
            parts.append(ball)
    return sp.union_all(parts)


def AlignmentHoleEdges():
    """Rounds the alignment holes' inner edges, with the rounded hollow only: where they open into it, and where one of
    the row inside the roof runs into a speed hole. Less towards an end face, where only a thin lip is left."""
    if Roof_Vault <= 0 or Roof_Style != "steepen" or Floor_Fillet <= 0:
        return None
    from roof_surface import HOLE_MOUTH, mouth
    if HOLE_MOUTH <= 0:
        return None
    ro, r, end = Element_Diameter / 2 - Shell_Size, Alignment_Hole_Diameter / 2, Element_Diameter / 2 - Alignment_Hole_Depth
    in_roof = Alignment_Hole.index(min(Alignment_Hole) if Roof_Is_Bottom else max(Alignment_Hole))
    parts = []
    for row, height in enumerate(Alignment_Hole):
        def reach(t):
            up = np.sin(t)                                      # room to the end face in this direction, along the radius
            room = np.where(up > 0, Element_Height - height, height) / np.maximum(np.abs(up), 1e-3) - r
            return np.minimum(HOLE_MOUTH, 0.4 * room)
        for n in range(len(PLACEMENT_MAP)):
            theta = np.radians((0.5 + n) * LATITUDE_INT)
            if row != in_roof:
                start = lambda x, y: np.sqrt(ro ** 2 - x ** 2)
            else:
                start = None
                for hx, hy, hr in roof_openings()[:Speed_Hole_Quantity]:
                    along, across = hx * np.cos(theta) + hy * np.sin(theta), -hx * np.sin(theta) + hy * np.cos(theta)
                    if along > 0 and abs(across) + r + HOLE_MOUTH < hr and along + np.sqrt(hr ** 2 - across ** 2) > end:
                        start = lambda x, y, a=along, c=across, q=hr: a + np.sqrt(q ** 2 - (x - c) ** 2)
                if start is None:
                    continue
            cut = mouth(r, start, reach)                        # local x = tangential, y = up, z = outward
            if row == in_roof:                                  # its round end narrows right at the opening: bore straight through
                bore = sp.cylinder_z(2 * r, r + 0.05, sections=64, base_z=end)
                cut = cut.union(bore, engine="manifold")
            v, c, s = cut.vertices, np.cos(theta), np.sin(theta)
            cut = trimesh.Trimesh(np.column_stack([v[:, 2] * c - v[:, 0] * s, v[:, 2] * s + v[:, 0] * c, v[:, 1] + height]),
                                  cut.faces, process=False)
            parts.append(cut)
    return sp.union_all(parts)


def LabelText(flatness_tolerance_mm=0.005):
    """v2/bennett.scad:418-432 - three independent flat engraved-text
    groups cut into the bottom face near the shaft (SUBTRACTED in
    Assemble(), not additive like every other machine's decorative text -
    Bennett has no ring-wrapped/chamfer-mounted text at all). v2 nests
    Shuttle_Label1b/Shuttle_Label1a into one translate([Shaft_Diameter/2+
    1.5+.25,...])rotate([180,0,90]) group with Label1a further offset by
    translate([0,2.25,0]) in local space BEFORE that shared rotate/
    translate - since rotate([180,0,90]) maps local (x,y,z) to world
    (y,x,-z), that nested local-y offset lands entirely in world X (i.e.
    it's a second radial offset stacked on top of the group's own, not a
    height/stacking offset) - so v2's Label1a and Label1b were always two
    numerically-independent radial distances (3.45mm and 5.70mm at
    stock Shaft_Diameter=3.4), just expressed as one offset nested inside
    another instead of two flat numbers. Exposed here as three flat,
    independently configurable radial distances (Shuttle_Label1a_Radial/
    Shuttle_Label1b_Radial/Shuttle_Label2_Radial, config `label.
    label1a_radial_mm`/`label1b_radial_mm`/`label2_radial_mm`) - each
    text is transformed on its own rather than sharing a group translate,
    which reproduces v2's geometry bit-for-bit at the config defaults
    (label1a_radial_mm=5.70 = old Shaft_Diameter/2+1.5+.25+2.25,
    label1b_radial_mm=3.45 = old Shaft_Diameter/2+1.5+.25, label2_radial_mm
    =-3.95 = old -(Shaft_Diameter/2+1.75+.5)) while letting each move
    independently of Shaft_Diameter and of each other. The 2mm extrude
    depth is a literal in v2 (never a customizer slider), kept as a code
    literal here too. Uses cylinder_machine.build_text_string() (shared
    with Hammond's Label() - see that function's docstring for the full
    derivation, originally written here before being promoted to the
    shared module). Since 2026-12-21 each radial distance is to the MIDDLE of
    that line's capitals, not its baseline."""
    z_offset = Bottom_Countersink_Depth + Shuttle_Label_Depth
    capital = glyph_poc.build_flat_text("H", flatness_tolerance_mm, 1.0, font_size_mm=Shuttle_Label_Size, font_path=LABEL_FONT_PATH).bounds
    lines = []
    for text, radial in ((Shuttle_Label1a, Shuttle_Label1a_Radial), (Shuttle_Label1b, Shuttle_Label1b_Radial), (Shuttle_Label2, Shuttle_Label2_Radial)):
        if not text.strip():
            continue
        line = cylinder_machine.build_text_string(text, Shuttle_Label_Size, LABEL_FONT_PATH, 2.0, flatness_tolerance_mm,
                                                  surface_z=Shuttle_Label_Depth, draft_deg=Logo_Draft)
        # centred on what is seen: the line's own ends, and the middle of its capitals (v2 used the baseline and the
        # advance widths, which left the lines uneven round the shaft)
        line = sp.translate(line, [-(line.bounds[0][0] + line.bounds[1][0]) / 2.0, -(capital[0][1] + capital[1][1]) / 2.0, 0])
        lines.append(sp.scad_transform(line, ("translate", [radial, 0, z_offset]), ("rotate", [180, 0, 90])))
    return sp.union_all(lines) if lines else None


def SpeedHoles():
    parts = []
    for n in range(Speed_Hole_Quantity):
        # v2/bennett.scad:437 - theta=360/Qty*n+360/(Qty*2) - a half-step
        # phase offset (22.5deg at the real Qty=8), unlike cylinder_
        # machine.SpeedHoles' un-offset 360/Qty*n.
        theta_deg = 360.0 / Speed_Hole_Quantity * n + 360.0 / (Speed_Hole_Quantity * 2)
        h = sp.cylinder_z(Speed_Hole_Diameter, Element_Height + 2 * z, sections=Surface_Fn, base_z=-z)
        h = sp.translate(h, [Speed_Hole_Radius * np.cos(np.radians(theta_deg)),
                              Speed_Hole_Radius * np.sin(np.radians(theta_deg)), 0])
        parts.append(h)
    return sp.union_all(parts)


def MinkCleanup():
    top = sp.translate(sp.cylinder_z(Element_Diameter + 5, 5, sections=20), [0, 0, Element_Height])
    bottom = sp.cylinder_z(Element_Diameter + 5, 5, sections=20, base_z=-5)
    return sp.union_all([top, bottom])


def CenterShaft():
    return sp.cylinder_z(Shaft_Diameter, Element_Height + 2 * z, sections=Cyl_Fn, base_z=-z)


def TopCountersink():
    return sp.cylinder_z(Countersink_Diameter, Top_Countersink_Depth + z, sections=Surface_Fn,
                          base_z=Element_Height - Top_Countersink_Depth)


def BottomCountersink():
    return sp.cylinder_z(Countersink_Diameter, Bottom_Countersink_Depth + z, sections=Surface_Fn, base_z=-z)


def RoofTaper():
    """v2/bennett.scad:465-469 - only cut when Generate_Support is on
    (gates the resin-support roof-contact taper prep, independent of
    whether THIS particular build actually calls ResinPrint())."""
    if not Generate_Support:
        return None
    return sp.frustum_z(0.0, Countersink_Diameter, 1 + z, sections=Surface_Fn,
                         base_z=Element_Height - Top_Countersink_Depth - 1)


def IndicatorHole():
    return sp.translate(
        sp.cylinder_z(Indicator_Diameter, 5, sections=Surface_Fn),
        [Element_Diameter / 2 - Shell_Size - Indicator_Diameter / 2, 0,
         Element_Height - Top_Countersink_Depth - Shell_Size - z - 1])


# ---------------------------------------------------------------- Element

def Additive(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, align_kwargs=None, cone_segments=None,
             platen_fn=None, minkowski_enabled=None,
             draft_angle_deg=None):
    # placement_protrusion omitted - defaults to Char_Protrusion, same as
    # Blickensderfer/Postal (see configure()'s comment on why v2's
    # Letter_Placement_Protrusion=0 does NOT translate to 0 here).
    text_ring, char_parts = cylinder_machine.TextRing(
        flatness_tolerance_mm=flatness_tolerance_mm, pre_minkowski_char_height_mm=pre_minkowski_char_height_mm, align_kwargs=align_kwargs,
        cone_segments=cone_segments, platen_fn=platen_fn, minkowski_enabled=minkowski_enabled, draft_angle_deg=draft_angle_deg)
    return sp.union_all([text_ring, Cylinder()]), char_parts


def TopCoreChamfer():
    """Bennett-specific top core chamfer - see configure()'s
    Core_Chamfer_Top_Size/Core_Chamfer_Top_Anchor_Z derivation for why this
    is built directly instead of through cylinder_machine.CoreChamfer()'s
    chamfer_top branch. The shape's narrow end (matching the plain
    Shaft_Diameter+Core_Secondary_ID_Offset/2, CoreChamferShape's fixed d2)
    stays at the normal unmodified chamfer position; the wide end (sized by
    Core_Chamfer_Top_Size) is placed at Core_Chamfer_Top_Anchor_Z, meeting
    RoofTaper()'s cone exactly where the two would naturally cross (or,
    with no resin support, collapsing to the same plain chamfer
    cylinder_machine.CoreChamfer(chamfer_top=True) would have built)."""
    shape = cylinder_machine.CoreChamferShape(Core_Secondary_ID_Offset / 2, size=Core_Chamfer_Top_Size)     # ends inside the widened bore
    return sp.scad_transform(shape,
                              ("translate", [0, 0, Core_Chamfer_Top_Anchor_Z]),
                              ("rotate", [180, 0, 0]))


def _bore_grooves():
    """The friction grooves, only in the tight bore: they end in the widened
    stretch at each end instead of running on out and notching the chamfers."""
    low, high = Core_Bottom_Z, Core_Taper_Top_Z
    inside = sp.cylinder_z(Shaft_Diameter + 4 * Core_Groove_D, high - low, sections=64, base_z=low)
    return cylinder_machine.CoreGrooves(0).intersection(inside, engine="manifold")


def BottomOpening():
    """The top opening mirrored: chamfer and widened stretch at the bottom face."""
    end, bore, wide = Bottom_Countersink_Depth, Shaft_Diameter / 2, Shaft_Diameter / 2 + Core_Secondary_ID_Offset
    stretch = sp.revolve_polygon([(0, end - z), (wide, end - z), (wide, Core_Bottom_Z), (bore, Core_Bottom_Z + Core_Secondary_ID_Offset),
                                  (0, Core_Bottom_Z + Core_Secondary_ID_Offset)], sections=Surface_Fn)
    return sp.union_all([stretch, sp.translate(cylinder_machine.CoreChamferShape(Core_Secondary_ID_Offset / 2), [0, 0, end - z])])


def _subtractive_parts(render_core_groove):
    parts = [
        PositionerPins(),
        HollowBody(),
        AlignmentHoles(),
        SpeedHoles(),
        MinkCleanup(),
        CenterShaft(),
        TopCountersink(),
        BottomCountersink(),
        IndicatorHole(),
        cylinder_machine.SecondaryCore(0),
        BottomOpening(),
        TopCoreChamfer(),
        cylinder_machine.CoreEllipses(),
    ]
    parts += [part for part in (LabelText(), RoofTaper(), AlignmentHoleEdges()) if part is not None]
    if render_core_groove:
        parts.append(_bore_grooves())
    return parts


def Subtractive(render_core_groove=None):
    render_core_groove = DEFAULT_RENDER_CORE_GROOVE if render_core_groove is None else render_core_groove
    return sp.union_all(_subtractive_parts(render_core_groove))


def FullElement(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, render_core_groove=None, align_kwargs=None,
                 cone_segments=None, platen_fn=None, minkowski_enabled=None,
                 draft_angle_deg=None):
    _require_configured()
    render_core_groove = DEFAULT_RENDER_CORE_GROOVE if render_core_groove is None else render_core_groove
    additive, char_parts = Additive(flatness_tolerance_mm, pre_minkowski_char_height_mm, align_kwargs=align_kwargs,
                                     cone_segments=cone_segments,
                                     platen_fn=platen_fn, minkowski_enabled=minkowski_enabled,
                                     draft_angle_deg=draft_angle_deg)
    build_log.mesh_report(additive, "Additive")
    subtractive = Subtractive(render_core_groove)
    build_log.mesh_report(subtractive, "Subtractive (unioned)")
    full = additive.difference(subtractive, engine="manifold")
    full, _, _, _ = sp.check_and_repair(full, label="FullElement")
    return full, char_parts


# ---------------------------------------------------------------- Calibration

def CalibrationAdditive(test_char=None, vary_baseline=None, vary_cutout=None, start=None, interval=None,
                         reference_baseline_row=None, reference_cutout_row=None,
                         flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, align_kwargs=None,
                         cone_segments=None, platen_fn=None,
                         minkowski_enabled=None, draft_angle_deg=None):
    # placement_protrusion omitted - see Additive()'s matching comment.
    text_ring, mapping_lines = cylinder_machine.CalibrationTextRing(
        test_char, vary_baseline, vary_cutout, start, interval,
        reference_baseline_row, reference_cutout_row, flatness_tolerance_mm, pre_minkowski_char_height_mm,
        align_kwargs=align_kwargs, cone_segments=cone_segments,
        platen_fn=platen_fn,
        minkowski_enabled=minkowski_enabled, draft_angle_deg=draft_angle_deg)
    return sp.union_all([text_ring, Cylinder()]), mapping_lines


def CalibrationElement(test_char=None, vary_baseline=None, vary_cutout=None, start=None, interval=None,
                        reference_baseline_row=None, reference_cutout_row=None,
                        flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, render_core_groove=None,
                        align_kwargs=None, cone_segments=None, platen_fn=None, minkowski_enabled=None, draft_angle_deg=None):
    _require_configured()
    render_core_groove = DEFAULT_RENDER_CORE_GROOVE if render_core_groove is None else render_core_groove
    additive, mapping_lines = CalibrationAdditive(
        test_char, vary_baseline, vary_cutout, start, interval,
        reference_baseline_row, reference_cutout_row, flatness_tolerance_mm, pre_minkowski_char_height_mm,
        align_kwargs=align_kwargs, cone_segments=cone_segments,
        platen_fn=platen_fn,
        minkowski_enabled=minkowski_enabled, draft_angle_deg=draft_angle_deg)
    build_log.mesh_report(additive, "CalibrationAdditive")
    subtractive = Subtractive(render_core_groove)
    build_log.mesh_report(subtractive, "Subtractive (unioned)")
    full = additive.difference(subtractive, engine="manifold")
    full, _, _, _ = sp.check_and_repair(full, label="CalibrationElement")
    return full, mapping_lines


# ------------------------------------------------------------- Resin support

def ResinSupport():
    """v2/bennett.scad:477-514 - entirely bespoke: its own ring (with a
    snap-groove cut) + flat raft flange (both rotate_extrude()s, not the
    shared CutGroove), then 8 ResinRod() calls at the countersink radius
    (straight, full support height), 8 more at Countersink_Diameter/3
    (alternating with the first ring, tall enough to reach RoofTaper()'s
    sloped underside at that radius), and 4 more near the shaft (same
    roof-contact formula at a smaller radius) - no speed-hole/drive-pin/
    bottom-sloped-space support concepts at all. Reuses cylinder_machine.
    _resin_rod() for the rod primitive itself (Resin_Rod_Raft=True, so
    each rod ALSO grows its own small raft - see configure()'s comment)."""
    _require_configured()
    # Inset by one epsilon so the ring's outer surface is NOT exactly
    # cocylindrical with the element's own wall. v2 writes both at
    # Element_Diameter, which makes the union's two operands share a
    # surface exactly - a degenerate boolean input, and coincident
    # surfaces are what a viewer renders as z-fighting. Physically this
    # keeps the snap-off ring a hair inside the element instead of a hair
    # proud, which is the safe direction for a support that has to break
    # away cleanly.
    ring_outer = sp.translate(sp.cylinder_z(Element_Diameter - 2 * z, Resin_Support_Height - 0.5,
                                             sections=Surface_Fn),
                               [0, 0, 0.5])
    ring_inner_d = 2 * (Element_Diameter / 2 - Resin_Support_Cut_Groove_Diameter / 2
                         - Resin_Support_Cut_Groove_Thickness)
    ring_inner = sp.cylinder_z(ring_inner_d, Resin_Support_Height + 2 * z, sections=Surface_Fn, base_z=-z)
    groove_r = Resin_Support_Cut_Groove_Diameter / 2
    # Tube cross-section resolution: resin.resin_fn, the knob that already
    # sets every other resin-support facet count on this machine (rods,
    # raft). Was hardcoded at 64, which spent 15360 faces describing a
    # 0.75mm groove - see CLAUDE.md on not inventing a special-cased facet
    # count when the machine already has the right knob.
    theta_c = np.linspace(0, 2 * np.pi, Resin_Fn, endpoint=False)
    groove_profile = np.column_stack([
        Element_Diameter / 2 - z + groove_r * np.cos(theta_c),
        Resin_Support_Height - Resin_Support_Cut_Groove_Diameter / 2 + groove_r * np.sin(theta_c),
    ])
    groove = sp.revolve_polygon(groove_profile, sections=Surface_Fn)
    ring = ring_outer.difference(ring_inner, engine="manifold").difference(groove, engine="manifold")

    raft_profile = [
        (Element_Diameter / 2, 0),
        (Element_Diameter / 2 - Resin_Support_Thickness, 0),
        (Element_Diameter / 2 - Resin_Support_Thickness, Resin_Support_Thickness),
        (Element_Diameter / 2 + Resin_Support_Thickness, Resin_Support_Thickness),
    ]
    raft = sp.revolve_polygon(raft_profile, sections=Resin_Fn)

    parts = [ring, raft]
    for n in range(8):
        theta_deg = 360.0 / 8 * n
        ca, sa = np.cos(np.radians(theta_deg)), np.sin(np.radians(theta_deg))
        r1 = (Countersink_Diameter + Resin_Support_Wire_Thickness) / 2.0
        parts.append(sp.translate(cylinder_machine._resin_rod(Resin_Support_Height), [r1 * ca, r1 * sa, 0]))
        r2 = Countersink_Diameter / 3.0
        h2 = (Resin_Support_Height + Pyramidzoffset + Top_Countersink_Depth
              - (2.0 / Countersink_Diameter) * (Countersink_Diameter / 3.0))
        parts.append(sp.translate(cylinder_machine._resin_rod(h2), [r2 * ca, r2 * sa, 0]))
    for n in range(4):
        theta_deg = 90.0 * n
        ca, sa = np.cos(np.radians(theta_deg)), np.sin(np.radians(theta_deg))
        r3 = Shaft_Diameter / 2.0 + 1.0
        h3 = (Resin_Support_Height + Pyramidzoffset + Top_Countersink_Depth
              - (2.0 / Countersink_Diameter) * (Shaft_Diameter / 2.0 + 1.0))
        parts.append(sp.translate(cylinder_machine._resin_rod(h3), [r3 * ca, r3 * sa, 0]))

    whole = sp.union_all(parts)
    return sp.translate(whole, [0, 0, -Resin_Support_Height + z])


def ResinPrint(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, render_core_groove=None, align_kwargs=None,
               cone_segments=None, platen_fn=None, minkowski_enabled=None,
               draft_angle_deg=None):
    """v2/bennett.scad:544-551 - same upside-down flip Mignon's ResinPrint
    uses (translate([0,0,Element_Height]) rotate([0,180,0]) before adding
    supports) - the bottom face (where LabelText()/ResinSupport() live)
    ends up facing the build plate."""
    full, char_parts = FullElement(flatness_tolerance_mm, pre_minkowski_char_height_mm, render_core_groove, align_kwargs,
                                    cone_segments=cone_segments,
                                    platen_fn=platen_fn, minkowski_enabled=minkowski_enabled,
                                    draft_angle_deg=draft_angle_deg)
    flipped = sp.scad_transform(full, ("translate", [0, 0, Element_Height]), ("rotate", [0, 180, 0]))
    support = ResinSupport()
    build_log.mesh_report(support, "ResinSupport")
    combined = sp.union_all([flipped, support])
    combined, _, _, _ = sp.check_and_repair(combined, label="ResinPrint")
    return combined, char_parts
