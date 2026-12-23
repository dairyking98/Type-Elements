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
WALL_FILLET = 0.0     # mm, rounding where the roof meets the outer wall (0 = none)
WS_RIM = 1.0          # mm, watershed: radius of the arc that leaves a speed hole tangent to its wall
WS_SOFT = 0.15        # mm, watershed: how soft a divide's top is (bigger = rounder top, but level there)
WS_BLEND = 0.2        # mm, watershed: how round the divides' ribs are
WS_RING = 0.0         # mm, watershed: rounding of the ring round each speed hole (0 = a crease)

ST_END = 60.0         # deg, steepen: the angle the roof has steepened to at ST_REACH from a speed hole's edge
ST_REACH = 1.5        # mm, steepen: distance from the edge over which it steepens (1.52 = midway between two holes)
ST_RIM = 0.3          # mm, steepen: rounding of a speed hole's lower corner, into the hole (0 = sharp)
ST_BLEND = 0.4        # mm, steepen: how round the ribs between two holes are (from ~1.2 up it reaches the hole edges)
PIER_SIDE = 0.2       # mm, steepen: how far past the hole, on each side, a pin hole's ramp starts to round off
PIER_ROUND = 1.5      # mm, radius it rounds off with (one arc from its middle into its flanks)
PIER_FLANK = 60.0     # deg from horizontal, the flanks
RIB_PEAK = -1.0       # mm, steepen: >= 0 gives each rib a peak midway between its two holes, this far below the plain roof there,
                      # from which it falls both ways at the roof angle (a plain rib is level there: PreForm supports it on the Bennett)
RIB_EASE = 2.0        # deg, how much steeper than the roof it falls
RIB_ROUND = 0.6       # mm, radius of its bottom edge
RIB_FLANK = 65.0      # deg from horizontal, its flanks
RIB_BLEND = 0.5       # mm, how softly it flows into the roof
SAG_SPREAD = 0.0      # mm, steepen: > 0 lets the roof itself sag along the line between two holes, so it falls at SAG_ANGLE both
                      # ways from the midpoint instead of running level there; the sag fades out where one hole is this much
                      # nearer (in roof height) than the other. No added ribs, no edges.
SAG_ANGLE = 36.0      # deg, that fall
SAG_VAULT = 0.0       # mm, extra height of that peak: the fall starts steeper and eases to SAG_ANGLE over about 2 mm
SAG_VAULT_LEN = 1.0   # mm, distance over which that steeper start eases off (small = only the very peak is steep)
SAG_VAULT_OUT = -1.0  # mm, SAG_VAULT for the outer webs only (-1 = the same), easing off over SAG_VAULT_OUT_LEN
SAG_VAULT_OUT_LEN = 0.5
SAG_TO_PIN = 0.0      # share of the sag still there at a pin hole: 1 = runs on to it, 0 = fades out before it
SAG_PIN_WIDE = 1.0    # the sag's spread at a pin hole, as a multiple of SAG_SPREAD: a rib narrower than the hole that cuts it
                      # leaves the hole's outer lip hanging in mid-air
SAG_OUT_WIDE = 1.0    # the same at the outer wall (reached 1.5 mm out from the midpoint): blunts the outer webs' undersides
SAG_FLAT = 2.0        # how flat the sag is across its middle on the outer webs: 2 = a rounded ridge, 4 = a broad blunt one (for
                      # the inner webs: SAG_FLAT_IN)
SAG_FLAT_IN = 2.0     # the same for the inner webs, from the midpoint to the hub
SAG_START = -1.0      # deg, outer webs as a parabola: the slope at the midpoint; it then changes steadily so the web still meets the
                      # wall at the same height as the straight SAG_ANGLE line (-1 = straight)
SAG_REACH = 5.0       # mm, midpoint to wall along an outer web, for that parabola
SAG_SOFT = 0.15       # mm, how soft its peak is (bigger = rounder, but level for longer)
PIER_AS_HOLE = -1.0   # mm, steepen: >= 0 shapes the roof round a pin hole like round a speed hole, its edge this far below theirs; < 0 = ramp
PIER_HOLE_RIM = 0.0   # mm, fillet of that edge when the pin hole is shaped like a speed hole (PIER_AS_HOLE): blunts the two thin
                      # horns that close round the hole layer by layer (Leonard 2026-12-21)
PIER_HUB_RIM = 0.0    # mm, the same on the hub side of the hole, where only ~0.5 mm is left: smaller
PIER_FLOOR_EDGE = 0.0 # mm, fillet of the pin holes' edge in the hollow's floor (0 = sharp)
PIER_LIP = 0.0        # mm, how far the roof peaks above that hole's outer lip, on its centre line: the lip then closes from both
                      # sides instead of in one flat bridge. PIER_LIP_WIDE = half its width, PIER_LIP_LONG = how far out it runs
PIER_LIP_WIDE = 2.0
PIER_LIP_LONG = 3.9   # up to the midpoint between the speed holes, evenly: shorter leaves a flat patch
PIER_RIM = 0.5        # mm, rounding of the pin hole's edge in the ramp
PIER_EASE = 3.0       # deg, how much steeper than the roof that ramp climbs from the hub
PIER_BLEND = 1.2      # mm, how softly it flows into the roof
WALL_HOLE_SKIN = 1.0  # mm, steepen: least material between the roof and blind holes in the outer wall (0 = ignore them)
HOLE_MOUTH = 0.3      # mm, rounded floor: rounding where the wall's alignment holes open into the hollow or a speed hole
FLOOR_EDGE = 0.4      # mm, rounded floor: rounding of the speed holes' upper edges in the floor
BOSS_TOP = 0.4        # mm, rounded floor: rounding of the drive pin support's top edge



def hole_dist(x, y, o):
    """Signed distance from (x, y) to the edge of a through hole o = (x, y, radius[, slot]): a round hole, or with slot > 0
    a slot that long (centre to centre) along the radius through its centre, like Bennett's positioner pin holes."""
    hx, hy, hr = o[0], o[1], o[2]
    half = o[3] / 2 if len(o) > 3 else 0.0
    dx, dy = x - hx, y - hy
    if half <= 0:
        return np.hypot(dx, dy) - hr
    far = np.hypot(hx, hy)
    ux, uy = hx / far, hy / far
    t = np.clip(dx * ux + dy * uy, -half, half)
    return np.hypot(dx - t * ux, dy - t * uy) - hr


def _reach(o):
    """How far a hole reaches along the radius from its centre: its radius, plus half a slot."""
    return o[2] + (o[3] / 2 if len(o) > 3 else 0.0)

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
        domes = np.array([fall(hole_dist(x, y, o)) for o in openings])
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


def quarter(d, r):
    """Height of a quarter-round of radius r at distance d from the wall it runs up (r at the wall, 0 from d = r on)."""
    r = np.maximum(r, 1e-6)
    return r - np.sqrt(np.maximum(r ** 2 - (r - np.clip(d, 0, r)) ** 2, 0))


def rounded_floor(ri, ro, inner, outer, fillet, holes=(), piers=()):
    """floor(x, y): the hollow's sloping floor through the profile points inner and outer (r, z), or through the list
    `inner` of such points when outer is None, rounded up into hub and wall, and rounded over at the upper edge of every through hole (x, y, radius);
    `piers`: the pin holes, by PIER_FLOOR_EDGE (0 = sharp)."""
    line = np.array(inner if outer is None else [inner, outer], float)
    line = np.vstack([line[0] + (ri - line[0, 0]) * (line[1] - line[0]) / (line[1, 0] - line[0, 0]), line,
                      line[-1] + (ro - line[-1, 0]) * (line[-1] - line[-2]) / (line[-1, 0] - line[-2, 0])])

    def floor(x, y):
        r = np.hypot(x, y)
        z = np.interp(r, line[:, 0], line[:, 1]) + quarter(r - ri, fillet) + quarter(ro - r, fillet)
        for hx, hy, hr in holes:
            z = z - quarter(np.hypot(x - hx, y - hy) - hr, FLOOR_EDGE)
        for o in piers if PIER_FLOOR_EDGE > 0 else ():
            z = z - quarter(hole_dist(x, y, o), PIER_FLOOR_EDGE)
        return z
    return floor


def mouth(radius, start, reach, n_t=64):
    """Cutter that rounds the edge of a round hole running along +z from a void into solid. start(x, y): height where the
    solid begins; reach(t): rounding radius at angle t."""
    t = np.linspace(0, 2 * np.pi, n_t, endpoint=False)
    e = np.broadcast_to(reach(t), t.shape)[None, :]
    u = np.r_[0.0, np.linspace(0, 1, 9) ** 1.6][:, None]
    rho = np.where(np.arange(len(u))[:, None] == 0, radius * 0.5, radius + e * u)
    x, y = rho * np.cos(t), rho * np.sin(t)
    s = start(x, y)
    high = s + quarter(np.maximum(rho - radius, 0), e)
    ring = np.stack([x, y, high], axis=-1).reshape(-1, 3)
    low = np.stack([x, y, s - 0.2], axis=-1).reshape(-1, 3)
    n, m = len(ring), len(u)
    at = lambda i, j: i * n_t + j % n_t
    i, j = (g.ravel() for g in np.meshgrid(np.arange(m - 1), np.arange(n_t), indexing="ij"))
    a, b, c, d = at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)
    f = [np.column_stack([a, b, c]), np.column_stack([a, c, d]), np.column_stack([a, c, b]) + n, np.column_stack([a, d, c]) + n]
    j = np.arange(n_t)
    o, w = at(m - 1, j), at(m - 1, j + 1)
    f += [np.column_stack([o, o + n, w]), np.column_stack([w, o + n, w + n])]
    f += [np.column_stack([np.full(n_t, 2 * n), at(0, j), at(0, j + 1)]), np.column_stack([np.full(n_t, 2 * n + 1), at(0, j + 1) + n, at(0, j) + n])]
    mid = [[0, 0, ring[:n_t, 2].mean()], [0, 0, low[:n_t, 2].mean()]]
    return trimesh.Trimesh(np.vstack([ring, low, mid]), np.vstack(f), process=False)


def boss(floor, x, radius, top, fillet, n_t=256):
    """The drive pin support standing on that floor, axis at (x, 0): top edge rounded, base filleted into the floor.
    Meshed round its own axis so its wall stays clean. Where the fillet would be taller than the wall it shrinks."""
    d = np.unique(np.r_[-radius + 1e-3, np.linspace(-BOSS_TOP, -1e-4, 14), 1e-4 + fillet * np.linspace(0, 1, 30) ** 1.6])
    t = np.linspace(0, 2 * np.pi, n_t, endpoint=False)
    dd, tt = np.meshgrid(d, t, indexing="ij")
    px, py = x + (radius + dd) * np.cos(tt), (radius + dd) * np.sin(tt)
    ground = floor(px, py)
    z = np.where(dd < 0, top - quarter(-dd, BOSS_TOP), ground + quarter(dd, np.clip(top - BOSS_TOP - ground, 1e-3, fillet)))
    ring = np.stack([px, py, z], axis=-1).reshape(-1, 3)
    n, m = len(ring), len(d)
    at = lambda i, j: i * n_t + j % n_t
    i, j = (g.ravel() for g in np.meshgrid(np.arange(m - 1), np.arange(n_t), indexing="ij"))
    p, q, r, s = at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1)
    f = [np.column_stack([p, q, r]), np.column_stack([p, r, s]), np.column_stack([p, r, q]) + n, np.column_stack([p, s, r]) + n]
    j = np.arange(n_t)
    o, u = at(m - 1, j), at(m - 1, j + 1)
    f += [np.column_stack([o, o + n, u]), np.column_stack([u, o + n, u + n])]
    a, b = 2 * n, 2 * n + 1                                             # centres of top and bottom
    f += [np.column_stack([np.full(n_t, a), at(0, j), at(0, j + 1)]), np.column_stack([np.full(n_t, b), at(0, j + 1) + n, at(0, j) + n])]
    return trimesh.Trimesh(np.vstack([ring, ring * [1, 1, 0], [[x, 0, top], [x, 0, 0]]]), np.vstack(f), process=False)


def space_below(drop, ri, ro, crown, hub_fillet, n_r=130, n_t=1056, floor=None):
    """Everything under that ceiling between the radii ri and ro, as a solid to intersect a hollow with. With floor(x, y)
    it starts there instead of at z = 0."""
    over = 0.02
    r, theta = np.linspace(ri - over, ro + over, n_r), np.linspace(0, 2 * np.pi, n_t, endpoint=False)
    big_r, big_t = np.meshgrid(r, theta, indexing="ij")
    x, y = big_r * np.cos(big_t), big_r * np.sin(big_t)
    f = max(hub_fillet, 1e-3)
    fillet = f - np.sqrt(f ** 2 - (f - np.clip(big_r - ri, 0, f)) ** 2)
    if WALL_FILLET > 0:                         # off by default: the roof meets the outer wall in a plain corner
        w = WALL_FILLET
        fillet = fillet + w - np.sqrt(w ** 2 - (w - np.clip(ro - big_r, 0, w)) ** 2)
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
    base = top * [1, 1, 0]
    if floor is not None:
        base[:, 2] = np.minimum(floor(top[:, 0], top[:, 1]), top[:, 2] - 0.01)
    return trimesh.Trimesh(np.vstack([top, base]), np.vstack(faces), process=False)


def watershed(openings, angle, gap):
    """drop(x, y) of a roof shaped like terrain upside down (Leonard 2026-12-21: "reverse watershed, non linear"):
    each point hangs by its distance u to the nearest opening's centre, so the webs are not placed: they form by
    themselves on the divides where two openings' catchments meet.
      - it starts from the opening's wall, vertical and tangent to it (Leonard: "just start from a vertical speed
        hole", "the line is tan to cyl surface"): an arc of radius WS_RIM leaves the rim straight down and turns out
        to `angle`, then runs on as a straight fall at `angle`;
      - beyond `gap` (half the distance between neighbouring opening centres) a second hyperbola, tan(angle) *
        sqrt(u^2 - gap^2), makes every divide fall at `angle` from its top. A plain distance fall runs nearly level
        along a divide near the midpoint between two openings, and PreForm supports such spots. WS_SOFT (mm) eases its
        start, which would otherwise be a vertical ring round each opening, leaving a level stretch only ~soft long;
      - WS_RING (mm) rounds the ring where the arc-and-line fall hands over to the divide hyperbola (0 = a crease);
      - WS_BLEND (mm) rounds the divides into ribs grown out of the roof instead of sharp creases (soft minimum of the
        openings' falls, taken after the fall so a divide keeps a pointed top)."""
    slope = np.tan(np.radians(angle))
    blend, soft, rim, ring = WS_BLEND, WS_SOFT, WS_RIM, WS_RING

    def fall(u, r):
        m = np.minimum(u, gap)
        if ring > 0:                                             # smooth minimum instead of a corner at u = gap
            # u - softplus(u - gap): a smooth min(u, gap), shifted so it is exactly u at the rim (a dip there left a level
            # ledge round every hole, roof lab 2026-12-21)
            sp_ = lambda v: ring * np.logaddexp(0, (v - gap) / ring)
            m = u - sp_(u) + sp_(r)
        d = np.clip(m - r, 0, None)
        d1 = rim * (1 - np.sin(np.radians(angle)))               # where the arc has turned to the roof angle
        near = np.where(d < d1, np.sqrt(np.maximum(rim * rim - (rim - d) ** 2, 0)),
                        rim * np.cos(np.radians(angle)) + (d - d1) * slope) / slope
        far = np.sqrt(np.maximum(u * u - gap * gap, 0) + soft * soft) - soft
        return slope * (near + far) - 3 * np.maximum(r - u, 0)

    def drop(x, y):
        f = np.array([fall(np.hypot(x - hx, y - hy), hr) for hx, hy, hr in openings])
        low = f.min(axis=0)
        return low - blend * np.log(np.exp(-(f - low) / blend).sum(axis=0))
    return drop


def steepen(openings, angle, piers=(), wall_holes=None):
    """drop(x, y) of a roof that leaves each speed hole's edge at `angle` and only gets steeper outward (Leonard
    2026-12-21: "starts at the speed hole edge, with a fixed slope, then slope increases as propagate outward"). The
    angle grows evenly to ST_END at ST_REACH and stays there, so there is no ring crease. Ribs form where two openings
    meet (soft minimum, ST_BLEND); the corner at the edge is rounded into the hole (ST_RIM).
    piers (x, y, radius): holes close to the hub that the roof must NOT rise to. As openings they would meet the slopes of
    the two holes beyond them in a point hanging in mid-air (Bennett's positioner pins, 2026-12-21); so each one goes
    through a ramp that climbs from the hub and runs out into the roof just past the hole.
    wall_holes (r, drop, radius): a ring of blind holes in the wall (Bennett's alignment holes) whose round inner ends are
    centred at r, `drop` below the crown (negative = above it). A ramp climbing in from the wall keeps WALL_HOLE_SKIN there."""
    a0, a1 = np.radians(angle), np.radians(max(ST_END, angle + 0.01))
    k, rim = (a1 - a0) / ST_REACH, ST_RIM
    d1 = rim * (1 - np.sin(a0))                                  # where the corner's arc has turned to `angle`

    def fall(d):
        e = np.maximum(d - d1, 0)
        bend = np.log(np.cos(a0) / np.cos(a0 + k * np.minimum(e, ST_REACH))) / k     # integral of tan(a0 + k e)
        run = rim * np.cos(a0) + bend + np.tan(a1) * np.maximum(e - ST_REACH, 0)
        arc = np.sqrt(np.maximum(rim ** 2 - (rim - np.clip(d, 0, d1)) ** 2, 0))
        return np.where(d < d1, arc, run) + 3 * np.minimum(d, 0)

    plain, lower = None, [0.0] * len(openings)
    if PIER_AS_HOLE >= 0 and RIB_PEAK < 0:                       # peaked ribs run down to the pin holes: those need the ramp
        openings, lower, piers = [*openings, *piers], lower + [PIER_AS_HOLE] * len(piers), ()

    def drop(x, y):
        f = np.array([fall(hole_dist(x, y, o)) + low for o, low in zip(openings, lower)])
        # Round the ribs with a LOCAL soft minimum: s solves sum(max(s - f, 0)^2) = k^2, result s - k. Openings more than k
        # lower than the nearest one have no say, so at a hole's edge the roof stays at the crown (the exponential one
        # lifted it above and thinned the top plate, 2026-12-21). k is set so a rib is as deep as with that one.
        k = max(ST_BLEND, 1e-3) * np.log(2) / (1 - np.sqrt(0.5))
        f = np.sort(f, axis=0)
        s = f[0] + k
        for m in range(2, len(f) + 1):
            mean, var = f[:m].mean(axis=0), f[:m].var(axis=0)
            s = np.where(s > f[m - 1], mean + np.sqrt(np.maximum(k * k / m - var, 0)), s)
        return s - k

    if SAG_SPREAD > 0:
        plain, holes = drop, openings[:len(openings) - sum(1 for q in lower if q > 0)]
        steep, v = np.tan(np.radians(SAG_ANGLE)), np.linspace(-12, 12, 4801)
        lines = []
        for (ax, ay, ar), (bx, by, br) in zip(holes, holes[1:] + holes[:1]):
            far = np.hypot((ax + bx) / 2, (ay + by) / 2)
            ux, uy = (ax + bx) / 2 / far, (ay + by) / 2 / far
            along = np.maximum(far + v, 0.5)
            now = plain(along * ux, along * uy)
            run = np.sqrt(v ** 2 + SAG_SOFT ** 2) - SAG_SOFT
            line = steep * run
            if SAG_START >= 0:
                start = np.tan(np.radians(SAG_START))
                line = np.where(v > 0, start * run + (steep - start) * run ** 2 / SAG_REACH, line)
            want = now[len(v) // 2] + line
            peak = SAG_VAULT * (1 - np.exp(-run / SAG_VAULT_LEN))
            if SAG_VAULT_OUT >= 0:
                peak = np.where(v > 0, SAG_VAULT_OUT * (1 - np.exp(-run / SAG_VAULT_OUT_LEN)), peak)
            want = want + peak
            need = np.maximum(want - now, 0)
            t = np.clip(v / 1.5, 0, 1)
            wide = 1 + (SAG_OUT_WIDE - 1) * t * t * (3 - 2 * t)
            for pin in openings[len(holes):]:                    # towards a pin hole the roof falls by itself: fade out before it
                px, py, pr = pin[0], pin[1], _reach(pin)
                if px * ux + py * uy > 0.99 * np.hypot(px, py):
                    # inside the pin hole there is no roof to compare with: bridge it, or that pit shows beside the hole as a step
                    void = np.abs(far + v - np.hypot(px, py)) < pr + 0.02
                    need = np.where(void, np.interp(v, v[~void], need[~void]), need)
                    t = np.clip((far + v - np.hypot(px, py) - pr) / (far - np.hypot(px, py) - pr), 0, 1)
                    wide = wide + (SAG_PIN_WIDE - 1) * (1 - t * t * (3 - 2 * t))
                    need = need * (SAG_TO_PIN + (1 - SAG_TO_PIN) * t * t * (3 - 2 * t))
            lines.append((ux, uy, far, need, wide, (ax, ay, ar), (bx, by, br)))

        def drop(x, y):
            z = plain(x, y)
            extra = np.zeros(np.shape(x))
            for ux, uy, far, need, wide, (ax, ay, ar), (bx, by, br) in lines:
                along = x * ux + y * uy
                apart = fall(np.hypot(x - ax, y - ay) - ar) - fall(np.hypot(x - bx, y - by) - br)
                t = np.clip((along - far) / 0.8 + 0.5, 0, 1)         # 0 on the hub side of the midpoint, 1 on the wall side
                fade = np.maximum(1 - np.abs(apart / (SAG_SPREAD * np.interp(along - far, v, wide))) ** (SAG_FLAT_IN + (SAG_FLAT - SAG_FLAT_IN) * t * t * (3 - 2 * t)), 0) ** 2
                # only towards its own side of the hub: two wide sags meeting at 90 deg counted double there, a blade under that web
                t = np.clip((along / np.maximum(np.hypot(x, y), 1e-6) - 0.25) / 0.35, 0, 1)
                fade = fade * t * t * (3 - 2 * t)
                extra = extra + (fade * np.interp(along - far, v, need)) ** 4
            return z + extra ** 0.25                             # 4-norm: neighbouring sags flow together without a crease

    if not piers and RIB_PEAK < 0 and not (wall_holes and WALL_HOLE_SKIN > 0):
        return drop
    climb = np.tan(np.radians(angle + PIER_EASE))

    def rounded(across, radius, flank):
        """How far a rib's underside has risen at that distance from its middle: an arc, then a straight flank."""
        a = np.radians(flank)
        t = np.minimum(across, radius * np.sin(a))
        return radius - np.sqrt(radius ** 2 - t ** 2) + np.tan(a) * (across - t)

    def join(z, low, k):
        return np.maximum(z, low) + np.maximum(k - np.abs(z - low), 0) ** 2 / (4 * k)

    ribs = []
    if RIB_PEAK >= 0:
        for (ax, ay, *_), (bx, by, *_) in zip(openings, openings[1:] + openings[:1]):
            mx, my = (ax + bx) / 2, (ay + by) / 2
            far = np.hypot(mx, my)
            ribs.append((mx / far, my / far, far, float(drop(np.array([mx]), np.array([my]))[0]) + RIB_PEAK))
    fall_off = np.tan(np.radians(angle + RIB_EASE))

    def under_ribs(x, y):
        low = np.full(np.shape(x), -9.0)
        for ux, uy, far, level in ribs:
            along, across = x * ux + y * uy, np.abs(y * ux - x * uy)
            low = np.maximum(low, np.where(along > 0, level + fall_off * np.abs(along - far) - rounded(across, RIB_ROUND, RIB_FLANK), -9.0))
        return low

    def with_ribs(x, y):
        return join(drop(x, y), under_ribs(x, y), RIB_BLEND)

    ramps = []
    for o in piers:
        px, py, pr = o[0], o[1], o[2]
        far = np.hypot(px, py)
        ux, uy = px / far, py / far
        end = far + _reach(o)                                    # the hole's outer edge: the ramp meets the roof there
        ramps.append((ux, uy, end, pr + PIER_SIDE, float(with_ribs(np.array([ux * end]), np.array([uy * end]))[0])))

    def with_ramps(x, y):
        z = drop(x, y)
        base = plain(x, y) if plain else z                       # round a hole's edge wherever sag, rib or ramp lowers it
        if wall_holes and WALL_HOLE_SKIN > 0:
            at, level, radius = wall_holes
            z = join(z, level + (radius + WALL_HOLE_SKIN) * np.hypot(1, climb) + climb * (np.hypot(x, y) - at), 0.5)
        ramp = np.full(np.shape(x), -9.0)
        for ux, uy, end, wide, level in ramps:
            along, across = x * ux + y * uy, np.abs(y * ux - x * uy)
            ramp = np.maximum(ramp, np.where(along > 0, level + 0.05 + climb * (end - along)
                                             - rounded(np.maximum(across - wide, 0), PIER_ROUND, PIER_FLANK), -9.0))
        # ribs and ramps each flow into the roof, but not into each other: added up they left a bump at a pin hole's outer
        # edge that started in mid-air
        z = np.maximum(join(z, under_ribs(x, y), RIB_BLEND), join(z, ramp, PIER_BLEND))
        # (not at a pin hole shaped like a speed hole: trimming its lip left the lip in mid-air)
        # where a ramp hangs below the roof it meets the holes in a hard edge: round that into the hole, never above the roof
        for o, rim in [(o, ST_RIM) for o, low in zip(openings, lower) if low == 0] + [(p, PIER_RIM) for p in piers]:
            z = z - quarter(hole_dist(x, y, o), np.minimum(rim, z - base))
        if PIER_LIP > 0:
            for o, low in zip(openings, lower):
                if low > 0:
                    hx, hy, hr = o[0], o[1], _reach(o)
                    far = np.hypot(hx, hy)
                    along, across = (x * hx + y * hy) / far - far, (y * hx - x * hy) / far
                    t = np.clip((along - hr) / PIER_LIP_LONG, 0, 1)
                    side = np.maximum(1 - np.hypot(across, 0.06) / PIER_LIP_WIDE, 0) ** 2
                    start = np.clip(along / (0.6 * hr), 0, 1)
                    z = z - PIER_LIP * side * (1 - t) * start * start * (3 - 2 * start)
        if PIER_HOLE_RIM > 0:
            for o, low in zip(openings, lower):
                if low > 0:
                    hx, hy, hr = o[0], o[1], _reach(o)
                    along = (x * hx + y * hy) / np.hypot(hx, hy) - np.hypot(hx, hy)
                    t = np.clip(along / hr + 0.5, 0, 1)          # less on the hub side: nothing thin there, only a flatter strip
                    z = z - quarter(hole_dist(x, y, o), PIER_HUB_RIM + (PIER_HOLE_RIM - PIER_HUB_RIM) * t * t * (3 - 2 * t))
        return z
    return with_ramps


# The steepen roofs that passed PreForm with no supports inside (Leonard, 2026-12-21; found with roof_lab.py).
# "element" = defaults for the machine's yaml keys, "roof" = the constants above. A yaml key set by hand wins.
_X1 = {"element": {"core_web_reach_mm": 8.0, "core_web_peak": True, "floor_fillet_mm": 1.5, "pin_support_fillet_mm": 0.7},
       "roof": {"ST_END": 36.0, "ST_REACH": 1.5, "ST_BLEND": 0.9, "WALL_FILLET": 0.8}}
PRESETS = {
    "blickensderfer": _X1,          # lab run x1
    "postal": _X1,                  # x1-postal
    "bennett": {                    # bn23-a
        "element": {"core_web_reach_mm": 5.0, "core_web_peak": True, "floor_fillet_mm": 1.0},
        "roof": {"ST_END": 36.0, "ST_REACH": 1.5, "ST_BLEND": 0.9, "WALL_FILLET": 0.2, "WALL_HOLE_SKIN": 0.5, "PIER_AS_HOLE": 3.5,
                 "SAG_SPREAD": 2.0, "SAG_ANGLE": 36.0, "SAG_START": 26.0, "SAG_VAULT": 0.3, "SAG_VAULT_LEN": 0.3, "SAG_TO_PIN": 1.0,
                 "SAG_PIN_WIDE": 2.3, "SAG_FLAT": 4.0, "SAG_FLAT_IN": 2.5, "SAG_SOFT": 0.03, "PIER_LIP": 0.65, "PIER_HOLE_RIM": 0.7,
                 "PIER_HUB_RIM": 0.35, "PIER_FLOOR_EDGE": 0.6}},
}

# roof_lab.py tries settings without editing this file: ROOF_LAB='{"WS_RIM": 0.6}' overrides the constants above
import json as _json, os as _os
_BASE = {k: v for k, v in globals().items() if k.isupper() and not k.startswith("_") and isinstance(v, (int, float))}
_LAB = {k: float(v) for k, v in _json.loads(_os.environ.get("ROOF_LAB", "{}") or "{}").items() if k in _BASE}
globals().update(_LAB)


def with_preset(machine, element):
    """A machine's `element` settings with its tested steepen roof filled in; sets this module's constants to match.
    Call once per configure(). Any other roof (or a lab run, which states everything itself) gets the plain constants."""
    on = float(element.get("roof_vault_deg", 0.0) or 0.0) > 0 and element.get("roof_style") == "steepen"
    preset = PRESETS.get(machine, {}) if on and "ROOF_LAB" not in _os.environ else {}
    globals().update({**_BASE, **preset.get("roof", {}), **_LAB})
    return {**preset.get("element", {}), **element}
