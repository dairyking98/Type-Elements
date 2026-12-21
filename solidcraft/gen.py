#!/usr/bin/env python3
"""Element BODIES (no type, no logo) as SolidCraft build scripts: gen.py <machine> [config.yaml] | all

v4 is the source of truth: the numbers come from v4's own configure(). Slugs are not modelled (Leonard 2026-12-20)."""
import sys
from bench import *

def vault(b, cm, ri, ro):
    """The hollow with v4's vaulted roof (cylinder_machine._roof_vault): made as a body of its own, then cut out.
    Hollow = turned space, kept only under the domes round the speed holes, minus the pointed-arch blades."""
    q = cm.Speed_Hole_Qty; half = np.pi / q
    b.param("vault_a", deg(cm.Roof_Vault), "deg"); b.param("web_a", deg(cm.Roof_Vault - cm.ROOF_WEB_EASE), "deg"); b.param("web_side", deg(cm.ROOF_WEB_SIDE), "deg")
    b.params(roof_fillet=cm.Roof_Fillet, web_tip=cm.ROOF_WEB_TIP, hole_round="0.6 mm", crown="element_h - wall + roof_offset", hole_r="speed_hole_id/2")
    b.params(round_w="hole_round*(1 - sin(vault_a))", round_h="hole_round*cos(vault_a) - round_w*tan(vault_a)")
    b.sketch("XZ", "Hollow profile")
    b.poly([[r, neg(z)] for r, z in ((ri, "wall + wall_chamfer + core_bottom"), (ri, "element_h"), (ro, "element_h"), (ro, "wall + wall_chamfer"),
            (ro + " - wall_chamfer", "wall"), (ri + " + wall_chamfer", "wall + core_bottom"))]); b.end()
    b.add("solid.revolve", axis="Z", operation="new", name="Hollow", body_name="Hollow")
    # one dome: under a cone falling away from the hole's edge, its corner rounded up into the hole
    far = "10 mm"; X = lambda r: f"speed_hole_radial + {r}"
    b.sketch("XZ", "Dome profile")
    b.poly([[X("hole_r"), neg("crown + round_h")], [X("0 mm"), neg("crown + round_h")], [X("0 mm"), "0"], [X(far), "0"],
            [X(far), neg(f"crown - ({far} - hole_r)*tan(vault_a)")], [X("hole_r + round_w"), neg("crown - round_w*tan(vault_a)")]], closed=False)
    b.add("sketch.arc.center_point", center=[X("hole_r + hole_round"), neg("crown + round_h")], start=[X("hole_r"), neg("crown + round_h")],
          end=[X("hole_r + round_w"), neg("crown - round_w*tan(vault_a)")], clockwise=True); b.end()
    b.add("solid.revolve", axis={"origin": ["speed_hole_radial", "0", "0"], "dir": [0, 0, 1]}, operation="new", name="Dome", body_name="Dome")
    b.add("solid.pattern.circular", bodies=["Dome"], axis="Z", count=q, name="Domes")
    names = ["Dome"] + [f"Dome ({k})" for k in range(2, q + 1)]
    b.add("solid.combine", target="Dome", tools=names[1:], operation="join", name="Join domes")
    b.add("solid.combine", target="Hollow", tools=["Dome"], operation="intersect", name="Hollow under the domes")
    # blades: from the middle of each web down to hub and wall, flanks at web_side; upright cross-sections along the web
    c, s = float(np.cos(half)), float(np.sin(half))
    b.params(web_mid=f"speed_hole_radial*{c:.10f}", web_top=f"crown - (speed_hole_radial*{s:.10f} - hole_r)*tan(vault_a)", cut_top="element_h + 1 mm")
    def section(name, along):
        z = f"web_top - abs({along})*tan(web_a)"; w = f"(web_tip/2 + (cut_top - ({z}))/tan(web_side))"
        b.add("sketch.create", plane={"origin": [f"(web_mid + {along})*{c:.10f}", f"(web_mid + {along})*{s:.10f}", "0"], "x_dir": [-s, c, 0], "y_dir": [0, 0, 1]}, name=name)
        b.poly([["-web_tip/2", z], ["web_tip/2", z], [w, "cut_top"], [neg(w), "cut_top"]]); b.end()
    section("Web middle", "0 mm"); blades = []
    for name, end in (("Web, hub side", "-(web_mid - 1 mm)"), ("Web, wall side", "(element_d/2 - web_mid)")):
        section(name + " end", end)
        b.add("solid.loft", sections=[{"sketch": "Web middle"}, {"sketch": name + " end"}], operation="cut", targets=["Hollow"], name=name); blades.append(name)
    b.ring(blades, q, "Roof webs")
    # fillets where each dome meets hub and wall: picked by a point on every edge (they snap to it and follow size changes)
    Ri, Ro = cm.Shaft_Diameter / 2 + cm.Wall_Min_Thickness, cm.Element_Diameter / 2 - cm.Wall_Min_Thickness
    ceil = lambda r: cm.Element_Height - cm.Wall_Min_Thickness + cm.Roof_Offset - (abs(r - cm.Speed_Hole_Radial) - cm.Speed_Hole_ID / 2) * np.tan(np.radians(cm.Roof_Vault))
    # v4 adds a quarter-round to the drop; a rolling ball in this blunt corner needs a larger radius for the same material
    turn = np.radians(90 - cm.Roof_Vault) / 2; grow = 0.9 * float(np.sqrt((1 - np.pi / 4) / (np.tan(turn) - turn)))   # 0.9: closest overall fit
    for name, r in (("Fillet at the wall", Ro), ("Fillet at the hub", Ri)):
        b.add("solid.fillet", edges=[[float(r * np.cos(2 * half * k)), float(r * np.sin(2 * half * k)), float(ceil(r))] for k in range(q)], radius=f"roof_fillet*{grow:.4f}", body="Hollow", name=name)
    b.add("solid.combine", target="Element", tools=["Hollow"], operation="cut", name="Hollow out")

def cylinder(machine, cfg):
    """Blickensderfer and Postal."""
    m = load(machine, cfg); import cylinder_machine as cm
    b = Bench(); z = E; blick = machine == "blickensderfer"
    assert abs(cm.Core_Bottom_Z - cm.Core_Bottom_Offset) < 1e-9 and abs(cm.Core_Taper_Top_Z - cm.Element_Height) < 1e-9
    b.params(core_id=cm.Core_ID_Mm, core_id_offset=cm.Core_ID_Offset, shaft_d="core_id + core_id_offset", wall=cm.Wall_Min_Thickness,
             wall_chamfer=cm.Wall_Chamfer, element_d=cm.Element_Diameter, element_h=cm.Element_Height, clip_h=cm.Clip_Height,
             clip_od="shaft_d + 2*wall", core_bottom=cm.Core_Bottom_Offset, roof_offset=cm.Roof_Offset,
             speed_hole_id=cm.Speed_Hole_ID, speed_hole_radial=cm.Speed_Hole_Radial, pin_w=cm.Drive_Pin_Width, pin_l=cm.Drive_Pin_Length)
    # outer body: one facet per character column, corners on element_d
    n, style = cm._facet_count(), cm._wheel_style()
    b.sketch("XY", "Wheel outline")
    if style == cm.WHEEL_STYLE_ROUND: b.circle(["0", "0"], "element_d")
    else: b.poly([[f"element_d/2*cos({deg(k * 360 / n)})", f"element_d/2*sin({deg(k * 360 / n)})"] for k in range(n)])
    b.end(); b.extrude("Wheel", "element_h")
    b.cyl("Clip collar", "clip_od", "clip_h", ("0", "0", "element_h"), operation="join")
    if style == cm.WHEEL_STYLE_NOTCHED:
        b.params(notch_d=cm.Notch_Diameter)
        b.sketch("XY", "Notch profile"); b.circle(["element_d/2", "0"], "notch_d"); b.end()
        b.extrude("Notch", "element_h"); b.ring("Notch", n, "Notches")
    elif style != cm.WHEEL_STYLE_ROUND: raise SystemExit("banded wheel style: not modelled")
    ri, ro = "shaft_d/2 + wall", "element_d/2 - wall"
    if cm.Roof_Vault > 0: vault(b, cm, ri, ro)
    else: b.revolve("Hollow", [(ri, "wall + wall_chamfer + core_bottom"), (ri, "element_h - wall - wall_chamfer"),
        (ri + " + wall_chamfer", "element_h - wall"), ("(shaft_d + element_d)/4", "element_h - wall + roof_offset"),
        (ro + " - wall_chamfer", "element_h - wall"), (ro, "element_h - wall - wall_chamfer"), (ro, "wall + wall_chamfer"),
        (ro + " - wall_chamfer", "wall"), (ri + " + wall_chamfer", "wall + core_bottom")])
    if blick:
        cs_id, pin_r = m._drive_pin_countersink()
        assert cm.Drive_Pin_Style == 0, "early (slot) drive pin: not modelled"
        b.params(pin_r=pin_r, pin_sink_d="sqrt(pin_w*pin_w + pin_l*pin_l)", pin_sink_depth=cm.Drive_Pin_Countersink_Depth,
                 pin_boss_extra=cm.Drive_Pin_Support_Radial_Offset, pin_boss_h=cm.Drive_Pin_Support_Height)
        b.cyl("Drive pin boss", "pin_sink_d + 2*pin_boss_extra", "pin_sink_depth + pin_boss_h", ("pin_r", "0", "0"), operation="join")
    else: b.params(pin_r=cm.Drive_Pin_Radial)
    bx, fl, xo = ri + " + wall_chamfer", mm(cm.Bottom_Sloped_Space_Floor_Z), ro + " - wall_chamfer"
    b.revolve("Bottom slope", [("0", "-1 mm"), ("0", "core_bottom"), (bx, "core_bottom"), (xo, fl), (xo + " + 5 mm", fl), (xo + " + 5 mm", "-1 mm")])
    q = cm.Speed_Hole_Qty                                   # the one over the drive pin starts at mid-height
    b.sketch("XY", "Speed hole centres", "-1 mm")
    for k in range(1, q): b.circle([f"speed_hole_radial*cos({deg(k * 360 / q)})", f"speed_hole_radial*sin({deg(k * 360 / q)})"], "speed_hole_id")
    b.end(); b.extrude("Speed holes", "element_h + 2 mm")
    b.sketch("XY", "Speed hole over pin", "element_h/2"); b.circle(["speed_hole_radial", "0"], "speed_hole_id"); b.end()
    b.extrude("Speed hole (pin side, from mid-height)", "element_h")
    b.sketch("XY", "Drive pin outline", f"-{z} mm")
    x0, x1 = "pin_r - pin_l/2", "pin_r + pin_l/2"
    b.poly([[x0, "-pin_w/2"], [x1, "-pin_w/2"], [x1, "pin_w/2"], [x0, "pin_w/2"]]); b.end()
    b.extrude("Drive pin", f"5 mm + {0 if blick else z} mm")
    if blick: b.cyl("Drive pin sink", "pin_sink_d", f"pin_sink_depth + {z} mm", ("pin_r", "0", f"-{z} mm"))
    top = "element_h + clip_h"
    core(b, cm, top, "element_h", "core_bottom")
    # clip-wire groove across the collar: hull of the wire's circle and a thin upright at the collar's outside
    b.params(wire_od=cm.Clip_Wire_OD, clip_bite=cm.Clip_Bite, clip_opening=cm.Clip_Opening, bite_x="clip_bite + wall")
    b.sketch("YZ", "Wire bite outline")
    b.hull("bite", [(f"bite_x + {z} mm", "0 mm", None), (f"bite_x + {z} mm", "clip_opening", None), ("bite_x", "clip_opening", None),
                    ("wire_od/2", "wire_od/2", "wire_od/2")], lambda x, y: [f"-(shaft_d/2 - clip_bite) - ({x})", f"element_h + ({y})"])
    b.end(); b.extrude("Wire bite", "clip_od + 1 mm", direction="symmetric")
    if cm.DEFAULT_RENDER_CORE_GROOVE: grooves(b, cm, top, "core_bottom")
    return b

def selectric(machine, cfg):
    m = load(machine, cfg); import spherical_machine as s
    b = Bench()
    assert s.Detent_Skirt_Clock_Offset == 0
    b.params(ball_d=s.Sphere_OD, top_flat=s.Top_Flat_To_Center, top_thick=s.Top_Flat_Thickness, top_chamfer=s.Top_Chamfer,
             inside_id=2 * s.Inside_R, boss_od=2 * s.Boss_R, boss_clearance=s.Boss_Clearance, boss_step=s.Boss_Step,
             boss_base=s.Boss_To_Center - s.Snoot_Droop_Compensation, droop=s.Snoot_Droop_Compensation, boss_z="boss_base + droop",
             shaft_id=s.Shaft_ID, skirt_top_d=s.Skirt_Top_OD, skirt_bottom_d=s.Skirt_Bottom_OD, floor_z=s.Floor,
             skirt_top_z="sqrt(ball_d*ball_d - skirt_top_d*skirt_top_d)/2", notch_w=s.Drive_Notch_Width, notch_h=s.Drive_Notch_Height,
             detent_r=s.Detent_Valley_To_Center, arrow_r=s.Del_Base_From_Centre, arrow_depth=s.Del_Depth, roof_r="1 mm")
    b.param("notch_a", deg(s.Drive_Notch_Theta), "deg")
    kw = {}; op = b.op("new", kw); b.add("solid.sphere", diameter="ball_d", operation=op, name="Ball", **kw)
    b.cone("Skirt", "skirt_bottom_d", "skirt_top_d", "floor_z - skirt_top_z", ("0", "0", "-floor_z"), operation="join")
    b.cyl("Below the skirt", "ball_d + 4 mm", "ball_d", ("0", "0", "-floor_z - ball_d"))   # the ball's own bottom
    b.cyl("Top flat", "ball_d + 4 mm", "10 mm", ("0", "0", "top_flat"))
    b.cyl("Shaft hole", "shaft_id", "40 mm", ("0", "0", "-20 mm"))
    b.cone("Top chamfer", "shaft_id", "shaft_id + 2*top_chamfer", "top_chamfer", ("0", "0", "top_flat - top_chamfer"))
    b.cyl("Inside", "inside_id", "20 mm + boss_z", ("0", "0", "-20 mm"))
    ri, rb, h = "inside_id/2", "boss_od/2 + boss_step", "boss_z + boss_clearance"
    b.sketch("XZ", "Roof hollow profile")                     # hull of 3 roof circles and the wall's foot
    b.hull("roof", [(rb, "0 mm", None), (ri, "0 mm", None), (f"{ri} - roof_r", h, "roof_r"),
                    (f"({ri} + {rb})/2", "top_flat - top_thick - roof_r", "roof_r"), (f"{rb} + roof_r", h, "roof_r")],
           lambda r, z: [r, neg(z)])
    b.end(); b.add("solid.revolve", axis="Z", operation="cut", name="Roof hollow")
    assert s.Boss_Step == 0, "stepped boss: not modelled"
    x0, x1, w = "shaft_id/2 - 0.5 mm", "shaft_id/2 + 3.5 mm", "notch_w/2"
    b.sketch("XY", "Drive notch outline", "boss_z - 0.001 mm")
    b.poly([[f"({x})*cos(notch_a) - ({y})*sin(notch_a)", f"({x})*sin(notch_a) + ({y})*cos(notch_a)"] for x, y in
            ((x0, "-" + w), (x1, "-" + w), (x1, w), (x0, w))])
    b.end(); b.extrude("Drive notch", "notch_h + droop + 0.001 mm")
    b.sketch("YZ", "Detent tooth outline"); sy = f"{s.Chars_Per_Row_Reference / s.Chars_Per_Row:.8g}"
    b.poly([[f"detent_r + ({y} mm)*{sy}", f"-floor_z + ({z} mm)"] for z, y in ((-.01, 1.9), (0, 1.9), (2.2, .4), (3.2, .14), (3.2, -.14), (2.2, -.4), (0, -1.9), (-.01, -1.9))])
    b.end(); b.extrude("Detent tooth", "30 mm"); b.ring("Detent tooth", s.Chars_Per_Row, "Detent teeth")
    if s.Arrow:
        b.sketch("XY", "Arrow outline", "top_flat - arrow_depth")
        b.poly([["arrow_r + 3.4 mm", "0"], ["arrow_r + 0.4 mm", "1.3 mm"], ["arrow_r + 0.4 mm", "-1.3 mm"]]); b.end()
        b.extrude("Arrow", "arrow_depth + 1 mm")
    return b

def mignon(machine, cfg):
    m = load(machine, cfg); b = Bench(); h = "body_h"
    b.params(element_d=m.Element_Diameter, element_h=m.Element_Height, boss_h=m.Cylinder_Top_Height_Offset, boss_chamfer=m.Cylinder_Top_Chamfer,
             boss_d=m.Cylinder_Top_Diameter, shaft_top_d=m.Cylinder_Top_Shaft_Diameter, shaft_bottom_d=m.Cylinder_Bottom_Shaft_Diameter,
             pin_h=m.Pin_Height, pin_w=m.Pin_Width, pin_depth=m.Pin_Depth, body_h="element_h - boss_h")
    b.sketch("XY", "Body outline")
    if m.Cylinder_Shape == 0: b.poly([[f"element_d/2*cos({deg(15 + 30 * k)})", f"element_d/2*sin({deg(15 + 30 * k)})"] for k in range(12)])
    else: b.circle(["0", "0"], "element_d")
    b.end(); b.extrude("Body", h)
    b.cyl("Top boss", "boss_d", "boss_h", ("0", "0", h), operation="join")
    b.cone("Boss chamfer", "boss_d + 2*boss_chamfer", "boss_d", "boss_chamfer", ("0", "0", h), operation="join")
    b.cyl("Shaft bore", "shaft_top_d", "element_h + 2 mm", ("0", "0", "-1 mm"))
    b.revolve("Hollow", [("0", "-0.001 mm"), ("shaft_bottom_d/2", "-0.001 mm"), ("shaft_bottom_d/2", h + " - 4 mm"), ("shaft_top_d/2 - 0.001 mm", h), ("0", h)])
    b.sketch("YZ", "Alignment slot outline")
    b.poly([["-pin_w/2", "0"], ["pin_w/2", "0"], ["pin_w/2", "pin_h - pin_w/2"], ["-pin_w/2", "pin_h - pin_w/2"]])
    b.circle(["0", "0"], "pin_w"); b.circle(["0", "pin_h - pin_w/2"], "pin_w"); b.end()
    b.extrude("Alignment slot", "shaft_bottom_d/2 + pin_depth" + (" + 5 mm" if m.Pin_Through else ""))
    return b

def helios(machine, cfg):
    m = load(machine, cfg); import cylinder_machine as cm
    assert m.Element_Clip_Angle == 180, "clip angle: only 180 modelled"
    b = Bench()
    b.params(element_d=m.Element_Diameter, element_h=m.Element_Height, shaft_d=m.Shaft_Diameter, shell=m.Element_Shell_Thickness, inside_r=m.Element_Inside_Radius,
             clip_h=m.Element_Clip_Height, clip_d=m.Element_Clip_Diameter, wire_d=m.Element_Wire_Diameter, clip_bite=m.Element_Clip_Bite,
             pin_x=m.Element_Square_Hole_Position, pin_w=m.Element_Square_Hole_Width, pin_l=m.Element_Square_Hole_Length,
             indicator_x=m.Element_Indicator_Hole_Position, indicator_d=m.Element_Indicator_Hole_Diameter, core_bottom=m.Core_Bottom_Offset)
    b.cyl("Body", "element_d", "element_h")
    x0, x1, y0, y1 = "shaft_d/2 + shell + inside_r", "element_d/2 - shell - inside_r", "shell + inside_r", "element_h - shell - inside_r"
    b.sketch("XZ", "Hollow profile")
    b.hull("hollow", [(x0, y0, "inside_r"), (x1, y0, "inside_r"), (x1, y1 + " - 0.5 mm", "inside_r"), (f"({x0} + {x1})/2", y1, "inside_r"),
                      (x0, y1 + " - 0.5 mm", "inside_r")], lambda r, z: [r, neg(z)])
    b.end(); b.add("solid.revolve", axis="Z", operation="cut", name="Hollow")
    b.cyl("Indicator hole", "indicator_d", "6 mm", ("indicator_x", "0", "element_h - shell/2 - 3 mm"))
    b.cyl("Clip collar", "clip_d", "clip_h", ("0", "0", "element_h"), operation="join")
    b.sketch("XY", "Drive pin outline", "-1 mm")
    b.poly([["-pin_x - pin_l/2", "-pin_w/2"], ["-pin_x + pin_l/2", "-pin_w/2"], ["-pin_x + pin_l/2", "pin_w/2"], ["-pin_x - pin_l/2", "pin_w/2"]]); b.end()
    b.extrude("Drive pin hole", "shell/2 + 6 mm")
    b.param("wire_y", "shaft_d/2 + wire_d/2 - clip_bite"); b.param("wire_z", "element_h + wire_d/2")
    core(b, cm, "element_h + clip_h", "element_h", "core_bottom")
    b.sketch("YZ", "Clip wire outline")                       # v4 turns the 5 mm funnel by element_clip_angle about the wire
    b.hull("wire", [("wire_y", "wire_z", "wire_d/2"), ("wire_y + 5 mm", "wire_z + 0.5 mm", "wire_d/2 + 0.5 mm")])
    b.end(); b.extrude("Clip wire groove", "8 mm", direction="symmetric")
    if cm.DEFAULT_RENDER_CORE_GROOVE: grooves(b, cm, "element_h + clip_h", "core_bottom")
    return b

def bennett(machine, cfg):
    m = load(machine, cfg); import cylinder_machine as cm
    assert not m.Generate_Support
    b = Bench()
    b.params(element_d=m.Element_Diameter, element_h=m.Element_Height, shaft_d=m.Shaft_Diameter, shell=m.Shell_Size, sink_d=m.Countersink_Diameter,
             top_sink=m.Top_Countersink_Depth, bottom_sink=m.Bottom_Countersink_Depth, pin_d=m.Element_Positioner_Pin_Diameter,
             pin_r=m.Element_Positioner_Pin_Radius, indicator_d=m.Indicator_Diameter, speed_hole_d=m.Speed_Hole_Diameter, speed_hole_r=m.Speed_Hole_Radius,
             hole_d=m.Alignment_Hole_Diameter, hole_depth=m.Alignment_Hole_Depth, hole_chamfer=m.Alignment_Hole_Chamfer)
    top = "element_h - top_sink"
    b.cyl("Body", "element_d", "element_h")
    b.cyl("Top countersink", "sink_d", "top_sink + 1 mm", ("0", "0", top)); b.cyl("Bottom countersink", "sink_d", "bottom_sink + 1 mm", ("0", "0", "-1 mm"))
    b.params(top_relief=m.TOP_RELIEF)
    core(b, cm, top, f"{top} - top_relief", "bottom_sink")
    xs = ["shaft_d/2 + shell + core_sec_offset", "shaft_d/2 + shell + core_sec_offset + 1 mm", None, "element_d/2 - shell - 1 mm", "element_d/2 - shell"]
    f, r = "bottom_sink + shell", f"{top} - shell"
    b.param("roof_drop", f"(sink_d/2 - ({xs[0]}))/(sink_d/2)*1 mm")   # roof slopes 1 mm over the countersink's radius
    b.revolve("Hollow", [(xs[0], f + " + 1.5 mm"), (xs[0], r + " - 1 mm - roof_drop"), (xs[1], r + " - roof_drop"), (xs[3], r), (xs[4], r + " - 1 mm"),
                         (xs[4], f + " + 1.5 mm"), (xs[3], f + " + 0.5 mm"), (f"(({xs[4]}) + ({xs[0]}))/2", f), (xs[1], f + " + 0.5 mm")])
    for k, y in enumerate(("pin_r", "-pin_r"), 1):
        b.cyl(f"Positioner pin hole {k}", "pin_d", "element_h + 2 mm", ("0", y, "-1 mm"))
        b.cone(f"Positioner pin mouth {k}", "pin_d + 1 mm", "pin_d", "2 mm", ("0", y, r + " - 2.001 mm"))
    q = m.Speed_Hole_Quantity; b.sketch("XY", "Speed hole centres", "-1 mm")
    for k in range(q): b.circle([f"speed_hole_r*cos({deg((k + .5) * 360 / q)})", f"speed_hole_r*sin({deg((k + .5) * 360 / q)})"], "speed_hole_d")
    b.end(); b.extrude("Speed holes", "element_h + 2 mm")
    b.cyl("Indicator hole", "indicator_d", "5 mm", ("element_d/2 - shell - indicator_d/2", "0", r + " - 1.001 mm"))
    # alignment holes: round-bottomed bore, mouth widened sideways by a loft from an ellipse outside the surface.
    # The mouth is 0.01 mm lower than the bore and reaches past both its ends: SolidCraft cannot cut along a shared or touching edge
    n = len(m.PLACEMENT_MAP); t = np.radians(.5 * m.LATITUDE_INT); c, si = float(np.cos(t)), float(np.sin(t)); C, S = f"{c:.10f}", f"{si:.10f}"
    b.param("hole_ball_r", "element_d/2 - hole_depth + hole_d/2")
    for k, zh in enumerate(m.Alignment_Hole, 1):
        zp = b.param(f"hole_z{k}", mm(zh))
        b.add("sketch.create", plane={"origin": ["0", "0", zp], "x_dir": [c, si, 0], "y_dir": [0, 0, 1]}, name=f"Alignment hole outline {k}")
        b.add("sketch.arc.center_point", center=["hole_ball_r", "0"], start=["hole_ball_r", "hole_d/2"], end=["hole_ball_r - hole_d/2", "0"])
        b.poly([["hole_ball_r - hole_d/2", "0"], ["element_d/2 + 1 mm", "0"], ["element_d/2 + 1 mm", "hole_d/2"], ["hole_ball_r", "hole_d/2"]], closed=False); b.end()
        b.add("solid.revolve", axis={"origin": ["0", "0", zp], "dir": [c, si, 0]}, operation="cut", name=f"Alignment hole {k}")
        b.ring(f"Alignment hole {k}", n, f"Alignment holes {k}")
        for lab, rad, wide in (("in", "element_d/2 - hole_chamfer - 0.1 mm", "hole_d/2 - 0.1 mm"), ("out", "element_d/2 + hole_chamfer", "hole_d/2 + 2*hole_chamfer")):
            b.add("sketch.create", plane={"origin": [f"({rad})*{C}", f"({rad})*{S}", zp], "x_dir": [-si, c, 0], "y_dir": [0, 0, 1]}, name=f"Mouth {lab} {k}")
            tall = "hole_d/2 - 0.005 mm"
            if lab == "out": b.add("sketch.ellipse", center=["0", "0"], major=[wide, "0"], minor_radius=tall)
            else: b.add("sketch.ellipse", center=["0", "0"], major=["0", tall], minor_radius=wide)
            b.end()
        b.add("solid.loft", sections=[{"sketch": f"Mouth in {k}"}, {"sketch": f"Mouth out {k}"}], operation="cut", name=f"Alignment hole mouth {k}")
        b.ring(f"Alignment hole mouth {k}", n, f"Alignment hole mouths {k}")
    if cm.DEFAULT_RENDER_CORE_GROOVE:                         # kept inside the bore, clear of the bottom chamfer
        b.params(groove_lip=m.GROOVE_LIP)
        grooves(b, cm, top, "bottom_sink", "bottom_sink + core_chamfer + groove_lip", f"{top} - top_relief")
    return b

def hammond(machine, cfg):
    m = load(machine, cfg); b = Bench()
    assert not m.Groove, "grooved shuttle: not modelled"
    b.params(shuttle_r=m.Shuttle_Arc_Radius, thickness=m.Shuttle_Thickness, shuttle_h=m.Shuttle_Height, rib_plane=m.Shuttle_Rib_Plane,
             rib_t=m.Shuttle_Rib_Thickness, rib_w=m.Shuttle_Rib_Width, hole_x=m.Shuttle_Square_Hole_Offset, hole_w=m.Shuttle_Square_Hole_Width,
             hole_l=m.Shuttle_Square_Hole_Length, hole_r=m.Shuttle_Square_Hole_Radius, pad_h=m.Shuttle_Pin_Support_Height,
             pad_w=m.Shuttle_Pin_Support_Base_Width, pad_l=m.Shuttle_Pin_Support_Base_Length, pad_x=m.Shuttle_Pin_Support_Height_Offset,
             anvil_id=m.Anvil_ID, hump=m.Shuttle_Rib_Hump_Distance, hump_r=m.Shuttle_Rib_Circle, neck_r=m.Shuttle_Rib_Circle_Radius,
             clearance=m.Rib_Fillet_Resin_Clearance, taper_step=m.Shuttle_Taper_Step)
    b.param("half_a", deg(16 * m.Angle_Pitch), "deg"); b.param("taper_a", deg(m.Shuttle_Taper), "deg")
    b.params(rib_z="shuttle_h - rib_plane - rib_t", chord_x="shuttle_r*cos(half_a)", hump_x="chord_x + hump_r + hump")
    # rib first (2D: ring band + central hump + two necks), trimmed to the shuttle's angle, then the pin boss
    b.cyl("Rib ring", "2*shuttle_r + 0.002 mm", "rib_t", ("0", "0", "rib_z"))
    b.cyl("Rib ring inside", "2*(shuttle_r - rib_w)", "rib_t + 2 mm", ("0", "0", "rib_z - 1 mm"))
    b.sketch("XY", "Rib hump outline", "rib_z")
    b.circle(["hump_x", "0"], "2*hump_r"); b.end()
    b.add("solid.extrude", distance="rib_t", operation="new", name="Rib hump", body_name="Hump")
    b.cyl_on("Rib hump trim", "2*shuttle_r", "rib_t", ("0", "0", "rib_z"), "Hump")
    b.add("solid.combine", target="Element", tools=["Hump"], operation="join", name="Rib + hump")
    q = "(shuttle_r - neck_r - rib_w)"
    b.params(neck_x=f"(hump_x*hump_x + {q}*{q} - (neck_r + hump_r)*(neck_r + hump_r))/(2*hump_x)")
    b.params(neck_y=f"sqrt({q}*{q} - neck_x*neck_x)")
    b.param("neck_a", "atan2(neck_x, neck_y)", "deg"); b.param("neck_b", "atan2(hump_x - neck_x, neck_y)", "deg")
    p1 = ("shuttle_r*sin(neck_a)", "shuttle_r*cos(neck_a) - clearance"); p2 = ("neck_x + neck_r*sin(neck_b)", "neck_y - neck_r*cos(neck_b)")
    for n, sg in ((1, ""), (2, "-")):
        s = lambda v: f"{sg}({v})"
        b.sketch("XY", f"Rib neck {n} outline", "rib_z")
        b.poly([["neck_x", s("neck_y")], [p1[0], s(p1[1])], ["30 mm", s("20 mm")], [f"sqrt(shuttle_r*shuttle_r - ({p2[1]})*({p2[1]}))", s(p2[1])], [p2[0], s(p2[1])]]); b.end()
        b.add("solid.extrude", distance="rib_t", operation="new", name=f"Rib neck {n}", body_name=f"Neck {n}")
        b.add("solid.cylinder", diameter="2*neck_r", height="rib_t + 2 mm", base=["neck_x", s("neck_y"), "rib_z - 1 mm"], operation="cut", targets=[f"Neck {n}"], name=f"Rib neck {n} round")
        b.add("solid.combine", target="Element", tools=[f"Neck {n}"], operation="join", name=f"Rib + neck {n}")
    b.sketch("XY", "Rib chord outline", "rib_z - 1 mm")      # the rib stops at the straight chord between the shuttle's ends
    b.poly([["-2*shuttle_r", "-2*shuttle_r"], ["chord_x", "-2*shuttle_r"], ["chord_x", "2*shuttle_r"], ["-2*shuttle_r", "2*shuttle_r"]]); b.end()
    b.extrude("Rib chord", "rib_t + 2 mm")
    # shell
    b.sketch("XY", "Shell outline"); b.circle(["0", "0"], "2*(shuttle_r + thickness)"); b.circle(["0", "0"], "2*shuttle_r"); b.end()
    b.add("solid.extrude", distance="shuttle_h", operation="new", name="Shell", body_name="Shell")
    b.sketch("XY", "Shell ends outline", "-1 mm")
    b.poly([["0", "0"], ["3*shuttle_r*cos(half_a)", "3*shuttle_r*sin(half_a)"], ["-3*shuttle_r", "3*shuttle_r"], ["-3*shuttle_r", "-3*shuttle_r"],
            ["3*shuttle_r*cos(half_a)", "-3*shuttle_r*sin(half_a)"]]); b.end()
    b.add("solid.extrude", distance="shuttle_h + 2 mm", operation="cut", targets=["Shell"], name="Shell ends")
    # drive pin boss: one tapered pad on each side of the rib (hull of a base and a tip rectangle)
    b.param("pin_x", "shuttle_r - hole_x")
    def rrect(name, z, x0, w, l):
        b.sketch("XY", name, z); r = "hole_r"; y0 = f"-({w})/2"
        b.hull(name.lower().replace(" ", "_"), [(f"{x0} + {r}", f"{y0} + {r}", r), (f"{x0} + ({l}) - {r}", f"{y0} + {r}", r), (f"{x0} + ({l}) - {r}", f"({w})/2 - {r}", r), (f"{x0} + {r}", f"({w})/2 - {r}", r)]); b.end()
    base_x = "pin_x - pad_l/2 + hole_l/2 + pad_x"
    for n, z0, z1 in ((1, "rib_z + rib_t", "rib_z + rib_t + pad_h"), (2, "rib_z", "rib_z - pad_h")):
        rrect(f"Pad {n} base", z0, base_x, "pad_w", "pad_l"); rrect(f"Pad {n} tip", z1, "pin_x", "hole_w", "hole_l")
        b.add("solid.loft", sections=[{"sketch": f"Pad {n} base"}, {"sketch": f"Pad {n} tip"}], operation="new", name=f"Pad {n}", body_name=f"Pad {n}")
        b.sketch("XY", f"Pad {n} clearance", "-20 mm"); b.circle(["0", "0"], "anvil_id + 0.6 mm"); b.circle(["0", "0"], "anvil_id + 10 mm"); b.end()
        b.add("solid.extrude", distance="60 mm", operation="cut", targets=[f"Pad {n}"], name=f"Pad {n} anvil clearance")
    b.add("solid.combine", target="Element", tools=["Pad 1", "Pad 2"], operation="join", name="Rib + pads")
    rrect("Pin hole outline", "-1 mm", "pin_x", "hole_w", "hole_l"); b.extrude("Pin hole", "shuttle_h + 2 mm")
    b.add("solid.combine", target="Element", tools=["Shell"], operation="join", name="Shuttle")
    # end tapers above and below the rib
    ri = "(shuttle_r - 0.001 mm)"; ro = "(shuttle_r + taper_step)"
    for n, z0, h in ((1, "-1 mm", "1 mm + rib_z"), (2, "shuttle_h - rib_plane", "10 mm")):
        for k, sg in enumerate(("", "-"), 1):
            b.sketch("XY", f"End taper {n}{k} outline", z0)
            b.poly([[f"{ri}*cos(half_a - taper_a)", f"{sg}{ri}*sin(half_a - taper_a)"], [f"{ro}*cos(half_a + 0.001 deg)", f"{sg}{ro}*sin(half_a + 0.001 deg)"],
                    [f"{ri}*cos(half_a + 0.05 deg)", f"{sg}{ri}*sin(half_a + 0.05 deg)"]]); b.end()
            b.extrude(f"End taper {n}{k}", h)
    return b

def hammond_split(machine, cfg):
    """One half: hammond_split_left / hammond_split_right (v4's side 0 / 1). The right half is modelled left-handed, then mirrored.
    v4's convex hulls in Rib() become a turned web plus a loft at its end; web angles are numbers, not parameters."""
    side = 0 if machine.endswith("left") else 1
    m = load("hammond_split", cfg); b = Bench()
    b.params(arc_d=m.Arc_OD, arc_t=m.Arc_Thickness, arc_h=m.Arc_Height, arc_z=m.Arc_Height_Offset, hub_d=m.Folder_OD, hub_h=m.Folder_Thickness,
             tube_d=m.Tube_OD[side], tube_chamfer=m.Tube_Chamfer, hinge_out=m.Folder_ID[0], hinge_in=m.Folder_ID[1], squash=m.Folder_Squash_Clearance,
             half_h="(hub_h - squash)/2", pin_d=m.Pin_ID, pin_r=m.Pin_Radial, pin_chamfer=m.Pin_ID_Chamfer, finger_t=m.Finger_Thickness,
             spoke_w=m.Spoke_Thickness, spoke_h=m.Spoke_Height, spoke_chamfer=m.Spoke_Chamfer, web_d=m.Rib_OD, web_r=m.Rib_Radius,
             glue_r=m.Folder_Glue_Groove_R, glue_depth=m.Folder_Glue_Groove_Depth, glue_hole_d="0.8 mm", mid="hub_h/2")
    for k, v in (("arc_end", m.Arc_End), ("spoke_a", m.Folder_Degree_Offset), ("spoke_span", m.Spoke_Extent), ("hinge_a0", m.Folder_Arc_Start),
                 ("hinge_a1", m.Folder_Arc_End), ("pin_a1", m.Pin_Theta[0]), ("pin_a2", m.Pin_Theta[1])): b.param(k, deg(v), "deg")
    b.cyl("Hub", "hub_d", "hub_h")
    # type arc
    b.sketch("XY", "Arc outline", "arc_z"); b.circle(["0", "0"], "arc_d"); b.circle(["0", "0"], "arc_d - 2*arc_t"); b.end()
    b.add("solid.extrude", distance="arc_h", operation="new", name="Arc", body_name="Arc")
    b.sketch("XY", "Arc sector", "arc_z - 1 mm"); b.poly([["0", "0"], ["2*arc_d", "0"], ["2*arc_d*cos(arc_end)", "2*arc_d*sin(arc_end)"]]); b.end()
    b.add("solid.extrude", distance="arc_h + 2 mm", operation="intersect", targets=["Arc"], name="Arc span")
    # spokes: oval bars, flared where they meet the arc; made along X, copied round, then turned into place
    end = "arc_d/2 - arc_t"
    def oval(name, x, grow=""):
        b.sketch("YZ", name, x); b.add("sketch.ellipse", center=["0", "mid"], major=["0", f"mid + spoke_h/2{grow}"], minor_radius=f"spoke_w/2{grow}"); b.end()
    oval("Spoke section", "0 mm")
    b.add("solid.extrude", distance=end + " + 0.05 mm", operation="new", name="Spoke", body_name="Spoke")
    oval("Flare start", end + " - spoke_chamfer"); oval("Flare end", end + " + 0.001 mm", " + spoke_chamfer")
    b.add("solid.loft", sections=[{"sketch": "Flare start"}, {"sketch": "Flare end"}], operation="new", name="Spoke flare", body_name="Flare")
    b.add("solid.combine", target="Spoke", tools=["Flare"], operation="join", name="Spoke + flare")
    b.add("solid.pattern.circular", bodies=["Spoke"], axis="Z", count=m.Spoke_Count, angle="spoke_span", name="Spokes")
    sp_names = ["Spoke"] + [f"Spoke ({k})" for k in range(2, m.Spoke_Count + 1)]
    b.add("solid.move", bodies=sp_names, axis=[0, 0, 1], origin=["0", "0", "0"], angle="spoke_a", name="Spokes to angle")
    # webs. radial(): sketch in the upright plane through the axis at an angle; x = radius, y = height.
    # A revolve runs along the sketch normal, which points back towards angle 0, so profiles sit at the far end
    def radial(name, a):
        t = np.radians(a); b.add("sketch.create", plane={"origin": [0, 0, 0], "x_dir": [float(np.cos(t)), float(np.sin(t)), 0], "y_dir": [0, 0, 1]}, name=name)
    A0 = m.Folder_Degree_Offset - 2.5; A1 = A0 + m.Spoke_Extent + 5; S0 = m.Folder_Degree_Offset; S1 = S0 + m.Spoke_Extent
    rc, ri = "(web_d/2 - web_r)", "(hub_d/2 - 2 mm)"          # tube centres: outer bead web_r, inner bead 2 mm
    b.param("lean", f"asin((2 mm - web_r)/({rc} - {ri}))", "deg")
    def flat_web(c=rc, rr="web_r", lean="lean", inset=""):
        """Outline of the web in one radial plane: hub side straight, outer edge a bead of radius rr centred at c."""
        tx, ty = f"{c} + ({rr})*sin({lean})", f"({rr})*cos({lean})"; ix, iy = f"{ri} + 2 mm*sin(lean){inset}", "2 mm*cos(lean)"
        b.add("sketch.arc.center_point", center=[c, "mid"], start=[tx, f"mid - {ty}"], end=[tx, f"mid + {ty}"])
        b.poly([[tx, f"mid + {ty}"], [ix, f"mid + {iy}"], [ix, f"mid - {iy}"], [tx, f"mid - {ty}"]], closed=False)
    radial("Flat web profile", A1); flat_web(); b.end()
    b.add("solid.revolve", axis="Z", angle="spoke_span + 5 deg", operation="new", name="Flat web", body_name="Flat web")
    radial("Flat web end", A1); flat_web(); b.end()
    tan = A1 + float(np.degrees(np.arccos((m.Folder_OD / 2) / (m.Rib_OD / 2))))    # where the web's edge touches the hub
    # the tail: v4's hull from the web's end to the hub, a curved fan, in STEPS flat panels
    STEPS, prev, tails = 4, "Flat web end", []
    for k in range(1, STEPS + 1):
        a = A1 + (tan - A1) * k / STEPS; name = f"Flat web tail {k}"; radial(name + " section", a)
        if k == STEPS: flat_web(ri, "2 mm", inset=" - 1 mm")
        else:                                                # the bead on the straight line from the web's end to the hub's bead
            u, v = (f"{x:.9f}" for x in (np.sin(np.radians(a - A1)), np.sin(np.radians(tan - a))))
            w = b.param(f"tail_s{k}", f"{rc}*{u}/({rc}*{u} + {ri}*{v})", ""); ro, h2 = "(web_d/2)", "(hub_d/2)"
            c = b.param(f"tail_c{k}", f"{ro}*{h2}*{np.sin(np.radians(tan - A1)):.9f}/({ro}*{u} + {h2}*{v}) - web_r - (2 mm - web_r)*{w}")
            flat_web(c, f"web_r + (2 mm - web_r)*{w}", b.param(f"tail_lean{k}", f"asin((2 mm - web_r)*(1 - {w})/({c} - {ri}))", "deg"))
        b.end(); b.add("solid.loft", sections=[{"sketch": prev}, {"sketch": name + " section"}], operation="new", name=name, body_name=name)
        prev = name + " section"; tails.append(name)
    def ridge(): b.poly([["hub_d/2 - 1 mm", "mid - spoke_h/2"], ["hub_d/2", "mid - spoke_h/2"], ["hub_d/2 + mid", "mid"], ["hub_d/2", "mid + spoke_h/2"], ["hub_d/2 - 1 mm", "mid + spoke_h/2"]])
    radial("Ridge profile", S1); ridge(); b.end()
    b.add("solid.revolve", axis="Z", angle="spoke_span", operation="new", name="Ridge", body_name="Ridge")
    radial("Ridge end", S1); b.poly([["hub_d/2", "mid - spoke_h/2"], ["hub_d/2 + mid", "mid"], ["hub_d/2", "mid + spoke_h/2"]]); b.end()
    b.sketch("XZ", "Ridge foot", "hub_d/2"); b.poly([["0", "-(mid - 1.5 mm)"], ["-1.5 mm", "-mid"], ["0", "-(mid + 1.5 mm)"]]); b.end()
    b.add("solid.loft", sections=[{"sketch": "Ridge end"}, {"sketch": "Ridge foot"}], operation="new", name="Ridge tail", body_name="Ridge tail")
    parts = ["Arc"] + sp_names + ["Flat web", *tails, "Ridge", "Ridge tail"]
    b.add("solid.combine", target="Element", tools=parts, operation="join", name="Body")
    # hinge: the hub keeps only its half of the height inside the other half's ring
    if side == 0: b.cyl("Hinge ring clearance", "hinge_out", "15 mm", ("0", "0", "half_h"))
    else: b.cyl("Hinge ring clearance", "hinge_out", "half_h + squash + 1 mm", ("0", "0", "-1 mm"))
    b.sketch("XY", "Hinge opening outline", "-5 mm")
    b.poly([["30 mm*cos(hinge_a0)", "30 mm*sin(hinge_a0)"], ["0", "0"], ["30 mm*cos(hinge_a1)", "30 mm*sin(hinge_a1)"], ["-30 mm", "30 mm"], ["-30 mm", "-30 mm"], ["30 mm", "-30 mm"]]); b.end()
    b.add("solid.extrude", distance="25 mm", operation="new", name="Hinge opening", body_name="Opening")
    b.add("solid.cylinder", diameter="hinge_in", height="40 mm", base=["0", "0", "-20 mm"], operation="cut", targets=["Opening"], name="Hinge opening ring")
    b.add("solid.combine", target="Element", tools=["Opening"], operation="cut", name="Hinge opening cut")
    b.cyl("Tube hole", "tube_d", "27 mm", ("0", "0", "-1 mm"))
    z0 = "0 mm" if side == 0 else "half_h + squash"
    b.cone("Tube mouth lower", "tube_d + 2*tube_chamfer", "tube_d", "tube_chamfer", ("0", "0", z0)); b.cone("Tube mouth upper", "tube_d", "tube_d + 2*tube_chamfer", "tube_chamfer", ("0", "0", f"{z0} + half_h - tube_chamfer"))
    b.sketch("XY", "Finger slot outline", "-10 mm"); b.poly([["arc_d/2 - 5 mm", "-finger_t/2"], ["arc_d/2 + 5 mm", "-finger_t/2"], ["arc_d/2 + 5 mm", "finger_t/2"], ["arc_d/2 - 5 mm", "finger_t/2"]]); b.end()
    b.extrude("Finger slot", "40 mm")
    for k in (1, 2):
        c = (f"pin_r*cos(pin_a{k})", f"pin_r*sin(pin_a{k})")
        b.cyl(f"Pin hole {k}", "pin_d", "22 mm", (*c, "-1 mm")); b.cone(f"Pin mouth bottom {k}", "pin_d + 2*pin_chamfer", "pin_d", "pin_chamfer", (*c, "0"))
        b.cone(f"Pin mouth top {k}", "pin_d", "pin_d + 2*pin_chamfer", "pin_chamfer", (*c, "hub_h - pin_chamfer"))
    zg = b.param("glue_z", "half_h/2" if side == 0 else "hub_h - half_h/2")
    ph = m.Folder_Arc_Start - (360 - m.Folder_Arc) / 2 + 90
    b.add("solid.torus", major="tube_d/2 - glue_r + glue_depth", minor="glue_r", center=["0", "0", zg], operation="cut", name="Glue groove")
    for k in (0, 1):
        t = np.radians(ph + 180 * k); d = [float(np.cos(t)), float(np.sin(t)), 0]; at = lambda r: (f"({r})*{d[0]:.10f}", f"({r})*{d[1]:.10f}", zg)
        b.cyl(f"Glue hole {k + 1}", "glue_hole_d", "hinge_in/2 + 0.2 mm", ("0", "0", zg), axis=d)
        b.cone(f"Glue mouth {k + 1}", "glue_hole_d", "glue_hole_d + 2*pin_chamfer", "1 mm", at("hinge_in/2 - 1 mm"), axis=d)
    if side:
        b.add("solid.mirror", bodies=["Element"], plane="XZ", name="Mirror to the right half"); b.add("solid.remove", bodies=["Element"], name="Drop the left-handed original")
    return b

BUILD = {"blickensderfer": cylinder, "postal": cylinder, "selectric12": selectric, "selectric3": selectric, "selectric_composer": selectric,
         "mignon": mignon, "helios": helios, "bennett": bennett, "hammond": hammond,
         "hammond_split_left": hammond_split, "hammond_split_right": hammond_split}
if __name__ == "__main__":
    name = sys.argv[1]; cfg = sys.argv[2] if len(sys.argv) > 2 else None
    BUILD[name](name, cfg).write(name)
