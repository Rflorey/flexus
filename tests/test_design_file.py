"""The design data (S2) in project files, in copies and in the history: what a file keeps of the
design code, the members' typed lengths, the materials' strengths and how the sections are made,
and that editing them leaves the results of an analysis as they are."""

import json
from dataclasses import replace

import pytest

from flexus.app import templates
from flexus.app.session import ProjectSession, copy_project, outdated_studies
from flexus.core.model.project import (Design, MaterialDef, MemberDesign, ProjectError,
                                       SectionDef)
from flexus.io import native_json

OWN = ((0.016, 355e6, 470e6), (0.040, 345e6, 470e6), (None, 335e6, 450e6))


def designed():
    """The footbridge with some of everything that a design keeps."""
    project = templates.footbridge()
    project.ensure_studies()  # as a file that opens has them
    project.set_design(Design("en-1993", gamma_m1=1.1, lateral="rolled", interaction="A"))
    steel = next(iter(project.materials))
    project.update_material(steel, steel, replace(project.materials[steel], grade="S355"))
    project.add_material("Mill's own", MaterialDef(210e9, 0.3, 7850.0, strengths=OWN))
    project.add_section("Tube", SectionDef("pipe", {"d": 0.1, "t": 0.005}, made="hot"))
    project.set_member_design(25, MemberDesign(length_z=8.5, k_z=1.0))
    project.set_member_design(1, MemberDesign(length_lt=0.0, moment_factor=1.13,
                                              loads_at="centre"))
    return project


def as_file(project):
    """What the file of ``project`` says, as JSON gives it back."""
    return json.loads(json.dumps(native_json.to_dict(project)))


def test_a_file_keeps_the_design(tmp_path):
    project = designed()
    path = tmp_path / "p.json"
    native_json.save(project, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == native_json.FILE_VERSION == 6
    assert data["design"] == {"code": "en-1993", "gamma_m0": 1.0, "gamma_m1": 1.1,
                              "gamma_m2": 1.25, "lateral": "rolled", "interaction": "A"}
    # Only what was typed, member by member.
    assert data["member_design"] == [
        {"member": 25, "length_z": 8.5, "k_z": 1.0},
        {"member": 1, "length_lt": 0.0, "moment_factor": 1.13, "loads_at": "centre"}]
    steel, own = data["materials"]
    assert steel["grade"] == "S355" and "strengths" not in steel
    assert "grade" not in own and own["strengths"] == [
        {"thickness": t, "fy": fy, "fu": fu} for t, fy, fu in OWN]
    assert [s.get("made") for s in data["sections"]] == [None, None, None, "hot"]
    assert native_json.load(path) == project


def test_a_file_says_nothing_of_a_design_that_a_project_doesnt_have():
    data = as_file(templates.cantilever())
    assert "design" not in data and "member_design" not in data
    assert set(data["materials"][0]) == {"name", "E", "nu", "rho"}
    assert all("made" not in section for section in data["sections"])
    opened = native_json.from_dict(data)
    assert opened.design == Design() and opened.member_design == {}


def test_a_design_that_is_partly_said_takes_the_recommended_values():
    data = as_file(templates.cantilever())
    data["design"] = {"code": "aisc-lrfd"}
    assert native_json.from_dict(data).design == Design("aisc-lrfd")


def test_an_older_file_opens_without_a_design():
    data = as_file(designed())
    data["version"] = 5
    opened = native_json.from_dict(data)
    assert opened.design == Design() and opened.member_design == {}


def of_member(data, mid):
    return next(item for item in data["member_design"] if item["member"] == mid)


@pytest.mark.parametrize("change, words", [
    (lambda d: d["design"].update(code="en-1994"), "The design code must be '', 'en-1993', "),
    (lambda d: d["design"].update(gamma=1.0), "The design has 'gamma', which Flexus doesn't know"),
    (lambda d: d.update(design="en-1993"), "The design must be an object, not 'en-1993'"),
    (lambda d: d["design"].update(gamma_m1="x"), "γM1 must be a number"),
    (lambda d: d["design"].update(gamma_m1=0.1), "γM1 must be from 0.5 to 3"),
    (lambda d: d["design"].update(lateral="x"), "The method for lateral-torsional buckling must"),
    (lambda d: of_member(d, 25).update(lenght_y=3.0),
     "The member design of member 25 has 'lenght_y', which Flexus doesn't know"),
    (lambda d: of_member(d, 25).update(member=1), "Member 1 is in the member design twice"),
    (lambda d: of_member(d, 25).update(member=999), "Member 999 doesn't exist"),
    (lambda d: of_member(d, 25).pop("member"), "damaged or incomplete"),
    (lambda d: of_member(d, 25).update(length_z=-1), "The length about z can't be negative"),
    (lambda d: of_member(d, 25).update(k_z=0), "k about z must be greater than zero"),
    (lambda d: of_member(d, 1).update(loads_at="web"), "The loads must act at 'top', 'centre' or"),
    (lambda d: d["materials"][0].update(grade="S999"), "S999"),
    (lambda d: d["materials"][1]["strengths"][0].update(fv=1),
     "A strength of a material has 'fv', which Flexus doesn't know"),
    (lambda d: d["materials"][1]["strengths"][0].pop("fu"), "damaged or incomplete"),
    (lambda d: d["materials"][1]["strengths"][0].update(fy=500e6), "fu"),
    (lambda d: d["sections"][0].update(made="forged"), "A section is made one of these ways"),
])
def test_a_file_whose_design_is_wrong_is_refused_with_a_clear_message(change, words):
    data = as_file(designed())
    change(data)
    with pytest.raises(ProjectError, match=words):
        native_json.from_dict(data)


# ---- copies, undo and results ----------------------------------------------------------------

def test_a_copy_keeps_the_design_and_shares_nothing_that_an_edit_changes():
    project = designed()
    copy = copy_project(project)
    assert copy == project
    copy.set_member_design(25, MemberDesign())
    copy.set_member_design(2, MemberDesign(k_y=0.7))
    copy.set_design(Design())
    copy.update_material("Mill's own", "Mill's own", MaterialDef(210e9, 0.3, 7850.0))
    assert project == designed()


#: Edits of the design alone, by name.
EDITS = {
    "the code": lambda p: p.set_design(Design("aisc-asd")),
    "a factor": lambda p: p.set_design(Design("en-1993", gamma_m0=1.05)),
    "a length": lambda p: p.set_member_design(1, MemberDesign(length_y=2.0)),
    "a grade": lambda p: p.update_material(
        "S355", "S355", replace(p.materials["S355"], grade="S275")),
    "strengths": lambda p: p.update_material(
        "S355", "S355", replace(p.materials["S355"], strengths=((None, 300e6, 400e6),))),
    "how a section is made": lambda p: p.update_section(
        "CHS 168.3x8", "CHS 168.3x8", replace(p.sections["CHS 168.3x8"], made="cold")),
}


@pytest.mark.parametrize("edit", EDITS)
def test_an_edit_of_the_design_leaves_every_studys_results(edit):
    before = templates.footbridge()
    after = copy_project(before)
    EDITS[edit](after)
    assert after != before
    assert outdated_studies(before, after) == ()


@pytest.mark.parametrize("change", [
    lambda p: p.update_node(1, 1, (0.0, -1.5, 0.1)),
    lambda p: p.update_material("S355", "S355",
                                replace(p.materials["S355"], grade="S275", E=200e9)),
    lambda p: p.update_member(1, 1, replace(p.members[1], roll=10.0)),
])
def test_an_edit_of_the_design_and_the_model_leaves_none(change):
    before = templates.footbridge()
    after = copy_project(before)
    after.set_design(Design("en-1993"))
    change(after)
    assert outdated_studies(before, after) is None


def test_undo_takes_back_the_design_and_redo_brings_it_again():
    session = ProjectSession(templates.footbridge())
    before = copy_project(session.project)
    session.edit("Change the design code", lambda p: p.set_design(Design("en-1993")))
    session.edit("Type a length", lambda p: p.set_member_design(25, MemberDesign(length_z=8.5)))
    assert session.project.member_design == {25: MemberDesign(length_z=8.5)}
    session.undo()
    assert session.project.member_design == {} and session.project.design.code == "en-1993"
    session.undo()
    assert session.project == before
    session.redo()
    session.redo()
    assert session.project.member_design == {25: MemberDesign(length_z=8.5)}
