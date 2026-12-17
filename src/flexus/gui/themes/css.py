"""The mockups' CSS values, read into numbers and colours that any toolkit can draw.

The looks' tokens are CSS as the mockups write it: lengths ("8px"), corner radii and border
widths in CSS's shorthand ("8px 8px 0 0", "1px 0"), rules ("1px solid #D3CEC3"), shadows
("0 1px 2px rgba(15,23,42,.06)", or several, or "inset 0 -2px 0 #0F766E"), and backgrounds
that are a colour, a linear gradient, or radial glows laid over a colour (Midnight's). This
module reads exactly those forms and refuses anything else, so a change to the design that
the app can't draw fails a test rather than drawing wrongly. Like the rest of
flexus.gui.themes, it uses no UI toolkit.

    >>> radii("8px 8px 0 0")
    (8.0, 8.0, 0.0, 0.0)
    >>> shadows("0 1px 2px rgba(15,23,42,.06)")[0].blur
    2.0
"""
import itertools
import re
from dataclasses import dataclass

from . import Color

_LENGTH = re.compile(r"(-?\d*\.?\d+)(px)?")
_PERCENT = re.compile(r"(-?\d*\.?\d+)%")


def split_top(value, sep=","):
    """`value` split at each `sep` that isn't inside brackets, each part stripped."""
    parts, depth, cur = [], 0, ""
    for ch in value:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    parts.append(cur.strip())
    return [p for p in parts if p]


def _words(value):
    """`value` split at spaces outside brackets, so rgba(1, 2, 3, .5) stays one word."""
    return split_top(value, " ")


def length(value):
    """A length in px: 8, "8px", "-1px" or "0", the one length CSS writes without a unit."""
    if isinstance(value, (int, float)):
        return float(value)
    m = _LENGTH.fullmatch(value.strip())
    if not m or (m.group(2) is None and float(m.group(1)) != 0):
        raise ValueError(f"not a length in px: {value!r}")
    return float(m.group(1))


def _box(value):
    """CSS's shorthand of 1 to 4 lengths, as the 4 it stands for: for border widths (top,
    right, bottom, left), for corner radii (top-left, top-right, bottom-right, bottom-left)."""
    if isinstance(value, (int, float)):
        return (float(value),) * 4
    sizes = [length(v) for v in value.split()]
    if len(sizes) == 1:
        return (sizes[0],) * 4
    if len(sizes) == 2:
        return sizes[0], sizes[1], sizes[0], sizes[1]
    if len(sizes) == 3:
        return sizes[0], sizes[1], sizes[2], sizes[1]
    if len(sizes) == 4:
        return tuple(sizes)
    raise ValueError(f"not 1 to 4 lengths: {value!r}")


def widths(value):
    """Border widths, as (top, right, bottom, left): "1px" or "1px 0", as CSS reads them."""
    return _box(value)


def radii(value):
    """Corner radii, as (top-left, top-right, bottom-right, bottom-left): "8px", "0", or
    "8px 8px 0 0". A radius larger than half the box, as Midnight's "999px", makes a pill:
    the toolkit clamps it as CSS does (clamp)."""
    return _box(value)


def clamp(corners, width, height):
    """Corner radii scaled down as CSS does when two that share a side add up to more than
    it, so "999px" on a 32 px high tab gives 16 px corners."""
    tl, tr, br, bl = corners
    sides = ((tl + tr, width), (br + bl, width), (tl + bl, height), (tr + br, height))
    factor = min([1.0] + [side / total for total, side in sides if total > side > 0])
    if any(side <= 0 for _, side in sides):
        factor = 0.0
    return tuple(r * factor for r in corners)


@dataclass(frozen=True)
class Rule:
    """A border or rule: its width in px and colour."""

    width: float
    color: Color


def rule(value):
    """A rule as the mockups write it, "1px solid #D3CEC3", or None for "none"."""
    if value.strip() == "none":
        return None
    words = _words(value)
    if len(words) != 3 or words[1] != "solid":
        raise ValueError(f"not a solid rule: {value!r}")
    return Rule(length(words[0]), Color.parse(words[2]))


@dataclass(frozen=True)
class Shadow:
    """One box-shadow: its offset, blur and spread in px, colour, and whether it falls inside
    the box (inset) rather than outside it."""

    x: float
    y: float
    blur: float
    spread: float
    color: Color
    inset: bool = False


def shadows(value):
    """A box-shadow value's shadows, first (on top) first: () for "none"."""
    if value.strip() == "none":
        return ()
    found = []
    for part in split_top(value):
        words = _words(part)
        inset = words[0] == "inset"
        if inset:
            words = words[1:]
        *sizes, color = words
        if not 2 <= len(sizes) <= 4:
            raise ValueError(f"not a shadow: {part!r}")
        x, y, blur, spread = ([length(s) for s in sizes] + [0.0, 0.0])[:4]
        found.append(Shadow(x, y, blur, spread, Color.parse(color), inset))
    return tuple(found)


@dataclass(frozen=True)
class Stop:
    """A gradient's colour, and where it is reached: 0 to 1 along the gradient."""

    color: Color
    at: float


def _stops(parts):
    """Colour stops, as CSS places those with no position: the first at 0, the last at 1,
    and any between them spread evenly between their neighbours. Each must lie further along
    than the one before, from 0 to 1: CSS also draws stops at the same place (a hard edge),
    out of order, or beyond the box, but the app draws none of those as CSS does."""
    colors, places = [], []
    for part in parts:
        words = _words(part)
        colors.append(Color.parse(words[0]))
        if len(words) == 2:
            m = _PERCENT.fullmatch(words[1])
            if not m:
                raise ValueError(f"not a stop position: {part!r}")
            places.append(float(m.group(1)) / 100)
        elif len(words) == 1:
            places.append(None)
        else:
            raise ValueError(f"not a colour stop: {part!r}")
    if places[0] is None:
        places[0] = 0.0
    if places[-1] is None:
        places[-1] = 1.0
    i = 0
    while i < len(places):
        if places[i] is None:
            j = i
            while places[j] is None:
                j += 1
            step = (places[j] - places[i - 1]) / (j - i + 1)
            for k in range(i, j):
                places[k] = places[k - 1] + step
            i = j
        i += 1
    if not 0 <= places[0] <= places[-1] <= 1 or any(
            later <= earlier for earlier, later in itertools.pairwise(places)):
        raise ValueError(f"not stops one after another from 0% to 100%: {', '.join(parts)!r}")
    return tuple(Stop(c, p) for c, p in zip(colors, places, strict=True))


@dataclass(frozen=True)
class Linear:
    """A linear gradient: its angle in degrees, as CSS measures it (180 runs top to
    bottom), and its stops."""

    angle: float
    stops: tuple


@dataclass(frozen=True)
class Radial:
    """An elliptical radial gradient: its radii across and down, in px, its centre as
    fractions of the box it fills (which may lie outside it), and its stops, along the
    radii."""

    rx: float
    ry: float
    cx: float
    cy: float
    stops: tuple


def _gradient(layer):
    m = re.fullmatch(r"(linear|radial)-gradient\((.*)\)", layer, re.S)
    if not m:
        return None
    kind, inner = m.groups()
    parts = split_top(inner)
    if kind == "linear":
        angle = re.fullmatch(r"(-?\d*\.?\d+)deg", parts[0])
        if not angle:
            raise ValueError(f"a linear gradient needs an angle in deg: {layer!r}")
        return Linear(float(angle.group(1)), _stops(parts[1:]))
    shape = re.fullmatch(r"(\S+)\s+(\S+)\s+at\s+(\S+)\s+(\S+)", parts[0])
    if not shape:
        raise ValueError(f"a radial gradient needs its size and centre: {layer!r}")
    rx, ry, cx, cy = shape.groups()
    centre = [_PERCENT.fullmatch(c) for c in (cx, cy)]
    if not all(centre):
        raise ValueError(f"a radial gradient's centre is in %: {layer!r}")
    return Radial(length(rx), length(ry), float(centre[0].group(1)) / 100,
                  float(centre[1].group(1)) / 100, _stops(parts[1:]))


@dataclass(frozen=True)
class Background:
    """A background: gradient layers, topmost first, over a colour, which may be None when
    the layers cover the box (one linear gradient) or clear for "transparent"."""

    layers: tuple
    color: Color | None

    @property
    def clear(self):
        return not self.layers and (self.color is None or self.color.a == 0)


def background(value):
    """A background token: "#EEF1F5", "transparent", "none", "linear-gradient(...)" or
    radial glows over a colour, "radial-gradient(...), radial-gradient(...), #080C17"."""
    if value.strip() == "none":
        return Background((), None)
    layers, color = [], None
    parts = split_top(value)
    for i, part in enumerate(parts):
        gradient = _gradient(part)
        if gradient is not None:
            layers.append(gradient)
        elif i == len(parts) - 1:
            color = Color.parse(part)
        else:
            raise ValueError(f"only the last layer of a background may be a colour: {value!r}")
    return Background(tuple(layers), color)


def label_case(theme):
    """How a look writes its section labels: "upper" (Daylight, Graphite, Midnight) or
    "small-caps" (Drafting, whose labels are all small capitals), from lblTf and lblCaps."""
    transform, caps = theme.token("lblTf"), theme.token("lblCaps")
    if transform == "uppercase" and caps == "normal":
        return "upper"
    if transform == "none" and caps == "all-small-caps":
        return "small-caps"
    raise ValueError(f"the {theme.name} look writes its labels in a way the app can't")
