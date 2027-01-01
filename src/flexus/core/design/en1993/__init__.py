"""The checks of steel members to EN 1993-1-1:2005, Eurocode 3.

CHECKS lists them in the order that the code has them. sections() works out those of the
cross-section (6.2) at places along members, which places() chooses, and members() those of
buckling (6.3) along the lengths that they buckle over, of many members in many combinations at
once. What either gives has an array for the key of each check: how large what is asked of the
member is, as a part of what it carries, so that up to 1 it passes. explain() lists the numbers
behind one of them, and given() those that they all start from. most() is how much a strut may be
squeezed by at the most, whatever its section is.

flexus.core.design.en1993.section says what is covered and what isn't, and
docs/design-checks.md describes it all, with the examples from books that it is tested against.
"""

from __future__ import annotations

import numpy as np

from ..checks import Check
from ..steel import I
from .explain import explain, given
from .member import actions, buckling, most
from .section import Steel, class_of, parts, resistance, slender_webs, torsion

__all__ = ["CHECKS", "CLASSES", "SECOND_ORDER", "Steel", "clauses", "designed", "explain", "given",
           "members", "most", "places", "sections", "slender_webs"]

#: Whether the code asks for the forces of the frame as it leans. It does for one that sways easily
#: (5.2.1), and the front end says when that is so.
SECOND_ORDER = False

#: How many times the way between two places is halved to find where the class changes.
HALVES = 12
#: How near a tube has to be to class 3 at two places, as a part of the slenderness and the strength
#: that it takes, for it to be looked at in between, and at how many steps there.
NEAR, STEPS = 0.02, 16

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


def designed(section):
    """The section that an analysis for the checks has for ``section``, a SectionDef: itself."""
    return section


def places(steel, forces, rows, strong, design):
    """Where along members of ``steel``, a Steel with a row to each, sections() has to look: how far
    from their starts, (members, places, combinations). They are the ``rows`` of ``forces``
    (runs.Forces), and the rest is as sections() takes it.

    These are the places of Forces.places(). For sections that can be of class 3 or 4 there are
    those where a moment crosses over too: a part that the axial force compresses is the most
    slender there, for a short way only. And wherever a section goes to class 3 or to class 4
    between two of all these, there is the first place where it is of that. It loses its plastic
    strength on the way to class 3, so what is asked of it jumps there, and that can be the most
    there is. A tube that is bent both ways can be of class 3 for a very short way only, as where a
    tension leaves next to nothing of it compressed: _hidden() finds that."""
    found, gamma = forces.places(rows), design.gamma_m0
    # What is of class 1 or 2 under a compression alone is so under any forces.
    f = steel.fy / gamma
    some = np.flatnonzero(class_of(parts(steel, -steel.A * f, 0 * f, 0 * f, f)) > 2)
    if not len(some):
        return found
    steel, its, swap = steel.take(some), rows[some], strong[some] == 1
    more = np.zeros((len(rows), 4, found.shape[2]))
    more[some] = forces.crossings(its)
    x = np.sort(np.concatenate([found[some], more[some]], axis=1), axis=1)
    looks = _parts(steel.over(2), forces.at(its, x), swap[:, None, None], gamma)
    limit, member, place, k, worse = _changes(class_of(looks))
    changes = [limit, member, k, x[member, place, k], x[member, place + 1, k],
               worse[limit, member, place, k]]
    if steel.kind != I:
        hidden = _hidden(steel, forces, its, swap, gamma, x, looks, worse[0])
        changes = [np.concatenate(both) for both in zip(changes, hidden, strict=True)]
    limit, member, k, low, high, first = changes
    if not len(member):
        return np.concatenate([found, more], axis=1)
    before, after = np.where(first, (high, low), (low, high))
    steel, its, swap = steel.take(member), its[member], swap[member]
    for _ in range(HALVES):
        middle = (before + after) / 2
        there = class_of(_parts(steel, forces.at(its, middle, k), swap, gamma)) >= 3 + limit
        before, after = np.where(there, before, middle), np.where(there, middle, after)
    # A column for each that a member has in one combination.
    pair = member * x.shape[2] + k
    order = np.argsort(pair, kind="stable")
    first = np.flatnonzero(np.diff(pair[order], prepend=-1))
    column = np.arange(len(pair)) - np.repeat(first, np.diff(first, append=len(pair)))
    changes = np.zeros((len(rows), column.max() + 1, x.shape[2]))
    changes[some[member[order]], column, k[order]] = after[order]
    return np.concatenate([found, more, changes], axis=1)


def _changes(classes):
    """Where ``classes`` (members, places, …) go to 3 or to 4, or back, between two places: which
    of the two, the member, the first of the places and what else there is, and all that are of 3
    or more, and of 4."""
    # From class 1 to 2 nothing changes.
    worse = classes >= np.array([3, 4]).reshape(2, *[1] * classes.ndim)
    return (*np.nonzero(worse[:, :, 1:] != worse[:, :, :-1]), worse)


def _hidden(steel, forces, rows, swap, gamma, x, looks, worse):
    """Where tubes are of class 3 for a short way between two of the places ``x``, at neither of
    which they are (``worse``). ``looks`` are their Parts there. For each time that the class
    changes on the way it gives which class it is, the member, the combination, two steps along
    the member that it is between, and whether it is of that class at the first."""
    maybe = np.zeros(worse.shape, dtype=bool)[:, 1:]
    for part in looks:
        pressed = part.stress > -NEAR * steel.over(2).fy
        slender = np.broadcast_to(part.slenderness > part.second * (1 - NEAR), worse.shape)
        maybe |= (pressed[:, 1:] | pressed[:, :-1]) & (slender[:, 1:] | slender[:, :-1])
    maybe &= ~(worse[:, 1:] | worse[:, :-1]) & (np.diff(x, axis=1) > 0)
    member, place, k = np.nonzero(maybe)
    low, high = x[member, place, k], x[member, place + 1, k]
    steps = low[:, None] + (high - low)[:, None] * np.linspace(0.0, 1.0, STEPS + 1)
    each = np.repeat(np.arange(len(member)), STEPS + 1)
    there = forces.at(rows[member[each]], steps.ravel(), k[each])
    classes = class_of(_parts(steel.take(member[each]), there, swap[member[each]], gamma))
    limit, way, step, worse = _changes(classes.reshape(steps.shape))
    return (limit, member[way], k[way], steps[way, step], steps[way, step + 1],
            worse[limit, way, step])


def _parts(steel, forces, swap, gamma):
    """The Parts of sections under the ``forces``."""
    My, Mz = np.abs(forces["My"]), np.abs(forces["Mz"])
    return parts(steel, forces["N"], np.where(swap, Mz, My), np.where(swap, My, Mz),
                 steel.fy / gamma)


def sections(steel, forces, strong, design):
    """The checks of the cross-section of members of ``steel``, a Steel with a row to each, for
    the ``forces`` in them (runs.Forces.at), whose members' own axis ``strong``, 0 or 1, is the
    one that they are the stronger about: each (members, places, combinations). ``design`` is
    the project's (flexus.core.model.design). What it gives has ``cls`` too, the class of the
    section; ``used``, how much of it the axial force and the moments use, which says where along
    a member that is the most; and ``torsion``, how much of the steel's strength in shear the
    torsion takes, which isn't checked."""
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
    acts along the lengths that they buckle over (runs.Acting): each (members, combinations). What
    it gives has ``cls`` too, the class of the section in each check."""
    return buckling(steel.over(1), actions(steel, acting), (design.gamma_m0, design.gamma_m1),
                    design.lateral, design.interaction)


def clauses(steel, design):
    """Where EN 1993-1-1 has each of the CHECKS for the sections of ``steel``: a list with a tuple
    for each section, of a clause for each check. They are the same for every section."""
    return [tuple(check.clause for check in CHECKS)] * len(steel.A)
