"""Whether a steel member carries its forces between the points that hold it, to AISC 360-22: under
a compression (E3, E4 and E7), in bending that would turn it over (F2 to F5 and F7), and under
bending with an axial force (H1).

The forces are the largest along the length that buckles, in arrays with a row to each member and
a column to each combination, in N and N m; a Steel (flexus.core.design.aisc360.section) says what
the members are of. The x axis is the one that a section is stronger about.

actions() turns what acts along the lengths that members buckle over (flexus.core.design.runs)
into the Actions that buckling() checks. The forces come from an analysis that has moved the frame
sideways with its loads on it (P-Δ, C2). What it leaves out is that a compression bends a member
more between its ends (P-δ): B1, of Appendix 8, puts that right here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..runs import POINTS
from ..steel import BOX, TUBE, I, over
from .section import LEFT, NONSLENDER, SLENDER, classes, effective, strengths, usable

__all__ = ["BOWS", "REDUCED", "Actions", "actions", "alpha", "buckling", "on_top", "softened"]

#: The quarter points of a length, among the POINTS of a diagram, for Cb.
QUARTERS = tuple((POINTS - 1) * part // 4 for part in (1, 2, 3))
#: A moment diagram that is no further from a straight line than this part of its largest moment
#: counts as that of a member without loads between its ends, for Cm.
STRAIGHT = 0.01
#: The part of a member's stiffness that is left for its stability (C2.3), but for τb.
REDUCED = 0.8
#: The part of what buckles it under which a strut with pins at its ends bows in the analysis as
#: it would in truth: flexus.fea.analyses.bowing has the same as MOST.
BOWS = 0.9
#: How near the load at which it buckles a compression may come, for B1: past it nothing is left,
#: and the member fails by the compression alone, or by any bending with it.
NEAREST = 0.99


@dataclass
class Actions:
    """What a member is checked for in each combination: arrays (members, combinations) unless
    they say otherwise, none of them negative.

    ``Px`` and ``Py`` are the largest compressions along the lengths that buckle about x and about
    y, 0 for none, and ``Pt`` is the largest tension in the member itself. ``Mx1`` and ``My1``
    are the largest moments along the length that buckles about x, ``Mx2`` and ``My2`` those along
    the one about y, and ``Mx3`` and ``My3`` those in the member itself.

    ``Lcx`` and ``Lcy`` (members, 1) are the effective lengths, K included. ``Lb`` (members, 1) is
    the length between the points that keep the member from twisting, 0 if it is held all along,
    ``turns`` (members, 1) says whether it can turn over at all, ``free`` (members, 1) that nothing
    holds one end of that length, and ``Mlt`` is the largest moment along it, which would turn it
    over; ``Cb`` is what the shape of the moments along it makes of that (F1).

    ``L1x`` and ``L1y`` (members, 1) are the lengths that B1 goes by, and ``Cmx`` and ``Cmy`` its
    factors for the shape of the moments along them (Appendix 8)."""

    Px: np.ndarray
    Py: np.ndarray
    Pt: np.ndarray
    Mx1: np.ndarray
    My1: np.ndarray
    Mx2: np.ndarray
    My2: np.ndarray
    Mx3: np.ndarray
    My3: np.ndarray
    Lcx: np.ndarray
    Lcy: np.ndarray
    Lb: np.ndarray
    turns: np.ndarray
    free: np.ndarray
    Mlt: np.ndarray
    Cb: np.ndarray
    L1x: np.ndarray
    L1y: np.ndarray
    Cmx: np.ndarray
    Cmy: np.ndarray


def actions(acting):
    """The Actions of members for what acts along the lengths that they buckle over (runs.Acting).

    Along a length that isn't known, one that was typed, the moments may be anything, so they are
    taken as the largest in the member all along it: Cb and Cm are 1.

    The ends of a column move sideways with the frame, and the analysis has what that does to it,
    so B1 is for ends that don't. It doesn't have it for a level member that someone gave a K of
    more than 1, so for that one B1 is for its whole effective length, with a Cm of 1."""
    here = acting.spans
    known, tall = here.known[:, :, None], here.tall[:, None]
    ends_move = (here.sways & ~tall)[:, :, None]
    L1 = np.where(tall, here.braced, here.length)
    even = [np.where(known[:, column] & ~ends_move[:, column], _even(along), 1.0)
            for column, along in enumerate((acting.along_y, acting.along_z))]
    return Actions(
        Px=acting.N[:, 0], Py=acting.N[:, 1], Pt=acting.pulled,
        Mx1=acting.My[:, 0], My1=acting.Mz[:, 0], Mx2=acting.My[:, 1], My2=acting.Mz[:, 1],
        Mx3=acting.own[:, 0], My3=acting.own[:, 1],
        Lcx=here.length[:, 0, None], Lcy=here.length[:, 1, None], Lb=here.lateral[:, None],
        turns=here.turns[:, None], free=here.free[:, None],
        Mlt=np.where(here.turns[:, None], acting.My[:, 2], 0.0), Cb=_uneven(acting),
        L1x=L1[:, 0, None], L1y=L1[:, 1, None], Cmx=even[0], Cmy=even[1])


def _even(along):
    """Cm (A-8-4) of the moment diagrams ``along`` (..., POINTS): 0.6 - 0.4 M1 / M2, with the
    smaller of the moments at the ends over the larger one and negative where both bend the member
    the same way; and 1 for one that a load bows between them."""
    start, end = along[..., 0], along[..., -1]
    chord = start[..., None] + (end - start)[..., None] * np.linspace(0.0, 1.0, POINTS)
    bow, most = np.abs(along - chord).max(axis=-1), np.abs(along).max(axis=-1)
    first = np.abs(start) >= np.abs(end)
    larger, smaller = np.where(first, start, end), np.where(first, end, start)
    straight = (most > 0) & (bow <= STRAIGHT * most)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(straight, 0.6 + 0.4 * smaller / larger, 1.0)


def _uneven(acting):
    """Cb (F1-1) of the moments along the lateral lengths, or the one that was typed. It is 1 where
    one end is free, and where nobody knows the moments."""
    here, most = acting.spans, acting.My[:, 2]
    a, b, c = (np.abs(acting.along_lateral[..., place]) for place in QUARTERS)
    with np.errstate(divide="ignore", invalid="ignore"):
        found = np.where(most > 0, 12.5 * most / (2.5 * most + 3 * a + 4 * b + 3 * c), 1.0)
    found = np.where((here.known[:, 2] & ~here.free & here.turns)[:, None], found, 1.0)
    return np.where(np.isnan(here.factor)[:, None], found, here.factor[:, None])


def alpha(design):
    """What the loads are multiplied by to see how near a member or a frame is to buckling (C2.1):
    1.6 for ASD, whose loads are those in service, and 1 for LRFD."""
    return 1.6 if design.code == "aisc-asd" else 1.0


def softened(part):
    """τb (C2-2): how much of a member's stiffness in bending is left once its compression has made
    some of it yield, by the ``part`` that this is of what its section carries."""
    part = np.clip(part, 0.5, 1.0)
    return 4 * part * (1 - part)


def buckling(steel, actions, design):
    """The checks of members of ``steel`` (Steel.over(1)) between the points that hold them, for
    ``actions`` (an Actions), to the project's ``design``, LRFD or ASD.

    Returns what strengths() gives, with what the forces are of what may be used of the
    strengths: ``compression_strong`` and ``compression_weak`` (E3), ``torsional`` (E4),
    ``lateral`` (F2 to F5, F7) and ``combined`` (H1). ``cls`` has how the section counts in each
    of them, by the same names. The rest of it says how they were found."""
    r = strengths(steel, design)
    r.actions = actions
    _squeezed(steel, actions, r)
    _turned_over(steel, actions, r)
    _bent_more(steel, actions, r)
    _together(steel, actions, r)
    x, y = classes(steel, r)
    column = np.where(r.slim, SLENDER, NONSLENDER)
    pressed, bent = (r.mode < 2) & (np.where(r.mode, actions.Py, actions.Px) > 0), []
    for cls, moments in ((x, (actions.Mx1, actions.Mx2, actions.Mx3)),
                         (y, (actions.My1, actions.My2, actions.My3))):
        bent.append(np.where(np.choose(r.mode, np.broadcast_arrays(*moments)) > 0, cls, 0))
    bent = np.maximum(*bent)
    # The worst of what counts in it: a slender part, whichever force makes it one.
    r.cls = dict(compression_strong=column, compression_weak=column, torsional=column, lateral=x,
                 combined=np.where(pressed & (r.slim | (bent == 0)), column, bent))
    return r


def _elastic(stiffness, length):
    """The load at which a bending ``stiffness`` E I buckles over a ``length``: inf where it is held
    all along."""
    with np.errstate(divide="ignore"):
        return np.where(length > 0, math.pi**2 * stiffness / np.asarray(length, float)**2, np.inf)


def _squeezed(steel, a, r):
    """E3 for buckling about either axis, and E4 for twisting, each with the area that acts at the
    stress at which it buckles (E7). A rolled I twists as a column only where it is held against
    that further apart than against buckling about y; one made of plates may be thin enough to do so
    sooner than it buckles. One with a free end twists as half of one twice as long: what keeps its
    other end from turning sideways holds both its flanges there."""
    r.Lcz = np.where(a.free, 2 * a.Lb, a.Lb)
    r.twists = (steel.kind == I) & a.turns & (
        r.Lcz > np.where(steel.welded, 0.0, a.Lcy * (1 + 1e-9)))
    Fez = np.full(np.shape(r.twists), np.inf)
    if steel.kind == I:
        Fez = np.where(r.twists, (_elastic(steel.E * steel.Cw, r.Lcz) + steel.G * steel.J)
                       / (steel.Ix + steel.Iy), np.inf)
    for axis, Fe in (("x", _elastic(steel.E * steel.Ix, a.Lcx) / steel.A),
                     ("y", _elastic(steel.E * steel.Iy, a.Lcy) / steel.A), ("z", Fez)):
        _column(steel, r, axis, Fe)
    r.Pc_z = np.where(r.twists, r.Pc_z, np.inf)
    r.compression_strong, r.compression_weak = over(a.Px, r.Pc_x), over(a.Py, r.Pc_y)
    r.torsional = np.where(r.twists, over(a.Py, r.Pc_z), 0.0)


def _column(steel, r, axis, Fe):
    """What a column carries that buckles at the stress ``Fe`` while it is elastic, put in ``r``
    with the letter of the ``axis``: that stress, Fn (E3-2, E3-3), the area that acts at it and
    the widths of the parts that do (E7), and Pn and what may be used of it, Pc."""
    Fn = _stress(steel.Fy, Fe)
    Ae, be, he = effective(steel, r, Fn)
    Pc = usable(r.design, "Compression and bending") * Fn * Ae
    for name, value in dict(Fe=Fe, Fn=Fn, Ae=Ae, be=be, he=he, Pn=Fn * Ae, Pc=Pc).items():
        setattr(r, f"{name}_{axis}", value)


def _stress(Fy, Fe):
    """Fn of a column that buckles at the stress ``Fe`` while it is elastic (E3-2, E3-3)."""
    ratio = Fy / Fe
    return np.where(ratio <= 2.25, 0.658**np.minimum(ratio, 2.25) * Fy, 0.877 * Fe)


def most(slender, A, E, Fy, design):
    """The most compression that any strut may be under which is so ``slender`` and has an area
    ``A``, whatever its section is: that of E3, with none of its parts slender, and no more than
    BOWS of what buckles it in the analysis of chapter C, with REDUCED of its stiffness and by ASD
    under 1.6 times its loads. Past that the analysis no longer has how it gives way. ``Fy`` is inf
    where nobody knows it."""
    with np.errstate(divide="ignore", invalid="ignore"):
        Fe = math.pi**2 * E / np.square(slender)
        Fn = _stress(Fy, Fe)
    return np.minimum(usable(design, "Compression and bending") * Fn,
                      BOWS * REDUCED / alpha(design) * Fe) * A


def _turned_over(steel, a, r):
    """Lateral-torsional buckling."""
    r.held = ~(a.turns & (a.Lb > 0))
    r.Mnlt = np.where(r.held, r.Mpx, _sideways(steel, r, a.Cb, np.where(r.held, 1.0, a.Lb)))
    r.Mclt = usable(r.design, "Compression and bending") * r.Mnlt
    r.lateral = np.where(r.held, 0.0, over(a.Mlt, r.Mclt))


def _sideways(steel, r, Cb, Lb):
    """Mn of beams that nothing keeps from turning over along ``Lb``: F2, F4 and F5 for an I, by
    its web, and F7 for a box."""
    if steel.kind == I:
        slender = (Lb / r.radius)**2
        beyond = (r.Rpg * Cb * math.pi**2 * steel.E / slender
                  * np.sqrt(1 + 0.078 * r.twist * slender) * steel.Sx)
    else:
        beyond = 2 * Cb * (r.stiff if steel.kind == BOX else np.inf) / Lb
    with np.errstate(invalid="ignore"):
        between = Cb * (r.Mpx - (r.Mpx - r.Mr) * (Lb - r.Lp) / (r.Lr - r.Lp))
    return np.minimum(np.select([Lb <= r.Lp, Lb <= r.Lr], [r.Mpx, between], beyond), r.Mpx)


def on_top(steel, Lb, design):
    """How much of its strength against turning over along ``Lb`` (members,) each I of ``steel``
    has left if the loads push on its flange in compression, rather than act at mid-depth as
    chapter F has them: a part of 1, and the least there is, which is that for a Cb of 1.

    The commentary to F1 leaves out the square root of F2-4 for such loads, and so what the
    section's stiffness in torsion does for it. Lr is then as F5-5 has it."""
    r = strengths(steel, design)
    middle = _sideways(steel, r, 1.0, Lb)
    r.twist, r.Lr = 0.0, math.pi * r.radius * np.sqrt(steel.E / (LEFT * steel.Fy))
    return _sideways(steel, r, 1.0, Lb) / middle


def _bent_more(steel, a, r):
    """B1 (A-8-3) about each axis: how many times the compression makes the moments in a member,
    with the stiffness that the direct analysis method leaves it (C2.3)."""
    r.alpha, r.Pns = alpha(r.design), steel.Fy * effective(steel, r, steel.Fy)[0]
    for axis, inertia, P, length, Cm in (("x", steel.Ix, a.Px, a.L1x, a.Cmx),
                                         ("y", steel.Iy, a.Py, a.L1y, a.Cmy)):
        tau = softened(r.alpha * P / r.Pns)
        with np.errstate(divide="ignore", invalid="ignore"):
            # One that is held all along stays straight, even if all of it yields.
            Pe1 = np.where(length > 0, REDUCED * tau * _elastic(steel.E * inertia, length), np.inf)
            near = np.where(P > 0, np.minimum(r.alpha * P / Pe1, NEAREST), 0.0)
        for name, value in dict(tau=tau, Pe1=Pe1, B1=np.maximum(Cm / (1 - near), 1.0)).items():
            setattr(r, f"{name}{axis}", value)


def _together(steel, a, r):
    """H1: the axial force with the moments, for each way that the member can fail in: ``mode`` 0,
    buckling about x, 1, buckling about y or twisting, and 2, a tension. The moments are the
    largest along the length that buckles, or in the member itself, and that about x is compared
    with what the section carries, or along the lateral length with what turns it over, whichever
    says more. A round tube's moments are taken together, as one."""
    lateral = np.where(r.held, 0.0, over(a.Mlt, np.minimum(r.Mclt, r.Mcx)))
    parts = [(over(a.Px, r.Pc_x), r.B1x, a.Mx1, r.B1y, a.My1),
             (over(a.Py, np.minimum(r.Pc_y, r.Pc_z)), r.B1x, a.Mx2, r.B1y, a.My2),
             (over(a.Pt, r.Pct), 1.0, a.Mx3, 1.0, a.My3)]
    ratios = []
    for axial, Bx, Mx, By, My in parts:
        x, y = Bx * np.maximum(over(Mx, r.Mcx), lateral), By * over(My, r.Mcy)
        bent = np.hypot(x, y) if steel.kind == TUBE else x + y
        ratios.append(np.where(axial >= 0.2, axial + 8 / 9 * bent, axial / 2 + bent))
    ratios = np.stack(np.broadcast_arrays(*ratios))
    r.mode, r.combined = ratios.argmax(axis=0), ratios.max(axis=0)
