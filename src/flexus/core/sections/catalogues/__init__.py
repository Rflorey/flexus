"""Catalogues of standard sizes: each designation with its shape and dimensions, nothing more.
Every property is worked out from the dimensions (flexus.core.sections.properties).

EN (flexus.core.sections.catalogues.en): IPE, HEA, HEB, HEM, UPN and UPE to EN 10365, equal
and unequal angles to EN 10056-1, and hot-finished CHS, RHS and SHS to EN 10210-2. AISC
(flexus.core.sections.catalogues.aisc): W shapes, rectangular and square HSS, round HSS and
Pipe. Designations are written as the standards write them: "IPE 300", "HEB 200", "UPN 200",
"L 100x100x10", "CHS 168.3x8", "RHS 200x100x8", "W14x22", "HSS8x4x1/4", "HSS6.625x0.280",
"Pipe 4 Std".

find() matches designations as a person types them ("IPE 3", "w14", "L100", "HSS 8x4"), and
lookup() gives a designation's SectionDef.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

from . import aisc, en

__all__ = ["STANDARDS", "Entry", "entries", "entry", "find", "lookup", "normalise"]

#: The standards, as find() takes them.
STANDARDS = ("EN", "AISC")
MM, INCH = 1e-3, 0.0254
#: AISC takes an ERW tube's design wall as 0.93 times its nominal one (AISC 360 B4.2).
DESIGN_WALL = 0.93


@dataclass(frozen=True)
class Entry:
    """One catalogue size: its ``designation``, ``standard`` ("EN" or "AISC"), ``family``
    ("IPE", "HEB", "L", "CHS", "W", "HSS", "Pipe" ...), and the ``shape`` and ``params``
    (metres) of the SectionDef it stands for."""

    designation: str
    standard: str
    family: str
    shape: str
    params: tuple  # (key, value) pairs

    @property
    def sizes(self):
        return dict(self.params)


def _n(value):
    """A dimension as a designation writes it: 8 not 8.0, 168.3, 4.5."""
    return f"{value:g}"


def _mm(**sizes):
    return tuple((k, v * MM) for k, v in sizes.items())


def _inch(**sizes):
    return tuple((k, v * INCH) for k, v in sizes.items())


def _build():
    out = []

    def add(designation, standard, family, shape, params):
        out.append(Entry(designation, standard, family, shape, params))

    for h, b, tw, tf, r in en.IPE:
        add(f"IPE {h}", "EN", "IPE", "i", _mm(h=h, b=b, tw=tw, tf=tf, r=r))
    for family, rows in (("HEA", en.HEA), ("HEB", en.HEB), ("HEM", en.HEM)):
        for size, h, b, tw, tf, r in rows:
            add(f"{family} {size}", "EN", family, "i", _mm(h=h, b=b, tw=tw, tf=tf, r=r))
    for h, b, tw, tf, r1, r2, slope in en.UPN:
        add(f"UPN {h}", "EN", "UPN", "channel",
            (*_mm(h=h, b=b, tw=tw, tf=tf, r=r1, r2=r2), ("slope", float(slope))))
    for h, b, tw, tf, r in en.UPE:
        add(f"UPE {h}", "EN", "UPE", "channel", _mm(h=h, b=b, tw=tw, tf=tf, r=r))
    for leg, t, r1, r2 in en.L_EQUAL:
        add(f"L {_n(leg)}x{_n(leg)}x{_n(t)}", "EN", "L", "angle",
            _mm(h=leg, b=leg, t=t, r1=r1, r2=r2))
    for h, b, t, r1, r2 in en.L_UNEQUAL:
        add(f"L {_n(h)}x{_n(b)}x{_n(t)}", "EN", "L", "angle", _mm(h=h, b=b, t=t, r1=r1, r2=r2))
    for d, walls in en.CHS:
        for t in walls:
            add(f"CHS {_n(d)}x{_n(t)}", "EN", "CHS", "pipe", _mm(d=d, t=t))
    for h, b, walls in en.RHS:
        for t in walls:
            add(f"RHS {_n(h)}x{_n(b)}x{_n(t)}", "EN", "RHS", "box",
                _mm(h=h, b=b, t=t, ro=1.5 * t, ri=t))
    for a, walls in en.SHS:
        for t in walls:
            add(f"SHS {_n(a)}x{_n(a)}x{_n(t)}", "EN", "SHS", "box",
                _mm(h=a, b=a, t=t, ro=1.5 * t, ri=t))

    for name, d, bf, tw, tf, k in aisc.W:
        add(f"W{name}", "AISC", "W", "i", _inch(h=d, b=bf, tw=tw, tf=tf, r=k - tf))
    for h, b, walls in aisc.HSS_RECT:
        for wall in walls:
            t = float(Fraction(wall)) * DESIGN_WALL
            add(f"HSS{h}x{b}x{wall}", "AISC", "HSS", "box",
                _inch(h=h, b=b, t=t, ro=2 * t, ri=t))
    for d, wall in aisc.HSS_ROUND:
        add(f"HSS{d}x{wall}", "AISC", "HSS", "pipe",
            _inch(d=float(d), t=float(wall) * DESIGN_WALL))
    for size, d, *walls in aisc.PIPE:
        for weight, wall in zip(("Std", "XS", "XXS"), walls, strict=True):
            if wall is not None:
                add(f"Pipe {size} {weight}", "AISC", "Pipe", "pipe",
                    _inch(d=d, t=wall * DESIGN_WALL))
    return tuple(out)


@lru_cache(maxsize=1)
def entries():
    """Every catalogue size, in table order: EN's, then AISC's."""
    return _build()


@lru_cache(maxsize=1)
def _index():
    return {normalise(e.designation): e for e in entries()}


_HE = re.compile(r"^he(\d+)([abm])$")


def normalise(text):
    """A designation as find and lookup compare them: lower case, no spaces, × and * read as
    x, and EN's other way of writing HE sizes ("HE 200 B") as "HEB 200"."""
    text = str(text).strip().lower().replace("×", "x").replace("*", "x")
    text = re.sub(r"\s+", "", text)
    match = _HE.match(text)
    if match:
        text = f"he{match.group(2)}{match.group(1)}"
    return text


def find(text, standard=None):
    """The catalogue sizes whose designations start with ``text`` as a person types it (case
    and spaces ignored: "IPE 3", "w14", "L100", "HSS 8x4"), in table order; of one standard
    ("EN" or "AISC", in any case) if ``standard`` is given."""
    query = normalise(text)
    wanted = None if standard is None else str(standard).strip().upper()
    if wanted is not None and wanted not in STANDARDS:
        raise ValueError(f"The standard must be EN or AISC, not {standard!r}.")
    return [e for e in entries() if (wanted is None or e.standard == wanted)
            and normalise(e.designation).startswith(query)]


def entry(designation):
    """The Entry of ``designation`` (as find reads it), or None."""
    return _index().get(normalise(designation))


def lookup(designation):
    """The SectionDef of the catalogue size ``designation``, its ``size`` that designation as
    the standard writes it. Raises ValueError, saying so, for one that isn't in the
    catalogues."""
    found = entry(designation)
    if found is None:
        raise ValueError(f"There is no catalogue size called {str(designation).strip()!r}. "
                         "Sizes are written as the standards write them, such as IPE 300, "
                         "HEB 200, L 100x100x10, CHS 168.3x8, W14x22 or HSS8x4x1/4.")
    from ...model.project import SectionDef  # the project's model, which imports this

    return SectionDef(found.shape, dict(found.params), size=found.designation)
