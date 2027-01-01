"""What AISC 360-22 asks of the analysis that the forces come from
(flexus.core.design.aisc360.analysis): how hard the loads push the frame, what is left of the
stiffness of its members, and which notional loads go with them (chapter C)."""

import math

import numpy as np
import pytest

from flexus import Material
from flexus.core.design import aisc360
from flexus.core.design.aisc360 import analysis
from flexus.core.design.steel import KINDS

import test_sway
from aisc_books import ASD, KIP, KSI, LRFD, NU, E, box, plates, w
from test_second_order import pushed, second_order


def steels(*sections, fy=50):
    """The Steel of sections of one kind, a row to each."""
    return aisc360.Steel.of(KINDS[sections[0].shape], [
        (section, fy * KSI, fy * KSI, E, NU, None) for section in sections])


# ---- how hard the loads push -------------------------------------------------------------

@pytest.mark.parametrize("design, alpha", [(LRFD, 1.0), (ASD, 1.6)])
def test_the_analysis_is_of_a_frame_with_0_8_of_its_stiffness(design, alpha, monkeypatch):
    """C2.1 and C2.3 to the letter: the forces of 1.6 times the loads of ASD on a frame of steel
    with 0.8 of its E, divided by 1.6."""
    how = dict(heights=(4, 8), load=2e5, along=5e3)
    found, stands = second_order(pushed(H=8e3, **how), analysis.times(design))
    monkeypatch.setattr(test_sway, "STEEL", Material(0.8 * 210e9, 0.8 * 81e9))
    soft = pushed(H=8e3, **how)
    letter, also = second_order(soft, factors=[[alpha]])
    assert stands.all() and also.all()
    assert found == pytest.approx(letter / alpha, rel=1e-6, abs=1e-3)


def test_how_many_times_as_far_a_frame_leans():
    factors = np.array([math.inf, 12.5, 2.5, 1.25, 0.9])
    assert analysis.amplified(LRFD, factors) == pytest.approx([1, 1 / 0.9, 2, math.inf, math.inf])
    assert analysis.amplified(ASD, factors[:3]) == pytest.approx([1, 1 / 0.84, 5])


@pytest.mark.parametrize("design", [LRFD, ASD], ids=["lrfd", "asd"])
def test_a_frame_that_leans_1_7_times_as_far_is_on_the_edge_of_being_slack(design):
    assert analysis.amplified(design, analysis.slack_below(design)) == pytest.approx(analysis.SLACK)


# ---- members that yield in part ----------------------------------------------------------

def test_how_much_of_its_stiffness_a_member_has_left():
    """τb of C2.3(b): 4 (α Pr / Pns)(1 - α Pr / Pns) from a half on. As all of a section yields the
    formula has none left, and the check of its compression has failed by then. A member in tension
    keeps all of its stiffness."""
    parts = np.array([-3.0, 0.0, 0.5, 0.6, 0.75, 0.9])
    assert analysis.left(parts) == pytest.approx([1, 1, 1, 0.96, 0.75, 0.36])
    assert analysis.left(np.array([0.97, 1.0, 40.0])) == pytest.approx([4 * 0.96 * 0.04] * 3)


def test_what_makes_a_section_yield():
    """Fy A (C2.3(b)), or in ASD what is safe 1.6 times over against that."""
    column = steels(w("W14x90"), w("W10x49"))
    assert analysis.yields(column, LRFD) == pytest.approx(50 * KSI * column.A)
    assert analysis.yields(column, ASD) == pytest.approx(50 / 1.6 * KSI * column.A)


def test_a_section_of_which_only_the_area_is_known_yields_all_over():
    column = steels(w("W14x90"))
    for design in (LRFD, ASD):
        assert analysis.yields_all(column.A, 50 * KSI, design) == pytest.approx(
            analysis.yields(column, design))
    assert analysis.yields_all(1.0, math.inf, LRFD) == math.inf  # nobody knows its steel


@pytest.mark.parametrize("section", [plates(24, 12, 0.25, 1), box(12, 12, 0.1875)])
def test_a_slender_section_yields_by_the_area_that_acts(section):
    """Pns is Fy Ae, with the widths that act at Fy (E7-3 with Fn = Fy)."""
    column = steels(section)
    Fy, t, slender = 50 * KSI, 0.25, 22 / 0.25
    c1, c2, limit, walls = 0.18, 1.31, 1.49, 1
    if section.shape == "box":
        # The flat part of a wall, less 3 t where the radii aren't known (B4.1b)
        t, slender = 0.1875, (12 - 3 * 0.1875) / 0.1875
        c1, c2, limit, walls = 0.20, 1.38, 1.40, 4
    limit *= math.sqrt(29000 / 50)
    Fel = (c2 * limit / slender)**2
    acts = slender * (1 - c1 * math.sqrt(Fel)) * math.sqrt(Fel)
    assert slender > limit and acts < slender
    left = column.A[0] / 0.0254**2 - walls * (slender - acts) * t**2
    assert analysis.yields(column, LRFD) == pytest.approx(Fy * left * 0.0254**2)


# ---- notional loads ----------------------------------------------------------------------

def loads(*of):
    """What load cases come to along X, Y and Z, in kips."""
    return KIP * np.array(of, dtype=float).T


SQUARE = (1.0, 0.0), (0.0, 1.0)  # the lines of a frame that is built along X and Y


def notional(*of, slack=None, lines=SQUARE):
    """The notional loads of combinations of one load case each, which come to ``of``."""
    slack = np.zeros(len(of), dtype=bool) if slack is None else np.array(slack)
    return analysis.notional(loads(*of), np.eye(len(of)), slack, lines)


def ways(found, k):
    return [tuple(way) for way in np.round(found.along.T[found.of == k], 9).tolist()]


FOUR = [(0.002, 0.0), (-0.002, 0.0), (0.0, 0.002), (0.0, -0.002)]
HALF = round(0.002 / math.sqrt(2), 9)
BETWEEN = [(HALF, HALF), (-HALF, -HALF), (HALF, -HALF), (-HALF, HALF)]


def test_loads_that_only_press_down_push_every_way():
    """C2.2b: a notional load of 0.002 of what they press down with, in each combination without
    sideways loads, the way that is the worst for the member: so along each line that the frame is
    built along, to both sides."""
    found = notional((0, 0, -500), (0, 0, -900))
    assert found.of.tolist() == [0] * 4 + [1] * 4 and ways(found, 0) == FOUR == ways(found, 1)
    assert found.gravity.tolist() == [[True] * 4 + [False] * 4, [False] * 4 + [True] * 4]
    found = notional((0, 0, -500), (0, 0, -900), lines=SQUARE[:1])
    assert found.of.tolist() == [0, 0, 1, 1] and ways(found, 1) == FOUR[:2]
    found = notional((0, 0, -500), lines=((0.6, 0.8), (-0.8, 0.6)))
    assert ways(found, 0) == [(0.0012, 0.0016), (-0.0012, -0.0016), (-0.0016, 0.0012),
                              (0.0016, -0.0012)]
    # A trace of a sideways load, less than the notional loads themselves, isn't one.
    assert ways(notional((0.9, 0, -500)), 0) == FOUR


def test_with_sideways_loads_they_push_the_same_way():
    """C2.2b(b): along the resultant of the sideways loads. They are never left out, which C2.2b(d)
    would allow in a structure that leans little."""
    found = notional((30, 0, -500), (0, -40, -500), (30, -40, -500))
    assert found.of.tolist() == [0, 1, 2]
    assert [ways(found, k)[0] for k in range(3)] == [(0.002, 0), (0, -0.002), (0.0012, -0.0016)]


def test_wind_that_lifts_a_frame_takes_nothing_off_what_presses_down():
    """C2.2b goes by the gravity loads. If it went by all that comes down, a frame that the wind
    lifts by more than it weighs would be pushed against the wind."""
    dead, snow, wind = (0, 0, -100), (0, 0, -40), (20, 0, 300)
    factors = np.array([[1.2, 0.9, 0.0, 1.4], [1.6, 0.0, 0.0, 0.0], [0.5, 1.0, 1.0, 0.0]])
    found = analysis.notional(loads(dead, snow, wind), factors, np.zeros(4, dtype=bool), SQUARE)
    assert found.of.tolist() == [0, 1, 2] + [3] * 4
    assert [ways(found, k) for k in range(4)] == [[(0.002, 0.0)]] * 2 + [[(0.0, 0.0)], FOUR]
    assert found.gravity[:, :4].T.tolist() == [
        [True, True, False], [True, False, False], [False] * 3, [True, False, False]]


def test_in_a_slack_frame_they_push_every_way_beside_its_sideways_loads():
    """C2.2b(b) has them push the way that does the most harm, and a slack frame may be weak some
    other way than its sideways loads go."""
    found = notional((30, 0, -500), (0, -40, -500), (30, -40, -500), slack=(True, False, True))
    assert ways(found, 0) == [(0.002, 0.0), *FOUR[1:], *BETWEEN]  # once along X
    assert ways(found, 1) == [(0.0, -0.002)]
    assert ways(found, 2) == [(0.0012, -0.0016), *FOUR, *BETWEEN]
    # Loads that only press down push along the lines as it is, and what lifts has no notional
    # loads.
    assert ways(notional((0, 0, -500), slack=[True]), 0) == FOUR + BETWEEN
    assert ways(notional((30, 0, 500), slack=[True]), 0) == [(0.0, 0.0)]


def test_a_slack_frame_that_is_square_in_plan_is_pushed_between_its_lines_too():
    """One that is braced on two sides that meet twists, and is the weakest halfway between them.
    A frame with one line, or with more than two, has no such way."""
    turned = (0.6, 0.8), (-0.8, 0.6)
    found = notional((0, 0, -500), slack=[True], lines=turned)
    assert np.array(ways(found, 0)[4:]) == pytest.approx(0.002 / math.sqrt(2) * np.array(
        [(-0.2, 1.4), (0.2, -1.4), (1.4, 0.2), (-1.4, -0.2)]), abs=1e-9)
    assert ways(notional((0, 0, -500), slack=[True], lines=SQUARE[:1]), 0) == FOUR[:2]
    three = [(math.cos(turn), math.sin(turn)) for turn in (0, math.pi / 3, 2 * math.pi / 3)]
    assert len(ways(notional((0, 0, -500), slack=[True], lines=three), 0)) == 6


def test_the_ways_between_two_lines_are_every_half_a_degree():
    ways = analysis.every(SQUARE)
    assert ways.shape == (360, 2) and np.hypot(*ways.T) == pytest.approx(1)
    assert ways[0].tolist() == [1, 0] and ways[180].tolist() == [0, 1]
    assert ways[90] == pytest.approx([math.sqrt(0.5)] * 2)
    assert ways[270] == pytest.approx([-math.sqrt(0.5), math.sqrt(0.5)])
    turned = analysis.every(((0.6, 0.8), (-0.8, 0.6)))
    assert turned[0].tolist() == [0.6, 0.8] and turned[180].tolist() == [-0.8, 0.6]


def four_ways(count, first=(1.0, 0.0)):
    """Which combination each analysis is of, and which way it is pushed, where each of so many
    combinations has one along either line, to either side: the ``first`` along X as that says."""
    four = 0.002 * np.array([[first[0], -1, 0, 0], [first[1], 0, 1, -1]])
    return np.repeat(np.arange(count), 4), np.hstack([four] * count)


def four_pulls(g, a, b):
    """What a beam is pulled in the four analyses of a combination, which is ``g`` without the
    pushes, and ``a`` and ``b`` more for those along the lines."""
    return [g + a, g - a, g + b, g - b]


def test_a_frame_is_pushed_between_its_lines_where_that_squeezes_a_beam_more():
    """C2.2b(b): where it does the most harm. The analyses along the two lines, to either side, say
    what a push some other way would do to each beam. A strut that holds a frame at a slant gets 0.7
    of its force from a push along either line, and the frame is pushed along it. A leg of a tower
    is squeezed a little more at a slant, and its way is to the nearest 15 degrees."""
    ways, none = analysis.every(SQUARE), four_pulls(-1e-3, 0, 0)
    strut = four_pulls(0, 7e-4, 7e-4)  # at 45 degrees
    of, along = four_ways(3)
    found = analysis.askew(SQUARE, of, along, np.array([
        [*strut, *none, *strut[:3], np.nan],  # where the frame doesn't stand, nothing is said
        [*four_pulls(-1e-3, 1e-5, 1e-5), *none, *none],  # too little more
        [*four_pulls(0, 7e-10, 7e-10), *none, *none],  # more of next to nothing
        [*none, *four_pulls(-1e-3, -4e-5, 5e-5), *none],  # a leg of a tower, at 129 degrees
        [*none, *four_pulls(0, -1.045e-4, 9.945e-4), *none],  # a strut at 96 degrees
    ]), np.full((5, 1), 1e-5), 3)
    assert [its.tolist() for its in found] == [
        [ways[90].tolist()], [ways[195].tolist(), ways[270].tolist()], []]
    # A combination with sideways loads has one analysis, along those, if the frame isn't slack.
    assert analysis.askew(SQUARE, np.zeros(1, dtype=int), 0.002 * np.array([[1.0], [0.0]]),
                          np.full((5, 1), 1e-3), np.full((5, 1), 1e-5), 1)[0].tolist() == []


def test_what_is_left_to_squeeze_a_strut_that_gravity_pulls_counts_too():
    """A strut at 5 degrees from a line that gravity pulls by 0.001, and the pushes squeeze by up
    to 0.0012: in all it is asked 0.2 % more along itself than along the line, but what squeezes
    it, which a slender one buckles under, is 2.3 % more. That is a small part of what the pushes
    do, so the way is taken more finely: at 5 degrees, not at 7.5."""
    ways, (of, along) = analysis.every(SQUARE), four_ways(1)
    a, b = 1.2e-3 * math.cos(math.radians(5)), 1.2e-3 * math.sin(math.radians(5))
    for pull in (1e-3, -1e-3):  # or one that gravity squeezes and the pushes pull
        found = analysis.askew(SQUARE, of, along, np.array([four_pulls(pull, a, b)]),
                               np.full((1, 1), 1e-5), 1)
        assert found[0].tolist() == [ways[10].tolist()]
    # What is left is next to nothing: not worth a way.
    slight = np.array([four_pulls(1.19999e-3, a, b)])
    assert analysis.askew(SQUARE, of, along, slight, np.full((1, 1), 1e-5), 1)[0].tolist() == []
    # A strut that is taut only between the lines: along either, gravity keeps it from squeezing.
    a = b = 1.2e-3 * math.sqrt(0.5)
    taut = analysis.askew(SQUARE, of, along, np.array([four_pulls(1e-3, a, b)]),
                          np.full((1, 1), 1e-5), 1)
    assert taut[0].tolist() == [ways[90].tolist()]


def test_wind_that_is_next_to_along_a_line_is_the_push_along_that_line():
    """A slack frame with sideways loads is pushed along those and along its lines. notional()
    leaves out the line that is the same as the loads' way, to one part in a million: so that
    analysis is the one along the line for what lies between the lines too."""
    ways, strut = analysis.every(SQUARE), np.array([four_pulls(0, 7e-4, 7e-4)])
    for off in (0.0, 1e-4, 1e-3):
        of, along = four_ways(1, (math.cos(off), math.sin(off)))
        found = analysis.askew(SQUARE, of, along, strut, np.full((1, 1), 1e-5), 1)
        assert found[0].tolist() == [ways[90].tolist()]
    of, along = four_ways(1, (math.cos(0.01), math.sin(0.01)))  # not the same way any more
    assert analysis.askew(SQUARE, of, along, strut, np.full((1, 1), 1e-5), 1)[0].tolist() == []


def test_the_ways_between_the_lines_go_with_their_combination():
    half = np.array([[math.sqrt(0.5), math.sqrt(0.5)]])
    more = [half, half[:0], half[:0]]
    cases = loads((0, 0, -500), (0, 0, -900), (30, 0, -500))
    found = analysis.notional(cases, np.eye(3), np.zeros(3, dtype=bool), SQUARE, more)
    assert ways(found, 0) == FOUR + BETWEEN[:2] and ways(found, 1) == FOUR
    assert ways(found, 2) == [(0.002, 0.0)]
    # A slack frame is pushed along all of them, each once.
    found = analysis.notional(cases, np.eye(3), np.ones(3, dtype=bool), SQUARE, more)
    assert ways(found, 0) == FOUR + BETWEEN[:2] + BETWEEN[2:] == ways(found, 1)
    assert ways(found, 2) == [(0.002, 0.0), *FOUR[1:], *BETWEEN]


def test_a_code_without_combinations_has_no_analyses():
    none = np.zeros((2, 0)), np.zeros(0, dtype=bool)
    found = analysis.notional(np.zeros((3, 2)), *none, SQUARE)
    assert found.of.shape == (0,) and found.along.shape == (2, 0) == found.gravity.shape
