"""What the shape of a moment diagram along a member does to its buckling, to EN 1993-1-1.

A diagram is a row of POINTS moments, evenly spaced (ALONG) from one end of the length that
buckles to the other (flexus.core.design.runs), in any unit: many go through each function at once.

- critical() is the elastic critical moment, at which a perfect beam turns over: from the
  member's real diagram, by the energy method, with the height at which its loads act.
- shape() measures a diagram, and equivalent() and correction() read from that the factors that
  the code tabulates for a few shapes: Cm of Table B.3 and kc of Table 6.6.
- bending() is what Table A.2 needs of one: how much it bends the member, and swaying() the same
  for one whose ends move sideways as it buckles.

The tables are for straight diagrams and for beams under a uniform load or a load at mid-span,
with moments at their ends. A real diagram lies between the last two by how full the bow of it
is that the loads add to the straight line between its ends: a load at one point adds a
triangle, half as large as its height times the length, and a uniform load a parabola, two
thirds. A bow that is neither is taken as a uniform load's, the more cautious of the two.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

from ..runs import ALONG, POINTS

__all__ = ["Shape", "bending", "correction", "critical", "equivalent", "shape", "swaying",
           "uniform_critical"]

#: How many waves of twist critical() adds up. The tests compare it with published results.
TERMS = 6
#: A bow less than this much of the largest moment is no load to speak of: the diagram is
#: straight (Table A.2 has a formula for those alone).
STRAIGHT = 0.01


def _simpson():
    weights = np.ones(POINTS)
    weights[1:-1:2], weights[2:-1:2] = 4.0, 2.0
    return weights / (3 * (POINTS - 1))


def _trapezoid():
    weights = np.full(POINTS, 1.0 / (POINTS - 1))
    weights[[0, -1]] /= 2
    return weights


class _Twist:
    """The shapes that a beam twists in as it turns over, and what critical() needs of them:
    sine waves, whose ends don't twist, and with ``free`` a straight line too, for a cantilever,
    whose far end does. Neither end is held against warping."""

    def __init__(self, free):
        turns = np.arange(1, TERMS + 1) * math.pi
        wave = np.outer(ALONG, turns)
        by, slope, curve = np.sin(wave), turns * np.cos(wave), -turns**2 * np.sin(wave)
        self.warping, self.twisting = turns**4, turns**2
        if free:
            line = np.ones((POINTS, 1))
            by = np.hstack([ALONG[:, None], by])
            slope, curve = np.hstack([line, slope]), np.hstack([0 * line, curve])
            self.warping, self.twisting = np.r_[0.0, self.warping], np.r_[2.0, self.twisting]
        i, j = np.triu_indices(by.shape[1])
        weights = 2 * _simpson()[:, None]
        #: What a moment squared does at each point, and what a load at a height does, by way
        #: of the moments it causes: the load's work integrated by parts twice.
        self.sideways = weights * by[:, i] * by[:, j]
        self.height = -weights * (curve[:, i] * by[:, j] + 2 * slope[:, i] * slope[:, j]
                                  + by[:, i] * curve[:, j])
        self.height[-1] += 2 * (slope[-1, i] * by[-1, j] + by[-1, i] * slope[-1, j])
        self.full = np.zeros((by.shape[1],) * 2, dtype=np.int64)
        self.full[i, j] = self.full[j, i] = np.arange(len(i))


_HELD, _FREE = _Twist(False), _Twist(True)


def critical(moments, length, side, torsion, warping, height, free=False):
    """How many times the ``moments`` (K, POINTS) can grow before the member turns over sideways:
    inf where there are none.

    ``length`` (m) is that between the points that hold it, ``side``, ``torsion`` and
    ``warping`` its stiffnesses E Iz, G It and E Iw (each K,). ``height`` (K,) is how far from
    the shear centre the loads act, on the side that positive moments compress: loads there push
    it further over as it twists, and those on the other side, where it is negative, pull it
    back. With ``free``, the last end isn't held, as a cantilever's.

    The ends are free to turn sideways and to warp, and can't twist or move sideways; a
    cantilever is held at its first end only, and can't turn sideways there. The twist is a sum
    of TERMS sine waves, the least of the energy says how large each is, and the sideways
    movement follows from the twist. EN 1993-1-1 leaves the method open (6.3.2.2(2)): it asks
    for the gross section, the loading, the real moment diagram and the lateral restraints."""
    twist = _FREE if free else _HELD
    top = np.abs(moments).max(axis=1)
    some = top > 0
    result = np.full(len(moments), np.inf)
    if not some.any():
        return result
    shape_, length, height = moments[some] / top[some, None], length[some], height[some]
    side = side[some]
    stiff = (np.outer(warping[some] / length**4, twist.warping)
             + np.outer(torsion[some] / length**2, twist.twisting))
    scale = 1 / np.sqrt(stiff)
    both = scale[:, :, None] * scale[:, None]
    bent = ((shape_**2) @ twist.sideways)[:, twist.full] / side[:, None, None] * both
    most = np.empty(len(shape_))
    level = height == 0
    if level.any():  # 1 / multiple² is the largest eigenvalue
        most[level] = np.sqrt(np.linalg.eigvalsh(bent[level])[:, -1])
    if not level.all():
        up = ~level
        push = ((shape_[up] @ twist.height)[:, twist.full]
                * (height[up] / length[up]**2)[:, None, None] * both[up])
        # stiffness = multiple² bent + multiple push: with bent = R Rᵀ, 1 / multiple is an
        # eigenvalue of [[push, R], [Rᵀ, 0]], the largest that is positive.
        values, vectors = np.linalg.eigh(bent[up])
        root = vectors * np.sqrt(np.clip(values, 0.0, None))[:, None]
        n = root.shape[1]
        joined = np.zeros((len(root), 2 * n, 2 * n))
        joined[:, :n, :n], joined[:, :n, n:] = push, root
        joined[:, n:, :n] = root.swapaxes(1, 2)
        most[up] = np.linalg.eigvalsh(joined)[:, -1]
    with np.errstate(divide="ignore"):  # moments at the held end of a cantilever alone turn nothing
        result[some] = 1 / most / top[some]
    return result


def uniform_critical(length, side, torsion, warping):
    """The critical moment of the same members under a moment that is the same all along them,
    whose ends can't twist: π/L √(E Iz (G It + π² E Iw / L²)). inf where the length is 0."""
    with np.errstate(divide="ignore", invalid="ignore"):
        turn = math.pi / np.asarray(length, dtype=float)
        return np.where(length > 0, turn * np.sqrt(side * (torsion + turn**2 * warping)), np.inf)


class Shape(NamedTuple):
    """What shape() measures of diagrams (..., POINTS), each field with one value for each.

    ``largest`` is the largest moment, whichever way, and ``middle`` the one half way along.
    ``end`` is the larger of the two at the ends and ``ratio`` (ψ) the other over it, from -1 to
    1. ``between`` says that the largest of all isn't at an end, and ``peak`` is that one with
    its sign. ``turn`` is the largest of the opposite sign to ``end`` where the diagram turns
    back between the ends, 0 if it doesn't. ``bow`` is how far the diagram is from the straight
    line between its ends at most, ``uniform`` how much that is a uniform load's bow, 1, rather
    than a load's at one point, 0, and ``fixed`` what the moments at the ends are, together, of
    twice the bow, where they bend the member the other way: 2/3 for a uniform load between ends
    that can't turn, 1/2 for a load at mid-span, and 0 between pins."""

    largest: np.ndarray
    middle: np.ndarray
    end: np.ndarray
    ratio: np.ndarray
    between: np.ndarray
    peak: np.ndarray
    turn: np.ndarray
    bow: np.ndarray
    uniform: np.ndarray
    fixed: np.ndarray

    @property
    def straight(self):
        """Whether nothing loads the member between its ends, to speak of."""
        return self.bow <= STRAIGHT * self.largest


def shape(moments):
    """The Shape of diagrams (..., POINTS)."""
    first, last = moments[..., 0], moments[..., -1]
    ahead = np.abs(first) >= np.abs(last)
    end, other = np.where(ahead, first, last), np.where(ahead, last, first)
    size = np.abs(moments)
    at = size.argmax(axis=-1)
    peak = np.take_along_axis(moments, at[..., None], axis=-1)[..., 0]
    largest = np.abs(peak)
    tiny = 1e-9 * largest
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(np.abs(end) > tiny, other / end, 1.0)
        back = (moments * np.sign(end)[..., None]).min(axis=-1)
        turns = (back < -tiny) & (back < other * np.sign(end) - tiny)
        off = moments - first[..., None] - (last - first)[..., None] * ALONG
        deepest = np.take_along_axis(off, np.abs(off).argmax(axis=-1)[..., None], axis=-1)[..., 0]
        bow, area = np.abs(deepest), off @ _trapezoid()
        full = np.abs(area) / bow
        uniform = np.where((bow > tiny) & (full >= 0.49), np.clip(6 * full - 3, 0.0, 1.0), 1.0)
        fixed = np.where(bow > tiny, np.maximum(-(first + last) / (2 * deepest), 0.0), 0.0)
    return Shape(largest, moments[..., POINTS // 2], end, ratio,
                 largest > np.abs(end) * (1 + 1e-9), peak,
                 np.where(turns, back * np.sign(end), 0.0), bow, uniform, fixed)


def equivalent(shape_):
    """The equivalent uniform moment factor Cm of Table B.3 for each diagram of a Shape."""
    ratio, some = shape_.ratio, shape_.uniform
    with np.errstate(divide="ignore", invalid="ignore"):
        # The largest moment is between the ends.
        over = np.where(shape_.between, shape_.end / shape_.peak, 0.0)
        over = np.where((over < 0) & (ratio < 0), over * (1 + 2 * ratio), over)
        span = some * (0.95 + 0.05 * over) + (1 - some) * (0.90 + 0.10 * over)
        # It is at an end: by the moment that is largest the other way, and by the middle one.
        middle = np.where(shape_.between, 0.0, shape_.middle / shape_.end)
        middle = np.where(np.isfinite(middle), middle, 0.0)
        turn = np.where(shape_.between | (shape_.turn == 0), 0.0, shape_.turn / shape_.end)
    ends = np.maximum(_by_end(middle, ratio, some), np.where(turn < 0, _by_end(turn, ratio, some),
                                                             0.0))
    return np.where(shape_.between, span, ends)


def _by_end(over, ratio, some):
    """Table B.3's factors for the moment ``over`` between the ends, as a part of the larger one
    at an end, up to 1 either way."""
    opposite = np.minimum(ratio, 0.0)
    even = 0.1 * (1 - opposite) - 0.8 * over
    point = -0.2 * opposite - 0.8 * over
    return np.maximum(np.where(over >= 0, 0.2 + 0.8 * over, some * even + (1 - some) * point), 0.4)


#: kc of Table 6.6 for a uniform load and for a load at mid-span, on beams between pins, with one
#: end that can't turn and with two: against Shape.fixed.
_KC_UNIFORM = (0.0, 1 / 2, 2 / 3), (0.94, 0.91, 0.90)
_KC_POINT = (0.0, 3 / 8, 1 / 2), (0.86, 0.82, 0.77)


def correction(shape_, factor):
    """The correction factor kc of Table 6.6 for each diagram of a Shape. The table's own diagrams
    give its values, and one between them a value between: the less the loads bow a diagram, the
    nearer that of a straight one. ``factor`` is C1, by which the diagram's critical moment is
    larger than that of a uniform moment: kc is no less than 1 / √C1."""
    line = 1 / (1.33 - 0.33 * shape_.ratio)
    loaded = (shape_.uniform * np.interp(shape_.fixed, *_KC_UNIFORM)
              + (1 - shape_.uniform) * np.interp(shape_.fixed, *_KC_POINT))
    with np.errstate(divide="ignore", invalid="ignore"):
        part = np.where(shape_.largest > 0, np.minimum(shape_.bow / shape_.largest, 1.0), 0.0)
        least = 1 / np.sqrt(factor)
    return np.minimum(np.maximum(line + (loaded - line) * part, least), 1.0)


def _between_supports():
    """What turns a diagram into how far it bends a member whose ends don't move, times E I over
    the length squared, at each of the points."""
    at, load = np.meshgrid(ALONG, ALONG)
    return _trapezoid()[:, None] * np.where(load < at, load * (1 - at), at * (1 - load))


_BENDS = _between_supports()


def bending(moments):
    """π² E I |δ| / (L² |M|) of Table A.2 for each diagram (..., POINTS): δ is how far it bends
    the member at most and M the largest moment. 1 for a sine wave."""
    return _over_the_largest(math.pi**2 * np.abs(moments @ _BENDS).max(axis=-1), moments)


#: What turns a diagram into how far it moves one end sideways, times E I over the length squared,
#: where the other end is held: the last end, and the first.
_SWAYS = _simpson()[:, None] * np.stack([1 - ALONG, ALONG], axis=1)


def swaying(moments):
    """The same for a length whose ends move sideways as it buckles, as a cantilever's do: δ is how
    far the moments move one end while the other one can't turn, the larger of the two, and the
    half wave that it buckles in is twice as long as it. 1 for a quarter of a sine wave."""
    return _over_the_largest(math.pi**2 / 4 * np.abs(moments @ _SWAYS).max(axis=-1), moments)


def _over_the_largest(bends, moments):
    largest = np.abs(moments).max(axis=-1)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(largest > 0, bends / largest, 1.0)
