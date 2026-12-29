"""The combinations that EN 1990 and ASCE 7 ask for (flexus.core.combinations), against lists
worked out by hand from the codes.

EN 1990:2002+A1:2005, 6.10, 6.10a and 6.10b, 6.12b, 6.14b, 6.15b and 6.16b, with the factors of
tables A1.1 and A1.2(B); ASCE/SEI 7-22 and 7-16, 2.3.1 and 2.3.6 (LRFD) and 2.4.1 and 2.4.5
(ASD)."""

import pytest

from flexus.core import combinations as cb
from flexus.core.combinations import CODES, MAX_COMBINATIONS, Options, generate
from flexus.core.model.loads import KINDS, Combination, LoadCase
from flexus.core.model.project import ProjectError

DEAD = LoadCase("Dead", "dead")
FLOOR = LoadCase("Floor", "live", category="B")
ROOF = LoadCase("Roof", "roof_live")
SNOW = LoadCase("Snow", "snow")
RAIN = LoadCase("Rain", "rain")
WIND = LoadCase("Wind", "wind")
QUAKE = LoadCase("Quake", "earthquake")
WARM, COLD = LoadCase("Warm", "temperature"), LoadCase("Cold", "temperature")
#: The footbridge of the design: its own weight, a crowd, and wind.
BRIDGE = (LoadCase("Self-weight", "dead", self_weight=True),
          LoadCase("Crowd 5 kN/m²", "live", category="C"), WIND)


def cases(*of):
    return dict(enumerate(of, 1))


def listing(load_cases, combinations):
    """Each combination as "ULS-1: 1.35 G + 1.5 Q | 6.10 · Crowd leads"."""
    letter = cb.letters(load_cases, combinations)
    return [f"{c.name}: {cb.sum_text(c.factors, letter)} | {cb.origin(c, load_cases)}"
            for c in combinations]


def made(of, **options):
    """What Options(**options) makes of the load cases ``of``, listed."""
    load_cases = cases(*of)
    return listing(load_cases, generate(load_cases, Options(**options)).combinations)


def lines(text):
    return [line.strip() for line in text.strip().splitlines()]


def sums(listed):
    """The sums alone, of a listing."""
    return [line.split(": ")[1].split(" | ")[0] for line in listed]


# ---- the lists the design shows ------------------------------------------------------------------

def test_en_1990_for_the_footbridge():
    assert made(BRIDGE) == lines("""
        ULS-1: 1.35 G + 1.5 Q + 0.9 W | 6.10 · Crowd leads
        ULS-2: 1.35 G + 1.05 Q + 1.5 W | 6.10 · Wind leads
        ULS-3: 1.35 G + 1.5 Q | 6.10 · Crowd, no wind
        ULS-4: 1.35 G + 1.5 W | 6.10 · Wind, no crowd
        ULS-5: 1.35 G | 6.10 · Dead load alone
        ULS-6: 1 G + 1.5 Q + 0.9 W | 6.10 · Crowd leads, dead load at 1.0
        ULS-7: 1 G + 1.05 Q + 1.5 W | 6.10 · Wind leads, dead load at 1.0
        ULS-8: 1 G + 1.5 Q | 6.10 · Crowd, no wind, dead load at 1.0
        ULS-9: 1 G + 1.5 W | 6.10 · Wind, no crowd, dead load at 1.0
        ULS-10: 1 G | 6.10 · Dead load alone, at 1.0
        SLS-1: 1 G + 1 Q + 0.6 W | 6.14b · Crowd leads
        SLS-2: 1 G + 0.7 Q + 1 W | 6.14b · Wind leads
        SLS-3: 1 G + 1 Q | 6.14b · Crowd, no wind
        SLS-4: 1 G + 1 W | 6.14b · Wind, no crowd
        SLS-5: 1 G | 6.14b · Dead load alone""")


def test_aisc_lrfd_for_the_footbridge():
    assert made(BRIDGE, code="lrfd-22") == lines("""
        LRFD-1: 1.4 D | 2.3.1 (1a)
        LRFD-2: 1.2 D + 1.6 L | 2.3.1 (2a)
        LRFD-3: 1.2 D + 1 L + 1 W | 2.3.1 (4a)
        LRFD-4: 1.2 D + 1 W | 2.3.1 (4a), without live load
        LRFD-5: 0.9 D + 1 W | 2.3.1 (5a)
        SVC-1: 1 D + 1 L | D + L""")


# ---- EN 1990 -------------------------------------------------------------------------------------

def test_en_1990_with_6_10a_and_6_10b():
    """0.85 × 1.35 is 1.1475. 6.10b has no line for the dead load alone at 1.1475, which is
    between 1.35 (6.10a) and 1.0."""
    assert made((DEAD, FLOOR, WIND), code="en-6.10ab", service=False) == lines("""
        ULS-1: 1.35 G + 1.05 Q + 0.9 W | 6.10a
        ULS-2: 1.35 G + 1.05 Q | 6.10a · No wind
        ULS-3: 1.35 G + 0.9 W | 6.10a · No floor
        ULS-4: 1.35 G | 6.10a · Dead load alone
        ULS-5: 1.1475 G + 1.5 Q + 0.9 W | 6.10b · Floor leads
        ULS-6: 1.1475 G + 1.05 Q + 1.5 W | 6.10b · Wind leads
        ULS-7: 1.1475 G + 1.5 Q | 6.10b · Floor, no wind
        ULS-8: 1.1475 G + 1.5 W | 6.10b · Wind, no floor
        ULS-9: 1 G + 1.5 Q + 0.9 W | 6.10b · Floor leads, dead load at 1.0
        ULS-10: 1 G + 1.05 Q + 1.5 W | 6.10b · Wind leads, dead load at 1.0
        ULS-11: 1 G + 1.5 Q | 6.10b · Floor, no wind, dead load at 1.0
        ULS-12: 1 G + 1.5 W | 6.10b · Wind, no floor, dead load at 1.0
        ULS-13: 1 G | 6.10b · Dead load alone, at 1.0""")


def test_en_1990_frequent_and_quasi_permanent():
    """ψ1 of the leading action and ψ2 of the others (6.15b), and ψ2 of them all (6.16b): an
    office's floor has 0.5 and 0.3, wind and snow have 0.2 and 0."""
    assert made((DEAD, FLOOR, WIND, SNOW), strength=False, service=False, frequent=True,
                quasi_permanent=True) == lines("""
        SLS-1: 1 G + 0.5 Q | 6.15b · Floor leads
        SLS-2: 1 G + 0.3 Q + 0.2 W | 6.15b · Wind leads
        SLS-3: 1 G + 0.3 Q + 0.2 S | 6.15b · Snow leads
        SLS-4: 1 G + 0.2 W | 6.15b · Wind, no floor
        SLS-5: 1 G + 0.2 S | 6.15b · Snow, no floor
        SLS-6: 1 G | 6.15b · Dead load alone
        SLS-7: 1 G + 0.3 Q | 6.16b
        SLS-8: 1 G | 6.16b · Dead load alone""")


def test_en_1990_an_earthquake_acts_both_ways_with_the_quasi_permanent_loads():
    """6.12b: G + E + ψ2 Q, and no wind or snow, whose ψ2 are 0."""
    listed = made((DEAD, FLOOR, WIND, QUAKE), leave_out=False, dead_at_one=False, service=False)
    assert listed == lines("""
        ULS-1: 1.35 G + 1.5 Q + 0.9 W | 6.10 · Floor leads
        ULS-2: 1.35 G + 1.05 Q + 1.5 W | 6.10 · Wind leads
        ULS-3: 1 G + 0.3 Q + 1 E | 6.12b · Quake leads
        ULS-4: 1 G + 0.3 Q − 1 E | 6.12b · Quake leads, reversed""")


def test_wind_cases_are_taken_one_at_a_time():
    west, north = LoadCase("Wind from the west", "wind"), LoadCase("Wind from the north", "wind")
    listed = made((DEAD, FLOOR, west, north), service=False, dead_at_one=False)
    assert listed == lines("""
        ULS-1: 1.35 G + 1.5 Q + 0.9 W1 | 6.10 · Floor leads, with wind from the west
        ULS-2: 1.35 G + 1.05 Q + 1.5 W1 | 6.10 · Wind from the west leads
        ULS-3: 1.35 G + 1.5 Q + 0.9 W2 | 6.10 · Floor leads, with wind from the north
        ULS-4: 1.35 G + 1.05 Q + 1.5 W2 | 6.10 · Wind from the north leads
        ULS-5: 1.35 G + 1.5 Q | 6.10 · Floor, no wind
        ULS-6: 1.35 G + 1.5 W1 | 6.10 · Wind from the west, no floor
        ULS-7: 1.35 G + 1.5 W2 | 6.10 · Wind from the north, no floor
        ULS-8: 1.35 G | 6.10 · Dead load alone""")


@pytest.mark.parametrize("pair, options", [
    ((SNOW, LoadCase("Snow drift", "snow")), {}), ((WARM, COLD), {}),
    ((QUAKE, LoadCase("Quake Y", "earthquake")), {}),
    ((SNOW, LoadCase("Snow drift", "snow")), {"code": "lrfd-22"}),
    ((QUAKE, LoadCase("Quake Y", "earthquake")), {"code": "asd-16", "sds": 0.4}),
])
def test_snow_temperature_and_earthquake_cases_are_one_at_a_time_too(pair, options):
    combinations = generate(cases(DEAD, FLOOR, *pair), Options(**options)).combinations
    assert not any({3, 4} <= set(c.factors) for c in combinations)
    assert any(3 in c.factors for c in combinations) and any(4 in c.factors for c in combinations)


def test_live_cases_act_together_or_in_any_pattern():
    a, b = LoadCase("Bay A", "live"), LoadCase("Bay B", "live")
    assert made((DEAD, a, b), service=False, dead_at_one=False) == lines("""
        ULS-1: 1.35 G + 1.5 Q1 + 1.5 Q2 | 6.10 · Bay A and Bay B lead
        ULS-2: 1.35 G + 1.5 Q1 | 6.10 · Bay A, no bay B
        ULS-3: 1.35 G + 1.5 Q2 | 6.10 · Bay B, no bay A
        ULS-4: 1.35 G | 6.10 · Dead load alone""")
    assert sums(made((DEAD, a, b), leave_out=False)) == [
        "1.35 G + 1.5 Q1 + 1.5 Q2", "1 G + 1.5 Q1 + 1.5 Q2", "1 G + 1 Q1 + 1 Q2"]
    assert sums(made((DEAD, a, b), code="lrfd-22", service=False)) == [
        "1.4 D", "1.2 D + 1.6 L1 + 1.6 L2", "1.2 D + 1.6 L1", "1.2 D + 1.6 L2"]


def test_each_dead_case_takes_the_smaller_factor_by_itself_where_it_helps():
    """Table A1.2(B), note 3: the characteristic values of all the permanent actions from one
    source have one factor. So those of different sources needn't, and equipment on an overhang
    can lift the far support where the floor's own weight holds it down."""
    finishes = LoadCase("Finishes", "dead")
    of = (LoadCase("Dead load", "dead"), finishes, FLOOR)
    assert made(of, service=False) == lines("""
        ULS-1: 1.35 G1 + 1.35 G2 + 1.5 Q | 6.10 · Floor leads
        ULS-2: 1.35 G1 + 1.35 G2 | 6.10 · Dead load alone
        ULS-3: 1.35 G1 + 1 G2 + 1.5 Q | 6.10 · Floor leads, finishes at 1.0
        ULS-4: 1.35 G1 + 1 G2 | 6.10 · Dead load alone, finishes at 1.0
        ULS-5: 1 G1 + 1.35 G2 + 1.5 Q | 6.10 · Floor leads, dead load at 1.0
        ULS-6: 1 G1 + 1.35 G2 | 6.10 · Dead load alone, dead load at 1.0
        ULS-7: 1 G1 + 1 G2 + 1.5 Q | 6.10 · Floor leads, all dead loads at 1.0
        ULS-8: 1 G1 + 1 G2 | 6.10 · Dead load alone, at 1.0""")
    one_source = lines("""
        ULS-1: 1.35 G1 + 1.35 G2 + 1.5 Q | 6.10 · Floor leads
        ULS-2: 1.35 G1 + 1.35 G2 | 6.10 · Dead load alone
        ULS-3: 1 G1 + 1 G2 + 1.5 Q | 6.10 · Floor leads, all dead loads at 1.0
        ULS-4: 1 G1 + 1 G2 | 6.10 · Dead load alone, at 1.0""")
    assert made(of, service=False, dead_together=True) == one_source
    for together in (True, False):  # there is nothing to take together or apart
        assert made(of, service=False, dead_at_one=False,
                    dead_together=together) == one_source[:2]
        assert made(BRIDGE, dead_together=together) == made(BRIDGE)
        assert sums(made(of, strength=False, dead_together=together)) == [
            "1 G1 + 1 G2 + 1 Q", "1 G1 + 1 G2"]
    listed = made((*of[:2], LoadCase("Equipment 12 kN", "dead")), service=False)
    assert len(listed) == 8 and listed[6] == (
        "ULS-7: 1 G1 + 1 G2 + 1.35 G3 | 6.10 · Dead load alone, dead load and finishes at 1.0")


def test_two_dead_cases_with_6_10a_and_6_10b():
    assert made((DEAD, LoadCase("Finishes", "dead"), FLOOR), code="en-6.10ab",
                service=False) == lines("""
        ULS-1: 1.35 G1 + 1.35 G2 + 1.05 Q | 6.10a
        ULS-2: 1.35 G1 + 1.35 G2 | 6.10a · Dead load alone
        ULS-3: 1.35 G1 + 1 G2 + 1.05 Q | 6.10a · Finishes at 1.0
        ULS-4: 1.35 G1 + 1 G2 | 6.10a · Dead load alone, finishes at 1.0
        ULS-5: 1 G1 + 1.35 G2 + 1.05 Q | 6.10a · Dead at 1.0
        ULS-6: 1 G1 + 1.35 G2 | 6.10a · Dead load alone, dead at 1.0
        ULS-7: 1.1475 G1 + 1.1475 G2 + 1.5 Q | 6.10b · Floor leads
        ULS-8: 1.1475 G1 + 1 G2 + 1.5 Q | 6.10b · Floor leads, finishes at 1.0
        ULS-9: 1 G1 + 1.1475 G2 + 1.5 Q | 6.10b · Floor leads, dead at 1.0
        ULS-10: 1 G1 + 1 G2 + 1.5 Q | 6.10b · Floor leads, all dead loads at 1.0
        ULS-11: 1 G1 + 1 G2 | 6.10b · Dead load alone, at 1.0""")


def test_typed_psi_factors_take_the_place_of_the_recommended_ones():
    crowd = LoadCase("Crowd", "live", category="C", psi=(0.4, 0.4, 0.0))
    assert "1.35 G + 0.6 Q + 1.5 W" in sums(made((DEAD, crowd, WIND)))
    rain = LoadCase("Rain", "rain", psi=(0.5, 0.2, 0.0))
    assert "1.35 G + 1.5 Q + 0.75 R" in sums(made((DEAD, FLOOR, rain)))


# ---- ASCE 7 --------------------------------------------------------------------------------------

LRFD = """
    LRFD-1: 1.4 D | 2.3.1 (1)
    LRFD-2: 1.2 D + 1.6 L + 0.5 S | 2.3.1 (2)
    LRFD-3: 1.2 D + 1 L + 1.6 S | 2.3.1 (3)
    LRFD-4: 1.2 D + 1.6 S + 0.5 W | 2.3.1 (3)
    LRFD-5: 1.2 D + 1 L + 0.5 S + 1 W | 2.3.1 (4)
    LRFD-6: 0.9 D + 1 W | 2.3.1 (5)
    LRFD-7: 1.3 D + 1 L + 0.2 S + 1 E | 2.3.6 (6)
    LRFD-8: 1.3 D + 1 L + 0.2 S − 1 E | 2.3.6 (6), reversed
    LRFD-9: 0.8 D + 1 E | 2.3.6 (7)
    LRFD-10: 0.8 D − 1 E | 2.3.6 (7), reversed"""
ASD = """
    ASD-1: 1 D | 2.4.1 (1)
    ASD-2: 1 D + 1 L | 2.4.1 (2)
    ASD-3: 1 D + 1 S | 2.4.1 (3)
    ASD-4: 1 D + 0.75 L + 0.75 S | 2.4.1 (4)
    ASD-5: 1 D + 0.6 W | 2.4.1 (5)
    ASD-6: 1 D + 0.75 L + 0.75 S + 0.45 W | 2.4.1 (6)
    ASD-7: 0.6 D + 0.6 W | 2.4.1 (7)
    ASD-8: 1.07 D + 0.7 E | 2.4.5 (8)
    ASD-9: 1.07 D − 0.7 E | 2.4.5 (8), reversed
    ASD-10: 1.0525 D + 0.75 L + 0.75 S + 0.525 E | 2.4.5 (9)
    ASD-11: 1.0525 D + 0.75 L + 0.75 S − 0.525 E | 2.4.5 (9), reversed
    ASD-12: 0.53 D + 0.7 E | 2.4.5 (10)
    ASD-13: 0.53 D − 0.7 E | 2.4.5 (10), reversed"""
#: ASCE 7-22's snow loads are for strength, and its factors for snow smaller to match.
NEW_SNOW = {"lrfd": {"1.6 S": "1 S", "0.5 S": "0.3 S", "0.2 S": "0.15 S"},
            "asd": {"1 D + 1 S": "1 D + 0.7 S", "0.75 S + 0.525": "0.1 S + 0.525",
                    "0.75 S − 0.525": "0.1 S − 0.525", "0.75 S": "0.525 S"}}


@pytest.mark.parametrize("edition", ["16", "22"])
@pytest.mark.parametrize("method, wanted", [("lrfd", LRFD), ("asd", ASD)])
def test_asce_7_with_a_floor_snow_wind_and_an_earthquake(method, wanted, edition):
    """With S_DS = 0.5 the earthquake's vertical part is 0.1 D."""
    if edition == "22":
        for old, new in NEW_SNOW[method].items():
            wanted = wanted.replace(old, new)
        for number in range(1, 8):
            wanted = wanted.replace(f".1 ({number})", f".1 ({number}a)")
    assert made((DEAD, FLOOR, SNOW, WIND, QUAKE), code=f"{method}-{edition}", sds=0.5,
                leave_out=False, service=False) == lines(wanted)


@pytest.mark.parametrize("edition, snow", [("16", ("0.5", "1.6", "0.5")),
                                           ("22", ("0.3", "1", "0.3"))])
def test_lrfd_leaves_loads_out_where_they_help(edition, snow):
    beside, leading, with_wind = snow
    assert sums(made((DEAD, FLOOR, SNOW, WIND), code=f"lrfd-{edition}", service=False)) == [
        "1.4 D",
        f"1.2 D + 1.6 L + {beside} S", "1.2 D + 1.6 L",
        f"1.2 D + 1 L + {leading} S", f"1.2 D + {leading} S",
        f"1.2 D + {leading} S + 0.5 W",  # and 1.2 D + 0.5 W can't govern
        f"1.2 D + 1 L + {with_wind} S + 1 W", "1.2 D + 1 L + 1 W",
        f"1.2 D + {with_wind} S + 1 W", "1.2 D + 1 W",
        "0.9 D + 1 W"]


def test_one_of_the_roof_loads_acts_at_a_time():
    everything = (DEAD, FLOOR, ROOF, SNOW, RAIN, WIND)
    listed = sums(made(everything, code="lrfd-22", service=False, leave_out=False))
    assert listed == [
        "1.4 D",
        "1.2 D + 1.6 L + 0.5 Lr", "1.2 D + 1.6 L + 0.3 S", "1.2 D + 1.6 L + 0.5 R",
        "1.2 D + 1 L + 1.6 Lr", "1.2 D + 1 L + 1 S", "1.2 D + 1 L + 1.6 R",
        "1.2 D + 1.6 Lr + 0.5 W", "1.2 D + 1 S + 0.5 W", "1.2 D + 1.6 R + 0.5 W",
        "1.2 D + 1 L + 0.5 Lr + 1 W", "1.2 D + 1 L + 0.3 S + 1 W", "1.2 D + 1 L + 0.5 R + 1 W",
        "0.9 D + 1 W"]
    listed = sums(made(everything, code="asd-22", service=False, leave_out=False))
    assert listed == [
        "1 D", "1 D + 1 L", "1 D + 1 Lr", "1 D + 0.7 S", "1 D + 1 R",
        "1 D + 0.75 L + 0.75 Lr", "1 D + 0.75 L + 0.525 S", "1 D + 0.75 L + 0.75 R",
        "1 D + 0.6 W",
        "1 D + 0.75 L + 0.75 Lr + 0.45 W", "1 D + 0.75 L + 0.525 S + 0.45 W",
        "1 D + 0.75 L + 0.75 R + 0.45 W",
        "0.6 D + 0.6 W"]


def test_the_roof_live_cases_act_together_or_in_any_pattern():
    """The load on one bay of a roof can lift the next, as a floor's can."""
    a, b = LoadCase("Bay A", "roof_live"), LoadCase("Bay B", "roof_live")
    assert made((DEAD, a, b, SNOW, WIND), code="lrfd-16", service=False) == lines("""
        LRFD-1: 1.4 D | 2.3.1 (1)
        LRFD-2: 1.2 D + 1.6 Lr1 + 1.6 Lr2 | 2.3.1 (3)
        LRFD-3: 1.2 D + 1.6 Lr1 | 2.3.1 (3), without bay B
        LRFD-4: 1.2 D + 1.6 Lr2 | 2.3.1 (3), without bay A
        LRFD-5: 1.2 D + 1.6 S | 2.3.1 (3)
        LRFD-6: 1.2 D + 1.6 Lr1 + 1.6 Lr2 + 0.5 W | 2.3.1 (3)
        LRFD-7: 1.2 D + 1.6 Lr1 + 0.5 W | 2.3.1 (3), without bay B
        LRFD-8: 1.2 D + 1.6 Lr2 + 0.5 W | 2.3.1 (3), without bay A
        LRFD-9: 1.2 D + 1.6 S + 0.5 W | 2.3.1 (3)
        LRFD-10: 1.2 D + 0.5 Lr1 + 0.5 Lr2 + 1 W | 2.3.1 (4)
        LRFD-11: 1.2 D + 0.5 Lr1 + 1 W | 2.3.1 (4), without bay B
        LRFD-12: 1.2 D + 0.5 Lr2 + 1 W | 2.3.1 (4), without bay A
        LRFD-13: 1.2 D + 0.5 S + 1 W | 2.3.1 (4)
        LRFD-14: 1.2 D + 1 W | 2.3.1 (4), without roof live load or snow
        LRFD-15: 0.9 D + 1 W | 2.3.1 (5)""")
    assert sums(made((DEAD, a, b), code="asd-22", service=False)) == [
        "1 D", "1 D + 1 Lr1 + 1 Lr2", "1 D + 1 Lr1", "1 D + 1 Lr2"]
    whole = sums(made((DEAD, a, b, WIND), code="asd-22", leave_out=False, service=False))
    assert whole == ["1 D", "1 D + 1 Lr1 + 1 Lr2", "1 D + 0.6 W",
                     "1 D + 0.75 Lr1 + 0.75 Lr2 + 0.45 W", "0.6 D + 0.6 W"]


def test_the_american_service_combinations_leave_live_cases_out_too():
    a, b = LoadCase("Bay A", "live"), LoadCase("Bay B", "live")
    options = {"code": "lrfd-22", "strength": False}
    assert made((DEAD, a, b, WIND), **options) == lines("""
        SVC-1: 1 D + 1 L1 + 1 L2 | D + L
        SVC-2: 1 D + 1 L1 | D + L, without bay B
        SVC-3: 1 D + 1 L2 | D + L, without bay A""")
    assert sums(made((DEAD, a, b), leave_out=False, **options)) == ["1 D + 1 L1 + 1 L2"]
    assert made((DEAD, WIND), **options) == ["SVC-1: 1 D | D"]


def test_half_the_live_load_with_wind_snow_and_an_earthquake_in_lrfd():
    """Exception 1 of 2.3.1: combination 2 still has 1.6 L."""
    options = {"service": False, "leave_out": False, "sds": 0.0, "half_live": True}
    everything = (DEAD, FLOOR, SNOW, WIND, QUAKE)
    listed = sums(made(everything, code="lrfd-22", **options))
    assert listed == ["1.4 D", "1.2 D + 1.6 L + 0.3 S", "1.2 D + 0.5 L + 1 S",
                      "1.2 D + 1 S + 0.5 W", "1.2 D + 0.5 L + 0.3 S + 1 W", "0.9 D + 1 W",
                      "1.2 D + 0.5 L + 0.15 S + 1 E", "1.2 D + 0.5 L + 0.15 S − 1 E",
                      "0.9 D + 1 E", "0.9 D − 1 E"]
    whole = made(everything, code="asd-22", **{**options, "half_live": False})
    assert made(everything, code="asd-22", **options) == whole  # ASD has no such exception


def test_an_earthquakes_dead_load_adds_up_where_there_are_two_dead_cases():
    cladding = LoadCase("Cladding", "dead")
    assert sums(made((DEAD, cladding, QUAKE), code="lrfd-16", sds=1.0, service=False)) == [
        "1.4 D1 + 1.4 D2", "1.4 D1 + 1.4 D2 + 1 E", "1.4 D1 + 1.4 D2 − 1 E",
        "0.7 D1 + 0.7 D2 + 1 E", "0.7 D1 + 0.7 D2 − 1 E"]


# ---- what goes for every code --------------------------------------------------------------------

@pytest.mark.parametrize("code", CODES)
def test_a_load_case_that_is_in_no_combination_is_named_with_the_reason(code):
    load_cases = cases(DEAD, RAIN, WARM, LoadCase("Odd", "other"), QUAKE, LoadCase(
        "Empty", "live"))
    combinations, left_out = generate(load_cases, Options(code))
    european = code.startswith("en")
    assert list(left_out) == ([2, 4] if european else [3, 4, 5])
    assert "Choose its type" in left_out[4]
    if european:
        assert "no ψ factors" in left_out[2]
    else:
        assert "no factors for temperature" in left_out[3] and "Give S_DS" in left_out[5]
    used = {lid for c in combinations for lid in c.factors}
    assert used == set(load_cases) - set(left_out)


@pytest.mark.parametrize("code", CODES)
def test_every_combination_is_sound_and_none_repeats(code):
    everything = cases(DEAD, FLOOR, LoadCase("Bay B", "live", category="E"), ROOF, SNOW, WIND,
                       LoadCase("Wind 2", "wind"), RAIN, QUAKE)
    everything[8] = LoadCase("Rain", "rain", psi=(0.5, 0.2, 0.0))
    combinations = generate(everything, Options(code, sds=0.8)).combinations
    assert 30 < len(combinations) <= MAX_COMBINATIONS
    names = [c.name for c in combinations]
    assert len(set(names)) == len(names)
    for purpose in ("strength", "service"):
        of = [c for c in combinations if c.purpose == purpose]
        assert len({frozenset(c.factors.items()) for c in of}) == len(of)
    for c in combinations:
        c.check()
        assert c.generated and c.code == code and c.rule
        assert not {6, 7} <= set(c.factors)
        assert not set(c.without) & set(c.factors) and set(c.leads) <= set(c.factors)
        assert 0 < c.factors[1] <= 1.6 and all(abs(f) <= 1.6 for f in c.factors.values())
        if not code.startswith("en"):
            assert len({4, 5, 8} & set(c.factors)) <= 1


def test_a_combination_that_cant_govern_is_left_out():
    """1.2 D + 0.5 W lies between 1.2 D + 1.0 W and 1.2 D, with nothing else different; and
    every one that is left out does, in one load's factor, between two that are listed."""
    listed = sums(made((DEAD, SNOW, WIND), code="lrfd-22", service=False))
    assert "1.2 D + 1 S + 0.5 W" in listed and "1.2 D + 0.5 W" not in listed
    assert "1.2 D + 0.3 S + 1 W" in listed and "1.2 D + 1 W" in listed


def test_names_go_past_those_that_are_taken():
    combinations = generate(cases(DEAD, FLOOR), Options(dead_at_one=False),
                            taken=["uls-1", "SLS-2"]).combinations
    assert [c.name for c in combinations] == ["ULS-2", "ULS-3", "SLS-1", "SLS-3"]


def test_only_what_is_asked_for_is_made():
    load_cases = cases(DEAD, FLOOR)
    for code in CODES:
        options = {"code": code, "strength": False}
        assert {c.purpose for c in generate(load_cases, Options(**options)).combinations} == {
            "service"}
        nothing = Options(**options, service=False)
        assert generate(load_cases, nothing).combinations == []
    assert generate({}, Options()).combinations == []
    assert sums(made((FLOOR, WIND), service=False)) == ["1.5 Q + 0.9 W", "1.05 Q + 1.5 W",
                                                        "1.5 Q", "1.5 W"]


def test_too_many_combinations_are_refused_quickly_with_what_to_do():
    many = cases(DEAD, *(LoadCase(f"Bay {n}", "live") for n in range(12)))
    for code in CODES:
        with pytest.raises(ProjectError, match="1,000 combinations. Don't leave loads out"):
            generate(many, Options(code))
        assert len(generate(many, Options(code, leave_out=False)).combinations) < 10
    winds = cases(DEAD, FLOOR, *(LoadCase(f"Wind {n}", "wind") for n in range(400)))
    with pytest.raises(ProjectError, match="more than 1,000"):
        generate(winds, Options())
    parts = cases(*(LoadCase(f"Part {n}", "dead") for n in range(11)))
    with pytest.raises(ProjectError, match=r"1,000 combinations\. Take the dead load cases "
                                           "together, don't leave loads out where they help, or"):
        generate(parts, Options())
    with pytest.raises(ProjectError, match=r"Take the dead load cases together, or put loads"):
        generate(parts, Options(leave_out=False))
    assert len(generate(parts, Options(dead_together=True)).combinations) == 3
    assert len(generate(parts, Options(strength=False)).combinations) == 1


@pytest.mark.parametrize("options, words", [
    ({"code": "aci"}, "The code must be one of en-6.10"),
    ({"strength": 1}, "strength must be true or false"),
    ({"sds": -0.1}, "S_DS can't be negative"), ({"sds": "x"}, "S_DS must be a number"),
    ({"sds": "0.5"}, "S_DS must be a number"), ({"sds": True}, "S_DS must be a number"),
    ({"dead_together": None}, "dead_together must be true or false"),
])
def test_options_that_are_wrong_are_refused(options, words):
    with pytest.raises(ProjectError, match=words):
        generate(cases(DEAD), Options(**options))


# ---- saying what they are ------------------------------------------------------------------------

def test_letters_and_sums():
    load_cases = cases(*(LoadCase(name, name) for name in KINDS))
    assert "".join(cb.letters(load_cases).values()) == "GQQrSRWETF"
    american = [Combination("LRFD-1", "strength", {1: 1.4}, "lrfd-22", "2.3.1 (1a)")]
    assert "".join(cb.letters(load_cases, american).values()) == "DLLrSRWETF"
    letter = {1: "G", 2: "Q", 3: "W"}
    assert cb.sum_text({3: -0.9, 1: 1.35, 2: 1 / 3}, letter) == "1.35 G + 0.333333 Q − 0.9 W"
    assert cb.sum_text({1: -1.0}, letter) == "−1 G" and cb.sum_text({}, letter) == ""


def test_a_typed_combination_says_so_and_nothing_more():
    typed = Combination("Mine", "strength", {1: 1.35, 2: 1.5})
    assert cb.origin(typed, cases(DEAD, FLOOR)) == "Typed" and cb.why(typed, cases(DEAD)) == ""


def test_what_a_combination_says_goes_by_the_names_the_load_cases_have_now():
    load_cases = cases(*BRIDGE)
    combination = generate(load_cases, Options()).combinations[3]
    load_cases[2] = LoadCase("LL deck", "live", category="C")
    load_cases[3] = LoadCase("Gusts", "wind")
    assert cb.origin(combination, load_cases) == "6.10 · Gusts, no LL deck"
    del load_cases[2]
    assert cb.origin(combination, load_cases) == "6.10 · Gusts leads"
