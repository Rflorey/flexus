"""The steel grades that a material can be of, and their strengths.

A grade's strengths depend on how thick the steel is, so they come in bands: those of parts up to
a thickness, and of thicker ones. The EN grades have the values of EN 1993-1-1:2005, Table 3.1,
which the checks of that code take; a National Annex may send the reader to the steel's own
standard instead, whose steps are finer, and those are then typed (MaterialDef.strengths). The
ASTM grades have the smallest yield and tensile strengths their standards guarantee, which
AISC 360 takes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NamedTuple

__all__ = ["EN_TABLE", "GRADES", "KSI", "MPA", "STANDARDS", "Band", "Grade", "band_for", "find",
           "thickest"]

MPA = 1e6
#: One kip per square inch, in Pa.
KSI = 4448.2216152605 / 0.0254**2
#: Where the EN grades' strengths are from.
EN_TABLE = "EN 1993-1-1, Table 3.1"


class Band(NamedTuple):
    """The strengths of parts up to ``thickness`` (m) thick, that thickness too, or of any if it
    is None: the yield strength ``fy`` and the ultimate, tensile strength ``fu`` (Pa), None if a
    person typed only the other."""

    thickness: float | None
    fy: float
    fu: float | None


@dataclass(frozen=True)
class Grade:
    """A steel grade: its ``name``, the ``standard`` the steel is made to, its strengths
    (``bands``, from the thinnest parts), and the stiffness and density of its steel: ``E`` (Pa),
    ``nu`` and ``rho`` (kg/m³), which picking the grade for a new material fills in."""

    name: str
    standard: str
    bands: tuple
    E: float
    nu: float = 0.3
    rho: float = 7850.0

    @property
    def source(self):
        """Where its strengths are from."""
        return EN_TABLE if self.standard.startswith("EN") else self.standard

    @property
    def unit(self):
        """The unit that its standard gives strengths in, in Pa: MPA or KSI."""
        return MPA if self.standard.startswith("EN") else KSI


#: The standards, in the order a list offers their grades, with what each is for.
STANDARDS = {"EN 10025-2": "plates and shapes", "EN 10210-1": "hot finished tubes", "ASTM": ""}

_EN = {  # up to 40 mm: fy, fu; over 40 and up to 80 mm: fy, fu; in MPa
    "EN 10025-2": {"S235": (235, 360, 215, 360), "S275": (275, 430, 255, 410),
                   "S355": (355, 490, 335, 470), "S450": (440, 550, 410, 550)},
    "EN 10210-1": {"S235H": (235, 360, 215, 340), "S275H": (275, 430, 255, 410),
                   "S355H": (355, 510, 335, 490), "S420NH": (420, 540, 390, 520),
                   "S460NH": (460, 560, 430, 550)},
}
_ASTM = {"A992": (50, 65), "A572 Gr. 50": (50, 65), "A500 Gr. C": (50, 62), "A36": (36, 58)}


def _grades():
    for standard, listed in _EN.items():
        for name, (fy, fu, thick_fy, thick_fu) in listed.items():
            yield Grade(name, standard, (Band(0.040, fy * MPA, fu * MPA),
                                         Band(0.080, thick_fy * MPA, thick_fu * MPA)), 210e9)
    for name, (fy, fu) in _ASTM.items():
        yield Grade(name, "ASTM", (Band(None, fy * KSI, fu * KSI),), 29000 * KSI)


#: Every grade by its name, in the order a list offers them.
GRADES = {grade.name: grade for grade in _grades()}

#: How EN 10025-2 and EN 10210-1 write the same grades in full: S355J2+N, S355J2H.
_QUALITY = re.compile(r"^(s\d{3})(?:jr|j0|j2|k2)(h?)(?:\+[a-z]+)?$")


def _plain(name):
    name = re.sub(r"[\s.\-_]|astm|grade|gr", "", name.casefold())
    return _QUALITY.sub(r"\1\2", name)


_BY_PLAIN = {_plain(name): grade for name, grade in GRADES.items()}


def find(name):
    """The Grade that ``name`` names, however it is typed: "S355", "s355 J2+N", "A572 grade 50",
    "a992". None if there is no such grade here."""
    return _BY_PLAIN.get(_plain(str(name)))


def band_for(bands, thickness):
    """The Band of ``bands`` (from the thinnest) that a part of ``thickness`` (m) is in, or None
    if it is thicker than any of them allows. A thickness that isn't known, None, is in the
    last, the weakest."""
    if thickness is None:
        return bands[-1] if bands else None
    for band in bands:
        if band.thickness is None or thickness <= band.thickness * (1 + 1e-9):
            return band
    return None


def thickest(section):
    """How thick the thickest part of ``section`` (a SectionDef) is, in m, and what that part is
    called: (0.0107, "flange"). (None, "") for a custom outline or typed-in properties, whose
    parts Flexus doesn't know."""
    p = section.params
    if section.shape in ("i", "channel", "tee"):
        flange = max(p["tf"], p.get("tf2") or 0.0)
        return (flange, "flange") if flange >= p["tw"] else (p["tw"], "web")
    if section.shape in ("pipe", "box"):
        return p["t"], "wall"
    if section.shape == "angle":
        return p["t"], "leg"
    if section.shape == "rectangle":
        return min(p["b"], p["h"]), "plate"
    if section.shape == "circle":
        return p["d"], "bar"
    return None, ""
