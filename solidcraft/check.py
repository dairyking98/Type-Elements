#!/usr/bin/env python3
"""check.py <machine> <SolidCraft body STL> [config.yaml]: slice both bodies every 0.1 mm and compare them.

v4's body is built without type and logo, with fine circles. "thick" = mismatch left after shrinking the
difference by 0.01 mm per side: curve facets vanish there, real errors stay. Exit 1 if thick > 0.05 % of volume
(0.1 % for Hammond Split: its web tail is panels where v4 has a curved hull, 0.02 mm typical, 0.2 mm at the hub;
0.12 % for a vaulted roof: its fillets are rolled here, a quarter-round added to the drop in v4)."""
import sys, contextlib, io
STL = __import__("os").path.abspath(sys.argv[2])
from bench import *
import trimesh, scad_primitives as sp, manifold3d as mf
machine, cfg = sys.argv[1], sys.argv[3] if len(sys.argv) > 3 else None
tiny = lambda *a, **k: trimesh.creation.box([.01] * 3).apply_translation([0, 0, 500])

def reference():
    m = load("hammond_split" if "split" in machine else machine, cfg)
    if machine.startswith("selectric"):
        import spherical_machine as s
        ico = trimesh.creation.icosphere
        trimesh.creation.icosphere = lambda subdivisions=4, **k: ico(subdivisions=subdivisions + 2, **k)
        s.AssembleMinkowski = s.FontName = tiny; s.Surface_Fn = 720
        return s.SubtractFromFull()
    if "split" in machine:
        m.Logo = m.TextRing = tiny; m.Cyl_Fn = 480
        return m.AssembleSide(int(machine.endswith("right")))
    import cylinder_machine as cm
    for g in (cm, m):
        for k, v in (("Surface_Fn", 720), ("Cyl_Fn", 720), ("Groove_Fn", 48), ("Notch_Fn", 64), ("Alignment_Hole_Fn", 96), ("Min_Band_Height_Mm", 5.0)):
            if hasattr(g, k): setattr(g, k, v)
    ring = lambda *a, **k: (tiny(), [])
    cm.TextRing = ring; cm.LogoText = tiny
    for k in ("ElementLogo", "ElementLabel", "LabelText", "Label"):
        if hasattr(m, k): setattr(m, k, tiny)
    if hasattr(m, "Logo_Enabled"): m.Logo_Enabled = False
    return (m if hasattr(m, "FullElement") else cm).FullElement()[0]

with contextlib.redirect_stdout(io.StringIO()): ref = reference()
vaulted = getattr(sys.modules.get("cylinder_machine"), "Roof_Vault", 0) > 0
a = max(sp.to_manifold(ref).decompose(), key=lambda q: q.volume())
b = sp.to_manifold(trimesh.load(STL))
assert b.status() == mf.Error.NoError, b.status()
va, vb = a.volume(), b.volume(); lo, hi = np.array(a.bounding_box()), np.array(b.bounding_box())
STEP = .1; rows = []
shrink = lambda d: d.offset(-.01, mf.JoinType.Miter)
for z in np.arange(min(lo[2], hi[2]) + .0503, max(lo[5], hi[5]), STEP):
    p, q = a.slice(z), b.slice(z); d1, d2 = p - q, q - p
    rows.append((z, d1.area() + d2.area(), shrink(d1).area() + shrink(d2).area(), d1, d2))
skin, thick = sum(r[1] for r in rows) * STEP, sum(r[2] for r in rows) * STEP
ok = thick < (1e-3 if "split" in machine else 1.2e-3 if vaulted else 5e-4) * va and np.abs(lo - hi).max() < .02
print(f"{'OK  ' if ok else 'BAD '}{machine}: v4 {va:.1f} mm3, SolidCraft {vb:.1f} ({(vb - va) / va * 100:+.2f} %), differs {skin:.2f}, thick {thick:.3f} mm3, bodies {len(b.decompose())}, box off by {np.abs(lo - hi).max():.3f}")
if not ok or "-v" in sys.argv:
    print("   v4 box", lo.round(3), "\n   sc box", hi.round(3)); last = -9
    for z, s, t, d1, d2 in sorted(rows, key=lambda r: -r[2])[:3]:
        print(f"   z {z:.2f}: {t:.3f} mm2")
        for lab, d in (("missing", d1), ("extra", d2)):
            for c in sorted((c for c in shrink(d).decompose() if c.area() > 1e-3), key=lambda c: -c.area())[:3]: print("     ", lab, round(c.area(), 3), "at", np.round(c.bounds(), 2))
sys.exit(not ok)
