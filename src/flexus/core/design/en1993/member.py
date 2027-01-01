"""Whether a steel member buckles, to EN 1993-1-1, 6.3: under a compression (6.3.1), by turning
over as it bends (6.3.2), and under both at once (6.3.3, with Annex A or B).

The forces are the largest along the length that buckles, in arrays with a row to each member and
a column to each combination, in N and N m; a Steel (flexus.core.design.en1993.section) says what
the members are of. The y axis is the one that a section is stronger about.

actions() turns what acts along the lengths that members buckle over (flexus.core.design.runs)
into the Actions that buckling() checks: it works out the critical moments, and how the shapes of
the moment diagrams count.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from ..runs import POINTS
from ..steel import I, over
from . import moments
from .section import class_of, effective, parts

__all__ = ["Actions", "actions", "buckling", "most", "reduction"]

#: The slenderness up to which lateral-torsional buckling takes nothing off a rolled section's
#: moment, and β (6.3.2.3(1), the values the code recommends).
PLATEAU, BETA = 0.4, 0.75
#: The least Cm of a member whose ends move sideways as it buckles (Table B.3), and the least that
#: Annex A is taken to give one: its Table A.2 is for ends that don't, so it goes by how far the
#: moments move them too, if that is more (moments.swaying). Table B.3 goes by the moments between
#: points that are held, so CmLT is no less for a length with a free end.
SWAY, SWAY_A = 0.9, 1.0
#: A moment diagram that the loads bow by less than this part of its largest moment has no load
#: whose height matters.
LOADED = 1e-6


@dataclass
class Actions:
    """What a member is checked for in each combination: arrays (members, combinations) unless
    they say otherwise, none of them negative.

    ``Ny`` and ``Nz`` are the largest compressions along the lengths that buckle about y and about
    z, 0 for none. ``My1`` and ``Mz1`` are the moments that go with buckling about y (6.61), and
    ``My2`` and ``Mz2`` those with buckling about z (6.62): the largest along the same lengths.

    ``Ly`` and ``Lz`` (members, 1) are the buckling lengths, k included. ``Lt`` (members, 1) is
    the length between the points that keep the member from twisting, 0 if it is held all along,
    ``turns`` (members, 1) says whether it can turn over at all, ``free`` (members, 1) that nothing
    holds one end of that length, and ``Mlt`` is the largest moment along it, which would turn
    it over. ``Mcr`` is the elastic critical moment, ``Mcr0`` (members, 1) that for a uniform
    moment, and ``C1`` how much larger the moment diagram makes it, without the height of the
    loads; ``kc`` is Table 6.6's factor.

    ``Cmy``, ``Cmz`` and ``CmLT`` are the factors of Table B.3. Annex A takes, for the diagrams of
    My and Mz, how many times the moment ``bend_y`` and ``bend_z`` each bends the member, the
    ``ratio_y`` and ``ratio_z`` of the moments at its ends and whether it is ``straight_y`` and
    ``straight_z`` between them, as moments.bending and moments.Shape have them. ``sway_y`` and
    ``sway_z`` (members, 1) say that the ends move sideways as the member buckles: how much it is
    bent is then the larger of that and moments.swaying().

    ``cls`` (members, 2, combinations) is the class of the section where it is used the most along
    the length that buckles about y, and along the one about z (runs.Acting), or None if nobody
    knows."""

    Ny: np.ndarray
    Nz: np.ndarray
    My1: np.ndarray
    My2: np.ndarray
    Mz1: np.ndarray
    Mz2: np.ndarray
    Ly: np.ndarray
    Lz: np.ndarray
    Lt: np.ndarray
    turns: np.ndarray
    free: np.ndarray
    Mlt: np.ndarray
    Mcr: np.ndarray
    Mcr0: np.ndarray
    C1: np.ndarray
    kc: np.ndarray
    Cmy: np.ndarray
    Cmz: np.ndarray
    CmLT: np.ndarray
    bend_y: np.ndarray
    bend_z: np.ndarray
    ratio_y: np.ndarray
    ratio_z: np.ndarray
    straight_y: np.ndarray
    straight_z: np.ndarray
    sway_y: np.ndarray
    sway_z: np.ndarray
    cls: np.ndarray | None = None


def actions(steel, acting):
    """The Actions of members of ``steel``, a Steel with a row to each of them, for what acts along
    the lengths that they buckle over (runs.Acting).

    Along a length that isn't known, one that was typed, the moments may be anything, so they are
    taken as the largest in the member all along it: every factor for their shape is 1. The
    loads that act at joints along it still count at their height."""
    here, turns, free = acting.spans, acting.spans.turns[:, None], acting.spans.free[:, None]
    shapes = [moments.shape(along) for along in (acting.along_y, acting.along_z,
                                                 acting.along_lateral)]
    known = [here.known[:, column, None] for column in range(3)]
    sway_y, sway_z = here.sways[:, 0, None], here.sways[:, 1, None]
    even = [np.where(there, moments.equivalent(shape), 1.0)
            for there, shape in zip(known, shapes, strict=True)]
    Mcr, Mcr0, C1, kc = _critical_moments(steel, acting, shapes[2])
    # Mb,Rd, which 6.61 and 6.62 compare My with, is for the largest along the lateral length.
    Mlt = np.where(turns, acting.My[:, 2], 0.0)
    bends = [np.where(sway, np.maximum(moments.bending(along), moments.swaying(along)),
                      moments.bending(along))
             for sway, along in ((sway_y, acting.along_y), (sway_z, acting.along_z))]
    return Actions(
        Ny=acting.N[:, 0], Nz=acting.N[:, 1], My1=np.maximum(acting.My[:, 0], Mlt),
        My2=np.maximum(acting.My[:, 1], Mlt), Mz1=acting.Mz[:, 0], Mz2=acting.Mz[:, 1],
        Ly=here.length[:, 0, None], Lz=here.length[:, 1, None], Lt=here.lateral[:, None],
        turns=turns, free=free, Mlt=Mlt, Mcr=Mcr, Mcr0=Mcr0, C1=C1, kc=kc,
        Cmy=np.where(sway_y, np.maximum(even[0], SWAY), even[0]),
        Cmz=np.where(sway_z, np.maximum(even[1], SWAY), even[1]),
        CmLT=np.where(free, np.maximum(even[2], SWAY), even[2]),
        bend_y=bends[0], bend_z=bends[1],
        ratio_y=np.where(known[0], shapes[0].ratio, 1.0),
        ratio_z=np.where(known[1], shapes[1].ratio, 1.0),
        straight_y=shapes[0].straight | ~known[0], straight_z=shapes[1].straight | ~known[1],
        sway_y=sway_y, sway_z=sway_z, cls=acting.cls)


def _critical_moments(steel, acting, shape):
    """Mcr of each member in each combination, that for a uniform moment, Mcr0, C1 and kc, from the
    ``shape`` of the moments along the lateral lengths (Actions says what each is)."""
    here, most = acting.spans, acting.My[:, 2]
    side, torsion, warping = steel.E * steel.Iz, steel.G * steel.It, steel.E * steel.Iw
    Mcr0 = moments.uniform_critical(here.lateral, side, torsion, warping)[:, None]
    rows = np.flatnonzero(here.free & (here.lateral > 0))
    if len(rows):  # held at one end alone
        even = np.ones((len(rows), POINTS))
        member = [array[rows] for array in (here.lateral, side, torsion, warping)]
        Mcr0[rows, 0] = moments.critical(even, *member, np.zeros(len(rows)), True)
    # How many times the moments can grow: with the loads at the shear centre, and at their height.
    level, high = np.full(most.shape, np.inf), np.full(most.shape, np.inf)
    turns, heights = here.turns & (here.lateral > 0), here.sides * steel.h[:, None] / 2
    groups = [(turns & here.known[:, 2] & (here.free == free), free) for free in (False, True)]
    for rows, free in groups:
        if rows.any():
            level[rows], high[rows] = _multiples(
                acting.along_lateral[rows], (shape.bow > LOADED * shape.largest)[rows] | free,
                [array[rows] for array in (here.lateral, side, torsion, warping)],
                heights[rows], free)
    rows = turns & ~here.known[:, 2]
    if rows.any():
        level[rows], high[rows] = _multiples_of_even(
            most[rows], acting.load[rows], here.lateral[rows, None], side[rows, None],
            torsion[rows, None], warping[rows, None], heights[rows])
    rows = rows & here.beyond
    if rows.any():
        _, loaded = _multiples(
            acting.along_lateral[rows], (shape.bow > LOADED * shape.largest)[rows],
            [array[rows] for array in (here.lateral, side, torsion, warping)], heights[rows], False)
        high[rows] = np.minimum(high[rows], loaded)
    bent, typed = most > 0, ~np.isnan(here.factor)[:, None]
    with np.errstate(invalid="ignore"):
        C1 = np.where(bent & turns[:, None] & here.known[:, 2, None], level * most / Mcr0, 1.0)
        lower = np.where(np.isfinite(level) & bent, high / level, 1.0)
    C1 = np.where(typed, here.factor[:, None], C1)
    # Table 6.6 has no cantilevers: 1 is on the safe side.
    kc = np.where((here.known[:, 2] & ~here.free)[:, None], moments.correction(shape, C1), 1.0)
    kc = np.where(typed, np.minimum(1 / np.sqrt(C1), 1.0), kc)
    return C1 * Mcr0 * lower, Mcr0, C1, kc


def _multiples(along, loaded, member, heights, free):
    """moments.critical() of the diagrams ``along`` (members, combinations, POINTS) of members with
    the length and the stiffnesses in ``member``, with the loads at the shear centre and at the
    worse of two ``heights`` (members, 2); those that aren't ``loaded`` have none that
    matters."""
    size = loaded.shape
    flat, loaded = along.reshape(-1, POINTS), loaded.ravel()
    member = [np.repeat(array, size[1]) for array in member]
    heights = np.repeat(heights, size[1], axis=0)
    level = moments.critical(flat, *member, np.zeros(len(flat)), free)
    found = []
    for column in range(2):
        height = heights[:, column]
        same = heights[:, 0] == height if column else np.zeros(len(flat), dtype=bool)
        times = np.where(same, found[0], level) if column else level.copy()
        some = loaded & (height != 0) & ~same
        if some.any():
            times[some] = moments.critical(flat[some], *(array[some] for array in member),
                                           height[some], free)
        found.append(times)
    return level.reshape(size), np.minimum(*found).reshape(size)


def _multiples_of_even(most, load, length, side, torsion, warping, heights):
    """The same for a moment ``most`` (members, combinations) all along a length that is held at
    both ends, with a uniform ``load`` acting at the ``heights``: a half wave of twist, for which
    the energy gives how many times both can grow."""
    turn = math.pi / length
    stiff = torsion * turn**2 + warping * turn**4
    with np.errstate(divide="ignore", invalid="ignore"):
        bent = most**2 / side
        level = np.sqrt(stiff / bent)
        found = []
        for column in range(2):
            push = load * heights[:, column, None]
            found.append((np.sqrt(push**2 + 4 * stiff * bent) - push) / (2 * bent))
    return level, np.minimum(*found)


def reduction(slenderness, alpha, plateau=0.2, beta=1.0):
    """The reduction factor χ of a buckling curve with the imperfection factor ``alpha``: 6.49,
    6.56, or with the ``plateau`` and ``beta`` of rolled sections 6.57."""
    phi = 0.5 * (1 + alpha * (slenderness - plateau) + beta * slenderness**2)
    root = np.sqrt(np.maximum(phi**2 - beta * slenderness**2, 0.0))
    return np.minimum(1 / (phi + root), 1.0)


def most(slender, A, E, fy, design):
    """The most compression that any strut may be under which is so ``slender`` and has an area
    ``A``, whatever its section is: that of 6.3.1 by a0, the best of its curves. ``fy`` is inf
    where nobody knows it."""
    with np.errstate(divide="ignore", invalid="ignore"):
        critical = math.pi**2 * E / np.square(slender)
        stress = reduction(np.sqrt(fy / critical), 0.13) * fy
    return np.where(np.isfinite(fy), stress, critical) * A / design.gamma_m1


def _critical(stiffness, length):
    """Euler's load of a bending ``stiffness`` E I over ``length``: inf where it is held all
    along."""
    with np.errstate(divide="ignore"):
        return np.where(length > 0, math.pi**2 * stiffness / np.asarray(length, float)**2, np.inf)


def buckling(steel, actions, gammas, lateral="general", interaction="B"):
    """The checks of 6.3 of members of ``steel`` (Steel.over(1)) for ``actions`` (an Actions).
    ``gammas`` are γM0, which the class goes by, and γM1; ``lateral`` and ``interaction`` are the
    methods of flexus.core.model.design (LATERAL, INTERACTION).

    Returns a namespace of what the forces are of what the member carries: ``buckling_y`` and
    ``buckling_z`` (6.3.1), ``torsional`` (6.3.1.4, for an I), ``lateral`` (6.3.2), ``both_y``
    (6.61) and ``both_z`` (6.62), and of the class of the section in each of these, ``cls``, by
    the same names. ``about_y`` and ``about_z`` are namespaces that say how those that buckle about
    y were found, and the others.

    The code doesn't say which class counts where it changes along a member. This takes the worse
    of two: that of the section under the largest forces along the length that buckles, all
    together, and that where it is used the most there, which the European Commission's book of
    examples takes. So a member whose lengths about y and z differ can have two classes."""
    a, strength = actions, steel.fy / gammas[0]
    classes = [class_of(parts(steel, -N, My, Mz, strength)) for N, My, Mz in
               ((a.Ny, a.My1, a.Mz1), (a.Nz, a.My2, a.Mz2))]
    if a.cls is not None:
        classes = [np.maximum(cls, a.cls[:, axis]) for axis, cls in enumerate(classes)]
    how = gammas, lateral, interaction
    about_y = _buckling(steel, a, classes[0], *how)
    about_z = about_y if np.array_equal(*classes) else _buckling(steel, a, classes[1], *how)
    each = dict(buckling_y=about_y, buckling_z=about_z, torsional=about_z, lateral=about_z,
                both_y=about_y, both_z=about_z)
    return SimpleNamespace(about_y=about_y, about_z=about_z,
                           cls={key: its.cls for key, its in each.items()},
                           **{key: getattr(its, key) for key, its in each.items()})


def _buckling(steel, a, cls, gammas, lateral, interaction):
    """All that buckling() finds with the section in the class ``cls`` (members, combinations).

    Of one of class 4 only a part acts, or, of a round tube, only some of the steel's strength
    ``fy`` counts (section.effective()): ``A`` and ``elastic`` are its area and its elastic moduli
    then."""
    r, gamma = SimpleNamespace(actions=a, cls=cls), gammas[1]
    *acts, r.rho_web, r.rho_flange = effective(steel)
    r.least, part, part_y, part_z = (np.where(r.cls == 4, its, 1.0) for its in acts)
    r.fy, r.A = steel.fy * r.least, steel.A * part
    r.elastic = steel.Wel_y * part_y, steel.Wel_z * part_z
    r.alpha_y = np.where(r.least < 1, steel.plain_y, steel.alpha_y)
    r.alpha_z = np.where(r.least < 1, steel.plain_z, steel.alpha_z)
    r.squash = squash = r.A * r.fy
    r.Ncry, r.Ncrz = _critical(steel.E * steel.Iy, a.Ly), _critical(steel.E * steel.Iz, a.Lz)
    r.slender_y, r.slender_z = np.sqrt(squash / r.Ncry), np.sqrt(squash / r.Ncrz)
    r.chi_y = reduction(r.slender_y, r.alpha_y)
    r.chi_z = reduction(r.slender_z, r.alpha_z)
    plastic = r.cls <= 2
    r.NRd, r.Npl = squash / gamma, squash / gammas[0]
    r.Wy = np.where(plastic, steel.Wpl_y, r.elastic[0])
    r.Wz = np.where(plastic, steel.Wpl_z, r.elastic[1])
    r.MyRd, r.MzRd = r.Wy * r.fy / gamma, r.Wz * r.fy / gamma
    r.Nby, r.Nbz = r.chi_y * r.NRd, r.chi_z * r.NRd
    r.buckling_y, r.buckling_z = over(a.Ny, r.Nby), over(a.Nz, r.Nbz)
    _twist(steel, a, r)
    _turn_over(steel, a, r, lateral)
    (_annex_a if interaction == "A" else _annex_b)(steel, a, r, plastic)
    r.both_y = over(a.Ny, r.Nby) + r.kyy * a.My1 / r.MbRd + r.kyz * a.Mz1 / r.MzRd
    r.both_z = over(a.Nz, r.Nbz) + r.kzy * a.My2 / r.MbRd + r.kzz * a.Mz2 / r.MzRd
    return r


def _twist(steel, a, r):
    """Buckling by twisting under a compression (6.3.1.4), of an I or H section, whose centre of
    twist is its centroid. A length with a free end twists as half of one twice as long does, like
    it bends: what keeps its other end from turning sideways holds both its flanges there."""
    if steel.kind != I:
        r.NcrT, r.torsional = np.full(np.shape(a.Lt), np.inf), np.zeros(np.shape(a.Nz))
        return
    r.i0 = np.sqrt((steel.Iy + steel.Iz) / steel.A)
    with np.errstate(divide="ignore"):
        r.Ltwist = np.where(a.free, 2 * a.Lt, a.Lt)
        warping = np.where(a.Lt > 0, math.pi**2 * steel.E * steel.Iw / r.Ltwist**2, np.inf)
    r.NcrT = (steel.G * steel.It + warping) / r.i0**2
    r.slender_t = np.sqrt(r.squash / r.NcrT)
    r.chi_t = reduction(r.slender_t, r.alpha_z)
    r.NbT = r.chi_t * r.NRd
    r.torsional = over(a.Nz, r.NbT)


def _turn_over(steel, a, r, lateral):
    """Lateral-torsional buckling (6.3.2): the general case, or the rolled sections' one, which
    counts the shape of the moment diagram once more (6.58)."""
    r.slender_lt = np.sqrt(r.Wy * r.fy / a.Mcr)
    r.rolled = lateral == "rolled" and steel.kind == I
    r.f = np.ones(np.shape(a.Mcr))
    if r.rolled:
        r.chi_table = reduction(r.slender_lt, steel.alpha_ltr, PLATEAU, BETA)
        with np.errstate(divide="ignore"):
            most = np.minimum(1 / r.slender_lt**2, 1.0)
        r.chi_table = np.minimum(r.chi_table, most)
        r.f = np.minimum(1 - 0.5 * (1 - a.kc) * (1 - 2 * (r.slender_lt - 0.8)**2), 1.0)
        chi = np.minimum(r.chi_table / r.f, most)
    else:
        chi = r.chi_table = reduction(r.slender_lt, steel.alpha_lt)
        if steel.kind != I:  # 6.3.2.2(4): a tube hardly ever turns over
            chi = np.where(r.slender_lt <= PLATEAU, 1.0, chi)
    r.chi_lt = np.where(a.turns & (a.Lt > 0), chi, 1.0)
    r.MbRd = r.chi_lt * r.MyRd
    r.lateral = np.where(a.turns & (a.Lt > 0), over(a.Mlt, r.MbRd), 0.0)


def _annex_b(steel, a, r, plastic):
    """The interaction factors of Annex B: Table B.1 for members that don't twist as they buckle,
    tubes and those held all along, and Table B.2 for the others. They are for a compression that
    the member carries: a larger one, with which it fails by 6.3.1 already, counts as that."""
    ny, nz = np.minimum(over(a.Ny, r.Nby), 1.0), np.minimum(over(a.Nz, r.Nbz), 1.0)
    y, z = np.minimum(r.slender_y, 1.0), np.minimum(r.slender_z, 1.0)
    r.kyy = a.Cmy * np.where(plastic, 1 + (y - 0.2) * ny, 1 + 0.6 * y * ny)
    bend = 1 + (2 * z - 0.6) * nz if steel.kind == I else 1 + (z - 0.2) * nz
    r.kzz = a.Cmz * np.where(plastic, bend, 1 + 0.6 * z * nz)
    r.kyz = np.where(plastic, 0.6, 1.0) * r.kzz
    r.twists = a.turns & (a.Lt > 0) & ((steel.kind == I) | (r.chi_lt < 1))
    part = z * nz / (a.CmLT - 0.25)
    slim = np.where(r.slender_z < 0.4, np.minimum(0.6 + r.slender_z, 1 - 0.1 * part),
                    1 - 0.1 * part)
    r.kzy = np.where(r.twists, np.where(plastic, slim, 1 - 0.05 * part),
                     np.where(plastic, 0.6, 0.8) * r.kyy)


def _annex_a(steel, a, r, plastic):
    """The interaction factors of Annex A. A compression that reaches the critical one, for which
    it has none, takes factors of 1: the check has failed by then. n_pl goes by γM0, as the
    corrigendum of 2009 has it, and counts once in Czz, as the exact limit of a stocky member
    needs (that corrigendum prints it twice)."""
    by_y, by_z, by_t = a.Ny / r.Ncry, a.Nz / r.Ncrz, a.Nz / r.NcrT
    fails = (by_y >= 1) | (by_z >= 1) | (by_t >= 1)
    by_y, by_z, by_t = (np.where(fails, 0.0, part) for part in (by_y, by_z, by_t))
    uy = (1 - by_y) / (1 - r.chi_y * by_y)
    uz = (1 - by_z) / (1 - r.chi_z * by_z)
    wy = np.minimum(steel.Wpl_y / steel.Wel_y, 1.5)
    wz = np.minimum(steel.Wpl_z / steel.Wel_z, 1.5)
    npl = np.maximum(a.Ny, a.Nz) / r.Npl
    most = np.maximum(r.slender_y, r.slender_z)
    held = ~(a.turns & (a.Lt > 0))
    lam0 = np.where(held, 0.0, np.sqrt(r.Wy * r.fy / a.Mcr0))
    alt = np.maximum(1 - steel.It / steel.Iy, 0.0)
    Cmy0 = _table_a2(a.ratio_y, a.straight_y, a.bend_y, by_y, a.sway_y)
    Cmz = _table_a2(a.ratio_z, a.straight_z, a.bend_z, by_z, a.sway_z)
    free = np.sqrt((1 - by_z) * (1 - by_t))
    r.twists = ~held & (lam0 > 0.2 * np.sqrt(a.C1) * np.sqrt(free)) & (alt > 0)
    N = np.maximum(a.Ny, a.Nz)
    with np.errstate(divide="ignore", invalid="ignore"):
        eps = np.where(N > 0, a.My1 / np.where(N > 0, N, 1.0) * r.A / r.elastic[0], np.inf)
        root = np.sqrt(eps) * alt
        part = np.where(np.isfinite(root), root / (1 + root), 1.0)
    Cmy = np.where(r.twists, Cmy0 + (1 - Cmy0) * part, Cmy0)
    CmLT = np.where(r.twists, np.maximum(Cmy**2 * alt / free, 1.0), 1.0)
    r.Cmy0, r.Cmy, r.Cmz, r.CmLT, r.lam0 = Cmy0, Cmy, Cmz, CmLT, lam0
    my, mz = a.My1 / r.MbRd, a.Mz1 / r.MzRd
    b = 0.5 * alt * lam0**2 * my * mz
    c = 10 * alt * lam0**2 / (5 + r.slender_z**4) * my / Cmy
    d = 2 * alt * lam0 / (0.1 + r.slender_z**4) * my / Cmy * mz / Cmz
    e = 1.7 * alt * lam0 / (0.1 + r.slender_z**4) * my / Cmy
    long = most + most**2
    Cyy = 1 + (wy - 1) * ((2 - 1.6 / wy * Cmy**2 * long) * npl - b)
    Cyz = 1 + (wz - 1) * ((2 - 14 / wz**5 * Cmz**2 * most**2) * npl - c)
    Czy = 1 + (wy - 1) * ((2 - 14 / wy**5 * Cmy**2 * most**2) * npl - d)
    Czz = 1 + (wz - 1) * (2 - 1.6 / wz * Cmz**2 * long - e) * npl
    yz, zy = 0.6 * np.sqrt(wz / wy), 0.6 * np.sqrt(wy / wz)
    r.Cyy = np.maximum(Cyy, steel.Wel_y / steel.Wpl_y)
    r.Cyz = np.maximum(Cyz, yz * steel.Wel_z / steel.Wpl_z)
    r.Czy = np.maximum(Czy, zy * steel.Wel_y / steel.Wpl_y)
    r.Czz = np.maximum(Czz, steel.Wel_z / steel.Wpl_z)
    first, second = Cmy * CmLT / (1 - by_y), Cmz / (1 - by_z)
    for name, value, bent in (("kyy", uy * first, 1 / r.Cyy), ("kyz", uy * second, yz / r.Cyz),
                              ("kzy", uz * first, zy / r.Czy), ("kzz", uz * second, 1 / r.Czz)):
        setattr(r, name, np.where(fails, 1.0, value * np.where(plastic, bent, 1.0)))


def _table_a2(ratio, straight, bend, part, sway):
    """Cm,0 of Table A.2, for a compression that is ``part`` of the critical one."""
    bent = 1 + (bend - 1) * part
    found = np.where(straight, 0.79 + 0.21 * ratio + 0.36 * (ratio - 0.33) * part, bent)
    return np.where(sway, np.maximum(np.maximum(found, bent), SWAY_A), found)
