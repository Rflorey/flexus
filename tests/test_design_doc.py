"""What Properties says of the design data (flexus.app.designdoc), for any front end: the design
code with what the checks to it need, how long members are when they buckle and what that is from,
and what their sections and their steel have for the checks. What is said is compared whole, as it
is there to be read."""

from copy import deepcopy
from dataclasses import replace

import pytest

from flexus.app import designdoc, editing, templates
from flexus.app import inspector as insp
from flexus.app import studies as runs
from flexus.app.doclines import AUTO, LOOK, Action
from flexus.core import units
from flexus.core.model.project import (Design, MaterialDef, MemberDesign, Project, SectionDef)
from test_study_lengths import ALL, buckled, model, strut

GREY = "Grey values are worked out. Type over one to change it; clear it to go back."
C1 = "C_{1} is worked out from the moments in each combination."
TOP = "Loads on the top flange make the beam buckle sooner."
ROUND = "Round tubes don't buckle this way."
CHORDS = tuple(range(25, 47))


@pytest.fixture(autouse=True)
def metric():
    units.use(None)
    yield
    units.use(None)


def bridge(code="en-1993", typed=None, **steel):
    """The footbridge with a design code, the MemberDesign ``typed`` for its members by id, and
    its steel changed as ``steel`` says."""
    project = templates.footbridge_with_combinations()
    project.set_design(Design(code))
    for mid, its in (typed or {}).items():
        project.set_member_design(mid, its)
    if steel:
        project.update_material("S355", "S355", replace(project.materials["S355"], **steel))
    return project


def said(section):
    """The rows of ``section`` in words: the label, the values and the note of each, that it has."""
    return [" | ".join(part for part in (line.label, *line.values, line.note) if part)
            for line in section.lines]


def of_member(project, *mids, **how):
    """What DESIGN says of the members ``mids``, in words."""
    section, = designdoc.member_section(project, mids, **how)
    return said(section)


def boxes(section):
    """The keys of the editors in ``section``, in order."""
    return [control.key for line in section.lines for control in line.controls]


def with_code(project, code="en-1993"):
    project.set_design(Design(code))
    return project


# ---- the design code ---------------------------------------------------------------------------

def test_a_project_with_no_design_code_has_one_to_choose():
    section, = designdoc.code_sections(bridge(""), editable=True)
    assert (section.key, section.title) == ("code", "Code")
    assert said(section) == ["None", designdoc.NO_CODE]
    assert "changes no analysis" in designdoc.NO_CODE
    control, = section.lines[0].controls
    assert control.key == "design.code"
    assert [shown for shown, _ in control.choices] == [
        "None", "EN 1993-1-1:2005", "AISC 360-22, LRFD", "AISC 360-22, ASD"]
    read_only, = designdoc.code_sections(bridge(""))
    assert said(read_only) == said(section) and boxes(read_only) == []


def test_eurocode_3_has_partial_factors_and_methods_to_choose():
    sections = designdoc.code_sections(bridge(), editable=True)
    assert [s.title for s in sections] == ["Code", "Partial factors", "Methods", "Ready to check"]
    code, factors, methods, _ = sections
    assert said(code) == ["EN 1993-1-1:2005"]
    assert said(factors) == [
        "1.00 | 1.00 | 1.25", "Recommended values. Change them if your National Annex differs."]
    assert factors.lines[0].data == ("γ_{M0}", "γ_{M1}", "γ_{M2}")
    assert said(methods) == ["Lateral-torsional buckling | General case, 6.3.2.2",
                             "Compression with bending | Annex B"]
    assert [key for s in sections for key in boxes(s)] == [
        "design.code", "design.gamma_m0", "design.gamma_m1", "design.gamma_m2", "design.lateral",
        "design.interaction"]
    assert not any(boxes(s) for s in designdoc.code_sections(bridge()))


def test_factors_that_were_typed_are_said_to_be_with_those_recommended():
    project = bridge()
    project.set_design(Design("en-1993", gamma_m0=1.05, gamma_m2=1.125))
    assert said(designdoc.code_sections(project)[1]) == [
        "1.05 | 1.00 | 1.125", "Typed values. EN 1993-1-1 recommends 1.00, 1.00 and 1.25."]


@pytest.mark.parametrize("code, title, factors, other", [
    ("aisc-lrfd", "Resistance factors {φ}", ("0.90", "0.90", "0.75", "0.90", "1.00"),
     "Set by the code. ASD divides by its safety factors Ω instead."),
    ("aisc-asd", "Safety factors {Ω}", ("1.67", "1.67", "2.00", "1.67", "1.50"),
     "Set by the code. LRFD multiplies by its resistance factors φ instead.")])
def test_the_american_code_sets_its_factors(code, title, factors, other):
    sections = designdoc.code_sections(bridge(code), editable=True)
    assert [s.title for s in sections] == ["Code", title, "Ready to check"]
    names = ("Compression and bending", "Tension, yielding", "Tension, net section", "Shear",
             "Shear in most rolled I shapes")
    assert said(sections[1]) == [
        *(f"{name} | {factor}" for name, factor in zip(names, factors, strict=True)), other]
    assert boxes(sections[1]) == []


def ready(project, editable=True):
    """The rows of what the checks need: (what, how much of it, whether it is there, what a click
    does)."""
    section = designdoc.code_sections(project, editable)[-1]
    assert section.title == "Ready to check"
    return {line.label: (*line.values, line.strong, line.data) for line in section.lines}


def test_what_the_checks_need_with_a_click_that_goes_to_what_is_in_the_way():
    chords = Action("select", ("many", tuple(("member", mid) for mid in CHORDS)))
    assert ready(bridge()) == {
        "Strength": ("131 members", True, None), "Sections": ("131 members", True, None),
        "Buckling lengths": ("22 to look at", False, chords),
        "Combinations": ("10, from EN 1990", True, None)}
    assert ready(bridge(grade=""))["Strength"] == (
        "131 members without one", False, Action("select", ("material", "S355")))
    # one member to look at is that member
    typed = {mid: MemberDesign(length_z=5.0) for mid in CHORDS[1:]}
    assert ready(bridge(typed=typed))["Buckling lengths"] == (
        "1 to look at", False, Action("select", ("member", CHORDS[0])))


def test_combinations_that_are_missing_can_be_generated_from_there():
    generate = Action("generate")
    assert ready(bridge("aisc-lrfd"))["Combinations"] == ("10, from EN 1990", False, generate)
    # while nothing can be edited, as while an analysis runs, there is no such click
    assert ready(bridge("aisc-lrfd"), editable=False)["Combinations"][-1] is None
    empty = with_code(Project())
    assert ready(empty) == {"Strength": ("No members yet", False, None),
                            "Sections": ("No members yet", False, None),
                            "Buckling lengths": ("No members yet", False, None),
                            "Combinations": ("None yet", False, generate)}


# ---- members --------------------------------------------------------------------------------

def test_a_member_that_nothing_holds_sideways():
    """A piece of the footbridge's top chord: member 30, T6 on the mockups."""
    section, = designdoc.member_section(bridge(), (30,), editable=True)
    assert (section.key, section.title, section.qualifier) == ("design", "Design", "EN 1993-1-1")
    assert section.folds and not section.folded  # there is something to look at
    assert said(section) == [
        "About y | up and down", "Length | 3.00 | 1.0",
        "Held at nodes 32 and 33. Slenderness 53.",
        "About z | sideways", "Length | 33.00 | 1.0",
        "Nothing holds it sideways from node 27 to 38, so it counts as part of one 33.00 m strut. "
        "Slenderness 582.",
        "Run the buckling study first, to take its length from it.",
        "Lateral-torsional buckling", ROUND, "Strength | S355", "355 | 490", GREY]
    assert [line.kind for line in section.lines] == [
        "part", "length", "note", "part", "length", "doubt", "note", "part", "note", "part",
        "strength", "foot"]
    assert [line.states for line in section.lines if line.kind == "length"] == [
        (AUTO, AUTO), (LOOK, AUTO)]
    assert boxes(section) == [f"member_design.{key}" for key in (
        "length_y", "k_y", "length_z", "k_z")]


def test_a_beam_has_how_it_turns_over_too():
    section, = designdoc.member_section(bridge(), (101,), editable=True)
    assert section.folded  # nothing to look at
    assert said(section) == [
        "About y | up and down", "Length | 3.00 | 1.0", "Held at nodes 7 and 20. Slenderness 24.",
        "About z | sideways", "Length | 3.00 | 1.0", "Held at nodes 7 and 20. Slenderness 90.",
        "Lateral-torsional buckling", "Length | 3.00 | auto", "Loads act at | Top flange",
        f"{C1} {TOP}", "Strength | S355", "355 | 490", GREY]
    assert boxes(section)[-3:] == [f"member_design.{key}" for key in (
        "length_lt", "moment_factor", "loads_at")]


def test_what_a_member_shows_goes_by_the_design_code():
    assert designdoc.member_section(bridge(""), (101,), editable=True) == ()
    # but while the 3D view shows the buckling lengths, they are there to read and to type
    section, = designdoc.member_section(bridge(""), (101,), editable=True, shown=True)
    assert section.qualifier == "" and not section.folded
    assert said(section) == [
        "About y | up and down", "Length | 3.00 | 1.0", "Held at nodes 7 and 20. Slenderness 24.",
        "About z | sideways", "Length | 3.00 | 1.0", "Held at nodes 7 and 20. Slenderness 90.",
        "Lateral-torsional buckling", "Length | 3.00", GREY]
    section, = designdoc.member_section(bridge("aisc-asd"), (101,), editable=True)
    assert section.qualifier == "AISC 360-22"
    assert said(section) == [
        "Strong axis (y) | up and down", "Length | 3.00 | 1.0",
        "Held at nodes 7 and 20. L_{c}/r 24.",
        "Weak axis (z) | sideways", "Length | 3.00 | 1.0", "Held at nodes 7 and 20. L_{c}/r 90.",
        "Lateral-torsional buckling", "L_{b} | 3.00 | auto",
        "C_{b} is worked out from the moments in each combination.", "Strength | S355",
        "355 | 490", GREY]
    assert [line.data for line in section.lines if line.kind in ("length", "strength")] == [
        "K", "K", "C_{b}", ("F_{y}", "F_{u}")]


def test_nothing_is_to_be_typed_while_nothing_can_be_edited():
    section, = designdoc.member_section(bridge(), (30,))
    assert boxes(section) == []
    texts = said(section)
    assert GREY not in texts and not any("study" in text for text in texts)


def test_several_members_say_what_they_share():
    section, = designdoc.member_section(bridge(), CHORDS, editable=True)
    assert not section.folded
    assert said(section) == [
        "About y | up and down", "Length | 3.00 | 1.0", "Slenderness 53.",
        "About z | sideways", "Length | 33.00 | 1.0",
        "Nothing holds them sideways, so each counts as part of a 33.00 m strut. "
        "Slenderness 582.",
        "Run the buckling study first, to take their lengths from it.",
        "Lateral-torsional buckling", ROUND, "What you type here goes to all 22."]


def test_several_members_that_differ():
    texts = of_member(bridge(), 1, 30, 31, editable=True)
    assert texts[4:7] == [
        "Length | 1.0",  # the box of the length says nothing: they have several
        "Nothing holds 2 of them sideways, so each counts as part of a 33.00 m strut. "
        "Slenderness 53 to 582.",
        "Run the buckling study first, to take their lengths from it."]
    assert of_member(bridge(), 1, 30, 31)[4] == "Length | Mixed | 1.0"
    # a tube and a beam: what is typed of turning over is the beam's alone
    texts = of_member(bridge(), 30, 101, editable=True)
    assert texts[2] == "Slenderness 24 to 53."
    assert texts[5] == ("Nothing holds member 30 sideways, so it counts as part of a 33.00 m "
                        "strut. Slenderness 90 to 582.")
    assert texts[7:] == [
        "Lateral-torsional buckling", "Length | 3.00 | auto", "Loads act at | Top flange",
        f"{C1} {TOP} 1 of them doesn't buckle this way.", "What you type here goes to both."]


def test_what_was_typed_stands_with_what_flexus_finds():
    typed = {30: MemberDesign(length_z=4.72), 31: MemberDesign(length_z=0.0, k_y=2.0),
             101: MemberDesign(moment_factor=1.13, loads_at="bottom")}
    project = bridge(typed=typed)
    section, = designdoc.member_section(project, (30,), editable=True)
    assert section.folded  # nothing left to look at
    assert said(section)[4:6] == [
        "Length | 4.72 | 1.0", "Typed. Flexus finds 33.00 m, from node 27 to 38. Slenderness 83."]
    assert section.lines[4].states == ("", AUTO)
    texts = of_member(project, 31, editable=True)
    assert texts[1:3] == ["Length | 3.00 | 2.0", "Held at nodes 33 and 34. Slenderness 106."]
    assert texts[4:6] == ["Length | 0 | 1.0", "Held all along. Flexus finds 33.00 m, from node 27 "
                                              "to 38. Slenderness 0."]
    texts = of_member(project, 101, editable=True)
    assert texts[7:10] == ["Length | 3.00 | 1.13", "Loads act at | Bottom flange",
                           "Loads on the bottom flange make the beam buckle later."]


def test_a_column_that_is_free_at_its_top():
    """9 m in three pieces, fixed at its foot: stiff enough about y, and one to look at about z."""
    column = with_code(model([(0, 0, 0), (0, 0, 3), (0, 0, 6), (0, 0, 9)],
                             [(1, 2), (2, 3), (3, 4)], {1: ALL}, {4: dict(fz=-1e5)}))
    texts = of_member(column, 2)
    assert texts[:6] == [
        "About y | along X", "Length | 9.00 | 2.0",
        "Held at node 1 and free at node 4, so its k is 2 (members 1 to 3). Slenderness 144.",
        "About z | along Y", "Length | 9.00 | 2.0",
        "Nothing keeps it from moving along Y from node 1 to 4, so it counts as part of one "
        "9.00 m strut, free at node 4. Slenderness 537."]


def test_a_member_that_nothing_holds_at_all():
    def floating(**typed):
        project = with_code(model([(0, 0, 0), (3, 0, 0)], [(1, 2)], {}, {}))
        if typed:
            project.set_member_design(1, MemberDesign(**typed))
        return of_member(project, 1)

    can_not_tell = ", so Flexus can't tell how long it buckles over. Type its length."
    assert floating()[1:6] == [
        "Length | 3.00 | –", f"Nothing keeps it from moving up and down{can_not_tell}",
        "About z | sideways", "Length | 3.00 | –", f"Nothing holds it sideways{can_not_tell}"]
    assert floating(length_y=3.0)[1:3] == [
        "Length | 3.00 | 1.0", "Typed. Flexus finds nothing that holds it. Slenderness 24."]
    assert floating(k_y=1.0)[1:3] == [
        "Length | 3.00 | 1.0", "Nothing keeps it from moving up and down. Slenderness 24."]


def test_a_member_whose_ends_others_join():
    """A square of four members with no support: taken as held where the others join it."""
    ring = with_code(model([(0, 0, 0), (3, 0, 0), (3, 3, 0), (0, 3, 0)],
                           [(1, 2), (2, 3), (3, 4), (4, 1)], {}, {}))
    assert of_member(ring, 1)[2] == (
        "Taken as held at nodes 1 and 2, where other members join it. Slenderness 24.")


def test_a_section_that_the_checks_do_not_cover_yet():
    texts = of_member(with_code(templates.transmission_tower()), 1)
    assert texts[:3] == ["The checks cover I and H sections, and round and rectangular tubes so "
                         "far, not this section.", "About u", "Length | 3.05 | 1.0"]
    assert "About v" in texts


def test_a_members_steel_and_what_to_do_when_it_has_no_strength():
    def strength(**steel):
        section, = designdoc.member_section(bridge(**steel), (101,), editable=True)
        at = next(k for k, line in enumerate(section.lines) if line.label == "Strength")
        return said(section)[at:-1], section

    assert strength()[0] == ["Strength | S355", "355 | 490"]
    assert strength(grade="S355H")[0] == ["Strength | S355, S355H", "355 | 510"]
    assert strength(strengths=((None, 300e6, None),))[0] == ["Strength | S355", "300"]
    texts, section = strength(grade="")
    assert texts == ["Strength | S355", "S355 has no strength yet.",
                     "Give it a steel grade | Select S355"]
    assert section.lines[-2].data == Action("select", ("material", "S355"))
    assert section.lines[-3].kind == "doubt" and not section.folded
    assert strength(strengths=((0.005, 355e6, 490e6),))[0] == [
        "Strength | S355",
        "The flange of IPE 300 is 10.7 mm thick, more than it has a strength for.",
        "Change its strengths | Select S355"]


# ---- the lengths of a buckling study ---------------------------------------------------------

def test_the_length_of_the_buckling_study_is_one_click_away():
    project = with_code(strut())
    ran = {3: buckled(project)}
    section, = designdoc.member_section(project, (2,), editable=True, studied=ran)
    action = next(line for line in section.lines if line.kind == "action")
    assert (action.values, action.note, action.data) == (
        ("Use 12.00 m, from the buckling study",), "The length member 2 buckles over in mode 1",
        Action("study_lengths", ("z",)))
    section, = designdoc.member_section(project, (1, 2, 3), editable=True, studied=ran)
    action = next(line for line in section.lines if line.kind == "action")
    assert (action.values, action.note) == (("Use the buckling study's, 12.00 m",),
                                            "Each member takes its own length from the study")
    # not while nothing can be edited, nor for the one that has taken it
    assert not any(line.kind == "action" for line in
                   designdoc.member_section(project, (2,), studied=ran)[0].lines[:-2])
    typed = deepcopy(project)
    typed.set_member_design(2, MemberDesign(length_z=12.0))
    assert not any("buckling study" in text for text in
                   of_member(typed, 2, editable=True, studied=ran))


def test_the_lengths_of_the_top_chords_run_from_the_shortest_to_the_longest():
    project = bridge()
    ran = {3: buckled(project)}
    texts = of_member(project, *CHORDS, editable=True, studied=ran)
    assert texts[6].startswith("Use the buckling study's, ")
    shortest, longest = texts[6].split(", ")[1].split(" | ")[0].removesuffix(" m").split(" to ")
    assert 3.0 < float(shortest) < float(longest) < 33.0


def test_a_study_that_cannot_tell_says_why():
    pulled = with_code(strut(force=1e5))
    pulled.ensure_studies()
    texts = of_member(pulled, 2, editable=True, studied={3: buckled(pulled)})
    assert texts[6] == ("The buckling study found nothing that buckles, so it has no lengths to "
                        "take.")
    coarse = with_code(strut(elements=1))
    texts = of_member(coarse, 2, editable=True, studied={3: buckled(coarse)})
    assert texts[6].startswith("The buckling study has 1 element in each member, so it can't show")
    assert of_member(coarse, 2, editable=True)[6] == (
        "Add and run a buckling study first, to take its length from it.")


# ---- sections --------------------------------------------------------------------------------

def of_section(name, section=None, project=None, steel="S355"):
    """What DESIGN says of a section, of the footbridge's or given to its member 1."""
    project = project or bridge()
    if section is not None:
        project.add_section(name, section)
        project.update_member(1, 1, replace(project.members[1], section=name, material=steel))
    found = designdoc.section_section(project, name, editable=True)
    return said(found[0]) if found else None


def test_a_section_has_how_it_is_made_and_the_curves_it_takes():
    from_table = "From EN 1993-1-1, Table 6.2, for S355."
    assert of_section("IPE 300") == [
        "Made | Rolled", "Curve | a about y, b about z",
        f"{from_table} A welded section takes curves b and c, so it carries less."]
    assert of_section("CHS 168.3x8") == [
        "Made | Hot finished, EN 10210", "Curve | a about y, a about z",
        f"{from_table} A cold formed tube takes curve c, so it carries less."]
    box = dict(h=0.1, b=0.1, t=0.005)
    assert of_section("Cold", SectionDef("box", box, made="cold")) == [
        "Made | Cold formed, EN 10219", "Curve | c about y, c about z",
        f"{from_table} A hot finished tube takes curve a, so it carries more."]
    plates = dict(h=0.3, b=0.15, tw=0.0071, tf=0.0107)
    assert of_section("Plates", SectionDef("i", plates, made="welded")) == [
        "Made | Welded from plates", "Curve | b about y, c about z",
        f"{from_table} A rolled section takes curves a and b, so it carries more."]
    # a bar is made in one way, and there is nothing to choose
    assert of_section("Bar", SectionDef("circle", dict(d=0.05))) == [
        "Curve | c about y, c about z", from_table]


def test_a_section_of_steels_that_take_different_curves():
    project = bridge()
    project.add_material("Strong", MaterialDef(210e9, 0.3, 7850.0, "S460NH"))
    project.update_member(2, 2, replace(project.members[2], section="IPE 300", material="Strong"))
    assert of_section("IPE 300", project=project) == [
        "Made | Rolled", "Curve | a0 about y, a0 about z, for S460NH",
        "Curve | a about y, b about z, for S355",
        "From EN 1993-1-1, Table 6.2, for S460NH and S355."]
    # one that no member has yet: as most steels are
    project.add_section("Spare", SectionDef("i", dict(h=0.3, b=0.3, tw=0.01, tf=0.02)))
    assert of_section("Spare", project=project)[-1] == (
        "From EN 1993-1-1, Table 6.2, for steels below S460.")


def test_a_section_with_nothing_to_say_of_its_design():
    typed = SectionDef("general", dict(A=1e-3, Iy=2e-6, Iz=1e-6, J=5e-7))
    assert of_section("Typed", typed) is None
    # AISC has one curve, and no design code asks for none
    for code in ("aisc-lrfd", "aisc-asd", ""):
        assert designdoc.section_section(bridge(code), "IPE 300", editable=True) == ()


# ---- steel -----------------------------------------------------------------------------------

THICKEST = " The thickest part here is 10.7 mm, the flange of IPE 300, so 355 and 490 are used."


def of_steel(editable=True, code="en-1993", **steel):
    section, = designdoc.strength_section(bridge(code, **steel), "S355", editable)
    assert (section.key, section.title) == ("strength", "Strength")
    return section


def test_the_strengths_of_a_grade_by_thickness():
    section = of_steel()
    assert said(section) == [
        "Thickness | f_{y} | f_{u}", "up to 40 mm | 355 | 490", "40 to 80 mm | 335 | 470",
        f"From EN 1993-1-1, Table 3.1.{THICKEST}",
        "Type my own strengths | Type others in place of the grade's"]
    assert section.lines[-1].data == Action("own_strengths") and boxes(section) == []
    assert said(of_steel(editable=False)) == said(section)[:-1]
    assert said(of_steel(code="aisc-lrfd", grade="A992"))[:3] == [
        "Thickness | F_{y} | F_{u}", "any thickness | 344.7 | 448.2",
        "The least that ASTM A992 may have."]


def test_strengths_that_were_typed():
    steps = ((0.04, 355e6, 490e6), (None, 335e6, None))
    section = of_steel(strengths=steps)
    assert said(section) == [
        "Thickness | f_{y} | f_{u}", "40 | 355 | 490", "over 40 mm | 335",
        f"Up to each thickness. Clear a thickness to take its row out.{THICKEST}",
        "Add a thickness | Give thicker parts a strength of their own",
        "Go back to the strengths of S355"]
    assert boxes(section) == [f"materials.band:{key}" for key in (
        "0:thickness", "0:fy", "0:fu", "1:fy", "1:fu")]
    assert [line.data for line in section.lines[-2:]] == [Action("add_band"),
                                                          Action("grade_strengths")]
    assert said(of_steel(editable=False, strengths=steps)) == [
        "Thickness | f_{y} | f_{u}", "up to 40 mm | 355 | 490", "over 40 mm | 335 | –",
        THICKEST.strip()]
    # one for parts of any thickness is that of the Materials table
    section = of_steel(strengths=((None, 300e6, None),))
    assert said(section)[1] == "any thickness | 300"
    assert boxes(section) == ["materials.fy", "materials.fu"]
    # and with no grade there is none to go back to
    assert said(of_steel(grade="", strengths=((None, 300e6, None),)))[-1].startswith("Add a")


def test_a_part_that_is_thicker_than_any_strength_is_for():
    section = of_steel(strengths=((0.005, 355e6, 490e6),))
    doubt = next(line for line in section.lines if line.kind == "doubt")
    assert doubt.values == ("The flange of IPE 300 is 10.7 mm thick, more than it has a strength "
                            "for.",)


def test_a_material_with_no_strength():
    section = of_steel(grade="")
    assert said(section) == ["Thickness | f_{y} | f_{u}", "any thickness",
                             "The checks need these. Choose a grade above, or type them here."]
    assert boxes(section) == ["materials.fy", "materials.fu"]
    assert said(of_steel(editable=False, grade="")) == [
        "It has no strength yet. The checks need one."]
    # it is nothing to speak of before there is a design code
    assert designdoc.strength_section(bridge("", grade=""), "S355", editable=True) == ()
    assert designdoc.strength_section(bridge(""), "S355", editable=True)


# ---- in Properties ---------------------------------------------------------------------------

def properties(project, selection, **how):
    """What Properties lists for ``selection``, with nothing solved yet."""
    listed = runs.StudyRuns().studies(project, {})
    return insp.build(selection, project, {}, listed, 1, editable=True, **how)


def test_where_design_is_in_properties():
    project = bridge()

    def keys(selection, **how):
        return [s.key for s in properties(project, selection, **how).sections]

    assert keys(("design", None)) == ["code", "factors", "methods", "ready"]
    assert keys(("member", 30)) == ["definition", "section", "design", "settings"]
    assert keys(("many", (("member", 1), ("member", 2))))[:2] == ["definition", "design"]
    assert "design" not in keys(("many", (("member", 1), ("node", 2))))
    assert "design" not in keys(("node", 1))
    assert keys(("section", "IPE 300"))[:3] == ["definition", "section", "design"]
    # while a section's new shape waits for its sizes, its old one isn't told of
    assert "design" not in keys(("section", "IPE 300"), pending="circle")
    assert keys(("material", "S355"))[:2] == ["definition", "strength"]
    plain = bridge("")
    assert [s.key for s in properties(plain, ("member", 30)).sections] == [
        "definition", "section", "settings"]


def test_a_member_beside_the_buckling_lengths_shows_its_design_first():
    doc = properties(bridge(), ("member", 1), lengths=True)
    assert doc.mode == "lengths"
    assert {s.key: s.folded for s in doc.sections} == {
        "definition": True, "section": True, "design": False, "settings": False}
    assert all(s.folds for s in doc.sections)
    apart = properties(bridge(), ("member", 1))
    assert apart.mode == "" and {s.key: s.folded for s in apart.sections}["design"]


def test_what_heads_the_design_code():
    def head(code):
        doc = properties(bridge(code), ("design", None))
        return doc.kind, doc.icon, doc.title, doc.subtitle

    assert head("en-1993") == ("design", "design", "Design", "EN 1993-1-1 · steel members")
    assert head("aisc-asd")[-1] == "AISC 360-22 · steel members"
    assert head("")[-1] == "The code that steel members are checked to"


def test_the_grade_heads_a_material_and_fills_in_the_rest():
    definition = properties(bridge(), ("material", "S355")).sections[0]
    assert [line.label for line in definition.lines] == [
        "Name", "Grade", "E", "ν", "Density", "Used by"]
    assert said(definition)[-1] == "Used by | 131 members"
    grade, = definition.lines[1].controls
    assert definition.lines[1].values == ("S355, EN 10025-2",)
    assert grade.groups[-1].title == editing.OTHER_MATERIALS


def test_the_design_of_a_member_copied():
    """The subscripts are written plainly, and what a click does is left out."""
    text = insp.copy_text(properties(bridge(), ("member", 101)))
    rows = text.splitlines()
    at = rows.index("Design EN 1993-1-1")
    assert rows[at + 1:at + 14] == [
        "About y · up and down", "Length\t3.00\tm\tk\t1.0",
        "Held at nodes 7 and 20. Slenderness 24.", "About z · sideways",
        "Length\t3.00\tm\tk\t1.0", "Held at nodes 7 and 20. Slenderness 90.",
        "Lateral-torsional buckling", "Length\t3.00\tm\tC1\tauto", "Loads act at\tTop flange",
        f"C1 is worked out from the moments in each combination. {TOP}", "Strength · S355",
        "fy\t355\tMPa\tfu\t490\tMPa", GREY]


def test_the_design_code_and_a_materials_strengths_copied():
    rows = insp.copy_text(properties(bridge(), ("design", None))).splitlines()
    assert rows[rows.index("Code") + 1] == "EN 1993-1-1:2005"
    assert "γM0\t1.00\tγM1\t1.00\tγM2\t1.25" in rows
    assert "Buckling lengths\t22 to look at" in rows and "Methods" in rows
    rows = insp.copy_text(properties(bridge(), ("material", "S355"))).splitlines()
    assert "Thickness\tfy\t\tfu" in rows and "up to 40 mm\t355\tMPa\t490\tMPa" in rows
    assert not any("my own" in row for row in rows)
    steps = ((0.04, 355e6, 490e6), (None, 335e6, None))
    rows = insp.copy_text(properties(bridge(strengths=steps), ("material", "S355"))).splitlines()
    assert "up to 40 mm\t355\tMPa\t490\tMPa" in rows and "over 40 mm\t335\tMPa" in rows


def test_the_units_of_the_project():
    project = with_code(templates.office_frame(), "aisc-lrfd")
    units.use(project.units)
    texts = of_member(project, 21, editable=True)
    assert texts[1:3] == ["Length | 30.00 | 1.0",
                          "Held at nodes 2 and 4 (members 20 to 22). L_{c}/r 51."]
    assert texts[4:6] == ["Length | 10.00 | 1.0", "Held at nodes 19 and 21. L_{c}/r 98."]
    assert texts[-2] == "50 | 65"
