"""The checks of a whole project to AISC 360-22 (flexus.app.checks): that each member gets what the
checks say of it for the forces of the frame as it leans, with its notional loads (chapter C)."""

import math
import pickle
from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest
import scipy.optimize

from flexus.app import checks, design, templates
from flexus.core.design import aisc360
from flexus.core.design.aisc360.analysis import Notional
from flexus.core.model.design import Design, MemberDesign
from flexus.core.model.loads import Combination, LoadCase, MemberLoad, NodeLoad
from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef
from flexus.core.sections import catalogues, properties
from flexus.fea.analyses.second_order import SecondOrder
from flexus.fea.mesh import build_mesh

from aisc_books import FT, KIP, KSI
from large_moves import Plane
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
    # Under P it bows, which adds to its moment and to what goes across it at its ends.
    squeezed = part["alpha"] * P / (0.8 * E * Ix)
    B1, turns = 1 / (1 - squeezed * L**2 / math.pi**2), math.sqrt(squeezed) * L / 2
    y = P / column(Iy)
    wanted = dict(compression_strong=P / column(Ix), compression_weak=y,
                  bending_strong=M / (part["bends"] * Mp), lateral=M / (part["bends"] * Mn),
                  shear_strong=V * math.tan(turns) / turns / (part["shears"] * 0.6 * Fy * d * tw),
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


def by_hand(project, code, push, left=1.0):
    """The largest moment in a column of a portal(), by slope and deflection: with 0.8 of the
    stiffness, the columns' stability functions, and ``push`` (N) along X at the top of it. The
    load on the beam bends both columns alike, and the push both the same way. The columns have
    the part ``left`` of that stiffness."""
    alpha, E = PARTS[code]["alpha"], 0.8 * 29000 * KSI
    H, L = project.nodes[2][2], project.nodes[3][0]
    down = -project.load_cases[1].node_loads[2].fz
    w = -project.load_cases[1].member_loads[3].wz
    column, girder = (E * properties(project.sections[name]).Iy / length
                      for name, length in (("W12x65", H), ("W21x48", L)))
    column *= left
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


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("part, left", [(0.45, 1.0), (0.6, 0.96), (0.75, 0.75)])
def test_columns_that_yield_in_part_are_softer(code, part, left):
    """By τb, 4 part (1 - part) for the part of Fy A that is in them (C2.3(b)), beside the 0.8 that
    all of the frame has. How far it leans goes by that too."""
    yields = 50 * KSI * properties(catalogues.lookup("W12x65")).A / PARTS[code]["alpha"]
    down = part * yields / KIP - 15
    project = portal(code, down=down, height=7.0)
    checked = checks.check(project)
    push = 0.002 * (2 * down + 30) * KIP
    assert checked.leant.stands.all()
    assert bends(checked, 2, 0) == pytest.approx(by_hand(project, code, push, left), rel=6e-3)
    more = 1 / (1 - 1 / buckles(project, code, left))
    assert checked.leant.amplified[0] == pytest.approx(more, rel=2e-3)


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("down", [150.0, 250.0])
def test_a_typed_length_does_not_keep_the_frame_from_leaning(code, down):
    """A clear height is a little shorter than the member. The column is checked over that, but the
    frame leans with all of it."""
    project = portal(code, down=down)
    as_it_is = checks.check(project)
    for part in (0.98, 0.5):
        typed = deepcopy(project)
        for mid in (1, 2):
            typed.set_member_design(mid, MemberDesign(length_y=part * 15 * FT))
        checked = checks.check(typed)
        assert checked.leant.amplified == pytest.approx(as_it_is.leant.amplified)
        for mid in (1, 2):
            assert bends(checked, mid, 0) == pytest.approx(bends(as_it_is, mid, 0), rel=1e-6)
            assert checked.outcome(mid, "compression_strong").ratio < as_it_is.outcome(
                mid, "compression_strong").ratio


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("part", [0.45, 0.75])
def test_columns_that_are_not_checked_yield_in_part_too(code, part):
    """Nobody knows how slender the parts of a section are of which only its properties are typed,
    so its members aren't checked. They lean all the same, and the beam on them has the same to
    carry as on columns that are."""
    project = portal(code, height=7.0, down=part * 50 * KSI * properties(
        catalogues.lookup("W12x65")).A / PARTS[code]["alpha"] / KIP - 15)
    wanted = checks.check(project)
    of = properties(catalogues.lookup("W12x65"))
    project.add_section("Typed", SectionDef("general", dict(A=of.A, Iy=of.Iy, Iz=of.Iz, J=of.It)))
    for mid in (1, 2):
        project.update_member(mid, mid, replace(project.members[mid], section="Typed"))
    checked = checks.check(project)
    assert checked.ids == [3] and set(checked.left_out.values()) == {design.SECTION}
    assert checked.leant.amplified == pytest.approx(wanted.leant.amplified, rel=1e-6)
    assert checked.utilisation[0] == pytest.approx(wanted.utilisation[2], rel=1e-5)
    # So do those of steel whose strength nobody knows, but what there is of it to yield is
    # anyone's guess: they keep all of their stiffness.
    project.add_material("Plain", replace(project.materials["A992"], grade=""))
    for mid in (1, 2):
        project.update_member(mid, mid, replace(project.members[mid], material="Plain"))
    stiff = checks.check(project).leant.amplified
    assert stiff == pytest.approx(wanted.leant.amplified, rel=1e-6) if part < 0.5 else (
        stiff[0] < 0.99 * wanted.leant.amplified[0])


def gable(code, load):
    """A gable frame 60 ft wide and 20 ft high at its eaves, built in at its feet: W14x90 columns,
    rafters of W12x26 up to its ridge, each in three pieces, with ``load`` kips on each of their
    joints, and a W8x31 tie between the eaves."""
    project = Project()
    project.settings.planar = True
    project.set_design(Design(code))
    project.add_material("A992", MaterialDef(29000 * KSI, 0.3, 0.0, "A992"))
    for name in ("W14x90", "W12x26", "W8x31"):
        project.add_section(name, catalogues.lookup(name))
    spots = [(0, 0), *((10 * k, 30 - 10 * abs(k / 3 - 1)) for k in range(7)), (60, 0)]
    for nid, (x, z) in enumerate(spots, 1):
        project.add_node(nid, (x * FT, 0, z * FT))
        if nid > 1:
            section = "W14x90" if nid in (2, 9) else "W12x26"
            project.add_member(nid - 1, MemberDef(nid - 1, nid, section, "A992"))
        if 2 < nid < 8:
            project.add_node_load(nid, NodeLoad(fz=-load * KIP), 1)
    project.add_member(9, MemberDef(2, 8, "W8x31", "A992", releases="both"))
    for foot in (1, 9):
        project.add_support(foot, (*MOVES, "rx", "ry", "rz"))
    project.add_combination(Combination("Down", "strength", {1: 1.0}))
    return project


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("load, stands", [(40.0, True), (60.0, False)])
def test_members_whose_lengths_need_a_look_yield_in_part_too(code, load, stands):
    """A rafter that nothing holds all the way up would be too slender for a column, so a person is
    asked what its lengths are, and it isn't checked until then. Whether it is changes nothing of
    how the frame leans, nor whether it stands."""
    project = gable(code, load / PARTS[code]["alpha"])
    checked = checks.check(project)
    assert checked.left_out == dict.fromkeys(range(2, 8), design.LENGTH)
    for mid in checked.left_out:
        long = math.dist(project.nodes[mid], project.nodes[mid + 1])
        project.set_member_design(mid, MemberDesign(length_y=long, length_z=long, length_lt=long))
    wanted = checks.check(project)
    assert not wanted.left_out
    assert checked.leant.stands.all() == wanted.leant.stands.all() == stands
    assert checked.leant.amplified == pytest.approx(wanted.leant.amplified, rel=1e-9)
    rows = [wanted.ids.index(mid) for mid in checked.ids]
    assert checked.ratios == pytest.approx(wanted.ratios[rows], rel=1e-6, abs=1e-9)
    # It would stand in either case if nothing in it yielded.
    project.update_material("A992", "A992", STRONG)
    assert checks.check(project).leant.stands.all()


def test_a_slack_portal_in_the_wind():
    project = portal("aisc-lrfd", 12.0, down=400.0)
    checked = checks.check(project)
    assert checked.leant.stands.all() and 1.7 < checked.leant.amplified[1] < 4
    assert bends(checked, 2, 1) == pytest.approx(
        by_hand(project, "aisc-lrfd", (12 + 0.002 * 830) * KIP), rel=0.02)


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


def stands(project, times):
    """Whether its frame does, under so many times its dead loads."""
    project = deepcopy(project)
    project.update_combination(1, Combination("Down", "strength", {1: float(times)}))
    return bool(checks.check(project).leant.stands[0])


#: Steel so strong that nothing yields.
STRONG = MaterialDef(29000 * KSI, 0.3, 0.0, strengths=((None, 5000 * KSI, 6000 * KSI),))


def buckles(project, code, columns=1.0):
    """How many times its loads it takes for a portal() to buckle with 0.8 of its stiffness, and its
    columns with a part of that: by an analysis of its buckling with every member in eight."""
    project = deepcopy(project)
    project.add_material("Softer", replace(project.materials["A992"], E=columns * 29000 * KSI))
    for mid in (1, 2):
        project.update_member(mid, mid, replace(project.members[mid], material="Softer"))
    model = build_mesh(project, {1: 1.0}, count=8).model
    return 0.8 / PARTS[code]["alpha"] * model.solve_buckling(1).load_factors[0]


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("down, spread", [(100.0, 0.0), (0.0, 100.0)])
def test_a_portal_stands_up_to_what_buckles_it(code, down, spread):
    """With 0.8 of its stiffness (C2.3), whether its loads come in at the tops of its columns or all
    along them. It leans so far by then that its one column has more to carry than its other."""
    project = portal(code, down=down, spread=spread)
    project.update_material("A992", "A992", STRONG)
    most = buckles(project, code)
    assert stands(project, 0.96 * most) and not stands(project, 1.01 * most)


@pytest.mark.parametrize("code", CODES)
def test_a_portal_whose_columns_yield_in_part_falls_sooner(code):
    """Under what buckles it with columns that have as much of their stiffness left as their part
    of the same loads leaves them: 0.93 of what does otherwise."""
    project = portal(code, down=100.0)
    yields = 50 * KSI * properties(project.sections["W12x65"]).A / PARTS[code]["alpha"]

    def falls(times):
        part = times * 115 * KIP / yields
        return times > buckles(project, code, min(1.0, 4 * part * (1 - part)))

    most = scipy.optimize.brentq(lambda times: falls(times) - 0.5, 0.1, buckles(project, code),
                                 xtol=1e-3)
    assert most == pytest.approx(0.93 * buckles(project, code), rel=0.01)
    assert stands(project, 0.93 * most) and not stands(project, 1.01 * most)


@pytest.mark.parametrize("code", CODES)
def test_an_arch_yields_in_part_as_columns_do(code):
    """τb isn't for columns alone (C2.3(b)). This one, shorter and stockier than the last, falls at
    1.68 times its loads, and one of steel that doesn't yield at 2.66 times."""
    project = arch(code, 8.0 / PARTS[code]["alpha"])
    for nid, (x, y, z) in list(project.nodes.items()):
        project.update_node(nid, nid, (0.6 * x, y, 0.6 * z))
    strong = deepcopy(project)
    strong.update_material("A992", "A992", STRONG)
    assert stands(project, 1.6) and not stands(project, 1.8)
    assert stands(strong, 2.5) and not stands(strong, 2.8)


@pytest.mark.parametrize("code", CODES)
def test_a_flat_arch_stands_until_it_snaps_through(code):
    """One that rises 1 in 20 gets flatter as it is squeezed, long before its loads would buckle it
    as it was drawn: by a solver for large moves, which shares nothing with the checks."""
    project = arch(code, 1.0)
    for nid, (x, y, z) in list(project.nodes.items()):
        project.update_node(nid, nid, (x, y, z / 4))
    part = 0.8 / PARTS[code]["alpha"]
    snaps = part * Plane(build_mesh(project, {1: 1.0}, count=1).model).limit(step=0.05)
    drawn = build_mesh(project, {1: 1.0}, count=4).model.solve_buckling(1).load_factors[0]
    assert stands(project, 0.98 * snaps) and snaps < 0.92 * part * drawn
    # Nor does it once it hangs upside down, where it would carry any load.
    assert not any(stands(project, times * snaps) for times in (1.02, 1.3, 1.8, 3.0))


def column(code, *designs, section="W21x48", length=20.0, load=0.0, foot=(), top=()):
    """An upright column in space in as many equal pieces as there are ``designs`` (MemberDesigns),
    of ``length`` ft, with ``load`` kips down on it, held at its foot and at its top from going
    sideways, and by ``foot`` and ``top`` besides."""
    project, pieces = Project(), len(designs)
    project.set_design(Design(code))
    project.add_material("A992", MaterialDef(29000 * KSI, 0.3, 0.0, "A992"))
    found = catalogues.lookup(section)
    project.add_section("Column", SectionDef(found.shape, dict(found.params), found.size))
    for nid in range(1, pieces + 2):
        project.add_node(nid, (0, 0, length * FT * (nid - 1) / pieces))
    for mid, its in enumerate(designs, 1):
        project.add_member(mid, MemberDef(mid, mid + 1, "Column", "A992"))
        project.set_member_design(mid, its)
    project.add_support(1, (*MOVES, "rz", *foot))
    project.add_support(pieces + 1, ("ux", "uy", *top))
    project.add_node_load(pieces + 1, NodeLoad(fz=-load * KIP), 1)
    project.add_combination(Combination("Down", "strength", {1: 1.0}))
    return project


@pytest.mark.parametrize("code", CODES)
def test_a_column_in_two_pieces_stands_as_one_in_one_piece_does(code):
    """Nothing but its own stiffness against twisting holds the node in its middle from turning
    about the column, which would let it go at a quarter of what buckles it. The warping of its
    flanges holds it too, which the elements know nothing of, and E3 and E4 have what it
    carries."""
    load = 300.0 / PARTS[code]["alpha"]
    whole, halves = (checks.check(column(code, *[MemberDesign()] * pieces, length=12.0, load=load,
                                         top=("rz",))) for pieces in (1, 2))
    assert whole.unstable == [] == halves.unstable
    assert halves.outcome(1, "compression_weak").ratio == pytest.approx(
        whole.outcome(1, "compression_weak").ratio, rel=1e-6)


@pytest.mark.parametrize("code", CODES)
def test_what_holds_a_member_between_its_ends_holds_it_in_the_frame_too(code):
    """Its foot can't turn, so it would buckle about its weak axis at 2.05 times its Euler load.
    Whoever types half its length for that knows of something that holds its middle."""
    inertia = properties(catalogues.lookup("W21x48")).Iz
    most = 0.8 / PARTS[code]["alpha"] * 2.0457 * math.pi**2 * 29000 * KSI * inertia / (
        20 * FT)**2 / KIP
    half = MemberDesign(length_z=10 * FT, length_lt=10 * FT)
    for typed, times, falls in ((MemberDesign(), 0.98, []), (MemberDesign(), 1.02, [0]),
                                (half, 1.2, [])):
        checked = checks.check(column(code, typed, load=times * most, foot=("rx", "ry")))
        assert checked.unstable == falls, times
    assert 0.8 < checked.outcome(1).ratio < 1  # and it passes over those 10 ft


@pytest.mark.parametrize("code", CODES)
def test_a_post_that_the_wind_lifts(code):
    """What it is pulled by holds it back as it leans: H tanh(kL) / k at its foot, where the whole
    of H goes across it. Its notional load is of the dead load alone, and pushes with the wind."""
    project = column(code, MemberDesign(), section="W12x65", load=20.0, foot=("rx", "ry"))
    project.delete_support(2)
    project.add_load_case(LoadCase("Wind", "wind"))
    project.add_node_load(2, NodeLoad(fx=2 * KIP, fz=120 * KIP), 2)
    project.update_combination(1, Combination("Lifted", "strength", {1: 1.0, 2: 1.0}))
    checked = checks.check(project)
    assert checked.leant.along.tolist() == [[0.002], [0]] and checked.unstable == []
    inertia, alpha = properties(project.sections["Column"]), PARTS[code]["alpha"]
    H, L = (2 + 0.002 * 20) * KIP, 20 * FT
    acts = {name: checked.terms(1, name)[0][0] for name in ("bending_strong", "bending_weak",
                                                            "shear_strong", "shear_weak")}
    # The way that it leans is along its weak axis or its strong one, as it is drawn.
    strong = acts["bending_strong"].value > acts["bending_weak"].value
    bends = 29000 * KSI * (inertia.Iy if strong else inertia.Iz)
    k = math.sqrt(alpha * 100 * KIP / (0.8 * bends))
    way = "strong" if strong else "weak"
    assert acts[f"bending_{way}"].value == pytest.approx(H * math.tanh(k * L) / k, rel=2e-3)
    assert acts[f"shear_{way}"].value == pytest.approx(H, rel=2e-3)


@pytest.mark.parametrize("code", [*CODES, "en-1993"])
def test_a_beam_that_is_built_in_at_both_ends_is_checked(code):
    """No node of it can move."""
    project = beam(code=code)
    for nid in (1, 2):
        project.update_support(nid, nid, (*MOVES, "rx", "ry", "rz"))
    checked = checks.check(project)
    assert checked.unstable == [] and 0.1 < checked.utilisation[0] < 1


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


@pytest.mark.parametrize("code", CODES)
def test_a_post_that_is_weak_across_the_wind(code):
    """The notional loads push along the wind, and across it and halfway between as well once the
    post leans more than 1.7 times as far for being pushed on (C2.2b(b) and (d))."""
    for down, ways in ((20.0, 1), (100.0, 8)):
        project = column(code, MemberDesign(), section="W12x65", foot=("rx", "ry"),
                         load=down / PARTS[code]["alpha"])
        project.delete_support(2)
        project.add_load_case(LoadCase("Wind", "wind"))
        project.update_combination(1, Combination("Blown", "strength", {1: 1.0, 2: 1.0}))
        inertia, L = properties(project.sections["Column"]), 20 * FT
        P, k = down * KIP, math.sqrt(down * KIP / (0.8 * 29000 * KSI * inertia.Iz))
        weak = 0.002 * P * math.tan(k * L) / k / PARTS[code]["alpha"]
        for wind in (NodeLoad(fx=2 * KIP), NodeLoad(fy=2 * KIP)):
            blown = deepcopy(project)
            blown.add_node_load(2, wind, 2)
            checked = checks.check(blown)
            assert checked.leant.stands.all() and len(checked.leant.of) == ways
            bent = checked.terms(1, "bending_weak")[0][0].value
            assert ways == 1 or bent > 0.999 * weak


def hall(turn=0.0):
    """Two portals of W12x65 and W21x48, 24 ft wide and 14 ft high, 20 ft from each other with
    W16x26 between them, all turned by ``turn`` degrees, with 200 kips on each of its columns."""
    project = Project()
    project.set_design(Design("aisc-lrfd"))
    project.add_material("A992", MaterialDef(29000 * KSI, 0.3, 0.0, "A992"))
    for name in ("W12x65", "W21x48", "W16x26"):
        found = catalogues.lookup(name)
        project.add_section(name, SectionDef(found.shape, dict(found.params), found.size))
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    spots = [(0, 0), (24, 0), (24, 20), (0, 20)]
    for nid, (x, y) in enumerate(spots, 1):
        at = (c * x - s * y) * FT, (s * x + c * y) * FT
        project.add_node(nid, (*at, 0.0))
        project.add_node(nid + 4, (*at, 14 * FT))
        project.add_member(nid, MemberDef(nid, nid + 4, "W12x65", "A992", turn))
        project.add_support(nid, (*MOVES, "rz"))
        project.add_node_load(nid + 4, NodeLoad(fz=-200 * KIP), 1)
    for mid, (start, end, section) in enumerate(((5, 6, "W21x48"), (8, 7, "W21x48"),
                                                 (6, 7, "W16x26"), (5, 8, "W16x26")), 5):
        project.add_member(mid, MemberDef(start, end, section, "A992"))
    project.add_combination(Combination("Down", "strength", {1: 1.0}))
    return project


@pytest.mark.parametrize("turn", [45.0, 200.0, 333.3])
def test_a_building_is_the_same_whichever_way_it_is_drawn(turn):
    """The notional loads push along its own lines, not along X and Y."""
    straight, turned = checks.check(hall()), checks.check(hall(turn))
    assert straight.leant.stands.all() and straight.leant.amplified[0] > 3
    assert turned.leant.amplified == pytest.approx(straight.leant.amplified, rel=1e-6)
    assert turned.utilisation == pytest.approx(straight.utilisation, rel=1e-5)
    # Along its two lines and, as it leans so far, halfway between them. Its columns are bent about
    # both of their axes between the lines, and nothing is squeezed more there.
    assert np.hypot(*turned.leant.along) == pytest.approx([0.002] * 8)


def four(load):
    """Four columns of W10x49, 12 ft high, without a right angle between them in plan: two portals
    that aren't parallel, tied to each other by struts and braced by a tube and by a rod, with
    ``load`` kips on each."""
    project = Project()
    project.set_design(Design("aisc-lrfd"))
    project.add_material("A992", MaterialDef(29000 * KSI, 0.3, 0.0, "A992"))
    for name in ("W10x49", "W21x48", "HSS4x4x1/4"):
        project.add_section(name, catalogues.lookup(name))
    project.add_section("Rod", SectionDef("pipe", dict(d=2.375 * FT / 12, t=0.3 * FT / 12)))
    for nid, (x, y) in enumerate(((0, 0), (8, 24), (-20, 44), (-28, 14)), 1):
        project.add_node(nid, (x * FT, y * FT, 0))
        project.add_node(nid + 4, (x * FT, y * FT, 12 * FT))
        project.add_support(nid, (*MOVES, "rz"))
        project.add_member(nid, MemberDef(
            nid, nid + 4, "W10x49", "A992", math.degrees(math.atan2(24, 8))))
        project.add_node_load(nid + 4, NodeLoad(fz=-load * KIP), 1)
    for mid, (start, end, section, ends) in enumerate((
            (5, 6, "W21x48", "none"), (7, 8, "W21x48", "none"), (6, 7, "HSS4x4x1/4", "both"),
            (8, 5, "HSS4x4x1/4", "both"), (2, 7, "HSS4x4x1/4", "both"), (4, 5, "Rod", "both")), 5):
        project.add_member(mid, MemberDef(start, end, section, "A992", releases=ends))
    project.add_combination(Combination("Down", "strength", {1: 1.0}))
    return project


def along(monkeypatch, *degrees):
    """Have the loads push along so many ways in plan, to either side of each."""
    ways = np.radians(degrees)
    lines = np.stack([np.cos(ways), np.sin(ways)], axis=1)
    monkeypatch.setattr(checks.Drawn, "lines", property(lambda drawn: lines))


def test_a_frame_without_right_angles_is_pushed_every_way(monkeypatch):
    """C2.2b(a) asks for the way that is the worst. That is hardly ever one of the beams' then."""
    found = checks.check(four(370.0))
    assert found.leant.stands.all() and len(found.leant.of) == 24
    highest = found.utilisation.max()
    along(monkeypatch, *range(0, 180, 3))
    assert checks.check(four(370.0)).utilisation.max() < 1.01 * highest
    # Pushed along two of its beams alone it would pass, if nothing looked between them.
    along(monkeypatch, math.degrees(math.atan2(24, 8)), math.degrees(math.atan2(-8, 24)))
    assert checks.check(four(370.0)).utilisation.max() > 0.99 * highest
    monkeypatch.setattr(aisc360, "askew", lambda lines, *how: [lines[:0]] * how[-1])
    assert checks.check(four(370.0)).utilisation.max() < 1 < highest


def test_ways_that_a_frame_was_pushed_already_are_not_worked_out_again():
    """A slack frame is pushed halfway between its lines anyway. If that is all that the analyses
    along its lines ask for, nothing is left to work out: what there is goes where it belongs among
    the ways as they are now."""
    of, along = np.zeros(3, dtype=int), 0.002 * np.array([[1.0, -1.0, 0.0], [0.0, 0.0, 1.0]])
    one = SecondOrder(np.arange(3.0) * np.ones((2, 6, 1)), np.zeros((2, 3, 3)),
                      np.zeros((2, 2, 3)), np.array([True, False, True]), np.arange(3))
    whole = Notional(of, along[:, [2, 0, 1]], np.ones((1, 3), dtype=bool))
    found = checks._with_more((of, along, one), whole, lambda *how: pytest.fail("nothing is left"))
    assert found[0] is whole.of and found[1] is whole.along and found[2] is whole.gravity
    assert found[3].starts[0, 0].tolist() == [2.0, 0.0, 1.0]
    assert found[3].stands.tolist() == [True, True, False] and found[3].of.tolist() == [0, 1, 2]


def slanted(load):
    """Four columns of W12x65, 12 ft high in a square of 24 ft, that only lean: their feet, and the
    beams and the diagonal between their tops, turn freely. Three level pipes hold the tops, at 45
    degrees in plan, from joints that two level struts each hold along X and along Y: nothing that
    a support holds itself. ``load`` kips are on each column."""
    project = Project()
    project.set_design(Design("aisc-lrfd"))
    project.add_material("A992", MaterialDef(29000 * KSI, 0.3, 0.0, "A992"))
    for name in ("W12x65", "W12x26", "HSS4x4x1/4"):
        project.add_section(name, catalogues.lookup(name))
    project.add_section("Pipe", SectionDef("pipe", dict(d=1.9 * FT / 12, t=0.145 * FT / 12)))
    for nid, (x, y) in enumerate(((0, 0), (24, 0), (0, 24), (24, 24)), 1):
        project.add_node(nid, (x * FT, y * FT, 0))
        project.add_node(nid + 4, (x * FT, y * FT, 12 * FT))
        project.add_support(nid, (*MOVES, "rz"))
        project.add_node_load(nid + 4, NodeLoad(fz=-load * KIP), 1)
    members = [(nid, nid + 4, "W12x65", "none") for nid in range(1, 5)] + [
        (5, 6, "W12x26", "both"), (7, 8, "W12x26", "both"), (5, 7, "W12x26", "both"),
        (6, 8, "W12x26", "both"), (5, 8, "HSS4x4x1/4", "both")]
    away = 12 * math.sqrt(0.5)
    for joint, (top, (dx, dy)) in zip((9, 12, 15), ((7, (away, away)), (8, (away, away)),
                                                    (6, (away, -away))), strict=True):
        x, y, z = (np.array(project.nodes[top]) / FT + (dx, dy, 0)).tolist()
        for nid, (more_x, more_y) in zip(range(joint, joint + 3), ((0, 0), (12, 0), (0, 12)),
                                         strict=True):
            project.add_node(nid, ((x + more_x) * FT, (y + more_y) * FT, z * FT))
            project.add_support(nid, ("uz", "rx", "ry", "rz") if nid == joint else (
                *MOVES, "rx", "ry", "rz"))
        members += [(top, joint, "Pipe", "both"), (joint, joint + 1, "HSS4x4x1/4", "both"),
                    (joint, joint + 2, "HSS4x4x1/4", "both")]
    for mid, (start, end, section, ends) in enumerate(members, 1):
        project.add_member(mid, MemberDef(start, end, section, "A992", releases=ends))
    project.add_combination(Combination("Down", "strength", {1: 1.0}))
    return project


def test_a_frame_that_struts_hold_at_a_slant_is_pushed_along_them(monkeypatch):
    """Level struts to something that is braced hold a frame as those to a wall do, and no support
    says so. Pushed along its two lines alone, each gets 0.7 of what a push along itself gives it
    (C2.2b(b)). The analyses along the lines say so, and the frame is pushed along the struts."""
    found = checks.check(slanted(320.0))
    half = round(0.002 * math.sqrt(0.5), 9)
    assert found.leant.stands.all() and 0.9 < found.utilisation.max() < 1
    assert ways(found) == {(0.002, 0.0), (-0.002, 0.0), (0.0, 0.002), (0.0, -0.002), (half, half),
                           (-half, -half), (half, -half), (-half, half)}
    with monkeypatch.context() as patch:
        along(patch, *range(0, 180, 5))
        assert checks.check(slanted(320.0)).utilisation.max() < 1.005 * found.utilisation.max()
    monkeypatch.setattr(aisc360, "askew", lambda lines, *how: [lines[:0]] * how[-1])
    assert checks.check(slanted(320.0)).utilisation.max() < 0.8 * found.utilisation.max()


def test_an_ordinary_square_frame_is_pushed_along_its_lines_alone(office):
    """Nothing in it is asked more of at a slant that counts."""
    assert len(ways(office[1])) == 4


def tied(load, weight):
    """Two portals of W10x49 and W21x48, 24 ft wide, 16 ft high and 60 ft from each other, braced
    the other way, tied to each other by struts of HSS4x4x1/4 that have ``weight`` kip/ft on them,
    with ``load`` kips on each column, and a fiftieth of that along X on each portal."""
    project = Project()
    project.set_design(Design("aisc-lrfd"))
    project.add_material("A992", MaterialDef(29000 * KSI, 0.3, 0.0, "A992"))
    for name in ("W10x49", "W21x48", "HSS4x4x1/4"):
        project.add_section(name, catalogues.lookup(name))
    members = []
    for first, y in ((1, 0), (5, 60)):
        for nid, (x, z) in enumerate(((0, 0), (0, 16), (24, 16), (24, 0)), first):
            project.add_node(nid, (x * FT, y * FT, z * FT))
            if z:
                push = 0.0 if x else 0.02 * load * KIP
                project.add_node_load(nid, NodeLoad(fx=push, fz=-load * KIP), 1)
            else:
                project.add_support(nid, (*MOVES, "rz"))
        members += [(first, first + 1, "W10x49"), (first + 1, first + 2, "W21x48"),
                    (first + 3, first + 2, "W10x49")]
    members += [(start, end, "HSS4x4x1/4") for start, end in ((2, 6), (3, 7), (1, 6), (4, 7))]
    for mid, (start, end, section) in enumerate(members, 1):
        project.add_member(mid, MemberDef(
            start, end, section, "A992", releases="both" if mid > 6 else "none"))
    for strut in (7, 8) if weight else ():
        project.add_member_load(strut, MemberLoad(wz=-weight * KIP / FT), 1)
    project.add_combination(Combination("Blown", "strength", {1: 1.0}))
    return project


def test_a_frame_that_only_sagging_struts_hold_is_a_slack_one(monkeypatch):
    """The wind blows along X, and straight struts would hold the portals along Y. Those that sag
    give way, so the frame has to be pushed along Y as well (C2.2b(b))."""
    straight, sagging = (checks.check(tied(50.0, weight)) for weight in (0.0, 0.0122))
    assert ways(straight) == {(0.002, 0.0)}
    assert ways(sagging) > {(0.002, 0.0), (-0.002, 0.0), (0.0, 0.002), (0.0, -0.002)}
    assert len(ways(sagging)) == 8  # and halfway between
    assert sagging.leant.stands.all() and sagging.utilisation.max() < 1
    # Under somewhat more it goes over along Y, which the pushes along X don't tell.
    assert checks.check(tied(68.0, 0.0122)).unstable == [0]
    monkeypatch.setattr(checks, "sagging", lambda drawn, factors, *how: np.ones((1, 1)))
    assert checks.check(tied(68.0, 0.0122)).unstable == []


def ways(checked):
    return {(round(x, 9), round(y, 9)) for x, y in checked.leant.along.T.tolist()}


def test_a_load_that_goes_straight_into_a_support_does_not_push_the_frame():
    """However much there is of it along X, the notional loads push to either side."""
    project = portal(down=150.0)
    wanted = checks.check(project)
    project.add_node_load(1, NodeLoad(fx=40 * KIP), 1)
    checked = checks.check(project)
    assert checked.leant.along.tolist() == [[0.002, -0.002], [0, 0]]
    assert checked.ratios == pytest.approx(wanted.ratios, rel=1e-9)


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
