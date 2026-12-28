"""The section shapes: their sizes (params), how each is checked, and its outline.

Every size is in metres, as a project keeps it; a flange slope is in percent. Each shape is
drawn in its own axes, y across (to the right) and z up, from a reference corner at (0, 0),
the bottom left of the box around it:

- ``i``, an I or H: the bottom flange (b2 × tf2) on z = 0, the web (tw) up the middle and the
  top flange (b × tf) at the top, h deep; root fillets r between web and flanges. A sloped
  flange (S shapes, IPN) is tf thick halfway along its outstand, from the face of the web to
  the tip, thicker towards the web by ``slope`` percent, its tip's inner corner rounded by r2.
- ``channel``, a U: the back of the web on y = 0 and the flanges reaching to +y, b wide; a
  sloped flange (UPN, AISC C and MC) is tf thick at b / 2 from the back, as EN 10365 and DIN
  1026 measure it (an average over the full width, as AISC's is); root fillets r and toe
  radii r2.
- ``tee``, a T: the flange (b × tf) on top, the stem (tw) down the middle to z = 0, h deep.
- ``angle``, an L: the heel at (0, 0), the leg b along +y and the leg h along +z, both t
  thick; the root radius r1 in the inside corner and toe radii r2 at the legs' inner tips.
- ``box``, a rectangular hollow section (RHS, SHS): b along y, h along z, wall t; outer corner
  radius ro and inner ri. Left out, ro is 1.5 t and ri 1.0 t, as EN 10210-2 takes them for
  hot-finished sections; with ro alone, ri is ro - t (EN 10219-2, AISC HSS).
- ``outline``, a custom outline: ``rings``, closed polylines of (y, z) corners, the first the
  outer boundary and the rest holes.

The rectangle (b along y, h along z), circle (d) and pipe (d, t) are drawn the same way.
"""

from __future__ import annotations

import math

import numpy as np

from . import geometry

__all__ = ["NEW_SHAPES", "NEW_SHAPE_PARAMS", "SHAPE_WORDS", "check_params", "rings_of",
           "box_radii", "MOST_CORNERS"]

#: The shapes this module adds to the rectangle, circle, pipe and general section.
NEW_SHAPES = ("i", "channel", "tee", "angle", "box", "outline")

#: Each new shape's sizes, as (key, label, unit quantity, required), as
#: flexus.core.model.project.SHAPE_PARAMS lists the others'. A slope's quantity is None: it is
#: in percent, which no unit changes.
NEW_SHAPE_PARAMS = {
    "i": (("h", "Depth h", "dim", True), ("b", "Flange width b", "dim", True),
          ("tw", "Web thickness tw", "dim", True), ("tf", "Flange thickness tf", "dim", True),
          ("r", "Root radius r", "dim", False),
          ("b2", "Bottom flange width b2", "dim", False),
          ("tf2", "Bottom flange thickness tf2", "dim", False),
          ("slope", "Flange slope", None, False), ("r2", "Toe radius r2", "dim", False)),
    "channel": (("h", "Depth h", "dim", True), ("b", "Flange width b", "dim", True),
                ("tw", "Web thickness tw", "dim", True),
                ("tf", "Flange thickness tf", "dim", True),
                ("r", "Root radius r", "dim", False), ("r2", "Toe radius r2", "dim", False),
                ("slope", "Flange slope", None, False)),
    "tee": (("h", "Depth h", "dim", True), ("b", "Flange width b", "dim", True),
            ("tw", "Stem thickness tw", "dim", True), ("tf", "Flange thickness tf", "dim", True),
            ("r", "Root radius r", "dim", False)),
    "angle": (("h", "Leg h", "dim", True), ("b", "Leg b", "dim", True),
              ("t", "Thickness t", "dim", True), ("r1", "Root radius r1", "dim", False),
              ("r2", "Toe radius r2", "dim", False)),
    "box": (("h", "Depth h", "dim", True), ("b", "Width b", "dim", True),
            ("t", "Wall thickness t", "dim", True),
            ("ro", "Outer corner radius ro", "dim", False),
            ("ri", "Inner corner radius ri", "dim", False)),
    "outline": (("rings", "Outline", "dim", True),),
}

#: What each shape is called in a sentence.
SHAPE_WORDS = {"i": "I section", "channel": "channel", "tee": "tee", "angle": "angle",
               "box": "box", "outline": "custom outline"}

#: The most corners a custom outline may have, over all its rings.
MOST_CORNERS = 5000
#: Radii and slopes that may be 0 (a section without fillets, flanges without a slope).
_MAY_BE_ZERO = frozenset({"r", "r1", "r2", "ro", "ri", "slope"})


class ShapeError(ValueError):
    """Sizes a shape can't have, in a sentence for the person using the app."""


def _number(value, label):
    if isinstance(value, bool):
        raise ShapeError(f"{label} must be a number.")
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ShapeError(f"{label} must be a number.") from None
    if not math.isfinite(value):
        raise ShapeError(f"{label} must be a finite number.")
    return value


def check_params(shape, params):
    """The checked params of a new ``shape``: numbers, each in range, the optional ones left
    out where they were. Raises ShapeError, which says what to fix."""
    specs = NEW_SHAPE_PARAMS[shape]
    known = [key for key, *_ in specs]
    for key in params:
        if key not in known:
            raise ShapeError(f"A {SHAPE_WORDS[shape]} has no value called {key!r}.")
    if shape == "outline":
        if params.get("rings") is None:
            raise ShapeError("Outline is required.")
        return {"rings": check_rings(params["rings"])}
    clean = {}
    for key, label, _, required in specs:
        value = params.get(key)
        if value is None:
            if required:
                raise ShapeError(f"{label} is required.")
            continue
        value = _number(value, label)
        if key in _MAY_BE_ZERO:
            if value < 0:
                raise ShapeError(f"{label} can't be negative.")
        elif value <= 0:
            raise ShapeError(f"{label} must be greater than zero.")
        clean[key] = value
    _CHECKS[shape](clean)
    return clean


def _check_i(p):
    h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
    b2, tf2 = p.get("b2", b), p.get("tf2", tf)
    r, r2, s = p.get("r", 0.0), p.get("r2", 0.0), p.get("slope", 0.0) / 100
    if "b2" not in p and "tf2" not in p:
        if 2 * tf >= h:
            raise ShapeError("The flange thickness tf must be less than half the depth h.")
    elif tf + tf2 >= h:
        raise ShapeError("The flange thicknesses tf and tf2 must add up to less than the "
                         "depth h.")
    if tw >= min(b, b2):
        raise ShapeError("The web thickness tw must be less than the flange width"
                         f"{' b' if b <= b2 else ' b2'}.")
    if s >= 1:
        raise ShapeError("The flange slope must be less than 100 %.")
    roots = []
    for width, thick, name in ((b, tf, "tf"), (b2, tf2, "tf2")):
        out = (width - tw) / 2
        tip = thick - s * out / 2
        if tip <= 0:
            raise ShapeError("With that slope the flange would be no thickness at its tip: "
                             f"lower the slope or thicken {name}.")
        if r2 > tip:
            raise ShapeError("The toe radius r2 must be no more than the flange's thickness "
                             "at its tip.")
        if r + r2 > out * 1.0001:
            raise ShapeError("The root radius r is too big for the flange's outstand, "
                             "(b - tw) / 2.")
        roots.append(thick + s * out / 2)
    if 2 * r >= h - roots[0] - roots[1]:
        raise ShapeError("The root radius r is too big for the web's height between the "
                         "flanges.")


def _check_channel(p):
    h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
    r, r2, s = p.get("r", 0.0), p.get("r2", 0.0), p.get("slope", 0.0) / 100
    if 2 * tf >= h:
        raise ShapeError("The flange thickness tf must be less than half the depth h.")
    if tw >= b:
        raise ShapeError("The web thickness tw must be less than the flange width b.")
    if s >= 1:
        raise ShapeError("The flange slope must be less than 100 %.")
    tip = tf - s * b / 2
    root = tf + s * (b / 2 - tw)
    if tip <= 0:
        raise ShapeError("With that slope the flange would be no thickness at its tip: lower "
                         "the slope or thicken tf.")
    if r2 > tip:
        raise ShapeError("The toe radius r2 must be no more than the flange's thickness at "
                         "its tip.")
    if r + r2 > (b - tw) * 1.0001:
        raise ShapeError("The root radius r is too big for the flange's outstand, b - tw.")
    if 2 * r >= h - 2 * root:
        raise ShapeError("The root radius r is too big for the web's height between the "
                         "flanges.")


def _check_tee(p):
    h, b, tw, tf, r = p["h"], p["b"], p["tw"], p["tf"], p.get("r", 0.0)
    if tf >= h:
        raise ShapeError("The flange thickness tf must be less than the depth h.")
    if tw >= b:
        raise ShapeError("The stem thickness tw must be less than the flange width b.")
    if r > (b - tw) / 2 * 1.0001:
        raise ShapeError("The root radius r is too big for the flange's outstand, "
                         "(b - tw) / 2.")
    if r >= h - tf:
        raise ShapeError("The root radius r is too big for the stem's height under the "
                         "flange.")


def _check_angle(p):
    h, b, t = p["h"], p["b"], p["t"]
    r1, r2 = p.get("r1", 0.0), p.get("r2", 0.0)
    if t >= min(h, b):
        raise ShapeError("The thickness t must be less than each leg, h and b.")
    if r2 > t:
        raise ShapeError("The toe radius r2 must be no more than the thickness t.")
    if r1 + r2 > (min(h, b) - t) * 1.0001:
        raise ShapeError("The root radius r1 is too big for the legs: r1 + r2 must be no more "
                         "than the shorter leg less t.")


def box_radii(p):
    """(ro, ri) of a box with params ``p``: as given, or as the shapes module says."""
    t = p["t"]
    if "ro" not in p and "ri" not in p:
        return 1.5 * t, 1.0 * t
    ro = p.get("ro", 0.0)
    ri = p["ri"] if "ri" in p else max(ro - t, 0.0)
    return ro, ri


def _check_box(p):
    h, b, t = p["h"], p["b"], p["t"]
    if 2 * t >= min(h, b):
        raise ShapeError("The wall thickness t must be less than half the width b and the "
                         "depth h.")
    ro, ri = box_radii(p)
    if ro > min(h, b) / 2:
        raise ShapeError("The outer corner radius ro must be no more than half the smaller of "
                         "b and h.")
    if ri > (min(h, b) - 2 * t) / 2:
        raise ShapeError("The inner corner radius ri must be no more than half the smaller of "
                         "b - 2t and h - 2t.")
    if ri > 0 and ro < ri - 1e-12 * t:
        raise ShapeError("The outer corner radius ro can't be less than the inner one, ri.")


_CHECKS = {"i": _check_i, "channel": _check_channel, "tee": _check_tee,
           "angle": _check_angle, "box": _check_box}


# ---- custom outlines ---------------------------------------------------------------------

def check_rings(rings):
    """``rings`` as a custom outline keeps them: a tuple of rings, each a tuple of (y, z)
    corners in metres, a corner repeating the one before it (or the first, at the end) left
    out. Refuses, with ShapeError, rings that aren't polygons, a ring that crosses itself or
    another, a hole outside the outer boundary and holes inside each other."""
    if not isinstance(rings, (list, tuple)) or not rings:
        raise ShapeError("A custom outline needs its outer boundary: a list of rings, each a "
                         "list of [y, z] corners.")
    clean = []
    total = 0
    for k, ring in enumerate(rings, 1):
        if not isinstance(ring, (list, tuple)):
            raise ShapeError(f"Ring {k} of the custom outline must be a list of [y, z] "
                             "corners.")
        points = []
        for corner in ring:
            if not isinstance(corner, (list, tuple)) or len(corner) != 2:
                raise ShapeError(f"Each corner of ring {k} of the custom outline must be a "
                                 "pair [y, z].")
            y = _number(corner[0], "Each coordinate of the custom outline")
            z = _number(corner[1], "Each coordinate of the custom outline")
            if not points or (y, z) != points[-1]:
                points.append((y, z))
        if len(points) > 1 and points[0] == points[-1]:
            points.pop()
        if len(points) < 3:
            raise ShapeError(f"Ring {k} of the custom outline needs at least three corners.")
        total += len(points)
        clean.append(tuple(points))
    if total > MOST_CORNERS:
        raise ShapeError(f"A custom outline may have at most {MOST_CORNERS} corners, not "
                         f"{total}.")
    for k, ring in enumerate(clean, 1):
        if abs(_signed_area(ring)) <= 1e-12 * _box_size(ring) ** 2:
            raise ShapeError(f"Ring {k} of the custom outline encloses no area.")
    _check_crossings(clean)
    outer = clean[0]
    for k, hole in enumerate(clean[1:], 2):
        if not _inside(hole[0], outer):
            raise ShapeError(f"Hole {k - 1} of the custom outline is outside its outer "
                             "boundary.")
        for other in clean[1:k - 1]:
            if _inside(hole[0], other) or _inside(other[0], hole):
                raise ShapeError("Two holes of the custom outline overlap.")
    return tuple(clean)


def _signed_area(ring):
    total = 0.0
    for (y0, z0), (y1, z1) in zip(ring, ring[1:] + ring[:1], strict=True):
        total += y0 * z1 - y1 * z0
    return total / 2


def _box_size(ring):
    ys = [p[0] for p in ring]
    zs = [p[1] for p in ring]
    return max(max(ys) - min(ys), max(zs) - min(zs), 1e-300)


def _inside(point, ring):
    """Whether ``point`` is inside ``ring`` (even-odd rule)."""
    y, z = point
    inside = False
    for (y0, z0), (y1, z1) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (z0 > z) != (z1 > z):
            cross = y0 + (z - z0) * (y1 - y0) / (z1 - z0)
            if y < cross:
                inside = not inside
    return inside


def _check_crossings(rings):
    """Refuse edges that cross, but for the two edges that share each corner."""
    starts, ends, ring_of, index = [], [], [], []
    for k, ring in enumerate(rings):
        n = len(ring)
        for i in range(n):
            starts.append(ring[i])
            ends.append(ring[(i + 1) % n])
            ring_of.append(k)
            index.append(i)
    p = np.array(starts)
    q = np.array(ends)
    ring_of = np.array(ring_of)
    index = np.array(index)
    sizes = np.array([len(r) for r in rings])[ring_of]
    scale = max(_box_size(r) for r in rings)
    eps = 1e-12 * scale * scale
    n = len(p)
    # every pair (i < j), a block of rows at a time to keep memory small
    block = max(1, 2_000_000 // max(n, 1))
    for start in range(0, n, block):
        rows = slice(start, min(n, start + block))
        a, b = p[rows, None, :], q[rows, None, :]
        c, d = p[None, :, :], q[None, :, :]

        def orient(u, v, w):
            return ((v[..., 0] - u[..., 0]) * (w[..., 1] - u[..., 1])
                    - (v[..., 1] - u[..., 1]) * (w[..., 0] - u[..., 0]))

        o1, o2 = orient(a, b, c), orient(a, b, d)
        o3, o4 = orient(c, d, a), orient(c, d, b)
        proper = ((o1 > eps) & (o2 < -eps) | (o1 < -eps) & (o2 > eps)) & \
                 ((o3 > eps) & (o4 < -eps) | (o3 < -eps) & (o4 > eps))
        i = np.arange(rows.start, rows.stop)[:, None]
        j = np.arange(n)[None, :]
        same = ring_of[i] == ring_of[j]
        gap = np.abs(index[i] - index[j])
        neighbours = same & ((gap == 1) | (gap == sizes[i] - 1))
        hit = proper & (j > i) & ~neighbours
        if hit.any():
            ii, jj = np.argwhere(hit)[0]
            ii += rows.start
            ki, kj = ring_of[ii], ring_of[jj]
            if ki == kj:
                where = "its outer boundary" if ki == 0 else f"hole {ki}"
                raise ShapeError(f"The custom outline crosses itself: {where} has edges "
                                 "that cross.")
            if 0 in (ki, kj):
                raise ShapeError("A hole of the custom outline crosses its outer boundary.")
            raise ShapeError("Two holes of the custom outline cross each other.")


def _oriented(ring, anticlockwise):
    area = _signed_area(ring)
    return ring if (area > 0) == anticlockwise else ring[::-1]


# ---- outlines ----------------------------------------------------------------------------

def rings_of(shape, p):
    """The rings (flexus.core.sections.geometry) of a shape with checked params ``p``, drawn
    from its reference corner at (0, 0)."""
    return _BUILD[shape](p)


def _rectangle(p):
    b, h = p["b"], p["h"]
    return (geometry.polygon_ring([(0, 0), (b, 0), (b, h), (0, h)]),)


def _circle(p):
    r = p["d"] / 2
    return (geometry.circle_ring(r, r, r),)


def _pipe(p):
    r = p["d"] / 2
    return (geometry.circle_ring(r, r, r), geometry.circle_ring(r, r, r - p["t"], True))


def _i(p):
    h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
    b2, tf2 = p.get("b2", b), p.get("tf2", tf)
    r, r2, s = p.get("r", 0.0), p.get("r2", 0.0), p.get("slope", 0.0) / 100
    yw = max(b, b2) / 2
    left, right = yw - tw / 2, yw + tw / 2
    top_out, bot_out = (b - tw) / 2, (b2 - tw) / 2
    top_tip, top_root = tf - s * top_out / 2, tf + s * top_out / 2
    bot_tip, bot_root = tf2 - s * bot_out / 2, tf2 + s * bot_out / 2
    corners = [(yw - b2 / 2, 0.0, 0.0), (yw + b2 / 2, 0.0, 0.0), (yw + b2 / 2, bot_tip, r2),
               (right, bot_root, r), (right, h - top_root, r), (yw + b / 2, h - top_tip, r2),
               (yw + b / 2, h, 0.0), (yw - b / 2, h, 0.0), (yw - b / 2, h - top_tip, r2),
               (left, h - top_root, r), (left, bot_root, r), (yw - b2 / 2, bot_tip, r2)]
    return (geometry.corner_ring(corners),)


def _channel(p):
    h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
    r, r2, s = p.get("r", 0.0), p.get("r2", 0.0), p.get("slope", 0.0) / 100

    def t(y):
        return tf + s * (b / 2 - y)

    corners = [(0.0, 0.0, 0.0), (b, 0.0, 0.0), (b, t(b), r2), (tw, t(tw), r),
               (tw, h - t(tw), r), (b, h - t(b), r2), (b, h, 0.0), (0.0, h, 0.0)]
    return (geometry.corner_ring(corners),)


def _tee(p):
    h, b, tw, tf, r = p["h"], p["b"], p["tw"], p["tf"], p.get("r", 0.0)
    yw = b / 2
    corners = [(yw - tw / 2, 0.0, 0.0), (yw + tw / 2, 0.0, 0.0), (yw + tw / 2, h - tf, r),
               (b, h - tf, 0.0), (b, h, 0.0), (0.0, h, 0.0), (0.0, h - tf, 0.0),
               (yw - tw / 2, h - tf, r)]
    return (geometry.corner_ring(corners),)


def _angle(p):
    h, b, t = p["h"], p["b"], p["t"]
    r1, r2 = p.get("r1", 0.0), p.get("r2", 0.0)
    corners = [(0.0, 0.0, 0.0), (b, 0.0, 0.0), (b, t, r2), (t, t, r1), (t, h, r2),
               (0.0, h, 0.0)]
    return (geometry.corner_ring(corners),)


def _box(p):
    h, b, t = p["h"], p["b"], p["t"]
    ro, ri = box_radii(p)
    outer = geometry.corner_ring([(0.0, 0.0, ro), (b, 0.0, ro), (b, h, ro), (0.0, h, ro)])
    inner = geometry.corner_ring([(t, t, ri), (t, h - t, ri), (b - t, h - t, ri),
                                  (b - t, t, ri)])
    return outer, inner


def _outline(p):
    rings = p["rings"]
    ys = [y for y, _ in rings[0]]
    zs = [z for _, z in rings[0]]
    y0, z0 = min(ys), min(zs)
    out = []
    for k, ring in enumerate(rings):
        moved = [(y - y0, z - z0) for y, z in ring]
        out.append(geometry.polygon_ring(_oriented(moved, anticlockwise=k == 0)))
    return tuple(out)


_BUILD = {"rectangle": _rectangle, "circle": _circle, "pipe": _pipe, "i": _i,
          "channel": _channel, "tee": _tee, "angle": _angle, "box": _box, "outline": _outline}
