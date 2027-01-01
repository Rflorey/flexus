"""What the checks of a project's members come to in words, tables and numbers
(flexus.app.checktext), and that all of it can be told from a copy, as a job returns one."""

import pickle
from dataclasses import replace

import numpy as np
import pytest

from flexus.app import checks, checktext, design, templates
from flexus.app.checks import Outcome
from flexus.core import units
from flexus.core.combinations import Options, generate
from flexus.core.design import en1993
from flexus.core.design.checks import Term
from flexus.core.model.common import ProjectError
from flexus.core.model.design import Design, MemberDesign
from flexus.core.model.loads import Combination, LoadCase, MemberLoad, NodeLoad
from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef
from flexus.core.sections import catalogues
from flexus.fea.analyses.sway import Floor, Sway

from test_checks import MOVES, beam

LAST = ("The checks leave out joints, bolt holes, torsion, loads that crush a web, the frame's "
        "imperfections (5.3.2), deflections and fatigue. A qualified engineer has to look at the "
        "results.")


@pytest.fixture(scope="module")
def bridge():
    project = templates.EXAMPLES["Footbridge 36 m"]()
    return project, checks.check(project)


def said(project):
    checked = checks.check(project)
    return checktext.summary(checked, project), checktext.notes(checked, project)


# ---- parts of a sentence -----------------------------------------------------------------

@pytest.mark.parametrize("ratio, text", [
    (0.0, "0.00"), (0.6693, "0.67"), (0.996, "1.00"), (1.0, "1.00"), (1 + 1e-6, "1.001"),
    (1.0004, "1.001"), (1.0043, "1.005"), (1.006, "1.01"), (12.345, "12.35"), (123.45, "123.5")])
def test_a_ratio_never_hides_that_it_is_over_1(ratio, text):
    assert checktext.ratio_text(ratio) == text


def test_a_check_and_a_number_in_a_sentence():
    names = [checktext.check_text(check) for check in en1993.CHECKS]
    assert names[0] == "tension (6.2.3)"
    assert "bending, shear and axial force (6.2.10)" in names
    assert "bending and compression about z (6.3.3)" in names
    term = Term("N_{b,y,Rd}", 410.2e3, "force", "χ_{y} A f_{y} / γ_{M1}")
    assert checktext.formula_text(term.symbol) == "N_b,y,Rd"
    assert checktext.formula_text(term.formula) == "χ_y A f_y / γ_M1"
    assert checktext.formula_text("(M / N)^{α}") == "(M / N)^α"
    assert checktext.value_text(term) == "410.2 kN"
    assert checktext.value_text(Term("χ_{y}", 0.8126)) == "0.8126"


def test_where_a_check_is():
    checked = checks.check(beam())
    shear, bent = checked.checks[4], checked.checks[2]
    for x, text in ((0.0, " in Both, at its start"), (6.0, " in Both, at its end"),
                    (3.0, " in Both, 3.00 m along it"), (None, " in Both")):
        assert checktext.where_text(checked, 1, Outcome(bent, 0.5, 1, x, 1)) == text
    checked = replace(checked, typed_loads=True)
    assert checktext.where_text(checked, 1, Outcome(shear, 0.5, 0, 0.0, 1)) == " at its start"
    assert checktext.where_text(checked, 1, Outcome(shear, 0.5, 0, None, 1)) == ""


# ---- the summary -------------------------------------------------------------------------

def test_the_summary_of_the_footbridge(bridge):
    project, checked = bridge
    lines = checktext.summary(checked, project)
    assert lines == [
        "Footbridge 36 m: 109 of 131 members checked to EN 1993-1-1:2005.",
        "Loads: 10 strength combinations, ULS-1, ULS-2, ULS-3 and 7 more.",
        "",
        "MEMBER CHECKS",
        "All 109 pass. 22 members weren't checked.",
        "The highest utilisation of each section:",
        "CHS 114.3x6: 0.67 in member 71, from bending and compression about y (6.3.3) in ULS-1.",
        "CHS 168.3x8: 0.45 in member 19, from tension (6.2.3) in ULS-1, at its start.",
        "IPE 300: 0.20 in member 101, from bending and compression about z (6.3.3) in ULS-1.",
        "",
        "SWAY",
        "The frame, or a part of it, would sway over at 1.71 times the loads in ULS-1 (αcr, "
        "5.2.1). Node 45 moves the most, along Y. Below 3, what swaying adds to the moments takes "
        "an analysis that Flexus can't do yet (5.2.2), so these checks don't say enough. Stiffen "
        "the frame or brace it. For a simple one, it will also do to check the members that sway "
        "with the buckling lengths of a buckling study (5.2.2(3)).",
        "",
        "NOTES",
        "• Members 25 to 46 weren't checked, as their buckling lengths need a look first. Nothing "
        "holds members 25 to 46 sideways, so each counts as part of one 33.00 m strut. Type their "
        "length about z, or take it from the buckling study.",
        "• Members 97 to 105 count as class 4: a part of the section is so slender that it buckles "
        "before the steel yields. The checks of cross-sections took a lower strength for the "
        "steel, that at which the section is of class 3 (5.5.2(9)). Those of buckling took the "
        "part of the section that still acts (EN 1993-1-5, 4.4).",
        f"• {LAST}"]


def test_the_summary_of_one_beam():
    lines, notes = said(beam())
    assert lines[:6] == [
        "Untitled: 1 member checked to EN 1993-1-1:2005.",
        "Loads: 2 strength combinations, Dead alone and Both.",
        "",
        "MEMBER CHECKS",
        "Member 1 passes.",
        "Size: 0.88 in member 1, from bending and compression about z (6.3.3) in Both."]
    assert "SWAY" not in lines and notes == [LAST]
    lines, _ = said(beam("IPE 200"))
    assert "Member 1 fails." in lines


def several(count, fails):
    """A row of separate beams, the first of which carry too much."""
    project = beam()
    project.add_section("Small", replace(project.sections["Size"], params=dict(
        project.sections["Size"].params, h=0.2, b=0.1, tw=0.006, tf=0.0085, r=0.012)))
    for mid in range(2, count + 1):
        ends = 2 * mid - 1, 2 * mid
        for nid, x in zip(ends, (0.0, 6.0), strict=True):
            project.add_node(nid, (x, 3.0 * mid, 0))
            project.add_support(nid, (*MOVES, "rx"))
        project.add_member(mid, MemberDef(*ends, "Size", "Steel"))
        project.add_member_load(mid, MemberLoad(wz=-1e3 * mid), 1)
    for mid in range(1, fails + 1):
        project.update_member(mid, mid, replace(project.members[mid], section="Small"))
    return project


@pytest.mark.parametrize("fails, text", [
    (0, "All 12 pass."), (1, "1 of 12 fail: member 1."), (2, "2 of 12 fail: members 2 and 1."),
    (3, "3 of 12 fail: members 3, 2 and 1.")])
def test_which_members_fail_the_worst_first(fails, text):
    project = several(12, fails)
    for mid in range(2, fails + 1):  # what a small one can't carry
        project.update_member_load(mid, mid, MemberLoad(wz=-40e3 - 1e3 * mid), 1)
    lines, _ = said(project)
    assert lines[4] == text


def test_of_many_members_that_fail_the_worst_are_named():
    project = several(12, 12)
    for mid in range(2, 13):
        project.update_member_load(mid, mid, MemberLoad(wz=-40e3 - 5e3 * mid), 1)
    checked = checks.check(project)
    worst = checked.worst()[:8]
    names = f"{', '.join(map(str, worst[:7]))} and {worst[7]}"
    assert len(checked.failing) == 12
    assert checktext.summary(checked, project)[4] == (
        f"12 of 12 fail, the worst of them members {names}.")


def test_only_the_highest_sections_are_listed():
    project = several(14, 0)
    size = project.sections["Size"]
    for mid in range(1, 15):
        name = f"S{mid}"
        project.add_section(name, size)
        project.update_member(mid, mid, replace(project.members[mid], section=name))
    lines, _ = said(project)
    assert sum(line.startswith("S") and " in member " in line for line in lines) == 10
    assert "4 more sections have lower ones." in lines


# ---- sway --------------------------------------------------------------------------------

def swaying(*factors, move=(1, 0, 0)):
    """A Sway of combinations with these ``factors``."""
    return Sway(np.array(factors), [7 if factor < np.inf else None for factor in factors],
                np.array([move if factor < np.inf else (0, 0, 0) for factor in factors], float))


@pytest.mark.parametrize("factor, move, wanted", [
    (18.12, (0, 1, 0), "The frame, or a part of it, would sway over at 18.1 times the loads in "
                       "Both (αcr, 5.2.1). Node 7 moves the most, along Y. From 10 on, what "
                       "swaying adds to the moments may be left out, as it is here."),
    # it goes by what it shows
    (9.996, (0.6, 0.8, 0), "The frame, or a part of it, would sway over at 10 times the loads in "
                           "Both (αcr, 5.2.1). Node 7 moves the most. From 10 on, what swaying "
                           "adds to the moments may be left out, as it is here."),
    (9.94, (1, 0, 0), "The frame, or a part of it, would sway over at 9.94 times the loads in Both "
                      "(αcr, 5.2.1). Node 7 moves the most, along X. Below 10, what swaying adds "
                      "to the moments counts: about 11 % of those from loads that move the "
                      "frame sideways (5.2.2). These checks leave it out, so stiffen the frame or "
                      "brace it, or allow for it."),
    (3.2, (-0.98, 0.2, 0), "The frame, or a part of it, would sway over at 3.2 times the loads in "
                           "Both (αcr, 5.2.1). Node 7 moves the most, along X. Below 10, what "
                           "swaying adds to the moments counts: about 45 % of those from loads "
                           "that move the frame sideways (5.2.2). These checks leave it out, so "
                           "stiffen the frame or brace it, or allow for it."),
    (2.5, (0, 0, -1), "The frame, or a part of it, would sway over at 2.5 times the loads in Both "
                      "(αcr, 5.2.1). Node 7 moves the most, along Z. Below 3, what swaying adds to "
                      "the moments takes an analysis that Flexus can't do yet (5.2.2), so these "
                      "checks don't say enough. Stiffen the frame or brace it. For a simple one, "
                      "it will also do to check the members that sway with the buckling lengths of "
                      "a buckling study (5.2.2(3))."),
    (0.8, (1, 0, 0), "The frame, or a part of it, sways over under the loads in Both, at 0.8 times "
                     "them (αcr, 5.2.1). Node 7 moves the most, along X. It can't carry them: "
                     "stiffen it or brace it.")])
def test_how_near_the_frame_is_to_swaying(factor, move, wanted):
    project = beam()
    checked = replace(checks.check(project), sway=swaying(np.inf, factor, move=move))
    assert checktext.sway_text(checked) == wanted
    lines = checktext.summary(checked, project)
    assert lines[lines.index("SWAY") + 1] == wanted
    alone = replace(checked, typed_loads=True)
    assert "the loads (αcr" in checktext.sway_text(alone) or "under the loads, at" in (
        checktext.sway_text(alone))


def test_a_frame_that_sways_over_fails_whatever_its_members_carry():
    project = beam()
    checked = checks.check(project)
    for factors, loads in (([0.9, 0.8], "the loads in Both and 1 other"),
                           ([0.7, 0.8], "the loads in Dead alone and 1 other"),
                           ([1.2, 0.8], "the loads in Both")):
        falls = replace(checked, sway=swaying(*factors))
        assert checktext.verdict(falls) == (
            f"The frame itself fails: it can't stand under {loads}. Its members by themselves: "
            "member 1 passes.")
        assert falls.unstable[0] == falls.sway.lowest
        assert "The frame itself fails" in checktext.summary(falls, project)[4]


def test_a_frame_that_is_about_to_sway_over_is_told_so():
    """At just its loads, too."""
    checked = checks.check(beam())
    for factor, says in ((1.0004, "would sway over at 1 times the loads"),
                         (0.9996, "would sway over at 1 times the loads"),
                         (0.998, "sways over under the loads in Dead alone, at 0.998 times them")):
        assert says in checktext.sway_text(replace(checked, sway=swaying(factor, np.inf)))


def test_the_results_speak_of_the_combination_that_sways_the_frame_first():
    checked = checks.check(beam())
    names = [loads.name for loads in checked.loads]
    for factors, place in (((12.5, 13.0), 0), ((14.0, 12.5), 1), ((np.inf, 30.0), 1)):
        text = checktext.sway_text(replace(checked, sway=swaying(*factors)))
        assert f" at {factors[place]:g} times the loads in {names[place]} " in text


@pytest.mark.parametrize("factor, move, wanted", [
    (0.6391, (0, 1, 0), "Some level beams are held sideways by each other alone: they would go "
                        "sideways together at 0.639 times the loads in Dead alone. Node 7 moves "
                        "the most, along Y. The checks take it that a floor, a roof or bracing "
                        "holds them. If nothing does, they can't carry these loads: brace them."),
    # it goes by what it shows
    (0.9996, (0.6, 0.8, 0), "Some level beams are held sideways by each other alone: they would go "
                            "sideways together at 1 times the loads in Dead alone. Node 7 moves "
                            "the most. The checks take it that a floor, a roof or bracing holds "
                            "them. If nothing does, brace them.")])
def test_level_beams_that_only_each_other_hold(factor, move, wanted):
    """It goes by itself under how near the frame is to swaying over, or stands alone there."""
    project = beam()
    checked = checks.check(project)
    assert checktext.floor_text(checked) == ""
    floor = Floor(factor, 0, 7, np.array(move, dtype=float))
    for sways in (swaying(np.inf, 12.0), swaying(np.inf, np.inf)):
        its = replace(checked, sway=replace(sways, floor=floor))
        assert checktext.floor_text(its) == wanted
        lines = checktext.summary(its, project)
        at = lines.index("SWAY") + 1
        assert lines[at:lines.index("", at)] == [
            text for text in (checktext.sway_text(its), wanted) if text]
    alone = checktext.floor_text(replace(its, typed_loads=True))
    assert alone == wanted.replace(" in Dead alone", "")


def test_the_floors_of_the_examples(bridge):
    """Slabs hold those of the office frame. The cross-beams of the bridge aren't any, as its
    chords are braced between them."""
    office = templates.EXAMPLES["Office frame"]()
    office.set_design(Design("en-1993"))
    text = checktext.floor_text(checks.check(office))
    assert "at 3.17 times the loads in LRFD-2. Node 29 moves the most, along Y. " in text
    assert text.endswith("If nothing does, brace them.")
    assert checktext.floor_text(bridge[1]) == ""


def portal(lies=False, load=100e3):
    """Two columns 6 m high on pins with a beam of 8 m between them, and a ``load`` on each. It
    stands along Z, or lies down as one does that is drawn as if Y were up."""
    project = Project()
    project.set_design(Design("en-1993"))
    project.add_material("Steel", MaterialDef(210e9, 0.3, grade="S355"))
    for name, size in (("Column", "HEA 160"), ("Beam", "IPE 300")):
        project.add_section(name, catalogues.lookup(size))
    for nid, (x, up) in enumerate(((0, 0), (0, 6), (8, 6), (8, 0)), 1):
        project.add_node(nid, (x, up, 0) if lies else (x, 0, up))
        project.add_support(nid, ("uz" if lies else "uy", *(
            ("ux", "uy" if lies else "uz", "rx", "ry" if lies else "rz") if up == 0 else ())))
        if up:
            project.add_node_load(nid, NodeLoad(**{"fy" if lies else "fz": -load}))
    for mid, (one, other, name) in enumerate(
            ((1, 2, "Column"), (2, 3, "Beam"), (4, 3, "Column")), 1):
        project.add_member(mid, MemberDef(one, other, name, "Steel", roll=90.0 if lies else 0.0))
    return project


def test_a_frame_that_lies_down_may_be_one_that_stands():
    """The same frame, drawn both ways. Flexus finds how so simple a one sways, either way."""
    stands, lies = portal(), portal(lies=True)
    checked = checks.check(lies)
    assert checks.check(stands).ratios == pytest.approx(checked.ratios, abs=1e-6)
    text = ("The loads press the frame, or a part of it, onto its supports, along Y. Flexus takes "
            "Z to be up, and so the columns of such a frame to be level beams. If this frame "
            "stands, draw it along Z.")
    for project, warned in ((stands, False), (lies, True)):
        lines, _ = said(project)
        its = lines[lines.index("SWAY") + 1]
        assert "would sway over at 2.21 times the loads (αcr, 5.2.1). Node " in its
        assert "moves the most, along X. " in its and its.endswith(text) == warned
        assert warned or text not in its
    missed = replace(checked.sway, factors=np.array([np.inf]), nodes=[None])
    assert checktext.sway_text(replace(checked, sway=missed)) == text
    stiff = replace(checked.sway, factors=np.array([12.0]))
    assert "may be left out" not in checktext.sway_text(replace(checked, sway=stiff))
    # Nor is there anything to say of one that nothing presses.
    assert "SWAY" not in said(portal(lies=True, load=-100e3))[0]


@pytest.mark.parametrize("load, says", [
    (5e3, "would sway over at 2.21 times the loads (αcr, 5.2.1). Node 2 moves the most, along X."),
    (200e3, "stiffen it or brace it. The loads press")])
def test_a_post_that_stands_says_nothing_of_a_frame_that_lies_beside_it(load, says):
    """Whichever of them sways first."""
    project = portal(lies=True)
    project.add_node(5, (20, 0, 0))
    project.add_node(6, (20, 0, 5))
    project.add_member(4, MemberDef(5, 6, "Column", "Steel"))
    project.add_support(5, ("ux", "uy", "uz", "rx", "ry", "rz"))
    project.add_node_load(6, NodeLoad(fz=-load))
    text = checktext.sway_text(checks.check(project))
    assert says in text and ("Node 6 moves the most" in text) == (load > 1e5)
    assert text.endswith("draw it along Z.")


# ---- notes -------------------------------------------------------------------------------

def test_the_loads_the_checks_went_by():
    project = beam()
    for cid in (1, 2):
        project.delete_combination(cid)
    lines, notes = said(project)
    assert notes[0] == ("There are no combinations for strength, so all the loads were taken "
                        "together, just as they are. Generate the combinations of EN 1990, then "
                        "check again.")
    assert not any(line.startswith("Loads") for line in lines)

    def generated(code):
        project = beam()
        for cid in list(project.combinations):
            project.delete_combination(cid)
        project.generated_with = Options(code=code)
        for one in generate(project.load_cases, project.generated_with).combinations:
            project.add_combination(one)
        return project

    assert said(generated("en-6.10"))[1] == [LAST]
    assert said(generated("lrfd-22"))[1] == [
        "The combinations are from AISC LRFD, ASCE 7-22, which doesn't go with EN "
        "1993-1-1:2005. Generate the combinations of EN 1990, or choose another design code.",
        LAST]
    project = generated("en-6.10")
    project.add_load_case(LoadCase("Wind", "wind"))
    assert said(project)[1] == [
        "The combinations were generated before the load cases changed, so one that matters may "
        "be missing. Generate them again.", LAST]


def test_why_members_were_not_checked():
    project = several(6, 0)
    project.add_section("Angle", SectionDef("angle", dict(h=0.1, b=0.1, t=0.01)))
    project.add_material("Plain", MaterialDef(210e9, 0.3))
    project.update_member(2, 2, replace(project.members[2], section="Angle"))
    for mid in (4, 5):
        project.update_member(mid, mid, replace(project.members[mid], material="Plain"))
    lines, notes = said(project)
    assert lines[0].startswith("Untitled: 3 of 6 members checked")
    assert notes == [
        "Member 2 wasn't checked: the checks cover I and H sections, and round and rectangular "
        "tubes so far.",
        "Members 4 and 5 weren't checked: Plain has no strength. Give it a steel grade, or type "
        "its strength.", LAST]
    # A grade whose strengths stop at a thickness that its members are over.
    project.update_material("Plain", "Plain", replace(
        project.materials["Plain"], strengths=((0.01, 355e6, 470e6),)))
    project.update_member(5, 5, replace(project.members[5], material="Steel"))
    assert said(project)[1][1] == (
        "Member 4 wasn't checked: Plain has no strength for parts as thick as its. Give it a "
        "steel grade, or type its strength.")


def test_members_that_would_fail_are_told_of_though_no_check_was_made():
    project = several(4, 0)
    project.add_section("Angle", SectionDef("angle", dict(h=0.1, b=0.1, t=0.01)))
    project.update_member(2, 2, replace(project.members[2], section="Angle"))
    project.add_node_load(4, NodeLoad(fx=-300e3), 1)
    project.update_support(4, 4, ("uy", "uz", "rx"))
    lines, notes = said(project)
    assert lines[4] == "All 3 pass. 1 member wasn't checked, and it would fail."
    assert notes[1] == (
        "Member 2 would fail, which no check says: it is squeezed in Dead alone by 9.98 times the "
        "most that EN 1993-1-1 lets any strut so slender carry (6.3.1). The checks of the other "
        "members count on it all the same.")
    for mid in (3, 4):
        project.update_member(mid, mid, replace(project.members[mid], section="Angle"))
    assert said(project)[0][4] == (
        "Member 1 passes. 3 members weren't checked, and 1 of them would fail.")
    for nid in (6, 8):
        project.add_node_load(nid, NodeLoad(fx=-1e6), 1)
        project.update_support(nid, nid, ("uy", "uz", "rx"))
    project.combinations.clear()
    lines, notes = said(project)
    assert lines[3] == "Member 1 passes. 3 members weren't checked, and all of them would fail."
    assert notes[2] == (
        "Members 2 to 4 would fail, which no check says: member 3 is squeezed by 24.6 times the "
        "most that EN 1993-1-1 lets any strut so slender carry (6.3.1). The checks of the other "
        "members count on them all the same.")


def test_lengths_that_need_a_look(bridge, monkeypatch):
    """The bridge's top chords, which nothing holds sideways, and members with more reasons than
    a person would read."""
    project, checked = bridge
    assert checktext.left_out_text(project, 25, design.LENGTH) == (
        "Member 25 wasn't checked, as its buckling lengths need a look first. Nothing holds "
        "members 25 to 46 sideways, so each counts as part of one 33.00 m strut. Type their length "
        "about z, or take it from the buckling study.")
    doubts = [design.Doubt((mid,), "z", "sideways", float(mid)) for mid in range(25, 30)]
    monkeypatch.setattr(design, "doubts", lambda project: doubts)
    found = [note for note in checktext.notes(checked, project) if "sideways" in note or
             "length to look at" in note]
    assert found[0].startswith("Members 25 to 46 weren't checked, as their buckling lengths need a "
                               "look first. Nothing holds member 25 sideways, so it counts as part "
                               "of one 25.00 m strut.")
    assert [note[:29] for note in found[1:3]] == ["Nothing holds member 26 sidew",
                                                  "Nothing holds member 27 sidew"]
    assert found[3:] == ["2 more members have a buckling length to look at."]


def test_sections_and_steels_that_the_code_is_not_for():
    project = beam()
    project.add_section("Thin", SectionDef("box", dict(h=0.1, b=0.1, t=0.0025), made="cold"))
    project.add_section("Slender", SectionDef("pipe", dict(d=0.4, t=0.004)))
    project.add_material("Alloy", MaterialDef(70e9, 0.3, grade="S235"))
    project.add_material("Q690", MaterialDef(210e9, 0.3, strengths=((None, 690e6, 770e6),)))
    for mid, (section, material) in enumerate((("Thin", "Steel"), ("Slender", "Steel"),
                                               ("Size", "Alloy"), ("Size", "Q690")), 2):
        ends = 2 * mid - 1, 2 * mid
        for nid, x in zip(ends, (0.0, 2.0), strict=True):
            project.add_node(nid, (x, 3.0 * mid, 0))
            project.add_support(nid, (*MOVES, "rx"))
        project.add_member(mid, MemberDef(*ends, section, material))
        project.add_member_load(mid, MemberLoad(wz=-1e3), 1)
    _, notes = said(project)
    assert notes == [
        "Member 3 counts as class 4: a part of the section is so slender that it buckles before "
        "the steel yields. The checks took a lower strength for the steel, that at which the "
        "section is of class 3 (5.5.2(9)).",
        "Member 2 has parts thinner than 3 mm, which EN 1993-1-1 isn't for (1.1.2).",
        "The corner radii of Thin aren't typed. The checks took those of a cold formed tube "
        "(EN 10219-2), with a little less steel than the analysis has. Type the radii, or say that "
        "it is hot finished.",
        "Alloy isn't as stiff as steel is: its E is 70 GPa. The checks are for steel alone.",
        "Q690 is stronger than S460, the strongest steel that EN 1993-1-1 is for (3.2.1).",
        LAST]


def test_how_slender_sections_were_checked():
    """Two I sections, and one with a round tube, for which EN 1993-1-5 has no widths."""
    project = several(3, 0)
    project.update_material("Steel", "Steel", MaterialDef(210e9, 0.3, grade="S355"))
    project.add_section("Tube", SectionDef("pipe", dict(d=0.4, t=0.004)))
    for mid in (2, 3):
        project.update_support(2 * mid, 2 * mid, ("uy", "uz", "rx"))
        project.add_node_load(2 * mid, NodeLoad(fx=-100e3), 1)
    text = ("Members 2 and 3 count as class 4: a part of the section is so slender that it buckles "
            "before the steel yields. The checks of cross-sections took a lower strength for the "
            "steel, that at which the section is of class 3 (5.5.2(9)). Those of buckling took the "
            "part of the section that still acts (EN 1993-1-5, 4.4)")
    assert said(project)[1] == [f"{text}.", LAST]
    project.update_member(3, 3, replace(project.members[3], section="Tube"))
    assert said(project)[1] == [f"{text}, but in round tubes the lower strength.", LAST]


def test_the_corners_that_were_not_typed_are_told_of():
    project = several(6, 0)
    sizes, listed = dict(h=0.2, b=0.1, t=0.008), catalogues.lookup("SHS 200x200x12.5")
    for mid, (name, section) in enumerate((
            ("Tube A", SectionDef("box", dict(sizes))),
            ("Hot", SectionDef("box", dict(sizes), made="hot")),
            ("Plates", SectionDef("box", dict(sizes), made="welded")),
            ("Tube B", SectionDef("box", dict(sizes, t=0.006), made="cold")),
            ("Listed", listed), ("Tube C", replace(listed, made="cold"))), 1):
        project.add_section(name, section)
        project.update_member(mid, mid, replace(project.members[mid], section=name))
    assert said(project)[1][0] == (
        "The corner radii of Tube A, Tube B and Tube C aren't typed. The checks took those of cold "
        "formed tubes (EN 10219-2), with a little less steel than the analysis has. Type the "
        "radii, or say that they are hot finished.")


def test_a_web_that_shear_can_buckle_needs_stiffeners():
    """W16x26 of S355, whose web has hw / tw = 60, over 72 ε = 58.6."""
    project = several(3, 0)
    project.add_material("Strong", MaterialDef(210e9, 0.3, grade="S355"))
    found = catalogues.lookup("W16x26")
    project.add_section("Slim", SectionDef(found.shape, dict(found.params), found.size))
    project.update_member(2, 2, replace(project.members[2], section="Slim", material="Strong"))
    checked = checks.check(project)
    webs = [note for note in checktext.notes(checked, project) if "shear can buckle" in note]
    assert webs == ["Member 2 has a web so slender that shear can buckle it. It needs stiffeners "
                    "at its supports, which the checks count on (EN 1993-1-5, 5.1)."]
    # One that has no shear doesn't need them.
    row, columns = checked.row[2], [checked.columns[key] for key in ("shear_z", "shear_y")]
    ratios = checked.ratios.copy()
    ratios[row, columns] = 0
    still = replace(checked, ratios=ratios)
    assert not any("shear can buckle" in note for note in checktext.notes(still, project))


def test_torsion_is_told_of():
    checked = checks.check(several(4, 0))
    twisted = replace(checked, torsion=np.array([0.01, 0.23, 0.0, 0.08]),
                      torsion_by=np.array([0, 1, 0, 0]))
    project = several(4, 0)
    assert checktext.notes(twisted, project)[0] == (
        "Torsion takes up to 23 % of the steel's strength in shear, in member 2 in Both, which no "
        "check has in it. It is over 5 % in 2 members.")
    one = replace(twisted, torsion=np.array([0.01, 0.23, 0.0, 0.0]))
    assert checktext.notes(one, project)[0] == (
        "Torsion takes 23 % of the steel's strength in shear in member 2 in Both, which no check "
        "has in it.")
    assert checktext.notes(checked, project) == [LAST]


# ---- the table ---------------------------------------------------------------------------

def test_the_table_has_every_member(bridge):
    project, checked = bridge
    table = checktext.table(checked, project)
    assert table.title == "Member checks" and len(table.rows) == len(project.members)
    assert table.columns[:9] == ["Member", "Section", "Material", "Class", "Utilisation",
                                 "Governing check", "Clause", "Combination", "Along it (m)"]
    assert table.columns[9:] == [check.name for check in en1993.CHECKS]
    by = {row[0]: row for row in table.rows}
    assert all(len(row) == len(table.columns) for row in table.rows)
    assert by[71][:9] == [71, "CHS 114.3x6", "S355", 1, pytest.approx(0.669, abs=0.002),
                          "Bending and compression about y", "6.3.3", "ULS-1", None]
    assert by[19][5:9] == ["Tension", "6.2.3", "ULS-1", 0.0] and by[19][10] is None
    assert by[25][3:9] == [None, None, "Not checked: buckling length to look at", "", "", None]
    assert by[25][9:] == [None] * 13
    for row in table.rows:
        for place, cell in enumerate(row[1:], 1):
            assert isinstance(cell, str) == (place in table.texts)
        if row[4] is not None:
            assert row[4] == max(ratio for ratio in row[9:] if ratio is not None)


def test_the_table_is_in_the_units_in_use():
    project = beam()
    project.set_member_design(1, MemberDesign(length_z=0.0, length_lt=0.0))  # it only bends
    checked = checks.check(project)
    assert checked.outcome(1).check.key == "both_y"
    checked.governing[0] = checked.columns["bending_y"]
    assert checktext.table(checked, project).rows[0][8] == pytest.approx(3.0)
    units.use("US · kip, ft")
    table = checktext.table(checked, project)
    assert table.columns[8] == "Along it (ft)"
    assert table.rows[0][8] == pytest.approx(3.0 / 0.3048)


# ---- one member --------------------------------------------------------------------------

def test_the_calculation_of_a_member():
    project = beam()
    checked = checks.check(project)
    lines = checktext.calculation(checked, project, 1)
    assert lines[:2] == ["Member 1: Size, Steel, class 1.", "It passes: its utilisation is 0.88."]
    assert lines[3] == "CHECKS TO EN 1993-1-1:2005"
    assert "Bending about y (6.2.5): 0.31 in Both, 3.00 m along it" in lines
    assert "Lateral-torsional buckling (6.3.2): 0.68 in Both" in lines
    assert not any(line.startswith(("Tension", "Shear along y")) for line in lines)
    start = lines.index("BENDING AND COMPRESSION ABOUT Z (6.3.3) in Both")
    numbers = lines[start + 1:]
    assert numbers[0] == "f_y          235 MPa"
    assert numbers[-1].startswith("Utilisation  0.8767  ")
    assert numbers[-1].endswith("N_Ed / N_b,z,Rd + k_zy M_y,Ed / M_b,Rd + k_zz M_z,Ed / M_z,Rd")
    assert not any("{" in line or "}" in line for line in lines)


def test_the_numbers_of_the_check_asked_for_are_in_columns():
    project = beam()
    checked = checks.check(project)
    lines = checktext.calculation(checked, project, 1, "lateral")
    numbers = lines[lines.index("LATERAL-TORSIONAL BUCKLING (6.3.2) in Both") + 1:]
    formulas = [line for line in numbers if "λ̄_LT" in line or line.startswith("χ_LT")]
    places = [line.replace("\N{COMBINING MACRON}", "").index(start)
              for line, start in zip(formulas, ("√(", "6.56"), strict=True)]
    assert places[0] == places[1]  # the bar over λ takes no column
    units.use("US · kip, ft")
    lines = checktext.calculation(checked, project, 1, "bending_y")
    assert "Bending about y (6.2.5): 0.31 in Both, 9.84 ft along it" in lines
    assert any(line.startswith("M_y,Ed") and line.endswith("kip·ft") for line in lines)


def test_a_member_with_next_to_nothing_on_it():
    project = several(3, 0)
    project.delete_member_load(3, 1)
    checked = checks.check(project)
    assert checktext.calculation(checked, project, 3) == [
        "Member 3: Size, Steel, class 1.", "It passes: its utilisation is 0.00.", "",
        "CHECKS TO EN 1993-1-1:2005", "Nothing acts on it."]
    project = several(3, 0)
    project.update_member_load(3, 3, MemberLoad(wz=-20.0), 1)
    lines = checktext.calculation(checks.check(project), project, 3)
    assert "The others come to less than 0.005." in lines


def test_why_there_is_no_calculation(bridge):
    project, checked = bridge
    with pytest.raises(ProjectError, match="Member 999 doesn't exist."):
        checktext.calculation(checked, project, 999)
    with pytest.raises(ProjectError, match="Member 25 wasn't checked, as its buckling lengths"):
        checktext.calculation(checked, project, 25)


@pytest.mark.parametrize("section, names", [
    ("IPE 500", "f_y E γ_M0 γ_M1 A I_y I_z G I_t I_w i_0"),
    ("CHS 168.3x8", "f_y E γ_M0 γ_M1 A I_y I_z"),
    ("RHS 200x100x8", "f_y E γ_M0 γ_M1 A I_y I_z G I_t")])
def test_what_the_checks_start_from(section, names):
    project = beam(section, 3.0, gamma_m1=1.1)
    checked = checks.check(project)
    given = checked.given(1)
    assert [checktext.formula_text(term.symbol) for term in given] == names.split()
    values = {checktext.formula_text(term.symbol): term.value for term in given}
    worked = project.sections["Size"]
    from flexus.core.sections import properties

    found = properties(worked)
    assert values["f_y"] == 235e6 and values["γ_M1"] == 1.1
    assert values["A"] == pytest.approx(found.A) and values["I_y"] == pytest.approx(found.Iy)


def test_what_a_box_on_its_side_starts_from_is_about_its_own_axes():
    lying = SectionDef("box", dict(h=0.1, b=0.2, t=0.008), made="hot")
    from flexus.core.sections import properties

    found, checked = properties(lying), checks.check(beam(lying, 3.0, 90.0))
    values = {term.symbol: term.value for term in checked.given(1)}
    assert values["I_{y}"] == pytest.approx(found.Iy) and found.Iy < found.Iz
    assert values["I_{z}"] == pytest.approx(found.Iz) and values["f_{y}"] == 235e6


# ---- by value ----------------------------------------------------------------------------

def test_a_copy_says_the_same(bridge):
    """A job returns its result by value (flexus.app.jobs)."""
    project, checked = bridge
    copy = pickle.loads(pickle.dumps(checked))
    assert copy.code == "en-1993" == Design("en-1993").code
    assert checktext.summary(copy, project) == checktext.summary(checked, project)
    assert checktext.calculation(copy, project, 71) == checktext.calculation(checked, project, 71)
    assert checktext.table(copy, project) == checktext.table(checked, project)


def test_a_project_can_be_given_the_checks_of_its_copy(monkeypatch):
    project = beam()
    assert checks.kept(project) is None
    checked = checks.check(pickle.loads(pickle.dumps(project)))
    assert checks.kept(project) is None
    checks.keep(project, checked)
    monkeypatch.setattr(checks, "build_mesh", None)
    assert checks.check(project) is checks.kept(project) is checked
    assert checks.kept(replace(project)) is None
    project.add_combination(Combination("More", "strength", {1: 1.0}))
    assert checks.kept(project) is None
