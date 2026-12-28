"""Members as solids, for a 3D view's Solid mode, as plain arrays, for any front end.

A member's solid is its section's outline (flexus.core.sections.outline, coarse: arcs in chords
of 30 degrees, a circle in 24) set at each station along the member and joined from one to the
next, then closed by a cap at each end, so a hollow section shows its walls. The outline is in
the section's own axes, turned by the member's roll alone (Project.section_axes), not by the
principal angle the analysis turns it by. A general section has no outline: it is drawn as a
square of its area, and its stress isn't drawn.

Each section is worked out once (profile): its walls' points, each with the normal that shades
it, a sharp corner as two points, one for each side, so an I's flanges are flat and a tube is
round; its caps' triangles; and the corners drawn as lines along the member. A whole model is
one Solid, however many members: the profiles of its members laid end to end, its points the
line points of the view's members (viz.Lines) moved out by their outlines.

Over a result the stations are the points the line view samples along each member, so the
solid bends as the line does: deflect() gives how far each of the solid's points moves for the
line points' movement, the section turned with the line's tangent at its station (plane
sections stay plane and square to the axis, as a beam's do), so a frame of a playing mode is
one multiplication, as it is for the lines. The section's twist isn't drawn. normal_stress()
gives the normal stress at each point of the surface, N/A + My.v/Iy - Mz.u/Iz, from the static
results' diagrams at its station, with (u, v) the point's place in the section's principal
axes, which the analysis takes as the member's y and z.

The model is drawn with the project's sections (shapes), and a result with those it was solved
with (solved_shapes): results stay on show, greyed, after an edit has made them out of date,
and a section changed since has another outline than the one their forces and stresses are of.

Everything here is NumPy, with no UI toolkit, so it is tested without a display.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..core import sections, units
from ..core.geometry import VERTICAL_LIMIT
from ..core.model.project import VERTICAL_UP

__all__ = ["FEATURE_ANGLE", "LIMIT", "Profile", "Shapes", "Solid", "build", "deflect",
           "extremes", "limit_note", "normal_stress", "point_values", "polylines", "profile",
           "section_axes", "shapes", "solved_shapes", "square_note", "triangle_count"]

#: A corner of an outline that turns more than this is sharp: its two sides are shaded flat,
#: each with its own normal, and a line is drawn along the member there. One that turns less,
#: as between the chords of an arc, is shaded round. As the design's renders draw the edges.
FEATURE_ANGLE = 40.0
#: The most triangles a view draws as solids. Above it, the view draws the members as lines,
#: and says why (limit_note). Measured off screen on a laptop's integrated graphics: the
#: footbridge's 131 members (24 000 triangles, 108 000 over a result) and the tower's 336
#: switch to solids in 25 ms; a grid of 12 400 IPE members, 1.1 million triangles, in
#: 0.5 s; and over a result, 0.9 million triangles take 0.4 s to work out and 42 ms a
#: frame to play, 2.2 million 1.0 s and 91 ms. A million keeps a switch well under a second
#: and a mode playing at over 20 frames a second.
LIMIT = 1_000_000
#: Two stresses this close, relatively, are the same but for round-off.
_TIE = 1e-9


@dataclass(frozen=True, eq=False)
class Profile:
    """A section's outline as a solid is built from it, in the section's own axes (y, z), from
    its centroid, in metres.

    ``wall`` are the points of its walls, each with its outward ``normal``, a unit vector: a
    sharp corner (FEATURE_ANGLE) is two points, one for each side, a round one is one. Each of
    ``sides`` is a side of the outline, a pair of wall points, the material on its left going
    from the first to the second. ``cap`` are the outline's corners and ``triangles`` fill the
    material between them, anticlockwise. ``creases`` are the wall points at sharp corners,
    one for each, where a line is drawn along the member, and ``corners`` the wall point at
    each of the cap's corners. ``reach`` is how far the outline goes from the centroid;
    ``square`` says it is a general section's square."""

    wall: np.ndarray
    normals: np.ndarray
    sides: np.ndarray
    cap: np.ndarray
    triangles: np.ndarray
    creases: np.ndarray
    corners: np.ndarray
    reach: float
    square: bool = False

    @property
    def area(self):
        """The area of its outline, from its caps' triangles."""
        a, b, c = (self.cap[self.triangles[:, k]] for k in range(3))
        return float(np.sum(_cross2(b - a, c - a)) / 2)


#: The profiles worked out, by section shape and sizes: each is worked out once.
_PROFILES = {}


def profile(definition):
    """The Profile of a section, ``definition`` a SectionDef: worked out once for each shape
    and sizes. A general section's is a square of its area."""
    square = definition.shape == "general"
    key = (sections.params_key(definition), square)
    found = _PROFILES.get(key)
    if found is None:
        if square:
            half = math.sqrt(float(definition.params["A"])) / 2
            rings = (np.array([(-half, -half), (half, -half), (half, half), (-half, half)]),)
        else:
            rings = sections.outline(definition, coarse=True)
        if len(_PROFILES) >= 1024:
            _PROFILES.clear()
        found = _PROFILES[key] = _make_profile(rings, square)
    return found


def _cross2(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def _make_profile(rings, square):
    rings = [np.asarray(ring, dtype=float) for ring in rings]
    sharp_cos = math.cos(math.radians(FEATURE_ANGLE))
    wall, normals, sides, creases, corners = [], [], [], [], []
    for ring in rings:
        n = len(ring)
        along = np.roll(ring, -1, axis=0) - ring              # side k from corner k to k + 1
        along /= np.linalg.norm(along, axis=1)[:, None]
        outward = np.column_stack([along[:, 1], -along[:, 0]])  # on the right: off the material
        before = np.roll(outward, 1, axis=0)                  # the side that ends at corner k
        sharp = np.einsum("ij,ij->i", before, outward) < sharp_cos
        first = len(wall)
        # Corner k's wall points: one, with the two sides' normals averaged, or two, the side
        # ending there's then the side starting there's.
        start_of = np.empty(n, dtype=np.int64)  # the point side k starts from
        end_of = np.empty(n, dtype=np.int64)    # the point side k - 1 ends at
        count = first
        for k in range(n):
            if sharp[k]:
                wall += [ring[k], ring[k]]
                normals += [before[k], outward[k]]
                end_of[k], start_of[k] = count, count + 1
                creases.append(count)
                count += 2
            else:
                mean = before[k] + outward[k]
                wall.append(ring[k])
                normals.append(mean / np.linalg.norm(mean))
                end_of[k] = start_of[k] = count
                count += 1
        sides += [(start_of[k], end_of[(k + 1) % n]) for k in range(n)]
        corners += list(end_of)
    cap = np.vstack(rings)
    try:
        triangles = _triangulate(rings)
    except ValueError:  # an outline too odd to cut up: its ends are left open
        triangles = np.zeros((0, 3), dtype=np.int64)
    return Profile(np.array(wall), np.array(normals), np.array(sides, dtype=np.int64), cap,
                   triangles, np.array(creases, dtype=np.int64),
                   np.array(corners, dtype=np.int64), float(np.linalg.norm(cap, axis=1).max()),
                   square)


# ---- filling an outline with triangles ------------------------------------------------------

def _triangulate(rings):
    """Triangles (t, 3), anticlockwise, of indices into the rings' points one after another,
    that fill the material: the outer ring anticlockwise, the holes clockwise. Each hole is
    joined to the outline by a cut to a corner it can see, then the outline is cut into
    triangles by its ears."""
    points = np.vstack(rings)
    starts = np.cumsum([0] + [len(r) for r in rings])
    polygon = list(range(starts[0], starts[1]))
    holes = [list(range(starts[k], starts[k + 1])) for k in range(1, len(rings))]
    holes.sort(key=lambda hole: -points[hole, 0].max())
    for hole in holes:
        polygon = _bridge(points, polygon, hole)
    return np.array(_ears(points, polygon), dtype=np.int64).reshape(-1, 3)


def _bridge(points, polygon, hole):
    """``polygon`` with ``hole`` joined to it by a cut from the hole's corner furthest along y
    to a corner of the polygon that it can see (as in Eberly's "Triangulation by ear
    clipping"): one outline that goes round the hole too."""
    m = max(range(len(hole)), key=lambda k: (points[hole[k], 0], -points[hole[k], 1]))
    my, mz = points[hole[m]]
    best, edge = math.inf, None
    count = len(polygon)
    for i in range(count):
        a, b = points[polygon[i]], points[polygon[(i + 1) % count]]
        if (a[1] - mz) * (b[1] - mz) > 0 or a[1] == b[1]:
            continue
        y = a[0] + (mz - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
        if my <= y < best:
            best, edge = y, i
    if edge is None:
        raise ValueError("a hole of the outline isn't inside it")
    i, j = edge, (edge + 1) % count
    p = i if points[polygon[i], 0] > points[polygon[j], 0] else j
    hit = np.array([best, mz])
    candidate = points[polygon[p]]
    # A corner of the polygon inside the triangle (M, the hit, P) would block the cut to P:
    # then the cut goes to the one of those nearest the ray's direction.
    tri = (points[hole[m]], hit, candidate)
    blocking = []
    for k in range(count):
        if k == p or polygon[k] == polygon[p]:
            continue
        q = points[polygon[k]]
        if _inside(q, *tri)[0] and _reflex(points, polygon, k):
            d = q - points[hole[m]]
            blocking.append((math.atan2(abs(d[1]), d[0]), float(np.hypot(*d)), k))
    if blocking:
        p = min(blocking)[2]
    loop = hole[m:] + hole[:m] + [hole[m]]
    return polygon[:p + 1] + loop + polygon[p:]


def _reflex(points, polygon, k):
    a, b, c = (points[polygon[(k + d) % len(polygon)]] for d in (-1, 0, 1))
    return _cross2(b - a, c - b) <= 0


def _inside(q, a, b, c, eps=1e-12):
    """Whether ``q`` (n, 2) is inside the anticlockwise triangle (a, b, c), or on its sides:
    (n,) of bools."""
    q = np.atleast_2d(q)
    scale = eps * max(1.0, float(np.abs(np.array([a, b, c])).max())) ** 2
    return ((_cross2(b - a, q - a) >= -scale) & (_cross2(c - b, q - b) >= -scale)
            & (_cross2(a - c, q - c) >= -scale))


def _ears(points, polygon):
    """Cut the simple, anticlockwise ``polygon`` (indices into ``points``; a corner may come
    twice, where a hole was joined) into triangles, an ear at a time: a convex corner whose
    triangle has no other corner in it. A corner on a straight side is passed over."""
    index = np.asarray(polygon, dtype=np.int64)
    count = len(index)
    at = points[index]
    size = float(np.ptp(at, axis=0).max()) if count else 1.0
    flat = 1e-12 * size * size
    before = np.roll(np.arange(count), 1)
    after = np.roll(np.arange(count), -1)
    alive = np.ones(count, dtype=bool)

    def turn(k):
        a, c = before[k], after[k]
        return _cross2(at[k] - at[a], at[c] - at[k])

    reflex = np.array([turn(k) <= flat for k in range(count)], dtype=bool)
    triangles, left, k, misses = [], count, 0, 0
    while left > 3:
        a, c = before[k], after[k]
        bend = turn(k)
        ear = False
        if bend > flat:
            blockers = alive & reflex & (index != index[a]) & (index != index[k]) & (
                index != index[c])
            blockers[[a, k, c]] = False
            if blockers.any():
                near = np.flatnonzero(blockers)
                hits = _inside(at[near], at[a], at[k], at[c])
                # a corner at the same place as one of the ear's own, as where a hole joins
                same = (np.all(at[near] == at[a], axis=1) | np.all(at[near] == at[c], axis=1))
                ear = not (hits & ~same).any()
            else:
                ear = True
        if ear is False:
            k, misses = after[k], misses + 1
            if misses <= left:
                continue
            # No ear but at corners on straight sides, which the others' triangles take in
            # while there are any: one of them is dropped, as it has nothing to fill.
            flat_ones = [j for j in np.flatnonzero(alive) if abs(turn(j)) <= flat]
            if not flat_ones:
                raise ValueError("the outline couldn't be cut into triangles")
            k = flat_ones[0]
            a, c = before[k], after[k]
            ear = None
        if ear:
            triangles.append((index[a], index[k], index[c]))
        alive[k] = False
        after[a], before[c] = c, a
        left -= 1
        for j in (a, c):
            reflex[j] = turn(j) <= flat
        k, misses = a, 0
    if left == 3:
        a = k
        b, c = after[a], after[after[a]]
        if _cross2(at[b] - at[a], at[c] - at[b]) > flat:
            triangles.append((index[a], index[b], index[c]))
    return triangles


# ---- the members of a project ---------------------------------------------------------------

@dataclass(eq=False)
class Shapes:
    """What members are drawn as solids with: for each member of ``ids``, its
    Profile (``profiles[index[k]]``), its ``roll`` and its section's principal angle ``turn``
    (radians). ``squares`` are the general sections drawn as squares, by name, in order."""

    ids: list
    profiles: list
    index: np.ndarray       # (M,) int64 into profiles
    roll: np.ndarray        # (M,) radians
    turn: np.ndarray        # (M,) radians: the principal axes' angle from the section's y
    squares: tuple = ()

    def triangles_per(self, stations):
        """How many triangles each member's solid has with ``stations`` along it, (M,)."""
        per = np.array([2 * len(p.sides) * (stations - 1) + 2 * len(p.triangles)
                        for p in self.profiles], dtype=np.int64)
        return per[self.index] if len(self.ids) else np.zeros(0, dtype=np.int64)


def shapes(project, ids=None):
    """The Shapes of the members ``ids`` of ``project``, by default all of them, in its order,
    as the model is drawn. A member the project hasn't is left out."""
    def of(mid):
        member = project.members[mid]
        return member.section, project.sections[member.section], member.roll

    wanted = project.members if ids is None else ids
    return _shapes([mid for mid in wanted if mid in project.members], of)


def solved_shapes(results, ids=None):
    """The Shapes of the members ``ids`` of ``results`` (flexus.app.reports.Results), by
    default all of them, with the sections and rolls they were solved with, whatever has been
    edited since: what a result is drawn on. A member the results haven't is left out."""
    solved = results.mesh.solved_with
    return _shapes([mid for mid in (solved if ids is None else ids) if mid in solved],
                   solved.__getitem__)


def _shapes(ids, of):
    """The Shapes of the members ``ids``, ``of(id)`` giving each one's (section's name, the
    section, roll in degrees)."""
    made, profiles, index, roll, turn, squares = {}, [], [], [], [], []
    for mid in ids:
        name, definition, degrees = of(mid)
        if name not in made:
            made[name] = len(profiles)
            profiles.append(profile(definition))
            if definition.shape == "general":
                squares.append(name)
        index.append(made[name])
        roll.append(math.radians(degrees))
        turn.append(math.radians(definition.principal_angle))
    return Shapes(ids, profiles, np.array(index, dtype=np.int64), np.array(roll, dtype=float),
                  np.array(turn, dtype=float), tuple(sorted(squares)))


def triangle_count(shapes, stations):
    """How many triangles the members of ``shapes`` make as solids with ``stations`` along
    each."""
    return int(shapes.triangles_per(stations).sum())


def limit_note(members):
    """What a view says where it draws ``members`` members as lines, not solids."""
    return f"Too many members to draw as solids ({_thousands(members)}): drawing lines."


def square_note(names):
    """What a view says of the general sections ``names``, drawn as squares of their area."""
    if not names:
        return ""
    listed = ", ".join(names)
    noun = "section" if len(names) == 1 else "sections"
    return (f"Typed-in {noun} {listed} {'has' if len(names) == 1 else 'have'} no outline: "
            f"drawn as a square of {'its' if len(names) == 1 else 'their'} area.")


def _thousands(count):
    """12400 as "12 400", as the design writes large counts."""
    return f"{count:,}".replace(",", " ")


def section_axes(starts, ends, rolls):
    """The axes of members from ``starts`` to ``ends`` (M, 3) turned by ``rolls`` (radians),
    (M, 3, 3), each's rows its x, y and z, as Project.section_axes has them: z is up but for a
    vertical member, whose z points along -X turned."""
    along = np.asarray(ends, dtype=float) - np.asarray(starts, dtype=float)
    length = np.linalg.norm(along, axis=1)
    ex = along / np.where(length > 0, length, 1.0)[:, None]
    vertical = np.abs(along[:, 2]) > VERTICAL_LIMIT * length
    up = np.where(vertical[:, None], np.asarray(VERTICAL_UP, dtype=float), [0.0, 0.0, 1.0])
    z0 = up - np.einsum("ij,ij->i", up, ex)[:, None] * ex
    z0 /= np.linalg.norm(z0, axis=1)[:, None]
    y0 = np.cross(z0, ex)
    c, s = np.cos(rolls)[:, None], np.sin(rolls)[:, None]
    return np.stack([ex, c * y0 + s * z0, -s * y0 + c * z0], axis=1)


# ---- a model's solid ------------------------------------------------------------------------

@dataclass(eq=False)
class Solid:
    """Members drawn as one solid: ``points`` (V, 3) and their ``normals``, ``triangles``
    (T, 3) of indices into the points, anticlockwise from outside, each of member
    ``owner[t]`` (an index into ``ids``), and ``edges`` (E, 2), the lines along sharp
    corners and round each end of each member.

    Each point is of member ``member[v]``, at the point ``station[v]`` of the Lines it was
    built on, the ``step[v]``th of the ``stations`` along the member from its start, at (y, z)
    ``yz[v]`` in its section's own axes; ``same[v]`` is the first of its member's points at
    the same place (a sharp corner has a point for each side, and a cap its own), for a
    surface whose triangles join up through their corners, as a silhouette needs. ``axes``
    (M, 3, 3) are each member's x, y, z, ``lengths`` (M,) how long it is and ``reach`` (M,)
    how far its outline goes from its axis."""

    points: np.ndarray
    normals: np.ndarray
    triangles: np.ndarray
    owner: np.ndarray
    edges: np.ndarray
    ids: list
    member: np.ndarray
    station: np.ndarray
    step: np.ndarray
    yz: np.ndarray
    same: np.ndarray
    axes: np.ndarray
    reach: np.ndarray
    lengths: np.ndarray
    stations: int

    @property
    def volume(self):
        """The volume the triangles close, by the divergence theorem."""
        a, b, c = (self.points[self.triangles[:, k]] for k in range(3))
        return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def polylines(lines):
    """Each member's points along it in ``lines`` (viz.Lines), from its start to its end,
    (M, S): every member has as many segments, one after another, as viz's lines have."""
    members = len(lines.ids)
    if not members:
        return np.zeros((0, 2), dtype=np.int64)
    order = np.argsort(lines.owner, kind="stable")
    segments = lines.segments[order].reshape(members, -1, 2)
    return np.concatenate([segments[:, :1, 0], segments[:, :, 1]], axis=1)


def build(shapes, lines):
    """The Solid of the members of ``lines`` (viz.Lines: a scene's members, or a result's)
    that ``shapes`` has, each its profile at each of its points along it. A member ``shapes``
    hasn't is left out."""
    chains = polylines(lines)
    stations = chains.shape[1]
    where = {mid: k for k, mid in enumerate(shapes.ids)}
    keep = [k for k, mid in enumerate(lines.ids) if mid in where]
    chains = chains[keep]
    ids = [lines.ids[k] for k in keep]
    shape_of = np.array([where[mid] for mid in ids], dtype=np.int64)
    points = np.asarray(lines.points, dtype=float)
    starts, ends = points[chains[:, 0]], points[chains[:, -1]]
    axes = section_axes(starts, ends, shapes.roll[shape_of])
    lengths = np.linalg.norm(ends - starts, axis=1)
    parts = []
    base = 0
    profile_of = shapes.index[shape_of] if len(ids) else np.zeros(0, dtype=np.int64)
    for k, prof in enumerate(shapes.profiles):
        members = np.flatnonzero(profile_of == k)
        if not len(members):
            continue
        part = _members(prof, members, chains[members], points, axes[members], stations, base)
        base += len(part["points"])
        parts.append(part)
    reach = np.array([shapes.profiles[k].reach for k in profile_of], dtype=float)
    if not parts:
        empty3 = np.zeros((0, 3))
        return Solid(empty3, empty3, np.zeros((0, 3), dtype=np.int64), np.zeros(0, np.int64),
                     np.zeros((0, 2), dtype=np.int64), ids, np.zeros(0, np.int64),
                     np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros((0, 2)),
                     np.zeros(0, np.int64), axes, reach, lengths, stations)
    joined = {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}
    return Solid(joined["points"], joined["normals"], joined["triangles"], joined["owner"],
                 joined["edges"], ids, joined["member"], joined["station"], joined["step"],
                 joined["yz"], joined["same"], axes, reach, lengths, stations)


@lru_cache(maxsize=256)
def _template(prof, stations):
    """One member's solid of ``prof`` with ``stations`` along it, as indices and section
    places, in the member's own numbering: its walls' points station by station, then its
    start cap's, then its end cap's. (yz, normal (V, 3) in x, y, z, station of each point,
    triangles, edges, the first point at the same place as each)."""
    w, c = len(prof.wall), len(prof.cap)
    s = np.arange(stations)
    yz = np.concatenate([np.tile(prof.wall, (stations, 1)), prof.cap, prof.cap])
    normal = np.zeros((len(yz), 3))
    normal[:stations * w, 1:] = np.tile(prof.normals, (stations, 1))
    normal[stations * w:stations * w + c, 0] = -1.0
    normal[stations * w + c:, 0] = 1.0
    station = np.concatenate([np.repeat(s, w), np.zeros(c, np.int64),
                              np.full(c, stations - 1, np.int64)])
    a, b = prof.sides[:, 0], prof.sides[:, 1]
    low = s[:-1, None] * w
    high = low + w
    walls = np.concatenate([
        np.stack([low + a, low + b, high + b], axis=-1).reshape(-1, 3),
        np.stack([low + a, high + b, high + a], axis=-1).reshape(-1, 3)])
    caps = np.concatenate([stations * w + prof.triangles[:, ::-1],
                           stations * w + c + prof.triangles])
    loops = np.concatenate([prof.sides, (stations - 1) * w + prof.sides])
    creases = np.stack([low + prof.creases[None, :], high + prof.creases[None, :]],
                       axis=-1).reshape(-1, 2)
    first = np.arange(w)
    first[prof.creases + 1] = prof.creases  # a sharp corner's second point: its first
    same = np.concatenate([(s[:, None] * w + first[None, :]).ravel(), prof.corners,
                           (stations - 1) * w + prof.corners])
    out = (yz, normal, station, np.concatenate([walls, caps]),
           np.concatenate([loops, creases]), same)
    for array in out:
        array.setflags(write=False)
    return out


def _members(prof, members, chains, points, axes, stations, base):
    """The arrays of the members ``members`` (indices into the solid's ids), all of profile
    ``prof``, whose points along them are ``chains`` (m, S) into ``points``, with ``axes``
    (m, 3, 3); their points numbered from ``base``."""
    yz, normal, station, triangles, edges, same = _template(prof, stations)
    count, per = len(members), len(yz)
    at_point = chains[:, station]                         # (m, per) line point of each
    offset = (yz[None, :, 0, None] * axes[:, None, 1, :]
              + yz[None, :, 1, None] * axes[:, None, 2, :])
    world = points[at_point] + offset
    turned = np.einsum("vk,mkj->mvj", normal, axes)
    shift = base + per * np.arange(count, dtype=np.int64)
    return {
        "points": world.reshape(-1, 3),
        "normals": turned.reshape(-1, 3),
        "triangles": (triangles[None, :, :] + shift[:, None, None]).reshape(-1, 3),
        "owner": np.repeat(members, len(triangles)),
        "edges": (edges[None, :, :] + shift[:, None, None]).reshape(-1, 2),
        "member": np.repeat(members, per),
        "station": at_point.reshape(-1),
        "step": np.tile(station, count),
        "yz": np.tile(yz, (count, 1)),
        "same": (same[None, :] + shift[:, None]).reshape(-1),
    }


# ---- results on the solid -------------------------------------------------------------------

def deflect(solid, lines, displacement):
    """How far each of ``solid``'s points moves, and how its normal turns, (moves, turns) each
    (V, 3), where the points of ``lines``, which it was built on, move by ``displacement``
    (P, 3): each station's outline goes with its line point, turned square to the line's
    tangent there, the slope of the movement along the member (to first order, as a beam's
    plane sections are). Twisting isn't drawn."""
    displacement = np.asarray(displacement, dtype=float)
    if not len(solid.points):
        return np.zeros((0, 3)), np.zeros((0, 3))
    chains = polylines(lines)
    where = {mid: k for k, mid in enumerate(lines.ids)}
    chains = chains[[where[mid] for mid in solid.ids]]
    moved = displacement[chains]                               # (M, S, 3)
    stations = chains.shape[1]
    spacing = solid.lengths / max(stations - 1, 1)
    if stations > 2:
        slope = np.gradient(moved, axis=1, edge_order=2)
    else:
        slope = np.repeat(moved[:, 1:] - moved[:, :1], stations, axis=1)
    slope /= np.where(spacing > 0, spacing, 1.0)[:, None, None]
    # Each point's member and station along it, and the slope there.
    m, s = solid.member, solid.step
    tangent = slope[m, s]                                     # (V, 3)
    axes = solid.axes[m]                                      # (V, 3, 3)
    along_y = np.einsum("ij,ij->i", axes[:, 1], tangent)
    along_z = np.einsum("ij,ij->i", axes[:, 2], tangent)
    tilt = solid.yz[:, 0] * along_y + solid.yz[:, 1] * along_z
    moves = moved[m, s] - axes[:, 0] * tilt[:, None]
    # A wall's normal tips back as its section turns; a cap's turns with the tangent.
    normal = np.einsum("ij,ikj->ik", solid.normals, axes)       # in x, y, z of each member
    wall_tip = normal[:, 1] * along_y + normal[:, 2] * along_z
    sideways = tangent - np.einsum("ij,ij->i", tangent, axes[:, 0])[:, None] * axes[:, 0]
    turns = normal[:, 0, None] * sideways - axes[:, 0] * wall_tip[:, None]
    return moves, turns


def point_values(solid, values):
    """Values at the line points (P,) the solid was built on, as its points' (V,)."""
    return np.asarray(values, dtype=float)[solid.station]


def _principal(solid, turns):
    """Each point's place (u, v) in its section's principal axes, (V, 2), the axes at
    ``turns[member]`` radians from y (towards z)."""
    angle = turns[solid.member]
    c, s = np.cos(angle), np.sin(angle)
    y, z = solid.yz[:, 0], solid.yz[:, 1]
    return np.column_stack([c * y + s * z, -s * y + c * z])


def _resultants(static, ids, fractions):
    """N, My and Mz (M, F) of members ``ids`` at ``fractions`` (F,) of their lengths, from
    the static results' diagrams; NaN for a member that has none."""
    out = np.full((3, len(ids), len(fractions)), np.nan)
    for k, mid in enumerate(ids):
        diagram = static.diagrams.get(mid)
        if diagram is None:
            continue
        x = np.asarray(diagram["x"], dtype=float)
        where = fractions * (x[-1] if len(x) else 0.0)
        for j, key in enumerate(("N", "My", "Mz")):
            out[j, k] = np.interp(where, x, np.asarray(diagram[key], dtype=float))
    return out


def normal_stress(solid, shapes, results):
    """The normal stress at each of ``solid``'s points (V,), in the stress unit shown, the
    solid built of ``shapes``, the results' own (solved_shapes): from the static results'
    (flexus.app.reports.Results) diagrams at its station,
    N/A + My.v/Iy - Mz.u/Iz, positive in tension, with (u, v) its place in the section's
    principal axes, which the analysis takes as the member's y and z and whose second moments
    Iy and Iz are. NaN where there is none: a general section's square, or a member the
    results haven't."""
    static = results.static
    if static is None:
        raise ValueError("these results have no static analysis")
    stations = solid.stations
    fractions = np.linspace(0.0, 1.0, stations)
    forces = _resultants(static, solid.ids, fractions)
    where = {mid: k for k, mid in enumerate(shapes.ids)}
    k_of = np.array([where[mid] for mid in solid.ids], dtype=np.int64)
    props = np.full((len(solid.ids), 3), np.nan)
    for k, mid in enumerate(solid.ids):
        section = results.mesh.sections.get(mid)
        if section is not None and not shapes.profiles[shapes.index[k_of[k]]].square:
            props[k] = (section.A, section.Iy, section.Iz)
    turns = shapes.turn[k_of] if len(k_of) else np.zeros(0)
    uv = _principal(solid, turns)
    m, s = solid.member, solid.step
    n, my, mz = forces[0, m, s], forces[1, m, s], forces[2, m, s]
    area, iy, iz = props[m, 0], props[m, 1], props[m, 2]
    sigma = n / area + my * uv[:, 1] / iy - mz * uv[:, 0] / iz
    return units.to_display("stress", sigma)


def extremes(results):
    """The largest normal stress in tension and in compression on any member's surface, from
    the static results' diagrams at each station and every corner of the outline (drawn finely)
    of the section each member was solved with: ((stress, member), (stress, member)) in Pa, the
    tension's above 0 and the compression's below, or None for either where nothing is so (no
    member has an outline, or none is in tension, say)."""
    static = results.static
    if static is None:
        return None, None
    high = low = None
    fine = {}
    for mid, diagram in static.diagrams.items():
        section = results.mesh.sections.get(mid)
        name, definition, _ = results.mesh.solved_with.get(mid, (None, None, 0.0))
        if section is None or definition is None or definition.shape == "general":
            continue
        if name not in fine:
            yz = sections.outline(definition)[0]  # the most is on the outer boundary
            alpha = math.radians(definition.principal_angle)
            c, s = math.cos(alpha), math.sin(alpha)
            fine[name] = np.column_stack([c * yz[:, 0] + s * yz[:, 1],
                                          -s * yz[:, 0] + c * yz[:, 1]])
        uv = fine[name]
        n = np.asarray(diagram["N"], dtype=float)[:, None]
        my = np.asarray(diagram["My"], dtype=float)[:, None]
        mz = np.asarray(diagram["Mz"], dtype=float)[:, None]
        sigma = n / section.A + my * uv[None, :, 1] / section.Iy - mz * uv[None, :, 0] / section.Iz
        top, bottom = float(sigma.max()), float(sigma.min())
        # Of two alike to round-off, as a symmetric model's twins are, the first member.
        if top > 0 and (high is None or top > high[0] * (1 + _TIE)):
            high = (top, mid)
        if bottom < 0 and (low is None or bottom < low[0] * (1 + _TIE)):
            low = (bottom, mid)
    return high, low
