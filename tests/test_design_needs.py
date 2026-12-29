"""What a project's design data comes to in words (flexus.app.design): which way a member moves
when it buckles about each axis, what its axes are called under each code, what the checks still
need, and which members are ready for them."""

import pytest

from flexus.app import design, templates
from flexus.core import combinations
from flexus.core.model.loads import Combination, LoadCase
from flexus.core.model.project import (Design, MaterialDef, MemberDef, MemberDesign, NodeLoad,
                                       Project, SectionDef)
from flexus.core.sections import catalogues

MOVES = ("ux", "uy", "uz")
ALL = (*MOVES, "rx", "ry", "rz")


def model(nodes, members, supports, section="IPE 300", code="", grade="S355", **rolls):
    """A project of ``nodes`` and ``members`` (pairs of them), both numbered from 1, all of one
    catalogue ``section`` and grade. ``rolls``: m2=90.0 turns member 2."""
    project = Project()
    project.set_design(Design(code))
    project.add_material("Steel", MaterialDef(210e9, 0.3, grade=grade))
    found = catalogues.lookup(section)
    project.add_section("Size", SectionDef(found.shape, dict(found.params), found.size))
    for k, xyz in enumerate(nodes, 1):
        project.add_node(k, xyz)
    for k, (start, end) in enumerate(members, 1):
        project.add_member(k, MemberDef(start, end, "Size", "Steel",
                                        roll=rolls.get(f"m{k}", 0.0)))
    for node, dofs in supports.items():
        project.add_support(node, dofs)
    return project


def one(end, section="IPE 300", code="", roll=0.0):
    """A member from the origin to ``end``, both ends pinned."""
    return model([(0, 0, 0), end], [(1, 2)], {1: MOVES, 2: MOVES}, section, code, m1=roll)


# ---- which way ---------------------------------------------------------------------------

@pytest.mark.parametrize("end, roll, about_y, about_z", [
    ((5, 0, 0), 0.0, "up and down", "sideways"),
    ((5, 0, 0), 90.0, "sideways", "up and down"),
    ((5, 0, 0), 10.0, "up and down", "sideways"),  # near enough
    ((5, 0, 0), 45.0, "", ""),  # askew to both
    ((3, 4, 2), 0.0, "up and down", "sideways"),  # a rafter
    ((4, 0, 4), 0.0, "up and down", "sideways"),  # a brace at 45 degrees is level still
    ((0, 0, 3), 0.0, "along X", "along Y"),  # a column
    ((0, 0, 3), 90.0, "along Y", "along X"),
    ((0, 0, 3), 30.0, "", ""),
    ((1, 0, 3), 0.0, "along X", "along Y"),  # a steep leg
])
def test_which_way_a_member_moves(end, roll, about_y, about_z):
    project = one(end, roll=roll)
    assert (design.way(project, 1, "y"), design.way(project, 1, "z")) == (about_y, about_z)


# ---- what the axes are called ------------------------------------------------------------

@pytest.mark.parametrize("section, code, names", [
    ("IPE 300", "", ("About y", "About z")),
    ("IPE 300", "en-1993", ("About y", "About z")),
    ("W14x22", "aisc-lrfd", ("Strong axis (y)", "Weak axis (z)")),
    ("W14x22", "aisc-asd", ("Strong axis (y)", "Weak axis (z)")),
    ("HSS5x5x1/4", "aisc-lrfd", ("About y", "About z")),  # neither is the stronger
    ("L 100x100x10", "en-1993", ("About u", "About v")),
    ("L 100x100x10", "aisc-lrfd", ("Strong axis (u)", "Weak axis (v)")),
])
def test_what_the_axes_of_a_member_are_called(section, code, names):
    project = one((5, 0, 0), section, code)
    assert tuple(design.axis_name(project, 1, axis) for axis in "yz") == names


def test_the_headings_say_only_what_is_so_of_every_member():
    nodes = [(0, 0, 0), (5, 0, 0), (0, 0, 3), (5, 0, 3)]
    held = dict.fromkeys(range(1, 5), MOVES)

    def headings(members, section="W14x22", code="aisc-lrfd", **rolls):
        project = model(nodes, members, held, section, code, **rolls)
        return tuple(design.axis_heading(project, axis) for axis in "yz")

    level = ("Strong axis (y), up and down", "Weak axis (z), sideways")
    assert headings([(1, 2), (3, 4)]) == level
    assert headings([(1, 2), (1, 3), (2, 4), (3, 4)]) == level  # the columns are passed over
    assert headings([(1, 2), (3, 4)], m2=90.0) == ("Strong axis (y)", "Weak axis (z)")
    assert headings([(1, 3), (2, 4)]) == ("Strong axis (y), along X", "Weak axis (z), along Y")
    assert headings([(1, 2)], "IPE 300", "en-1993") == ("About y, up and down",
                                                        "About z, sideways")
    assert headings([(1, 2)], "HSS5x5x1/4") == ("About y, up and down", "About z, sideways")
    assert headings([]) == ("About y", "About z")


def test_the_footbridges_words():
    project = templates.footbridge_with_combinations()
    assert design.axis_heading(project, "y") == "About y, up and down"
    assert design.axis_heading(project, "z") == "About z, sideways"
    assert design.to_look_at(project) == list(range(25, 47))


# ---- what the checks need ----------------------------------------------------------------

def footbridge(code="en-1993", grade="S355"):
    project = templates.footbridge_with_combinations()
    for name, material in list(project.materials.items()):
        project.update_material(name, name, MaterialDef(material.E, material.nu, material.rho,
                                                        grade=grade))
    project.set_design(Design(code))
    return project


def said(project):
    return [(need.name, need.text, need.ok) for need in design.needs(project)]


def test_what_the_footbridge_needs():
    project = footbridge()
    assert said(project) == [("Strength", "131 members", True), ("Sections", "131 members", True),
                             ("Buckling lengths", "22 to look at", False),
                             ("Combinations", "10, from EN 1990", True)]
    look = design.needs(project)[2]
    assert look.tip == "Select them"
    assert look.entities == tuple(("member", mid) for mid in range(25, 47))
    status = design.status(project)
    assert list(status) == list(project.members)
    assert [mid for mid, what in status.items() if what == design.LENGTH] == list(range(25, 47))
    assert sum(what == design.READY for what in status.values()) == 109
    assert set(status.values()) <= set(design.STATUS_TEXT)

    # A length typed for one, or its k, settles it.
    project = footbridge()
    project.set_member_design(25, MemberDesign(length_z=4.7))
    project.set_member_design(26, MemberDesign(k_z=0.5))
    assert said(project)[2] == ("Buckling lengths", "20 to look at", False)
    for mid in range(27, 47):
        project.set_member_design(mid, MemberDesign(length_z=4.7))
    after = footbridge()  # another project: what was worked out is kept for one at a time
    assert said(after)[2][1] == "22 to look at"


def test_a_material_without_a_strength_and_sections_not_covered():
    project = footbridge(grade=None)
    steel = next(iter(project.materials))
    need = design.needs(project)[0]
    assert (need.text, need.ok) == ("131 members without one", False)
    assert need.tip == f"Give {steel} a steel grade, or type its strength"
    assert need.entities == (("material", steel),)
    assert set(design.status(project).values()) == {design.STRENGTH}

    project = model([(0, 0, 0), (5, 0, 0), (5, 5, 0)], [(1, 2), (2, 3)],
                    dict.fromkeys((1, 2, 3), MOVES), "UPN 200", "en-1993")
    need = design.needs(project)[1]
    assert (need.text, need.ok) == ("2 not covered yet", False)
    assert need.tip == ("The checks cover I and H sections, and round and rectangular tubes so "
                        "far")
    assert need.entities == (("member", 1), ("member", 2))
    assert design.status(project) == {1: design.SECTION, 2: design.SECTION}


def test_a_part_thicker_than_the_grade_goes_to_has_no_strength():
    project = one((5, 0, 0), code="en-1993")
    project.add_section("Plate", SectionDef("i", dict(h=0.5, b=0.4, tw=0.05, tf=0.1)))
    assert said(project)[0] == ("Strength", "1 member", True)
    project = one((5, 0, 0), code="en-1993")
    project.add_section("Plate", SectionDef("i", dict(h=0.5, b=0.4, tw=0.05, tf=0.1)))
    member = project.members[1]
    project.update_member(1, 1, MemberDef(member.start, member.end, "Plate", member.material))
    assert said(project)[0] == ("Strength", "1 member without one", False)


@pytest.mark.parametrize("section, covers", [
    (("i", dict(h=0.3, b=0.15, tw=0.007, tf=0.011)), True),
    (("i", dict(h=0.3, b=0.15, tw=0.007, tf=0.011, b2=0.15, tf2=0.011)), True),
    (("i", dict(h=0.3, b=0.15, tw=0.007, tf=0.011, b2=0.2)), False),
    (("i", dict(h=0.3, b=0.15, tw=0.007, tf=0.011, tf2=0.02)), False),
    (("pipe", dict(d=0.1, t=0.005)), True), (("box", dict(h=0.1, b=0.1, t=0.005)), True),
    (("channel", dict(h=0.2, b=0.08, tw=0.006, tf=0.01)), False),
    (("rectangle", dict(b=0.1, h=0.2)), False), (("circle", dict(d=0.05)), False),
    (("angle", dict(h=0.1, b=0.1, t=0.01)), False),
])
def test_the_sections_that_the_checks_cover(section, covers):
    assert design.covered(SectionDef(*section)) is covers


def test_a_project_with_no_members_or_loads():
    assert said(Project()) == [("Strength", "No members yet", False),
                               ("Sections", "No members yet", False),
                               ("Buckling lengths", "No members yet", False),
                               ("Combinations", "None yet", False)]
    assert design.needs(Project())[3].tip == "Generate the combinations of the loads"
    assert design.status(Project()) == {}


def loaded(code, loads):
    """A beam with a dead and a live load case, and the combinations of ``loads``."""
    project = one((5, 0, 0), "W14x22", code)
    dead = next(iter(project.load_cases))
    project.update_load_case(dead, LoadCase("Dead", "dead"))
    live = project.add_load_case(LoadCase("Live", "live"))
    for case in (dead, live):
        project.add_node_load(2, NodeLoad(fz=-1e3), case)
    if loads:
        options = combinations.Options(code=loads)
        made = combinations.generate(project.load_cases, options).combinations
        project.replace_generated(made, options)
    return project


@pytest.mark.parametrize("code, loads, source, ok, goes_with", [
    ("en-1993", "en-6.10", "EN 1990", True, ""),
    ("en-1993", "en-6.10ab", "EN 1990", True, ""),
    ("en-1993", "lrfd-22", "ASCE 7-22", False,
     "EN 1993-1-1:2005 goes with the combinations of EN 1990. Generate them again"),
    ("aisc-lrfd", "lrfd-22", "ASCE 7-22", True, ""),
    ("aisc-lrfd", "lrfd-16", "ASCE 7-16", True, ""),
    ("aisc-lrfd", "asd-22", "ASCE 7-22", False,
     "AISC 360-22, LRFD goes with LRFD combinations. Generate them again"),
    ("aisc-asd", "asd-16", "ASCE 7-16", True, ""),
    ("aisc-asd", "en-6.10", "EN 1990", False,
     "AISC 360-22, ASD goes with ASD combinations. Generate them again"),
    ("", "asd-16", "ASCE 7-16", True, ""),
])
def test_the_combinations_go_with_the_design_code(code, loads, source, ok, goes_with):
    project = loaded(code, loads)
    count = len(project.envelope_combinations("strength"))
    need = design.needs(project)[3]
    assert (need.text, need.ok, need.tip) == (f"{count}, from {source}", ok, goes_with)
    assert need.entities == ()

    project = loaded(code, loads)
    project.add_combination(Combination("Mine", "strength", {1: 1.0}))
    assert design.needs(project)[3].text == f"{count + 1}, from {source} and typed"


def test_typed_combinations_are_the_persons_own():
    project = loaded("en-1993", None)
    project.add_combination(Combination("Mine", "strength", {1: 1.0}))
    project.add_combination(Combination("Lift", "service", {1: 1.0}))
    assert said(project)[3] == ("Combinations", "1, typed", True)
