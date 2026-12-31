"""The checks of a whole project to AISC 360-22 (flexus.app.checks): that each member gets what the
checks say of it for the forces of the frame as it leans, with its notional loads (chapter C)."""

import math
import pickle
from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest

from flexus.app import checks, design, templates
from flexus.core.model.design import Design, MemberDesign
from flexus.core.model.loads import Combination, LoadCase, MemberLoad, NodeLoad
from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef
from flexus.core.sections import catalogues, properties

from aisc_books import FT, KIP, KSI
from test_checks import MOVES, beam, in_small_portions

CODES = ("aisc-lrfd", "aisc-asd")
#: What may be used of a nominal strength: φ, or 1 / Ω.
PARTS = {"aisc-lrfd": dict(bends=0.9, shears=1.0, breaks=0.75, alpha=1.0),
         "aisc-asd": dict(bends=1 / 1.67, shears=1 / 1.5, breaks=0.5, alpha=1.6)}


def to(code, project):
    """A copy of the ``project`` that is designed to the ``code``."""
    project = deepcopy(project)
    project.set_design(replace(project.design, code=code))
    return project


@pytest.fixture(scope="module", params=CODES)
def office(request):
    project = to(request.param, templates.EXAMPLES["Office frame"]())
    return project, checks.check(project)


# ---- one member, by hand -----------------------------------------------------------------

@pytest.mark.parametrize("code", CODES)
def test_a_beam_worked_out_by_hand(code):
    """An IPE 500 of S235 with the properties of the section tables: 36 kN/m and 210 kN on 6 m,
    held from turning over at its ends alone. Nothing in it is a column, so nothing leans."""
    checked = checks.check(beam(code=code))
    found = {check.key: checked.outcome(1, check.key) for check in checked.checks}
    part, E, Fy = PARTS[code], 210e9, 235e6
    P, M, V, L = 210e3, 36e3 * 6**2 / 8, 36e3 * 3, 6.0
    A, Ix, Iy, J, Cw = 115.5e-4, 48200e-8, 2142e-8, 89.3e-8, 1249e-9
    Sx, Zx, d, tw, ho = 1928e-6, 2194e-6, 0.5, 0.0102, 0.484

    def column(inertia):
        Fe = math.pi**2 * E * inertia / A / L**2
        return part["bends"] * 0.658**(Fy / Fe) * Fy * A

    ry, rts, root = math.sqrt(Iy / A), math.sqrt(math.sqrt(Iy * Cw) / Sx), math.sqrt(E / Fy)
    Lp = 1.76 * ry * root
    j = J / (Sx * ho)
    Lr = 1.95 * rts * E / (0.7 * Fy) * math.sqrt(j + math.sqrt(j**2 + 6.76 * (0.7 * Fy / E)**2))
    assert Lp < L < Lr
    Mp = Fy * Zx
    Mn = min(1.136 * (Mp - (Mp - 0.7 * Fy * Sx) * (L - Lp) / (Lr - Lp)), Mp)
    B1 = 1 / (1 - part["alpha"] * P / (0.8 * math.pi**2 * E * Ix / L**2))
    y = P / column(Iy)
    wanted = dict(compression_strong=P / column(Ix), compression_weak=y,
                  bending_strong=M / (part["bends"] * Mp), lateral=M / (part["bends"] * Mn),
                  shear_strong=V / (part["shears"] * 0.6 * Fy * d * tw),
                  combined=y + 8 / 9 * B1 * M / (part["bends"] * Mn))
    for key, ratio in wanted.items():
        assert found[key].ratio == pytest.approx(ratio, rel=0.005), key
        assert checked.loads[found[key].k].name == "Both"
    for key in ("tension", "torsional", "bending_weak", "shear_weak"):
        assert found[key].ratio == 0
    assert checked.outcome(1).check.key == "combined"
    assert found["bending_strong"].x == pytest.approx(3.0) and found["combined"].x is None
    # It is analysed once for each combination, without notional loads.
    assert checked.leant.of.tolist() == [0, 1] and not checked.leant.along.any()
    assert checked.leant.amplified.tolist() == [1, 1] and checked.leant.stands.all()
    assert checked.unstable == []


def test_a_hanger_yields_or_breaks():
    """D2: it breaks before it yields all over where Fu is less than 1.2 Fy, and where nobody knows
    Fu, only its yielding counts."""
    project, A = beam(code="aisc-lrfd"), 115.5e-4
    project.update_node_load(2, 2, NodeLoad(fx=1050e3), 1)
    for strengths, carries in ((((None, 345e6, 450e6),), 0.9 * 345e6 * A),
                               (((None, 345e6, 400e6),), 0.75 * 400e6 * A),
                               (((None, 345e6, None),), 0.9 * 345e6 * A)):
        project = deepcopy(project)
        project.update_material("Steel", "Steel", MaterialDef(210e9, 0.3, strengths=strengths))
        found = checks.check(project).outcome(1, "tension")
        assert found.ratio == pytest.approx(1.35 * 1050e3 / carries, rel=0.005)


# ---- a frame -----------------------------------------------------------------------------

def portal(code="aisc-lrfd", wind=0.0, down=150.0, planar=True, height=15.0, spread=0.0):
    """A portal 30 ft wide in the X-Z plane, of W12x65 columns that are pinned at their feet, held
    from moving out of it at their tops, and a W21x48 beam: ``down`` kips on each column from the
    dead loads and ``spread`` kips all along it, with 1 kip/ft on the beam, and ``wind`` kips on
    one."""
    project = Project()
    project.settings.planar = planar
    project.set_design(Design(code))
    project.add_material("A992", MaterialDef(29000 * KSI, 0.3, 0.0, "A992"))
    for name in ("W12x65", "W21x48"):
        found = catalogues.lookup(name)
        project.add_section(name, SectionDef(found.shape, dict(found.params), found.size))
    for nid, (x, z) in enumerate(((0, 0), (0, height), (30, height), (30, 0)), 1):
        project.add_node(nid, (x * FT, 0, z * FT))
    # The columns bend about their strong axis: y is along Y.
    for mid, (start, end, section) in enumerate(((1, 2, "W12x65"), (4, 3, "W12x65"),
                                                 (2, 3, "W21x48")), 1):
        project.add_member(mid, MemberDef(start, end, section, "A992"))
    for foot in (1, 4):
        project.add_support(foot, (*MOVES, "rx", "rz"))
    if not planar:
        for top in (2, 3):
            project.add_support(top, ("uy",))
    project.update_load_case(1, LoadCase("Dead", "dead"))
    project.add_load_case(LoadCase("Wind", "wind"))
    for top in (2, 3) if down else ():
        project.add_node_load(top, NodeLoad(fz=-down * KIP), 1)
    project.add_member_load(3, MemberLoad(wz=-1 * KIP / FT), 1)
    if spread:
        for column in (1, 2):
            project.add_member_load(column, MemberLoad(wz=-spread * KIP / (height * FT)), 1)
    if wind:
        project.add_node_load(2, NodeLoad(fx=wind * KIP), 2)
    project.add_combination(Combination("Down", "strength", {1: 1.0}))
    if wind:
        project.add_combination(Combination("Blown", "strength", {1: 1.0, 2: 1.0}))
    return project


def by_hand(project, code, push):
    """The largest moment in a column of a portal(), by slope and deflection: with 0.8 of the
    stiffness, the columns' stability functions, and ``push`` (N) along X at the top of it. The
    load on the beam bends both columns alike, and the push both the same way."""
    alpha, E = PARTS[code]["alpha"], 0.8 * 29000 * KSI
    H, L = project.nodes[2][2], project.nodes[3][0]
    down = -project.load_cases[1].node_loads[2].fz
    w = -project.load_cases[1].member_loads[3].wz
    column, girder = (E * properties(project.sections[name]).Iy / length
                      for name, length in (("W12x65", H), ("W21x48", L)))
    P = alpha * (down + w * L / 2)
    kh = math.sqrt(P * H / column)
    r = column * kh**2 * math.tan(kh) / (math.tan(kh) - kh)  # 3 E I / H without any compression
    alike = r * (alpha * w * L**2 / 12) / (r + 2 * girder)
    # The top of a column turns by θ and goes by Δ. Its moment there is r (θ - Δ / H): with the
    # beam, which bends into an S, r (θ - Δ / H) + 6 E I / L θ = 0; and with the push, for the two
    # of them, 2 r (θ - Δ / H) + 2 P Δ = -push H.
    turn, slope = np.linalg.solve(np.array([[r + 6 * girder, -r], [2 * r, 2 * P * H - 2 * r]]),
                                  [0.0, -alpha * push * H])
    return (alike + abs(r * (turn - slope))) / alpha


def bends(checked, mid, k):
    """The moment that the check of the section of a column goes by in the ``k``-th combination."""
    terms, _ = checked.terms(mid, "bending_strong", k)
    assert terms[0].symbol == "M_{r}"
    return terms[0].value


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("wind, down, within", [(0.0, 150.0, 3e-3), (12.0, 150.0, 0.01),
                                                (-12.0, 150.0, 0.01)])
def test_a_portal_has_the_moments_of_its_lean(code, wind, down, within):
    """With notional loads of 0.002 of what presses down: to either side under loads that do only
    that, and in the wind the way that it blows (C2.2b)."""
    project = portal(code, wind, down)
    checked = checks.check(project)
    assert checked.leant.stands.all() and (checked.leant.amplified < 1.7).all()
    assert checked.leant.of.tolist() == ([0, 0, 1] if wind else [0, 0])
    assert checked.leant.along[:, :2].tolist() == [[0.002, -0.002], [0, 0]]
    notional = 0.002 * (2 * down + 30) * KIP
    assert bends(checked, 2, 0) == pytest.approx(by_hand(project, code, notional), rel=within)
    if wind:
        assert checked.leant.along[:, 2] == pytest.approx([math.copysign(0.002, wind), 0])
        leeward = 2 if wind > 0 else 1
        blown = by_hand(project, code, abs(wind) * KIP + notional)
        assert bends(checked, leeward, 1) == pytest.approx(blown, rel=within)
        first = checks.check(to("en-1993", project))  # whose forces are of the frame as drawn
        assert blown > 1.05 * abs(first.terms(leeward, "bending_y", 1)[0][0].value)


def test_a_slack_portal_in_the_wind():
    project = portal("aisc-lrfd", 12.0, down=400.0)
    checked = checks.check(project)
    assert checked.leant.stands.all() and 1.7 < checked.leant.amplified[1] < 4
    assert bends(checked, 2, 1) == pytest.approx(
        by_hand(project, "aisc-lrfd", (12 + 0.002 * 830) * KIP), rel=0.02)


@pytest.mark.parametrize("code", CODES)
def test_what_acts_along_the_columns_counts_as_much_as_half_of_it_at_their_tops(code):
    """For the notional loads and for what pushes the frame over."""
    top, spread = (checks.check(portal(code, 5.0, **how)) for how in (
        dict(down=100.0), dict(down=0.0, spread=200.0)))
    assert spread.leant.amplified == pytest.approx(top.leant.amplified, rel=1e-3)
    for k in (0, 1):
        assert bends(spread, 2, k) == pytest.approx(bends(top, 2, k), rel=2e-3)
    assert checks.check(portal(code, spread=1500.0)).unstable == [0]


def arch(code, load):
    """An arch on hinges, 80 ft long and 16 ft high, of six straight W12x65 that are held in its
    plane, with ``load`` kip/ft of its length on its joints."""
    project = portal(code)
    for mid in (3, 2, 1):
        project.delete_member(mid)
    for nid in (4, 3, 2, 1):
        project.delete_node(nid)
    for nid, at in enumerate(np.linspace(-1, 1, 7), 1):
        project.add_node(nid, (40 * at * FT, 0, 16 * (1 - at**2) * FT))
        if nid > 1:
            project.add_member(nid - 1, MemberDef(nid - 1, nid, "W12x65", "A992"))
        if nid in (1, 7):
            project.add_support(nid, (*MOVES, "rx", "rz"))
        else:
            project.add_support(nid, ("uy", "rx", "rz"))
            project.add_node_load(nid, NodeLoad(fz=-load * 80 / 6 * KIP), 1)
    return project


@pytest.mark.parametrize("code", CODES)
def test_an_arch_that_buckles_fails_whatever_its_members_carry(code):
    """One half of it goes up and the other down, under 45.4 E I / L³ for a rise of a fifth of its
    length L (Timoshenko and Gere), with nothing upright in it."""
    inertia = properties(catalogues.lookup("W12x65")).Iy
    most = 45.4 * 0.8 * 29000 * KSI * inertia / (80 * FT)**3 / PARTS[code]["alpha"] / (KIP / FT)
    for load, falls in ((0.9 * most, []), (1.1 * most, [0])):
        checked = checks.check(arch(code, load))
        assert checked.unstable == falls and checked.leant.amplified[0] > 5
        assert np.isfinite(checked.ratios).all()
    assert checked.utilisation.max() < 1  # by the forces in the arch as it was drawn


def test_columns_that_yield_in_part_have_more_of_them():
    """0.001 of the loads in place of τb (C2.3(c)), for over half of Fy A in a column. All the
    combinations have it, those with less in it too."""
    A = 19.1  # in²
    for down, more in ((0.5 * 50 * A - 20, 0), (0.5 * 50 * A, 0.001)):
        project = portal("aisc-lrfd", 12.0, down=down, height=7.0)
        project.add_combination(Combination("Light", "strength", {1: 0.5, 2: 1.0}))
        checked = checks.check(project)
        assert (checked.leant.amplified < 1.7).all()
        assert np.abs(checked.leant.along[0]) == pytest.approx([0.002 + more] * 4)


def test_a_portal_that_cannot_stand_fails_whatever_its_members_carry():
    project = portal("aisc-lrfd", 12.0, down=1200.0)
    checked = checks.check(project)
    assert sorted(checked.unstable) == [0, 1] and not checked.leant.stands.any()
    assert np.isinf(checked.leant.amplified).all()
    # It says what the frame as it was drawn has, with its notional loads.
    assert np.isfinite(checked.ratios).all() and checked.failing


def test_a_frame_in_space_is_pushed_along_y_as_well():
    flat, space = (checks.check(portal("aisc-lrfd", 12.0, planar=planar))
                   for planar in (True, False))
    assert space.leant.of.tolist() == [0, 0, 0, 0, 1]
    assert space.leant.along[:, :4].T.tolist() == [[0.002, 0], [-0.002, 0], [0, 0.002],
                                                   [0, -0.002]]
    assert space.ratios == pytest.approx(flat.ratios, rel=1e-6)


# ---- the office frame --------------------------------------------------------------------

def test_the_office_frame(office):
    project, checked = office
    lrfd = checked.code == "aisc-lrfd"
    assert len(checked.ids) == 56 and not checked.left_out and len(checked.loads) == 5
    assert checked.leant.stands.all() and len(checked.leant.of) == 11
    highest = {}
    for mid in checked.worst():
        highest.setdefault(project.members[mid].section, round(checked.outcome(mid).ratio, 2))
    assert highest == ({"W14x22": 0.90, "W18x35": 0.64, "W10x49": 0.38, "HSS5x5x1/4": 0.07} if lrfd
                       else {"W14x22": 1.35, "W18x35": 0.97, "W10x49": 0.57, "HSS5x5x1/4": 0.10})
    # A floor beam: 1.2 D + 1.6 L on its strip, 10 ft by 24, over φ Mp or Mp / Ω of 33.2 in³.
    w = 1.2 * (0.6 + 0.022) + 1.6 * 0.5
    carries = PARTS[checked.code]["bends"] * 50 * 33.2 / 12
    assert checked.outcome(16, "bending_strong").ratio == pytest.approx(w * 24**2 / 8 / carries,
                                                                        rel=0.01)


def test_the_numbers_of_every_check_lead_to_its_ratio(office):
    _, checked = office
    for mid in (*range(1, 13, 5), 16, 21, 42, 53):
        for check in checked.checks:
            outcome = checked.outcome(mid, check.key)
            terms, x = checked.terms(mid, check.key)
            assert x == outcome.x if outcome.ratio else True
            if terms:
                assert terms[-1].value == pytest.approx(outcome.ratio, rel=1e-9), check.key
            else:
                assert outcome.ratio == 0
            for k in range(len(checked.loads)):  # in another combination it is no more
                terms, _ = checked.terms(mid, check.key, k)
                assert not terms or terms[-1].value <= outcome.ratio * (1 + 1e-9)


def test_the_worst_of_a_combinations_analyses_counts(office):
    """The notional loads push the way that is the worst for each check of each member."""
    _, checked = office
    along = {checked.outcome(mid).along for mid in checked.ids}
    assert along <= {(0.002, 0), (-0.002, 0), (0, 0.002), (0, -0.002), (0, 0)} and len(along) > 3
    assert checked.each.shape == (56, 5) and checked.by.max() == 4
    assert checked.each.max(axis=1) == pytest.approx(checked.utilisation)


def test_checking_a_few_at_a_time_gives_the_same(office, monkeypatch):
    project, checked = office
    small = in_small_portions(monkeypatch, project)
    for name in ("ratios", "at", "each", "torsion"):
        assert getattr(small, name) == pytest.approx(getattr(checked, name), nan_ok=True), name
    for name in ("by", "classes", "governing"):
        assert (getattr(small, name) == getattr(checked, name)).all(), name


def test_a_copy_says_the_same(office):
    """As a job returns one."""
    _, checked = office
    copy = pickle.loads(pickle.dumps(checked))
    assert (copy.ratios == checked.ratios).all() and copy.outcome(16) == checked.outcome(16)
    assert copy.terms(16, "combined") == checked.terms(16, "combined")
    assert copy.given(16) == checked.given(16)


# ---- sections ----------------------------------------------------------------------------

@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("length", [2.0, 9.0])
def test_a_tube_on_its_side_is_checked_as_it_stands(code, length):
    """The same tube drawn upright, and drawn on its side and rolled back up. AISC names the checks
    after the strong axis and the weak one, so there is nothing to swap."""
    upright = SectionDef("box", dict(h=0.2, b=0.1, t=0.008), made="hot")
    lying = SectionDef("box", dict(h=0.1, b=0.2, t=0.008), made="hot")
    stands = checks.check(beam(upright, length, code=code))
    lies = checks.check(beam(lying, length, 90.0, code=code))
    assert stands.ratios.max() > 0.3 and lies.ratios == pytest.approx(stands.ratios)
    assert lies.outcome(1, "bending_strong").ratio > 0 == lies.outcome(1, "bending_weak").ratio
    for check in lies.checks:
        terms, _ = lies.terms(1, check.key)
        assert not terms or terms[-1].value == pytest.approx(lies.outcome(1, check.key).ratio)


def test_the_clauses_are_those_of_each_members_section():
    """A rolled I, one with a noncompact flange, girders of plates with a noncompact and a slender
    web, a rectangular tube and a round one."""
    def plates(h, tw):
        return SectionDef("i", dict(h=h, b=0.3, tw=tw, tf=0.02, r=0.0), made="welded")

    for section, *clauses in (
            ("W18x35", "E7", "F2", "F2", "G2"), ("W12x65", "E3", "F3", "F2", "G2"),
            (plates(1.0, 0.0092), "E7", "F4", "F4", "G2"),
            (plates(1.2, 0.0075), "E7", "F5", "F5", "G2"),
            (SectionDef("box", dict(h=0.2, b=0.2, t=0.0063), made="hot"), "E3", "F7", "F7", "G4"),
            (SectionDef("pipe", dict(d=0.2, t=0.006)), "E3", "F8", "F8", "G5")):
        checked = checks.check(beam(section, grade="S355", code="aisc-lrfd"))
        assert clauses == [checked.outcome(1, key).check.clause for key in (
            "compression_strong", "bending_strong", "lateral", "shear_strong")], section


def test_which_members_are_ready_is_the_same_for_every_code():
    project = beam(code="aisc-asd")
    project.add_section("Angle", SectionDef("angle", dict(h=0.1, b=0.1, t=0.01)))
    project.add_node(3, (12.0, 0, 0))
    project.add_support(3, (*MOVES, "rx"))
    project.add_member(2, MemberDef(2, 3, "Angle", "Steel"))
    checked = checks.check(project)
    assert checked.ids == [1] and checked.left_out == {2: design.SECTION}


def test_a_length_that_is_typed_counts():
    """A K of 1 over half of the length: four times Fe about y, and none over all of it held."""
    plain = checks.check(beam(code="aisc-lrfd"))
    half = beam(code="aisc-lrfd")
    half.set_member_design(1, MemberDesign(length_z=3.0))
    held = beam(code="aisc-lrfd")
    held.set_member_design(1, MemberDesign(length_z=0.0, length_lt=0.0))

    def symbols(checked):
        return {term.symbol: term.value for term in checked.terms(1, "compression_weak")[0]}

    assert symbols(checks.check(half))["F_{e}"] == pytest.approx(4 * symbols(plain)["F_{e}"])
    held = checks.check(held)
    assert held.outcome(1, "lateral").ratio == 0
    assert held.outcome(1, "compression_weak").ratio == pytest.approx(
        210e3 / (0.9 * 235e6 * 115.5e-4), rel=0.005)


@pytest.mark.parametrize("code", CODES)
def test_the_frame_leans_with_the_thinner_walls_of_its_european_tubes(code):
    """B4.2 has the design thickness wherever that of a wall comes in: in the stiffness of the frame
    too."""
    listed = catalogues.lookup("SHS 250x250x10")
    size = SectionDef(listed.shape, dict(listed.params), listed.size)
    thinner = SectionDef("box", {**listed.params, "t": 0.93 * listed.params["t"]})
    found = []
    for section in (size, thinner, replace(size, size=None)):
        project = portal(code, wind=5.0, down=100.0)
        project.add_section("Column", section)
        for mid in (1, 2):
            project.update_member(mid, mid, replace(project.members[mid], section="Column"))
        found.append(checks.check(project))
    its, wanted, whole = found
    assert its.ratios == pytest.approx(wanted.ratios, rel=1e-9)
    assert its.leant.amplified == pytest.approx(wanted.leant.amplified, rel=1e-9)
    assert its.leant.amplified.max() > 1.002 * whole.leant.amplified.max() > 1.05
    assert its.outcome(2).ratio > 1.04 * whole.outcome(2).ratio > 0


def test_a_column_of_plates_is_checked_for_twisting_however_it_is_held():
    """E4, for what is made of plates: held at its ends alone, it twists before it buckles."""
    ratios = []
    for made in ("welded", "rolled"):
        section = SectionDef("i", dict(h=0.6, b=0.76, tw=0.005, tf=0.02, r=0.0), made=made)
        project = beam(section, 12.0, code="aisc-lrfd")
        for case in (1, 2):
            project.delete_member_load(1, case)
        project.update_node_load(2, 2, NodeLoad(fx=-2e6), 1)
        checked = checks.check(project)
        ratios.append([checked.outcome(1, key).ratio for key in
                       ("torsional", "compression_weak", "combined")])
    (twists, bends, both), (never, bends_too, both_too) = ratios
    assert twists > 1.02 * bends and both == pytest.approx(twists)
    assert never == 0 and both_too == pytest.approx(bends_too)
