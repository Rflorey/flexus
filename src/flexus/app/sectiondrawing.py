"""A section drawn to scale as the section boards draw it (docs/design/mockups/Section.dc.html,
SectionShape.dc.html and Solid.dc.html): its outline, the y and z axes through its centroid,
the principal axes u and v where they are at an angle, the shear centre where it isn't at the
centroid, and its dimensions.

drawing() and thumbnail() give a Drawing of what to paint, in the px of a canvas y down, for
any toolkit to paint; its colours are the looks' tokens. The rules are the boards', which draw
an IPE 300 and an L 100 x 100 x 10, carried to the other shapes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..core import units
from ..core.sections import outline, properties

__all__ = ["Chip", "Drawing", "Head", "Label", "Line", "drawing", "thumbnail"]

#: The boards' canvases, and where each puts the middle of the section's box: an angle's,
#: further right, leaves room at its left.
CANVAS, MIDDLE = (452, 358), (200, 176)
ANGLE_CANVAS, ANGLE_MIDDLE = (460, 358), (280, 186)
#: The most the section's box takes of the dialog's canvas, and of Properties', in px.
ROOM = (260, 300)
SMALL, SMALL_MIDDLE, SMALL_ROOM = (90, 120), (40, 62), (60, 100)
AXIS_DASH, PRINCIPAL_DASH = (10, 3, 2, 3), (6, 4)
#: How long u and v reach each way from the centroid, and where their names stand, as shares
#: of the box's longer side.
U_REACH, V_REACH = (0.5, 0.72, 0.78), (0.37, 0.56, 0.62)
#: A chip's width by the characters of its label, as the boards give them.
CHIP_WIDTHS = {4: 40, 5: 48, 6: 52, 7: 56}
CHIP_HEIGHT = 20
ARROW = (7.5, 2.4)


@dataclass(frozen=True)
class Line:
    start: tuple
    end: tuple
    width: float = 1.0
    color: str = "dimInk"
    dash: tuple = ()


@dataclass(frozen=True)
class Head:
    """An arrow's filled head: its three corners, the tip first."""

    corners: tuple
    color: str = "dimInk"


@dataclass(frozen=True)
class Chip:
    """A dimension's label: its box (x, y, w, h) and its text, ``sub`` below the line after
    ``symbol``."""

    rect: tuple
    symbol: str
    sub: str
    value: str

    @property
    def text(self):
        return f"{self.symbol}{self.sub} {self.value}"


@dataclass(frozen=True)
class Label:
    """A name centred on x, on its baseline: an axis's ("axis", italic) or S's ("centre")."""

    x: float
    y: float
    text: str
    color: str = "text"
    kind: str = "axis"


@dataclass
class Drawing:
    width: float
    height: float
    scale: float  # px to the metre
    box: tuple  # (left, top, right, bottom) of the section, in px
    centroid: tuple
    rings: list = field(default_factory=list)  # each a list of (x, y)
    lines: list = field(default_factory=list)
    heads: list = field(default_factory=list)
    chips: list = field(default_factory=list)
    labels: list = field(default_factory=list)
    radius: float = 4.5  # of the centroid's circle
    shear_centre: tuple | None = None


def _place(definition, canvas, middle, room):
    """The Drawing of ``definition``'s outline alone, or None for a section without one."""
    rings = outline(definition)
    if not rings:
        return None
    ys = [float(v) for ring in rings for v in ring[:, 0]]
    zs = [float(v) for ring in rings for v in ring[:, 1]]
    width, height = max(ys) - min(ys), max(zs) - min(zs)
    k = min(room[0] / width, room[1] / height)
    cx, cy = middle
    left, right = cx - width * k / 2, cx + width * k / 2
    top, bottom = cy - height * k / 2, cy + height * k / 2

    def at(y, z):
        return left + (y - min(ys)) * k, bottom - (z - min(zs)) * k

    out = Drawing(canvas[0], canvas[1], k, (left, top, right, bottom), at(0.0, 0.0))
    out.rings = [[at(float(y), float(z)) for y, z in ring] for ring in rings]
    return out


def _head(out, tip, toward, color="dimInk", length=ARROW[0], half=ARROW[1]):
    dx, dy = toward
    bx, by = tip[0] - dx * length, tip[1] - dy * length
    out.heads.append(Head((tip, (bx - dy * half, by + dx * half),
                           (bx + dy * half, by - dx * half)), color))


def _axis(out, start, end, name, name_at, dash=AXIS_DASH, color="text"):
    length = math.dist(start, end)
    toward = ((end[0] - start[0]) / length, (end[1] - start[1]) / length)
    out.lines.append(Line(start, end, 1.0, color, dash))
    _head(out, end, toward, color, 7, 2.8)
    out.labels.append(Label(name_at[0], name_at[1], name, color))


def _axes(out, angle_board, small):
    left, top, right, bottom = out.box
    gx, gy = out.centroid
    if small:
        # The small drawing's: from 36 px left of the middle to 36 px past it.
        mx, my = (left + right) / 2, (top + bottom) / 2
        _axis(out, (min(mx - 36, left - 6), gy), (max(mx + 36, right + 6), gy), "y",
              (max(mx + 36, right + 6) + 8, gy + 4))
        _axis(out, (gx, bottom + 6), (gx, top - 3), "z", (gx + 10, top - 2))
        return
    if angle_board:
        _axis(out, (left - 26, gy), (right + 24, gy), "y", (right + 34, gy + 4))
        _axis(out, (gx, bottom + 14), (gx, top - 32), "z", (gx, top - 38))
    else:
        _axis(out, (left - 17, gy), (right + 47, gy), "y", (right + 57, gy + 4))
        _axis(out, (gx, bottom + 6), (gx, top - 14), "z", (gx, top - 19))


def _principal(out, alpha):
    left, top, right, bottom = out.box
    side = max(right - left, bottom - top)
    gx, gy = out.centroid
    a = math.radians(alpha)
    for name, (dy, dz), (back, ahead, named) in (("u", (math.cos(a), math.sin(a)), U_REACH),
                                                 ("v", (-math.sin(a), math.cos(a)), V_REACH)):
        def along(d, dy=dy, dz=dz):
            return gx + dy * d * side, gy - dz * d * side

        where = along(named)
        _axis(out, along(-back), along(ahead), name, (where[0], where[1] + 4), PRINCIPAL_DASH,
              "muted")


def _value(metres):
    return units.fmt(units.to_display("dim", metres))


def _chip(out, x, y, symbol, value, sub="", left=False):
    """The chip of ``symbol`` (and ``sub``) with ``value`` (metres), centred at y; x its
    centre, or with ``left`` its left edge."""
    text = _value(value)
    count = len(symbol) + len(sub) + 1 + len(text)
    width = CHIP_WIDTHS.get(count, 4 * count + 28)
    x0 = x if left else x - width / 2
    out.chips.append(Chip((x0, y - CHIP_HEIGHT / 2, width, CHIP_HEIGHT), symbol, sub, text))


def _dimension(out, a, b):
    """A dimension line, its arrowheads inside it, pointing out."""
    length = math.dist(a, b)
    v = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    out.lines.append(Line((a[0] + v[0] * 5, a[1] + v[1] * 5),
                          (b[0] - v[0] * 5, b[1] - v[1] * 5), 1.1))
    _head(out, a, (-v[0], -v[1]))
    _head(out, b, v)


def _depth(out, symbol, value, x, chip_y, from_left=None):
    """A vertical dimension at x over the box's height, its extension lines from the left."""
    left, top, _right, bottom = out.box
    for y in (top, bottom):
        out.lines.append(Line(((left if from_left is None else from_left) - 3, y), (x - 8, y)))
    _dimension(out, (x, top), (x, bottom))
    _chip(out, x, chip_y, symbol, value)


def _width(out, symbol, value, x0, x1, y_from, offset, chip_x, above=False, sub=""):
    """A horizontal dimension from x0 to x1, ``offset`` px below (or above) the box."""
    _left, top, _right, bottom = out.box
    y = top - offset if above else bottom + offset
    step = -1 if above else 1
    for x in (x0, x1):
        out.lines.append(Line((x, y_from + 3 * step), (x, y + 8 * step)))
    _dimension(out, (x0, y), (x1, y))
    _chip(out, chip_x, y, symbol, value, sub)


def _across(out, x0, x1, y, symbol, value, sub="", before=None, after=None):
    """A thickness from x0 to x1, its arrows outside pointing in, its chip to the right."""
    before = x0 - 24 if before is None else before
    after = x1 + 22 if after is None else after
    out.lines.append(Line((before, y), (x0, y), 1.1))
    _head(out, (x0, y), (1, 0))
    out.lines.append(Line((x1, y), (after, y), 1.1))
    _head(out, (x1, y), (-1, 0))
    _chip(out, after, y, symbol, value, sub, left=True)


def _flange(out, edge, y0, y1, value, sub="f"):
    """A flange's thickness from y0 to y1, beside its tip at ``edge``."""
    x = edge + 17
    for y in (y0, y1):
        out.lines.append(Line((edge + 3, y), (x + 8, y)))
    out.lines.append(Line((x, y0 - 16), (x, y0), 1.1))
    _head(out, (x, y0), (0, 1))
    out.lines.append(Line((x, y1), (x, y1 + 18), 1.1))
    _head(out, (x, y1), (0, -1))
    _chip(out, x + 9, (y0 + y1) / 2, "t", value, sub, left=True)


def _dimensions(out, shape, p):
    left, top, right, bottom = out.box
    k = out.scale
    cx, cy = (left + right) / 2, (top + bottom) / 2
    height = bottom - top
    web_y = cy + min(74, height * 0.247)
    depth_y = cy - min(46, height * 0.25)
    if shape == "angle":
        _depth(out, "h", p["h"], left - 70, cy)
        _width(out, "b", p["b"], left, right, bottom, 28, cx + 20)
        _across(out, left, left + p["t"] * k, bottom - 0.82 * height, "t", p["t"])
        return
    if shape == "circle":
        _width(out, "d", p["d"], left, right, cy, 20, cx)
        return
    if shape == "pipe":
        _width(out, "d", p["d"], left, right, cy, 20, cx)
        outer, inner = (right - left) / 2, (right - left) / 2 - p["t"] * k
        dy = inner / 2
        x0 = cx - math.sqrt(outer * outer - dy * dy)
        x1 = cx - math.sqrt(max(inner * inner - dy * dy, 0.0))
        _across(out, x0, x1, cy - dy, "t", p["t"])
        return
    _depth(out, "h", p.get("h", height / k), left - 45, depth_y)
    if shape in ("rectangle", "box", "outline"):
        b = p.get("b", (right - left) / k)
        _width(out, "b", b, left, right, bottom, 20, cx)
        if shape == "box":
            _across(out, left, left + p["t"] * k, web_y, "t", p["t"])
        return
    b = p["b"]
    if shape == "i":
        b2 = p.get("b2", b)
        low = (cx - b2 * k / 2, cx + b2 * k / 2)
        _width(out, "b", b2, *low, bottom, 20, cx, sub="2" if "b2" in p else "")
        if "b2" in p and b2 != b:
            _width(out, "b", b, cx - b * k / 2, cx + b * k / 2, top, 30, cx - b * k / 4,
                   above=True)
        x0, x1 = cx - p["tw"] * k / 2, cx + p["tw"] * k / 2
        _across(out, x0, x1, web_y, "t", p["tw"], "w", min(cx - 26, x0 - 22.45),
                max(cx + 32, x1 + 28.45))
        _flange(out, cx + b * k / 2, top, top + p["tf"] * k, p["tf"])
        if "tf2" in p:
            _flange(out, low[1], bottom - p["tf2"] * k, bottom, p["tf2"], "f2")
    elif shape == "channel":
        _width(out, "b", b, left, right, bottom, 20, cx)
        _across(out, left, left + p["tw"] * k, web_y, "t", p["tw"], "w")
        _flange(out, right, top, top + p["tf"] * k, p["tf"])
    elif shape == "tee":
        _width(out, "b", b, left, right, top + p["tf"] * k, 20, cx + min(30, (right - cx) / 2))
        x0, x1 = cx - p["tw"] * k / 2, cx + p["tw"] * k / 2
        _across(out, x0, x1, web_y, "t", p["tw"], "w", min(cx - 26, x0 - 22.45),
                max(cx + 32, x1 + 28.45))
        _flange(out, right, top, top + p["tf"] * k, p["tf"])


def drawing(definition):
    """The dialog's Drawing of ``definition``, a checked SectionDef, or None for a general
    section, which has no outline."""
    angle = definition.shape == "angle"
    out = _place(definition, ANGLE_CANVAS if angle else CANVAS,
                 ANGLE_MIDDLE if angle else MIDDLE, ROOM)
    if out is None:
        return None
    found = properties(definition)
    _axes(out, angle, False)
    if found.alpha:
        _principal(out, found.alpha)
    gx, gy = out.centroid
    if found.ys is not None and math.hypot(found.ys, found.zs) * out.scale > 2:
        x, y = gx + found.ys * out.scale, gy - found.zs * out.scale
        out.shear_centre = (x, y)
        out.labels.append(Label(x + 15, y + 4, "S", "text", "centre"))
    _dimensions(out, definition.shape, definition.params)
    return out


def thumbnail(definition):
    """Properties' small Drawing: the outline, the centroid and the y and z axes, the box
    100 px tall at most; or None for a general section."""
    out = _place(definition, SMALL, SMALL_MIDDLE, SMALL_ROOM)
    if out is not None:
        out.radius = 3
        _axes(out, False, True)
    return out
