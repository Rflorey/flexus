"""How near a frame is to swaying over (flexus.fea.analyses.sway), against posts worked out by hand
and the buckling analysis of the same frames."""

import math
from itertools import pairwise

import numpy as np
import pytest

from flexus import Material, Model, Section
from flexus.fea.analyses.cases import solve_cases
from flexus.fea.analyses.sway import ALONG_X, ALONG_Y, ASKEW, TWISTING, solve_sway

STEEL = Material(E=210e9, G=81e9)
HEB = Section(A=149e-4, Iy=25170e-8, Iz=8563e-8, J=185e-8)
IPE = Section(A=84.5e-4, Iy=23130e-8, Iz=1318e-8, J=51e-8)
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
        start, end = np.array(start, dtype=float), np.array(end, dtype=float)
        upright = start[0] == end[0] and start[1] == end[1]
        points = [self.node(*(start + (end - start) * k / self.parts))
                  for k in range(self.parts + 1)]
        for k, (one, other) in enumerate(pairwise(points)):
            released = (PINS[:2] if pinned and k == 0 else ()) + (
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
    return solve_sway(model, solve_cases([model]), np.array(factors), planar)


def post(load=1e5, **push):
    model = Model()
    model.add_node(1, (0, 0, 0))
    model.add_node(2, (0, 0, 5))
    model.add_beam(1, 1, 2, STEEL, HEB)
    model.fix(1)
    model.add_load(2, fz=-load, **push)
    return model


EULER = math.pi**2 * 210e9 * 8563e-8 / 100  # of a post 5 m high that is free at its top, in N


def test_a_free_post_sways_at_a_little_above_its_buckling_load():
    found = sway(post())
    # The shape of a post pushed at its top, instead of a quarter of a sine wave.
    assert found.factors[0] == pytest.approx(2.5 * 4 / math.pi**2 * EULER / 1e5)
    assert found.way[0] == ALONG_X and found.lowest == 0


def test_the_factor_goes_down_as_the_loads_go_up():
    found = sway(post(), [[1.0, 2.0, 0.5]])
    assert found.factors[0] == pytest.approx(2 * found.factors[1])
    assert found.factors[2] == pytest.approx(2 * found.factors[0]) and found.lowest == 1


def test_what_pulls_a_frame_upright_never_sways_it():
    found = sway(post(), [[-1.0, 0.0, 1.0]])
    assert found.factors[0] == math.inf == found.factors[1] and found.way[0] == ASKEW
    assert found.lowest == 2


def test_what_pushes_a_frame_sideways_is_not_what_sways_it():
    """The factor is of the loads that the frame carries down."""
    assert sway(post(fx=3e4, my=1e4)).factors[0] == pytest.approx(sway(post()).factors[0])


@pytest.mark.parametrize("how, close", [
    (dict(heights=(4,), base=PINNED), 1.02), (dict(heights=(4,), pinned=True), 1.02),
    (dict(heights=(6, 9), xs=(0, 6, 12)), 1.05),
    (dict(heights=(6,), xs=(0, 6, 12), base=PINNED), 1.02)])
def test_it_is_a_little_above_the_lowest_sway_mode(how, close):
    """Of frames that sway before any member buckles between its joints."""
    mode = storeys(**how, parts=3).solve_buckling(1).load_factors[0]
    assert mode <= sway(storeys(**how)).factors[0] < close * mode


@pytest.mark.parametrize("turn", [0.0, 20.0, 45.0, 90.0])
def test_which_way_the_frame_stands_makes_no_difference(turn):
    how = dict(heights=(4,), xs=(0, 6), ys=(0, 9), base=PINNED)
    here, plain = sway(storeys(**how, turn=math.radians(turn))), sway(storeys(**how))
    assert here.factors[0] == pytest.approx(plain.factors[0], rel=0.01)
    assert plain.way[0] == ALONG_X
    assert here.way[0] == {0.0: ALONG_X, 20.0: ALONG_X, 45.0: ASKEW, 90.0: ALONG_Y}[turn]


def test_a_frame_that_is_braced_on_one_side_twists():
    """Braced both ways round one corner, it turns about that."""
    corner = [((0, 0, 0), (6, 0, 4)), ((0, 0, 0), (0, 5, 4))]
    how = dict(heights=(4,), pinned=True)
    found = sway(storeys(**how, braces=corner))
    mode = storeys(**how, braces=corner, parts=3).solve_buckling(1).load_factors[0]
    assert mode <= found.factors[0] < 1.05 * mode
    # Braced on all four sides, it doesn't sway.
    round_ = [*corner, ((0, 5, 0), (6, 5, 4)), ((6, 0, 0), (6, 5, 4))]
    assert sway(storeys(**how, braces=round_)).factors[0] > 50 * found.factors[0]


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
    assert found.way[0] == TWISTING
    mode = frame.solve_buckling(1).load_factors[0]
    assert mode <= found.factors[0] * (1 + 1e-9) and found.factors[0] < 1.05 * mode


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
    assert found.factors[0] * 1e5 == pytest.approx(2.5 * 210e9 * HEB.Iz / 16, rel=1e-3)
    assert found.way[0] == ALONG_X
    mode = portal(4).solve_buckling(1, planar=True).load_factors[0]
    assert mode <= found.factors[0] < 1.02 * mode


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
