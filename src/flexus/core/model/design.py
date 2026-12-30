"""What a project says of the design of its members: the design code they are checked to, with
the choices that code leaves open (Design), and what a person typed of one member's buckling
lengths (MemberDesign).

A member's lengths are worked out from what holds it (flexus.core.design.lengths), so a project
keeps only what was typed in their place. The steel's strength is its material's
(MaterialDef.grade and strengths), and how a section is made, which its buckling curve goes by,
the section's (SectionDef.made). None of it changes an analysis.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import NamedTuple

from .common import ProjectError, check_number, listed

__all__ = ["CODES", "GAMMAS", "INTERACTION", "LATERAL", "LOADS_AT", "RESISTANCE", "Code",
           "Design", "MemberDesign"]


class Code(NamedTuple):
    """A design code: its ``name`` in a list, the ``short`` one where there is less room, and its
    ``family``, "en" or "aisc", which the words and symbols of its checks go by."""

    name: str
    short: str
    family: str


#: The design codes, in the order a list offers them, after None ("").
CODES = {
    "en-1993": Code("EN 1993-1-1:2005", "EN 1993-1-1", "en"),
    "aisc-lrfd": Code("AISC 360-22, LRFD", "AISC 360-22", "aisc"),
    "aisc-asd": Code("AISC 360-22, ASD", "AISC 360-22", "aisc"),
}
#: The partial factors of EN 1993-1-1 and the values it recommends (6.1). A National Annex may
#: give others.
GAMMAS = {"gamma_m0": 1.0, "gamma_m1": 1.0, "gamma_m2": 1.25}
GAMMA_LIMITS = 0.5, 3.0
#: The factors that AISC 360-22 sets for each kind of strength: phi, which LRFD multiplies it by,
#: and Omega, which ASD divides it by (chapters D, E, F and G; the last is G2.1(a)'s).
RESISTANCE = {"Compression and bending": (0.90, 1.67), "Tension, yielding": (0.90, 1.67),
              "Tension, net section": (0.75, 2.00), "Shear": (0.90, 1.67),
              "Shear in most rolled I shapes": (1.00, 1.50)}
#: How EN 1993-1-1 works out lateral-torsional buckling, and how a member's compression and
#: bending act together (6.3.3): the methods that it offers.
LATERAL = {"general": "General case, 6.3.2.2", "rolled": "Rolled sections, 6.3.2.3"}
INTERACTION = {"B": "Annex B", "A": "Annex A"}
#: Where across a beam's depth its loads act. On the top flange, they push it further over as it
#: twists, so it buckles sooner.
LOADS_AT = {"top": "Top flange", "centre": "Shear centre", "bottom": "Bottom flange"}
#: The longest buckling length (m), and the largest k and moment factor, that aren't typing errors.
MOST_LENGTH, MOST_K, MOST_MOMENT_FACTOR = 1e4, 100.0, 10.0


@dataclass(frozen=True)
class Design:
    """The design code of a project, one of CODES, or "" for none, and what EN 1993-1-1 leaves
    open: its partial factors (GAMMAS), the method for lateral-torsional buckling (LATERAL) and
    the one for compression with bending (INTERACTION). AISC 360 fixes its own factors."""

    code: str = ""
    gamma_m0: float = GAMMAS["gamma_m0"]
    gamma_m1: float = GAMMAS["gamma_m1"]
    gamma_m2: float = GAMMAS["gamma_m2"]
    lateral: str = "general"
    interaction: str = "B"

    def checked(self):
        """The same, with its numbers as floats, or ProjectError saying what is wrong."""
        for value, known, what in ((self.code, ("", *CODES), "The design code"),
                                   (self.lateral, LATERAL, "The method for lateral-torsional "
                                                           "buckling"),
                                   (self.interaction, INTERACTION, "The method for compression "
                                                                   "with bending")):
            if value not in known:
                names = [repr(name) for name in known]
                raise ProjectError(f"{what} must be {listed(names, 'or')}, not {value!r}.")
        low, high = GAMMA_LIMITS
        factors = {}
        for name in GAMMAS:
            what = f"γM{name[-1]}"
            factors[name] = check_number(getattr(self, name), what)
            if not low <= factors[name] <= high:
                raise ProjectError(f"{what} must be from {low:g} to {high:g}.")
        return replace(self, **factors)

    @property
    def family(self):
        """"en", "aisc" or, with no code, ""."""
        return CODES[self.code].family if self.code else ""


@dataclass(frozen=True)
class MemberDesign:
    """What was typed of a member's buckling: each value None where Flexus works it out.

    ``length_y`` and ``length_z`` (m) are how long it is when it buckles about its y and its z
    axis, between the points that hold it: 0 if it is held all along. ``k_y`` and ``k_z`` turn
    them into the lengths the code takes. ``length_lt`` is the length between the points that
    keep its compression flange from moving sideways, for lateral-torsional buckling,
    ``moment_factor`` how the shape of the moment diagram along it counts, C1 in EN 1993-1-1 and
    Cb in AISC 360, and ``loads_at`` where its loads act (LOADS_AT), for EN 1993-1-1."""

    length_y: float | None = None
    k_y: float | None = None
    length_z: float | None = None
    k_z: float | None = None
    length_lt: float | None = None
    moment_factor: float | None = None
    loads_at: str | None = None

    def checked(self):
        """The same, with its numbers as floats, or ProjectError saying what is wrong."""
        numbers = {}
        for name, what, most in (
                ("length_y", "The length about y", MOST_LENGTH), ("k_y", "k about y", MOST_K),
                ("length_z", "The length about z", MOST_LENGTH), ("k_z", "k about z", MOST_K),
                ("length_lt", "The length for lateral-torsional buckling", MOST_LENGTH),
                ("moment_factor", "The moment factor", MOST_MOMENT_FACTOR)):
            value = getattr(self, name)
            if value is None:
                continue
            value = numbers[name] = check_number(value, what)
            if name.startswith("length"):
                if value < 0:
                    raise ProjectError(f"{what} can't be negative. 0 means held all along.")
            elif value <= 0:
                raise ProjectError(f"{what} must be greater than zero.")
            if value > most:
                raise ProjectError(f"{what} must be {most:g}{' m' if most == MOST_LENGTH else ''}"
                                   " or less.")
        if self.loads_at is not None and self.loads_at not in LOADS_AT:
            raise ProjectError(f"The loads must act at {listed(map(repr, LOADS_AT), 'or')}, not "
                               f"{self.loads_at!r}.")
        return replace(self, **numbers)

    @property
    def typed(self):
        """The values that were typed, by name."""
        return {f.name: value for f in fields(self)
                if (value := getattr(self, f.name)) is not None}
