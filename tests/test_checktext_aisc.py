"""What the checks to AISC 360-22 come to in words, tables and numbers (flexus.app.checktext, with
flexus.app.checknotes.aisc360): what test_checktext has for EN 1993-1-1."""

import math
import pickle
from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest

from flexus.app import checks, checktext, templates
from flexus.core import units
from flexus.core.combinations import Options, generate
from flexus.core.design import aisc360
from flexus.core.model.design import Design, MemberDesign
from flexus.core.model.loads import Combination, LoadCase, MemberLoad, NodeLoad
from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef
from flexus.core.sections import catalogues
from flexus.fea.analyses.sway import Sway

import test_checktext
from test_checks import beam
from test_checks_aisc import portal
from test_checktext import said, several

LAST = ("The checks leave out joints, bolt holes, torsion, loads that crush a web, deflections and "
        "fatigue. A qualified engineer has to look at the results.")
ON_TOP = ("Member 1 passes with its loads at mid-depth, which is where AISC 360 supposes them "
          "(F1), but may not if the loads push on the flange that is in compression. Type a lower "
          "Cb for it if they do.")
LEANS = ("The forces are of the structure as it leans under its loads, with 0.8 of its stiffness "
         "and with notional loads for columns that aren't quite upright (C2). ")
PLAIN = ("The forces are of the structure as it leans under its loads, with 0.8 of its stiffness "
         "(C2). ")
NONE = (" It has no notional loads (C2.2b): Flexus takes Z to be up, and nothing presses the frame "
        "down along it.")
LIES = ("The loads press the frame, or a part of it, onto its supports, along Y. Flexus takes Z to "
        "be up, and takes for gravity loads, which the notional loads go with (C2.2b), only those "
        "that press down along it. If this frame stands, draw it along Z.")
FALLS = ("The frame can't stand under the loads in Both as chapter C asks, with 0.8 of its "
         "stiffness: ")
SAYS = (" The checks there go by the forces in the frame as it was drawn, so they say too little.")


def in_aisc(project, code="aisc-lrfd"):
    project.set_design(Design(code))
    return project


@pytest.fixture(scope="module")
def office():
    project = templates.EXAMPLES["Office frame"]()
    return project, checks.check(project)


@pytest.fixture
def feet(office):
    units.use(office[0].units)


# ---- the summary -------------------------------------------------------------------------

def test_the_summary_of_the_office_frame(office, feet):
    project, checked = office
    assert checktext.summary(checked, project) == [
        "Office frame: 56 members checked to AISC 360-22, LRFD.",
        "Loads: 5 strength combinations, LRFD-1, LRFD-2, LRFD-3 and 2 more.",
        "",
        "MEMBER CHECKS",
        "All 56 pass.",
        "The highest utilisation of each section:",
        "W14x22: 0.90 in member 16, from bending with axial force (H1) in LRFD-2.",
        "W18x35: 0.64 in member 41, from bending with axial force (H1) in LRFD-2.",
        "W10x49: 0.38 in member 10, from bending with axial force (H1) in LRFD-2.",
        "HSS5x5x1/4: 0.07 in member 53, from bending with axial force (H1) in LRFD-1.",
        "",
        "SECOND-ORDER EFFECTS",
        f"{LEANS}It leans up to about 1.19 times as far as a first-order analysis says: under the "
        "loads in LRFD-2, where node 16 moves the most, along X.",
        checktext.floor_text(checked),  # its slabs aren't in the model
        "",
        "NOTES",
        f"• {LAST}"]


def test_the_summary_of_one_beam():
    lines, notes = said(beam(code="aisc-asd"))
    assert lines[:6] == [
        "Untitled: 1 member checked to AISC 360-22, ASD.",
        "Loads: 2 strength combinations, Dead alone and Both.",
        "",
        "MEMBER CHECKS",
        "Member 1 passes.",
        "Size: 0.91 in member 1, from bending with axial force (H1) in Both."]
    assert lines[lines.index("SECOND-ORDER EFFECTS") + 1] == (
        f"{PLAIN}It leans no further than a first-order analysis says.")
    assert notes == [ON_TOP, LAST]


# ---- how the frame leans -----------------------------------------------------------------

@pytest.mark.parametrize("factor, move, stands, wanted", [
    (12.5, (0, 1, 0), True, f"{LEANS}It leans up to about 1.11 times as far as a first-order "
                            "analysis says: under the loads in Both, where node 2 moves the most, "
                            "along Y."),
    (3.0, (0.8, 0.6, 0), True, f"{LEANS}It leans up to about 1.71 times as far as a first-order "
                               "analysis says: under the loads in Both, where node 2 moves the "
                               "most. That is a lot: stiffen it or brace it."),
    (1.2, (1, 0, 0), True, f"{LEANS}It is close to swaying over under the loads in Both, where "
                           "node 2 moves the most, along X. Stiffen it or brace it."),
    (1.1, (-1, 0, 0), False, f"{FALLS}it, or a part of it, sways over, and node 2 moves the most, "
                             f"along X. Stiffen it or brace it.{SAYS}"),
    (20.0, (-1, 0, 0), False, f"{FALLS}something in it buckles. A buckling study shows what."
                              f"{SAYS}")])
def test_how_far_the_frame_leans(factor, move, stands, wanted):
    project = beam(code="aisc-lrfd")
    checked = checks.check(project)
    factors, stands = np.array([math.inf, factor]), np.array([True, stands])
    leant = checked.leant._replace(stands=stands, amplified=np.where(
        stands, aisc360.amplified(project.design, factors), math.inf), along=np.full((2, 2), 0.002))
    checked = replace(checked, leant=leant,
                      sway=Sway(factors, [None, 2], np.array([(0, 0, 0), move], dtype=float)))
    assert checktext.sway_text(checked) == wanted
    lines = checktext.summary(checked, project)
    assert lines[lines.index("SECOND-ORDER EFFECTS") + 1] == wanted
    assert lines[4] == ("Member 1 passes." if stands.all() else
                        "The frame itself fails: it can't stand under the loads in Both. Its "
                        "members by themselves: member 1 passes.")
    typed = checktext.sway_text(replace(checked, typed_loads=True))
    assert "under the loads as chapter C" in typed or "under the loads, where" in typed
    if stands.all():  # without notional loads
        checked = replace(checked, leant=leant._replace(along=np.zeros((2, 2))))
        assert checktext.sway_text(checked) == wanted.replace(LEANS, PLAIN) + NONE


def test_level_beams_that_only_each_other_hold_are_told_of(office, feet):
    """In AISC's words: its forces are of the frame as it is drawn, with nothing that isn't."""
    project, checked = office
    text = checktext.floor_text(checked)
    assert text == (
        "Some level beams are held sideways by each other alone: they would go sideways together "
        "at 3.17 times the loads in LRFD-2. Node 29 moves the most, along Y. That is with all "
        "of the frame's stiffness: chapter C asks for 1.25 times the loads, as it takes 0.8 of its "
        "stiffness. Their buckling lengths take it that a floor, a roof or bracing holds them, but "
        "the forces are of the frame as it is drawn. If something holds them, put it in the "
        "model. If nothing does, brace them.")
    # A frame that can't stand for that is told what it is that buckles.
    k = checked.sway.floor.k
    stands = np.ones(len(checked.loads), dtype=bool)
    stands[k] = False
    falls = replace(checked, leant=checked.leant._replace(stands=stands),
                    sway=replace(checked.sway, floor=checked.sway.floor._replace(factor=0.9)))
    assert checktext.sway_text(falls) == (
        "The frame can't stand under the loads in LRFD-2 as chapter C asks, with 0.8 of its "
        "stiffness: level beams that only each other hold sideways go over together. Brace them, "
        f"or put in the model what holds them.{SAYS}")
    assert checktext.floor_text(falls).endswith(
        "If nothing does, they can't carry these loads as chapter C asks: brace them.")
    # Whether the beams hold goes by whether the frame stands, not by that factor alone: and it is
    # for them only if they are what is nearest to going over.
    assert checktext.floor_text(replace(falls, leant=checked.leant)).endswith(
        "If nothing does, brace them.")
    other = replace(falls, sway=replace(falls.sway, floor=falls.sway.floor._replace(factor=7.2)))
    assert checktext.floor_text(other).endswith("If nothing does, brace them.")
    # By ASD it asks for twice the loads: 1.6 times them, on 0.8 of the stiffness.
    service = replace(checked, code="aisc-asd")
    assert "chapter C asks for 2 times the loads, as it takes 0.8 of its stiffness and 1.6 times " \
        "the loads. " in checktext.floor_text(service)


def test_a_strut_that_sags_makes_the_frame_lean_further_than_is_said():
    """How far it leans goes by straight struts."""
    checked = checks.check(beam(code="aisc-lrfd"))
    sags = (" That is with its struts straight: one that it squeezes sags, and the frame leans "
            "further for it, which the forces have.")
    for part, says in ((0.95, False), (0.5, True)):
        leant = checked.leant._replace(sags=np.array([1.0, part]))
        assert checktext.sway_text(replace(checked, leant=leant)).endswith(sags) == says


def test_a_frame_that_is_drawn_upside_down():
    """Its columns stand on what is above them, and its loads push up."""
    project = portal("aisc-lrfd")
    up = checktext.sway_text(checks.check(project))
    assert up.startswith(f"{LEANS}It leans up to about 1.33 times")
    for nid, (x, y, z) in list(project.nodes.items()):
        project.update_node(nid, nid, (x, y, -z))
    for nid, load in list(project.load_cases[1].node_loads.items()):
        project.update_node_load(nid, nid, replace(load, fz=-load.fz), 1)
    for mid, load in list(project.load_cases[1].member_loads.items()):
        project.update_member_load(mid, mid, replace(load, wz=-load.wz), 1)
    assert checktext.sway_text(checks.check(project)) == up.replace(LEANS, PLAIN) + NONE


@pytest.mark.parametrize("load", [100e3, 2e6])
def test_a_frame_that_lies_down_may_be_one_that_stands(load):
    """How far it leans is said all the same, for one as simple as this."""
    stands, lies = (in_aisc(test_checktext.portal(lies=lies, load=load)) for lies in (False, True))
    for project in (stands, lies):
        project.add_combination(Combination("Both", "strength", {1: 1.0}))
    (upright, _), (flat, _) = said(stands), said(lies)
    place = upright.index("SECOND-ORDER EFFECTS") + 1
    assert LIES not in upright[place] and "node 2 moves the most, along X" in upright[place]
    assert flat[place] == f"{upright[place].replace(LEANS, PLAIN)} {LIES}"
    assert upright[place].startswith(
        f"{LEANS}It leans up to about 2.31 times" if load < 1e6 else
        f"{FALLS}it, or a part of it, sways over, and node 2 moves ")
    # Nor is there anything to say of it of one that nothing presses.
    up, _ = said(in_aisc(test_checktext.portal(lies=True, load=-load)))
    assert not any("draw it along Z" in line for line in up)


def test_a_frame_that_stands_under_none_of_its_loads():
    project = portal("aisc-asd", 12.0, down=1200.0)
    lines, _ = said(project)
    assert lines[4].startswith("The frame itself fails: it can't stand under the loads in Blown "
                               "and 1 other. Its members by themselves: ")
    assert lines[lines.index("SECOND-ORDER EFFECTS") + 1] == (
        "The frame can't stand under the loads in Blown as chapter C asks, with 0.8 of its "
        "stiffness: it, or a part of it, sways over, and node 2 moves the most, along X. Stiffen "
        f"it or brace it. Nor can it under 1 other.{SAYS}")


# ---- one member --------------------------------------------------------------------------

def test_the_calculation_of_a_floor_beam(office, feet):
    project, checked = office
    lines = checktext.calculation(checked, project, 16)
    assert lines[:9] == [
        "Member 16: W14x22, A992, slender.", "It passes: its utilisation is 0.90.", "",
        "CHECKS TO AISC 360-22, LRFD",
        "Bending, strong axis (F2): 0.90 in LRFD-2, 12.00 ft along it",
        "Shear, strong axis (G2): 0.20 in LRFD-2, at its start",
        "Bending with axial force (H1): 0.90 in LRFD-2", "The others come to less than 0.005.", ""]
    assert lines[9:12] == [
        "BENDING WITH AXIAL FORCE (H1) in LRFD-2",
        "The forces have in them notional loads of 0.002 times the gravity loads, along Y "
        "(C2.2b).",
        "Here x is the strong axis, the member's own y, and y the weak one, its z."]
    assert lines[12].split() == ["F_y", "50", "ksi"]
    assert lines[-1].split(maxsplit=2) == ["Utilisation", "0.9005", "P_r / (2 P_c) + M_rx / M_cx"]


def test_which_way_the_notional_loads_push():
    project = portal("aisc-lrfd")
    checked = checks.check(project)
    for column, along in ((1, "along -X"), (2, "along X")):  # towards the one that it leans on
        assert ("The forces have in them notional loads of 0.002 times the gravity loads, "
                f"{along} (C2.2b).") in checktext.calculation(checked, project, column)
    checked = checks.check(beam(code="aisc-lrfd"))
    words = checktext._notes_of(checked).on_forces
    outcome = checked.outcome(1)
    assert words(checked, outcome) == ""
    for along, text in (((0.0, -0.002), "along -Y"),
                        ((0.0012, 0.0016), "53.1° round from X towards Y"),
                        ((0.0012, -0.0016), "307° round from X towards Y")):
        assert words(checked, outcome._replace(along=along)) == (
            "The forces have in them notional loads of 0.002 times the gravity loads, "
            f"{text} (C2.2b).")


def test_which_axis_is_the_strong_one():
    for section, roll, text in (
            (SectionDef("box", dict(h=0.2, b=0.1, t=0.008)), 0.0,
             "Here x is the strong axis, the member's own y, and y the weak one, its z."),
            (SectionDef("box", dict(h=0.1, b=0.2, t=0.008)), 90.0,
             "Here x is the strong axis, the member's own z, and y the weak one, its y."),
            (SectionDef("pipe", dict(d=0.2, t=0.008)), 0.0, None)):
        project = beam(section, 4.0, roll, code="aisc-lrfd")
        lines = checktext.calculation(checks.check(project), project, 1)
        assert [line for line in lines if line.startswith("Here x is")] == ([text] if text else [])


def test_a_copy_has_the_same_words(office, feet):
    project, checked = office
    copy = pickle.loads(pickle.dumps(checked))
    assert checktext.summary(copy, project) == checktext.summary(checked, project)
    assert checktext.calculation(copy, project, 10) == checktext.calculation(checked, project, 10)
    assert checktext.table(copy, project) == checktext.table(checked, project)


# ---- the table ---------------------------------------------------------------------------

def test_the_table_has_the_classes_in_words(office, feet):
    project, checked = office
    table = checktext.table(checked, project)
    assert table.columns[:9] == ["Member", "Section", "Material", "Class", "Utilisation",
                                 "Governing check", "Clause", "Combination", "Along it (ft)"]
    assert table.columns[9:] == [check.name for check in aisc360.CHECKS]
    by = {row[0]: row for row in table.rows}
    assert len(by) == 56 and by[16][:9] == [
        16, "W14x22", "A992", "slender", pytest.approx(0.9005, abs=1e-4),
        "Bending with axial force", "H1", "LRFD-2", None]
    for row in table.rows:
        for place, cell in enumerate(row[1:], 1):
            assert isinstance(cell, str) == (place in table.texts)
    # One that isn't checked has none.
    project = in_aisc(several(2, 0))
    project.add_section("Angle", SectionDef("angle", dict(h=0.1, b=0.1, t=0.01)))
    project.update_member(2, 2, replace(project.members[2], section="Angle"))
    table = checktext.table(checks.check(project), project)
    assert table.rows[1][:7] == [2, "Angle", "Steel", "", None,
                                 "Not checked: section not covered yet", ""]


# ---- notes -------------------------------------------------------------------------------

def test_the_loads_the_checks_went_by():
    def generated(code):
        project = beam(code="aisc-lrfd")
        for cid in list(project.combinations):
            project.delete_combination(cid)
        project.generated_with = Options(code=code)
        for one in generate(project.load_cases, project.generated_with).combinations:
            project.add_combination(one)
        return project

    assert said(generated("lrfd-22"))[1] == [LAST]
    (note, last), those = said(generated("en-6.10"))[1], "AISC 360-22, LRFD"
    assert note.startswith("The combinations are from EN 1990") and those in note and last == LAST


def grown(project, *members):
    """``project`` with more members like that of beam(), each a (section, material, length) and
    what pushes its end, in N, positive for a push."""
    for mid, (section, material, length, push) in enumerate(members, 2):
        ends = 2 * mid - 1, 2 * mid
        for nid, x in zip(ends, (0.0, length), strict=True):
            project.add_node(nid, (x, 3.0 * mid, 0))
        project.add_support(ends[0], ("ux", "uy", "uz", "rx"))
        project.add_support(ends[1], ("uy", "uz", "rx"))
        project.add_member(mid, MemberDef(*ends, section, material))
        project.add_node_load(ends[1], NodeLoad(fx=-push), 1)
    return project


def test_members_more_slender_than_the_code_advises():
    """L / r over 200 in compression (E2) and over 300 in tension (D1)."""
    project = beam(code="aisc-lrfd")
    project.add_section("Rod", SectionDef("pipe", dict(d=0.0483, t=0.004)))  # r = 15.7 mm
    grown(project, ("Rod", "Steel", 3.3, 1e3), ("Rod", "Steel", 3.0, 1e3),
          ("Rod", "Steel", 4.8, -9e3), ("Rod", "Steel", 4.6, -9e3), ("Rod", "Steel", 3.4, 1e3))
    assert said(project)[1] == [
        "Members 2 and 6 are more slender than AISC 360 advises for members in compression: over "
        "200 (E2).",
        "Member 4 is more slender than AISC 360 advises for a member in tension: over 300 (D1).",
        LAST]


def test_lengths_that_were_typed_shorter_than_their_members_are_told_of():
    """C3 has a length go from one point that holds the member to the next. Whoever types half of a
    member's length for an effective length factor of 0.5 means something else."""
    def told(*typed):
        project = grown(beam(code="aisc-lrfd"), ("Size", "Steel", 6.0, 1e5),
                        ("Size", "Steel", 6.0, -1e5))
        for mid, its in enumerate(typed, 1):
            project.set_member_design(mid, its)
        return [note for note in said(project)[1] if "(C3)" in note]

    short = MemberDesign(length_z=3.0)
    assert told(short) == [
        "Member 1 has a typed buckling length shorter than it is, so the checks count on something "
        "that holds it on the way (C3). If only its ends do, type k instead."]
    assert told(short, MemberDesign(length_y=5.9)) == [
        "Members 1 and 2 have typed buckling lengths shorter than they are, so the checks count on "
        "something that holds them on the way (C3). If only their ends do, type k instead."]
    # Not of one that is as long, or that is held all along, or that has a k, or is pulled.
    assert not told(MemberDesign(length_y=6.0, length_z=6.5), MemberDesign(k_z=0.5), short)
    assert not told(MemberDesign(length_z=0.0, length_lt=0.0))


def test_loads_on_the_flange_in_compression_are_told_of_where_they_might_matter():
    """An IPE 500 of 6 m that passes at 0.91 has less of its strength left than that with them."""
    project = beam(code="aisc-asd")
    checked = checks.check(project)
    assert ON_TOP in checktext.notes(checked, project)
    left = aisc360.on_top(checked._work.steel[0], np.array([6.0]), project.design)[0]
    found = {term.symbol: term.value for term in checked.terms(1, "lateral")[0]}
    project.set_member_design(1, MemberDesign(moment_factor=float(left) * found["C_{b}"]))
    assert checks.check(deepcopy(project)).failing == [1]  # what the note says to do

    def told(typed=None, **more):
        project = beam(**{"code": "aisc-asd", **more})
        if typed:
            project.set_member_design(1, typed)
        return ON_TOP in said(project)[1]

    assert told(MemberDesign(loads_at="top")) and not told(MemberDesign(loads_at="centre"))
    assert not told(MemberDesign(moment_factor=1.1))  # whoever typed that has thought of it
    assert not told(MemberDesign(length_z=0.0, length_lt=0.0))  # it can't turn over
    assert not told(length=5.0) and not told(length=7.0)  # it passes anyway, or fails already


def test_only_loads_between_the_points_that_hold_a_beam_count_for_that():
    """Not what acts where it is held, nor its weight, which acts at mid-depth."""
    project = Project()
    project.set_design(Design("aisc-asd"))
    project.add_material("Steel", MaterialDef(210e9, 0.3, grade="S235"))
    project.add_section("Size", catalogues.lookup("IPE 500"))
    for nid, x in ((1, 0.0), (2, 3.0), (3, 6.0)):
        project.add_node(nid, (x, 0, 0))
    for mid in (1, 2):
        project.add_member(mid, MemberDef(mid, mid + 1, "Size", "Steel"))
    project.add_support(1, ("ux", "uy", "uz", "rx"))
    project.add_support(3, ("uy", "uz", "rx"))
    project.update_load_case(1, LoadCase("Dead", "dead", self_weight=True))
    project.add_combination(Combination("All", "strength", {1: 1.0}))
    for nid, moment in ((1, 215e3), (3, -215e3)):
        project.add_node_load(nid, NodeLoad(my=moment), 1)
    wanted = ON_TOP.replace("Member 1 passes with its", "Members 1 and 2 pass with their").replace(
        "for it if", "for them if")

    def told(change=None):
        some = deepcopy(project)
        if change:
            change(some)
        return wanted in said(some)[1]

    assert 0.9 < checks.check(project).utilisation.max() < 1 and not told()
    assert told(lambda some: some.add_node_load(2, NodeLoad(fz=-1.0), 1))
    assert told(lambda some: some.add_member_load(2, MemberLoad(wz=-1.0), 1))


def test_sections_and_steels_that_the_code_is_not_for():
    project = beam(code="aisc-lrfd")
    project.add_section("Thin", SectionDef("pipe", dict(d=0.8, t=0.0016)))
    project.add_section("Slim", SectionDef("i", dict(h=1.6, b=0.3, tw=0.0055, tf=0.02, r=0.0),
                                           made="welded"))
    project.add_material("Alloy", MaterialDef(70e9, 0.3, grade="S235"))
    project.add_material("Q890", MaterialDef(210e9, 0.3, strengths=((None, 890e6, None),)))
    project.add_section("Wide", SectionDef("i", dict(h=1.6, b=0.1, tw=0.0085, tf=0.012, r=0.0),
                                           made="welded"))
    grown(project, ("Thin", "Steel", 2.0, 1e3), ("Slim", "Steel", 2.0, 1e3),
          ("Size", "Alloy", 2.0, 1e3), ("Size", "Q890", 2.0, -200e3), ("Size", "Q890", 2.0, 1e3),
          ("Wide", "Steel", 2.0, 1e3))
    assert said(project)[1] == [
        "Member 2 is a tube with a wall thinner than AISC 360 has rules for (E7.2, F8). A lower "
        "strength was taken for the steel, that at which they begin.",
        "Member 3 has a web more slender than AISC 360 allows (F13.2).",
        "Member 7 has a slender web of more than 10 times the area of a flange, which AISC 360 "
        "doesn't allow (F13.2).",
        "Alloy isn't as stiff as steel is: its E is 70 GPa. The checks are for steel alone.",
        "Q890 is stronger than the steels that AISC 360 is for (A3.1).",
        "Q890 has no tensile strength, so the checks can't say whether its members break before "
        "they yield (D2).", LAST]
    # With nothing pulling on it, its tensile strength doesn't matter.
    project.update_node_load(10, 10, NodeLoad(fx=-1e3), 1)
    assert not any("tensile strength" in note for note in said(deepcopy(project))[1])


def test_the_corners_that_were_not_typed_are_told_of():
    project, sizes = in_aisc(several(5, 0)), dict(h=0.2, b=0.1, t=0.008)
    for mid, (name, section) in enumerate((
            ("Tube A", SectionDef("box", dict(sizes))),
            ("Hot", SectionDef("box", dict(sizes), made="hot")),
            ("Plates", SectionDef("box", dict(sizes), made="welded")),
            ("Listed", catalogues.lookup("HSS8x4x5/16")),
            ("Typed", SectionDef("box", dict(sizes, ro=0.016, ri=0.008), made="cold"))), 1):
        project.add_section(name, section)
        project.update_member(mid, mid, replace(project.members[mid], section=name))
    notes = said(project)[1]
    assert notes == [
        "The corner radii of Tube A aren't typed. The checks took its outer corners as round as "
        "AISC does, twice the wall's thickness, with a little less steel than the analysis has.",
        LAST]


def test_the_walls_of_european_tubes_are_told_of():
    project = several(5, 0)
    for mid, name in enumerate(("RHS 200x100x8", "CHS 168.3x8", "HSS8x4x5/16", "Pipe 8 XS"), 1):
        found = catalogues.lookup(name)
        project.add_section(name, SectionDef(found.shape, dict(found.params), found.size))
        project.update_member(mid, mid, replace(project.members[mid], section=name))
    assert not any("0.93" in note for note in said(deepcopy(project))[1])  # not by Eurocode 3
    assert said(in_aisc(project))[1] == [
        "The walls of RHS 200x100x8 and CHS 168.3x8 count as 0.93 times as thick as they are "
        "called, as AISC 360 has it for most tubes (B4.2). The checks went by that, and so did "
        "the analysis for them.", LAST]


def test_torsion_is_told_of_sooner_for_an_i_than_for_a_tube():
    """The code itself leaves out up to 20 % of a tube's strength in torsion (H3.2)."""
    project = in_aisc(several(3, 0))
    project.add_section("Tube", SectionDef("box", dict(h=0.2, b=0.2, t=0.008), made="hot"))
    project.update_member(2, 2, replace(project.members[2], section="Tube"))
    checked = checks.check(project)

    def notes(*torsion):
        twisted = replace(checked, torsion=np.array(torsion), torsion_by=np.array([0, 1, 1]))
        return checktext.notes(twisted, project)

    assert notes(0.04, 0.19, 0.0) == [LAST]
    assert notes(0.04, 0.24, 0.0)[0] == (
        "Torsion takes 24 % of the steel's strength in shear in member 2 in Both, which no check "
        "has in it.")
    assert notes(0.08, 0.19, 0.0)[0] == (
        "Torsion takes 8 % of the steel's strength in shear in member 1 in Dead alone, which no "
        "check has in it.")
    assert notes(0.08, 0.24, 0.06)[0] == (
        "Torsion takes up to 24 % of the steel's strength in shear, in member 2 in Both, which no "
        "check has in it. It is over 5 %, or 20 % of a tube's (H3.2), in 3 members.")


def test_a_length_of_nothing_has_numbers_too():
    """Of a member held all along: no E over a length of 0 in what is printed."""
    project = beam(code="aisc-lrfd")
    project.set_member_design(1, MemberDesign(length_z=0.0, length_lt=0.0))
    checked = checks.check(project)
    lines = checktext.calculation(checked, project, 1, "compression_weak")
    assert not any("inf" in line or "nan" in line for line in lines)
