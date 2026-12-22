#!/usr/bin/env python3
"""Fast roof scan: builds the element (no type) once, then swaps only roof + centre slots, ~1-3 s a variant.

    .venv/bin/python3 roof_scan.py --angle 36,45 --end 60,70 --reach 0.8,1.5 --blend 0.4,1 --slot 5,8 --peak 0,1 [--layer 0.1]

Prints every variant, lowest resin volume first, with absolute numbers only (no reference run): volume, unsupported
area @30 deg inside the hollow split into roof / slot tops, the largest single spot, mid-air starts."""
import argparse, contextlib, io, itertools, json, os, sys, tempfile, time
from concurrent.futures import ProcessPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "lib")]
S = {}

def setup(machine):
    import importlib, yaml
    import numpy as np, cylinder_machine as cm, roof_surface as rs, scad_primitives as sp, layer_check as lc, roof_lab
    cfg = yaml.safe_load(open(os.path.join(HERE, "config", f"{machine}.yaml")))
    cfg["element"].update(roof_vault_deg=36.0, roof_style="steepen", floor_fillet_mm=1.0)
    cfg["layout"]["rows"] = [" " * len(r) for r in cfg["layout"]["rows"]]
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        yaml.safe_dump(cfg, f, allow_unicode=True)
    with contextlib.redirect_stdout(io.StringIO()):
        bd = importlib.import_module(machine); bd.configure(f.name)
        if machine == "bennett":
            hollow, slots, (add, _) = bd.HollowBody, cm.CoreEllipses, bd.Additive(minkowski_enabled=False)
            none = lambda: None
            bd.HollowBody = none; cm.CoreEllipses = none
            parts = [p for p in bd._subtractive_parts(False) if p is not None]
            bd.HollowBody, cm.CoreEllipses = hollow, slots
            openings, flip = bd.roof_openings(), bd.Roof_Is_Bottom
            top = bd.Element_Height - (bd.Bottom_Countersink_Depth if flip else bd.Top_Countersink_Depth)
            bearings = [(180 - b) % 360 if flip else b for b in bd.Core_Web_Bearings]
        else:
            hollow, flip, top, bearings = bd.HollowSpace, False, cm.Element_Height, [0, 135, 225]
            add, _ = cm.Additive(minkowski_enabled=False)
            parts = [cm.Core(0), cm.CoreChamfer(0), cm.WireBite(), cm.SpeedHoles(), bd.DrivePin(), cm.BottomSlopedSpace(),
                     cm.SecondaryCore(0), cm.TopMinkCleanup(), cm.LogoText(), *cm.WheelStyleCutters()]
            t = 2 * np.pi * np.arange(cm.Speed_Hole_Qty) / cm.Speed_Hole_Qty
            openings = [(cm.Speed_Hole_Radial * np.cos(a), cm.Speed_Hole_Radial * np.sin(a), cm.Speed_Hole_ID / 2) for a in t]
        base = sp.to_manifold(add) - sp.to_manifold(sp.union_all(parts))
    os.unlink(f.name)
    S.update(cm=cm, rs=rs, sp=sp, lc=lc, np=np, bd=bd, base=base, hollow=roof_lab.hollow(cfg), space=hollow, flip=flip, top=top,
             bearings=bearings, openings=openings)

def printed(man):
    """As it lies on the build plate."""
    return man.rotate([0, 180, 0]).translate([0, 0, S["bd"].Element_Height]) if S["flip"] else man

def plate(space):
    """Thinnest the roof plate gets over the hollow, outside its openings (mm). space: as printed."""
    np = S["np"]
    p = space.to_mesh().vert_properties[:, :3]
    clear = np.ones(len(p), bool)
    for x, y, r in S["openings"]:
        clear &= np.hypot(p[:, 0] - x, p[:, 1] - y) > r + 0.01
    return S["top"] - p[clear, 2].max()

def one(v, layer=0.1, stl=None):
    cm, rs, sp, lc, np = (S[k] for k in ("cm", "rs", "sp", "lc", "np"))
    cm.Roof_Vault, cm.Core_Web_Reach, cm.Core_Web_Peak = v["angle"], v["slot"], bool(v["peak"])
    for mod in (cm, S["bd"]):                                    # each machine module reads its own copy
        mod.Roof_Vault, mod.Roof_Fillet, mod.Floor_Fillet, mod.Pin_Support_Fillet = v["angle"], v["hub"], v["floor"], v["pin"]
    rs.ST_END, rs.ST_REACH, rs.ST_BLEND, rs.WALL_FILLET = v["end"], v["reach"], v["blend"], v["wall"]
    rs.WALL_HOLE_SKIN, rs.FLOOR_EDGE, rs.PIER_AS_HOLE, rs.RIB_PEAK = v["skin"], v["edge"], v["pier"], v["rib"]
    with contextlib.redirect_stdout(io.StringIO()):
        space = sp.to_manifold(S["space"]())
        man = S["base"] - space - sp.to_manifold(cm.CoreEllipses())
    man, space = printed(man), printed(space)
    ri, ro, above = S["hollow"]
    spots = lc.check(man, layer, 30.0, (ri, ro), above)
    mid = lc.starts(man, inside=(ri, ro), above=above) + lc.starts(man, layer=0.03, inside=(ri, ro), above=above, min_area=5e-4)
    # slot tops: near a slot's bearing and within its reach; everything else is roof
    def slot(s): return s[2] < v["slot"] + 0.3 and min(
        abs((s[3] - b + 180) % 360 - 180) for b in S["bearings"]) < 22
    roof = [s for s in spots if not slot(s)]
    strict = [s for s in lc.check(man, layer, 36.0, (ri, ro), above) if s[2] < 13]       # away from the wall, at 36 deg
    if stl:
        sp.from_manifold(man).export(stl)
    return dict(v, strict=sum(s[1] for s in strict), strict_max=max([s[1] for s in strict], default=0), strict_n=len(strict), ml=man.volume() / 1000, roof=sum(s[1] for s in roof), roof_max=max([s[1] for s in roof], default=0),
                slots=sum(s[1] for s in spots if slot(s)), slot_max=max([s[1] for s in spots if slot(s)], default=0),
                mid=len(mid), where=[tuple(round(float(q), 2) for q in w) for w in mid[:3]], plate=plate(space), ok=space.status().name == "NoError" and len(space.decompose()) == 1, pieces=len(man.decompose()))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--machine", default="blickensderfer"); ap.add_argument("--layer", type=float, default=0.1)
    ap.add_argument("--jobs", type=int, default=5); ap.add_argument("--json")
    keys = dict(angle="36", end="60", reach="1.5", blend="0.4", slot="5", peak="0", wall="0.8", hub="0.8", floor="0", pin="0", skin="1", edge="0.4", pier="-1", rib="-1")
    for k, d in keys.items():
        ap.add_argument("--" + k, default=d)
    a = ap.parse_args(); t = time.time()
    vs = [dict(zip(keys, map(float, c))) for c in itertools.product(*[getattr(a, k).split(",") for k in keys])]
    with ProcessPoolExecutor(min(a.jobs, len(vs)), initializer=setup, initargs=(a.machine,)) as ex:
        res = sorted(ex.map(one, vs, [a.layer] * len(vs)), key=lambda r: r["ml"])
    print("  ".join(f"{k:>5}" for k in keys) + "     mL  roof@30 (max)   slots (max)  midair pieces  plate mm  ok")
    for r in res:
        print("  ".join(f"{r[k]:5g}" for k in keys) + f"  {r['ml']:.3f}  {r['roof']:5.2f} ({r['roof_max']:.2f})  {r['slots']:5.2f} ({r['slot_max']:.2f})  {r['mid']}  {r['pieces']}  {r['plate']:.3f}  {r['ok']}  @36: {r['strict']:.2f} ({r['strict_max']:.2f}, {r['strict_n']})  {r['where'] or ''}")
    if a.json: json.dump(res, open(a.json, "w"), indent=1)
    print(f"{len(vs)} variants, {time.time() - t:.0f} s")

if __name__ == "__main__":
    main()
