"""A project's studies (flexus.core.model.project.StudyDef): their checks, the three a project
with none is given, adding, copying, renaming and deleting them, version 2 of the file that
keeps them and the older files that still open, and what solving one study gives (flexus.app.
analysis.solve). No window here, and only NumPy and SciPy, so these run in the core-only job
too."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from flexus.app import analysis, reports, templates
from flexus.app.session import ProjectSession
from flexus.core.model.project import (MAX_BUCKLING_MODES, MAX_ELEMENTS, MAX_MODES,
                                       MAX_STUDY_NAME, Project, ProjectError, Settings,
                                       StudyDef, check_study_name, default_study_name)
from flexus.io import native_json
from old_files import as_version

V1 = Path(__file__).parent / "data" / "projects" / "v1"


def three():
    project = templates.blank()
    project.ensure_studies()
    return project


# ---- the checks --------------------

def test_a_good_study_passes_its_check_and_keeps_its_values():
    study = StudyDef("  Wind  ", "modal", 4, 12, 2)
    study.check()
    assert (study.name, study.kind, study.elements_per_member, study.modes,
            study.buckling_modes) == ("Wind", "modal", 4, 12, 2)


@pytest.mark.parametrize("field, value, words", [
    ("name", "", "Give the study a name"),
    ("name", "   ", "Give the study a name"),
    ("name", "x" * (MAX_STUDY_NAME + 1), "60 characters"),
    ("name", 7, "must be text"),
    ("kind", "transient", "must be one of static, modal, buckling, not 'transient'"),
    ("elements_per_member", 0, f"Elements per member must be a whole number from 1 to "
                               f"{MAX_ELEMENTS}"),
    ("elements_per_member", MAX_ELEMENTS + 1, "from 1 to"),
    ("elements_per_member", 2.5, "whole number"),
    ("elements_per_member", True, "whole number"),
    ("modes", 0, f"from 1 to {MAX_MODES}"),
    ("modes", MAX_MODES + 1, "from 1 to"),
    ("buckling_modes", 0, f"from 1 to {MAX_BUCKLING_MODES}"),
    ("buckling_modes", "3", "whole number"),
])
def test_a_bad_study_is_refused_saying_why(field, value, words):
    study = StudyDef("Wind", "static")
    setattr(study, field, value)
    with pytest.raises(ProjectError, match=words):
        study.check()


@pytest.mark.parametrize("field, high", [("elements_per_member", MAX_ELEMENTS),
                                         ("modes", MAX_MODES),
                                         ("buckling_modes", MAX_BUCKLING_MODES)])
def test_each_number_may_be_its_least_and_its_most(field, high):
    for value in (1, high):
        study = StudyDef("Wind", "modal")
        setattr(study, field, value)
        study.check()
        assert getattr(study, field) == value


def test_a_name_is_60_characters_at_most_and_trimmed():
    assert check_study_name("x" * MAX_STUDY_NAME) == "x" * MAX_STUDY_NAME
    assert check_study_name("\t SLS-1 \n") == "SLS-1"


# ---- the three a project gets --------------------

def test_a_project_with_no_studies_gets_three_from_its_settings():
    project = templates.blank()
    assert project.studies == {}  # not made as the project is: Project() stays as it was
    project.settings.elements_per_member, project.settings.modes = 5, 1
    project.settings.buckling_modes = 2
    assert project.ensure_studies() is True
    assert [(i, s.kind, s.name, s.elements_per_member) for i, s in project.studies.items()] == [
        (1, "static", "All loads", 5), (2, "modal", "1 mode", 5), (3, "buckling", "All loads", 5)]
    assert project.studies[2].modes == 1 and project.studies[3].buckling_modes == 2
    assert project.ensure_studies() is False  # not made again


@pytest.mark.parametrize("name", [n for n in templates.EXAMPLES
                                  if n not in ("Footbridge 36 m", "Office frame")])
def test_an_example_starts_with_the_three_studies_a_session_makes(name):
    """All but the footbridge and the office frame, whose studies are their own
    (test_footbridge.py, test_office_frame.py)."""
    session = ProjectSession(templates.EXAMPLES[name]())
    studies = session.project.studies
    assert [(s.kind, s.name) for s in studies.values()] == [
        ("static", "All loads"), ("modal", "6 modes"), ("buckling", "All loads")]
    assert list(studies) == [1, 2, 3]


def test_a_new_blank_project_in_a_session_has_the_three_studies():
    assert list(ProjectSession(templates.blank()).project.studies) == [1, 2, 3]


def test_default_names_follow_the_modes():
    settings = Settings(modes=8)
    assert default_study_name("modal", settings) == "8 modes"
    settings.modes = 1
    assert default_study_name("modal", settings) == "1 mode"
    assert default_study_name("static", settings) == default_study_name("buckling", settings) == (
        "All loads")


# ---- adding, copying, renaming, deleting --------------------

def test_a_new_study_takes_the_settings_defaults_and_goes_last_with_a_unique_name():
    project = three()
    project.settings.elements_per_member, project.settings.modes = 3, 9
    first = project.add_study("modal")
    second = project.add_study("modal")
    third = project.add_study("modal")
    assert (first, second, third) == (4, 5, 6) and list(project.studies)[-3:] == [4, 5, 6]
    assert [project.studies[i].name for i in (4, 5, 6)] == ["9 modes", "9 modes (2)",
                                                           "9 modes (3)"]
    assert project.studies[4].elements_per_member == 3 and project.studies[4].modes == 9
    assert project.studies[project.add_study("static")].name == "All loads (2)"
    with pytest.raises(ProjectError, match="must be one of"):
        project.add_study("transient")


def test_a_copy_has_the_settings_and_a_name_one_number_on():
    project = three()
    project.studies[2].modes, project.studies[2].elements_per_member = 12, 2
    copy = project.add_study("modal", source=project.studies[2])
    assert project.studies[copy] == StudyDef("6 modes (2)", "modal", 2, 12, 3)
    again = project.add_study("modal", source=project.studies[copy])
    assert project.studies[again].name == "6 modes (3)"  # not "6 modes (2) (2)"
    assert project.studies[2].name == "6 modes"


def test_names_are_unique_within_a_kind_and_in_any_case():
    project = three()
    project.rename_study(2, "  Wind  ")
    assert project.studies[2].name == "Wind"
    other = project.add_study("modal", "Gust")
    with pytest.raises(ProjectError, match="Another modal study is called 'WIND' already"):
        project.rename_study(other, "WIND")
    project.rename_study(other, "gust")  # its own name, in another case: allowed
    project.rename_study(1, "Wind")  # another kind: allowed
    assert project.studies[other].name == "gust" and project.studies[1].name == "Wind"
    for bad, words in (("", "Give the study a name"), ("x" * 61, "60 characters")):
        with pytest.raises(ProjectError, match=words):
            project.rename_study(1, bad)
    assert project.studies[1].name == "Wind"  # the refused names changed nothing
    with pytest.raises(ProjectError, match="Study 99 doesn't exist"):
        project.rename_study(99, "x")


def test_a_project_keeps_at_least_one_study():
    project = three()
    project.delete_study(2)
    project.delete_study(1)
    assert list(project.studies) == [3]
    with pytest.raises(ProjectError, match="keeps at least one study"):
        project.delete_study(3)
    assert project.add_study("static") == 4  # ids aren't reused below the largest


def test_the_session_copies_the_studies_so_an_edit_leaves_the_old_project_as_it_was():
    session = ProjectSession(templates.cantilever())
    before = session.project
    session.edit("Rename", lambda p: p.rename_study(1, "Dead load"), drops=())
    assert before.studies[1].name == "All loads"
    assert session.project.studies[1].name == "Dead load"


# ---- results kept by study --------------------

def test_each_study_has_its_own_results_which_an_edit_drops_all_or_some_of():
    session = ProjectSession(templates.cantilever())
    heard = []
    session.subscribe(heard.append)
    session.set_study_results(1, "A")
    session.set_study_results(2, "B")
    assert (session.results_of(1), session.results_of(2), session.results_of(3)) == ("A", "B", None)
    assert session.study_results == {1: "A", 2: "B"}
    assert heard[-1].kind == "results" and heard[-1].study == 2
    session.edit("Study settings", lambda p: setattr(p.studies[1], "elements_per_member", 2),
                 drops=(1,))
    assert session.study_results == {2: "B"} and heard[-1].dropped_studies == (1,)
    assert heard[-1].dropped_results and not heard[-1].all_studies
    session.edit("Rename", lambda p: p.rename_study(2, "x"), drops=(), model=False)
    assert session.study_results == {2: "B"} and not heard[-1].dropped_results
    assert not heard[-1].model
    session.edit("Move a node", lambda p: p.update_node(2, 2, (4.0, 0.0, 0.0)))
    assert session.study_results == {} and heard[-1].all_studies and heard[-1].model
    assert heard[-1].dropped_studies == (2,)


def test_results_of_a_project_that_changed_are_not_kept():
    session = ProjectSession(templates.cantilever())
    revision = session.revision
    session.edit("Rename", lambda p: p.rename_study(1, "x"), drops=())
    assert session.accept_study_results(1, "A", revision) is False
    assert session.accept_study_results(1, "A", session.revision) is True
    assert session.accept_study_results(9, "A", session.revision) is False  # no such study
    assert session.results_of(1) == "A"
    session.load(templates.cantilever())
    assert session.study_results == {}  # opening another project drops them


# ---- the file --------------------

def test_the_file_keeps_studies_in_order_with_their_ids(tmp_path):
    project = three()
    project.settings.modes = 4
    sid = project.add_study("buckling", "Pinned")
    project.studies[sid].buckling_modes = 5
    project.studies[2].modes, project.studies[2].elements_per_member = 9, 3
    project.delete_study(1)
    path = tmp_path / "p.json"
    native_json.save(project, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == native_json.FILE_VERSION
    assert data["settings"]["modes"] == 4  # settings still saved
    assert data["studies"] == [
        {"id": 2, "name": "6 modes", "kind": "modal", "elements_per_member": 3, "modes": 9},
        {"id": 3, "name": "All loads", "kind": "buckling", "elements_per_member": 8,
         "buckling_modes": 3, "loads": "all"},
        {"id": 4, "name": "Pinned", "kind": "buckling", "elements_per_member": 8,
         "buckling_modes": 5, "loads": "all"}]
    again = native_json.load(path)
    assert list(again.studies) == [2, 3, 4]
    # (what a kind doesn't use isn't kept: a buckling study reads its modes back from the settings)
    for sid, study in project.studies.items():
        got = again.studies[sid]
        assert (got.name, got.kind, got.elements_per_member) == (
            study.name, study.kind, study.elements_per_member)
    assert again.studies[2].modes == 9 and again.studies[4].buckling_modes == 5


@pytest.mark.parametrize("name", sorted(p.stem for p in V1.glob("*.json")))
def test_a_real_version_1_file_opens_with_the_three_studies(name):
    path = V1 / f"{name}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["format"] == "frame3d-project" and data["version"] == 1 and "studies" not in data
    project = native_json.load(path)
    settings = project.settings
    modes = f"{settings.modes} mode{'' if settings.modes == 1 else 's'}"
    assert [(s.kind, s.name, s.elements_per_member) for s in project.studies.values()] == [
        ("static", "All loads", settings.elements_per_member),
        ("modal", modes, settings.elements_per_member),
        ("buckling", "All loads", settings.elements_per_member)]
    assert project.studies[2].modes == settings.modes
    assert project.studies[3].buckling_modes == settings.buckling_modes


def test_a_flexus_version_1_file_opens_with_three_studies_too(tmp_path):
    data = as_version(native_json.to_dict(templates.portal_frame()), 1)
    path = tmp_path / "old.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert [s.kind for s in native_json.load(path).studies.values()] == [
        "static", "modal", "buckling"]


def test_a_file_newer_than_this_flexus_is_refused(tmp_path):
    data = native_json.to_dict(templates.portal_frame())
    data["version"] = native_json.FILE_VERSION + 1
    path = tmp_path / "new.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ProjectError, match="saved by a newer version of Flexus"):
        native_json.load(path)


@pytest.mark.parametrize("change, words", [
    (lambda s: s.update(kind="transient"), "must be one of static, modal, buckling"),
    (lambda s: s.update(elements_per_member=0), "Elements per member must be a whole number"),
    (lambda s: s.update(elements_per_member=51), "from 1 to 50"),
    (lambda s: s.update(modes=99, kind="modal"), "number of modes must be a whole number"),
    (lambda s: s.update(buckling_modes="x", kind="buckling"), "buckling modes must be"),
    (lambda s: s.update(name=""), "Give the study a name"),
    (lambda s: s.update(name="n" * 61), "60 characters"),
    (lambda s: s.update(id=0), "id must be a whole number, 1 or more"),
    (lambda s: s.update(id=True), "id must be a whole number"),
    (lambda s: s.update(id="2"), "id must be a whole number"),
    (lambda s: s.update(id=2), "Two studies have the id 2"),
])
def test_bad_studies_in_a_file_are_refused_with_a_clear_message(change, words):
    data = native_json.to_dict(templates.portal_frame())
    change(data["studies"][0])
    if "id" in str(words) and "Two studies" in words:
        data["studies"][0]["id"] = 2
    with pytest.raises(ProjectError, match=words):
        native_json.from_dict(data)


def test_a_study_that_is_missing_something_is_damaged_not_a_crash():
    data = native_json.to_dict(templates.portal_frame())
    del data["studies"][0]["kind"]
    with pytest.raises(ProjectError, match="damaged or incomplete"):
        native_json.from_dict(data)
    data["studies"][0] = "static"
    with pytest.raises(ProjectError, match="must be an object"):
        native_json.from_dict(data)


def test_a_file_with_an_empty_list_of_studies_gets_the_three():
    data = native_json.to_dict(templates.portal_frame())
    data["studies"] = []
    assert list(native_json.from_dict(data).studies) == [1, 2, 3]


def test_a_study_may_leave_out_what_the_settings_say():
    data = native_json.to_dict(templates.portal_frame())
    data["settings"]["elements_per_member"] = 5
    data["studies"] = [{"id": 7, "name": "Only", "kind": "static"}]
    project = native_json.from_dict(data)
    assert list(project.studies) == [7] and project.studies[7].elements_per_member == 5


# ---- what solving a study gives --------------------

def test_a_study_solves_only_its_kind_with_its_own_settings():
    project = templates.portal_frame()
    project.ensure_studies()
    project.studies[2].modes = 2
    static = analysis.solve(project, project.studies[1]).results
    modal = analysis.solve(project, project.studies[2]).results
    buckling = analysis.solve(project, project.studies[3]).results
    assert static.static is not None and static.modal is None and static.buckling is None
    assert modal.static is None and len(modal.modal.frequencies) == 2 and modal.buckling is None
    assert buckling.static is None and len(buckling.buckling.factors) == 3
    assert buckling.mesh.element_count == static.mesh.element_count == 24


def test_a_modal_study_of_3_modes_and_one_of_6_give_the_same_first_three_frequencies():
    project = templates.portal_frame()
    project.ensure_studies()
    few = project.add_study("modal", "Three")
    project.studies[few].modes = 3
    six = analysis.solve(project, project.studies[2]).results.modal.frequencies
    three_ = analysis.solve(project, project.studies[few]).results.modal.frequencies
    assert len(six) == 6 and len(three_) == 3
    np.testing.assert_allclose(three_, six[:3], rtol=1e-9)


def test_two_static_studies_of_4_and_16_elements_give_the_same_end_moments_on_the_portal_frame():
    project = templates.portal_frame()
    project.ensure_studies()
    coarse, fine = project.studies[1], StudyDef("Fine", "static", 16)
    project.studies[1].elements_per_member = 4
    project.studies[9] = fine
    a = analysis.solve(project, coarse).results
    b = analysis.solve(project, fine).results
    assert a.mesh.element_count == 12 and b.mesh.element_count == 48
    for member in project.members:
        for key in ("N", "Vz", "My"):
            ends_a = (a.static.diagrams[member][key][0], a.static.diagrams[member][key][-1])
            ends_b = (b.static.diagrams[member][key][0], b.static.diagrams[member][key][-1])
            scale = max(abs(ends_a[0]), abs(ends_a[1]), 1.0)
            np.testing.assert_allclose(ends_a, ends_b, rtol=0, atol=1e-6 * scale,
                                       err_msg=f"member {member} {key}")


@pytest.mark.parametrize("name", templates.FIRST_EXAMPLES[:3])
def test_the_first_three_examples_through_their_studies_equal_the_whole_analysis(name):
    project = templates.EXAMPLES[name]()
    project.ensure_studies()
    whole = reports.analyze(project)
    parts = [analysis.solve(project, study).results for study in project.studies.values()]
    static, modal, buckling = parts
    for node, moved in whole.static.displacements.items():
        np.testing.assert_allclose(static.static.displacements[node], moved, rtol=1e-9, atol=1e-15)
    for member, diagram in whole.static.diagrams.items():
        for key, values in diagram.items():
            np.testing.assert_allclose(static.static.diagrams[member][key], values,
                                       rtol=1e-9, atol=1e-9)
    assert (whole.modal is None) == (modal.modal is None)
    if whole.modal is not None:
        np.testing.assert_allclose(modal.modal.frequencies, whole.modal.frequencies, rtol=1e-9)
    assert (whole.buckling is None) == (buckling.buckling is None)
    if whole.buckling is not None:
        np.testing.assert_allclose(buckling.buckling.factors, whole.buckling.factors, rtol=1e-9)
    assert sorted(modal.notes + buckling.notes + static.notes) == sorted(whole.notes)


def test_planar_and_self_weight_are_the_models_for_every_study():
    project = templates.portal_frame()
    project.ensure_studies()
    for study in project.studies.values():
        assert project.study_settings(study).planar
    project.self_weight = False
    heavy = analysis.solve(templates.portal_frame(), project.studies[1]).results.static
    light = analysis.solve(project, project.studies[1]).results.static
    assert not np.allclose(heavy.applied, light.applied)  # the model's setting reached the study


def test_solving_a_study_leaves_the_project_as_it_was():
    project = templates.portal_frame()
    project.ensure_studies()
    before = replace(project.studies[1])
    settings = replace(project.settings)
    analysis.solve(project, project.studies[1])
    assert project.studies[1] == before and project.settings == settings
    assert isinstance(project, Project)


@pytest.mark.parametrize("length", [57, 58, 59, 60])
def test_a_copy_of_a_long_name_still_fits_the_limit(length):
    project = templates.portal_frame()
    project.ensure_studies()
    project.studies[1].name = "n" * length
    sid = project.add_study("static", source=project.studies[1])
    again = project.add_study("static", source=project.studies[sid])
    for number in (sid, again):
        assert len(project.studies[number].name) <= MAX_STUDY_NAME
        check_study_name(project.studies[number].name)
    assert len({s.name.casefold() for s in project.studies.values() if s.kind == "static"}) == 3
    native_json.from_dict(native_json.to_dict(project))  # and the file reopens


@pytest.mark.parametrize("sid", [2**31, 2**31 - 1, 2**63])
def test_a_study_id_too_big_for_the_windows_signals_is_refused(sid):
    data = native_json.to_dict(templates.portal_frame())
    data["studies"][0]["id"] = sid
    with pytest.raises(ProjectError, match="id must be a whole number"):
        native_json.from_dict(data)


def test_the_biggest_study_id_there_is_leaves_room_for_the_next():
    data = native_json.to_dict(templates.portal_frame())
    data["studies"][0]["id"] = 2**31 - 2
    project = native_json.from_dict(data)
    assert project.next_study_id() == 2**31 - 1


def test_two_studies_of_a_kind_with_one_name_in_a_file_are_refused():
    data = native_json.to_dict(templates.portal_frame())
    first = data["studies"][0]
    data["studies"].append({**first, "id": 9, "name": first["name"].upper()})
    with pytest.raises(ProjectError, match="Two static studies are called"):
        native_json.from_dict(data)
    data["studies"][-1]["kind"] = "modal"  # the same name in another kind is fine
    data["studies"][-1]["name"] = data["studies"][0]["name"]
    native_json.from_dict(data)
