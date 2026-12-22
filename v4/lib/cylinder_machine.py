"""
Shared cylinder-machine-family code. Structurally, this module is a full
shared implementation for exactly Blickensderfer/Postal - functions here
are structurally identical between those two machines in v2 (same
lib/core_shaft.scad, lib/resin_rod.scad, lib/resin_support.scad,
lib/glyph_pipeline.scad includes), differing only in the config-derived
parameter VALUES each machine's own configure() sets. Machine-specific
functions (HollowSpace/DrivePin/ResinSupport - the "drive pin trio", the
one place v2's two machines genuinely diverge in code, not just values)
live one-per-machine in lib/blickensderfer.py / lib/postal.py instead, and
are called from here as ordinary bare names.

Other cylindrical machines (Mignon, Bennett, and presumably Helios) are
NOT full-module reuse cases - each diverges from the rest of this module
across most of its own body-construction pipeline, and only pulls in
specific pieces (place_on_cylinder/TextRing/CalibrationTextRing, the
resin-rod helpers, lib/core_shaft.scad's shared functions). Being
cylindrical in outward form does not predict how much of this module a
new machine can actually reuse - verify function-by-function against the
real v2 source before assuming otherwise (see CLAUDE.md "Porting a new
machine").

Dynamic dispatch: each machine's configure() calls _receive_config(g,
name) at the end, which copies every uppercase-leading global (the ~100
config values AND the HollowSpace/DrivePin/ResinSupport function objects
themselves) into THIS module's own globals() dict. A function object's
__globals__ is a live reference to its defining module's dict, not a
snapshot - so once Subtractive()/FullElement()/etc (defined here) are
called, their bare-name lookups of HollowSpace()/DrivePin()/ResinSupport()
resolve against whichever machine configured most recently. This directly
mirrors OpenSCAD's own "last include wins" dynamic module redefinition,
which is how v2's shared lib files achieve machine-specific behavior in
the first place. Safe here because generate.py/export_glyphs.py each
configure exactly one machine per process and exit (tune.py never imports
these modules at all - it only edits YAML and shells out to generate.py
as a subprocess) - _active_machine below is a cheap guard against a
future script that imports+configures both in one process, not a
guard against anything that happens today.
"""

import time

import numpy as np
import trimesh

from glyph_poc import build_glyph, build_flat_text, v_cut_flat, get_glyph_contours_and_advance, em_to_mm_scale, load_font_face, EmptyGlyph
import scad_primitives as sp
import resin_support
import char_overrides
import build_log

_active_machine = None


def _receive_config(source_globals, machine_name):
    global _active_machine
    if _active_machine not in (None, machine_name):
        raise RuntimeError(
            f"cylinder_machine already configured for {_active_machine!r}; "
            f"cannot reconfigure for {machine_name!r} in the same process")
    _active_machine = machine_name
    # Every real config/derived value + the HollowSpace/DrivePin/
    # ResinSupport trio is uppercase-leading, EXCEPT the epsilon constant
    # `z` (configure()'s g["z"] = 0.01) - the one lowercase exception,
    # called out explicitly rather than widening the filter and risking
    # picking up stray imports/private helpers from the machine module's
    # own globals() (np, trimesh, yaml, sp, cylinder_machine itself, ...).
    globals().update({k: v for k, v in source_globals.items() if k[:1].isupper() or k == "z"})


def resin_raft_config(element_diameter, wall_min_thickness, raft_enabled):
    """Thin pass-through to resin_support.raft_config() - see that
    function's docstring for the real derivation. Kept here (rather than
    updating blickensderfer.py/postal.py to call resin_support directly)
    so those two call sites don't need to change."""
    return resin_support.raft_config(element_diameter, wall_min_thickness, raft_enabled)


def _require_configured():
    if _active_machine is None:
        raise RuntimeError("call <machine>.configure(config_path) before using this module")


# -------------------------------------------------------- Wheel cosmetics
# Decorative treatments of the element's outer wall. Real features
# observed on original Blickensderfer wheels (per the user's own
# elements), not invented here, and not a port of anyone else's code.
#
#   "round"   - a plain circular body. The default, and what every
#               machine built before these existed, so an absent
#               cosmetics: section is byte-identical to a round one.
#   "notched" - the body is faceted, one facet per character column, with
#               a small cylindrical groove running the full height at
#               every facet corner.
#   "banded"  - the same faceting, plus a ring cut between each adjacent
#               pair of character rows, recessed to (just past) the
#               facet's minor diameter.
#
# Facet COUNT is deliberately not configurable: it is always the column
# count, because the whole point of the alignment is that a facet corner
# lands between two character columns rather than under one. Characters
# sit at (0.5 + col) * Latitude_Int (see place_on_cylinder's
# angle_half_step), and a trimesh cylinder puts its first vertex at angle
# 0, so an N-section cylinder's corners land at n * Latitude_Int -
# exactly halfway between columns, with no phase rotation needed
# (verified: corners at exact multiples of 360/28 with the rim on
# Element_Diameter/2). Letting the two counts diverge would silently
# break that, the same way CLAUDE.md warns about layout.latitude_columns
# drifting out of sync with placement_map.

WHEEL_STYLE_ROUND = "round"
WHEEL_STYLE_NOTCHED = "notched"
WHEEL_STYLE_BANDED = "banded"
WHEEL_STYLES = (WHEEL_STYLE_ROUND, WHEEL_STYLE_NOTCHED, WHEEL_STYLE_BANDED)


def _wheel_style():
    """The active style, defaulting to "round" for any machine whose
    config has no cosmetics: section at all (Mignon/Bennett/Helios/
    Hammond all reach Cylinder() through this module too)."""
    style = globals().get("Wheel_Style", WHEEL_STYLE_ROUND)
    if style not in WHEEL_STYLES:
        raise ValueError(
            f"cosmetics.wheel_style must be one of {WHEEL_STYLES}, got {style!r}")
    return style


def _facet_count():
    """One facet per character column - see the section comment above for
    why this is derived rather than configurable."""
    return int(round(360.0 / LATITUDE_INT))


def _facet_minor_diameter():
    """The faceted body's inscribed-circle diameter. Facet CORNERS sit on
    Element_Diameter (the circumscribed circle), so the flats fall inside
    it by cos(180/N) - that difference is the whole visible depth of the
    faceting."""
    return Element_Diameter * np.cos(np.radians(180.0 / _facet_count()))


def _band_z_centers():
    """Absolute Z of each decorative band: the midpoint between one
    baseline and the next, plus that band's own signed offset. Derived
    from BASELINE_ROW rather than stored as absolute Z so the bands
    follow the rows if the baselines are ever retuned via the
    Calibration tab - which is the whole reason they sit "between
    character rows" physically. N baselines give N-1 bands."""
    offsets = globals().get("Band_Z_Offsets", []) or []
    centers = []
    for i in range(len(BASELINE_ROW) - 1):
        mid = (BASELINE_ROW[i] + BASELINE_ROW[i + 1]) / 2.0
        offset = offsets[i] if i < len(offsets) else 0.0
        centers.append(BASELINE_Z_OFFSET + mid + offset)
    return centers


def WheelStyleCutters():
    """Cutters realizing the active wheel style, subtracted along with
    everything else in Subtractive(). Empty for "round", so that style
    costs nothing and changes nothing."""
    style = _wheel_style()
    if style == WHEEL_STYLE_ROUND:
        return []

    n = _facet_count()
    if style == WHEEL_STYLE_NOTCHED:
        # A groove at each facet corner, on the corner radius so it bites
        # equally into the two facets meeting there. Full height plus a
        # margin at both ends so the cut resolves cleanly against the top
        # chamfer and the bottom face instead of leaving a coplanar sliver.
        #
        # NOT a bare cylinder: it is hulled with a second cylinder the same
        # diameter, sitting Notch_Extension further out radially, making
        # each cutter a stadium that runs well clear of the body. The
        # reason is the Minkowski draft skirt, not the body wall. A
        # cylinder centred on the corner lies entirely inside
        # Element_Diameter/2 + Notch_Diameter/2, but struck characters
        # protrude to Char_Protrusion beyond the body and their draft
        # sweep flares outward from the base - so the flare spreads
        # angularly toward the facet corners in exactly the radial band a
        # bare cylinder never reaches. Extending the cutter outward trims
        # that flare where it crowds the groove, instead of leaving it
        # overhanging a notch that stops short of it. Everything the
        # extension adds beyond the character envelope is empty space, so
        # it costs nothing on the body itself.
        cutters = []
        half_h = (Element_Height + 4 * z)
        for i in range(n):
            angle = np.radians(i * 360.0 / n)
            ends = []
            for radius in (Element_Diameter / 2.0,
                            Element_Diameter / 2.0 + Notch_Extension):
                # cosmetics.notch_fn, not Surface_Fn: describing a
                # sub-millimetre groove at the body's own facet count spent
                # 484 faces per cutter x 28 = 13552 faces on a decorative
                # score line.
                c = sp.cylinder_z(Notch_Diameter, half_h,
                                   sections=globals().get("Notch_Fn", 16),
                                   base_z=-2 * z)
                ends.append(sp.translate(
                    c, [radius * np.cos(angle), radius * np.sin(angle), 0.0]))
            # hull() of two same-diameter cylinders - a convex hull of two
            # convex solids is exactly the hull of their combined vertices,
            # so no boolean is needed (same shortcut wing_slug's body hull
            # and blickensderfer's early drive pin already use).
            cutters.append(trimesh.Trimesh(
                vertices=np.vstack([e.vertices for e in ends]),
                process=True).convex_hull)
        return cutters

    # WHEEL_STYLE_BANDED - an annular ring cut per inter-row gap. Built as
    # (outer cylinder - inner cylinder) so it removes only the wall, never
    # anything on the axis. The inner face sits band_depth INSIDE the
    # facet's minor diameter, so the band reads as a recess below even the
    # flats rather than merely erasing the facet corners.
    heights = globals().get("Band_Heights", []) or []
    inner_d = _facet_minor_diameter() - 2.0 * Band_Depth
    cutters = []
    for i, z_center in enumerate(_band_z_centers()):
        height = heights[i] if i < len(heights) else 2.0
        outer = sp.cylinder_z(Element_Diameter * 2.0, height,
                               sections=Surface_Fn, base_z=z_center, center=True)
        inner = sp.cylinder_z(inner_d, height + 4 * z,
                               sections=Body_Fn, base_z=z_center, center=True)
        cutters.append(outer.difference(inner, engine="manifold"))
    return cutters


# ---------------------------------------------------------------- Additive

def Cylinder():
    """The element's outer body. Faceted (one facet per character column,
    corners on Element_Diameter) for the notched/banded wheel styles,
    plain and Body_Fn-smooth for "round" - see the wheel-cosmetics
    section above."""
    sections = Body_Fn if _wheel_style() == WHEEL_STYLE_ROUND else _facet_count()
    # Wall pre-split into bands, so the boolean that unions 84 character
    # roots into it never has a full-height face to shatter into slivers.
    # trimesh's cylinder is two triangles per section spanning the ENTIRE
    # height, and manifold retessellates those into long near-zero-area
    # needles around every character root - which render as phantom spikes
    # (a zero-area triangle has no meaningful normal) and cannot simply be
    # deleted, since they are load-bearing for watertightness.
    #
    # Applied to every wheel style. It was briefly gated to round only,
    # on the basis that a notched body's own full-height cosmetic cutters
    # dominate and banding raised the SLIVER count there (3451 -> 10682) -
    # but sliver count turned out to be a poor proxy for the artifacts
    # actually being seen, and banding the notched body causes no problem
    # in practice, so the gate is gone rather than kept on a metric that
    # did not predict anything.
    return sp.cylinder_z(Element_Diameter, Element_Height, sections=sections,
                          z_segments=sp.square_z_segments(Element_Diameter,
                                                           Element_Height, Surface_Fn,
                                                           Min_Band_Height_Mm))


def ClipCylinder(Offset):
    c = sp.cylinder_z(Clip_OD + Offset, Clip_Height + z, sections=Body_Fn)
    return sp.translate(c, [0, 0, Element_Height - z])


def _font_for(char):
    """(font_path, size_mm) for one character - its own from char_overrides
    (lib/char_overrides.py) when it has one, otherwise the main font. The
    real need is coverage: many typewriter faces simply lack the characters
    this family's layouts use - measured against the 170 distinct
    characters across all 28 Blickensderfer presets, Royal Vogue v3 is
    missing 87 of them (including the fractions and currency), Erica Type
    52 (including "@"), Alma Mono and CMU Typewriter 50 each, and every
    non-Hebrew font misses the Hebrew-English preset's alphabet entirely."""
    return char_overrides.font_for(globals().get("CHAR_OVERRIDES") or {}, char, FONT_PATH, FONT_SIZE_MM)


def _clip_to_cell(mesh, col, angle_half_step=None):
    """Trims an already-placed character to its own angular slot, so its
    Minkowski draft skirt cannot bleed into the neighbouring character's.

    Why this is needed at all: the draft flare is widest at the glyph's
    ROOT and the column pitch is SMALLEST there (the root sits at the
    innermost radius), so the root is exactly where neighbours collide.
    With pre_minkowski_char_height_mm=2.0 and the real 55-degree draft the flare is
    1.04mm per side against a 3.48mm root pitch, and adjacent characters
    genuinely intersect - 'M' next to 'M' overlaps by 1.94mm3, measured.
    At a deliberately fat draft angle it is far worse (90 degrees gives a
    2.0mm-per-side flare, i.e. wider than the entire slot). TextRing's
    _check_inter_character_collisions() has always REPORTED this; this is
    the repair it never had.

    The slot: a character sits at (angle_half_step + col) * Latitude_Int,
    so its cell spans half a Latitude_Int either side. For the machines
    that use angle_half_step=0.5 (Blickensderfer/Postal/Bennett) those
    boundaries land exactly on the facet corners the notched/banded wheel
    styles cut at, which is the same "between two columns" line - not a
    coincidence, both follow from the half-column offset.

    The wedge itself is scad_primitives.clip_to_angular_cell, shared with
    the shuttle and spherical families - all three distribute characters
    by rotation about Z, so all three clip with the same shape."""
    angle_half_step = 0.5 if angle_half_step is None else angle_half_step
    center = (angle_half_step + PLACEMENT_MAP[col]) * LATITUDE_INT
    return sp.clip_to_angular_cell(mesh, center, LATITUDE_INT,
                                    r_out=Element_Diameter)


def place_on_cylinder(mesh, row, col, pre_minkowski_char_height_mm, baseline_mm=None,
                       placement_protrusion=None, angle_half_step=None):
    """LetterPlacement() equivalent - see conversation for the full
    derivation from rotate([90,0,90])+translate((R+protrusion),0,0)+
    translate(0,0,textBaseline)+rotate([0,0,angle]).

    Radial anchor: the platen-bite point (the print face's deepest/
    narrowest point, at y=radius_y_offset where the scallop is zero, i.e.
    mesh z_local=pre_minkowski_char_height_mm exactly) sits at
    Element_Diameter/2+Char_Protrusion - a FIXED real-machine value, not
    pre_minkowski_char_height_mm. The root (z_local=0) sits INWARD from that anchor by
    pre_minkowski_char_height_mm - the base pushes toward the axis as it widens (like a
    nail driven in with a wide head sitting proud), not flush-and-sideways.

    baseline_mm: overrides BASELINE_ROW[row] - CalibrationTextRing's own
    per-column swept baseline value, when calibrating that variable
    (v2's charBaseline, vs. the row's own fixed Baseline[row] every other
    caller uses). None (every other caller) preserves the exact prior
    behavior.

    placement_protrusion: v2's Letter_Placement_Protrusion - Blickensderfer/
    Postal add the FULL Char_Protrusion at the placement stage too (their
    raw material genuinely stands proud of the plain element surface
    before any cutout trims it) - None defaults to Char_Protrusion,
    preserving that. Mignon's placement radius is the raw Element_Diameter/2
    instead (embed depth controlled by the glyph's own geometry, not a
    placement-stage protrusion) - it passes 0. Bennett does NOT pass 0
    despite being cylindrical like Mignon - it deliberately keeps the
    default (Char_Protrusion), because v4's single-transform placement
    pipeline doesn't behave like v2's two-independent-transforms one; see
    lib/bennett.py's module docstring and configure() comment for the full
    derivation. Don't assume a new machine's value from its physical form -
    verify against its own v2 source. Helios ALSO keeps the default
    (Char_Protrusion), for the exact same reason as Bennett - its own v2
    source has the same two-independent-transforms split (Letter_
    Placement_Protrusion=-.05 only moves where the raw pre-cutout block
    starts; the platen cutter that actually sets the visible low point is
    positioned independently, at the same Element_Diameter/2+Platen_
    Diameter/2+Char_Protrusion formula Blickensderfer/Postal use) - a real
    bug shipped once by copying the raw v2 value (-0.05) directly instead
    of re-deriving it the way Bennett's port already had to; see
    lib/helios.py's configure() comment and SESSION_LOG.md part 25.
    Does NOT affect the platen cutout's own radius formula (still always the full
    Char_Protrusion, baked into build_glyph via radius_y_offset_mm,
    unrelated to this override - verified algebraically in v2, see
    PlatenCutout's comment in lib/glyph_pipeline.scad).

    angle_half_step: v2's Angle_Half_Step - the constant added to the
    physical column before multiplying by Latitude_Int. None defaults to
    0.5 (Blickensderfer/Postal/Bennett center each column between
    latitude band edges this way); Mignon has no half-column offset, so
    it passes 0."""
    baseline_mm = BASELINE_ROW[row] if baseline_mm is None else baseline_mm
    placement_protrusion = Char_Protrusion if placement_protrusion is None else placement_protrusion
    angle_half_step = 0.5 if angle_half_step is None else angle_half_step
    v = mesh.vertices
    x_local, y_local, z_local = v[:, 0], v[:, 1], v[:, 2]
    radial = (Element_Diameter / 2.0 + placement_protrusion - pre_minkowski_char_height_mm) + z_local
    axial = BASELINE_Z_OFFSET + baseline_mm + y_local
    lateral = x_local
    placement_col = PLACEMENT_MAP[col]
    angle = np.radians((angle_half_step + placement_col) * LATITUDE_INT)
    ca, sa = np.cos(angle), np.sin(angle)
    world_x = radial * ca - lateral * sa
    world_y = radial * sa + lateral * ca
    new_v = np.stack([world_x, world_y, axial], axis=1)
    # process=False: this is a pure coordinate move (rotation+translation),
    # topology is unchanged - trimesh's default process=True re-runs vertex
    # merging on construction, which was found to CORRUPT already-valid
    # self-unioned meshes here (identity-transform reconstruction alone
    # reproduced it: 2195->1507 vertices, watertight True->False - nothing
    # to do with the rotation/translation itself, purely re-processing a
    # mesh that's already correct).
    return trimesh.Trimesh(vertices=new_v, faces=mesh.faces, process=False)


def TextRing(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, align_kwargs=None, cone_segments=None,
             platen_fn=None, minkowski_enabled=None,
             draft_angle_deg=None, placement_protrusion=None, angle_half_step=None):
    """Per-character self-intersection ('the draft offset folds through
    itself on narrow features like H's inter-stroke gap or m's diagonal
    junctions') used to be a real, unsolved problem here - build_glyph now
    builds the draft via a real Minkowski sum (manifold3d), which cannot
    produce that defect on any input topology (see build_glyph's
    docstring). So there's nothing left to detect/report per character;
    only inter-character collisions (a placement/spacing issue, unrelated
    to a single glyph's own geometry) are still checked below."""
    _require_configured()
    flatness_tolerance_mm = DEFAULT_FLATNESS_TOLERANCE_MM if flatness_tolerance_mm is None else flatness_tolerance_mm
    pre_minkowski_char_height_mm = DEFAULT_PRE_MINKOWSKI_CHAR_HEIGHT_MM if pre_minkowski_char_height_mm is None else pre_minkowski_char_height_mm
    align_kwargs = ALIGN_KWARGS if align_kwargs is None else align_kwargs
    cone_segments = DEFAULT_CONE_SEGMENTS if cone_segments is None else cone_segments
    platen_fn = Platen_Fn if platen_fn is None else platen_fn
    minkowski_enabled = (DEFAULT_MINKOWSKI_ENABLED if minkowski_enabled is None
                          else minkowski_enabled)
    draft_angle_deg = DEFAULT_DRAFT_ANGLE_DEG if draft_angle_deg is None else draft_angle_deg
    parts = []
    skipped = []
    # Row-count-agnostic (not hardcoded to 3) - Blickensderfer/Postal have
    # 3 rows, Mignon has 7 (v2/mignon.scad's Baseline_Regular/Cutout are
    # both 7-entry arrays) - DHIATENSOR/BASELINE_ROW/CUTOUT_ROW's own
    # length is authoritative, whatever it is.
    total = sum(len(row) for row in DHIATENSOR)
    n = 0
    t_start = time.perf_counter()
    for row in range(len(DHIATENSOR)):
        for col, ch in enumerate(DHIATENSOR[row]):
            n += 1
            build_log.progress_start("TextRing", n, total, f"building {ch!r} (row {row}, col {col})")
            t0 = time.perf_counter()
            try:
                fp2, fs2 = _font_for(ch)
                mesh = build_glyph(
                    ch, flatness_tolerance_mm, pre_minkowski_char_height_mm=pre_minkowski_char_height_mm, row=row,
                    align_kwargs=align_kwargs, font_path=fp2, font_size_mm=fs2,
                    radius_y_offset_mm=CUTOUT_ROW[row] - BASELINE_ROW[row],
                    platen_radius_mm=PLATEN_RADIUS_MM, cone_segments=cone_segments,
                    platen_fn=platen_fn,
                    minkowski_enabled=minkowski_enabled, draft_angle_deg=draft_angle_deg,
                    minkowski_cone_height_mm=globals().get("Minkowski_Cone_Height_Mm"))
            except Exception as e:
                skipped.append((row, col, ch, str(e)))
                build_log.progress_skipped(e)
                continue
            build_log.progress_done(time.perf_counter() - t0)
            placed = place_on_cylinder(mesh, row, col, pre_minkowski_char_height_mm,
                                        placement_protrusion=placement_protrusion,
                                        angle_half_step=angle_half_step)
            # Off by default fleet-wide, so no existing config changes
            # behavior - see _clip_to_cell.
            if globals().get("Clip_To_Cell", False):
                placed = _clip_to_cell(placed, col, angle_half_step)
            parts.append(placed)
    build_log.progress_summary("TextRing", len(parts), skipped, time.perf_counter() - t_start)

    # Real union, not trimesh.util.concatenate: characters routinely overlap
    # each other (the collisions just reported above) and every character's
    # root overlaps the main Cylinder() by design (that's the whole point of
    # "embedded"). concatenate() just merges vertex/face arrays with no
    # boolean resolution at all - both surfaces stay fully intact and
    # superimposed wherever they overlap, so no new edge forms where they
    # actually intersect (confirmed: concatenating text_ring+Cylinder+
    # ClipCylinder measured 1148mm3 MORE volume than a real union of the
    # same parts - the double-counted overlap). sp.union_all() uses
    # manifold3d's real boolean union instead.
    return sp.union_all(parts), parts


def _check_inter_character_collisions(parts):
    """Mesh-vs-mesh collision check between DIFFERENT character parts.
    DEBUGGING ONLY - deliberately not called by TextRing anymore.

    It used to run on every build and print its findings, which was noise
    rather than signal for two reasons. It reports CONTACT, not overlap,
    so once clip_to_cell is on and neighbours abut exactly along their
    shared cell boundary it flags all of them anyway - measured 165
    "collisions" on a build whose adjacent characters have a pairwise
    boolean intersection of exactly 0.0mm3. And even with clipping off,
    the overlap it was flagging is buried inside the body wall, which
    Additive() unions in regardless, so there was never anything to act
    on. Call it by hand from a REPL if a specific glyph pair needs
    investigating."""
    cm = trimesh.collision.CollisionManager()
    for i, part in enumerate(parts):
        cm.add_object(str(i), part)
    _, names = cm.in_collision_internal(return_names=True)
    return names


def Additive(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, align_kwargs=None, cone_segments=None,
             platen_fn=None, minkowski_enabled=None,
             draft_angle_deg=None, placement_protrusion=None, angle_half_step=None):
    text_ring, char_parts = TextRing(flatness_tolerance_mm, pre_minkowski_char_height_mm, align_kwargs=align_kwargs,
                                      cone_segments=cone_segments,
                                      platen_fn=platen_fn, minkowski_enabled=minkowski_enabled,
                                      draft_angle_deg=draft_angle_deg,
                                      placement_protrusion=placement_protrusion,
                                      angle_half_step=angle_half_step)
    return sp.union_all([text_ring, Cylinder(), ClipCylinder(0)]), char_parts


# --------------------------------------------------------------- Calibration
# Ports v2's Cutout_Test/Baseline_Test/Test_Layout mechanism (v2/lib/
# testing.scad's testSweepArray + lib/glyph_pipeline.scad's TextRing/
# TextRingDebug, ~line 407-451) - a real, already-designed v2 feature for
# empirically finding the right Baseline/Cutout row values, not something
# invented here. Every physical position renders the SAME test character
# (v2's Test_Layout, always on for this - the whole point is a consistent
# reference shape to compare across positions). vary_baseline/vary_cutout
# are independent (matching v2's own separate Cutout_Test/Baseline_Test
# booleans) - usually only one is on at a time, but both CAN be on
# together (both move by the SAME swept offset per column, one shared
# start/interval - v2 gives each its own separate sweep array, but a
# single shared one is enough for v4's actual use case and keeps the
# config/UI simpler; nothing stops a future per-variable split if that
# turns out to matter). Whichever is off stays at its row's normal fixed
# value. Print it, physically test-fit each position on the real machine,
# and read off which column's value looks/fits best from the console
# output (or generate.py --calibrate's .txt sidecar).

def CalibrationTextRing(test_char=None, vary_baseline=None, vary_cutout=None, start=None, interval=None,
                         reference_baseline_row=None, reference_cutout_row=None,
                         flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, align_kwargs=None,
                         cone_segments=None, platen_fn=None,
                         minkowski_enabled=None, draft_angle_deg=None,
                         placement_protrusion=None, angle_half_step=None):
    _require_configured()
    test_char = Calibration_Test_Char if test_char is None else test_char
    vary_baseline = Calibration_Vary_Baseline if vary_baseline is None else vary_baseline
    vary_cutout = Calibration_Vary_Cutout if vary_cutout is None else vary_cutout
    start = Calibration_Start if start is None else start
    interval = Calibration_Interval if interval is None else interval
    # The row this sweep is centered on - NOT necessarily the currently
    # CONFIGURED BASELINE_ROW/CUTOUT_ROW (which reflect whatever config
    # this process was configure()'d with - the live-edited RUNNING
    # config, when called from generate.py via tune.py). Defaulting to
    # those globals here preserves that behavior for direct/CLI callers
    # that don't pass an override; generate.py's --calibration-reference-
    # config loads a SEPARATE file (tune.py passes the MASTER config) and
    # passes its arrays in explicitly instead, so repeated calibration
    # passes always sweep around the same fixed anchor - editing the
    # running config's own baseline_row/cutout_row (e.g. dialing in a
    # value found from a previous test) does NOT move the target for the
    # next one.
    reference_baseline_row = BASELINE_ROW if reference_baseline_row is None else reference_baseline_row
    reference_cutout_row = CUTOUT_ROW if reference_cutout_row is None else reference_cutout_row
    flatness_tolerance_mm = DEFAULT_FLATNESS_TOLERANCE_MM if flatness_tolerance_mm is None else flatness_tolerance_mm
    pre_minkowski_char_height_mm = DEFAULT_PRE_MINKOWSKI_CHAR_HEIGHT_MM if pre_minkowski_char_height_mm is None else pre_minkowski_char_height_mm
    align_kwargs = ALIGN_KWARGS if align_kwargs is None else align_kwargs
    cone_segments = DEFAULT_CONE_SEGMENTS if cone_segments is None else cone_segments
    platen_fn = Platen_Fn if platen_fn is None else platen_fn
    minkowski_enabled = (DEFAULT_MINKOWSKI_ENABLED if minkowski_enabled is None
                          else minkowski_enabled)
    draft_angle_deg = DEFAULT_DRAFT_ANGLE_DEG if draft_angle_deg is None else draft_angle_deg

    print(f"CalibrationTextRing: test_char={test_char!r} vary_baseline={vary_baseline} "
          f"vary_cutout={vary_cutout} start={start}mm interval={interval}mm - "
          f"reference baseline_row={list(reference_baseline_row)} "
          f"cutout_row={list(reference_cutout_row)}", flush=True)

    n_cols = len(PLACEMENT_MAP)
    n_rows = len(reference_baseline_row)  # row-count-agnostic - see TextRing's matching note
    total = n_rows * n_cols
    parts = []
    mapping_lines = []
    n = 0
    t_start = time.perf_counter()
    for row in range(n_rows):
        for col in range(n_cols):
            n += 1
            t0 = time.perf_counter()
            # matches v2's per-column testSweepArray(start, interval, 28) -
            # same offset applied to every row at this column
            offset = start + interval * col
            baseline_mm = reference_baseline_row[row] + (offset if vary_baseline else 0.0)
            cutout_mm = reference_cutout_row[row] + (offset if vary_cutout else 0.0)
            cal_fp, cal_fs = _font_for(test_char)
            mesh = build_glyph(
                test_char, flatness_tolerance_mm, pre_minkowski_char_height_mm=pre_minkowski_char_height_mm, row=row,
                align_kwargs=align_kwargs, font_path=cal_fp, font_size_mm=cal_fs,
                radius_y_offset_mm=cutout_mm - baseline_mm,
                platen_radius_mm=PLATEN_RADIUS_MM, cone_segments=cone_segments,
                platen_fn=platen_fn,
                minkowski_enabled=minkowski_enabled, draft_angle_deg=draft_angle_deg,
                minkowski_cone_height_mm=globals().get("Minkowski_Cone_Height_Mm"))
            placed = place_on_cylinder(mesh, row, col, pre_minkowski_char_height_mm, baseline_mm=baseline_mm,
                                       placement_protrusion=placement_protrusion,
                                       angle_half_step=angle_half_step)
            if globals().get("Clip_To_Cell", False):
                placed = _clip_to_cell(placed, col, angle_half_step)
            parts.append(placed)

            # angle_deg computed from the REAL physical placement (matching
            # place_on_cylinder's own angle formula) rather than v2's raw
            # content-order col - more directly useful for correlating
            # against the printed part, and avoids relying on Blickensderfer's
            # non-identity placement_map lining up with v2's o'clock formula
            # (which assumes content order == physical order, true for
            # Postal's identity placement_map but not Blickensderfer's).
            placement_col = PLACEMENT_MAP[col]
            angle_deg = (0.5 + placement_col) * LATITUDE_INT
            keyboard_char = DHIATENSOR[row][col] if col < len(DHIATENSOR[row]) else "?"
            line = (f"[{n}/{total}] row {row} col {col} (keyboard key {keyboard_char!r}, "
                    f"{angle_deg:.1f}deg): cutout={cutout_mm:.4f}mm baseline={baseline_mm:.4f}mm "
                    f"({time.perf_counter() - t0:.2f}s)")
            mapping_lines.append(line)
            print(line, flush=True)
    print(f"CalibrationTextRing: all {total} positions built in "
          f"{time.perf_counter() - t_start:.1f}s", flush=True)
    return sp.union_all(parts), mapping_lines


def CalibrationAdditive(test_char=None, vary_baseline=None, vary_cutout=None, start=None, interval=None,
                         reference_baseline_row=None, reference_cutout_row=None,
                         flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, align_kwargs=None,
                         cone_segments=None, platen_fn=None,
                         minkowski_enabled=None, draft_angle_deg=None):
    text_ring, mapping_lines = CalibrationTextRing(
        test_char, vary_baseline, vary_cutout, start, interval,
        reference_baseline_row, reference_cutout_row, flatness_tolerance_mm, pre_minkowski_char_height_mm,
        align_kwargs=align_kwargs, cone_segments=cone_segments,
        platen_fn=platen_fn,
        minkowski_enabled=minkowski_enabled, draft_angle_deg=draft_angle_deg)
    return sp.union_all([text_ring, Cylinder(), ClipCylinder(0)]), mapping_lines


def CalibrationElement(test_char=None, vary_baseline=None, vary_cutout=None, start=None, interval=None,
                        reference_baseline_row=None, reference_cutout_row=None,
                        flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, render_core_groove=None,
                        align_kwargs=None, cone_segments=None, platen_fn=None, minkowski_enabled=None, draft_angle_deg=None):
    """FullElement()'s calibration counterpart - same real body/hollow-out
    (Subtractive() is unchanged, identical to a normal build), just with
    CalibrationTextRing() in place of TextRing() for the additive ring."""
    _require_configured()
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


# ------------------------------------------------------------- Subtractive

def Core(Offset):
    c = sp.cylinder_z(Shaft_Diameter + Offset, Element_Height + Clip_Height + 2 * z,
                       sections=Cyl_Fn)
    return sp.translate(c, [0, 0, -z])


def SpeedHoles():
    parts = []
    for n in range(Speed_Hole_Qty):
        h = sp.cylinder_z(Speed_Hole_ID, Element_Height + 2 * z, sections=Surface_Fn,
                           base_z=-z + (Element_Height / 2.0 if n == 0 else 0.0))
        h = sp.translate(h, [Speed_Hole_Radial, 0, 0])
        h = sp.rotate_z(h, 360.0 / Speed_Hole_Qty * n)
        parts.append(h)
    return sp.union_all(parts)


ROOF_WEB_TIP = 0.35    # mm, width of a roof web's bottom edge
ROOF_WEB_SIDE = 80.0   # deg from horizontal, its flanks
ROOF_WEB_EASE = 2.0    # deg, how much shallower than the domes its arch runs


class RoofWeb:
    """One blade of vaulted_space: through (x, y) along bearing (radians), its
    peak there, reaching from start to end along that line (mm, + = along the
    bearing). At its peak it hangs as low as the domes do there."""
    def __init__(self, x, y, bearing, start=-np.inf, end=np.inf):
        self.x, self.y, self.bearing, self.start, self.end = x, y, bearing, start, end

    @classmethod
    def radial(cls, r, bearing, **kw):
        kw.setdefault("start", -r)                         # stay on this side of the axis
        return cls(r * np.cos(bearing), r * np.sin(bearing), bearing, **kw)


def vaulted_space(ri, ro, crown, angle, fillet, holes=(), webs=(), ridge=None):
    """Everything below a vaulted roof, as a solid to intersect a hollow with,
    so the ceiling prints without supports. ri/ro: the hollow's inner and outer
    radius; crown: the ceiling's highest z; angle: its slope from horizontal.

    holes: (x, y, radius) of every opening through the roof. The ceiling is one
    height field: a dome round each hole, rising to the hole's edge, so it only
    ever hangs lower towards something that holds it. That is the least
    material that keeps the whole ceiling at the angle. Where two domes meet
    they leave a web from hub to wall with gussets at both ends.

    webs: RoofWeb blades under those webs. Two domes alone meet in a ridge that
    runs nearly level midway between the holes: printing, its halves would grow
    towards each other through open air. A blade falls at the angle instead,
    both ways from its peak (a pointed arch) or one way, away from an opening
    (never past its peak: that end would hang in mid-air).

    ridge: for a closed roof without openings, the radius of a plain tent's
    peak instead of domes.

    Blended edges: a soft minimum between domes, hole corners rounded INTO the
    hole (easing the ceiling level there leaves a flat ring round every hole,
    and PreForm hangs supports on it), fillet at hub and wall. Checked in
    PreForm 2026-12-20 on the Blick: no supports inside at 36 deg, fillet 0.8
    (layer_check.py finds what it would object to)."""
    slope, up, soft, over = np.tan(np.radians(angle)), np.radians(angle), 0.06, 0.02
    nose, f = 0.6, max(fillet, 1e-3)
    s_nose, rise = nose * (1 - np.sin(up)), nose * np.cos(up) - slope * nose * (1 - np.sin(up))

    def ceiling(x, y):
        """Drop below the crown, before blades and fillets."""
        if ridge is not None:
            return np.hypot(slope * (np.hypot(x, y) - ridge), 0.05) - 0.05
        drops = []
        for hx, hy, hr in holes:
            s = np.hypot(x - hx, y - hy) - hr
            arc = np.sqrt(np.maximum(nose ** 2 - (nose - np.clip(s, 0, s_nose)) ** 2, 0)) - nose * np.cos(up) + slope * s_nose
            drops.append(np.where(s >= s_nose, slope * s, np.where(s > 0, arc, -rise + 3 * np.maximum(s, -0.15))))
        drops = np.array(drops)
        low = drops.min(axis=0)
        return low - soft * np.log(np.exp(-(drops - low) / soft).sum(axis=0))

    n_r, n_t = 90, 704
    r, theta = np.linspace(ri - over, ro + over, n_r), np.linspace(0, 2 * np.pi, n_t, endpoint=False)
    R, T = np.meshgrid(r, theta, indexing="ij")
    x, y = R * np.cos(T), R * np.sin(T)
    drop = ceiling(x, y)
    run = np.tan(np.radians(angle - ROOF_WEB_EASE))
    for w in webs:
        c, s_ = np.cos(w.bearing), np.sin(w.bearing)
        along, across = (x - w.x) * c + (y - w.y) * s_, np.abs((y - w.y) * c - (x - w.x) * s_)
        depth = slope * min(np.hypot(w.x - hx, w.y - hy) - hr for hx, hy, hr in holes)
        blade = depth + run * np.abs(along) - np.tan(np.radians(ROOF_WEB_SIDE)) * np.maximum(across - ROOF_WEB_TIP / 2, 0)
        drop = np.where((along > w.start) & (along < w.end), np.maximum(drop, blade), drop)
    for d in (R - ri, ro - R):                              # quarter-round into hub and wall
        d = np.clip(d, 0, f)
        drop += f - np.sqrt(f ** 2 - (f - d) ** 2)
    top = np.stack([x, y, np.maximum(crown - drop, 0.5)], axis=-1).reshape(-1, 3)
    base = top * [1, 1, 0]
    n, i, j = len(top), *(g.ravel() for g in np.meshgrid(np.arange(n_r - 1), np.arange(n_t), indexing="ij"))
    at = lambda i, j: i * n_t + j % n_t
    a, b, c, d = at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)
    faces = [(a, b, c), (a, c, d), (a + n, c + n, b + n), (a + n, d + n, c + n)]
    j = np.arange(n_t)
    p, q = at(0, j), at(0, j + 1)
    faces += [(p, q, p + n), (q, q + n, p + n)]
    p, q = at(n_r - 1, j), at(n_r - 1, j + 1)
    faces += [(p, p + n, q), (q, p + n, q + n)]
    return trimesh.Trimesh(np.vstack([top, base]), np.vstack([np.column_stack(t) for t in faces]), process=False)


def _roof_vault():
    """vaulted_space for the Blickensderfer/Postal wheel: a dome round every
    speed hole, a pointed-arch web between each two. The plate over the crown
    is as thick as the plain roof at its peak."""
    ri, ro = Shaft_Diameter / 2 + Wall_Min_Thickness, Element_Diameter / 2 - Wall_Min_Thickness
    half = np.pi / Speed_Hole_Qty
    at = [2 * half * k for k in range(Speed_Hole_Qty)]
    if globals().get("Roof_Style", "arched") == "smooth":
        return _roof_smooth(ri, ro, half, at)
    if globals().get("Roof_Style", "arched") == "watershed":
        from roof_surface import watershed, space_below
        holes = [(Speed_Hole_Radial * np.cos(a), Speed_Hole_Radial * np.sin(a), Speed_Hole_ID / 2) for a in at]
        return space_below(watershed(holes, Roof_Vault, Speed_Hole_Radial * np.sin(half)), ri, ro,
                           Element_Height - Wall_Min_Thickness + Roof_Offset, Roof_Fillet)
    if globals().get("Roof_Style", "arched") == "steepen":
        from roof_surface import steepen, space_below
        holes = [(Speed_Hole_Radial * np.cos(a), Speed_Hole_Radial * np.sin(a), Speed_Hole_ID / 2) for a in at]
        return space_below(steepen(holes, Roof_Vault), ri, ro, Element_Height - Wall_Min_Thickness + Roof_Offset, Roof_Fillet,
                           floor=hollow_floor())
    return vaulted_space(ri, ro, Element_Height - Wall_Min_Thickness + Roof_Offset, Roof_Vault, Roof_Fillet,
                         holes=[(Speed_Hole_Radial * np.cos(a), Speed_Hole_Radial * np.sin(a), Speed_Hole_ID / 2) for a in at],
                         webs=[RoofWeb.radial(Speed_Hole_Radial * np.cos(half), a + half) for a in at])


def hollow_floor():
    """floor(x, y) of the hollow with rounded corners (Floor_Fillet), or None for the plain chamfered one."""
    fillet = float(globals().get("Floor_Fillet", 0.0) or 0.0)
    if fillet <= 0:
        return None
    from roof_surface import rounded_floor
    ri, ro = Shaft_Diameter / 2 + Wall_Min_Thickness, Element_Diameter / 2 - Wall_Min_Thickness
    at = [2 * np.pi * k / Speed_Hole_Qty for k in range(1, Speed_Hole_Qty)]      # hole 0 does not go through the floor
    return rounded_floor(ri, ro, (ri + Wall_Chamfer, Wall_Min_Thickness + Core_Bottom_Offset), (ro - Wall_Chamfer, Wall_Min_Thickness),
                         fillet, [(Speed_Hole_Radial * np.cos(a), Speed_Hole_Radial * np.sin(a), Speed_Hole_ID / 2) for a in at])


def _roof_smooth(ri, ro, half, at):
    """The same roof as one smooth surface (lib/roof_surface.py, as on the
    Bennett): domes round the speed holes, and between each two a rounded rib
    that grows out of the roof and arches down to the hub and the wall."""
    from roof_surface import arch, ceiling, line, space_below
    holes = [(Speed_Hole_Radial * np.cos(a), Speed_Hole_Radial * np.sin(a), Speed_Hole_ID / 2) for a in at]
    peak = Speed_Hole_Radial * np.cos(half)                     # midway between two speed holes
    depth = np.tan(np.radians(Roof_Vault)) * (Speed_Hole_Radial * np.sin(half) - Speed_Hole_ID / 2)
    webs = []
    for a in at:
        to = np.array([np.cos(a + half), np.sin(a + half)])
        webs.append([arch(line(peak * to, (ro + 0.5) * to), depth, Roof_Vault, 0.6),
                     arch(line(peak * to, (ri - 0.4) * to), depth, Roof_Vault, -0.3)])
    crown = Element_Height - Wall_Min_Thickness + Roof_Offset
    return space_below(ceiling(holes, webs, Roof_Vault), ri, ro, crown, Roof_Fillet)


def HollowRevolve():
    """The hollow between hub and outer wall, before any drive-pin boss."""
    if float(globals().get("Roof_Vault", 0.0) or 0.0) <= 0:
        return sp.revolve_polygon(_hollow_space_profile(), sections=Surface_Fn)
    ri, ro = Shaft_Diameter / 2 + Wall_Min_Thickness, Element_Diameter / 2 - Wall_Min_Thickness
    profile = [(ri, Wall_Min_Thickness + Wall_Chamfer + Core_Bottom_Offset), (ri, Element_Height), (ro, Element_Height),
               (ro, Wall_Min_Thickness + Wall_Chamfer), (ro - Wall_Chamfer, Wall_Min_Thickness),
               (ri + Wall_Chamfer, Wall_Min_Thickness + Core_Bottom_Offset)]
    if globals().get("Roof_Style", "arched") == "steepen" and float(globals().get("Floor_Fillet", 0.0) or 0.0) > 0:
        # the rounded floor is the whole lower end; this profile's plain floor would clip its rounded speed hole edges away
        profile = [(ri, 0.0), (ri, Element_Height), (ro, Element_Height), (ro, 0.0)]
    return sp.revolve_polygon(profile, sections=Surface_Fn).intersection(_roof_vault(), engine="manifold")


def _hollow_space_profile():
    return [
        (Shaft_Diameter / 2 + Wall_Min_Thickness, Wall_Min_Thickness + Wall_Chamfer + Core_Bottom_Offset),
        (Shaft_Diameter / 2 + Wall_Min_Thickness, Element_Height - Wall_Min_Thickness - Wall_Chamfer),
        (Shaft_Diameter / 2 + Wall_Min_Thickness + Wall_Chamfer, Element_Height - Wall_Min_Thickness),
        ((Shaft_Diameter + Element_Diameter) / 4, Element_Height - Wall_Min_Thickness + Roof_Offset),
        (Element_Diameter / 2 - Wall_Min_Thickness - Wall_Chamfer, Element_Height - Wall_Min_Thickness),
        (Element_Diameter / 2 - Wall_Min_Thickness, Element_Height - Wall_Min_Thickness - Wall_Chamfer),
        (Element_Diameter / 2 - Wall_Min_Thickness, Wall_Min_Thickness + Wall_Chamfer),
        (Element_Diameter / 2 - Wall_Min_Thickness - Wall_Chamfer, Wall_Min_Thickness),
        (Shaft_Diameter / 2 + Wall_Min_Thickness + Wall_Chamfer, Wall_Min_Thickness + Core_Bottom_Offset),
    ]


def _bottom_x(zval):
    return (zval - Bottom_Z_Offset) / Bottom_Slope


def BottomSlopedSpace():
    floor_z = Bottom_Sloped_Space_Floor_Z
    profile = [
        (0, -z - 5),
        (0, Core_Bottom_Offset),
        (_bottom_x(Core_Bottom_Offset), Core_Bottom_Offset),
        (Element_Diameter / 2 - Wall_Min_Thickness - Wall_Chamfer, floor_z),
        (Element_Diameter / 2 - Wall_Min_Thickness - Wall_Chamfer + 5, floor_z),
        (Element_Diameter / 2 - Wall_Min_Thickness - Wall_Chamfer + 5, -z - 5),
    ]
    return sp.revolve_polygon(profile, sections=Surface_Fn)


def TopMinkCleanup():
    outer = sp.cylinder_z(Element_Diameter, 5, sections=Surface_Fn, base_z=Element_Height)
    inner = sp.cylinder_z(Element_Diameter - 15, 15, sections=Surface_Fn,
                           base_z=Element_Height, center=True)
    return outer.difference(inner, engine="manifold")


def WireBite():
    """WireBite(): rotate([0,0,-90]) translate([...]) rotate([90,0,0])
    linear_extrude(Clip_OD+2z) hull(circle, square). Built as: true 2D
    shapely hull (matching OpenSCAD's hull() exactly) -> extrude_polygon
    along LOCAL Z (matching linear_extrude's own axis) -> the full
    rotate/translate/rotate stack applied via scad_transform, in the same
    top-to-bottom order as the SCAD source."""
    from shapely.geometry import Point, box as shapely_box
    from shapely.ops import unary_union

    circle_poly = Point(Clip_Wire_OD / 2, Clip_Wire_OD / 2).buffer(Clip_Wire_OD / 2, resolution=32)
    sq_x0 = Clip_Bite + (Clip_OD - Shaft_Diameter) / 2
    square_poly = shapely_box(sq_x0, 0, sq_x0 + z, Clip_Opening)
    hull_poly = unary_union([circle_poly, square_poly]).convex_hull

    shape = trimesh.creation.extrude_polygon(hull_poly, Clip_OD + 2 * z)

    out = sp.scad_transform(
        shape,
        ("rotate", [0, 0, -90]),
        ("translate", [Shaft_Diameter / 2 - Clip_Bite, Clip_OD / 2 + z, Element_Height]),
        ("rotate", [90, 0, 0]),
    )
    return out


def SecondaryCore(Offset):
    """lib/core_shaft.scad - Blickensderfer sets Core_Taper_Top_Z=Element_Height
    (below the clip), distinct from Core_Top_Z=Element_Height+Clip_Height."""
    taper_top_z = Core_Taper_Top_Z
    profile = [
        (0, Core_Bottom_Z + Core_Contact_Length),
        (0, Core_Top_Z),
        (Shaft_Diameter / 2 + Offset / 2 + Core_Secondary_ID_Offset, Core_Top_Z),
        (Shaft_Diameter / 2 + Offset / 2 + Core_Secondary_ID_Offset, taper_top_z),
        (Shaft_Diameter / 2 + Offset / 2, taper_top_z - Core_Secondary_ID_Offset),
        (Shaft_Diameter / 2 + Offset / 2, taper_top_z - Core_Contact_Length),
        (Shaft_Diameter / 2 + Offset / 2 + Core_Secondary_ID_Offset,
         taper_top_z - Core_Contact_Length - Core_Secondary_ID_Offset),
        (Shaft_Diameter / 2 + Offset / 2 + Core_Secondary_ID_Offset,
         Core_Bottom_Z + Core_Contact_Length + Core_Secondary_ID_Offset),
        (Shaft_Diameter / 2 + Offset / 2, Core_Bottom_Z + Core_Contact_Length),
    ]
    return sp.revolve_polygon(profile, sections=Surface_Fn)


def CoreGrooves(Offset):
    parts = []
    circle_theta = np.linspace(0, 2 * np.pi, Groove_Fn, endpoint=False)
    r = Core_Groove_D / 2.0
    radial = Shaft_Diameter / 2 + Offset / 2
    profile = np.column_stack([radial + r * np.cos(circle_theta), r * np.sin(circle_theta)])
    height = Core_Top_Z + 2 * z
    twist_span = Core_Top_Z - Core_Bottom_Z + 2 * z
    for n in range(Core_Groove_Qty):
        sign = 1 if n % 2 == 0 else -1
        twist = 360 * twist_span / (np.pi * (Shaft_Diameter + Offset)) * sign
        groove = sp.linear_extrude_twist(profile, height=height, twist_degrees=twist,
                                          z_steps=96, base_z=-z)
        groove = sp.rotate_z(groove, 360.0 / Core_Groove_Qty * n)
        parts.append(groove)
    return sp.union_all(parts)


def CoreChamferShape(Offset, size=None):
    """size overrides the global Core_Chamfer for this call only - Bennett's
    top instance sizes up past the default so its cone's opening radius
    reaches exactly where it meets bennett.RoofTaper()'s cone (see
    bennett.configure()'s Core_Chamfer_Top_Size derivation)."""
    chamfer_size = Core_Chamfer if size is None else size
    return sp.frustum_z(Shaft_Diameter + Offset + 2 * chamfer_size,
                         Shaft_Diameter + Offset, chamfer_size + z, sections=Surface_Fn)


def CoreChamfer(Offset, chamfer_top=True):
    bottom = sp.translate(CoreChamferShape(Offset), [0, 0, Core_Bottom_Z - z])
    parts = [bottom]
    if chamfer_top:
        top_shape = CoreChamferShape(Offset + Core_Secondary_ID_Offset / 2)
        top = sp.scad_transform(top_shape,
                                 ("translate", [0, 0, Core_Top_Z + z]),
                                 ("rotate", [180, 0, 0]))
        parts.append(top)
    return sp.union_all(parts)


def CoreEllipses():
    taper_top_z = Core_Taper_Top_Z
    reach = float(globals().get("Core_Web_Reach", 5.0))             # longer: cuts away roof ribs that creep in to the hub
    parts = []
    for n in range(Core_Web_Qty):
        c1 = sp.cylinder_z(Core_Web_Width, reach, sections=32, base_z=0)
        c1 = sp.translate(c1, [0, Core_Web_Width / 2.0, 0])
        c2 = sp.cylinder_z(Core_Web_Width, reach, sections=32, base_z=0)
        c2 = sp.translate(c2, [0, Core_Web_Length - Core_Web_Width / 2.0, 0])
        ends = [c1, c2]
        if globals().get("Core_Web_Peak", False):
            tip = Core_Web_Length + Core_Web_Width / 2.0 * (np.sqrt(2) - 1)     # 45 deg flanks tangent to the round top
            ends.append(trimesh.Trimesh([[0, tip, 0], [0, tip, reach], [0, tip - 0.1, 0]], [[0, 1, 2]], process=False))
        shape = trimesh.util.concatenate(ends).convex_hull
        shape = sp.scad_transform(
            shape,
            ("translate", [0, 0, Core_Bottom_Z + (taper_top_z - Core_Bottom_Z) / 2 - Core_Web_Length / 2]),
            ("rotate", [90, 0, 90]),
        )
        if globals().get("Core_Web_Peak", False) and globals().get("Roof_Is_Bottom", False):      # printed upside down: point down
            mid = 2 * (Core_Bottom_Z + (taper_top_z - Core_Bottom_Z) / 2)
            shape = trimesh.Trimesh(shape.vertices * [1, 1, -1] + [0, 0, mid], shape.faces[:, ::-1], process=False)
        turn = n * 360.0 / Core_Web_Qty
        vaulted = float(globals().get("Roof_Vault", 0.0) or 0.0) > 0
        if vaulted and "Core_Web_Bearings" in globals():
            turn = Core_Web_Bearings[n]                             # a machine's own choice, for the same reason
        elif vaulted and "Speed_Hole_Qty" in globals():             # keep the slots off the roof webs' feet: line up with a speed hole
            turn = np.floor(turn * Speed_Hole_Qty / 360.0 + 0.5) * 360.0 / Speed_Hole_Qty
        if vaulted:
            shape = sp.translate(shape, [0, 0, -globals().get("Core_Web_Lower", 0.0)])
        parts.append(sp.rotate_z(shape, turn))
    return sp.union_all(parts)


def ring_cells(text, size, font_path, flatness_tolerance_mm):
    """Where each character of a text set round a ring sits, in units of its
    spacing setting (the AVERAGE step per character), centred on 0. Each
    character gets a share of the ring in proportion to its advance, so a
    proportional font is spaced like normal type and a monospaced one keeps
    the plain equal steps. Returns (centers, advances_mm, monospaced)."""
    n_chars = len(text)
    if not n_chars:
        return [], [], True
    scale = em_to_mm_scale(size, load_font_face(font_path).units_per_EM)
    adv = [get_glyph_contours_and_advance(ch, flatness_tolerance_mm, scale, font_path=font_path)[1] for ch in text]
    if min(adv) <= 0 or max(adv) - min(adv) < 0.01 * max(adv):
        return [n - (n_chars - 1) / 2 for n in range(n_chars)], adv, True
    mean = sum(adv) / n_chars
    centers, cursor = [], -n_chars / 2
    for a in adv:
        centers.append(cursor + a / mean / 2)
        cursor += a / mean
    return centers, adv, False


def LogoText(flatness_tolerance_mm=0.005):
    """LogoText(): each character gets its own angular position, sitting
    flat on the XY plane (extruded along Z, not wrapped radially like
    TextRing characters) near the top face. halign=center in the real
    file centers on the advance box (see docs/text-centering.md); this
    port centers on the ink bbox HORIZONTALLY instead - a simplification,
    fine for a decorative logo, not attempted to match exactly.

    Vertically, characters are aligned by BASELINE (y=0, FreeType's own
    pen-origin convention - get_glyph_contours applies no baseline shift),
    not by ink-bbox center. Centering each character on its own ink bbox
    independently (the original approach) put every character at a
    different height depending on its own ascender/descender/x-height -
    e.g. 'L' (cap-height, no descender) and 'e' (x-height only) would
    each get centered on a different Y, breaking a common baseline across
    the ring. Baseline alignment is the standard convention for setting
    multi-character text for exactly this reason."""
    centers, advances, monospaced = ring_cells(Logo_Text, Logo_Text_Size, LOGO_FONT_PATH, flatness_tolerance_mm)
    parts = []
    for n, ch in enumerate(Logo_Text):
        if ch == " ":
            continue
        try:
            mesh = build_flat_text(ch, flatness_tolerance_mm, 0.4, font_size_mm=Logo_Text_Size,
                                    font_path=LOGO_FONT_PATH)
        except EmptyGlyph:
            continue                     # not in the logo font - warned after the build
        # the top face is 0.3 above the engraving's floor (z=0 here, placed at Element_Height - 0.3)
        mesh = v_cut_flat(mesh, 0.3, globals().get("Logo_Draft", 0.0))
        # monospaced: ink centred in its cell; proportional: the font's own side bearings
        center_x = (mesh.bounds[0][0] + mesh.bounds[1][0]) / 2.0 if monospaced else advances[n] / 2.0
        mesh.apply_translation([-center_x, 0, 0])

        angle_n = Logo_Position_Offset - 90 + Logo_Text_Spacing * centers[n]
        placed = sp.scad_transform(mesh, ("rotate", [0, 0, Logo_Text_Offset]))
        placed = sp.translate(placed, [0, Logo_Radius, Element_Height - 0.3])
        placed = sp.rotate_z(placed, angle_n)
        parts.append(placed)
    return sp.union_all(parts)


def build_text_string(text, size, font_path, depth, flatness_tolerance_mm=0.005, surface_z=None, draft_deg=0.0):
    """Whole-string flat text, e.g. v2's text(text=<whole string>,
    halign="center", valign="center") called directly on a multi-character
    string rather than a ring of individually angle-placed characters
    (LogoText's own model). Ported as build_flat_text() called per
    character at its natural FreeType pen-origin advance (no align_kwargs),
    summed left to right, then the WHOLE assembled string shifted by
    -total_advance/2 - the same "native halign=center centers the ADVANCE
    box" convention already verified/established elsewhere (see lib/
    glyph_pipeline.scad's AlignedText comment). Vertically, stays at
    baseline (y=0) rather than attempting true valign=center - the same
    simplification LogoText()/mignon.ElementLabel() already make for their
    own decorative text - fine for an engraved label, not attempted to
    match exactly. Originally Bennett-only (bennett.py's private
    _build_text_string); promoted here once Hammond's Label() needed the
    identical derivation, per this repo's "extract shared derivations
    instead of hand-copying them" convention."""
    face = load_font_face(font_path)
    scale = em_to_mm_scale(size, face.units_per_EM)
    parts = []
    cursor = 0.0
    for ch in text:
        _, advance_mm = get_glyph_contours_and_advance(ch, flatness_tolerance_mm, scale, font_path=font_path)
        if ch != " ":
            try:
                mesh = build_flat_text(ch, flatness_tolerance_mm, depth, font_size_mm=size, font_path=font_path)
                if surface_z is not None:    # engraving: the face is surface_z above the floor (z=0)
                    mesh = v_cut_flat(mesh, surface_z, draft_deg)
                parts.append(sp.translate(mesh, [cursor, 0, 0]))
            except EmptyGlyph:
                pass                         # not in the font - warned after the build
        cursor += advance_mm
    whole = sp.union_all(parts)
    return sp.translate(whole, [-cursor / 2.0, 0, 0])


# ------------------------------------------------------------------ Element

def Subtractive(render_core_groove=None):
    render_core_groove = DEFAULT_RENDER_CORE_GROOVE if render_core_groove is None else render_core_groove
    parts = [
        Core(0),
        CoreChamfer(0),
        WireBite(),
        SpeedHoles(),
        HollowSpace(),
        DrivePin(),
        BottomSlopedSpace(),
        SecondaryCore(0),
        CoreEllipses(),
        TopMinkCleanup(),
        LogoText(),
    ]
    if render_core_groove:
        parts.append(CoreGrooves(0))
    # Empty for the default "round" style, so this is a no-op unless a
    # config actually asks for faceting - see WheelStyleCutters().
    parts.extend(WheelStyleCutters())
    print("Subtractive: unioning", len(parts), "parts", flush=True)
    return sp.union_all(parts)


def FullElement(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, render_core_groove=None, align_kwargs=None,
                 cone_segments=None, platen_fn=None, minkowski_enabled=None,
                 draft_angle_deg=None):
    _require_configured()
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


# ------------------------------------------------------------- Resin support
# lib/resin_rod.scad + lib/resin_support.scad - cylinder-machine-family
# (Blickensderfer/Postal only) print supports. ResinSupport() is UNIONED
# onto FullElement() (support material to be broken off after printing),
# not subtracted - matches ResinPrint() = union(FullElement(), ResinSupport()).
# ResinSupport() itself is machine-specific (the drive-pin trio) and lives
# in blickensderfer.py/postal.py; everything it's built from lives here.

def _resin_rod(h, add_raft=None):
    """Thin pass-through to resin_support.resin_rod(), reading this
    module's own config-derived globals (populated by _receive_config) -
    kept here (rather than having mignon.py/bennett.py/hammond.py call
    resin_support.resin_rod() directly with their own globals) so those
    call sites don't need to change; the actual shape-building logic
    lives in lib/resin_support.py."""
    add_raft = Resin_Rod_Raft if add_raft is None else add_raft
    return resin_support.resin_rod(h, Resin_Tip_OD, Resin_Tip_L, Resin_Rod_OD, Resin_Inset,
                                    Resin_Min_Rod_Height, Resin_Raft_Thickness, Resin_Raft_OD,
                                    add_raft=add_raft, resin_fn=Resin_Fn)


def _bottom_z(xval):
    return Bottom_Slope * xval + Bottom_Z_Offset


def CutGroove():
    """CutGroove(): rotate_extrude() of (ring profile - 2 circular holes),
    at radius Element_Diameter/2-Wall_Min_Thickness. The 2D difference
    happens BEFORE the revolve in the real file, so each hole becomes a
    full 360deg toroidal channel (a continuous score line to snap the
    support ring off), not discrete point perforations. Built as
    revolve(profile) - revolve(hole1) - revolve(hole2), since revolving is
    linear with respect to this kind of cross-section boolean."""
    inner_x = Cut_Groove_Inner_X
    wmt = Wall_Min_Thickness
    radius = Element_Diameter / 2 - Wall_Min_Thickness
    profile = [
        (radius + inner_x, -Resin_Min_Rod_Height - Resin_Raft_Thickness),
        (radius + inner_x, -Resin_Min_Rod_Height),
        (radius + wmt - Resin_Groove_OD - Resin_Groove_Thickness, -Resin_Groove_OD),
        (radius + wmt - Resin_Groove_OD - Resin_Groove_Thickness, z),
        (radius + wmt, z),
        (radius + wmt, -Resin_Min_Rod_Height),
        (radius + wmt + Resin_Raft_Thickness, -Resin_Min_Rod_Height),
        (radius + wmt, -Resin_Min_Rod_Height - Resin_Raft_Thickness),
    ]
    base = sp.revolve_polygon(profile, sections=Surface_Fn)

    hole_r = Resin_Groove_OD / 2
    # Tube cross-section resolution: resin.resin_fn, the same knob that
    # sets the rods/raft. Was hardcoded at 32.
    theta = np.linspace(0, 2 * np.pi, Resin_Fn, endpoint=False)

    def circle_profile(cx, cz):
        return np.column_stack([cx + hole_r * np.cos(theta), cz + hole_r * np.sin(theta)])

    hole1 = sp.revolve_polygon(circle_profile(radius + wmt, -Resin_Groove_OD / 2), sections=Surface_Fn)
    hole2 = sp.revolve_polygon(
        circle_profile(radius + wmt - Resin_Groove_OD - Resin_Groove_Thickness, -Resin_Groove_OD / 2),
        sections=Surface_Fn)

    return base.difference(hole1, engine="manifold").difference(hole2, engine="manifold")


def SpeedHoleSupport():
    parts = []
    r1 = Speed_Hole_Radial + Speed_Hole_ID / 2 + Resin_Tip_OD / 2
    parts.append(sp.translate(_resin_rod(_bottom_z(r1)), [r1, 0, 0]))
    r2 = Speed_Hole_Radial - Speed_Hole_ID / 2 - Resin_Tip_OD / 2
    parts.append(sp.translate(_resin_rod(_bottom_z(r2)), [r2, 0, 0]))
    r3 = np.hypot(Speed_Hole_Radial, Speed_Hole_ID / 2 + Resin_Tip_OD / 2)
    parts.append(sp.translate(_resin_rod(_bottom_z(r3)), [Speed_Hole_Radial, Speed_Hole_ID / 2 + Resin_Tip_OD / 2, 0]))
    r4 = np.hypot(Speed_Hole_Radial, Speed_Hole_ID / 2 + Resin_Tip_OD / 2)
    parts.append(sp.translate(_resin_rod(_bottom_z(r4)), [Speed_Hole_Radial, -(Speed_Hole_ID / 2 + Resin_Tip_OD / 2), 0]))
    return sp.union_all(parts)


def SpeedHoleSupports():
    parts = []
    for n in range(Speed_Hole_Qty):
        if n == 0:
            continue
        parts.append(sp.rotate_z(SpeedHoleSupport(), 360.0 / Speed_Hole_Qty * n))
    return sp.union_all(parts)


def DrivePinSupport(radius, half_extent_x, half_extent_y):
    parts = []
    x1 = radius + half_extent_x + Resin_Tip_OD / 2
    parts.append(sp.translate(_resin_rod(_bottom_z(x1)), [x1, 0, 0]))
    x2 = radius - half_extent_x - Resin_Tip_OD / 2
    parts.append(sp.translate(_resin_rod(_bottom_z(x2)), [x2, 0, 0]))
    r3 = np.hypot(radius, half_extent_y + Resin_Tip_OD / 2)
    parts.append(sp.translate(_resin_rod(_bottom_z(r3)), [radius, half_extent_y + Resin_Tip_OD / 2, 0]))
    parts.append(sp.translate(_resin_rod(_bottom_z(r3)), [radius, -(half_extent_y + Resin_Tip_OD / 2), 0]))
    return sp.union_all(parts)


def BottomSupports():
    fractions = Bottom_Support_Fractions
    inner_angle_offset = Bottom_Support_Inner_Angle_Offset
    a = _bottom_x(Core_Bottom_Offset)
    b = Element_Diameter / 2 - Wall_Min_Thickness - Wall_Chamfer
    parts = []
    for n in range(Speed_Hole_Qty):
        outer_rods = [sp.translate(_resin_rod(_bottom_z(a + (b - a) * f)), [a + (b - a) * f, 0, 0])
                      for f in fractions]
        parts.append(sp.rotate_z(sp.union_all(outer_rods), (n + 0.5) * 360.0 / Speed_Hole_Qty))

        inner_x = Shaft_Diameter / 2 + Core_Chamfer + Resin_Tip_OD / 2
        inner_rod = sp.translate(_resin_rod(Core_Bottom_Offset), [inner_x, 0, 0])
        parts.append(sp.rotate_z(inner_rod, (n + inner_angle_offset) * 360.0 / Speed_Hole_Qty))
    return sp.union_all(parts)


def ResinPrint(flatness_tolerance_mm=None, pre_minkowski_char_height_mm=None, render_core_groove=None, align_kwargs=None,
               cone_segments=None, platen_fn=None, minkowski_enabled=None,
               draft_angle_deg=None):
    full, char_parts = FullElement(flatness_tolerance_mm, pre_minkowski_char_height_mm, render_core_groove, align_kwargs,
                                    cone_segments=cone_segments,
                                    platen_fn=platen_fn, minkowski_enabled=minkowski_enabled,
                                    draft_angle_deg=draft_angle_deg)
    support = ResinSupport()
    build_log.mesh_report(support, "ResinSupport")
    combined = sp.union_all([full, support])
    combined, _, _, _ = sp.check_and_repair(combined, label="ResinPrint")
    return combined, char_parts


# ------------------------------------------------------------ Shaft Gauge
# Ported from v2/blickensderfer.scad's [Shaft Gauge Test] section
# (Render_Mode==2 -> GaugeTestSet(), lines 265-267/517-589). A 6-pocket
# "revolver" test print: each pocket bores the real shaft passage
# (Core/CoreChamfer/SecondaryCore/CoreGrooves, all Offset-parameterized,
# already ported above and reused verbatim here) at
# Gauge_Offset_Start + n*Gauge_Offset_Int for n=0..5, engraved with its
# own offset value so you can tell pockets apart after printing. Workflow:
# print it, test-fit each numbered pocket on the real machine's shaft, and
# set element.core_id_offset (config) to whichever number fits. Blickensderfer/
# Postal-only in v2 (the other machine families explicitly omit it) - both
# cylinder-machine-family members share this verbatim.

def CylinderGauge(offset):
    h = Element_Height + Clip_Height - Core_Bottom_Offset
    c = sp.cylinder_z(Shaft_Diameter + 2 * Wall_Min_Thickness + offset, h, sections=Surface_Fn)
    return sp.translate(c, [0, 0, Core_Bottom_Offset])


def GaugeResinSupport(offset):
    parts = []
    for n in range(8):
        rod = sp.translate(_resin_rod(Core_Bottom_Offset),
                            [Shaft_Diameter / 2 + offset / 2 + Wall_Min_Thickness / 2, 0, 0])
        parts.append(sp.rotate_z(rod, n * 360.0 / 8))
    return sp.union_all(parts)


def GaugeResinSupportsRaft():
    d = 3 * (Shaft_Diameter + 2 * Wall_Min_Thickness)
    return sp.frustum_z(d, d + 2 * Resin_Raft_Thickness, Resin_Raft_Thickness, sections=Resin_Fn,
                         base_z=-Resin_Min_Rod_Height - Resin_Raft_Thickness)


def RevolverSolid():
    """hull() of 6 CylinderGauge(0) posts on a hexagonal ring - trimesh has
    no hull-of-solids primitive, so (as with CoreEllipses() above)
    concatenate their vertices and take .convex_hull; valid here because
    every input is itself convex, matching hull(union(convex_i)) ==
    convex_hull(union(vertices_i))."""
    radius = Shaft_Diameter + Wall_Min_Thickness * 2 - Wall_Min_Thickness / 2
    posts = []
    for n in range(6):
        c = sp.translate(CylinderGauge(0), [radius, 0, 0])
        posts.append(sp.rotate_z(c, n * 360.0 / 6))
    return trimesh.util.concatenate(posts).convex_hull


def _taper_engraving(cutter, solid, draft_deg, floor_x, cone_segments=48):
    """V-cut walls for an engraving cut straight in along -x (pocket frame,
    outward = +x), like a V engraving bit: each letter stays exact where it
    breaks through the real surface of `solid` (curved or faceted, wherever
    it is) and its walls close in by draft_deg per wall as the cut goes
    deeper, until they meet in a point (thin strokes: a V bottom) or reach
    the floor at x = floor_x (wide strokes: cut off flat there). Nothing is
    undercut, so nothing can come loose. Built from the material AROUND the
    letters: its imprint on the surface (a thin skin just under it),
    Minkowski-summed with a cone pointing out (apex at the surface, widest
    deep inside), is taken out of the straight cut."""
    from manifold3d import Manifold
    eps = 0.02
    hull = sp.to_manifold(solid)
    skin = hull - hull.translate([-eps, 0, 0])            # the outermost eps of the solid, along +x
    P = sp.to_manifold(cutter)
    b = P.bounding_box()                                   # (xmin, ymin, zmin, xmax, ymax, zmax)
    s_top = skin.bounding_box()[3]                         # highest the surface gets
    reach = max(min(b[3], s_top) - floor_x, 0.05)          # deepest the cut can be below the surface
    grow = reach * np.tan(np.radians(draft_deg))
    pad = grow + 0.1
    around = Manifold.cube([b[3] - b[0], b[4] - b[1] + 2 * pad, b[5] - b[2] + 2 * pad]).translate(
        [b[0], b[1] - pad, b[2] - pad]) - P                # the wall around the letters
    imprint = around ^ skin
    if imprint.is_empty():
        return cutter
    # cone along z: wide (grow) at z=-reach, apex at 0; rotate so z -> x
    cone = Manifold.cylinder(reach, grow, 0.0, circular_segments=cone_segments).translate([0, 0, -reach])
    keep_out = imprint.minkowski_sum(cone.rotate([0, 90, 0]))
    return sp.from_manifold(P - keep_out)


def _roof_overhangs(geom, up=(0.0, 1.0), angle_deg=45.0):
    """Peaked tops for a 2D cut outline (shapely), so the material above every
    part of the cut is self-supporting when printed with `up` pointing up:
    each run of the outline that faces down onto the cut (material above it)
    and is shallower than angle_deg from horizontal - a flat stroke top, the
    crown of a counter - gets a roof: two lines rising at angle_deg from the
    run's ends, meeting in a point. Like a teardrop/pointed-arch hole."""
    import math
    from shapely.geometry import Polygon, MultiPolygon
    from shapely.geometry.polygon import orient
    from shapely import affinity
    from shapely.ops import unary_union
    rot = math.degrees(math.atan2(up[0], up[1]))          # turn `up` onto +y
    g = affinity.rotate(geom, rot, origin=(0, 0))
    k = math.tan(math.radians(angle_deg))                  # roof rise per unit across
    polys = list(g.geoms) if isinstance(g, MultiPolygon) else [g]
    roofs = []
    for poly in polys:
        poly = orient(poly, 1.0)                           # cut on the left of every ring edge
        for ring in [poly.exterior, *poly.interiors]:
            pts = list(ring.coords)[:-1]
            n = len(pts)
            ceil = []
            for i in range(n):
                (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
                dx, dy = x1 - x0, y1 - y0
                # material (right of the edge) is above it: normal (dy, -dx) points up,
                # and the edge is shallower than the roof angle
                ceil.append(-dx > 0 and abs(dy) < abs(dx) * k)
            if all(ceil) or not any(ceil):
                continue
            start = next(i for i in range(n) if ceil[i] and not ceil[i - 1])
            i = start
            for _ in range(n):
                if ceil[i] and not ceil[i - 1]:
                    chain = [pts[i]]
                    j = i
                    while ceil[j % n]:
                        chain.append(pts[(j + 1) % n])
                        j += 1
                    a, b = min(chain), max(chain)          # ends, by x
                    xa = (a[0] + b[0]) / 2 + (b[1] - a[1]) / (2 * k)
                    apex = (xa, a[1] + (xa - a[0]) * k)
                    if apex[1] > max(c[1] for c in chain) + 1e-6:
                        roof = Polygon(chain + [apex]).buffer(0)
                        if not roof.is_empty:
                            roofs.append(roof)
                i = (i + 1) % n
    out = unary_union([g, *roofs]) if roofs else g
    return affinity.rotate(out, -rot, origin=(0, 0))


def GaugeText(offset):
    """Engraves a pocket's actual bore diameter (e.g. "3.340" - the shaft
    plus this config's clearance plus the pocket's offset) on its outer
    wall, so the number read off the best-fitting pocket IS the hole size
    to aim for: core_id_offset = that number - the bare shaft (core_id_in
    x 25.4). v2
    (blickensderfer.scad:558-564) engraved the bare offset and skipped
    offset 0, which left a pocket unlabeled. Natural (advance-based)
    character spacing in the logo's engraved font, at gauge.
    gauge_label_size_mm."""
    label = f"{Shaft_Diameter + offset:.3f}"
    size_mm = Gauge_Label_Size
    depth = 4.0
    draft = globals().get("Gauge_Label_Draft", 0.0)
    face = load_font_face(LOGO_FONT_PATH)
    scale = em_to_mm_scale(size_mm, face.units_per_EM)

    roof_numbers = globals().get("Gauge_Label_Roof_Numbers", False)    # peaked tops inside the digits
    use_2d = roof_numbers or globals().get("Gauge_Label_Panel", False)
    parts = []
    advances = []
    cursor = 0.0
    if use_2d:
        # the same glyphs as 2D outlines (to roof their tops, or to layer a V-cut)
        from functools import reduce
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        from shapely import affinity
        shapes = []
        for ch in label:
            contours, advance_mm = get_glyph_contours_and_advance(ch, 8.0, scale, font_path=LOGO_FONT_PATH)
            rings = [Polygon(c).buffer(0) for c in contours if len(c) >= 3]
            if rings:
                shapes.append(affinity.translate(reduce(lambda x, y: x.symmetric_difference(y), rings), cursor, 0))
            cursor += advance_mm
        flat = unary_union(shapes)
        minx, miny, maxx, maxy = flat.bounds
        flat = affinity.translate(flat, -(minx + maxx) / 2, -(miny + maxy) / 2)
        # label-local -x ends up as +z (up on the printer) after rotate([0,90,0])
        if roof_numbers:
            flat = _roof_overhangs(flat, up=(-1.0, 0.0))
        pieces = list(flat.geoms) if hasattr(flat, "geoms") else [flat]
        text_mesh = sp.union_all([trimesh.creation.extrude_polygon(pc, depth) for pc in pieces if not pc.is_empty])
    for ch in (label if not use_2d else ""):
        _, advance_mm = get_glyph_contours_and_advance(ch, 8.0, scale, font_path=LOGO_FONT_PATH)
        try:
            mesh = build_flat_text(ch, 8.0, depth, font_size_mm=size_mm, font_path=LOGO_FONT_PATH)
            mesh.apply_translation([cursor, 0, 0])
            parts.append(mesh)
        except EmptyGlyph:
            pass                             # not in the font (or a space) - warned after the build
        advances.append(advance_mm)
        cursor += advance_mm
    total_width = cursor
    if not use_2d:
        text_mesh = sp.union_all(parts)
        # centre on the glyphs' real extent in both directions (v2's halign/valign
        # "center"), not on the baseline or the advance width - otherwise the label
        # sits off the wall's centre (across the line by the baseline, along it by
        # the side bearings)
        (x_min, y_min, _), (x_max, y_max, _) = text_mesh.bounds
        text_mesh.apply_translation([-(x_min + x_max) / 2.0, -(y_min + y_max) / 2.0, 0])

    # v2 source order is translate() THEN rotate([0,90,0]) (translate
    # outermost) - scad_transform's ops list must match that top-to-bottom
    # source order, not the reverse
    floor_x = (Shaft_Diameter / 2 + Wall_Min_Thickness - Wall_Min_Thickness / 2
               + Core_Secondary_ID_Offset / 2)
    label_z = Core_Bottom_Offset + (Element_Height + Clip_Height - Core_Bottom_Offset) / 2
    # the revolver is the same in every pocket's frame (6-fold symmetric)
    radius = Shaft_Diameter + Wall_Min_Thickness * 2 - Wall_Min_Thickness / 2
    hull = sp.translate(RevolverSolid(), [-radius, 0, 0])
    panel = None
    if globals().get("Gauge_Label_Panel", False):
        # a flat-bottomed slot cut into the curved/faceted outer face first, so the
        # number is engraved a uniform depth into a flat floor: half-width = the
        # text's half-height + margin, floor just under the lowest point of the
        # face over that width (a clean edge all round)
        # a slot like Fusion's Slot tool lying on its side: seen from the side its
        # straight side is the engraving floor (flush with the lowest point of the
        # face across the label, so the slot's sides line up with the face) and its
        # two round ends curve up out of the face at the top and bottom; across the
        # label it runs straight. End radius big enough that the arc leaves the
        # wall before it gets flatter than 45 deg: nothing overhangs printed upright.
        from shapely.geometry import LineString
        margin, flush = 0.2, 0.01
        (tx0, ty0, _), (tx1, ty1, _) = text_mesh.bounds          # tx = along the label (-> z), ty = across
        ht, half_len = (ty1 - ty0) / 2, (tx1 - tx0) / 2
        hw = ht + margin                                         # half-width across the label
        cap = half_len + margin                                  # flat floor runs label_z +- cap
        rays = [[0, y, z] for y in np.linspace(-hw, hw, 17) for z in (label_z - cap, label_z, label_z + cap)]
        locs, idx, _ = hull.ray.intersects_location(rays, [[1, 0, 0]] * len(rays))
        hits = [locs[idx == i][:, 0].max() for i in range(len(rays)) if (idx == i).any()]
        face, face_top = min(hits), max(hits)
        plane = face - flush
        floor_x = plane - Gauge_Label_Depth
        depth_in = face_top - plane                              # deepest the slot is below the face
        r_end = max(1.0, depth_in / (1 - np.cos(np.radians(45))) + 0.1)
        side = LineString([(label_z - cap, r_end), (label_z + cap, r_end)]).buffer(r_end, quad_segs=32)
        panel = trimesh.creation.extrude_polygon(side, 2 * hw)   # in (z, height above floor), along +w
        # (u=z, v=height, w) -> x = plane + v, y = w - hw, z = u: a cyclic swap, not mirrored
        panel.vertices = np.column_stack([plane + panel.vertices[:, 1], panel.vertices[:, 2] - hw,
                                          panel.vertices[:, 0]])
        panel.fix_normals()
    bore = Shaft_Diameter / 2 + Core_Secondary_ID_Offset / 2 + max(Gauge_Offset_Start, Gauge_Offset_Start
                                                                    + 5 * Gauge_Offset_Int, 0) / 2
    if floor_x - bore < 0.35:
        print(f"GaugeText: WARNING: only {floor_x - bore:.2f} mm between the label's floor and the "
              f"pocket bore - make Label depth smaller", flush=True)
    # the roofed numbers need each depth roofed again, so they are built as thin
    # layers (0.01 mm steps); otherwise the smooth cone cut below
    layered = roof_numbers and panel is not None and draft > 0
    if layered:
        # V-cut on the slot's flat floor built as thin layers: each the outline shrunk
        # by its height below the surface x tan(taper), and each roofed again, so the
        # V stays overhang-free all the way down (steps ~0.03 mm, far below print res)
        d_total = Gauge_Label_Depth
        n_layers = max(8, int(np.ceil(d_total / 0.01)))
        dz = d_total / n_layers
        k = np.tan(np.radians(draft))
        slabs = []
        for i in range(n_layers):
            z_lo, z_hi = i * dz, (i + 1) * dz
            inset = (d_total - z_hi) * k
            layer = flat.buffer(-inset, join_style=2) if inset > 0 else flat
            if layer.is_empty:
                continue
            if roof_numbers:
                layer = _roof_overhangs(layer, up=(-1.0, 0.0))
            h = (depth - z_lo) if i == n_layers - 1 else dz + 1e-3
            for pc in (list(layer.geoms) if hasattr(layer, "geoms") else [layer]):
                if not pc.is_empty and pc.area > 1e-6:
                    slabs.append(trimesh.creation.extrude_polygon(pc, h).apply_translation([0, 0, z_lo]))
        text_mesh = sp.union_all(slabs)
    cut = sp.scad_transform(
        text_mesh,
        ("translate", [floor_x, 0, label_z]),
        ("rotate", [0, 90, 0]),
    )
    if draft > 0 and not layered:
        # tapered (V-cut): exact at the surface it breaks through (the slot's flat
        # floor, or the gauge's outer face), closing in toward the floor
        surface = hull if panel is None else sp.from_manifold(sp.to_manifold(hull) - sp.to_manifold(panel))
        cut = _taper_engraving(cut, surface, draft, floor_x)
    return cut if panel is None else sp.union_all([cut, panel])


def GaugeTestSubtractive(offset, render_core_groove=None, label=True):
    render_core_groove = DEFAULT_RENDER_CORE_GROOVE if render_core_groove is None else render_core_groove
    parts = [Core(offset), CoreChamfer(offset), SecondaryCore(offset), sp.rotate_z(CoreEllipses(), 180)]
    if render_core_groove:
        parts.append(CoreGrooves(offset))
    if label:                            # the centre pocket has no outer wall to engrave
        parts.append(GaugeText(offset))
    return sp.union_all(parts)


def GaugeTestSet(render_core_groove=None, gauge_offset_start=None, gauge_offset_int=None, supports=None):
    """supports=None follows gauge.gauge_supports (default True: v2's own
    rods + raft, print as is); False leaves them off for the slicer's
    auto supports (PreForm on the Form Studio 1)."""
    _require_configured()
    supports = globals().get("Gauge_Supports", True) if supports is None else supports
    gauge_offset_start = Gauge_Offset_Start if gauge_offset_start is None else gauge_offset_start
    gauge_offset_int = Gauge_Offset_Int if gauge_offset_int is None else gauge_offset_int
    radius = Shaft_Diameter + Wall_Min_Thickness * 2 - Wall_Min_Thickness / 2

    # centre: the current fit (shaft + core_id_offset), unlabeled
    subtractive_parts = [GaugeTestSubtractive(0, render_core_groove, label=False)]
    for n in range(6):
        offset = gauge_offset_start + n * gauge_offset_int
        pocket = sp.translate(GaugeTestSubtractive(offset, render_core_groove), [radius, 0, 0])
        subtractive_parts.append(sp.rotate_z(pocket, n * 360.0 / 6))
    subtractive = sp.union_all(subtractive_parts)
    print(f"GaugeTestSet: subtractive unioned, {len(subtractive_parts)} parts", flush=True)

    body = RevolverSolid().difference(subtractive, engine="manifold")
    draft = globals().get("Gauge_Label_Draft", 0.0)
    if draft > 0:
        # safety net: the V-cut never undercuts, but if a piece ever ends up loose
        # it would print as a loose bit - drop it, say so
        pieces = sp.to_manifold(body).decompose()
        if len(pieces) > 1:
            pieces = sorted(pieces, key=lambda m: m.volume(), reverse=True)
            print(f"GaugeTestSet: WARNING: label taper {draft:g} deg cut {len(pieces) - 1} piece(s) "
                  f"loose inside the numbers ({sum(m.volume() for m in pieces[1:]):.2f} mm3, removed) - "
                  f"lower Label taper to keep the counters", flush=True)
            body = sp.from_manifold(pieces[0])
    if not supports:
        body, _, _, _ = sp.check_and_repair(body, label="GaugeTestSet")
        return body

    support_parts = []
    for n in range(6):
        # v2 sized each pocket's support ring for the NEXT pocket's offset
        # ((n+1), blickensderfer.scad:584) - an off-by-one, fixed here
        offset = gauge_offset_start + n * gauge_offset_int
        support = sp.translate(GaugeResinSupport(offset), [radius, 0, 0])
        support_parts.append(sp.rotate_z(support, n * 360.0 / 6))
    support_parts.append(GaugeResinSupportsRaft())
    supports = sp.union_all(support_parts)

    combined = sp.union_all([body, supports])
    combined, _, _, _ = sp.check_and_repair(combined, label="GaugeTestSet")
    return combined
