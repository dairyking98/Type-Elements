"""Shared helpers for the SolidCraft design-bench builders (see README.md).

Everything is written as SolidCraft expressions over named parameters, using v4's own formulas, so a
size changed in SolidCraft moves the model the way v4 would."""
import json, os, sys, contextlib, io
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); V4 = os.path.normpath(os.path.join(HERE, "..", "v4"))
sys.path[:0] = [V4, os.path.join(V4, "lib")]
os.chdir(V4)
E = 0.01                                                    # overlap epsilon, mm

def load(machine, cfg=None):
    """v4's module for a machine, configured from its master config."""
    import generate
    cfg = os.path.abspath(cfg) if cfg else f"config/{machine}.yaml"
    m = generate._load_machine(cfg); m.configure(cfg)
    return m

def mm(v): return f"{float(v):.6g} mm"
def deg(v): return f"{float(v):.6g} deg"
def neg(s): return f"-({s})"

class Bench:
    def __init__(self): self.cmds, self.names, self.first = [], set(), True
    def add(self, command, **params): self.cmds.append({"command": command, "params": params})
    def param(self, name, expr, unit=None):
        assert name not in self.names, name
        self.names.add(name); p = {"name": name, "expression": expr}
        if unit is not None: p["unit"] = unit
        self.add("parameters.add", **p); return name
    def params(self, **kw):
        for k, v in kw.items(): self.param(k, v if isinstance(v, str) else mm(v))
    def op(self, operation, kw):                            # the first solid makes the body
        if self.first: kw["body_name"] = "Element"; self.first = False; return "new"
        return operation
    # sketches ------------------------------------------------------------------
    def sketch(self, plane, name, offset=None): self.add("sketch.create", plane=plane, name=name, **({"offset": offset} if offset else {}))
    def poly(self, pts, closed=True): self.add("sketch.line", points=[list(p) for p in pts], closed=closed)
    def circle(self, c, d): self.add("sketch.circle.center", center=list(c), diameter=d)
    def end(self): self.add("sketch.finish")
    def extrude(self, name, distance, operation="cut", **kw):
        op = self.op(operation, kw); self.add("solid.extrude", distance=distance, operation=op, name=name, **kw)
    def revolve(self, name, pts=None, operation="cut", draw=None):
        """Turn a (radius, height) outline round Z. XZ sketch: y = -Z."""
        self.sketch("XZ", name + " profile")
        if pts: self.poly([[r, neg(z)] for r, z in pts])
        if draw: draw(lambda r, z: [r, neg(z)])
        self.end(); kw = {}; op = self.op(operation, kw)
        self.add("solid.revolve", axis="Z", operation=op, name=name, **kw)
    # solids --------------------------------------------------------------------
    def cyl(self, name, d, h, base=("0", "0", "0"), axis="Z", operation="cut"):
        kw = {}; op = self.op(operation, kw)
        self.add("solid.cylinder", diameter=d, height=h, base=list(base), axis=axis, operation=op, name=name, **kw)
    def cyl_on(self, name, d, h, base, body):               # keep only what is inside a cylinder
        self.add("solid.cylinder", diameter=d, height=h, base=list(base), operation="intersect", targets=[body], name=name)
    def cone(self, name, d1, d2, h, base=("0", "0", "0"), axis="Z", operation="cut"):
        kw = {}; op = self.op(operation, kw)
        self.add("solid.cone", diameter=d1, top_diameter=d2, height=h, base=list(base), axis=axis, operation=op, name=name, **kw)
    def ring(self, features, count, name, **kw):
        self.add("solid.pattern.circular", features=features if isinstance(features, list) else [features], axis="Z", count=count, name=name, **kw)
    # a hull: the tight outline round circles, given counter-clockwise as (x, y, radius); radius None = a corner
    def hull(self, key, circles, tr=lambda x, y: [x, y]):
        n = len(circles); pts = []
        for i, (x1, y1, r1) in enumerate(circles):
            x2, y2, r2 = circles[(i + 1) % n]
            if r1 is None and r2 is None: pts += [(x1, y1), (x2, y2)]; continue
            dx, dy, R1, R2 = f"(({x2}) - ({x1}))", f"(({y2}) - ({y1}))", r1 or "0 mm", r2 or "0 mm"
            a = self.param(f"{key}_a{i + 1}", f"atan2({dy}, {dx}) - " + ("90 deg" if R1 == R2 else
                           f"acos((({R1}) - ({R2}))/sqrt({dx}*{dx} + {dy}*{dy}))"), "deg")
            for x, y, r in ((x1, y1, r1), (x2, y2, r2)):
                pts.append((x, y) if r is None else (f"{x} + ({r})*cos({a})", f"{y} + ({r})*sin({a})"))
        out = [p for i, p in enumerate(pts) if p != pts[i - 1]]
        self.poly([tr(*p) for p in out])
        for x, y, r in circles:
            if r is not None: self.circle(tr(x, y), f"2*({r})")
    def write(self, machine):
        out = os.path.join(HERE, f"{machine}.json"); json.dump({"commands": self.cmds}, open(out, "w"), indent=1)
        print(f"{machine}: {len(self.cmds)} steps -> {out}")

def core(b, cm, top, taper_top, bottom, chamfer_top=True, bottom_face=None):
    """v4's shared shaft core (cylinder_machine Core, SecondaryCore, CoreChamfer, CoreEllipses, CoreGrooves).
    Needs parameter shaft_d; top/taper_top/bottom are expressions."""
    b.params(core_contact=cm.Core_Contact_Length, core_chamfer=cm.Core_Chamfer, groove_d=cm.Core_Groove_D,
             core_sec_offset=cm.Core_Secondary_ID_Offset, web_w=cm.Core_Web_Width, web_l=cm.Core_Web_Length)
    rs, r2 = "shaft_d/2", "shaft_d/2 + core_sec_offset"
    b.cyl("Core bore", "shaft_d", f"{top} + 2 mm", ("0", "0", "-1 mm"))
    pts = [("0", f"{bottom} + core_contact"), ("0", top), (r2, top)]
    if taper_top != top: pts.append((r2, taper_top))
    b.revolve("Core relief", pts + [(rs, f"{taper_top} - core_sec_offset"), (rs, f"{taper_top} - core_contact"),
              (r2, f"{taper_top} - core_contact - core_sec_offset"), (r2, f"{bottom} + core_contact + core_sec_offset"),
              (rs, f"{bottom} + core_contact")])
    if bottom_face:                                          # the top's opening mirrored: chamfer, widened stretch, bore
        rb = "shaft_d/2 + core_sec_offset/4"
        b.revolve("Core relief bottom", [("0", f"{bottom_face} - {E} mm"), (r2, f"{bottom_face} - {E} mm"), (r2, bottom),
                                         (rs, f"{bottom} + core_sec_offset"), ("0", f"{bottom} + core_sec_offset")])
        b.revolve("Core chamfer bottom", [("0", f"{bottom_face} - {E} mm"), (rb + " + core_chamfer", f"{bottom_face} - {E} mm"),
                                          (rb, f"{bottom_face} + core_chamfer"), ("0", f"{bottom_face} + core_chamfer")])
    else: b.revolve("Core chamfer bottom", [("0", f"{bottom} - {E} mm"), ("shaft_d/2 + core_chamfer", f"{bottom} - {E} mm"),
                                      (rs, f"{bottom} + core_chamfer"), ("0", f"{bottom} + core_chamfer")])
    if chamfer_top:
        rt = "shaft_d/2 + core_sec_offset/4"
        b.revolve("Core chamfer top", [("0", f"{top} + {E} mm"), (rt + " + core_chamfer", f"{top} + {E} mm"),
                                       (rt, f"{top} - core_chamfer"), ("0", f"{top} - core_chamfer")])
    # webs: slots through the core wall, radially out to 5 mm
    b.param("web_z", f"{bottom} + ({taper_top} - ({bottom}))/2 - web_l/2")
    b.sketch("YZ", "Core web outline")
    b.poly([["-web_w/2", "web_z + web_w/2"], ["web_w/2", "web_z + web_w/2"],
            ["web_w/2", "web_z + web_l - web_w/2"], ["-web_w/2", "web_z + web_l - web_w/2"]])
    b.circle(["0", "web_z + web_w/2"], "web_w"); b.circle(["0", "web_z + web_l - web_w/2"], "web_w")
    b.end(); b.extrude("Core web", "5 mm")
    if getattr(cm, "Roof_Vault", 0) and cm.Roof_Vault > 0:   # v4 lines them up with speed holes, off the roof webs' feet
        q = cm.Speed_Hole_Qty; at = {int(np.floor(n * q / cm.Core_Web_Qty + .5)) % q for n in range(cm.Core_Web_Qty)}
        b.ring("Core web", q, "Core webs", skip=[k + 1 for k in range(q) if k not in at])
    else: b.ring("Core web", cm.Core_Web_Qty, "Core webs")

def grooves(b, cm, top, bottom, start=None, end=None):
    """45-deg helical grooves in the bore, alternating hand. Last: they are the slowest cut. They run out through both
    end faces, or (start, end) stay between two heights, on the same helix."""
    half = cm.Core_Groove_Qty // 2
    full = f"({top} + {2*E} mm)"; turns = f"({top} - ({bottom}) + {2*E} mm)/(3.14159265358979*shaft_d)"
    low, tall = (f"-{E} mm", full) if start is None else (start, f"({end}) - ({start})")
    share = "" if start is None else f"*(({tall})/{full})"
    for hand, name in ((True, "Core groove A"), (False, "Core groove B")):
        b.add("solid.coil", diameter="shaft_d", section="circular", section_size="groove_d", section_position="center",
              height=tall if start is not None else f"{top} + {2*E} mm", revolutions=turns + share, base=["0", "0", low], axis="Z",
              start_angle=deg(0 if hand else 360 / cm.Core_Groove_Qty) + ("" if start is None else
                          f" {'+' if hand else '-'} 360 deg*({turns})*(({start} + {E} mm)/{full})"),
              clockwise=not hand, operation="cut", name=name)
        b.ring(name, half, name + "s")
