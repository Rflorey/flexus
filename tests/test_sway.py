"""How near a frame is to swaying over (flexus.fea.analyses.sway), against posts worked out by hand
and the buckling analysis of the same frames, with their members in enough pieces."""

import math
import random
from itertools import pairwise

import numpy as np
import pytest

from flexus import Material, Model, Section
from flexus.fea.analyses import sway as analysis
from flexus.fea.analyses.cases import solve_cases
from flexus.fea.analyses.drawn import Drawn
from flexus.fea.analyses.sway import solve_sway
from flexus.fea.elements.beam import geometric_stiffness, uneven_geometric_stiffness

STEEL = Material(E=210e9, G=81e9)
HEB = Section(A=149e-4, Iy=25170e-8, Iz=8563e-8, J=185e-8)
IPE = Section(A=84.5e-4, Iy=23130e-8, Iz=1318e-8, J=51e-8)
HEB260 = Section(A=118e-4, Iy=14920e-8, Iz=5135e-8, J=124e-8)
HEB160 = Section(A=54.3e-4, Iy=2492e-8, Iz=889e-8, J=31.2e-8)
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


def sway(model, factors=((1.0,),), planar=False):
    return solve_sway(Drawn(model, solve_cases([model]), planar), np.array(factors))


def buckling(model, planar=False):
    """The lowest factor of a frame's own buckling analysis."""
    return model.solve_buckling(1, planar=planar).load_factors[0]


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
    assert found.factors[0] == pytest.approx(EULER / 1e5, rel=1e-6)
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
    leaning, one = analysis._Leaning(drawn), np.ones(1)
    pushes = analysis._Moving(leaning, -drawn.cases.axial @ one, drawn.more @ one)._pushes[0]
    kg = geometric_stiffness(-9e4, HEB.A, HEB.Iy, HEB.Iz, 3.0) + uneven_geometric_stiffness(4e4, 3)
    turned = leaning.moves[0]
    assert pushes == pytest.approx(-turned.T @ kg @ turned, rel=1e-9, abs=1e-6)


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


def sways(model, parts, planar=True, count=16):
    """The factors of a frame's own buckling analysis in which its joints move at least as far as
    any member, drawn in ``parts``, bends between them."""
    found = model.solve_buckling(count, planar=planar)
    at = {n: k for k, n in enumerate(found.node_ids)}
    moved = found.shapes.reshape(len(at), 6, -1)[:, :3]
    beams = list(model.beams.values())
    joints = bent = 0.0
    for first in range(0, len(beams), parts):
        nodes = [at[beams[first].n1], *(at[beam.n2] for beam in beams[first:first + parts])]
        its, s = moved[nodes], np.linspace(0, 1, parts + 1)[:, None, None]
        joints = np.maximum(joints, np.linalg.norm(its[[0, -1]], axis=1).max(axis=0))
        bent = np.maximum(bent, np.linalg.norm(
            its - (1 - s) * its[0] - s * its[-1], axis=1).max(axis=0))
    return found.load_factors[(joints >= bent) & (joints > 0.1)]  # not where members only twist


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
    exact = sways(frame(6), 6, planar=False, count=60)[0]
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
def test_random_frames_sway_as_their_own_buckling_analysis_has_it(along):
    """Portal frames, with members that would buckle by themselves long before the frame sways."""
    chance, over = random.Random(3), []
    for _ in range(50):
        columns = [(chance.choice([HEA100, HEB160, HEB260, HEB]), chance.choice([PINNED, FIXED]),
                    chance.uniform(2e4, 2e5) * chance.choice([1, 1, 0.1]))
                   for _ in range(chance.choice([2, 2, 3]))]
        how = dict(beam=chance.choice([HEA100, HEB160, IPE]), high=chance.uniform(3, 8),
                   wide=chance.uniform(4, 12), pinned=False, along=along)
        if any(base is FIXED for _, base, _ in columns):
            how["pinned"] = chance.random() < 0.5  # so that some columns only lean on others
        exact = sways(portal(columns, parts=8, **how), 8)
        found = sway(portal(columns, **how), planar=True).factors[0]
        if len(exact):
            over.append(found / exact[0])
            assert over[-1] < 1.01
    # A way in which the joints go less far than a member bends, but half as far or more, counts
    # too, so some are lower.
    assert len(over) > 40 and sum(ratio > 0.99 for ratio in over) > 0.8 * len(over)


@pytest.mark.parametrize("along, stiff, times", [
    (False, 0.1, 5), (False, 0.25, 22), (False, 0.35, 23), (True, 0.15, 14), (True, 0.3, 45),
    (True, 0.6, 100)])
def test_a_member_may_be_squeezed_by_far_more_than_would_buckle_it_by_itself(along, stiff, times):
    """A slender column, built in at its ends, between two that the frame sways with. It can carry
    four times what would buckle it on pins, and the frame ten times its loads, or more."""
    strong = Section(A=HEB.A, Iy=stiff * HEB.Iy, Iz=stiff * HEB.Iz, J=HEB.J)
    columns = [(strong, FIXED, 1e3), (HEA100, FIXED, 2e5), (strong, FIXED, 1e3)]
    found = sway(portal(columns, beam=HEB, pinned=False, along=along), planar=True).factors[0]
    fine = portal(columns, beam=HEB, pinned=False, along=along, parts=24)
    modes = fine.solve_buckling(8, planar=True).load_factors
    assert found == pytest.approx(modes[np.abs(modes - found).argmin()], rel=2e-3)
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
    """What lifts it along its length pulls its lower part, by five times what its top carries."""
    def lifted(parts=1):
        frame = Frame(parts=parts)
        frame.member((0, 0, 0), (0, 0, 6.31), HEA140)
        frame.fix(1, FIXED)
        frame.add_load(frame.node(0, 0, 6.31), fz=-163e3)
        for beam in frame.beams:
            frame.add_uniform_load(beam, wz=129e3, local=False)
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
    exact = sways(frame(4), 4, planar=False, count=60)[0]
    assert found == pytest.approx(exact, rel=1e-3) and found > 5 * twists
    assert sway(frame(3)).factors[0] == pytest.approx(found, rel=1e-3)


def test_where_no_way_is_a_sway_that_of_the_joints_alone_stands():
    """The weak columns of this frame have buckled by themselves, and it goes sideways a little
    with each, long before it sways."""
    def frame(parts=1):
        return portal([(HEB260, FIXED, 2.3e4), (HEA100, FIXED, 4.4e4), (HEB160, PINNED, 8.8e4)],
                      high=6.1, wide=9.2, parts=parts, pinned=False, along=True)
    found, exact = sway(frame(), planar=True), sways(frame(8), 8)[0]
    assert 2 * buckling(frame(8), planar=True) < found.factors[0] < 0.7 * exact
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
    found = sway(frame(lies, dict(fy=-1e5)))
    assert found.onto == pytest.approx([0, -1, 0])
    assert found.factors[0] > 1.5 * buckling(frame(lies, dict(fy=-1e5)))  # along X, sideways
    # With something on it that comes down, and beside a post that carries more.
    found = sway(frame(lies, dict(fy=-1e5, fz=-3e4, fx=1e4), (20, 3e5)))
    assert found.onto == pytest.approx(np.array([1, -10, 0]) / math.sqrt(101))
    assert found.factors[0] == pytest.approx(sway(post(3e5)).factors[0], rel=1e-6)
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
    exact = sways(storeys(heights, parts=4), 4, planar=False, count=40)[0]  # some twist sooner
    assert sway(storeys(heights)).factors[0] == pytest.approx(exact, rel=1e-3)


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
    apart, or towards each other, which is no lean of the whole bridge. Its slender webs are near
    to buckling by themselves, and hold the chords by much less then than as they were drawn."""
    panels, high, wide = 6, 1.5, 4.0
    chord = Section(A=60e-4, Iy=3000e-8, Iz=3000e-8, J=4500e-8)
    web = Section(A=20e-4, Iy=200e-8, Iz=200e-8, J=300e-8)

    def bridge(parts=1):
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
    model = bridge()
    found, exact = sway(model), buckling(bridge(6))
    assert found.factors[0] == pytest.approx(exact, rel=2e-3) and exact < 0.75 * buckling(model)
    assert model.nodes[found.nodes[0]][2] == high and abs(found.moves[0][1]) > 0.99


def test_a_girder_that_goes_sideways_with_the_beams_on_it_is_no_sway():
    """It is a member that buckles, for want of a deck: what the buckling lengths are for."""
    def floor(squeeze):
        frame = storeys((4,), xs=(0,), ys=(0, 6))
        for y in (0, 6):
            frame.member((9, y, 0), (9, y, 4), HEB)
            frame.fix(frame.node(9, y, 0))
            frame.member((0, y, 4), (4.5, y, 4), IPE)
            frame.member((4.5, y, 4), (9, y, 4), IPE)
            frame.add_load(frame.node(0, y, 4), fx=squeeze)
            frame.add_load(frame.node(9, y, 4), fx=-squeeze, fz=-1e5)
        for x in (4.5, 9):
            frame.member((x, 0, 4), (x, 6, 4), IPE, pinned=True)
        return frame
    found = sway(floor(2e4)).factors[0]
    assert found == pytest.approx(sway(floor(0.0)).factors[0], rel=0.1)
    assert buckling(floor(2e4)) < 0.4 * found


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
