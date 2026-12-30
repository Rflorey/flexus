"""The tools an agent sets the design data with (flexus.app.agent.designing), and what the others
say of it: the table member_design, the project's description and its problems."""

import pytest
from test_agent_tools import default_units, nothing_changes, ok, one_step  # noqa: F401
from test_study_lengths import strut

from flexus.app import templates
from flexus.app.agent import Toolbox
from flexus.app.assistant import asking, steps
from flexus.app.session import ProjectSession
from flexus.core import units
from flexus.core.model.project import Design, MaterialDef, MemberDesign

CHORDS = list(range(25, 47))


@pytest.fixture
def bridge(tmp_path):
    """The tools on the footbridge, its steel S355 and its design code Eurocode 3."""
    project = templates.footbridge_with_combinations()
    for name, material in list(project.materials.items()):
        project.update_material(name, name, MaterialDef(material.E, material.nu, material.rho,
                                                        grade="S355"))
    project.set_design(Design("en-1993"))
    return Toolbox(ProjectSession(project), workdir=tmp_path)


@pytest.fixture
def column(tmp_path):
    """The tools on a 12 m strut in three members, which is one to look at about z."""
    return Toolbox(ProjectSession(strut()), workdir=tmp_path)


# ---- the design code ---------------------------------------------------------------------

def test_choosing_a_design_code(tmp_path):
    box = Toolbox(ProjectSession(templates.footbridge_with_combinations()), workdir=tmp_path)
    box.session.project.set_design(Design())
    assert ok(box, "describe_project")["design"] == {"code": None}
    made = one_step(box, "set_design_code", code="en-1993", gamma_m1=1.1, interaction="A")
    assert made["changed"] and box.session.undo_label == "Change the design code"
    assert box.session.project.design == Design("en-1993", gamma_m1=1.1, interaction="A")
    assert made["design"] == ok(box, "describe_project")["design"]
    assert {**made["design"], "needs": None} == {
        "code": "en-1993", "name": "EN 1993-1-1:2005", "gamma_m0": 1.0, "gamma_m1": 1.1,
        "gamma_m2": 1.25, "lateral": "general", "interaction": "A",
        "members_ready": made["design"]["members_ready"], "needs": None}
    one_step(box, "set_design_code", gamma_m2=1.1)  # the code stays, and so does γM1
    assert box.session.undo_label == "Change the design settings"
    assert box.session.project.design == Design("en-1993", gamma_m1=1.1, gamma_m2=1.1,
                                                interaction="A")
    before = box.session.undo_steps
    assert not ok(box, "set_design_code", code="en-1993", gamma_m1=1.1)["changed"]
    assert box.session.undo_steps == before
    aisc = one_step(box, "set_design_code", code="aisc-lrfd")["design"]
    assert aisc["name"] == "AISC 360-22, LRFD" and "gamma_m0" not in aisc
    assert one_step(box, "set_design_code", code="none")["design"] == {"code": None}


def test_a_design_code_it_refuses(bridge):
    assert nothing_changes(bridge, "set_design_code") == (
        "Give a code, or what to change of EN 1993-1-1's factors and methods.")
    assert nothing_changes(bridge, "set_design_code", gamma_m0=9) == (
        "γM0 must be from 0.5 to 3.")
    assert nothing_changes(bridge, "set_design_code", code="aisc-asd", gamma_m0=1.1) == (
        "gamma_m0 is a choice of EN 1993-1-1 alone.")
    assert "code" in nothing_changes(bridge, "set_design_code", code="bs-5950")


def test_what_the_checks_still_need(bridge):
    design = ok(bridge, "describe_project")["design"]
    assert design["members_ready"] == 109
    assert design["needs"] == [
        {"name": "Strength", "is": "131 members", "enough": True},
        {"name": "Sections", "is": "131 members", "enough": True},
        {"name": "Buckling lengths", "is": "22 to look at", "enough": False,
         "do": "Type them in member_design, or take them from a buckling study "
               "(take_study_lengths)"},
        {"name": "Combinations", "is": "10, from EN 1990", "enough": True}]
    problem = ok(bridge, "check_project")["problems"][0]
    assert problem["about"] == {"kind": "member", "keys": CHORDS}
    assert "33.00 m strut" in problem["message"]
    assert "member_design" not in ok(bridge, "describe_project")["rows"]


def test_changing_the_design_leaves_the_results_as_they_are(column):
    ok(column, "run_studies", studies="all")
    one_step(column, "set_design_code", code="en-1993")
    one_step(column, "update_rows", table="member_design",
             changes=[{"key": 1, "values": {"length_z": 5}}])
    assert {study["results"] for study in ok(column, "describe_project")["studies"]} == {"current"}


# ---- the table of buckling lengths -------------------------------------------------------

def test_the_table_says_what_it_takes_and_in_whose_words(bridge):
    told = ok(bridge, "describe_table", table="member_design")
    columns = {column["column"]: column for column in told["columns"]}
    assert told["key"] == "member" and columns["length_z"]["heading"] == "Length about z (m)"
    assert columns["length_z"]["takes"].endswith("0, held all along")
    assert not any(column.get("required") for column in told["columns"])
    assert columns["slenderness_z"] == {"column": "slenderness_z", "heading": "L/i about z",
                                        "worked_out": True}
    assert columns["loads_at"]["choices"] == ["top", "centre", "bottom"]
    one_step(bridge, "set_design_code", code="aisc-lrfd")
    told = ok(bridge, "describe_table", table="member_design")
    headings = [column["heading"] for column in told["columns"]]
    assert "Lc/r about z" in headings and "Cb" in headings and "Loads at" not in headings


def test_reading_and_typing_buckling_lengths(bridge):
    rows = ok(bridge, "list_rows", table="member_design", keys=[25, 101])
    assert rows["typed"] == [] and rows["to_look_at"] == [25]
    assert rows["rows"][0][5:8] == ["33", "1", "582"]
    changed = one_step(bridge, "update_rows", table="member_design", changes=[
        {"key": 25, "values": {"length_z": 8.5}},
        {"key": 101, "values": {"length_lt": 0, "loads_at": "centre"}}])
    assert changed == {"table": "member_design", "changed": 2, "keys": [25, 101]}
    assert bridge.session.undo_label == "Change 2 members' design data"
    assert bridge.session.project.member_design == {
        25: MemberDesign(length_z=8.5), 101: MemberDesign(length_lt=0.0, loads_at="centre")}
    rows = ok(bridge, "list_rows", table="member_design", keys=[25, 101])
    assert rows["typed"] == [{"key": 25, "columns": ["length_z"]},
                             {"key": 101, "columns": ["length_lt", "loads_at"]}]
    assert rows["to_look_at"] == []
    one_step(bridge, "update_rows", table="member_design",
             changes=[{"key": 25, "values": {"length_z": None}}])  # back to Flexus's
    assert 25 not in bridge.session.project.member_design


def test_rows_of_buckling_lengths_it_refuses(bridge):
    def change(key, **values):
        return nothing_changes(bridge, "update_rows", table="member_design",
                               changes=[{"key": key, "values": values}])

    assert change(25, length_lt=3) == "changes[0]: Round tubes don't buckle this way."
    assert "can't be negative" in change(25, length_z=-1)
    assert change(999, length_z=1) == "changes[0]: Member 999 doesn't exist."
    assert "worked out" in change(25, slenderness_z=100)
    assert nothing_changes(bridge, "add_rows", table="member_design", rows=[{"k_y": 1}]) == (
        "rows[0]: Every member has its row here. Add a member to the model for another.")


def test_clearing_what_was_typed(bridge):
    one_step(bridge, "update_rows", table="member_design", changes=[
        {"key": key, "values": {"length_z": 5}} for key in (25, 26, 27)])
    before = bridge.session.revision
    assert ok(bridge, "delete_rows", table="member_design", keys=[25, 30], dry_run=True) == {
        "dry_run": True, "would_clear": [25]}
    assert bridge.session.revision == before
    assert one_step(bridge, "delete_rows", table="member_design", keys=[25, 26, 30]) == {
        "cleared": [25, 26]}
    project = bridge.session.project
    assert list(project.member_design) == [27] and 25 in project.members
    before = bridge.session.undo_steps
    assert ok(bridge, "delete_rows", table="member_design", keys=[30])["cleared"] == []
    assert bridge.session.undo_steps == before
    # A member that is deleted takes its own away, and isn't counted twice.
    gone = one_step(bridge, "delete_rows", table="members", keys=[27])["deleted"]
    assert gone["members"] == [27] and "member_design" not in gone
    assert bridge.session.project.member_design == {}


def test_strengths_that_were_typed_are_told_apart_from_the_grades(bridge):
    name = next(iter(bridge.session.project.materials))
    assert ok(bridge, "list_rows", table="materials")["typed"] == []
    one_step(bridge, "update_rows", table="materials",
             changes=[{"key": name, "values": {"fy": 345, "fu": 470}}])
    assert ok(bridge, "list_rows", table="materials")["typed"] == [
        {"key": name, "columns": ["fy", "fu"]}]
    assert "typed" not in ok(bridge, "list_rows", table="nodes", limit=1)


# ---- lengths from a buckling study -------------------------------------------------------

def test_taking_lengths_from_the_study(column):
    assert nothing_changes(column, "take_study_lengths") == (
        "No buckling study has results for the model as it is now. Run study 3 first "
        "(run_studies).")
    ok(column, "run_studies", studies=[3])
    taken = one_step(column, "take_study_lengths")
    assert {**taken, "lengths": None} == {
        "taken": 3, "study": 3, "unit": "m", "lengths": None, "more": 0,
        "note": "Took the lengths of 3 members from the buckling study."}
    assert taken["lengths"][0] == {"member": 1, "axis": "z", "length": 12.0,
                                   "from": "The length member 1 buckles over in mode 1"}
    assert column.session.undo_label == "Take the lengths of 3 members from the buckling study"
    assert column.session.project.member_design == dict.fromkeys((1, 2, 3),
                                                                 MemberDesign(length_z=12.0))
    # The results still stand, so more can be taken; but there is no member left to look at.
    before = column.session.undo_steps
    assert ok(column, "take_study_lengths")["taken"] == 0
    assert column.session.undo_steps == before
    one_step(column, "delete_rows", table="member_design", keys=[1, 2, 3])
    assert one_step(column, "take_study_lengths", members=["2"], axes=["z"])["taken"] == 1
    assert list(column.session.project.member_design) == [2]


def test_a_study_to_take_lengths_from_that_it_refuses(column):
    def refusal(**arguments):
        return nothing_changes(column, "take_study_lengths", **arguments)

    assert refusal(study=9) == "Study 9 doesn't exist."
    assert refusal(study=1) == "Study 1 isn't a buckling study."
    assert refusal(study=3) == ("Study 3 has no results for the model as it is now. Run it first "
                                "(run_studies).")
    ok(column, "run_studies", studies="all")
    assert refusal(members=[99]) == "Member 99 doesn't exist."
    assert "Flexus found what holds it" in refusal(members=[1], axes=["y"])
    one_step(column, "update_rows", table="node_loads",
             changes=[{"key": 4, "values": {"fx": -150}}])
    assert "for the model as it is now" in refusal()  # they are out of date
    one_step(column, "change_study", study=3, settings={"elements_per_member": 1})
    ok(column, "run_studies", studies=[3])
    assert "2 or more" in refusal()
    ok(column, "delete_study", study=3)
    assert refusal().startswith("No buckling study has results for the model as it is now. Add one "
                                "first (add_study), with 2 or more elements")


def test_a_study_in_which_nothing_buckles_has_no_lengths_and_need_not_be_run_again(tmp_path):
    pulled = Toolbox(ProjectSession(strut(force=1e5)), workdir=tmp_path)
    ok(pulled, "run_studies", studies=[3])
    for arguments in ({}, {"study": 3}, {"members": [2]}):
        assert nothing_changes(pulled, "take_study_lengths", **arguments) == (
            "The buckling study found nothing that buckles, so it has no lengths to take.")
    second = ok(pulled, "add_study", kind="buckling")["study"]
    assert f"Run study {second} first" in nothing_changes(pulled, "take_study_lengths")


def test_the_lengths_are_in_the_units_of_the_project(column):
    one_step(column, "set_units", system="US · kip, ft")
    ok(column, "run_studies", studies=[3])
    taken = one_step(column, "take_study_lengths", members=[1])
    assert (taken["unit"], taken["lengths"][0]["length"]) == ("ft", 39.37)
    assert column.session.project.member_design[1].length_z == pytest.approx(39.37 * 0.3048)
    assert units.current().name == "US · kip, ft"


# ---- what the Assistant panel says of them -----------------------------------------------

def run(box, listed, name, arguments):
    """Call a tool as the panel does, and add its step to ``listed``."""
    session, labels = box.session, []
    before = session.revision
    edited = box.edit
    box.edit = lambda label, *args, **kwargs: (labels.append(label),
                                               edited(label, *args, **kwargs))[1]
    try:
        result = box.call(name, arguments)
    finally:
        box.edit = edited
    kind = next(tool.kind for tool in box.tools if tool.name == name)
    steps.add_step(listed, name, arguments, result, kind=kind, before=before,
                   after=session.revision, labels=labels)
    return result


def test_the_steps_of_a_design(column):
    listed = []
    ok(column, "run_studies", studies=[3])
    run(column, listed, "set_design_code", {"code": "en-1993"})
    run(column, listed, "take_study_lengths", {})
    run(column, listed, "update_rows", {"table": "member_design", "changes": [
        {"key": 1, "values": {"length_z": 6}}]})
    run(column, listed, "delete_rows", {"table": "member_design", "keys": [1]})
    assert [step.text for step in listed] == [
        "Changed the design code", "Took the lengths of 3 members from the buckling study",
        "Changed a member's design data", "Cleared the design of member 1"]


def test_what_it_asks_before_it_clears_lengths(column):
    def asked(keys):
        return asking.question("delete_rows", {"table": "member_design", "keys": keys},
                               session=column.session, tools=column.tools)

    assert asked([1]) == asking.Question(
        "Clear the design data of B1?", "Claude wants to clear the buckling lengths and other "
        "design data typed for B1. You can undo it.", "Clear")
    assert asked([1, 2]).title == "Clear the design data of 2 members?"
    assert asking.question("take_study_lengths", {}, session=column.session,
                           tools=column.tools) is None


def test_a_project_without_members(tmp_path):
    box = Toolbox(ProjectSession(templates.blank()), workdir=tmp_path)
    made = one_step(box, "set_design_code", code="aisc-lrfd")["design"]
    assert made["members_ready"] == 0
    assert [need["is"] for need in made["needs"]] == ["No members yet"] * 3 + ["None yet"]
    assert ok(box, "take_study_lengths")["taken"] == 0
    rows = ok(box, "list_rows", table="member_design")
    assert (rows["total"], rows["typed"], rows["to_look_at"]) == (0, [], [])


def test_the_study_with_the_lowest_factor_is_the_one_by_default(column):
    case = ok(column, "describe_project")["load_cases"][0]["name"]
    for name, factor in (("Half", 0.5), ("Double", 2)):
        one_step(column, "add_rows", table="combinations",
                 rows=[{"name": name, "purpose": "strength", "factors": {case: factor}}])
    half, double = (one_step(column, "add_study", kind="buckling", settings={
        "elements_per_member": 4}, loads={"apply": "combination", "of": name})["study"]
        for name in ("Half", "Double"))
    ok(column, "run_studies", studies=[3, half, double])
    assert one_step(column, "take_study_lengths", members=[1])["study"] == double
    assert one_step(column, "take_study_lengths", members=[2], study=half)["study"] == half
