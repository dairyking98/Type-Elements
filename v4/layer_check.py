#!/usr/bin/env python3
"""Layer-by-layer overhang check of a built STL, standing as it is printed.

    .venv/bin/python3 layer_check.py output/x.stl [--angle 30] [--layer 0.1] [--inside R_IN R_OUT] [--above Z]

Lists material that reaches further past the layer below than --angle (from horizontal) allows. A face-angle
check misses edges that run level (a roof web's underside mid-span); this finds them. On the Blick's vaulted
roof it flagged exactly the spots where PreForm put supports (2026-12-20). --inside looks only between two
radii round the Z axis, --above only above a height (the Blick's hollow: --inside 3.25 15.4 --above 4.6)."""
import argparse
import os
import sys

import manifold3d as mf
import numpy as np
import trimesh

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import scad_primitives as sp  # noqa: E402


def check(man, layer=0.1, angle=30.0, inside=None, above=-1e9, min_area=0.02):
    """[(z, area_mm2, radius, bearing_deg)] of every unsupported spot."""
    box, reach, spots = man.bounding_box(), layer / np.tan(np.radians(angle)) + 0.02, []
    region = mf.CrossSection.circle(inside[1], 128) - mf.CrossSection.circle(inside[0], 96) if inside else None
    start = max(box[2], above) + layer / 2
    below = man.slice(start)
    for z in np.arange(start + layer, box[5], layer):
        now = man.slice(z)
        loose = now - below.offset(reach, mf.JoinType.Round, 2, 16)
        for c in (loose ^ region if region else loose).decompose():
            if c.area() > min_area:
                x0, y0, x1, y1 = c.bounds()
                x, y = (x0 + x1) / 2, (y0 + y1) / 2
                spots.append((float(z), c.area(), float(np.hypot(x, y)), float(np.degrees(np.arctan2(y, x)) % 360)))
        below = now
    return spots


def starts(man, layer=0.05, inside=None, above=-1e9, min_area=0.002):
    """[(z, area_mm2, radius, bearing_deg)] where material begins with nothing at all under it (an island), however small:
    a slicer has to hold every one of them."""
    box, found = man.bounding_box(), []
    region = mf.CrossSection.circle(inside[1], 128) - mf.CrossSection.circle(inside[0], 96) if inside else None
    z0 = max(box[2], above) + layer / 2
    below = man.slice(z0)
    for z in np.arange(z0 + layer, box[5], layer):
        now = man.slice(z)
        for c in now.decompose():
            if c.area() > min_area and (c ^ below).area() < 1e-6:
                x0, y0, x1, y1 = c.bounds()
                x, y = (x0 + x1) / 2, (y0 + y1) / 2
                if region is None or (c ^ region).area() > 0:
                    found.append((float(z), c.area(), float(np.hypot(x, y)), float(np.degrees(np.arctan2(y, x)) % 360)))
        below = now
    return found


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stl"); ap.add_argument("--angle", type=float, default=30.0); ap.add_argument("--layer", type=float, default=0.1)
    ap.add_argument("--inside", type=float, nargs=2, metavar=("R_IN", "R_OUT")); ap.add_argument("--above", type=float, default=-1e9)
    a = ap.parse_args()
    m = trimesh.load(a.stl); m.merge_vertices()
    s = check(sp.to_manifold(m), a.layer, a.angle, a.inside, a.above)
    print(f"{len(s)} spots, {sum(q[1] for q in s):.1f} mm2 unsupported at {a.angle:g} deg")
    for z, area, r, t in starts(sp.to_manifold(m), inside=a.inside, above=a.above):
        print(f"  STARTS IN MID-AIR at height {z:.2f}, {r:.1f} mm from the axis, {t:.0f} deg ({area:.3f} mm2)")
    for z, area, r, t in sorted(s, key=lambda q: -q[1])[:12]:
        print(f"  {area:6.2f} mm2 at height {z:.1f}, {r:.1f} mm from the axis, {t:.0f} deg")
