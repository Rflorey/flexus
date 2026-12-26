"""Common structures from a few numbers: beams, frames, trusses and towers.

Each generator is a pure function of its sizes and returns a Structure: nodes, members
between them and supports, with Z up. The sizes are in whatever unit of length the caller
uses, and so are the coordinates. PATTERNS holds each pattern's generator and the schema of
its sizes.

Members are beams rigidly joined at their nodes. A support set is chosen so that the
structure isn't free to move in a 3D model; ``planar`` says the model is a planar frame in
the X-Z plane, which already holds uy, rx and rz at every node.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import accumulate

from ...core.dofs import DOF_NAMES
from .common import ToolError, obj

__all__ = ["PATTERNS", "Structure", "building_frame", "continuous_beam", "lattice_tower",
           "portal_frame", "truss"]

#: The most members one structure may have.
MOST_MEMBERS = 5000


@dataclass
class Structure:
    """``nodes`` [(x, y, z)], ``members`` [(start, end)] and ``supports`` {node: directions
    held}, a node being its place in ``nodes``."""

    nodes: list = field(default_factory=list)
    members: list = field(default_factory=list)
    supports: dict = field(default_factory=dict)
    _places: dict = field(default_factory=dict)

    def node(self, x, y, z):
        """The node at (x, y, z), added if there is none."""
        xyz = tuple(round(float(v), 10) + 0.0 for v in (x, y, z))
        if xyz not in self._places:
            self._places[xyz] = len(self.nodes)
            self.nodes.append(xyz)
        return self._places[xyz]

    def member(self, start, end):
        self.members.append((start, end))
        if len(self.members) > MOST_MEMBERS:
            raise ToolError(f"That structure has more than {MOST_MEMBERS} members. Use fewer "
                            "bays, storeys or panels.")


def _positive(values, name):
    for value in values:
        if not value > 0:
            raise ToolError(f"params.{name}: must be greater than zero.")
    return values


def _positions(widths, name):
    return [0.0, *accumulate(float(w) for w in _positive(widths, name))]


def _ends(planar):
    """The directions a beam's or truss's pin and roller hold. In 3D the pin also holds
    rotation about X, and both hold uy, or it could turn about the line of its supports."""
    if planar:
        return ("ux", "uy", "uz"), ("uz",)
    return ("ux", "uy", "uz", "rx"), ("uy", "uz")


def _base(base):
    return DOF_NAMES if base == "fixed" else ("ux", "uy", "uz")


def continuous_beam(spans, planar=False):
    """A beam along X over ``spans``: pinned at its first support, rollers at the others."""
    s, (pin, roller) = Structure(), _ends(planar)
    ids = [s.node(x, 0, 0) for x in _positions(spans, "spans")]
    for a, b in zip(ids, ids[1:], strict=False):
        s.member(a, b)
    s.supports = {nid: roller for nid in ids}
    s.supports[ids[0]] = pin
    return s


def portal_frame(bays, storeys, base="fixed", frames=1, frame_spacing=None, planar=False):
    """A frame of ``bays`` and ``storeys`` in the X-Z plane, repeated ``frames`` times along Y
    with beams joining the frames. A single pinned-base frame in a 3D model also holds rx at
    its bases, or it could tip out of its plane."""
    frames = int(frames)
    if frames > 1 and frame_spacing is None:
        raise ToolError("params.frame_spacing: is required with more than one frame.")
    if frame_spacing is not None:
        _positive([frame_spacing], "frame_spacing")
    s = Structure()
    xs, zs = _positions(bays, "bays"), _positions(storeys, "storeys")
    held = _base(base)
    if base == "pinned" and frames == 1 and not planar:
        held = ("ux", "uy", "uz", "rx")
    ys = [frame * (frame_spacing or 0.0) for frame in range(frames)]
    for y in ys:
        for x in xs:
            s.supports[s.node(x, y, 0)] = held
            for low, high in zip(zs, zs[1:], strict=False):
                s.member(s.node(x, y, low), s.node(x, y, high))
        for z in zs[1:]:
            for a, b in zip(xs, xs[1:], strict=False):
                s.member(s.node(a, y, z), s.node(b, y, z))
    for a, b in zip(ys, ys[1:], strict=False):
        for x in xs:
            for z in zs[1:]:
                s.member(s.node(x, a, z), s.node(x, b, z))
    return s


def building_frame(bays_x, bays_y, storeys, base="fixed", planar=False):
    """Columns on a grid and beams both ways at every floor."""
    s = Structure()
    xs, ys = _positions(bays_x, "bays_x"), _positions(bays_y, "bays_y")
    zs = _positions(storeys, "storeys")
    for x in xs:
        for y in ys:
            s.supports[s.node(x, y, 0)] = _base(base)
            for low, high in zip(zs, zs[1:], strict=False):
                s.member(s.node(x, y, low), s.node(x, y, high))
    for z in zs[1:]:
        for y in ys:
            for a, b in zip(xs, xs[1:], strict=False):
                s.member(s.node(a, y, z), s.node(b, y, z))
        for x in xs:
            for a, b in zip(ys, ys[1:], strict=False):
                s.member(s.node(x, a, z), s.node(x, b, z))
    return s


def truss(type, span, depth, panels, planar=False):
    """A Pratt, Howe or Warren truss in the X-Z plane, its bottom chord on the X axis, pinned
    at one end and on a roller at the other. Pratt and Howe have verticals and sloping end
    posts; Pratt's diagonals fall towards mid-span (in tension under a downward load), Howe's
    rise towards it. A Warren's top nodes are over the middle of each panel."""
    panels = int(panels)
    _positive([span], "span")
    _positive([depth], "depth")
    if type != "warren" and panels < 2:
        raise ToolError(f"params.panels: a {type} truss needs at least 2 panels.")
    s, (pin, roller) = Structure(), _ends(planar)
    step = span / panels
    bottom = [s.node(i * step, 0, 0) for i in range(panels + 1)]
    for a, b in zip(bottom, bottom[1:], strict=False):
        s.member(a, b)
    if type == "warren":
        top = [s.node((i + 0.5) * step, 0, depth) for i in range(panels)]
        for i in range(panels):
            s.member(bottom[i], top[i])
            s.member(top[i], bottom[i + 1])
    else:
        top = [s.node(i * step, 0, depth) for i in range(1, panels)]
        s.member(bottom[0], top[0])
        s.member(top[-1], bottom[panels])
        for i, node in enumerate(top, 1):
            s.member(bottom[i], node)
        for i in range(1, panels - 1):  # the panel from i to i + 1
            left = 2 * i + 1 <= panels
            if left == (type == "pratt"):
                s.member(top[i - 1], bottom[i + 1])
            else:
                s.member(bottom[i], top[i])
    for a, b in zip(top, top[1:], strict=False):
        s.member(a, b)
    s.supports = {bottom[0]: pin, bottom[-1]: roller}
    return s


def lattice_tower(height, base_width, top_width, panels, bracing="x", base="pinned",
                  planar=False):
    """A square lattice tower of equal panels, tapering from ``base_width`` to ``top_width``:
    legs, horizontals at the top of each panel and, in every face of every panel, X bracing
    (two diagonals joined where they cross) or K bracing (two diagonals up to the middle of
    the horizontal above)."""
    panels = int(panels)
    for value, name in ((height, "height"), (base_width, "base_width"),
                        (top_width, "top_width")):
        _positive([value], name)
    s = Structure()
    zs = [height * i / panels for i in range(panels + 1)]
    half = [(base_width + (top_width - base_width) * i / panels) / 2 for i in range(panels + 1)]

    def corner(k, i):
        sx, sy = ((1, 1), (-1, 1), (-1, -1), (1, -1))[i % 4]
        return s.node(sx * half[k], sy * half[k], zs[k])

    def between(a, b, t):
        return s.node(*(p + t * (q - p) for p, q in zip(s.nodes[a], s.nodes[b], strict=True)))

    for i in range(4):
        s.supports[corner(0, i)] = _base(base)
    for k in range(panels):
        for i in range(4):
            a, b, c, d = corner(k, i), corner(k, i + 1), corner(k + 1, i + 1), corner(k + 1, i)
            s.member(a, d)
            if bracing == "x":
                crossing = between(a, c, half[k] / (half[k] + half[k + 1]))
                for end in (a, c, b, d):
                    s.member(end, crossing)
                s.member(d, c)
            else:
                middle = between(d, c, 0.5)
                for end in (a, b, d, c):
                    s.member(end, middle)
    return s


_LENGTH = {"type": "number"}
_WIDTHS = {"type": "array", "items": _LENGTH, "minItems": 1, "maxItems": 100}
_STOREYS = {"type": "array", "items": _LENGTH, "minItems": 1, "maxItems": 100}
_BASE = {"type": "string", "enum": ["fixed", "pinned"]}


def _count(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


#: Pattern name -> (its generator, the schema of its params).
PATTERNS = {
    "continuous_beam": (continuous_beam, obj(("spans",), spans=_WIDTHS)),
    "portal_frame": (portal_frame, obj(("bays", "storeys"), bays=_WIDTHS, storeys=_STOREYS,
                                       base=_BASE, frames=_count(1, 100),
                                       frame_spacing=_LENGTH)),
    "truss": (truss, obj(("type", "span", "depth", "panels"),
                         type={"type": "string", "enum": ["pratt", "howe", "warren"]},
                         span=_LENGTH, depth=_LENGTH, panels=_count(1, 500))),
    "building_frame": (building_frame, obj(("bays_x", "bays_y", "storeys"), bays_x=_WIDTHS,
                                           bays_y=_WIDTHS, storeys=_STOREYS, base=_BASE)),
    "lattice_tower": (lattice_tower, obj(
        ("height", "base_width", "top_width", "panels"), height=_LENGTH, base_width=_LENGTH,
        top_width=_LENGTH, panels=_count(1, 300),
        bracing={"type": "string", "enum": ["x", "k"]}, base=_BASE)),
}
