"""The checks of steel members to AISC 360-22, the Specification for Structural Steel Buildings, by
LRFD or by ASD.

CHECKS lists them in the order that the code has them. sections() works out those of the
cross-section (chapters D, F and G) at places along members, and members() those between the points
that hold them (chapters E, F and H), of many members in many combinations at once. What either
gives has an array for the key of each check: how large what is asked of the member is, as a part of
what it carries, so that up to 1 it passes. explain() lists the numbers and the formulas behind one
of them, which start from those of given(), and clauses() says where the code has each check for a
section, by how slender it is.

The forces have to come from an analysis of the frame as it leans, by C2: SECOND_ORDER says so, and
times(), amplified(), slack_below(), yields(), yields_all(), left() and notional() what it has to be
like. designed() gives the sections for it. most() is how much a strut may be squeezed by at the
most, whatever its section is.

flexus.core.design.aisc360.section says what is covered and what isn't,
docs/design-checks-aisc.md describes it all, and docs/verification.md has the published examples
that it is compared with.
"""

from __future__ import annotations

import numpy as np

from ..checks import Check
from ..steel import TUBE, I
from .analysis import (
    amplified,
    askew,
    every,
    left,
    notional,
    slack_below,
    times,
    yields,
    yields_all,
)
from .explain import explain, given
from .member import actions, buckling, most, on_top
from .section import COMPACT, NONCOMPACT, SLENDER, Steel, designed, resistance, strengths, torsion

__all__ = ["CHECKS", "CLASSES", "SECOND_ORDER", "Steel", "amplified", "askew", "clauses",
           "designed", "every", "explain", "given", "left", "members", "most", "notional",
           "on_top", "places", "sections", "slack_below", "times", "yields", "yields_all"]

#: Whether the code asks for the forces of the frame as it leans.
SECOND_ORDER = True

#: The checks. Of two that ask as much of a member, the first is the simpler one.
CHECKS = (
    Check("tension", "Tension", "D2"),
    Check("compression_strong", "Compression, strong axis", "E3", True),
    Check("compression_weak", "Compression, weak axis", "E3", True),
    Check("torsional", "Torsional buckling", "E4", True),
    Check("bending_strong", "Bending, strong axis", "F2"),
    Check("bending_weak", "Bending, weak axis", "F6"),
    Check("lateral", "Lateral-torsional buckling", "F2", True),
    Check("shear_strong", "Shear, strong axis", "G2"),
    Check("shear_weak", "Shear, weak axis", "G6"),
    Check("combined", "Bending with axial force", "H1", True),
)
#: What ``cls`` says of how a section counts in a check, in words.
CLASSES = ("", "compact", "noncompact", "slender", "nonslender")


def places(steel, forces, rows, strong, design):
    """Where along members of ``steel`` sections() has to look: how far from their starts, (members,
    places, combinations). They are the ``rows`` of ``forces`` (runs.Forces). No strength changes
    with the forces, so the places of Forces.places() do."""
    return forces.places(rows)


def sections(steel, forces, strong, design):
    """The checks of the cross-section of members of ``steel``, a Steel with a row to each, for
    the ``forces`` in them (runs.Forces.at), whose members' own axis ``strong``, 0 or 1, is the
    one that they are the stronger about: each (members, places, combinations). ``design`` is
    the project's (flexus.core.model.design). What it gives has ``cls`` too, how the section
    counts in each check; ``torsion``, how much of the steel's strength in shear the torsion
    takes, which isn't checked; and ``used``, which is 0, as no check of a length goes by the
    place along it where a section is used the most."""
    swap = (strong == 1)[:, None, None]

    def of(own, other):
        return np.where(swap, forces[other], forces[own])

    steel = steel.over(2)
    found = resistance(steel, forces["N"], of("Vz", "Vy"), of("Vy", "Vz"), of("My", "Mz"),
                       of("Mz", "My"), design)
    found.torsion, found.used = torsion(steel, forces["T"], design), 0.0
    return found


def members(steel, acting, design):
    """The checks of members of ``steel``, a Steel with a row to each, between the points that hold
    them, for what acts along the lengths that they buckle over (runs.Acting): each (members,
    combinations)."""
    return buckling(steel.over(1), actions(acting), design)


def clauses(steel, design):
    """Where AISC 360 has each of the CHECKS for the sections of ``steel``: a list with a tuple for
    each section, of a clause for each check."""
    r = strengths(steel, design)
    slim = np.broadcast_to(r.slim, len(steel.A))
    web = None if r.web is None else r.web.cls
    found = []
    for row, slender in enumerate(slim):
        column, twists = ("E7", "E7") if slender else ("E3", "E4")
        if steel.kind == I:
            sideways = {COMPACT: "F2", NONCOMPACT: "F4", SLENDER: "F5"}[int(web[row])]
            bends = "F3" if sideways == "F2" and r.flange.cls[row] > COMPACT else sideways
            found.append(("D2", column, column, twists, bends, "F6", sideways, "G2", "G6", "H1"))
        else:
            bends, shears = ("F8", "G5") if steel.kind == TUBE else ("F7", "G4")
            found.append(("D2", column, column, twists, bends, bends, bends, shears, shears, "H1"))
    return found
