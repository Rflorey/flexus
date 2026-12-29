"""What the Problems tab says of a project's design data (flexus.app.design.doubts and
flexus.app.problems): the buckling lengths to look at, and combinations of another code."""

import math

import pytest

from flexus.app import design, problems, templates
from flexus.core import combinations, units
from flexus.core.model.common import spanned
from flexus.core.model.project import Design, MemberDesign
from test_design_needs import ALL, MOVES, footbridge, loaded, model


def said(project):
    return [(p.message, p.entity, p.link, p.tip, p.brief) for p in problems.collect(project)]


# ---- members named by their numbers ------------------------------------------------------

@pytest.mark.parametrize("numbers, words", [
    ([5], "member 5"),
    ([6, 5], "members 5 and 6"),
    ([3, 7, 8, 9, 12], "members 3, 7 to 9 and 12"),
    (range(25, 47), "members 25 to 46"),
    ([1, 2, 4, 5], "members 1, 2, 4 and 5"),
    ([1, 2, 4, 5, 7], "5 members"),
    ([1, 2, 3, 5, 6, 7, 9, 10, 11, 13, 14, 15, 17], "13 members"),
    ([4, 4, 4], "member 4"),
])
def test_many_members_are_named_by_the_first_and_last_of_those_in_a_row(numbers, words):
    assert spanned("member", numbers) == words


# ---- buckling lengths to look at ---------------------------------------------------------

def test_the_top_chords_of_the_footbridge_are_one_problem():
    project = footbridge()
    assert said(project) == [(
        "Nothing holds members 25 to 46 sideways, so each counts as part of one 33.00 m strut. "
        "Type their length about z, or take it from the buckling study.",
        ("many", tuple(("member", mid) for mid in range(25, 47))), "Members 25 to 46",
        "Select them", "22 members have a buckling length to look at")]
    assert problems.count(problems.collect(project)) == 1
    for mid in range(25, 46):
        project.set_member_design(mid, MemberDesign(length_z=5.0))
    project = footbridge()  # another project, as each edit makes
    for mid in range(25, 46):
        project.set_member_design(mid, MemberDesign(length_z=5.0))
    assert said(project) == [(
        "Nothing holds member 46 sideways, so it counts as part of one 33.00 m strut. Type its "
        "length about z, or take it from the buckling study.",
        ("member", 46), "Member 46", "Select member 46",
        "Member 46 has a buckling length to look at")]


def test_lengths_are_not_a_problem_until_there_is_a_design_code():
    project = templates.footbridge_with_combinations()
    project.set_design(Design(""))
    assert design.to_look_at(project) and problems.collect(project) == []


def test_the_lengths_are_said_in_the_units_in_use():
    units.use("US · kip, ft")
    assert "part of one 108.27 ft strut." in said(footbridge())[0][0]


def test_the_study_is_the_one_there_is_or_one_to_add():
    project = footbridge()
    for sid, study in list(project.studies.items()):
        if study.kind == "buckling":
            project.delete_study(sid)
    assert said(project)[0][0].endswith("or take it from a buckling study.")


def test_members_that_nothing_holds_at_all():
    # A post held at its foot alone, and one that only stands on another's tip.
    project = model([(0, 0, 0), (0, 0, 5), (0, 0, 10)], [(1, 2), (2, 3)], {1: ("uz",)},
                    code="en-1993")
    lines = design.lengths_of(project)
    assert all(math.isnan(k) for k in lines.found_k.ravel())
    assert [design.doubt_text(project, doubt) for doubt in design.doubts(project)] == [
        "Nothing keeps members 1 and 2 from moving along X, so Flexus can't tell how long they "
        "buckle over. Type their length about y, or take it from a buckling study.",
        "Nothing keeps members 1 and 2 from moving along Y, so Flexus can't tell how long they "
        "buckle over. Type their length about z, or take it from a buckling study."]


def test_members_askew_and_angles():
    pieces = [(k, 0, 0) for k in range(13)]
    joined = [(k, k + 1) for k in range(1, 13)]
    held = {1: (*MOVES, "rx"), 13: ("uy", "uz")}
    askew = model(pieces, joined, held, code="en-1993",
                  **{f"m{k}": 45.0 for k in range(1, 13)})
    assert [design.doubt_text(askew, doubt).split(".")[0] for doubt in design.doubts(askew)] == [
        "Nothing holds members 1 to 12 as they buckle about z, so each counts as part of one 12"]
    angle = model(pieces, joined, held, "L 100x100x10", "en-1993")
    texts = [design.doubt_text(angle, doubt) for doubt in design.doubts(angle)]
    assert [text.partition(". ")[2] for text in texts] == [
        "Type their length about u, or take it from a buckling study.",
        "Type their length about v, or take it from a buckling study."]


def test_members_that_fail_to_be_held_for_different_reasons_are_problems_of_their_own():
    # Two beams in pieces, 12 m and 15 m long.
    nodes = [(k, 0, 0) for k in range(13)] + [(k, 9, 0) for k in range(16)]
    members = [(k, k + 1) for k in range(1, 13)] + [(k, k + 1) for k in range(14, 29)]
    held = {1: ALL, 13: MOVES, 14: ALL, 29: MOVES}
    project = model(nodes, members, held, code="en-1993")
    found = problems.collect(project)
    assert [(p.link, p.brief) for p in found] == [
        ("Members 1 to 12", "27 members have a buckling length to look at"),
        ("Members 13 to 27", "27 members have a buckling length to look at")]
    assert ["12.00 m" in p.message for p in found] == [True, False]


def test_only_so_many_problems_are_listed_one_by_one(monkeypatch):
    monkeypatch.setattr(problems, "MOST", 1)
    test_members = [(k, 0, 0) for k in range(13)] + [(k, 9, 0) for k in range(16)]
    members = [(k, k + 1) for k in range(1, 13)] + [(k, k + 1) for k in range(14, 29)]
    project = model(test_members, members, {1: ALL, 13: MOVES, 14: ALL, 29: MOVES},
                    code="en-1993")
    found = problems.collect(project)
    assert [p.message for p in found][1:] == ["15 more members have a buckling length to look at"]
    assert problems.count(found) == 2 and found[1].entity is None


# ---- combinations of another code --------------------------------------------------------

@pytest.mark.parametrize("code, loads, words", [
    ("en-1993", "lrfd-22", "The combinations are from AISC LRFD, ASCE 7-22, which doesn't go with "
     "EN 1993-1-1:2005. Generate the combinations of EN 1990, or choose another design code."),
    ("aisc-lrfd", "asd-16", "The combinations are from AISC ASD, ASCE 7-16, which doesn't go with "
     "AISC 360-22, LRFD. Generate LRFD combinations, or choose another design code."),
    ("aisc-asd", "en-6.10", "The combinations are from EN 1990, 6.10, which doesn't go with AISC "
     "360-22, ASD. Generate ASD combinations, or choose another design code."),
])
def test_combinations_of_another_code_are_a_problem(code, loads, words):
    project = loaded(code, loads)
    message, entity, link, tip, brief = said(project)[0]
    first = next(cid for cid, c in project.combinations.items() if c.purpose == "strength")
    assert (message, entity) == (words, ("combination", first))
    assert link == project.combinations[first].name and tip == f"Select {link}"
    assert brief.startswith("The combinations don't go with ")
    project.set_design(Design(""))
    assert problems.collect(project) == []


@pytest.mark.parametrize("code, loads", [
    ("en-1993", "en-6.10ab"), ("aisc-lrfd", "lrfd-16"), ("aisc-asd", "asd-22")])
def test_combinations_of_its_own_code_are_none(code, loads):
    assert loads in combinations.CODES and problems.collect(loaded(code, loads)) == []
