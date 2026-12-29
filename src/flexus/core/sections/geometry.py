"""A section's outline as rings of straight lines and circular arcs, and what is worked out
from it exactly: the area, first and second moments, the extreme fibres in any direction,
and, from a polyline of it with the same area, the plastic moduli.

A ring is a closed boundary: the outer one runs anticlockwise and a hole clockwise, so that
integrals over the rings add up to integrals over the material. Each is a tuple of segments,
("L", (y0, z0), (y1, z1)) for a straight line or ("A", (yc, zc), r, a0, a1) for an arc of
radius r about (yc, zc) from angle a0 to angle a1 (radians; a1 < a0 runs clockwise).

The integrals use Green's theorem, ∫∫ f dA = ∮ F dz with ∂F/∂y = f, on every segment: exact
for the lines (Gauss–Legendre with three points integrates their cubics exactly) and, along
an arc of at most 90°, to about 1e-15 with twelve points, which is exact in double precision.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

__all__ = ["Outline", "corner_ring", "circle_ring", "polygon_ring", "prepare", "moments",
           "polyline", "extent", "edges", "plastic_moduli"]

_GL3_X, _GL3_W = np.polynomial.legendre.leggauss(3)
_GL12_X, _GL12_W = np.polynomial.legendre.leggauss(12)
#: The largest angle one chord of an arc spans in a polyline, and of a whole circle. The
#: corners between the chords are pushed out from the arc so that the polygon's area is the
#: arc's: the polyline's area is the section's, to round-off.
CHORD = math.radians(10.0)
CIRCLE_CHORD = math.radians(4.0)


def polygon_ring(points):
    """The ring of straight lines through ``points`` (a sequence of (y, z)), closed."""
    pts = [(float(p[0]), float(p[1])) for p in points]
    return tuple(("L", pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts)))


def circle_ring(yc, zc, r, clockwise=False):
    """A whole circle as four quarter arcs, anticlockwise (or clockwise, for a hole)."""
    sign = -1.0 if clockwise else 1.0
    quarter = math.pi / 2
    return tuple(("A", (yc, zc), r, sign * k * quarter, sign * (k + 1) * quarter)
                 for k in range(4))


def corner_ring(corners):
    """The ring through ``corners``, each (y, z, radius): a sharp polygon whose corners with a
    radius are rounded by an arc of that radius tangent to both sides, as a rolled section's
    root fillets, toe radii and rounded box corners are. The polygon runs anticlockwise for an
    outer boundary and clockwise for a hole; a corner turning the other way is rounded with
    its arc's centre on the inside of the turn all the same, so concave fillets and convex
    corners are both rounded. Radii too big for their sides raise ValueError."""
    n = len(corners)
    pts = [(float(c[0]), float(c[1])) for c in corners]
    starts, ends, arcs = [], [], []
    for i in range(n):
        (py, pz), (vy, vz), (qy, qz) = pts[i - 1], pts[i], pts[(i + 1) % n]
        r = float(corners[i][2])
        d1y, d1z, d2y, d2z = vy - py, vz - pz, qy - vy, qz - vz
        l1, l2 = math.hypot(d1y, d1z), math.hypot(d2y, d2z)
        if l1 == 0 or l2 == 0:
            raise ValueError("two corners of the outline are at the same place")
        d1y, d1z, d2y, d2z = d1y / l1, d1z / l1, d2y / l2, d2z / l2
        cross = d1y * d2z - d1z * d2y
        turn = math.atan2(abs(cross), d1y * d2y + d1z * d2z)  # 0 to pi
        if r <= 0 or turn < 1e-12:  # sharp, or a straight corner with nothing to round
            starts.append((vy, vz)), ends.append((vy, vz)), arcs.append(None)
            continue
        reach = r * math.tan(turn / 2)
        t1 = (vy - d1y * reach, vz - d1z * reach)
        t2 = (vy + d2y * reach, vz + d2z * reach)
        # the centre is on the inside of the turn: left of the incoming side for a left turn
        ny, nz = (-d1z, d1y) if cross > 0 else (d1z, -d1y)
        centre = (t1[0] + ny * r, t1[1] + nz * r)
        a0 = math.atan2(t1[1] - centre[1], t1[0] - centre[0])
        a1 = a0 + (turn if cross > 0 else -turn)
        starts.append(t1), ends.append(t2)
        arcs.append(("A", centre, r, a0, a1))
    segments = []
    for i in range(n):
        if arcs[i] is not None:
            segments.append(arcs[i])
        (ay, az), (by, bz) = ends[i], starts[(i + 1) % n]
        fy, fz = pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1]
        if (by - ay) * fy + (bz - az) * fz < -1e-12 * (fy * fy + fz * fz):
            raise ValueError("a radius is too big for the sides it rounds")
        if math.hypot(by - ay, bz - az) > 1e-15:
            segments.append(("L", (ay, az), (by, bz)))
    return tuple(segments)


@dataclass(frozen=True)
class Outline:
    """Rings prepared for the integrals: their lines as an array (n, 4) of y0, z0, y1, z1,
    and their arcs, each at most 90°, as an array (m, 5) of yc, zc, r, a0, a1."""

    rings: tuple
    lines: np.ndarray
    arcs: np.ndarray


def prepare(rings):
    """The Outline of ``rings``."""
    lines, arcs = [], []
    for ring in rings:
        for seg in ring:
            if seg[0] == "L":
                lines.append((*seg[1], *seg[2]))
            else:
                _, (yc, zc), r, a0, a1 = seg
                pieces = max(1, math.ceil(abs(a1 - a0) / (math.pi / 2) - 1e-9))
                step = (a1 - a0) / pieces
                arcs.extend((yc, zc, r, a0 + k * step, a0 + (k + 1) * step)
                            for k in range(pieces))
    return Outline(rings, np.array(lines, dtype=float).reshape(-1, 4),
                   np.array(arcs, dtype=float).reshape(-1, 5))


def moments(shape):
    """(A, ∫y dA, ∫z dA, ∫y² dA, ∫z² dA, ∫yz dA) over the material of an Outline."""
    lines, arcs = shape.lines, shape.arcs
    s = (_GL3_X + 1) / 2
    y = [(lines[:, 0:1] + s * (lines[:, 2:3] - lines[:, 0:1])).ravel()]
    z = [(lines[:, 1:2] + s * (lines[:, 3:4] - lines[:, 1:2])).ravel()]
    dz = [((lines[:, 3:4] - lines[:, 1:2]) * (_GL3_W / 2)).ravel()]
    if len(arcs):
        yc, zc, r, a0, a1 = (arcs[:, k:k + 1] for k in range(5))
        half = (a1 - a0) / 2
        theta = (a0 + a1) / 2 + half * _GL12_X
        cos = np.cos(theta)
        y.append((yc + r * cos).ravel())
        z.append((zc + r * np.sin(theta)).ravel())
        dz.append((r * cos * half * _GL12_W).ravel())
    y, z, dz = np.concatenate(y), np.concatenate(z), np.concatenate(dz)
    yd = y * dz
    yyd = y * yd
    return (float(yd.sum()), float(yyd.sum()) / 2, float(z @ yd), float(y @ yyd) / 3,
            float((z * z) @ yd), float(z @ yyd) / 2)


def _fan_factor(count, step):
    """How far out (as a multiple of the radius) the corners between an arc's two ends go, so
    that its polygon of ``count`` chords has the arc's area: the fan's area is the sector's
    when 2 k sin s + (count - 2) k² sin s = count s."""
    s = abs(step)
    a, b, c = (count - 2) * math.sin(s), 2 * math.sin(s), -count * s
    return -c / b if a == 0 else (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)


def polyline(rings, offset=(0.0, 0.0), chord=CHORD, circle_chord=CIRCLE_CHORD):
    """Each ring as an array (n, 2) of its corners, moved by ``offset``, the first not
    repeated at the end: the arcs as chords of at most ``chord`` radians (a whole circle's of
    ``circle_chord``), the corners between their ends pushed out so that the polygon's area is
    the arc's."""
    out = []
    oy, oz = offset
    for ring in rings:
        whole = (len(ring) == 4 and all(seg[0] == "A" for seg in ring)
                 and abs(abs(ring[-1][4] - ring[0][3]) - 2 * math.pi) < 1e-9)
        if whole:
            _, (yc, zc), r, a0, _ = ring[0]
            count = math.ceil(2 * math.pi / circle_chord - 1e-9)
            step = (ring[-1][4] - a0) / count
            radius = r * math.sqrt(abs(step) / math.sin(abs(step)))
            theta = a0 + step * np.arange(count)
            out.append(np.column_stack([yc + oy + radius * np.cos(theta),
                                        zc + oz + radius * np.sin(theta)]))
            continue
        # each segment's corners, as a centre, radius and angle: a line's start is its own
        # centre at radius 0
        cy, cz, rad, start, step, counts, fan = [], [], [], [], [], [], []
        for seg in ring:
            if seg[0] == "L":
                (y0, z0) = seg[1]
                cy.append(y0), cz.append(z0), rad.append(0.0), start.append(0.0)
                step.append(0.0), counts.append(1), fan.append(1.0)
            else:
                _, (yc, zc), r, a0, a1 = seg
                count = max(2, math.ceil(abs(a1 - a0) / chord - 1e-9))
                cy.append(yc), cz.append(zc), start.append(a0)
                step.append((a1 - a0) / count), counts.append(count)
                rad.append(r), fan.append(_fan_factor(count, (a1 - a0) / count))
        counts = np.array(counts)
        first = np.repeat(np.cumsum(counts) - counts, counts)
        k = np.arange(int(counts.sum())) - first
        steps = np.repeat(step, counts)
        theta = np.repeat(start, counts) + steps * k
        # an arc's first corner is on it, those after it pushed out
        radius = np.repeat(rad, counts) * np.where(k > 0, np.repeat(fan, counts), 1.0)
        pts = np.column_stack([np.repeat(cy, counts) + oy + radius * np.cos(theta),
                               np.repeat(cz, counts) + oz + radius * np.sin(theta)])
        # a corner that repeats the next (an arc's end where a line starts)
        gap = np.abs(np.diff(pts, axis=0, append=pts[:1])).max(axis=1)
        out.append(pts[gap > 1e-15])
    return tuple(out)


def extent(shape, angles, origin=(0.0, 0.0)):
    """(lowest, highest), each an array over ``angles`` (radians from y), of an Outline's
    material projected on each direction, from ``origin``: exact, the arcs' own extremes
    included."""
    angles = np.atleast_1d(np.asarray(angles, dtype=float))[:, None]
    c, s = np.cos(angles), np.sin(angles)
    oy, oz = origin
    lines, arcs = shape.lines, shape.arcs
    ys = np.concatenate([lines[:, 0], lines[:, 2]]) - oy
    zs = np.concatenate([lines[:, 1], lines[:, 3]]) - oz
    values = [ys * c + zs * s]
    if len(arcs):
        yc, zc, r, a0, a1 = arcs.T
        centre = (yc - oy) * c + (zc - oz) * s
        values.append(centre + r * np.cos(a0 - angles))
        values.append(centre + r * np.cos(a1 - angles))
        lo, hi = np.minimum(a0, a1), np.maximum(a0, a1)
        for shift, sign in ((0.0, 1.0), (math.pi, -1.0)):
            # the direction (or its opposite) within an arc's sweep: its extreme is r out
            target = angles + shift
            k = np.ceil((lo - target) / (2 * math.pi))
            within = target + 2 * math.pi * k <= hi
            values.append(np.where(within, centre + sign * r, centre))
    every = np.concatenate(values, axis=1)
    return every.min(axis=1), every.max(axis=1)


def plastic_moduli(edges, angles):
    """The plastic moduli of polygons, given by their ``edges`` (edges() of polyline's
    arrays, about the centroid), for bending about the axes at ``angles`` (radians from y):
    for each, the equal-area axis parallel to it, found exactly (the area on one side of a cut
    is quadratic in the cut's place between two corners), then ∫ |distance| dA. Returns
    (the moduli, the equal-area axes' distances from the origin, along their normals), each
    an array over ``angles``."""
    y0, z0, y1, z1 = edges
    angles = np.asarray(angles, dtype=float)[:, None]
    c, s = np.cos(angles), np.sin(angles)
    # u along each axis, v across it: the cuts are lines of constant v
    u0, v0 = y0 * c + z0 * s, z0 * c - y0 * s
    u1, v1 = y1 * c + z1 * s, z1 * c - y1 * s
    span = v1 - v0
    size = float(np.max(np.abs(y0)) + np.max(np.abs(z0)))
    # an edge along a cut is no part of ∮ u dv: one only round-off off it isn't either
    along = np.abs(span) <= 1e-12 * size
    span = np.where(along, 1.0, span)
    # ∫∫ f(v) dA = ∮ u f(v) dv, and on each edge u dv = (alpha + beta v) dv from lo to hi
    beta = np.where(along, 0.0, (u1 - u0) / span)
    sign = np.sign(span)
    alpha = np.where(along, 0.0, (u0 - beta * v0) * sign)
    beta = beta * sign
    lo, hi = np.minimum(v0, v1), np.maximum(v0, v1)

    def area_below(x, lo, hi, alpha, beta):  # the area where v < x
        top = np.minimum(np.maximum(x, lo), hi)
        return np.sum(alpha * (top - lo) + beta * (top * top - lo * lo) / 2, axis=-1)

    total = np.sum(alpha * (hi - lo) + beta * (hi * hi - lo * lo) / 2, axis=1)
    x = np.zeros(len(angles))
    # the origin's own axis, if it halves the area, as a symmetric section's does
    off = np.abs(area_below(np.zeros((len(angles), 1)), lo, hi, alpha, beta) - total / 2) \
        > 1e-12 * np.abs(total)
    if off.any():
        levels = np.sort(v0[off], axis=1)
        below = area_below(levels[:, :, None], lo[off][:, None, :], hi[off][:, None, :],
                           alpha[off][:, None, :], beta[off][:, None, :])
        for j, row in enumerate(np.nonzero(off)[0]):
            half = total[row] / 2
            k = min(max(int(np.searchsorted(below[j], half)) - 1, 0), levels.shape[1] - 2)
            lk, lk1 = float(levels[j, k]), float(levels[j, k + 1])
            across = (lo[row] <= lk) & (hi[row] >= lk1)
            a, b = float(alpha[row][across].sum()), float(beta[row][across].sum())
            # below + a (x - lk) + b (x² - lk²) / 2 = half, for x in [lk, lk1]: a + b v is
            # the width there
            x[row] = _root(b / 2, a, float(below[j, k]) - a * lk - b * lk * lk / 2 - half,
                           lk, lk1)
    xc = x[:, None]
    cut = np.minimum(np.maximum(xc, lo), hi)

    def first(p, q):  # ∫ (alpha + beta v)(v - x) dv from p to q, on each edge
        return np.sum(alpha * ((q * q - p * p) / 2 - xc * (q - p))
                      + beta * ((q ** 3 - p ** 3) / 3 - xc * (q * q - p * p) / 2), axis=1)

    return first(cut, hi) - first(lo, cut), x


def _root(qa, qb, qc, lo, hi):
    """The root of qa x² + qb x + qc in [lo, hi] (to round-off)."""
    if qa == 0 or abs(qa) * (hi - lo) <= 1e-12 * abs(qb):
        x = -qc / qb if qb else lo
    else:
        root = math.sqrt(max(qb * qb - 4 * qa * qc, 0.0))
        q = -(qb + math.copysign(root, qb)) / 2
        candidates = [q / qa] + ([qc / q] if q else [])
        x = min(candidates, key=lambda r: max(lo - r, r - hi, 0.0))
    return min(max(x, lo), hi)


def edges(points):
    """The edges of polyline's polygons as four arrays, y0, z0, y1, z1, for
    plastic_modulus."""
    start = np.concatenate(points)
    end = np.concatenate([np.roll(p, -1, axis=0) for p in points])
    return start[:, 0], start[:, 1], end[:, 0], end[:, 1]
