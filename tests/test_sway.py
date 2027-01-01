"""How near a frame is to swaying over (flexus.fea.analyses.sway), against posts worked out by hand,
the buckling analysis of the same frames, with their members in enough pieces, and a slow and plain
reckoning with those pieces, Fine."""

import math
import random
from dataclasses import replace
from itertools import pairwise

import numpy as np
import pytest
import scipy.linalg as sla

from flexus import Material, Model, Section
from flexus.fea.analyses import squeezed
from flexus.fea.analyses.cases import solve_cases
from flexus.fea.analyses.drawn import Drawn
from flexus.fea.analyses.sway import solve_sway
from flexus.fea.assembly import released_ends
from flexus.fea.elements.beam import (
    geometric_stiffness,
    transformation,
    uneven_geometric_stiffness,
)

STEEL = Material(E=210e9, G=81e9)
HEB = Section(A=149e-4, Iy=25170e-8, Iz=8563e-8, J=185e-8)
IPE = Section(A=84.5e-4, Iy=23130e-8, Iz=1318e-8, J=51e-8)
IPE300 = Section(A=53.8e-4, Iy=8356e-8, Iz=604e-8, J=20.1e-8)
HEB260 = Section(A=118e-4, Iy=14920e-8, Iz=5135e-8, J=124e-8)
HEB160 = Section(A=54.3e-4, Iy=2492e-8, Iz=889e-8, J=31.2e-8)
HEA200 = Section(A=53.8e-4, Iy=3692e-8, Iz=1336e-8, J=21e-8)
CHS89 = Section(A=13.2e-4, Iy=116e-8, Iz=116e-8, J=233e-8)
HEA140 = Section(A=31.4e-4, Iy=1033e-8, Iz=389e-8, J=8.13e-8)
HEA100 = Section(A=21.2e-4, Iy=349e-8, Iz=134e-8, J=5.2e-8)
FIXED = ("ux", "uy", "uz", "rx", "ry", "rz")
PINNED = ("ux", "uy", "uz", "rz")
PINS = ("ry1", "rz1", "ry2", "rz2")


class Frame(Model):
    """A Model whose nodes are made where its members meet, all turned by ``turn`` about Z."""

    def __init__(self, turn=0.0, parts=1):
        super().__init__()
        self.turn, self.parts, self.at = turn, parts, {}

    def node(self, x, y, z):
        key = round(x, 6), round(y, 6), round(z, 6)
        if key not in self.at:
            c, s = math.cos(self.turn), math.sin(self.turn)
            self.at[key] = len(self.at) + 1
            self.add_node(self.at[key], (c * x - s * y, s * x + c * y, z))
        return self.at[key]

    def member(self, start, end, section, pinned=False):
        """A member with pins at both of its ends if it is ``pinned``, or at its "end" alone."""
        start, end = np.array(start, dtype=float), np.array(end, dtype=float)
        upright = start[0] == end[0] and start[1] == end[1]
        points = [self.node(*(start + (end - start) * k / self.parts))
                  for k in range(self.parts + 1)]
        for k, (one, other) in enumerate(pairwise(points)):
            released = (PINS[:2] if pinned is True and k == 0 else ()) + (
                PINS[2:] if pinned and k == self.parts - 1 else ())
            self.add_beam(max(self.beams, default=0) + 1, one, other, STEEL, section,
                          releases=released, roll=self.turn if upright else 0.0)


def storeys(heights, xs=(0, 6), ys=(0, 5), base=FIXED, pinned=False, braces=(), load=1e5, **how):
    """A frame of columns at ``xs`` and ``ys`` with beams between them at the ``heights``, and a
    load on each column at each."""
    frame = Frame(**how)
    for x in xs:
        for y in ys:
            for low, high in pairwise((0.0, *heights)):
                frame.member((x, y, low), (x, y, high), HEB)
            frame.fix(frame.node(x, y, 0.0), base)
    for z in heights:
        for y in ys:
            for one, other in pairwise(xs):
                frame.member((one, y, z), (other, y, z), IPE, pinned)
        for x in xs:
            for one, other in pairwise(ys):
                frame.member((x, one, z), (x, other, z), IPE, pinned)
        for x in xs:
            for y in ys:
                frame.add_load(frame.node(x, y, z), fz=-load)
    for start, end in braces:
        frame.member(start, end, IPE, pinned=True)
    return frame


def sway(model, factors=((1.0,),), planar=False, **how):
    return solve_sway(Drawn(model, solve_cases([model]), planar), np.array(factors), **how)


def buckling(model, planar=False):
    """The lowest factor of a frame's own buckling analysis."""
    return model.solve_buckling(1, planar=planar).load_factors[0]


class Fine:
    """The ``model`` of a frame with each of its members in so many ``parts``, one after another,
    and what it does as its loads grow: a slow and plain reckoning. What moves are its nodes and,
    after those, the released ends of its beams by themselves."""

    def __init__(self, model, parts, planar=False):
        self.parts, self.drawn = parts, Drawn(model, solve_cases([model]), planar)
        drawn, ends = self.drawn, released_ends(model, planar)
        self.free = np.r_[drawn.free, np.ones(ends.count, dtype=bool)]
        self.K = sla.block_diag(drawn.K[drawn.free][:, drawn.free].toarray(),
                                ends.stiffness.toarray() if ends.count else np.zeros((0, 0)))
        #: Of each member, as it bends about each of its axes: by what the loads push it on; by
        #: what they would if it stayed straight; and how many times them buckle it by itself, with
        #: pinned ends.
        self.pushes, self.straight, self.own = [], [], []
        for first in range(0, len(drawn.beams), parts):
            rows = range(first, first + parts)
            beam, L, R = drawn.beams[first], drawn.cases.lengths[first], drawn.ways[first]
            its, N = beam.section, drawn.cases.axial[rows, 0]
            for axis, turn, I in ((1, 5, its.Iz), (2, 4, its.Iy)):
                some, own = [axis, turn, axis + 6, turn + 6], []
                for row in rows:
                    push = (uneven_geometric_stiffness(drawn.more[row, 0], L)
                            - geometric_stiffness(N[row - first], its.A, its.Iy, its.Iz, L))
                    own.append(push[np.ix_(some, some)])
                    bid = drawn.beams[row].id
                    moves = ends.moves.get(bid, transformation(R))[some]
                    dofs = np.r_[drawn.dofs[row], len(drawn.free) + ends.first.get(bid, 0)
                                 + np.arange(moves.shape[1] - 12)]
                    self.pushes.append(self._at(dofs, moves.T @ own[-1] @ moves))
                way = np.r_[R[axis], -R[axis]]
                self.straight.append(self._at(
                    np.r_[drawn.dofs[first, :3], drawn.dofs[first + parts - 1, 6:9]],
                    -N.mean() / (parts * L) * np.outer(way, way)))
                self.own.append(self._by_itself(own, beam.material.E * I, L, axis))

    def _at(self, dofs, matrix):
        """Where each number of the ``matrix``, which is for these ``dofs``, is in one for all that
        are free, row after row; and those numbers."""
        place = np.where(self.free, np.cumsum(self.free) - 1, -1)[dofs]
        i, j = np.broadcast_arrays(place[:, None], place)
        some = (i >= 0) & (j >= 0)
        return (i * len(self.K) + j)[some], matrix[some]

    def _by_itself(self, pushes, EI, L, axis):
        size = np.array([1, L if axis == 1 else -L] * 2)
        bends = EI / L**3 * np.outer(size, size) * [[12, 6, -12, 6], [6, 4, -6, 2],
                                                    [-12, -6, 12, -6], [6, 2, -6, 4]]
        stiff, push = np.zeros((2, 2 * self.parts + 2, 2 * self.parts + 2))
        for k, its in enumerate(pushes):
            stiff[2 * k:2 * k + 4, 2 * k:2 * k + 4] += bends
            push[2 * k:2 * k + 4, 2 * k:2 * k + 4] += its
        some = np.ix_(*[np.delete(np.arange(len(stiff)), [0, len(stiff) - 2])] * 2)
        most = sla.eigh(push[some], stiff[some], eigvals_only=True)[-1]
        return 1 / most if most > 0 else math.inf

    def left(self, times, held=False):
        """The stiffness that the frame has left under so many ``times`` its loads. If its members
        are ``held``, each bends out as at 0.9 of what buckles it by itself at the most, and what
        squeezes it beyond that leans it as a straight bar."""
        part = np.minimum(1.0, 0.9 * np.array(self.own) / times) if held else np.ones(len(self.own))
        its = [*zip(self.pushes, np.repeat(part, self.parts), strict=True),
               *zip(self.straight, 1 - part, strict=True)]
        lost = np.bincount(np.concatenate([at for (at, _), _ in its]),
                           np.concatenate([its * part for (_, its), part in its]), self.K.size)
        return self.K - times * lost.reshape(self.K.shape)

    def bears(self):
        """How many times its loads the frame bears with its members held, by halving."""
        def stands(times):
            try:
                np.linalg.cholesky(self.left(times, held=True))
            except np.linalg.LinAlgError:
                return False
            return True
        low, high = 0.0, 1.0
        while stands(high):
            low, high = high, 2 * high
            if high > 1000:
                return math.inf
        while high - low > 1e-4 * high:
            middle = (low + high) / 2
            low, high = (middle, high) if stands(middle) else (low, middle)
        return high

    def ways(self):
        """The factors under which the frame buckles, the lowest first; and of each way in which it
        does, how much of its energy goes into moving the ends of its members."""
        K = self.K
        size, ways = sla.eigh(K - self.left(1.0), K)
        some = size > 1e-9 * np.abs(size).max()
        size, ways = size[some][::-1], ways[:, some][:, ::-1]
        ends, dofs = np.zeros(len(self.free), dtype=bool), self.drawn.dofs
        ends[dofs[::self.parts, :3]] = ends[dofs[self.parts - 1::self.parts, 6:9]] = True
        on = ends[self.free]
        across = K[np.ix_(~on, on)]
        moving = K[np.ix_(on, on)] - across.T @ np.linalg.solve(K[np.ix_(~on, ~on)], across)
        return 1 / size, np.einsum("iw,ij,jw->w", ways[on], moving, ways[on])

    def sway(self):
        """How many times its loads sway it over. That is what it bears with its members held, or
        the first factor at which it buckles in a way of whose energy at least half goes into
        moving its joints, if that is less. So it is too if the frame buckles in no way until just
        after the first of them."""
        (factors, shares), held = self.ways(), self.bears()
        first = next(iter(factors[shares >= 0.5]), math.inf)
        return first if factors[0] > held and first < 1.3 * held else min(held, first)


def post(load=1e5, **push):
    model = Model()
    model.add_node(1, (0, 0, 0))
    model.add_node(2, (0, 0, 5))
    model.add_beam(1, 1, 2, STEEL, HEB)
    model.fix(1)
    model.add_load(2, fz=-load, **push)
    return model


EULER = math.pi**2 * 210e9 * 8563e-8 / 100  # of a post 5 m high that is free at its top, in N


def test_a_free_post_sways_at_its_buckling_load():
    found = sway(post())
    assert found.factors[0] == pytest.approx(EULER / 1e5, rel=1e-5)
    assert found.nodes == [2] and found.lowest == 0
    assert np.abs(found.moves[0]) == pytest.approx([1, 0, 0])


@pytest.mark.parametrize("up", [True, False])
@pytest.mark.parametrize("base, top, exact", [
    (PINNED, ("rx", "ry", "rz"), 3.4766), (FIXED, (), 7.8373)])
def test_a_load_along_a_post_counts_as_it_adds_up_on_the_way_down(base, top, exact, up):
    """Of a load W that is spread over a length L, on a post on a pin whose top moves without
    turning, and on a mast: ``exact`` times E I / L² is what buckles each, from Bessel functions."""
    model = Model()
    model.add_node(1, (0, 0, 0))
    model.add_node(2, (0, 0, 5))
    model.add_beam(1, *((1, 2) if up else (2, 1)), STEEL, HEB)
    model.fix(1, base)
    model.fix(2, top or ("rz",))
    model.add_uniform_load(1, 0, 0, -1e5 / 5, local=False)
    unit = 210e9 * 8563e-8 / 5**2 / 1e5
    assert sway(model).factors[0] == pytest.approx(exact * unit, rel=2e-5)


def test_the_stiffness_of_an_uneven_axial_force_is_that_of_its_shapes():
    """As much work as the axial force does along the cubic shapes that an element bends in, at
    five Gauss points."""
    L, N, more = 3.0, 70e3, 40e3
    points, weights = np.polynomial.legendre.leggauss(5)
    s, weights = (points + 1) / 2, weights / 2 * L
    slopes = np.array([(6 * s**2 - 6 * s) / L, 1 - 4 * s + 3 * s**2,
                       (6 * s - 6 * s**2) / L, 3 * s**2 - 2 * s])
    work = (slopes * weights * (N + more * (s - 0.5))) @ slopes.T
    kg = geometric_stiffness(N, 1.0, 0.5, 0.5, L) + uneven_geometric_stiffness(more, L)
    for dofs, signs in (([1, 5, 7, 11], (1, 1, 1, 1)), ([2, 4, 8, 10], (1, -1, 1, -1))):
        assert kg[np.ix_(dofs, dofs)] == pytest.approx(work * np.outer(signs, signs), rel=1e-9)
    kg[np.ix_([1, 5, 7, 11], [1, 5, 7, 11])] = kg[np.ix_([2, 4, 8, 10], [2, 4, 8, 10])] = 0
    assert set(np.flatnonzero(kg.any(axis=0))) == {3, 9}  # nothing but what twists it is left


def test_what_pushes_a_beam_on_is_what_its_element_has():
    """The same squeeze, more of it at one end than at the other, as the ends of the beam move."""
    model = Model()
    model.add_node(1, (0, 0, 0))
    model.add_node(2, (0, 0, 3))
    model.add_beam(1, 1, 2, STEEL, HEB, roll=0.3)
    model.fix(1)
    model.add_load(2, fz=-7e4)
    model.add_uniform_load(1, 0, 0, -4e4 / 3, local=False)
    drawn = Drawn(model, solve_cases([model]))
    loads = squeezed.Loads(squeezed.Frame(drawn), -drawn.cases.axial[:, 0], drawn.more[:, 0])
    pushes = squeezed.Loaded(loads, 1.0, held=False)._squeezing(slice(None), 0)[0]
    kg = geometric_stiffness(-9e4, HEB.A, HEB.Iy, HEB.Iz, 3.0) + uneven_geometric_stiffness(4e4, 3)
    assert pushes == pytest.approx(-kg, rel=1e-9, abs=1e-6)


@pytest.mark.parametrize("parts", [1, 2, 5])
@pytest.mark.parametrize("on_top, along, exact", [
    (1.0, 0.0, math.pi**2), (0.0, 1.0, 18.5687), (4.77, math.pi**2, 1.0),
    (-0.657, 2 * math.pi**2, 1.0)])
def test_what_buckles_a_member_by_itself(on_top, along, exact, parts):
    """Between two pins, with so many times a load on its top and so many times that load spread
    along it: the load that does is ``exact`` times E I / L² (Timoshenko and Gere, Theory of
    Elastic Stability, 2.12). In pieces, it is one member all the same."""
    frame = Frame(parts=parts)
    frame.member((0, 0, 0), (0, 0, 5), HEB)
    top = frame.node(0, 0, 5)
    frame.fix(1, PINNED)
    frame.fix(top, ("ux", "uy", "rz"))
    frame.add_load(top, fz=-1e5 * on_top)
    for beam in frame.beams:
        frame.add_uniform_load(beam, wz=-1e5 * along / 5, local=False)
    drawn = Drawn(frame, solve_cases([frame]))
    loads = squeezed.Loads(squeezed.Frame(drawn), -drawn.cases.axial[:, 0], drawn.more[:, 0])
    for axis, I in ((0, HEB.Iy), (1, HEB.Iz)):
        times = exact * 210e9 * I / 5**2 / 1e5
        members, by = loads.beyond(axis, times)
        assert list(members) == [0] and by == pytest.approx([1 / squeezed.OWN], rel=3e-3)


def test_the_factor_goes_down_as_the_loads_go_up():
    found = sway(post(), [[1.0, 2.0, 0.5]])
    assert found.factors[0] == pytest.approx(2 * found.factors[1])
    assert found.factors[2] == pytest.approx(2 * found.factors[0]) and found.lowest == 1


def test_what_pulls_a_frame_upright_never_sways_it():
    found = sway(post(), [[-1.0, 0.0, 1.0]])
    assert found.factors[0] == math.inf == found.factors[1] and found.nodes == [None, None, 2]
    assert found.lowest == 2 and not found.moves[:2].any()


def test_a_post_whose_joints_cannot_move_never_sways():
    """A post that is built in at both ends, with what it weighs."""
    model = Model()
    model.add_node(1, (0, 0, 0))
    model.add_node(2, (0, 0, 5))
    model.add_beam(1, 1, 2, STEEL, HEB)
    model.fix(1)
    model.fix(2)
    model.add_uniform_load(1, wz=-1e5, local=False)
    found = sway(model)
    assert found.factors[0] == math.inf and found.nodes == [None] and not found.moves.any()


def test_what_pushes_a_frame_sideways_is_not_what_sways_it():
    """The factor is of the loads that the frame carries down."""
    assert sway(post(fx=3e4, my=1e4)).factors[0] == pytest.approx(sway(post()).factors[0])


@pytest.mark.parametrize("how", [
    dict(heights=(4,), base=PINNED), dict(heights=(4,), pinned=True),
    dict(heights=(6, 9), xs=(0, 6, 12)), dict(heights=(6,), xs=(0, 6, 12), base=PINNED),
    dict(heights=(6, 9, 12, 15))])
def test_it_is_the_lowest_buckling_factor_of_a_frame_that_sways_first(how):
    """Before any member buckles between its joints."""
    exact = buckling(storeys(**how, parts=4))
    assert sway(storeys(**how)).factors[0] == pytest.approx(exact, rel=1e-3)


def sways(model, parts, planar=True):
    """The factors under which the frame, drawn with each member in ``parts``, buckles in a way of
    whose energy at least half goes into moving its joints."""
    factors, shares = Fine(model, parts, planar).ways()
    return factors[shares >= 0.5]


def portal(columns, beam=IPE, high=6.0, wide=6.0, parts=1, pinned=True, held=None, along=False):
    """A planar portal frame of ``columns`` (section, base, load on it), with ``beam`` between
    their tops. The last column is ``held`` in its middle, or not. The loads come in at the tops
    of the columns, or evenly ``along`` them."""
    frame = Frame(parts=parts)
    for k, (section, base, load) in enumerate(columns):
        others = set(frame.beams)
        frame.member((k * wide, 0, 0), (k * wide, 0, high), section)
        frame.fix(frame.node(k * wide, 0, 0), base)
        if along:
            for bid in set(frame.beams) - others:
                frame.add_uniform_load(bid, wz=-load / high, local=False)
        else:
            frame.add_load(frame.node(k * wide, 0, high), fz=-load)
    if held:
        frame.fix(frame.node(wide, 0, high / 2), ("ux",))
    for k in range(1, len(columns)):
        frame.member(((k - 1) * wide, 0, high), (k * wide, 0, high), beam, pinned)
    for n in frame.nodes:
        frame.fix(n, ("uy", "rx", "rz"))
    return frame


def test_a_member_near_to_buckling_by_itself_lets_the_frame_sway_sooner():
    """A weak column that a strong one keeps from swaying, with ten times as much on it, is
    squeezed by more than would buckle it with pinned ends. In between its ends it bends more than
    what they do bends it."""
    weak, strong = (HEB160, FIXED, 1e5), (HEB260, FIXED, 1e4)
    exact = sways(portal([strong, weak], parts=8), 8)[0]
    found = sway(portal([strong, weak]), planar=True)
    assert found.factors[0] == pytest.approx(exact, rel=2e-3)
    assert found.factors[0] * 1e5 > math.pi**2 * 210e9 * HEB160.Iz / 36
    assert exact < 0.92 * sways(portal([strong, weak]), 1)[0]  # as its ends alone would bend it
    # In combinations, it goes by what each does.
    found = sway(portal([strong, weak]), [(1.0, 0.1, -1.0)], planar=True)
    assert found.factors == pytest.approx([exact, 10 * exact, math.inf], rel=2e-3)


def test_a_member_in_pieces_can_buckle_from_joint_to_joint():
    columns = [(HEB260, FIXED, 1e4), (HEB160, FIXED, 1e5)]
    whole = sway(portal(columns), planar=True)
    pieces = sway(portal(columns, parts=4), planar=True)
    assert pieces.factors[0] == pytest.approx(whole.factors[0], rel=1e-3)
    # And from a support to a joint.
    held = sway(portal(columns, parts=4, held=True), planar=True)
    exact = sways(portal(columns, parts=8, held=True), 8)[0]
    assert held.factors[0] == pytest.approx(exact, rel=2e-3)


def test_members_that_buckle_the_other_way_first_hide_no_sway():
    """Columns that are squeezed by more than would buckle them about their weak axis, while the
    frame sways about the strong one, are for the checks of members to see. So is a post between
    pins that leans on the others."""
    slim = Section(A=53.8e-4, Iy=8356e-8, Iz=204e-8, J=20e-8)  # IPE 300

    def frame(parts=1):
        frame = Frame(parts=parts)
        for x in (0, 6, 12):
            others = set(frame.beams)
            frame.member((x, 0, 0), (x, 0, 6), slim, pinned=x == 12)
            for bid in set(frame.beams) - others:
                frame.beams[bid].roll += math.pi / 2
            frame.fix(frame.node(x, 0, 0), FIXED)
            frame.fix(frame.node(x, 0, 6), ("uy", "rx"))
            frame.add_load(frame.node(x, 0, 6), fz=-1e5)
        for x in (0, 6):
            frame.member((x, 0, 6), (x + 6, 0, 6), IPE)
        return frame
    found = sway(frame())
    exact = sways(frame(6), 6, planar=False)[0]
    assert found.factors[0] == pytest.approx(exact, rel=2e-3)
    assert found.factors[0] * 1e5 > 5 * math.pi**2 * 210e9 * slim.Iz / 36
    assert np.abs(found.moves[0]) == pytest.approx([1, 0, 0], abs=1e-3)


@pytest.mark.parametrize("where", ["top", "half-way", "along"])
def test_what_comes_in_along_a_column_that_only_leans_bends_it(where):
    """A column on a pin, under a beam on pins, stays straight as it leans on a strong one. What
    comes in along it pushes it to the side then, and more so the nearer it is to buckling."""
    def frame(parts=1):
        frame = Frame(parts=parts)
        joints = (0, 3, 6) if where == "half-way" else (0, 6)
        for low, high in pairwise(joints):
            frame.member((0, 0, low), (0, 0, high), HEB160)
        for bid in list(frame.beams):
            if where == "along":
                frame.add_uniform_load(bid, wz=-1e5 / 6, local=False)
        if where != "along":
            frame.add_load(frame.node(0, 0, 6 if where == "top" else 3), fz=-1e5)
        frame.member((6, 0, 0), (6, 0, 6), HEB260)
        frame.member((0, 0, 6), (6, 0, 6), IPE, pinned=True)
        frame.fix(frame.node(0, 0, 0), PINNED)
        frame.fix(frame.node(6, 0, 0), FIXED)
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        return frame
    found = sway(frame(), planar=True)
    assert found.factors[0] * 1e5 > math.pi**2 * 210e9 * HEB160.Iz / 36  # times what acts on it
    # A column with its load on top buckles sooner, but by itself: its own checks see that. With
    # the load further down, it and the frame give way together.
    exact = sways(frame(12), 12)[0] if where == "top" else buckling(frame(12), planar=True)
    assert found.factors[0] == pytest.approx(exact, rel=5e-3)


@pytest.mark.parametrize("load, first", [(1e5, "frame"), (1.2e5, "post")])
def test_a_member_near_to_buckling_can_make_another_sway_the_first(load, first):
    """A post beside a frame would sway before the frame does, if no member of that bent out
    between its ends."""
    def frame(parts=1):
        frame = portal([(HEB260, FIXED, 1e4), (HEB160, FIXED, 1e5)], parts=parts)
        frame.member((20, 0, 0), (20, 0, 6), HEB260)
        frame.fix(frame.node(20, 0, 0), FIXED)
        frame.add_load(frame.node(20, 0, 6), fz=-load)
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        return frame
    model = frame()
    found = sway(model, planar=True)
    assert found.factors[0] == pytest.approx(sways(frame(8), 8)[0], rel=2e-3)
    assert (model.nodes[found.nodes[0]][0] == 20) == (first == "post")
    by_itself = math.pi**2 / 4 * 210e9 * HEB260.Iz / 36 / load
    assert by_itself < 0.99 * sways(frame(), 1)[1]  # as the ends of the members alone bend them


def test_a_roof_that_goes_on_past_its_columns_sways_with_them():
    """Its far end goes by much more than the tops of its columns do."""
    def canopy(parts=1):
        frame = Frame(parts=parts)
        for x in (0, 3):
            frame.member((x, 0, 0), (x, 0, 5), HEB160)
            frame.fix(frame.node(x, 0, 0), FIXED)
        for start, end in ((0, 3), (3, 7)):
            frame.member((start, 0, 5), (end, 0, 5), IPE300)
        for beam in list(frame.beams)[2 * parts:]:
            frame.add_uniform_load(beam, wz=-25e3, local=False)
        return frame
    found = sway(canopy())
    assert found.factors[0] == pytest.approx(buckling(canopy(6)), rel=2e-3)
    assert abs(found.moves[0][1]) > 0.99  # out of its plane


def test_a_short_column_sways_with_the_long_beam_that_it_holds():
    """The far end of the beam goes down with a column that only leans, so that the short one turns
    a lot at its top, and goes sideways little."""
    beam = Section(A=43e-4, Iy=1410e-8, Iz=1410e-8, J=2200e-8)

    def frame(parts=1):
        frame = Frame(parts=parts)
        frame.member((0, 0, 0), (0, 0, 1), HEB160)
        frame.member((0, 0, 1), (21, 0, 1), beam, pinned="end")
        frame.member((21, 0, -5), (21, 0, 1), HEB260)
        frame.fix(frame.node(0, 0, 0), FIXED)
        frame.fix(frame.node(21, 0, -5), PINNED)
        frame.add_load(frame.node(21, 0, 1), fz=-14e5)
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        return frame
    found = sway(frame(), planar=True).factors[0]
    assert found == pytest.approx(Fine(frame(8), 8, planar=True).sway(), rel=2e-3)


@pytest.mark.parametrize("upto", [0.0, 1.0, 2.5, 100.0])
def test_combinations_that_are_not_the_lowest_need_not_be_known(upto):
    """No more than that they have a factor of more than so many, or than the lowest."""
    model = portal([(HEB260, FIXED, 1e4), (HEB160, FIXED, 1e5), (HEB160, PINNED, 3e5)])
    loads = [[1.0, 0.4, -1.0, 6.0, 0.1, 3.0, 0.0, 5.9, 2.0]]
    whole, some = (sway(model, loads, planar=True, **how) for how in ({}, dict(upto=upto)))
    assert whole.lowest == some.lowest == 3 and None not in np.array(whole.nodes)[[0, 1, 3, 4, 5]]
    lowest = whole.factors[3]
    for k, node in enumerate(some.nodes):
        if node is None:
            assert min(upto, whole.factors[k]) <= whole.factors[k]
            assert lowest * 0.99 < some.factors[k] <= whole.factors[k] * 1.001
        else:
            assert node == whole.nodes[k]
            assert some.factors[k] == pytest.approx(whole.factors[k], rel=2e-3)
    known = whole.factors < max(upto, lowest * 1.0001)
    assert [node is not None for node, its in zip(some.nodes, known, strict=True) if its].count(
        False) == 0


def test_a_nearly_flat_roof_gives_way_downwards():
    """Its rafters push on its ridge, however little of what they carry comes down along them."""
    def roof(parts=1, rise=0.6, thrust=6e5):
        frame = Frame(parts=parts)
        for x in (0, 18):
            frame.member((x, 0, 0), (x, 0, 3), HEB260)
            frame.fix(frame.node(x, 0, 0), FIXED)
            frame.member((x, 0, 3), (9, 0, 3 + rise), IPE)
        frame.add_load(frame.node(9, 0, 3 + rise), fz=-thrust * 2 * rise / 9)
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        return frame
    found = sway(roof(), planar=True)
    assert np.abs(found.moves[0]) == pytest.approx([0, 0, 1], abs=0.01) and found.nodes == [3]
    assert found.factors[0] == pytest.approx(sways(roof(8), 8)[0], rel=2e-3)


@pytest.mark.parametrize("along", [False, True])
def test_random_frames_sway_as_a_plain_reckoning_has_it(along):
    """Portal frames, with members that would buckle by themselves long before the frame sways."""
    chance, by_held = random.Random(3), 0
    for _ in range(40):
        columns = [(chance.choice([HEA100, HEB160, HEB260, HEB]), chance.choice([PINNED, FIXED]),
                    chance.uniform(2e4, 2e5) * chance.choice([1, 1, 0.1]))
                   for _ in range(chance.choice([2, 2, 3]))]
        how = dict(beam=chance.choice([HEA100, HEB160, IPE]), high=chance.uniform(3, 8),
                   wide=chance.uniform(4, 12), pinned=False, along=along)
        if any(base is FIXED for _, base, _ in columns):
            how["pinned"] = chance.random() < 0.5  # so that some columns only lean on others
        fine = Fine(portal(columns, parts=8, **how), 8, planar=True)
        found, exact = sway(portal(columns, **how), planar=True).factors[0], fine.sway()
        assert found == pytest.approx(exact, rel=2e-3)
        by_held += exact < next(iter(sways(portal(columns, parts=8, **how), 8)), math.inf)
    assert 4 < by_held < 20  # the others sway in a way in which they buckle


@pytest.mark.parametrize("along, stiff, times", [
    (False, 0.1, 5), (False, 0.25, 22), (False, 0.35, 23), (True, 0.15, 14), (True, 0.3, 45),
    (True, 0.6, 100), (True, 4, 250)])
def test_a_member_may_be_squeezed_by_far_more_than_would_buckle_it_by_itself(along, stiff, times):
    """A slender column, built in at its ends, between two that the frame sways with. It can carry
    four times what would buckle it on pins, and the frame ten times its loads, or more."""
    strong = Section(A=HEB.A, Iy=stiff * HEB.Iy, Iz=stiff * HEB.Iz, J=HEB.J)
    columns = [(strong, FIXED, 1e3), (HEA100, FIXED, 2e5), (strong, FIXED, 1e3)]
    found = sway(portal(columns, beam=HEB, pinned=False, along=along), planar=True).factors[0]
    fine = Fine(portal(columns, beam=HEB, pinned=False, along=along, parts=24), 24, planar=True)
    assert found == pytest.approx(fine.sway(), rel=2e-3)
    assert found * 2e5 > times * math.pi**2 * 210e9 * HEA100.Iz / 36


@pytest.mark.parametrize("roll", [0.0, 25.0, 90.0])
def test_a_member_of_a_plane_frame_bends_out_in_its_plane(roll):
    """Whichever way it is turned about its own line."""
    def frame(parts=1):
        frame = portal([(HEB260, FIXED, 1e4), (IPE, FIXED, 6e5)], parts=parts)
        for beam in frame.beams.values():
            beam.roll += math.radians(roll)
        return frame
    exact = sways(frame(8), 8)[0]
    assert sway(frame(), planar=True).factors[0] == pytest.approx(exact, rel=2e-3)


def test_a_member_that_is_pulled_hard_stays_straighter_than_its_ends_bend_it():
    """The outer column of a frame with hinges in its beams and in the other outer column is held
    down, and its slender beam is pulled."""
    def frame(parts=1):
        frame = Frame(parts=parts)
        frame.member((0, 0, 0), (0, 0, 3.4), HEB)
        frame.member((9.5, 0, 0), (9.5, 0, 3.4), HEB260)
        frame.member((14.7, 0, 0), (14.7, 0, 1.0), HEB260, pinned="end")
        frame.member((14.7, 0, 1.0), (14.7, 0, 3.4), HEB260)
        frame.member((0, 0, 3.4), (7.1, 0, 3.4), HEA100, pinned="end")
        frame.member((7.1, 0, 3.4), (9.5, 0, 3.4), HEA100)
        frame.member((9.5, 0, 3.4), (12.6, 0, 3.4), HEB260, pinned="end")
        frame.member((12.6, 0, 3.4), (14.7, 0, 3.4), HEB260, pinned="end")
        for x in (0, 9.5, 14.7):
            frame.fix(frame.node(x, 0, 0), FIXED)
        frame.add_load(frame.node(14.7, 0, 3.4), fz=-1.1e5)
        frame.add_load(frame.node(12.6, 0, 3.4), fz=-1.4e5)
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        return frame
    model = frame()
    found, exact = sway(model, planar=True), buckling(frame(8), planar=True)
    assert found.factors[0] == pytest.approx(exact, rel=2e-3)
    assert found.factors[0] < 0.9 * buckling(model, planar=True)
    assert model.nodes[found.nodes[0]][0] == 12.6 and abs(found.moves[0][2]) > 0.7


def rod(across):
    """The section of a round bar."""
    I = math.pi * across**4 / 64
    return Section(A=math.pi * across**2 / 4, Iy=I, Iz=I, J=2 * I)


@pytest.mark.parametrize("bays, across, times", [(3, 0.02, 90), (4, 0.012, 570), (2, 0.03, 20)])
def test_a_frame_sways_as_soon_with_its_weights_on_thin_rods(bays, across, times):
    """As with them on its beams, for they go sideways along with those. The rods are pulled by up
    to so many ``times`` what would buckle them, which holds back everything but that sway."""
    def hall(hung=True, parts=1):
        frame = Frame(parts=parts)
        for y in (0, 5):
            for x in range(bays + 1):
                frame.member((6 * x, y, 0), (6 * x, y, 5), HEB160)
                frame.fix(frame.node(6 * x, y, 0), PINNED)
            for x in range(bays):
                middle = 6 * x + 3, y, 5
                frame.member((6 * x, y, 5), middle, IPE)
                frame.member(middle, (6 * x + 6, y, 5), IPE)
                if hung:
                    frame.member((*middle[:2], 2), middle, rod(across))
                frame.add_load(frame.node(*middle[:2], 2 if hung else 5),
                               fz=-8e4 * (1 + 0.37 * x + 0.042 * y))
        for x in range(bays + 1):
            frame.member((6 * x, 0, 5), (6 * x, 5, 5), IPE)
        return frame
    found = sway(hall()).factors[0]
    assert found == pytest.approx(sway(hall(hung=False)).factors[0], rel=1e-4)
    assert found == pytest.approx(buckling(hall(parts=4)), rel=1e-3)
    assert found * 8e4 > times * math.pi**2 * 210e9 * rod(across).Iz / 9


def test_a_tie_holds_a_jib_up_but_not_sideways():
    """Its pull always goes through the foot of the jib as seen from above. So sideways, the jib
    buckles as between two pins, though it is built in there."""
    def jib(across, pinned=True, parts=1, stays=1):
        frame = Frame(parts=parts)
        frame.fix(frame.node(0, 0, 0), ("ux", "uy", "uz", "rx", "rz"))
        frame.fix(frame.node(0, 0, 4), FIXED)
        for k in range(stays):
            tip = 6 * (k + 1) / stays, 0, 0
            frame.member((6 * k / stays, 0, 0), tip, IPE)
            frame.member(tip, (0, 0, 4), rod(across), pinned)
            frame.add_load(frame.node(*tip), fz=-5e4 / stays)
        return frame
    exact = math.pi**2 * 210e9 * IPE.Iz / 6**2 / (5e4 * 6 / 4)
    for across in (0.01, 0.03):
        found = sway(jib(across))
        assert found.factors[0] == pytest.approx(exact, rel=5e-4)
        assert np.abs(found.moves[0]) == pytest.approx([0, 1, 0], abs=1e-3)
    # A thin rod that is built in holds it a little, all of it close to its ends.
    found = sway(jib(0.02, pinned=False, stays=3)).factors[0]
    assert found == pytest.approx(buckling(jib(0.02, pinned=False, stays=3, parts=24)), rel=3e-3)


def test_a_platform_that_hangs_from_a_mast_sways_by_what_its_stays_leave_over():
    """What pulls its arms back sideways is nearly all of what pushes them on, so the little that
    is left shows late. The stays bend close to their ends alone, so there they are in short
    pieces for the buckling analysis."""
    near = (0, 0.002, 0.006, 0.02, 0.06, 0.2, 0.5)

    def platform(fine=False):
        frame = Frame(parts=8 if fine else 1)
        top = np.array([0, 0, 6])
        frame.member((0, 0, 0), (0, 0, 3), HEB260)
        frame.member((0, 0, 3), top, HEB260)
        frame.fix(frame.node(0, 0, 0), FIXED)
        frame.add_load(frame.node(*top), fz=-1e5)
        for side, loads in ((-1, (8e4, 12e4, 4e4)), (1, (8e4, 8e4, 8e4))):
            for k, load in enumerate(loads):
                low = np.array([side * 3 * (k + 1), 0, 3])
                frame.member((side * 3 * k, 0, 3), low, HEB160)
                places = [*near, *(1 - s for s in near[-2::-1])] if fine else (0, 1)
                frame.parts, parts = 1, frame.parts
                for one, other in pairwise(places):
                    frame.member(low + (top - low) * one, low + (top - low) * other, rod(0.012))
                frame.parts = parts
                frame.add_load(frame.node(*low), fz=-load)
        return frame
    found = sway(platform())
    assert found.factors[0] == pytest.approx(buckling(platform(fine=True)), rel=2e-3)
    assert np.abs(found.moves[0]) == pytest.approx([0, 1, 0], abs=1e-3)


@pytest.mark.parametrize("posts", [6, 24, 60])
def test_posts_that_are_pulled_up_hide_no_frame_that_sways(posts):
    """Beside them, on pins. They all hold their own tops back by more than the loads push it."""
    def yard(parts=1):
        chance, frame = random.Random(1), Frame(parts=parts)
        for k in range(posts):
            foot = 6 * (k % 6), 6 * (k // 6)
            high = chance.uniform(3, 6)
            frame.member((*foot, 0), (*foot, high), chance.choice([HEA100, HEB160, HEB260]))
            frame.fix(frame.node(*foot, 0), FIXED)
            frame.add_load(frame.node(*foot, high), fz=3e5 * chance.uniform(0.5, 2))
        for x in (60, 66):
            for y in (0, 6):
                frame.member((x, y, 0), (x, y, 5), HEB160)
                frame.fix(frame.node(x, y, 0), PINNED)
                frame.add_load(frame.node(x, y, 5), fz=-3e5)
            frame.member((x, 0, 5), (x, 6, 5), IPE)
        for y in (0, 6):
            frame.member((60, y, 5), (66, y, 5), IPE)
        return frame
    model = yard()
    found = sway(model)
    assert found.factors[0] == pytest.approx(buckling(yard(4)), rel=1e-3)
    assert model.nodes[found.nodes[0]][0] >= 60


def test_a_post_that_is_held_up_along_its_length_can_go_over_all_the_same():
    """What lifts it along its length pulls its lower part, by twice what its top carries."""
    def lifted(parts=1):
        frame = Frame(parts=parts)
        frame.member((0, 0, 0), (0, 0, 6.31), HEA140)
        frame.fix(1, FIXED)
        frame.add_load(frame.node(0, 0, 6.31), fz=-163e3)
        for beam in frame.beams:
            frame.add_uniform_load(beam, wz=77.5e3, local=False)
        return frame
    assert sway(lifted()).factors[0] == pytest.approx(buckling(lifted(96)), rel=2e-3)


def test_columns_that_only_twist_are_no_sway():
    """Thin open ones turn about their own lines long before the frame sways, where pins let them.
    Nothing goes to the side then, so how far a joint does, of how far anything does, is no more
    than rounding."""
    thin = Section(A=80e-4, Iy=8000e-8, Iz=8000e-8, J=1e-8)

    def frame(parts=1):
        frame = Frame(parts=parts)
        for x in (0, 6, 12):
            for z in (0, 4):
                frame.member((x, 0, z), (x, 0, z + 4), thin)
                frame.add_load(frame.node(x, 0, z + 4), fz=-1e5 * (1 + x / 60))
            frame.fix(frame.node(x, 0, 0), FIXED)
        for x, z, pinned in ((0, 4, True), (6, 4, False), (0, 8, False), (6, 8, True)):
            frame.member((x, 0, z), (x + 6, 0, z), IPE, pinned=pinned)
        return frame
    twists = 81e9 * thin.J * thin.A / (thin.Iy + thin.Iz) / 1.2e5  # the last, in its upper storey
    found = sway(frame()).factors[0]
    exact = sways(frame(4), 4, planar=False)[0]
    assert found == pytest.approx(exact, rel=1e-3) and found > 5 * twists
    assert sway(frame(3)).factors[0] == pytest.approx(found, rel=1e-3)


def test_where_no_way_is_a_sway_that_of_the_joints_alone_stands():
    """The weak columns of this frame buckle by themselves, and it goes sideways a little with
    each, long before it sways: so it sways as it does if they are held."""
    def frame(parts=1):
        return portal([(HEB260, FIXED, 2.3e4), (HEA100, FIXED, 4.4e4), (HEB160, PINNED, 8.8e4)],
                      high=6.1, wide=9.2, parts=parts, pinned=False, along=True)
    found, fine = sway(frame(), planar=True), Fine(frame(8), 8, planar=True)
    assert found.factors[0] == pytest.approx(fine.bears(), rel=2e-3)
    factors, shares = fine.ways()
    assert 2 * factors[0] < found.factors[0] and (shares[factors < found.factors[0]] < 0.5).all()
    assert np.abs(found.moves[0]) == pytest.approx([1, 0, 0], abs=1e-3)


def test_loads_that_press_a_frame_onto_its_supports_sideways_are_noticed():
    """As they do if it lies down, as one does that is drawn with Y up."""
    def frame(place, load, *more):
        found = Frame()
        for x in (0, 6):
            found.member(place(x, 0), place(x, 5), HEB)
            found.fix(found.node(*place(x, 0)), FIXED)
            found.add_load(found.node(*place(x, 5)), **load)
        found.member(place(0, 5), place(6, 5), IPE)
        for x, squeeze in more:  # posts that stand by themselves
            found.member((x, 0, 0), (x, 0, 5), HEB)
            found.fix(found.node(x, 0, 0), FIXED)
            found.add_load(found.node(x, 0, 5), fz=-squeeze)
        return found
    up, lies = (lambda x, h: (x, 0, h)), (lambda x, h: (x, h, 0))
    down = dict(fz=-1e5)
    assert sway(frame(up, down)).onto is None
    assert sway(frame(up, dict(fz=-1e4, fx=1e5))).onto is None  # nor if mostly the wind acts
    for held, axis in (((), 0), (("uz",), 0), (("ux",), 2)):  # so simple a one sways as it would
        lying = frame(lies, dict(fy=-1e5))
        for n in lying.nodes:
            lying.fix(n, held)
        found = sway(lying)
        assert found.onto == pytest.approx([0, -1, 0]) and abs(found.moves[0][axis]) > 0.99
        assert found.factors[0] == pytest.approx(buckling(lying), rel=0.01)
    # With something on it that comes down, and beside a post that carries more.
    found = sway(frame(lies, dict(fy=-1e5, fz=-3e4, fx=1e4), (20, 3e5)))
    assert found.onto == pytest.approx(np.array([1, -10, 0]) / math.sqrt(101))
    assert found.factors[0] == pytest.approx(sway(post(3e5)).factors[0], rel=1e-5)
    # A frame that stands may have to carry more wind than weight.
    tower = storeys((3, 6, 9), xs=(0, 4), ys=(0,), load=6e3)
    for z in (3, 6, 9):
        tower.add_load(tower.node(0, 0, z), fx=15e3)
    assert sway(tower).onto is None
    # Nor is a frame that hangs, or a strut that lies by itself.
    assert sway(frame(lies, dict(fy=1e5))).onto is None
    strut = Frame()
    strut.member((0, 0, 0), (5, 0, 0), HEB)
    strut.fix(1)
    strut.add_load(2, fx=-1e5)
    assert sway(strut).onto is None


@pytest.mark.parametrize("heights", [(4, 8, 12), (4, 10, 13), (3, 6, 12)])
def test_one_storey_can_give_way_before_the_others(heights):
    """It moves by more of the whole than when what the frame carries only starts to lean it."""
    exact = sways(storeys(heights, parts=4), 4, planar=False)[0]  # some twist sooner
    assert sway(storeys(heights)).factors[0] == pytest.approx(exact, rel=1e-3)


@pytest.mark.parametrize("deep", [0, 5])
def test_a_frame_that_is_drawn_lying_down_sways_as_it_would_standing(deep):
    """Whether its columns, which are level then, hold beams that rise or not."""
    tube = Section(A=60e-4, Iy=3500e-8, Iz=3500e-8, J=7000e-8)

    def portal(lies):
        def at(x, y, z):
            return (x, z, -y) if lies else (x, y, z)
        frame = Frame()
        for y in {0, deep}:
            for x in (0, 6):
                for low, high in ((0, 4), (4, 8)):
                    frame.member(at(x, y, low), at(x, y, high), tube)
                    frame.add_load(frame.node(*at(x, y, high)), **{"fy" if lies else "fz": -2e5})
                frame.fix(frame.node(*at(x, y, 0)), FIXED)
            for z in (4, 8):
                frame.member(at(0, y, z), at(6, y, z), tube)
        for x in (0, 6) if deep else ():
            for z in (4, 8):
                frame.member(at(x, 0, z), at(x, deep, z), tube)
        return sway(frame, floors=100)
    stands, lies = portal(lies=False), portal(lies=True)
    assert stands.floor is None and stands.onto is None and lies.onto is not None
    first = min(lies.factors[0], lies.floor.factor if lies.floor else np.inf)
    assert first == pytest.approx(stands.factors[0], rel=1e-3)


def test_an_arch_sways_with_no_member_upright():
    """One half of it goes up and the other down, and all of it sideways."""
    def arch(parts=1, pieces=8):
        frame = Frame(parts=parts)
        points = [(3.0 * k, 0.0, 20 * k / pieces * (1 - k / pieces)) for k in range(pieces + 1)]
        for one, other in pairwise(points):
            frame.member(one, other, HEB)
        for x, y, z in points[1:-1]:
            frame.add_load(frame.node(x, y, z), fz=-1e5)
        for end in (points[0], points[-1]):
            frame.fix(frame.node(*end), PINNED)
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        return frame
    model = arch()
    found = sway(model, planar=True)
    assert found.factors[0] == pytest.approx(buckling(arch(4), planar=True), rel=1e-3)
    x, _, z = model.nodes[found.nodes[0]]
    assert x in (6.0, 18.0) and abs(found.moves[0][0]) > 0.5 and abs(found.moves[0][2]) > 0.5


def test_a_part_of_a_frame_can_sway_by_itself():
    """The top chords of a bridge between two trusses that nothing but their posts holds. They go
    apart, or towards each other, which is no lean of the whole bridge. Slender webs hold them by
    much less than as they were drawn, or buckle by themselves first and only take them along."""
    panels, high, wide = 6, 1.5, 4.0
    chord = Section(A=60e-4, Iy=3000e-8, Iz=3000e-8, J=4500e-8)

    def bridge(webs, parts=1):
        web = Section(A=20e-4, Iy=webs, Iz=webs, J=1.5 * webs)
        frame = Frame(parts=parts)
        for y in (0.0, wide):
            for k in range(panels):
                x, end, up = 3.0 * k, 3.0 * k + 3, k < panels / 2
                frame.member((x, y, 0), (end, y, 0), chord)
                frame.member((x, y, 0 if up else high), (end, y, high if up else 0), web)
                if 0 < k < panels - 1:
                    frame.member((x, y, high), (end, y, high), chord)
                if k:
                    frame.member((x, y, 0), (x, y, high), web)
                    frame.add_load(frame.node(x, y, 0), fz=-5e4)
            frame.fix(frame.node(0, y, 0), ("ux", "uy", "uz"))
            frame.fix(frame.node(3 * panels, y, 0), ("uy", "uz"))
        for k in range(panels + 1):
            frame.member((3.0 * k, 0, 0), (3.0 * k, wide, 0), IPE)
        return frame
    model = bridge(500e-8)
    found, exact = sway(model), buckling(bridge(500e-8, 6))
    assert found.factors[0] == pytest.approx(exact, rel=1e-3) and exact < 0.92 * buckling(model)
    assert model.nodes[found.nodes[0]][2] == high and abs(found.moves[0][1]) > 0.99
    slender = sway(bridge(200e-8))
    assert 1.4 * buckling(bridge(200e-8, 6)) < slender.factors[0] < 0.8 * exact
    assert model.nodes[slender.nodes[0]][2] == high and abs(slender.moves[0][1]) > 0.99


def test_which_nodes_the_loads_can_push():
    """All that are joints, any way; but sideways none where no member rises, if any does in that
    part of the frame."""
    def pushed(frame, *at):
        its = squeezed.Frame(Drawn(frame, solve_cases([frame])))
        on, floors = (joints.pushed.reshape(-1, 6)
                      for joints in (its.joints, its.floors or its.joints))
        assert not on[:, 3:].any()  # they aren't turned
        # All of the joints that are pushed any way are pushed every way as floors can go.
        assert (floors[:, :3] == on[:, 2:3]).all() and not floors[:, 3:].any()
        places = list(frame.nodes)
        return ["".join(np.array(list("xyz"))[on[places.index(frame.node(*one)), :3]])
                for one in at]
    frame = Frame()
    for x in (0, 6):
        frame.member((x, 0, 0), (x, 0, 2), HEB)
        frame.member((x, 0, 2), (x, 0, 5), HEB)
        frame.fix(frame.node(x, 0, 0), FIXED)
    for start, end in pairwise((0, 1.5, 3, 6, 8)):
        frame.member((start, 0, 5), (end, 0, 5), IPE)
    for end in (-2, 2):
        frame.member((3, 0, 5), (3, end, 5), IPE)
    frame.member((8, 0, 5), (10, 1, 5), IPE)
    frame.add_node(99, (20, 0, 0))  # with no member there
    frame.fix(99, FIXED)
    frame.add_load(frame.node(8, 0, 5), fz=-1e3)
    for start, end in pairwise((0, 4, 8)):  # of a frame that lies beside this one
        frame.member((20, start, 9), (20, end, 9), HEB)
    frame.member((20, 4, 9), (23, 4, 9), IPE)
    frame.fix(frame.node(20, 0, 9), FIXED)
    assert pushed(frame, (6, 0, 5), (3, 0, 5), (3, 2, 5), (8, 0, 5), (10, 1, 5)) == [
        "xyz", "z", "z", "z", "z"]  # a column, a crossing, two ends and a corner
    assert pushed(frame, (0, 0, 0), (0, 0, 2), (1.5, 0, 5)) == ["", "", ""]  # only pieces meet
    assert pushed(frame, (20, 4, 9), (20, 8, 9), (23, 4, 9)) == ["xyz", "xyz", "xyz"]
    hinged = Frame()
    hinged.member((0, 0, 5), (3, 0, 5), IPE, pinned="end")
    hinged.member((3, 0, 5), (6, 0, 5), IPE)
    for x in (0, 6):
        hinged.fix(hinged.node(x, 0, 5), FIXED)
    hinged.add_load(hinged.node(3, 0, 5), fz=-1e3)
    assert pushed(hinged, (3, 0, 5)) == ["xyz"]


def hall(span, spacing, high, squeeze=0.0, rise=0.0, sag=0.0, rods=False, parts=1, past=""):
    """Two frames with girders of four pieces, on which the roof presses, and beams pinned across
    them. The long walls are braced, and the roof too if it has ``rods``. The girders rise by so
    much to their middle, and the loads in the corners squeeze them. If ``past`` has an x the
    girders go on past the columns, with a beam from end to end; if it has a y, the beams go on past
    the frames."""
    frame = Frame(parts=parts)
    xs = np.linspace(0, span, 5)
    zs = high + rise * (1 - np.abs(2 * xs / span - 1))
    for y in (0, spacing):
        for x in (0, span):
            frame.member((x, y, 0), (x, y, high), HEB260)
            frame.fix(frame.node(x, y, 0), FIXED)
            frame.add_load(frame.node(x, y, high), fx=squeeze * (1 if x == 0 else -1), fz=-1e5)
        for (x, z), (to, top) in pairwise(zip(xs, zs, strict=True)):
            frame.member((x, y, z), (to, y, top), IPE300)
        for x, z in zip(xs[1:-1], zs[1:-1], strict=True):
            frame.add_load(frame.node(x, y, z), fz=-sag)
    for x, z in zip(xs, zs, strict=True):
        frame.member((x, 0, z), (x, spacing, z), HEA100, pinned=True)
    for x in (0, span):
        for start, end in ((0, spacing), (spacing, 0)):
            frame.member((x, start, 0), (x, end, high), HEA100, pinned=True)
    if rods:
        for (x, z), (to, top) in pairwise(zip(xs, zs, strict=True)):
            frame.member((x, 0, z), (to, spacing, top), HEA100, pinned=True)
    if "x" in past:
        for x, out in ((0, -1), (span, span + 1)):
            for y in (0, spacing):
                frame.member((x, y, high), (out, y, high), IPE300)
            frame.member((out, 0, high), (out, spacing, high), HEA100, pinned=True)
    if "y" in past:
        for x, z in zip(xs, zs, strict=True):
            for y, out in ((0, -1), (spacing, spacing + 1)):
                frame.member((x, y, z), (x, out, z), HEA100)
    return frame


@pytest.mark.parametrize("how, before", [
    (dict(span=16, spacing=5, high=4, squeeze=6e4), 0.1),
    (dict(span=12, spacing=3, high=3.5, squeeze=2e4, sag=3e4), 0.3),
    (dict(span=18, spacing=4, high=5, squeeze=1.5e5), 0.05)])
def test_a_girder_that_goes_sideways_with_the_beams_on_it_is_no_sway(how, before):
    """A floor, a roof or bracing holds most such girders. Where none does, they go over together
    long before the frame sways, which is told of apart."""
    found = sway(hall(**how), floors=100)
    assert found.factors[0] == pytest.approx(sway(hall(**how, rods=True)).factors[0], rel=0.25)
    # With an even number of parts the braces that cross would have a node in common.
    assert found.floor.factor == pytest.approx(buckling(hall(**how, parts=5)), rel=1e-4)
    assert found.floor.factor < before * found.factors[0]
    at = dict(hall(**how).nodes)[found.floor.node]
    assert at[0] == how["span"] / 2 and at[2] == how["high"]
    assert abs(found.floor.moves[1]) > 0.99 and found.floor.k == 0


@pytest.mark.parametrize("past", ["x", "y", "xy"])
def test_a_roof_that_goes_on_past_its_columns_is_no_more_of_a_sway_if_it_is_level(past):
    """Nothing holds its ends and its corners but the level beams that it is made of."""
    how = dict(span=16, spacing=5, high=4, squeeze=6e4)
    found = sway(hall(**how, past=past), floors=10)
    assert found.floor.factor == pytest.approx(buckling(hall(**how, past=past, parts=5)), rel=1e-4)
    assert found.factors[0] > 15 * found.floor.factor
    assert sway(hall(**how, past=past, rods=True), floors=10).floor is None


def test_girders_that_rise_or_are_braced_are_no_floor():
    """One that rises by more than 1 in 1000 sways the frame as it goes sideways."""
    how = dict(span=16, spacing=5, high=4, squeeze=6e4)
    level, flat, steep = (sway(hall(**how, rise=rise), floors=10) for rise in (0, 3e-3, 2e-2))
    assert flat.floor.factor == pytest.approx(level.floor.factor, rel=1e-2)
    assert steep.floor is None and steep.factors[0] == pytest.approx(level.floor.factor, rel=1e-2)
    assert sway(hall(**how, rods=True), floors=10).floor is None


def test_floors_are_looked_for_until_the_frame_sways_and_no_further_than_asked():
    frame = hall(span=16, spacing=5, high=4, squeeze=6e4)
    found = sway(frame, floors=10).floor.factor
    assert sway(frame).floor is None  # nobody asked
    assert sway(frame, floors=0.99 * found).floor is None
    assert sway(frame, floors=1.01 * found).floor.factor == pytest.approx(found, rel=1e-6)
    for corner in (1, 5):  # loads that sway the frame sooner
        frame.add_load(frame.node(0, corner - 1 if corner == 1 else 5, 4), fz=-1e8)
    first = sway(frame, floors=10)
    assert first.factors[0] < found and first.floor is None


def test_the_floor_that_goes_first_in_any_combination_is_found():
    """As it is by each of them alone, and no matter in which order they come."""
    cases = [hall(span=16, spacing=5, high=4, **how) for how in (
        dict(squeeze=1e4), dict(squeeze=5e4), dict(sag=2e4), dict(squeeze=-4e4))]
    drawn = Drawn(cases[0], solve_cases(cases))
    factors = np.array([[1, 1, 1, 1, 0, 1.0], [0, 1, 0, 1, 1, 0.5], [0, 0, 1, 1, 0, 0.5],
                        [0, 0, 0, 0, 0, 1.0]])
    alone = [solve_sway(drawn, factors[:, [k]], floors=5).floor for k in range(6)]
    alone = [np.inf if its is None else its.factor for its in alone]
    assert np.sort(alone)[1] > 1.02 * min(alone) and np.isinf(alone).any()
    for order in (range(6), (3, 5, 1, 0, 4, 2), (2, 0)):
        found = solve_sway(drawn, factors[:, list(order)], floors=5).floor
        assert found.factor == pytest.approx(min(alone[k] for k in order), rel=1e-5)
        assert order[found.k] == min(order, key=lambda k: alone[k])


def girder(squeeze, down=0.0, parts=1):
    """A girder on three columns that goes on past the last of them. Loads squeeze the second of its
    pieces, of which one end has no column and can go sideways, and others press ``down``, by an
    eighth more on the second column."""
    frame = Frame(parts=parts)
    for start, end in pairwise((0, 1.5, 4, 10, 14.5)):
        frame.member((start, 0, 4), (end, 0, 4), IPE300)
    for x, section in ((0, TURNED), (1.5, HEA200), (10, HEA200)):
        frame.member((x, 0, 0), (x, 0, 4), section)
        frame.fix(frame.node(x, 0, 0), FIXED)
    for x, along, weight in ((1.5, squeeze, 1.125 * down), (4, -squeeze, down), (10, 0, down)):
        frame.add_load(frame.node(x, 0, 4), fx=along, fz=-weight)
    return frame


TURNED = replace(HEA200, Iy=HEA200.Iz, Iz=HEA200.Iy)


@pytest.mark.parametrize("squeeze", [1.8e5, 2.2e5])
def test_a_floor_that_is_nearly_half_a_members_own_is_found(squeeze):
    """Little more than half of its energy is in the joints. It can't be counted under any of the
    levels below the limit: with the joints held, the member buckles soon after by itself."""
    how = dict(squeeze=squeeze, down=4e4)
    found = sway(girder(**how), floors=10)
    assert found.factors[0] > 11
    assert found.floor.factor == pytest.approx(buckling(girder(**how, parts=5)), rel=1e-4)
    # The end of the girder, past its last column, swings out the furthest.
    assert tuple(girder(**how).nodes[found.floor.node]) == (14.5, 0, 4)
    assert abs(found.floor.moves[1]) > 0.99


def test_a_combination_that_looks_harmless_can_be_the_first_to_sway_the_frame():
    """What squeezes the girder alone leans on nothing, so that it is looked at after the rest."""
    cases = [girder(1.5e5), girder(0, down=4e4)]
    drawn = Drawn(cases[0], solve_cases(cases))
    found = solve_sway(drawn, np.array([[1.0, 0, 1], [0, 1, 1]]), upto=1, floors=10)
    assert found.lowest == 0
    assert found.factors[0] == pytest.approx(buckling(girder(1.5e5, parts=5)), rel=1e-4)
    assert found.factors[1:].min() > 10


def test_a_floor_that_one_combination_has_is_not_lost_among_the_others():
    """A girder on two columns goes on past the first of them, to a free end. Under the loads of
    both combinations at once its span is squeezed by 2.5 times as much as in the first, and the
    way in which its end goes sideways is all but the span's own there: nothing to go by."""
    def frame(beyond=0.0, span=0.0, down=0.0, parts=1):
        frame = Frame(parts=parts)
        for start, end in pairwise((0, 8.4, 14.4)):
            frame.member((start, 0, 4), (end, 0, 4), IPE300)
        for x in (8.4, 14.4):
            frame.member((x, 0, 0), (x, 0, 4), HEB)
            frame.fix(frame.node(x, 0, 0), FIXED)
        for x, along in ((0, beyond), (8.4, span - beyond), (14.4, -span)):
            frame.add_load(frame.node(x, 0, 4), fx=along, fz=-down if x else 0.0)
        return frame
    cases = [frame(beyond=1e5), frame(span=1e5), frame(down=4e4)]
    drawn = Drawn(cases[0], solve_cases(cases))
    found = solve_sway(drawn, np.array([[0.025, 0], [0.5, 1.25], [0.1, 0.1]]), upto=1, floors=10)
    assert found.floor.k == 0 and tuple(cases[0].nodes[found.floor.node]) == (0, 0, 4)
    assert found.floor.factor == pytest.approx(
        buckling(frame(beyond=2.5e3, span=5e4, down=4e3, parts=5)), rel=5e-4)
    assert found.lowest == 1 and found.factors.min() > 50


def test_a_sway_that_one_combination_has_is_not_lost_among_the_others():
    """A girder between two columns goes on to a post with pins, which sways sideways with it. The
    second combination squeezes the span by three times as much as the first, and the third only
    presses on the columns, and looks the worst."""
    def frame(post=0.0, span=0.0, down=0.0, parts=1):
        frame = Frame(parts=parts)
        for start, end in pairwise((0, 6, 10.2)):
            frame.member((start, 0, 4), (end, 0, 4), IPE300)
        for x in (0, 6):
            frame.member((x, 0, 0), (x, 0, 4), HEB)
            frame.add_load(frame.node(x, 0, 4), fx=span if x == 0 else -span, fz=-down)
        frame.member((10.2, 0, 0), (10.2, 0, 4), CHS89, pinned=True)
        frame.add_load(frame.node(10.2, 0, 4), fz=-post)
        for x in (0, 6, 10.2):
            frame.fix(frame.node(x, 0, 0), FIXED)
        return frame
    cases = [frame(post=1e4), frame(span=1e5), frame(down=1e5)]
    drawn = Drawn(cases[0], solve_cases(cases))
    factors = np.array([[0.3856, 0, 0], [0.3856, 1.1567, 0], [0, 0, 7.2364]])
    found = solve_sway(drawn, factors, upto=1, floors=10)
    assert found.lowest == 0 and tuple(cases[0].nodes[found.nodes[0]]) == (10.2, 0, 4)
    assert found.factors[0] == pytest.approx(
        buckling(frame(post=3856, span=38560, parts=5)), rel=5e-4)
    assert found.factors[2] == pytest.approx(solve_sway(drawn, factors[:, [2]]).factors[0])


def test_a_beam_that_goes_straight_on_into_two_others_is_one_member_with_the_straighter():
    """Two girders that start a little apart meet where a third goes on, in line with the first.
    Whether the second is all but in line with it too makes no difference."""
    def frame(apart):
        frame = Frame()
        for x in (0, apart):
            frame.member((x, 0, 4), (0, 5, 4), IPE300)
        frame.member((0, 5, 4), (0, 10, 4), IPE300)
        for x, y in ((0, 0), (apart, 0), (0, 10)):
            frame.member((x, y, 0), (x, y, 4), HEB)
            frame.fix(frame.node(x, y, 0), FIXED)
        frame.add_load(frame.node(0, 5, 4), fz=-1e4)
        return frame
    near, far = (sway(frame(apart), floors=10) for apart in (0.005, 0.05))
    assert near.factors[0] == pytest.approx(far.factors[0], rel=0.05)
    assert near.nodes == far.nodes and near.floor is None and far.floor is None


def test_loads_of_one_combination_cannot_hide_what_those_of_another_bring_about():
    """Two girders with beams between them, and one more from their corner, where there is no
    column. Loads along the two send them sideways together. If more is added that squeezes the
    third, that one buckles by itself before they do, and in doing so moves them too."""
    def corner(along=0, across=0):
        frame, xs, ys = Frame(), np.linspace(0, 7, 4), np.linspace(3, 9, 4)
        for y in (0, 3):
            for one, other in pairwise(xs):
                frame.member((one, y, 4), (other, y, 4), IPE300)
            frame.add_load(frame.node(0, y, 4), fx=along)
            frame.add_load(frame.node(7, y, 4), fx=-along)
        for x in xs:
            frame.member((x, 0, 4), (x, 3, 4), HEA100)
        for one, other in pairwise(ys):
            frame.member((7, one, 4), (7, other, 4), IPE300)
        frame.add_load(frame.node(7, 3, 4), fy=across)
        frame.add_load(frame.node(7, 9, 4), fy=-across)
        for x, y in ((0, 0), (0, 3), (7, 0), (7, 9)):
            frame.member((x, y, 0), (x, y, 4), HEB260)
            frame.fix(frame.node(x, y, 0), FIXED)
        return frame
    cases = [corner(along=1e5), corner(across=1e5)]
    drawn = Drawn(cases[0], solve_cases(cases))
    factors = np.array([[1, 1, 0], [0, 1, 1]])
    first, both, last = (solve_sway(drawn, factors[:, [k]], floors=100).floor for k in range(3))
    assert first.factor < both.factor and last is None
    found = solve_sway(drawn, factors, floors=100).floor
    assert found.k == 0 and found.factor == pytest.approx(first.factor, rel=1e-5)
    assert found.factor == pytest.approx(buckling(cases[0]), rel=5e-3)


@pytest.mark.parametrize("times", [1.1, 5, 8.1, 8.3, 8.6, 8.9, 9.1, 12])
def test_what_buckles_with_its_end_held_too_hides_no_way(times):
    """A beam that is fixed at one end goes sideways at the other under π² E I / (4 L²). Under 8.18
    times as much it buckles with that end held too, and the next way that it has with its end free
    comes at 9 times. Between the two, as many ways are counted with its end held as without. And
    the search for the first under 12 times as much starts at that next way to the last digit."""
    frame = Frame()
    frame.member((0, 0, 0), (0, 0, 5), HEB)
    frame.member((0, 0, 5), (4, 0, 5), IPE300)
    for z in (0, 5):
        frame.fix(frame.node(0, 0, z), FIXED)
    frame.add_load(frame.node(4, 0, 5), fx=-1e5)
    first = math.pi**2 * 210e9 * IPE300.Iz / (4 * 4**2) / 1e5
    found = sway(frame, floors=times * first)
    assert found.floor.factor == pytest.approx(first, rel=1e-4)
    assert np.abs(found.floor.moves).argmax() == 1
    # It sways up and down. Sideways it is taken to be held.
    assert found.factors[0] == pytest.approx(first * IPE300.Iy / IPE300.Iz, rel=1e-3)
    assert np.abs(found.moves[0]).argmax() == 2


def test_what_pulls_a_girder_holds_it_too_where_another_piece_of_it_hangs():
    """Two girders go sideways with the post between their ends, which has pins. One of them goes on
    past that and is squeezed there, but up to there it is pulled, which holds the post."""
    def frame(pull, parts=1):
        frame = Frame(parts=parts)
        for x in (0, 4):
            frame.member((x, 4, 0), (x, 4, 3), HEB)
            frame.member((x, 4, 3), (x, 0, 3), IPE300)
            frame.fix(frame.node(x, 4, 0), FIXED)
        frame.member((0, 0, 0), (0, 0, 3), HEB, pinned=True)
        frame.fix(frame.node(0, 0, 0), FIXED)
        frame.member((0, 0, 3), (4, 0, 3), HEA140, pinned=True)
        frame.member((4, 0, 3), (4, -2, 3), IPE300)
        frame.add_load(frame.node(0, 0, 3), fz=-2e5)
        frame.add_load(frame.node(4, 0, 3), fz=-1e3, fy=-pull - 2e4)
        frame.add_load(frame.node(4, -2, 3), fy=2e4)
        return frame
    for pull in (0, 1e5, 3e5):
        found = sway(frame(pull), floors=100)
        assert found.floor is None
        assert found.factors[0] == pytest.approx(buckling(frame(pull, parts=5)), rel=3e-3)
    assert found.factors[0] > 1.5 * sway(frame(0)).factors[0]


@pytest.mark.parametrize("model", [
    dict(heights=(4, 8), load=3e5), dict(heights=(4,), base=PINNED, load=6e5),
    dict(heights=(5, 9), braces=[((0, 0, 0), (6, 0, 5)), ((0, 0, 0), (0, 5, 5))], load=4e5)],
    ids=["storeys", "on pins", "braced"])
def test_the_ways_to_buckle_that_come_of_the_joints_can_be_counted(model):
    """However many members buckle by themselves before those, or among them."""
    fine, model = Fine(storeys(**model, parts=6), 6), storeys(**model)
    drawn = Drawn(model, solve_cases([model]))
    frame, dofs = squeezed.Frame(drawn), fine.drawn.dofs
    loads = squeezed.Loads(frame, -drawn.cases.axial[:, 0], drawn.more[:, 0])
    ends = np.zeros(len(fine.free), dtype=bool)
    ends[dofs[::6, :3]] = ends[dofs[5::6, 6:9]] = True
    some, counts = np.flatnonzero(~ends[fine.free]), []
    for times in (1, 10, 30, 100, 200):
        left = fine.left(times)
        below, fixed = ((np.linalg.eigvalsh(its) < 0).sum()
                        for its in (left, left[np.ix_(some, some)]))
        loaded = squeezed.Loaded(loads, times, held=False, falls=True)
        assert loaded.freed(frame.joints) == below - fixed
        assert loaded.stands == (below == 0)
        counts.append((below - fixed, fixed))
    assert max(counts)[0] >= 3 and max(fixed for _, fixed in counts) >= 3


def test_members_that_are_drawn_in_pieces_change_nothing():
    """A node in the middle of a straight member is no joint, and isn't pushed."""
    whole, pieces = storeys((4, 8)), storeys((4, 8), parts=3)
    one, other = sway(whole), sway(pieces)
    assert other.factors[0] == pytest.approx(one.factors[0], rel=1e-3)
    assert pieces.nodes[other.nodes[0]][2] == whole.nodes[one.nodes[0]][2] == 8
    assert buckling(pieces) < 0.8 * one.factors[0]  # of its columns, storey by storey


@pytest.mark.parametrize("lean", [0.0, 3.0])
def test_a_strut_in_pieces_sways_only_if_its_end_is_free(lean):
    """With loads where the pieces meet, too. Held at both ends, it buckles all the same, which is
    for the checks of members to see."""
    def strut(held):
        frame = Frame(parts=4)
        frame.member((0, 0, 0), (lean, 0, 6), HEB)
        frame.fix(1, PINNED if held else FIXED)
        for n in (2, 3, 4, 5):
            frame.add_load(n, fz=-1e5)
        if held:
            frame.fix(5, ("ux", "uy", "rz"))
        return frame
    assert sway(strut(held=True)).factors[0] == math.inf
    assert buckling(strut(held=True)) < 40
    found = sway(strut(held=False))
    assert found.nodes == [5]
    assert found.factors[0] == pytest.approx(buckling(strut(held=False)), rel=1e-3)


def test_a_load_part_way_up_a_column_counts_where_it_is():
    """The column bends below it, more than the top's own movement would bend it."""
    def portal(held=False, parts=1):
        frame = Frame(parts=parts)
        for x in (0, 8):
            frame.member((x, 0, 0), (x, 0, 4), HEB)
            frame.member((x, 0, 4), (x, 0, 9), HEB)
            frame.fix(frame.node(x, 0, 0))
            frame.add_load(frame.node(x, 0, 4), fz=-5e5)
            frame.add_load(frame.node(x, 0, 9), fz=-2e4)
        frame.member((0, 0, 9), (8, 0, 9), IPE, pinned=True)
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        if held:
            frame.fix(frame.node(8, 0, 9), ("ux",))
        return frame
    found = sway(portal(), planar=True)
    assert portal().nodes[found.nodes[0]][2] == 9
    exact = buckling(portal(parts=4), planar=True)
    assert found.factors[0] == pytest.approx(exact, rel=1e-3)
    # With its top held, a column still buckles where the load is, but nothing sways.
    held = portal(held=True)
    assert sway(held, planar=True).factors[0] > 3 * buckling(held, planar=True)


@pytest.mark.parametrize("beside", [False, True])
def test_a_column_that_buckles_by_itself_hides_no_sway(beside):
    """A column on a pin leans on a strong one, and carries its load half-way up. As the frame
    sways, it bends out there by more than its top moves. It can also buckle by itself, out of the
    plane of the frame, and so can a column that only stands beside the frame. That takes less
    load, and is for their own checks to see."""
    def frame(beside, planar, parts=1):
        frame = Frame(parts=parts)
        for x, section in ((0, HEB260), (12, HEB160))[:1 + beside]:
            frame.member((x, 0, 0), (x, 0, 3), section)
            frame.member((x, 0, 3), (x, 0, 6), section)
            frame.fix(frame.node(x, 0, 0), PINNED)
            frame.fix(frame.node(x, 0, 6), ("ux", "uy") if x else ("uy",))
            frame.add_load(frame.node(x, 0, 3), fz=-3e5)
        frame.member((6, 0, 0), (6, 0, 6), HEB)
        for beam in frame.beams.values():
            beam.roll += math.pi / 2
        frame.fix(frame.node(6, 0, 0), FIXED)
        frame.fix(frame.node(6, 0, 6), ("uy",))
        frame.member((0, 0, 6), (6, 0, 6), IPE, pinned=True)
        for n in frame.nodes if planar else ():
            frame.fix(n, ("uy", "rx", "rz"))
        return frame
    model = frame(beside, planar=beside)
    found, exact = sway(model, planar=beside), buckling(frame(False, True, 6), planar=True)
    assert model.nodes[found.nodes[0]][2] == 6 and abs(found.moves[0][0]) > 0.99
    assert found.factors[0] == pytest.approx(exact, rel=1e-3)
    assert buckling(frame(beside, beside, 6), planar=beside) < 0.95 * exact


@pytest.mark.parametrize("held", [(), ("uy",), ("ux",)])
def test_a_support_shortens_a_member_only_the_way_that_it_holds_it(held):
    """As a rail along one side of a building does, half-way up its columns."""
    def frame(parts=1):
        frame = Frame(parts=parts)
        for x, section, load in ((0, HEB260, 1e4), (6, HEB160, 1e5)):
            for low, high in ((0, 3), (3, 6)):
                frame.member((x, 0, low), (x, 0, high), section)
            frame.fix(frame.node(x, 0, 0), FIXED)
            frame.fix(frame.node(x, 0, 3), held)
            frame.fix(frame.node(x, 0, 6), ("uy",))
            frame.add_load(frame.node(x, 0, 6), fz=-load)
        frame.member((0, 0, 6), (6, 0, 6), IPE, pinned=True)
        return frame
    found = sway(frame())
    assert np.abs(found.moves[0]) == pytest.approx([1, 0, 0], abs=1e-3)
    assert found.factors[0] == pytest.approx(buckling(frame(6)), rel=1e-3)
    assert (found.factors[0] > 15) == (held == ("ux",))


@pytest.mark.parametrize("where", ["column", "beam", "beams under a deck"])
def test_a_hinge_between_two_pieces_of_a_member_is_a_joint(where):
    """It gives way to what pushes it, sideways in a column, and down in a beam."""
    def frame(parts=1):
        frame = Frame(parts=parts)
        for y in (0, 5) if where == "beams under a deck" else (0,):
            for x in (0, 16):
                if where == "column" and x == 0:
                    frame.member((x, y, 0), (x, y, 2), HEB, pinned="end")
                    frame.member((x, y, 2), (x, y, 4), HEB)
                else:
                    frame.member((x, y, 0), (x, y, 4), HEB)
                frame.fix(frame.node(x, y, 0), FIXED)
            frame.member((0, y, 4), (8, y, 4), HEB, pinned="end" if where != "column" else False)
            frame.member((8, y, 4), (16, y, 4), HEB)
            for x in (0, 16) if where == "column" else (8,):
                frame.add_load(frame.node(x, y, 4), fz=-8e4)
        if where == "beams under a deck":
            for x in (0, 8, 16):
                frame.member((x, 0, 4), (x, 5, 4), HEB160)
                frame.fix(frame.node(x, 0, 4), ("uy",))
        else:
            for n in frame.nodes:
                frame.fix(n, ("uy", "rx", "rz"))
        return frame
    planar, model = where != "beams under a deck", frame()
    found = sway(model, planar=planar)
    assert found.factors[0] == pytest.approx(buckling(frame(4), planar=planar), rel=1e-3)
    if where == "column":
        assert abs(found.moves[0][0]) > 0.99
    else:
        assert model.nodes[found.nodes[0]][0] == 8 and abs(found.moves[0][2]) > 0.99


def test_the_end_of_two_members_that_lie_along_each_other_is_no_middle():
    """A post with another beside its upper half."""
    model = post()
    model.add_node(3, (0, 0, 2.5))
    model.add_beam(2, 3, 2, STEEL, HEB)
    model.fix(3)
    assert sway(model).nodes == [2]


def test_a_column_may_bend_out_by_more_than_its_top_moves():
    """It carries rails, one of which is just below its top and moves a little further than that
    as the frame sways. That is a sway all the same."""
    def frame(parts=1):
        frame = Frame(parts=parts)
        for low, high in pairwise((0, 2.1, 2.5, 4.8, 5)):
            frame.member((0, 0, low), (0, 0, high), HEB)
            if high < 5:
                frame.add_load(frame.node(0, 0, high), fz=-1e5)
        frame.member((11, 0, 0), (11, 0, 5), Section(A=0.02, Iy=2e-4, Iz=2e-4, J=1e-4))
        frame.member((0, 0, 5), (11, 0, 5), HEB260)
        frame.fix(frame.node(0, 0, 0), PINNED)
        frame.fix(frame.node(11, 0, 0), FIXED)
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        return frame
    model = frame()
    found, exact = sway(model, planar=True), model.solve_buckling(1, planar=True)
    moved = np.abs(exact.shapes.reshape(len(exact.node_ids), -1)[:, 0])
    top, rail = (exact.node_ids.index(model.node(0, 0, z)) for z in (5, 4.8))
    assert 1.01 < moved[rail] / moved[top] < 1.1
    assert found.nodes == [model.node(0, 0, 5)]
    assert found.factors[0] == pytest.approx(buckling(frame(parts=6), planar=True), rel=1e-3)


@pytest.mark.parametrize("base", [PINNED, FIXED])
def test_what_acts_along_the_columns_counts_where_it_is(base):
    """On pins a column leans the most at its foot, where all of the load has come together, so
    that is less safe than with half of it at each end. On fixed feet it doesn't lean there."""
    def frame(along, parts=1):
        frame = storeys((4, 8), ys=(0,), base=base, load=0.0, parts=parts)
        for bid, beam in frame.beams.items():
            if frame.nodes[beam.n1][2] != frame.nodes[beam.n2][2]:
                frame.add_uniform_load(bid, wz=-along / 4, local=False)
        for x in (0, 6):
            for z, part in ((4, 1.0), (8, 0.5)):
                frame.add_load(frame.node(x, 0, z), fz=-part * (1e5 - along))
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        return frame

    along, at_ends = (sway(frame(part), planar=True).factors[0] for part in (1e5, 0.0))
    assert along < 0.92 * at_ends if base is PINNED else along > at_ends
    for found, part in ((along, 1e5), (at_ends, 0.0)):
        exact = buckling(frame(part, parts=8), planar=True)
        assert found == pytest.approx(exact, rel=3e-3)


def test_each_combination_sways_a_frame_as_it_does_alone():
    def frame():
        return storeys((4, 10, 13))
    windy, heavy = frame(), frame()
    windy.add_load(windy.node(0, 0, 13), fx=5e4, fz=-3e5)
    heavy.add_load(heavy.node(6, 5, 4), fz=-8e5)
    drawn = Drawn(windy, solve_cases([windy, heavy]))
    factors = np.array([[1.0, 1.35, 0.0, -1.0, 0.7], [0.0, 0.5, 2.0, 0.3, 0.7]])
    together = solve_sway(drawn, factors)
    alone = [solve_sway(drawn, factors[:, [k]]) for k in range(5)]
    assert together.factors == pytest.approx([one.factors[0] for one in alone], rel=1e-9)
    assert together.nodes == [one.nodes[0] for one in alone]
    assert together.lowest == together.factors.argmin()


@pytest.mark.parametrize("turn", [0.0, 20.0, 45.0, 90.0])
def test_which_way_the_frame_stands_makes_no_difference(turn):
    how, turn = dict(heights=(4,), xs=(0, 6), ys=(0, 9), base=PINNED), math.radians(turn)
    here, plain = sway(storeys(**how, turn=turn)), sway(storeys(**how))
    assert here.factors[0] == pytest.approx(plain.factors[0], rel=1e-3)
    assert abs(plain.moves[0][0]) == pytest.approx(1, abs=1e-3)
    assert abs(here.moves[0] @ [math.cos(turn), math.sin(turn), 0]) == pytest.approx(1, abs=1e-3)


def test_a_frame_that_is_braced_round_one_corner_sways_away_from_it():
    """Each of the other two sides leans by itself, with no deck to tie them."""
    corner = [((0, 0, 0), (6, 0, 4)), ((0, 0, 0), (0, 5, 4))]
    how = dict(heights=(4,), pinned=True)
    frame = storeys(**how, braces=corner)
    found, exact = sway(frame), buckling(storeys(**how, braces=corner, parts=4))
    assert found.factors[0] == pytest.approx(exact, rel=1e-3)
    assert frame.nodes[found.nodes[0]][1] == 5 and abs(found.moves[0][0]) > 0.99
    # Braced on all four sides, it doesn't sway.
    round_ = [*corner, ((0, 5, 0), (6, 5, 4)), ((6, 0, 0), (6, 5, 4))]
    assert sway(storeys(**how, braces=round_)).factors[0] == math.inf


def test_a_roof_on_a_post_that_is_easy_to_twist_turns_round_it():
    """With its loads out at the tips of four arms, on props that lean with them."""
    frame = Frame()
    thin = Section(A=149e-4, Iy=25170e-8, Iz=25170e-8, J=2e-8)
    frame.member((0, 0, 0), (0, 0, 4), thin)
    frame.fix(frame.node(0, 0, 0))
    for x, y in ((3, 0), (0, 3), (-3, 0), (0, -3)):
        frame.member((0, 0, 4), (x, y, 4), HEB)
        frame.member((x, y, 0), (x, y, 4), IPE, pinned=True)
        frame.fix(frame.node(x, y, 0))
        frame.add_load(frame.node(x, y, 4), fz=-1e5)
    found = sway(frame)
    assert 1 - 1e-9 <= found.factors[0] / buckling(frame) < 1.015
    out = np.array(frame.nodes[found.nodes[0]])[:2] / 3  # at the tip of an arm, and across it
    assert np.hypot(*out) == 1 and abs(found.moves[0][:2] @ out) < 1e-3


def test_a_planar_frame_sways_along_x_alone():
    """Its nodes are held against leaving the X–Z plane."""
    def portal(parts=1):
        frame = Frame(parts=parts)
        frame.member((0, 0, 0), (0, 0, 4), HEB)
        frame.member((6, 0, 0), (6, 0, 4), HEB)
        frame.member((0, 0, 4), (6, 0, 4), IPE, pinned=True)
        for x in (0, 6):
            frame.fix(frame.node(x, 0, 0))
            frame.add_load(frame.node(x, 0, 4), fz=-1e5)
        for n in frame.nodes:
            frame.fix(n, ("uy", "rx", "rz"))
        return frame
    found = sway(portal(), planar=True)
    # Two posts that stand free, bending about their z.
    assert found.factors[0] * 1e5 == pytest.approx(math.pi**2 / 4 * 210e9 * HEB.Iz / 16, rel=1e-3)
    assert np.abs(found.moves[0]) == pytest.approx([1, 0, 0], abs=1e-3)


def test_loads_out_on_the_beams_sway_a_frame_by_way_of_its_columns():
    """A push on a beam itself would only bend it sideways, which says nothing of the frame."""
    at_columns = storeys((4,), load=1e5)
    out = storeys((4,), load=0.0)
    for bid, beam in list(out.beams.items()):
        one, other = out.nodes[beam.n1], out.nodes[beam.n2]
        if one[2] == other[2] == 4 and one[1] == other[1]:  # the beams along X, in two halves
            del out.beams[bid]
    for y in (0, 5):
        out.member((0, y, 4), (3, y, 4), IPE)
        out.member((3, y, 4), (6, y, 4), IPE)
        # A joist from one to the other, with all of the load on its middle.
        out.member((3, y, 4), (3, 2.5, 4), IPE)
    out.add_load(out.node(3, 2.5, 4), fz=-4e5)
    assert sway(out).factors[0] == pytest.approx(sway(at_columns).factors[0], rel=0.02)


def test_a_floor_whose_beams_carry_the_load_sways_as_one_loaded_at_its_columns():
    """The loads along a member count at its ends."""
    at_columns, along = storeys((4,), load=6 * 1e4), storeys((4,), load=0.0)
    for bid, beam in along.beams.items():
        one, other = along.nodes[beam.n1], along.nodes[beam.n2]
        if one[2] == other[2] and one[1] == other[1]:  # those along X, 6 m long
            along.add_uniform_load(bid, wz=-2e4)
    assert sway(along).factors[0] == pytest.approx(sway(at_columns).factors[0], rel=0.01)
