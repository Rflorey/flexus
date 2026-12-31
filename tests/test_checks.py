"""The checks of a whole project (flexus.app.checks): that each member gets what the checks say of
its own section, lengths and forces, in every combination, and why some members get none."""

import math
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from flexus.app import checks, design, templates
from flexus.core.design import en1993
from flexus.core.design.steel import KINDS
from flexus.core.model.common import ProjectError
from flexus.core.model.design import Design, MemberDesign
from flexus.core.model.loads import Combination, LoadCase, MemberLoad, NodeLoad
from flexus.core.model.project import (ALL_LOADS, MaterialDef, MemberDef, Project,
                                       SectionDef)
from flexus.core.sections import catalogues
from flexus.fea.mesh import build_mesh
from steel_books import one, steel

MOVES = ("ux", "uy", "uz")
WHOLE = [check.key for check in en1993.CHECKS if check.whole]
PLACE = [check.key for check in en1993.CHECKS if not check.whole]


@pytest.fixture(scope="module")
def bridge():
    project = templates.EXAMPLES["Footbridge 36 m"]()
    return project, checks.check(project)


def beam(section="IPE 500", length=6.0, roll=0.0, grade="S235", code="en-1993", **chosen):
    """A beam on two supports that also keep its ends from twisting, with 10 kN/m and 100 kN of
    compression from its dead loads, and 15 kN/m and 50 kN from its live ones. An IPE 500 of S235
    is of class 3 in compression, and in any stronger steel of class 4."""
    project = Project()
    project.settings.elements_per_member = 1
    project.set_design(Design(code, **chosen))
    project.add_material("Steel", MaterialDef(210e9, 0.3, grade=grade))
    if isinstance(section, str):
        found = catalogues.lookup(section)
        section = SectionDef(found.shape, dict(found.params), found.size)
    project.add_section("Size", section)
    project.add_node(1, (0, 0, 0))
    project.add_node(2, (length, 0, 0))
    project.add_member(1, MemberDef(1, 2, "Size", "Steel", roll=roll))
    project.add_support(1, (*MOVES, "rx"))
    project.add_support(2, ("uy", "uz", "rx"))
    project.update_load_case(1, LoadCase("Dead", "dead"))
    project.add_load_case(LoadCase("Live", "live"))
    for case, load, push in ((1, 10e3, 100e3), (2, 15e3, 50e3)):
        project.add_member_load(1, MemberLoad(wz=-load), case)
        project.add_node_load(2, NodeLoad(fx=-push), case)
    project.add_combination(Combination("Dead alone", "strength", {1: 1.35}))
    project.add_combination(Combination("Both", "strength", {1: 1.35, 2: 1.5}))
    project.add_combination(Combination("In use", "service", {1: 1.0, 2: 1.0}))
    return project


def test_a_beam_worked_out_by_hand():
    """An IPE 500 with the properties of the section tables, in steps that a hand would take: 36
    kN/m and 210 kN on 6 m, held from turning over at its ends alone."""
    checked = checks.check(beam())
    assert checked.ids == [1] and not checked.left_out and not checked.typed_loads
    assert [loads.name for loads in checked.loads] == ["Dead alone", "Both"]
    found = {check.key: checked.outcome(1, check.key) for check in checked.checks}
    N, M, V, fy = 210e3, 36e3 * 6**2 / 8, 36e3 * 3, 235e6
    A, Iy, Iz, It, Iw = 115.5e-4, 48200e-8, 2142e-8, 89.3e-8, 1249e-9
    Wy, Avz = 2194e-6, 59.87e-4

    def reduced(slenderness, alpha):
        phi = 0.5 * (1 + alpha * (slenderness - 0.2) + slenderness**2)
        return 1 / (phi + math.sqrt(phi**2 - slenderness**2))

    E, G = 210e9, 210e9 / 2.6
    Euler = {axis: math.pi**2 * E * inertia / 6**2 for axis, inertia in (("y", Iy), ("z", Iz))}
    n = {axis: N / (reduced(math.sqrt(A * fy / Euler[axis]), alpha) * A * fy)
         for axis, alpha in (("y", 0.21), ("z", 0.34))}
    # SN003b's C1 and C2 of a uniform load, which acts on the top flange
    top = 0.454 * 0.25
    Mcr = 1.127 * Euler["z"] * (math.sqrt(Iw / Iz + G * It / Euler["z"] + top**2) - top)
    m = M / (reduced(math.sqrt(Wy * fy / Mcr), 0.34) * Wy * fy)
    # Annex B, for a beam that can twist: Cmy = CmLT = 0.95, and λz over 1
    kyy = 0.95 * (1 + (math.sqrt(A * fy / Euler["y"]) - 0.2) * n["y"])
    kzy = 1 - 0.1 / (0.95 - 0.25) * n["z"]
    wanted = dict(compression=N / (A * fy), bending_y=M / (Wy * fy),
                  shear_z=V / (Avz * fy / math.sqrt(3)), buckling_y=n["y"], buckling_z=n["z"],
                  lateral=m, both_y=n["y"] + kyy * m, both_z=n["z"] + kzy * m)
    for key, ratio in wanted.items():
        assert found[key].ratio == pytest.approx(ratio, rel=0.01), key
        assert checked.loads[found[key].k].name == "Both"
    assert found["both_z"].ratio == pytest.approx(0.88, abs=0.01)
    for key in ("tension", "bending_z", "shear_y"):
        assert found[key].ratio == 0
    assert found["bending_y"].x == pytest.approx(3.0) and found["shear_z"].x in (0.0, 6.0)
    assert found["lateral"].x is None
    assert checked.outcome(1).check.key == "both_z" and checked.failing == []
    assert checked.sway.factors.tolist() == [math.inf] * 2  # no column to lean


def test_the_sections_are_checked_for_the_forces_of_the_static_analysis(bridge):
    """Each load case solved by itself, on the members as the project splits them, and the forces
    read at many points along them."""
    project, checked = bridge
    factors = np.array([[loads.factors.get(lid, 0.0) for loads in checked.loads]
                        for lid in project.load_cases])
    forces = {mid: [] for mid in checked.ids[::3]}
    for lid in project.load_cases:
        mesh = build_mesh(project, {lid: 1.0})
        result = mesh.model.solve_static()
        for mid, its in forces.items():
            its.append([result.internal_forces(element, 9) for element in mesh.elements[mid]])
    for mid, its in forces.items():
        member, row = project.members[mid], checked.row[mid]
        section, material = project.sections[member.section], project.materials[member.material]
        band = material.strength(section)
        steel = en1993.Steel.of(KINDS[section.shape], [
            (section, band.fy, material.bands[0].fy, material.E, material.nu)])
        read = {name: (np.stack([np.concatenate([part[name] for part in parts]) for parts in its],
                                axis=1) @ factors)[None]
                for name in ("N", "Vy", "Vz", "T", "My", "Mz")}
        found = en1993.sections(steel, read, np.array([0]), project.design)
        shape = read["N"].shape
        for key in PLACE:
            most = np.broadcast_to(getattr(found, key), shape).max(axis=1)[0]
            outcome = checked.outcome(mid, key)
            # Together, the forces can come to a little more between the places looked at, as
            # where the section changes its class. What is only rounding is still there in most.
            near = dict(rel=0.01 if key == "combined" else 1e-3, abs=1e-6)
            assert outcome.ratio == pytest.approx(most.max(), **near), (mid, key)
            assert most[outcome.k] == pytest.approx(most.max(), **near), (mid, key)
        assert (checked.classes[row] >= 1).all() and (checked.classes[row] <= 4).all()
        assert checked.torsion[row] == pytest.approx(
            np.broadcast_to(found.torsion, shape).max(), rel=1e-3, abs=1e-6)


def test_the_numbers_of_every_check_lead_to_its_ratio(bridge):
    project, checked = bridge
    for mid in checked.ids[::3]:
        for check in checked.checks:
            outcome = checked.outcome(mid, check.key)
            terms, x = checked.terms(mid, check.key)
            assert x == outcome.x if outcome.ratio else True
            if terms:
                assert terms[-1].value == pytest.approx(outcome.ratio, rel=1e-9), check.key
            else:
                assert outcome.ratio == 0
            # In another combination it is no more.
            terms, _ = checked.terms(mid, check.key, 0)
            assert not terms or terms[-1].value <= outcome.ratio * (1 + 1e-9)


def test_the_highest_of_the_checks_governs(bridge):
    _, checked = bridge
    assert (checked.utilisation == checked.ratios.max(axis=1)).all()
    assert checked.each.max(axis=1) == pytest.approx(checked.utilisation)
    order = [checked.utilisation[checked.row[mid]] for mid in checked.worst()]
    assert order == pytest.approx(sorted(order, reverse=True), rel=1e-9)
    assert len(order) == len(checked.ids)
    for mid in checked.ids:
        outcome = checked.outcome(mid)
        assert outcome.ratio == checked.utilisation[checked.row[mid]]
        assert checked.each[checked.row[mid], outcome.k] == pytest.approx(outcome.ratio)


def test_the_footbridge(bridge):
    project, checked = bridge
    assert len(checked.ids) == 109 and checked.failing == [] and len(checked.loads) == 10
    assert checked.left_out == dict.fromkeys(range(25, 47), design.LENGTH)
    # The ends' diagonals, a CHS 114.3x6 that is 4.2 m long, buckle first.
    assert checked.worst()[:2] == [71, 94]
    outcome = checked.outcome(71)
    assert outcome.ratio == pytest.approx(0.669, abs=0.002) and outcome.check.key == "both_y"
    # The top chords go sideways, with nothing but the frames of the posts to hold them: as in
    # the bridge's own buckling analysis with one beam to each member.
    sway, k = checked.sway, checked.sway.lowest
    assert checked.loads[k].name == "ULS-1" and sway.factors[k] == pytest.approx(1.734, abs=0.002)
    model = build_mesh(project, checked.loads[k].factors, count=1).model
    assert 1 <= sway.factors[k] / model.solve_buckling(1).load_factors[0] < 1.01
    chord = {n for mid in range(25, 47) for n in (project.members[mid].start,
                                                  project.members[mid].end)}
    assert sway.nodes[k] in chord and abs(sway.moves[k][1]) > 0.99


@pytest.mark.parametrize("sign", [1, -1])
def test_what_only_rounding_sets_apart_stays_in_its_order(bridge, sign):
    """The two sides of a frame come to the same, but for a last figure that isn't the same on
    every computer."""
    _, checked = bridge
    members, loads = (1 + sign * 1e-14 * np.arange(size) for size in
                      (len(checked.ids), len(checked.loads)))
    shaken = replace(checked, ratios=checked.ratios * members[:, None],
                     sway=replace(checked.sway, factors=0.5 * loads))
    assert shaken.worst() == checked.worst()
    assert shaken.sway.lowest == 0 and shaken.unstable == list(range(len(loads)))


def in_small_portions(monkeypatch, project):
    monkeypatch.setattr(checks, "PLACES", 1)
    monkeypatch.setattr(checks, "LENGTHS", 1)
    return checks.check(deepcopy(project))


def test_checking_a_few_at_a_time_gives_the_same(bridge, monkeypatch):
    project, checked = bridge
    small = in_small_portions(monkeypatch, project)
    assert small is not checked and small.ids == checked.ids
    for name in ("ratios", "at", "each", "torsion"):
        assert getattr(small, name) == pytest.approx(getattr(checked, name), nan_ok=True), name
    for name in ("by", "classes", "torsion_by", "governing"):
        assert (getattr(small, name) == getattr(checked, name)).all(), name


def test_splitting_the_members_makes_no_difference():
    project = beam()
    once = checks.check(project).ratios
    project = deepcopy(project)
    project.settings.elements_per_member = 8
    assert checks.check(project).ratios == pytest.approx(once)


@pytest.mark.parametrize("length", [2.0, 9.0])
def test_a_tube_on_its_side_is_checked_as_it_stands(length):
    """The same tube drawn upright, and drawn on its side and rolled back up: its own y axis is the
    other's z."""
    upright = SectionDef("box", dict(h=0.2, b=0.1, t=0.008), made="hot")
    lying = SectionDef("box", dict(h=0.1, b=0.2, t=0.008), made="hot")
    stands, lies = checks.check(beam(upright, length)), checks.check(beam(lying, length, 90.0))
    other = [stands.columns[check.other or check.key] for check in stands.checks]
    assert stands.ratios.max() > 0.3
    assert lies.ratios == pytest.approx(stands.ratios[:, other])
    assert lies.utilisation == pytest.approx(stands.utilisation)
    assert lies.outcome(1, "bending_z").ratio > 0 and lies.outcome(1, "bending_y").ratio == 0
    for check in lies.checks:
        terms, _ = lies.terms(1, check.key)
        assert not terms or terms[-1].value == pytest.approx(lies.outcome(1, check.key).ratio)
    asked = lies.terms(1, "bending_z")[0][0]
    assert asked.symbol == "M_{z,Ed}" and asked.value > 0


def test_a_member_is_checked_where_its_class_changes_too():
    """RHS 400x200x10 of S355H, 4 m long: one of its moments is the largest at midspan, where it is
    of class 1, and the other at its end. In between it is of class 3 from 3.00 m on, and used the
    most just there, with N / A + My / Wel,y + Mz / Wel,z. It buckles as one of that class too."""
    project = beam("RHS 400x200x10", 4.0, grade="S355H")
    project.update_member_load(1, 1, MemberLoad(wz=-195e3), 1)
    project.update_node_load(2, 2, NodeLoad(fx=-300e3, mz=120e3), 1)
    for cid, name in ((1, "Alone"), (2, "Twice the live load")):
        project.update_combination(cid, Combination(name, "strength", {1: 1.0, 2: 0.0}))
    checked = checks.check(project)
    found, x = checked.outcome(1, "combined"), checked.outcome(1, "combined").x
    assert x == pytest.approx(3.0017, abs=1e-3) and found.cls == 3
    size = steel(catalogues.lookup("RHS 400x200x10"), 355)
    wanted = (300e3 / size.A + 195e3 * x * (4 - x) / 2 / size.Wel_y + 120e3 * x / 4 / size.Wel_z)
    assert found.ratio == pytest.approx(one(wanted) / 355e6) and found.ratio > 1.07
    buckles = checked.outcome(1, "both_y")
    assert buckles.cls == 3 and buckles.ratio == pytest.approx(1.222, abs=0.002)
    for key, place in (("combined", x), ("both_y", None)):
        terms, at = checked.terms(1, key)
        assert at == place and terms[-1].value == checked.outcome(1, key).ratio


def test_a_tube_can_be_of_a_worse_class_for_a_short_way_only():
    """RHS 400x200x10 of S355H, 6 m long, pulled by 1350 kN and bent about y at one end and about z
    at the other. Its class is 1 or 2 but for 7 cm, from 1.825 to 1.899 m, where a corner has only
    just begun to be compressed: there it has its elastic strength alone."""
    project = beam("RHS 400x200x10", 6.0, grade="S355H")
    project.delete_member_load(1, 1)
    project.update_node_load(2, 2, NodeLoad(fx=1350e3, my=170e3), 1)
    project.add_node_load(1, NodeLoad(mz=90e3), 1)
    project.update_combination(1, Combination("Alone", "strength", {1: 1.0}))
    project.delete_combination(2)
    checked = checks.check(project)
    found, size = checked.outcome(1, "combined"), steel(catalogues.lookup("RHS 400x200x10"), 355)

    def elastic(x):
        return one(1350e3 / size.A + 170e3 * x / 6 / size.Wel_y
                   + 90e3 * (1 - x / 6) / size.Wel_z) / 355e6

    assert found.cls == 3 and found.x == pytest.approx(1.899, abs=1e-3)
    assert found.ratio == pytest.approx(elastic(found.x)) and found.ratio > 0.67
    work = checked._work
    for x, short in ((1.80, False), (1.86, True), (1.95, False)):  # two even places, and between
        forces = work.forces.at(np.array([0]), np.full((1, 1, 1), x))
        there = en1993.sections(work.steel[0], forces, work.held.strong[[0]], work.design)
        assert (one(there.cls) == 3) == short and (one(there.combined) > 0.6) == short


def strut(size, grade, length, N, My, end, parts=1, **how):
    """A strut on pins, drawn in ``parts``, that is pushed by ``N`` and bent by ``My`` at its first
    ``end`` or its last (0 or -1)."""
    project = Project()
    project.set_design(Design("en-1993", **how))
    project.add_material("Steel", MaterialDef(210e9, 0.3, grade=grade))
    project.add_section("Size", catalogues.lookup(size))
    nodes = range(1, parts + 2)
    for nid in nodes:
        project.add_node(nid, (length * (nid - 1) / parts, 0, 0))
    for mid in range(1, parts + 1):
        project.add_member(mid, MemberDef(mid, mid + 1, "Size", "Steel"))
    project.add_support(nodes[0], (*MOVES, "rx"))
    project.add_support(nodes[-1], ("uy", "uz", "rx"))
    project.add_node_load(nodes[-1], NodeLoad(fx=-N, my=0.0 if end == 0 else My))
    if end == 0:
        project.add_node_load(nodes[0], NodeLoad(my=My))
    return project


@pytest.mark.parametrize("size, grade, length, N, My, how, cls, ratio", [
    # where they are used the most, they are of one class, and next to it of a worse one
    ("RHS 400x200x10", "S275H", 8.0, 1580e3, 134e3, {}, 3, 1.0760),
    ("IPE 360", "S275", 5.0, 500e3, 60e3, {}, 3, 1.0401),
    ("HEB 650", "S355", 9.0, 2300e3, 410e3, {}, 3, 1.0250),
    # slender webs, that EN 1993-1-5 allows less than a weaker steel does
    ("HEA 900", "S355", 2.2, 5700e3, 1520e3, dict(lateral="rolled", interaction="B"), 4, 1.0373)])
def test_a_strut_is_checked_the_same_from_either_end_and_in_pieces(size, grade, length, N, My, how,
                                                                  cls, ratio):
    """A second program, written from the rules alone, has these ratios."""
    for end, parts in ((0, 1), (-1, 1), (0, 4), (-1, 3)):
        checked = checks.check(strut(size, grade, length, N, My, end, parts, **how))
        found = max((checked.outcome(mid) for mid in checked.ids), key=lambda one: one.ratio)
        assert found.check.key in ("both_y", "both_z") and found.cls == cls
        assert found.ratio == pytest.approx(ratio, abs=1e-4), (end, parts)


def test_a_beam_that_is_built_in_at_both_ends():
    """No joint of it can move, so there is nothing to solve for but what the beam does itself."""
    project = beam()
    for case in (1, 2):
        project.delete_node_load(2, case)
    for nid in (1, 2):
        project.update_support(nid, nid, (*MOVES, "rx", "ry", "rz"))
    checked = checks.check(project)
    moment = checked.terms(1, "bending_y")[0][0]
    assert moment.symbol == "M_{y,Ed}" and moment.value == pytest.approx(36e3 * 6**2 / 12)
    assert checked.outcome(1, "bending_y").x in (0.0, 6.0)
    assert checked.sway.factors.tolist() == [math.inf] * 2


def test_a_member_that_carries_too_much_fails():
    project = beam("IPE 200")
    checked = checks.check(project)
    assert checked.failing == [1] and checked.utilisation[0] > 5
    # Held all along from moving sideways and turning over, it still has too much bending.
    project = deepcopy(project)
    project.set_member_design(1, MemberDesign(length_z=0.0, length_lt=0.0))
    held = checks.check(project)
    assert held.outcome(1, "lateral").ratio == 0
    assert held.outcome(1, "buckling_z").ratio == held.outcome(1, "compression").ratio
    assert 1 < held.utilisation[0] < checked.utilisation[0]


def test_a_ratio_that_is_not_a_number_does_not_pass():
    """It would be lost where the largest is looked for: nothing is larger than NaN, or smaller."""
    found = checks._Found(en1993.CHECKS, 1, 2)
    result = SimpleNamespace(cls=1, torsion=0.0, used=0.5,
                             **{check.key: 0.5 for check in en1993.CHECKS})
    result.tension = np.array([[[0.5, 0.1], [0.2, np.nan]]])
    result.buckling_y = np.array([[np.nan, 0.3]])
    row, stands = np.array([0]), np.array([False])
    found.sections(row, result, np.array([[[0.0, 0.0], [3.0, 3.0]]]), stands)
    found.lengths(row, result, stands)
    ratios = {check.key: ratio for check, ratio in zip(en1993.CHECKS, found.ratios[0],
                                                       strict=True)}
    assert ratios.pop("tension") == ratios.pop("buckling_y") == math.inf
    assert set(ratios.values()) == {0.5}
    assert found.at[0, 0] == 3.0 and found.by[0, 0] == 1


def test_what_a_person_chose_is_used():
    def ratio(project):
        return checks.check(project).outcome(1, "both_z").ratio

    plain = ratio(beam())
    assert ratio(beam(gamma_m1=1.1)) == pytest.approx(1.1 * plain, rel=0.01)
    for chosen in (dict(lateral="rolled"), dict(interaction="A")):
        assert ratio(beam(**chosen)) < 0.99 * plain, chosen
    project = beam()
    project.set_member_design(1, MemberDesign(loads_at="bottom"))
    assert ratio(project) < 0.95 * plain


@pytest.mark.parametrize("annex", ["B", "A"])
def test_a_cantilever_is_one_whatever_length_is_typed(annex):
    """An IPE 500 of S355 that sticks out 2 m, with 110 kN on the top flange at its tip. A second
    program, written from the rules alone, has its Mcr at 280.3 kNm. Typed a little short or a
    little long, or as the length of a strut with pinned ends, it isn't held at the tip."""
    project = Project()
    project.set_design(Design("en-1993", interaction=annex))
    project.add_material("Steel", MaterialDef(210e9, 0.3, grade="S355"))
    found = catalogues.lookup("IPE 500")
    project.add_section("Size", SectionDef(found.shape, dict(found.params), found.size))
    project.add_node(1, (0, 0, 0))
    project.add_node(2, (2.0, 0, 0))
    project.add_member(1, MemberDef(1, 2, "Size", "Steel"))
    project.add_support(1, (*MOVES, "rx", "ry", "rz"))
    project.add_node_load(2, NodeLoad(fz=-110e3))
    for typed in ({}, dict(length_z=1.975), dict(length_z=2.05), dict(length_lt=2.0),
                  dict(length_z=4.0, k_z=1.0), dict(length_z=2.0, k_z=1.0)):
        project = deepcopy(project)
        project.set_member_design(1, MemberDesign(**typed))
        checked = checks.check(project)
        terms = {term.symbol: term.value for term in checked.terms(1, "lateral")[0]}
        assert terms["M_{cr}"] == pytest.approx(280.3e3, rel=2e-3), typed
        assert checked.outcome(1).check.key == "lateral", typed
        assert checked.utilisation[0] == pytest.approx(0.982, abs=0.002), typed


def test_without_combinations_all_loads_are_taken_as_they_are():
    project = beam()
    for cid in (1, 2):
        project.delete_combination(cid)
    checked = checks.check(project)
    assert checked.typed_loads and [loads.name for loads in checked.loads] == [ALL_LOADS]
    assert checked.outcome(1, "compression").ratio == pytest.approx(150e3 / (115.5e-4 * 235e6),
                                                                    rel=0.01)


def test_the_members_that_are_not_ready_are_left_out():
    project = beam()
    project.add_section("Angle", SectionDef("angle", dict(h=0.1, b=0.1, t=0.01)))
    project.add_material("Plain", MaterialDef(210e9, 0.3))
    for nid, x in ((3, 12.0), (4, 18.0)):
        project.add_node(nid, (x, 0, 0))
        project.add_support(nid, (*MOVES, "rx"))
    project.add_member(2, MemberDef(2, 3, "Angle", "Steel"))
    project.add_member(3, MemberDef(3, 4, "Size", "Plain"))
    checked = checks.check(project)
    assert checked.ids == [1]
    assert checked.left_out == {2: design.SECTION, 3: design.STRENGTH}


def broken(**how):
    project = beam(**how)
    if how.get("code") == "en-1993":
        project.delete_member(1)
    return project


@pytest.mark.parametrize("project, message", [
    (lambda: beam(code=""), "Choose a design code first"),
    (lambda: broken(code="en-1993"), "Add at least one member before checking them."),
    (lambda: beam(grade=""), "No member is ready to check: no strength."),
])
def test_why_there_are_no_checks(project, message):
    with pytest.raises(ProjectError) as exc:
        checks.check(project())
    assert message in str(exc.value)


def test_a_model_that_cannot_be_solved_says_why():
    project = beam()
    project.set_member_design(1, MemberDesign(length_y=6.0, length_z=6.0))
    project.delete_support(2)
    project.delete_support(1)
    with pytest.raises(ProjectError, match="support"):
        checks.check(project)


def test_the_latest_project_is_checked_only_once(monkeypatch):
    project = beam()
    first = checks.check(project)
    monkeypatch.setattr(checks, "build_mesh", None)
    assert checks.check(project) is first
    with pytest.raises(TypeError):
        checks.check(deepcopy(project))


def test_a_frame_in_a_plane_sways_in_it():
    project = templates.EXAMPLES["Portal frame (2D)"]()
    project.set_design(Design("en-1993"))
    name = next(iter(project.materials))
    project.update_material(name, name, replace(project.materials[name], grade="S355"))
    checked = checks.check(project)
    assert project.settings.planar and len(checked.ids) == len(project.members)
    assert 1 < checked.sway.factors[0] < 1000
    assert np.abs(checked.sway.moves[0]) == pytest.approx([1, 0, 0], abs=0.01)
