"""The checks of steel members to EN 1993-1-1:2005, Eurocode 3.

CHECKS lists them in the order that the code has them. sections() works out those of the
cross-section (6.2) at places along members, and members() those of buckling (6.3) along the
lengths that they buckle over, of many members in many combinations at once. What either gives
has an array for the key of each check: how large what is asked of the member is, as a part of
what it carries, so that up to 1 it passes. explain() lists the numbers behind one of them, and
given() those that they all start from.

flexus.core.design.en1993.section says what is covered and what isn't, and
docs/design-checks.md describes it all, with the examples from books that it is tested against.
"""

from __future__ import annotations

import numpy as np

from ..checks import Check
from .explain import explain, given
from .member import actions, buckling
from .section import Steel, resistance, slender_webs, torsion

__all__ = ["CHECKS", "CLASSES", "SECOND_ORDER", "Steel", "clauses", "explain", "given", "members",
           "sections", "slender_webs"]

#: Whether the code asks for the forces of the frame as it leans. It does for one that sways easily
#: (5.2.1), and the front end says when that is so.
SECOND_ORDER = False

#: The checks. Of two that ask as much of a member, the first is the simpler one.
CHECKS = (
    Check("tension", "Tension", "6.2.3"),
    Check("compression", "Compression", "6.2.4"),
    Check("bending_y", "Bending about y", "6.2.5", other="bending_z"),
    Check("bending_z", "Bending about z", "6.2.5", other="bending_y"),
    Check("shear_z", "Shear along z", "6.2.6", other="shear_y"),
    Check("shear_y", "Shear along y", "6.2.6", other="shear_z"),
    Check("combined", "Bending, shear and axial force", "6.2.10"),
    Check("buckling_y", "Buckling about y", "6.3.1", True, "buckling_z"),
    Check("buckling_z", "Buckling about z", "6.3.1", True, "buckling_y"),
    Check("torsional", "Torsional buckling", "6.3.1.4", True),
    Check("lateral", "Lateral-torsional buckling", "6.3.2", True),
    Check("both_y", "Bending and compression about y", "6.3.3", True, "both_z"),
    Check("both_z", "Bending and compression about z", "6.3.3", True, "both_y"),
)
#: What ``cls`` says of a section, in words.
CLASSES = ("", "class 1", "class 2", "class 3", "class 4")


def sections(steel, forces, strong, design):
    """The checks of the cross-section of members of ``steel``, a Steel with a row to each, for
    the ``forces`` in them (runs.Forces.at), whose members' own axis ``strong``, 0 or 1, is the
    one that they are the stronger about: each (members, places, combinations). ``design`` is
    the project's (flexus.core.model.design). What it gives has ``cls`` too, the class of the
    section, and ``torsion``, how much of the steel's strength in shear the torsion takes,
    which isn't checked."""
    swap = (strong == 1)[:, None, None]

    def of(own, other):
        return np.where(swap, forces[other], forces[own])

    steel = steel.over(2)
    found = resistance(steel, forces["N"], of("Vy", "Vz"), of("Vz", "Vy"), of("My", "Mz"),
                       of("Mz", "My"), (design.gamma_m0, design.gamma_m1))
    found.torsion = torsion(steel, forces["T"], design.gamma_m0)
    return found


def members(steel, acting, design):
    """The checks of members of ``steel``, a Steel with a row to each, against buckling, for what
    acts along the lengths that they buckle over (runs.Acting): each (members, combinations)."""
    return buckling(steel.over(1), actions(steel, acting), (design.gamma_m0, design.gamma_m1),
                    design.lateral, design.interaction)


def clauses(steel, design):
    """Where EN 1993-1-1 has each of the CHECKS for the sections of ``steel``: a list with a tuple
    for each section, of a clause for each check. They are the same for every section."""
    return [tuple(check.clause for check in CHECKS)] * len(steel.A)
