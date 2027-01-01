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
from flexus.core.sections import catalogues, properties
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
    # the bridge's own buckling analysis.
    sway, k = checked.sway, checked.sway.lowest
    assert checked.loads[k].name == "ULS-1" and sway.factors[k] == pytest.approx(1.715, abs=0.002)
    model = build_mesh(project, checked.loads[k].factors, count=4).model
    assert sway.factors[k] == pytest.approx(model.solve_buckling(1).load_factors[0], rel=1e-3)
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


def test_a_slender_column_that_is_near_to_buckling_lets_the_frame_sway_sooner():
    """One that carries nearly all of the load of a portal frame, whose other column is far
    stiffer. By the frame's own buckling analysis it buckles between its ends at 4.7 times the
    loads, and the frame sways at 5.1 times them. With the column held, that would take 6.6."""
    project = Project()
    project.settings.planar = True
    project.set_design(Design("en-1993"))
    project.add_material("Steel", MaterialDef(210e9, 0.3, grade="S355"))
    for size in ("HEB 200", "SHS 100x100x5", "IPE 360"):
        project.add_section(size, catalogues.lookup(size))
    for nid, at in enumerate(((0, 0, 0), (5, 0, 0), (0, 0, 6), (5, 0, 6)), 1):
        project.add_node(nid, at)
    for mid, ends in ((30, (1, 3, "HEB 200")), (20, (2, 4, "SHS 100x100x5")),
                      (10, (3, 4, "IPE 360"))):
        project.add_member(mid, MemberDef(*ends, "Steel"))
    project.add_support(1, ("ux", "uy", "uz", "rx", "rz"))
    project.add_support(2, ("ux", "uy", "uz", "rx", "ry", "rz"))
    project.add_node_load(3, NodeLoad(fz=-7e3))
    project.add_node_load(4, NodeLoad(fz=-136e3))
    checked = checks.check(project)
    own = build_mesh(project, checked.loads[0].factors, count=8).model.solve_buckling(
        2, planar=True).load_factors
    assert own.tolist() == pytest.approx([4.67, 5.14], abs=0.005)
    assert checked.sway.factors.tolist() == pytest.approx([own[1]], rel=1e-3)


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
    # used as much where they are of class 4, near the pin that nothing bends, as at the other end
    ("RHS 400x200x10", "S355H", 8.0, 1700e3, 150e3, {}, 4, 1.0540),
    # of class 3 at that pin alone, by the letter, and of class 2 right beside it
    ("RHS 400x200x10", "S275H", 8.0, 1580e3, 134e3, {}, 2, 0.9858),
    ("IPE 360", "S275", 5.0, 500e3, 60e3, {}, 2, 0.9856),
    ("HEB 650", "S355", 9.0, 2300e3, 410e3, {}, 2, 0.9823),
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


@pytest.mark.parametrize("joint", [None, 0.45, 0.5])
def test_a_place_without_a_moment_is_like_those_beside_it(joint):
    """HEB 800 with 100 kN on it, bent by 370 kNm about z, and about y by 50 kNm that has gone over
    to -50 at the other end. Halfway nothing bends it about y. By the letter all of its web is
    compressed there, and of class 3; but one place is too short to buckle, and the web is of
    class 1 all round it. A second program, written from the rules alone, has this ratio."""
    def check(My):
        project = strut("HEB 800", "S275", 6.0, 100e3, My, -1, 2 if joint else 1)
        last = len(project.nodes)
        project.update_node_load(last, last, NodeLoad(fx=-100e3, my=My, mz=-370e3), 1)
        project.add_node_load(1, NodeLoad(my=My, mz=370e3))
        if joint:
            project.update_node(2, 2, (6.0 * joint, 0, 0))
        checked = checks.check(project)
        return checked.utilisation.max(), checked.classes.max()

    assert check(50e3) == (pytest.approx(0.9280, abs=1e-4), 1)
    # Where nothing bends it about y all along, the letter counts.
    ratio, cls = check(0.0)
    assert cls == 3 and ratio > 1.35


def column(size, grade, length, at, N, foot, top, side=0.0, made=None, **how):
    """A column on pins that is held sideways ``at`` some way up, its lower part member 1. It
    carries ``N``, and the moment about y goes from ``foot`` to ``top`` in a straight line. The one
    about z starts with ``side``."""
    project = strut(size, grade, length, N, -top, -1, 2, **how)
    project.update_section("Size", "Size", replace(project.sections["Size"], made=made))
    project.update_node(2, 2, (at, 0, 0))
    project.add_support(2, ("uy", "rx"))
    project.add_node_load(1, NodeLoad(my=foot, mz=side))
    return project


@pytest.mark.parametrize("project, classes, ratios", [
    (dict(size="RHS 400x200x10", grade="S355H", length=6.6, at=5.4, N=830e3, foot=75e3, top=378e3,
          side=68e3, made="cold", interaction="A"), (2, 3), (0.9945, 1.1726)),
    (dict(size="HEB 1000", grade="S355", length=5.8, at=4.1, N=7600e3, foot=-240e3, top=1760e3,
          lateral="rolled"), (3, 4), (0.7576, 1.0376)),
    # its lower part is of class 4, where next to nothing bends it
    (dict(size="RHS 250x150x6.3", grade="S355H", length=4.027, at=1.063, N=733e3, foot=-33.6e3,
          top=101.9e3, made="cold"), (2, 4), (0.9570, 0.5965))])
def test_each_length_of_a_column_has_its_own_class(project, classes, ratios):
    """What the upper part of a column is like, where it is used the most, says nothing about how
    the lower part buckles sideways between the points that hold it. Nor does the lower part
    spoil how the whole of it buckles about the other axis. A second program, written from the
    rules alone, has these ratios."""
    checked = checks.check(column(**project))
    for key, cls, ratio in zip(("both_y", "both_z"), classes, ratios, strict=True):
        found = checked.outcome(1, key)
        assert found.cls == cls and found.ratio == pytest.approx(ratio, abs=1e-4)
        assert checked.terms(1, key)[0][-1].value == found.ratio


def test_the_lower_part_of_a_column_buckles_sideways_as_it_would_alone():
    whole = column("HEB 1000", "S355", 5.8, 4.1, 7600e3, -240e3, 1760e3, lateral="rolled")
    lower = strut("HEB 1000", "S355", 4.1, 7600e3, 240e3 - 4.1 / 5.8 * 2000e3, -1, lateral="rolled")
    lower.add_node_load(1, NodeLoad(my=-240e3))
    found, alone = (checks.check(project).outcome(1, "both_z") for project in (whole, lower))
    assert found.cls == alone.cls == 4 and found.ratio == pytest.approx(alone.ratio)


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


def test_a_project_that_was_changed_in_place_is_checked_anew():
    """As a script changes one: a window puts a changed copy in the place of it."""
    project = beam()
    before = checks.check(project)
    project.set_member_design(1, MemberDesign(length_z=0.0, length_lt=0.0))
    assert checks.kept(project) is None
    after = checks.check(project)
    assert after.utilisation[0] < 0.6 * before.utilisation[0]
    assert after.utilisation.tolist() == checks.check(deepcopy(project)).utilisation.tolist()
    assert design.lengths_of(project).lateral.tolist() == [0.0]  # what the notes go by


def by_curve_a0(slender, yields):
    """What 6.3.1 of EN 1993-1-1 lets a strut carry by the best of its curves, over γM1 = 1: of one
    that is so ``slender`` against the yielding of its steel."""
    phi = (1 + 0.13 * (slender - 0.2) + slender**2) / 2
    return yields / (phi + math.sqrt(phi**2 - slender**2))


@pytest.mark.parametrize("code, most, unknown", [
    ("en-1993", by_curve_a0, 1.0),
    ("aisc-lrfd", lambda slender, yields: 0.9 * 0.8 * yields / slender**2, 0.9 * 0.8),
    ("aisc-asd", lambda slender, yields: 0.9 * 0.8 / 1.6 * yields / slender**2, 0.9 * 0.8 / 1.6)],
    ids=["en-1993", "aisc-lrfd", "aisc-asd"])
def test_members_that_would_fail_and_were_not_checked(code, most, unknown):
    """By the most that the code lets any strut carry over the length that they buckle over: an
    angle does that about the weaker of its principal axes, askew between its legs. Of steel whose
    strength nobody knows that is what the code makes of Euler's load. To AISC 360 a slender strut
    carries no more than 0.9 of what buckles it in the analysis, which is less than E3 has."""
    project = beam(code=code)
    project.add_section("Angle", SectionDef("angle", dict(h=0.1, b=0.1, t=0.01)))
    project.add_material("Plain", MaterialDef(210e9, 0.3))
    angle = properties(project.sections["Angle"])
    euler, yields = math.pi**2 * 210e9 * angle.Iv / 4.0**2, 235e6 * angle.A
    assert yields > 2.25 * euler  # where E3 goes by Euler's load alone
    carries = {"Steel": most(math.sqrt(yields / euler), yields), "Plain": unknown * euler}
    for mid, push in ((2, 0.9), (3, 1.1), (4, -3.0), (5, 1.1), (6, 2.5), (7, 0.9), (8, 1.1)):
        start, end = 2 * mid - 1, 2 * mid
        for nid, x in ((start, 0.0), (end, 4.0)):
            project.add_node(nid, (x, 3.0 * mid, 0.0))
        project.add_support(start, (*MOVES, "rx"))
        project.add_support(end, ("uy", "uz", "rx"))
        steel = "Steel" if mid < 7 else "Plain"
        project.add_member(mid, MemberDef(start, end, "Angle", steel))
        project.add_node_load(end, NodeLoad(fx=-push * carries[steel] / 1.35), 1)
    project.set_member_design(5, MemberDesign(length_y=2.0, length_z=2.0))
    checked = checks.check(project)
    assert checked.ids == [1] and list(checked.left_out) == [2, 3, 4, 5, 6, 7, 8]
    assert checked.overloaded == {3: (pytest.approx(1.1), 0), 6: (pytest.approx(2.5), 0),
                                  8: (pytest.approx(1.1), 0)}


def test_a_strut_that_was_not_checked_goes_by_the_lengths_that_are_known():
    """A person is asked over which lengths the footbridge's top chords buckle sideways, where
    nothing holds them. Up and down its trusses hold them at every node, each 3 m."""
    project = templates.EXAMPLES["Footbridge 36 m"]()
    checked = checks.check(project)
    assert len(checked.left_out) == 22 and not checked.overloaded
    for cid, its in list(project.combinations.items()):
        project.update_combination(cid, replace(
            its, factors={case: 2 * factor for case, factor in its.factors.items()}))
    checked = checks.check(project)
    tube = properties(project.sections["CHS 168.3x8"])
    slender = 3.0 / tube.iy / (math.pi * math.sqrt(210e9 / 355e6))
    carries = by_curve_a0(slender, 355e6 * tube.A) / project.design.gamma_m1
    pressed = checked._work.forces.largest().pressed[[list(project.members).index(mid)
                                                      for mid in checked.left_out]].max(axis=1)
    assert checked.overloaded.keys() == {29, 30, 31, 40, 41, 42}
    assert {mid: times for mid, (times, _) in checked.overloaded.items()} == pytest.approx({
        mid: load / carries for mid, load in zip(checked.left_out, pressed, strict=True)
        if load > carries})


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
