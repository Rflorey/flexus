"""What AISC 360-22 asks of the analysis that the forces come from
(flexus.core.design.aisc360.analysis): how hard the loads push the frame, and which notional loads
go with them (chapter C)."""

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


# ---- columns so pressed that some of them yields -----------------------------------------

def test_which_columns_yield_in_part():
    """Those with more than half of Fy A in them (C2-2b), in ASD with more than half in 1.6 times
    their force."""
    column = steels(w("W14x90"), w("W10x49"))
    half = 0.5 * 50 * KSI * column.A[:, None]
    pressed = half * [0.6, 0.99, 1.01, 1.7]
    assert analysis.yielding(column, LRFD, pressed).tolist() == [[False, False, True, True]] * 2
    assert analysis.yielding(column, ASD, pressed / 1.6).tolist() == [
        [False, False, True, True]] * 2


@pytest.mark.parametrize("section", [plates(24, 12, 0.25, 1), box(12, 12, 0.1875)])
def test_a_slender_column_yields_by_the_area_that_acts(section):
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
    just = 0.5 * Fy * left * 0.0254**2
    assert analysis.yielding(column, LRFD, just * np.array([[0.999, 1.001]])).tolist() == [
        [False, True]]


# ---- notional loads ----------------------------------------------------------------------

def loads(*of):
    """What combinations come to along X, Y and Z, in kips."""
    return KIP * np.array(of, dtype=float).T


def ways(found, k):
    return [tuple(way) for way in np.round(found.along.T[found.of == k], 9).tolist()]


FOUR = [(0.002, 0.0), (-0.002, 0.0), (0.0, 0.002), (0.0, -0.002)]


def test_loads_that_only_press_down_push_every_way():
    """C2.2b: a notional load of 0.002 of what they press down with, in each combination without
    sideways loads, the way that is the worst for the member: so along both axes, to both
    sides."""
    calm, none = np.ones(2), np.zeros(2, dtype=bool)
    down = loads((0, 0, -500), (0, 0, -900))
    found = analysis.notional(down, calm, none)
    assert found.of.tolist() == [0] * 4 + [1] * 4 and ways(found, 0) == FOUR == ways(found, 1)
    found = analysis.notional(down, calm, none, planar=True)
    assert found.of.tolist() == [0, 0, 1, 1] and ways(found, 1) == FOUR[:2]
    # A trace of a sideways load, less than the notional loads themselves, isn't one.
    assert ways(analysis.notional(loads((0.9, 0, -500)), np.ones(1), none[:1]), 0) == FOUR


@pytest.mark.parametrize("leans", [(1.0, 1.0, 1.71), (3.0, 1.0, 1.0), (1.2, math.inf, 1.7)])
def test_with_sideways_loads_only_a_frame_that_leans_a_lot_has_them_too(leans):
    """C2.2b(d): the notional loads go with the combinations of vertical loads alone in structures
    whose second-order drift is no more than 1.7 times the first-order one. If it is more in one
    combination, all have them."""
    wind, none = loads((30, 0, -500), (0, -40, -500), (30, -40, -500)), np.zeros(3, dtype=bool)
    found = analysis.notional(wind, np.array(leans), none)
    assert found.of.tolist() == [0, 1, 2]
    assert [ways(found, k)[0] for k in range(3)] == [(0.002, 0), (0, -0.002), (0.0012, -0.0016)]
    found = analysis.notional(wind, np.minimum(leans, 1.7), none)
    assert found.of.tolist() == [0, 1, 2] and not found.along.any()


@pytest.mark.parametrize("softer", [(1, 1, 1), (1, 0, 0), (0, 0, 1)])
def test_columns_that_yield_in_part_add_another_thousandth(softer):
    """C2.3(c): 0.001 of the loads in place of τb. Whichever combination it is that some of a column
    yields in, that goes with all of them."""
    total, softer = loads((0, 0, -500), (30, 0, -500), (0, 30, -500)), np.array(softer, dtype=bool)
    found = analysis.notional(total, np.ones(3), softer)
    assert ways(found, 0) == [(0.003, 0.0), (-0.003, 0.0), (0.0, 0.003), (0.0, -0.003)]
    assert ways(found, 1) == [(0.001, 0.0)] and ways(found, 2) == [(0.0, 0.001)]
    found = analysis.notional(total, np.array([1.0, 1.0, 2.0]), softer)
    assert ways(found, 1) == [(0.003, 0.0)] and ways(found, 2) == [(0.0, 0.003)]


def test_a_code_without_combinations_has_no_analyses():
    found = analysis.notional(np.zeros((3, 0)), np.zeros(0), np.zeros(0, dtype=bool))
    assert found.of.shape == (0,) and found.along.shape == (2, 0)
