"""A vaulted inside roof as ONE smooth surface: it prints without supports and has no creases, steps or facets.

The ceiling is a height field, `drop` = how far it hangs below its highest level (the crown). It is written as a
formula and sampled at the mesh's own points, so nothing is traced on a grid:

  domes   round every opening, falling away from its edge at the roof angle; the hole's lower corner is rounded INTO
          the hole, so the ceiling only gets steeper towards it (levelled there, PreForm hangs supports on the rim).
          Neighbouring domes flow together (soft minimum).
  webs    along smooth curves from hub to wall. Each hangs lowest at its ends: from its peak it falls at the roof
          angle and steepens towards the foot, a curved arch. Its cross-section is a rounded bead, blended into the
          domes (soft maximum).

Where webs are needed was worked out by a search for ceiling with nothing under it (2026-12-21): between each two
openings, forking round an opening that sits on a web's line.
"""
import numpy as np
import trimesh

NOSE = 0.6            # mm, radius of an opening's lower corner
DOME_CURVE = 0.02     # 1/mm, how fast a dome steepens away from its opening
DOME_BLEND, WEB_BLEND = 0.10, 0.28   # mm, how softly surfaces flow together
WEB_ROUND = 0.45      # mm, radius of a web's bottom edge: a rounded rib, not a blade (Leonard 2026-12-21: "too razor sharp")
WEB_FLANK = 74.0      # deg from horizontal, its sides
WEB_STEEP = 0.5       # deg, how much steeper than the domes a web falls from its peak
WEB_PROUD = 0.1       # mm, how far it hangs below the domes there


def arch(points, depth, angle, sag):
    """(points, drop) of one web, or half of one, from its peak along a curve: `depth` at the peak, `sag` lower at the
    far end than a straight run would be. The peak is a point, not a curve: two domes alone meet in a saddle that is
    level midway between their openings, and PreForm supports level spots, so the web has to stand clear of it."""
    points = np.asarray(points, float)
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(points, axis=0).T))]
    straight = np.tan(np.radians(angle + WEB_STEEP)) * s
    return points, depth + WEB_PROUD + straight + sag * (s / s[-1]) ** 2


def line(start, end, n=200):
    u = np.linspace(0, 1, n)[:, None]
    return np.asarray(start, float) * (1 - u) + np.asarray(end, float) * u


def curve(points, heading, n=320):
    """A smooth curve through points, setting off in the direction heading."""
    from scipy.interpolate import CubicSpline
    points = np.asarray(points, float)
    t = np.r_[0, np.cumsum(np.sqrt(np.hypot(*np.diff(points, axis=0).T)))]
    return CubicSpline(t, points, bc_type=((1, tuple(heading)), "natural"))(np.linspace(0, t[-1], n))


def ceiling(openings, webs, angle):
    """drop(x, y). openings: (x, y, radius); webs: lists of arch() parts, the parts of one web together."""
    slope, up = np.tan(np.radians(angle)), np.radians(angle)
    s_nose = NOSE * (1 - np.sin(up))
    rise = NOSE * np.cos(up) - slope * s_nose
    flank = np.tan(np.radians(WEB_FLANK))
    bead = WEB_ROUND * flank

    def fall(d):
        nose = np.sqrt(np.maximum(NOSE ** 2 - (NOSE - np.clip(d, 0, s_nose)) ** 2, 0)) - rise
        out = slope * d + DOME_CURVE * np.maximum(d - s_nose, 0) ** 2
        return np.where(d < 0, 3 * np.maximum(d, -0.4) - rise, np.where(d < s_nose, nose, out))

    def drop(x, y):
        domes = np.array([fall(np.hypot(x - hx, y - hy) - hr) for hx, hy, hr in openings])
        low = domes.min(axis=0)
        parts = [low - DOME_BLEND * np.log(np.exp(-(domes - low) / DOME_BLEND).sum(axis=0))]
        for web in webs:
            hang = np.full(x.shape, -9.0)
            for points, depths in web:
                middle = points.mean(axis=0)
                near = np.hypot(x - middle[0], y - middle[1]) < np.hypot(*(points - middle).T).max() + 2.2
                here = hang[near]
                for (px, py), depth in zip(points, depths):
                    d = np.hypot(x[near] - px, y[near] - py)
                    np.maximum(here, depth - (np.hypot(flank * d, bead) - bead), out=here)
                hang[near] = here
            parts.append(hang)
        parts = np.array(parts)
        top = parts.max(axis=0)
        return top + WEB_BLEND * np.log(np.exp((parts - top) / WEB_BLEND).sum(axis=0))
    return drop


def space_below(drop, ri, ro, crown, hub_fillet, n_r=130, n_t=1056):
    """Everything under that ceiling between the radii ri and ro, as a solid to intersect a hollow with."""
    over = 0.02
    r, theta = np.linspace(ri - over, ro + over, n_r), np.linspace(0, 2 * np.pi, n_t, endpoint=False)
    big_r, big_t = np.meshgrid(r, theta, indexing="ij")
    x, y = big_r * np.cos(big_t), big_r * np.sin(big_t)
    f = max(hub_fillet, 1e-3)
    fillet = f - np.sqrt(f ** 2 - (f - np.clip(big_r - ri, 0, f)) ** 2)
    top = np.stack([x, y, np.maximum(crown - drop(x, y) - fillet, 0.5)], axis=-1).reshape(-1, 3)
    n, z = len(top), top[:, 2]
    at = lambda i, j: i * n_t + j % n_t
    i, j = (g.ravel() for g in np.meshgrid(np.arange(n_r - 1), np.arange(n_t), indexing="ij"))
    a, b, c, d = at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)
    other = (np.abs(z[a] - z[c]) > np.abs(z[b] - z[d]))[:, None]      # split every cell along its flatter diagonal
    first = np.where(other, np.column_stack([a, b, d]), np.column_stack([a, b, c]))
    second = np.where(other, np.column_stack([b, c, d]), np.column_stack([a, c, d]))
    faces = [first, second, first[:, ::-1] + n, second[:, ::-1] + n]
    j = np.arange(n_t)
    p, q = at(0, j), at(0, j + 1)
    faces += [np.column_stack([p, q, p + n]), np.column_stack([q, q + n, p + n])]
    p, q = at(n_r - 1, j), at(n_r - 1, j + 1)
    faces += [np.column_stack([p, p + n, q]), np.column_stack([q, p + n, q + n])]
    return trimesh.Trimesh(np.vstack([top, top * [1, 1, 0]]), np.vstack(faces), process=False)
