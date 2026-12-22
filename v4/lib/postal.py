"""
v4 full-fidelity Postal body - ports v2/postal.scad's Additive()/
Subtractive()/FullElement() structure directly, using the SAME origin/
orientation convention as blickensderfer.py (Z=0 at the bottom face of the
main disk, Z+ up through the clip end).

All real-machine numbers live in config/postal.yaml, not here - call
configure(path) once before using anything else in this module (see
generate.py).

Everything structurally shared with Blickensderfer (Cylinder/Subtractive/
FullElement/ResinPrint/the Gauge family/...) lives in cylinder_machine.py -
see that module's docstring for the dynamic-dispatch mechanism. Only the
"drive pin trio" (HollowSpace/DrivePin/ResinSupport) lives here - Postal's
versions are simpler than Blickensderfer's: no drive-pin countersink at
all (HollowSpace is a plain revolve, DrivePin a plain centered box, no
sink cylinder unioned on)."""

import trimesh
import yaml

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
from cylinder_machine import FullElement, ResinPrint, GaugeTestSet, CalibrationElement, Subtractive  # re-exported for callers

_configured = False


def configure(config_path):
    """Loads config_path (YAML) and sets this module's globals - see
    blickensderfer.configure()'s docstring for the general scheme. Postal
    has no drive-pin countersink, so its element: section has no
    drive_pin_countersink_depth/drive_pin_support_radial_offset/
    drive_pin_support_height/drive_pin_style keys - and Drive_Pin_Width
    reuses Core_ID_Offset directly as its tolerance addition (v2/
    postal.scad:215-217: `Drive_Pin_Width=Drive_Pin_Widthmm+
    Core_ID_Offset`), unlike Blickensderfer's dedicated
    Drive_Pin_Width_Offset key."""
    global _configured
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

    logo = cfg["logo"]
    g["LOGO_FONT_PATH"] = logo["font_path"]
    g["Logo_Text"] = logo["text"]
    g["Logo_Text_Size"] = logo["text_size_mm"]
    g["Logo_Text_Spacing"] = logo["text_spacing"]
    g["Logo_Position_Offset"] = logo["position_offset_deg"]
    g["Logo_Text_Offset"] = logo["text_offset_deg"]
    # inset from the outer radius - see lib/blickensderfer.py's Logo_Outer_Inset
    g["Logo_Outer_Inset"] = logo["outer_inset_mm"]

    from roof_surface import with_preset
    e = with_preset("postal", cfg["element"])
    g["z"] = 0.01
    g["Element_Diameter"] = e["element_diameter"]
    g["Platen_Diameter"] = e["platen_diameter"]
    g["Min_Final_Character_Diameter"] = e["min_final_character_diameter"]
    g["Char_Protrusion"] = (e["min_final_character_diameter"] - e["element_diameter"]) / 2.0
    g["Element_Height"] = e["element_height"]
    g["Wall_Min_Thickness"] = e["wall_min_thickness"]
    g["Wall_Chamfer"] = e["wall_chamfer"]
    g["Roof_Offset"] = e["roof_offset"]
    g["Roof_Vault"] = float(e.get("roof_vault_deg", 0.0))      # 0 = the plain shallow roof
    g["Roof_Fillet"] = float(e.get("roof_fillet_mm", 0.8))
    g["Roof_Style"] = str(e.get("roof_style", "arched"))   # steepen = the tested roof (roof_surface.PRESETS); see the yaml for the others
    g["Speed_Hole_ID"] = e["speed_hole_id"]
    g["Speed_Hole_Qty"] = e["speed_hole_qty"]
    g["Speed_Hole_Radial"] = e["speed_hole_radial"]
    g["Core_ID_In"] = e["core_id_in"]
    g["Core_ID_Mm"] = e["core_id_in"] * 25.4
    g["Core_Groove_Qty"] = e["core_groove_qty"]
    g["Core_Groove_D"] = e["core_groove_d"]
    g["Core_Chamfer"] = e["core_chamfer"]
    g["Core_Bottom_Offset"] = e["core_bottom_offset"]
    g["Core_Contact_Length"] = e["core_contact_length"]
    g["Core_Web_Width"] = e["core_web_width"]
    g["Core_Web_Qty"] = e["core_web_qty"]
    g["Core_Web_Length"] = e["core_web_length"]
    g["Core_Web_Reach"] = float(e.get("core_web_reach_mm", 5.0))   # how far out from the axis the centre slots cut
    g["Floor_Fillet"] = float(e.get("floor_fillet_mm", 0.0))       # steepen roof only: round the hollow's floor into hub and wall
    g["Pin_Support_Fillet"] = float(e.get("pin_support_fillet_mm", 0.0))   # and the drive pin support's base into that floor
    g["Core_Web_Peak"] = bool(e.get("core_web_peak", False))       # pointed slot top (45 deg) instead of a level round one
    g["Core_Secondary_ID_Offset"] = e["core_groove_d"] / 2 + g["z"]
    g["Clip_Height"] = e["clip_height"]
    g["Clip_Wire_OD"] = e["clip_wire_od"]
    g["Clip_Opening"] = e["clip_opening"]
    g["Clip_Bite"] = e["clip_bite"]
    g["Drive_Pin_Widthmm"] = e["drive_pin_widthmm"]
    g["Drive_Pin_Length"] = e["drive_pin_length"]
    g["Drive_Pin_Radial"] = e["drive_pin_radial"]
    g["Core_ID_Offset"] = e["core_id_offset"]

    g["Shaft_Diameter"] = g["Core_ID_Mm"] + g["Core_ID_Offset"]
    # Postal reuses Core_ID_Offset directly - no dedicated width-offset key
    g["Drive_Pin_Width"] = g["Drive_Pin_Widthmm"] + g["Core_ID_Offset"]
    g["Clip_OD"] = g["Shaft_Diameter"] + 2 * g["Wall_Min_Thickness"]
    g["Logo_Radius"] = g["Element_Diameter"] / 2 - g["Logo_Outer_Inset"]

    g["Core_Top_Z"] = g["Element_Height"] + g["Clip_Height"]
    g["Core_Bottom_Z"] = g["Core_Bottom_Offset"]
    g["Core_Taper_Top_Z"] = g["Element_Height"]

    q = cfg["quality"]
    g["Surface_Fn"] = q["surface_fn"]
    g["Cyl_Fn"] = q["cyl_fn"]
    # Minimum wall-band height (0 = auto, one band per angular facet
    # width). See quality.min_band_height_mm and scad_primitives.
    # square_z_segments; 0/None both mean "no clamp".
    g["Min_Band_Height_Mm"] = q.get("min_band_height_mm", 0.0)
    g["Groove_Fn"] = q["groove_fn"]
    # v2/postal.scad's own Cylinder()/ClipCylinder() use DIFFERENT Fn
    # values (Cyl_Fn=360 / Surface_Fn=120 respectively) - unlike
    # Blickensderfer, where both already use the same value. v4's shared
    # cylinder_machine.Cylinder()/ClipCylinder() use a single Body_Fn knob
    # for both (an existing simplification, not new to this port) - set
    # to Postal's Cyl_Fn value here, which makes Cylinder() exact and
    # ClipCylinder() slightly over-faceted (harmless - more circle
    # segments than the real file uses there, not fewer).
    g["Body_Fn"] = q.get("body_fn", q["cyl_fn"])

    # Wheel cosmetics (decorative outer-wall treatment) - see
    # cylinder_machine's own "Wheel cosmetics" section. .get() throughout
    # so a config with no cosmetics: section still loads and behaves
    # exactly as it did before these existed ("round", i.e. no change).
    cos = cfg.get("cosmetics", {})
    g["Wheel_Style"] = cos.get("wheel_style", cylinder_machine.WHEEL_STYLE_ROUND)
    g["Notch_Diameter"] = cos.get("notch_diameter", 0.7)
    g["Notch_Fn"] = q["notch_fn"]
    g["Notch_Extension"] = cos.get("notch_extension", 1.0)
    g["Band_Depth"] = cos.get("band_depth", 0.15)
    g["Band_Z_Offsets"] = cos.get("band_z_offsets", [])
    g["Band_Heights"] = cos.get("band_heights", [])
    g["Platen_Fn"] = q.get("platen_fn", GLYPH_DEFAULT_PLATEN_FN)

    layout = cfg["layout"]
    g["BASELINE_ROW"] = layout["baseline_row"]
    g["CUTOUT_ROW"] = layout["cutout_row"]
    g["LATITUDE_INT"] = 360.0 / layout["latitude_columns"]
    g["BASELINE_Z_OFFSET"] = g["Element_Height"]
    g["PLACEMENT_MAP"] = layout["placement_map"]
    g["DHIATENSOR"] = layout["rows"]

    g["PLATEN_RADIUS_MM"] = 1.0 / g["Platen_Diameter"]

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
    g["DEFAULT_RENDER_CORE_GROOVE"] = b["render_core_groove"]
    g["DEFAULT_RESIN_SUPPORT"] = b["resin_support"]
    g["DEFAULT_CONE_SEGMENTS"] = q.get("minkowski_fn", b.get("cone_segments", GLYPH_DEFAULT_CONE_SEGMENTS))
    g["DEFAULT_MINKOWSKI_ENABLED"] = b.get("minkowski_enabled", GLYPH_DEFAULT_MINKOWSKI_ENABLED)
    g["DEFAULT_DRAFT_ANGLE_DEG"] = b.get("draft_angle_deg", GLYPH_DEFAULT_DRAFT_ANGLE_DEG)

    r = cfg["resin"]
    g["Resin_Fn"] = r["resin_fn"]
    g["Resin_Rod_OD"] = r["rod_od"]
    g["Resin_Tip_OD"] = r["tip_od"]
    g["Resin_Tip_L"] = r["tip_l"]
    g["Resin_Inset"] = r["inset"]
    g["Resin_Min_Rod_Height"] = r["min_rod_height"]
    g["Resin_Raft_OD"] = r["raft_od"]
    g["Resin_Raft_Thickness"] = r["raft_thickness"]
    g["Resin_Groove_OD"] = r["groove_od"]
    g["Resin_Groove_Thickness"] = r["groove_thickness"]
    # resin.raft - see blickensderfer.configure()'s matching comment /
    # cylinder_machine.resin_raft_config's docstring. Defaults to false
    # (Blickensderfer's original behavior) here too now, not Postal's
    # original true - see config/postal.yaml's own comment on why.
    g["Resin_Rod_Raft"], g["Cut_Groove_Inner_X"] = cylinder_machine.resin_raft_config(
        g["Element_Diameter"], g["Wall_Min_Thickness"], r.get("raft", False))
    g["Bottom_Support_Fractions"] = r["bottom_support_fractions"]
    g["Bottom_Support_Inner_Angle_Offset"] = r["bottom_support_inner_angle_offset"]

    g["OUTPUT_DIR"] = cfg["output"]["directory"]
    g["OUTPUT_STL_NAME"] = cfg["output"]["stl_name"]

    gauge = cfg.get("gauge", {})
    g["Gauge_Offset_Start"] = gauge.get("offset_start", 0.0)
    g["Gauge_Offset_Int"] = gauge.get("offset_int", 0.025)
    g["Gauge_Label_Size"] = gauge.get("gauge_label_size_mm", 3.0)
    g["Gauge_Supports"] = gauge.get("gauge_supports", True)   # False = no rods/raft (slicer supports)
    # engraved numbers: "tapered" = V-cut, exact at the surface, walls closing in at label_draft_deg; "straight" = vertical
    g["Gauge_Label_Panel"] = bool(gauge.get("label_panel", False))   # flat slot under the numbers
    g["Gauge_Label_Depth"] = float(gauge.get("gauge_label_depth_mm", 0.25))  # engraving depth into the slot
    g["Gauge_Label_Roof_Numbers"] = bool(gauge.get("label_roof_numbers", False))  # peaked tops inside the digits
    g["Gauge_Label_Draft"] = (float(gauge.get("label_draft_deg", 15.0))
                              if str(gauge.get("label_engraving", "straight")).lower() == "tapered" else 0.0)

    # Calibration - see blickensderfer.configure()'s matching comment /
    # cylinder_machine.CalibrationTextRing's docstring.
    calibration = cfg.get("calibration", {})
    g["Calibration_Test_Char"] = calibration.get("test_char", "X")
    g["Calibration_Vary_Baseline"] = calibration.get("vary_baseline", False)
    g["Calibration_Vary_Cutout"] = calibration.get("vary_cutout", True)
    g["Calibration_Start"] = calibration.get("start", -0.7)
    g["Calibration_Interval"] = calibration.get("interval", 0.05)

    g["Bottom_Slope"] = g["Core_Bottom_Offset"] / (
        (g["Shaft_Diameter"] / 2 + g["Wall_Min_Thickness"] + g["Wall_Chamfer"])
        - (g["Element_Diameter"] / 2 - g["Wall_Min_Thickness"] - g["Wall_Chamfer"]))
    g["Bottom_Z_Offset"] = (-g["Bottom_Slope"] * (g["Shaft_Diameter"] / 2 + g["Wall_Min_Thickness"] + g["Wall_Chamfer"])
                            + g["Core_Bottom_Offset"])

    # BottomSlopedSpace()'s floor-Z literal - Postal uses -z (v2/
    # postal.scad ~362-367: "to help with z fighting"), vs
    # Blickensderfer's 0 - see blickensderfer.configure()'s matching note.
    g["Bottom_Sloped_Space_Floor_Z"] = -g["z"]

    _configured = True
    g["Logo_Draft"] = glyph_poc.logo_draft(cfg)      # logo/label V-cut angle, 0 = straight walls
    cylinder_machine._receive_config(g, "postal")


def _require_configured():
    if not _configured:
        raise RuntimeError("call postal.configure(config_path) before using this module")


def HollowSpace():
    """No countersink at all - unlike Blickensderfer's HollowSpace(),
    which subtracts a drive-pin-countersink cylinder from the same
    profile (v2/postal.scad:355-360 is a plain rotate_extrude, no
    difference())."""
    return cylinder_machine.HollowRevolve()


def DrivePin():
    """A single centered box, no countersink cylinder unioned on (v2/
    postal.scad:378-383: linear_extrude(5) of a centered
    [Drive_Pin_Width, Drive_Pin_Length] square, extruded from z=0 to 5 -
    unlike Blickensderfer's countersink-sized version). v2's DrivePin(Offset)
    takes an unused Offset parameter (Subtractive() always calls it with
    none) - dropped here since nothing ever passes one."""
    pin = trimesh.creation.box(extents=[Drive_Pin_Width, Drive_Pin_Length, 5])
    pin = sp.scad_transform(
        pin,
        ("translate", [Drive_Pin_Radial, 0, 2.5]),
        ("rotate", [0, 0, 90]),
    )
    return pin


def ResinSupport():
    """Postal's drive-pin-support geometry is the plain pin's own half-
    extents (Drive_Pin_Length/2, Drive_Pin_Width/2), unlike
    Blickensderfer's countersink-sized version - v2/postal.scad:433-440."""
    _require_configured()
    parts = [
        cylinder_machine.CutGroove(),
        cylinder_machine.SpeedHoleSupports(),
        cylinder_machine.DrivePinSupport(Drive_Pin_Radial, Drive_Pin_Length / 2, Drive_Pin_Width / 2),
        cylinder_machine.BottomSupports(),
    ]
    return sp.union_all(parts)
