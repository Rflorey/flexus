"""The model's overall dimensions and the scale bar, for the 3D view: no Qt, no drawing.

``build`` works out, from the nodes of a project (undeformed), what the View ▸ Show ▸
Dimensions command draws, as the Dimensions mockup does: the extent along global X, Y and Z,
each with two extension lines from the extreme corners, a dimension line offset clear of the
model with a filled arrowhead at each end, and where its value's chip goes. An extent under
1 % of the largest is not drawn, so a planar model has two. ``bar_length`` is the scale bar's
round length.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..core import units

#: An extent under this share of the largest is not drawn.
MINIMUM = 0.01
#: The dimension line's offset from the model, the extension line's gap from the model and
#: how far it runs past the dimension line, as shares of the largest extent; and the
#: arrowhead's length and half width.
OFFSET, GAP, OVER, ARROW, HALF = 0.08, 0.008, 0.012, 0.0125, 0.004
#: The scale bar is as long as is nearest this many px.
BAR_PX = 90


@dataclass(frozen=True)
class Dimension:
    """One overall dimension: its ``axis`` ("x", "y" or "z"), its ends ``a`` and ``b``, its
    ``value`` (m), where its chip is centred (``at``), and which side of that point the chip
    stands, "centre" or "left"."""

    axis: str
    a: np.ndarray
    b: np.ndarray
    value: float
    at: np.ndarray
    side: str = "centre"

    @property
    def text(self):
        return f"{units.to_display('length', self.value):,.2f} {units.unit('length')}"


@dataclass(frozen=True)
class Dimensions:
    dimensions: tuple
    extensions: np.ndarray  # (E, 2, 3) extension lines
    arrows: np.ndarray  # (T, 3, 3) filled arrowheads

    def __bool__(self):
        return bool(self.dimensions)


def build(project):
    """The Dimensions of the project's undeformed nodes (an empty one for fewer than two)."""
    points = np.array(list(project.nodes.values()), dtype=float).reshape(-1, 3)
    if len(points) < 2:
        return Dimensions((), np.zeros((0, 2, 3)), np.zeros((0, 3, 3)))
    low, high = points.min(axis=0), points.max(axis=0)
    span = high - low
    big = float(span.max())
    if big <= 0:
        return Dimensions((), np.zeros((0, 2, 3)), np.zeros((0, 3, 3)))
    off, gap, over = OFFSET * big, GAP * big, OVER * big
    xmin, ymin, zmin = low
    xmax, ymax, zmax = high
    wanted = {axis: span[i] >= MINIMUM * big for i, axis in enumerate("xyz")}
    zlength, zwidth = zmin - 2 * off, zmin - off
    xheight = xmin - off
    dims, ext = [], []

    def line(p, q):
        ext.append((np.array(p, float), np.array(q, float)))

    if wanted["x"]:
        a, b = np.array([xmin, ymin, zlength]), np.array([xmax, ymin, zlength])
        dims.append(Dimension("x", a, b, float(span[0]), (a + b) / 2))
        line([xmin, ymin, zmin - gap], [xmin, ymin, zlength - over])
        line([xmax, ymin, zmin - gap], [xmax, ymin, zlength - over])
    if wanted["y"]:
        a, b = np.array([xmin, ymin, zwidth]), np.array([xmin, ymax, zwidth])
        dims.append(Dimension("y", a, b, float(span[1]), b, "left"))
        if not wanted["x"]:
            line([xmin, ymin, zmin - gap], [xmin, ymin, zwidth - over])
        line([xmin, ymax, zmin - gap], [xmin, ymax, zwidth - over])
    if wanted["z"]:
        a, b = np.array([xheight, ymax, zmin]), np.array([xheight, ymax, zmax])
        dims.append(Dimension("z", a, b, float(span[2]), (a + b) / 2))
        line([xmin - gap, ymax, zmin], [xheight - over, ymax, zmin])
        line([xmin - gap, ymax, zmax], [xheight - over, ymax, zmax])
    arrows = []
    for d in dims:
        v = (d.b - d.a) / np.linalg.norm(d.b - d.a)
        # Across the line, in the plane of the line and the way it is offset from the model.
        across = np.array([0.0, 0.0, 1.0]) if d.axis != "z" else np.array([1.0, 0.0, 0.0])
        if d.axis == "y":
            across = np.array([1.0, 0.0, 0.0])
        for tip, out in ((d.a, -v), (d.b, v)):
            base = tip - out * ARROW * big
            arrows.append([tip, base + across * HALF * big, base - across * HALF * big])
    return Dimensions(tuple(dims), np.array(ext).reshape(-1, 2, 3),
                      np.array(arrows).reshape(-1, 3, 3))


def bar_length(px_per_metre, target=BAR_PX):
    """The scale bar for a view that draws a metre ``px_per_metre`` px long: (the length in
    the length unit shown, its width in px), the round length, 1, 2 or 5 times a power of
    ten, whose bar is nearest ``target`` px."""
    per_unit = px_per_metre * units.factor("length", units.unit("length"))
    if not per_unit > 0 or not math.isfinite(per_unit):
        return 1.0, target
    raw = target / per_unit
    power = 10.0 ** math.floor(math.log10(raw))
    best = min((v for v in (1 * power, 2 * power, 5 * power, 10 * power, 0.5 * power)
                if v > 0), key=lambda v: abs(v * per_unit - target))
    return best, best * per_unit


def bar_text(value):
    """The bar's end label: "5 m", "0.5 m", "200 mm", "2,000 mm": never in exponent form."""
    text = f"{value:,.0f}" if value >= 1 and value == int(value) else (
        f"{value:.12f}".rstrip("0").rstrip("."))
    return f"{text} {units.unit('length')}"
