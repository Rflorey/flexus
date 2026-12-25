"""The greyed colours of results that are out of date, for any front end.

The Undo mockup draws the results of the last run greyed once an edit made them out of date: each
colour with its chroma cut to a quarter (OKLCH) and its lightness moved toward the ground it is
drawn on, at most ``MOST`` of the way, and no further than keeps it at ``CONTRAST`` to 1 on that
ground (never more than the colour had), so the faded lines still read. The diagram colours'
greyed pairs are the mockups' own tokens (diagPosStale and diagNegStale, which this rule made,
docs/design/tools/design_tokens.py); this applies the same rule to the colour map of a contour,
a displacement or a mode.
"""

from __future__ import annotations

import functools

__all__ = ["CHROMA", "CONTRAST", "MOST", "contrast", "grey", "grey_scale"]

#: How much of its chroma a greyed colour keeps, how far toward the ground its lightness may
#: move, and the contrast on the ground that it keeps at least (or the colour's own, if less).
CHROMA, MOST, CONTRAST = 0.25, 0.35, 3.0


def _srgb(colour):
    return [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def _linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _delinear(c):
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def to_oklab(colour):
    """``colour``, "#rrggbb", as OKLab (lightness, a, b)."""
    r, g, b = (_linear(c) for c in _srgb(colour))
    lms = [(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3),
           (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3),
           (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)]
    lo, m, s = lms
    return (0.2104542553 * lo + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * lo - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * lo + 0.7827717662 * m - 0.8086757660 * s)


def from_oklab(lightness, a, b):
    """OKLab as "#RRGGBB"."""
    lo = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (4.0767416621 * lo - 3.3077115913 * m + 0.2309699292 * s,
           -1.2684380046 * lo + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * lo - 0.7034186147 * m + 1.7076147010 * s)
    return "#" + "".join(f"{round(_delinear(c) * 255):02X}" for c in rgb)


def _luminance(colour):
    r, g, b = (_linear(c) for c in _srgb(colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(x, y):
    """The WCAG contrast ratio of two colours, "#rrggbb", from 1 to 21."""
    hi, lo = sorted((_luminance(x), _luminance(y)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@functools.cache
def grey(colour, ground, target=None):
    """``colour`` greyed on ``ground`` (both "#rrggbb"): a quarter of the chroma, the lightness
    moved toward the ground's, at most 35 % of the way and no further than keeps ``target`` to 1
    of contrast on it, which is CONTRAST or the colour's own contrast if that is less."""
    if target is None:
        target = min(contrast(colour, ground), CONTRAST)
    lightness, a, b = to_oklab(colour)
    ground_lightness = to_oklab(ground)[0]
    best = from_oklab(lightness, a * CHROMA, b * CHROMA)
    for i in range(1, 36):
        candidate = from_oklab(lightness + (ground_lightness - lightness) * MOST * i / 35,
                               a * CHROMA, b * CHROMA)
        if contrast(candidate, ground) < target:
            break
        best = candidate
    return best


def _hex(rgb):
    return "#" + "".join(f"{round(float(c) * 255):02X}" for c in rgb)


@functools.cache
def grey_scale(table, ground):
    """The colours of a colour map, ``table``, a tuple of (red, green, blue) from 0 to 1, each
    greyed on ``ground``: a tuple of the same."""
    return tuple(tuple(int(grey(_hex(rgb), ground)[i:i + 2], 16) / 255 for i in (1, 3, 5))
                 for rgb in table)
