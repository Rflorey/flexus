"""What Properties lists (flexus.app.inspector), for any front end: the Doc of each kind of
thing selected, the current study's results at the step the 3D view shows, a study's run
information (flexus.app.studies), and the text copied from it. No window here."""

import re
import time
from dataclasses import replace

import numpy as np
import pytest

from flexus.app import browser as listing
from flexus.app import diagrams
from flexus.app import inspector as insp
from flexus.app import reports, solids, templates, views
from flexus.app import studies as runs
from flexus.core.model.project import (Combination, LoadCase, MemberLoad, NodeLoad,
                                       ProjectError, SectionDef)
from flexus.fea.mesh import build_section
from test_envelopes import bridge
from test_load_cases import frame, with_combinations
from together import Together, build

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


@pytest.fixture(scope="module")
def solved():
    project = templates.portal_frame()
    return project, reports.analyze(project)


def done(project, results, **clock):
    """The studies of ``project`` after a run that took 2.5 s from 100 s after the epoch."""
    ticks = iter((10.0, 12.5))
    runner = Together(clock=lambda: next(ticks), wall=lambda: 100.0)
    runner.started()
    runner.finished(results)
    return runner, runner.studies(project, results)


def doc_of(selection, solved, current="static", modes=None, studies=None):
    project, results = solved
    _, finished = done(project, results)
    return build(selection, project, results, studies or finished, current, modes)


def lines(doc, key):
    section = next(s for s in doc.sections if s.key == key)
    return {line.label: line for line in section.lines}


def keys(doc):
    return [s.key for s in doc.sections]


# ---- the selections ----------------------------------------------------------------------------

def test_a_member_has_its_definition_results_and_the_studys_settings(solved):
    project, _ = solved
    doc = doc_of(("member", 1), solved)
    assert (doc.kind, doc.icon, doc.title) == ("member", "member", "Member 1")
    assert doc.subtitle == "Node 1 to 2 · 4 m · HEB 200"
    assert keys(doc) == ["definition", "section", "results", "settings"]
    definition = lines(doc, "definition")
    assert definition["Section"].values == ("HEB 200",) and definition["Section"].kind == "box"
    assert definition["Material"].values == ("Steel",)
    assert definition["Length"].values == ("4 m",) and definition["Length"].mono
    assert definition["Releases"].values == ("none",)
    assert definition["Nodes"].values == ("1 to 2",)
    assert "Line load" not in definition
    # A member with a line load and a release says so.
    project.member_loads[2] = templates.MemberLoad(wz=-5000.0)
    project.members[2].releases = "both"
    try:
        later = build(("member", 2), project, None, done(project, None)[1], "static")
        both = lines(later, "definition")
        assert both["Releases"].values == ("both ends",)
        assert both["Line load"].values == ("wz −5 kN/m",)
    finally:
        del project.member_loads[2]
        project.members[2].releases = "none"


@pytest.fixture(scope="module")
def beam():
    """A beam on two supports, loaded all along: its moment peaks half way along it."""
    project = templates.simply_supported()
    project.delete_member(2)
    project.members[1].end = 3  # one member the beam's whole length
    project.delete_node(2)
    return project, reports.analyze(project)


def test_a_members_results_are_its_forces_at_its_ends_and_peaks(beam):
    project, results = beam
    mid = next(iter(project.members))
    doc = doc_of(("member", mid), beam)
    section = next(s for s in doc.sections if s.key == "results")
    assert (section.title, section.qualifier, section.at) == ("Results", "Static", False)
    rows = lines(doc, "results")
    diagram = results.static.diagrams[mid]
    my = np.asarray(diagram["My"]) / 1e3
    shear = np.asarray(diagram["Vz"]) / 1e3
    assert rows["My end i"].values == ("0",)  # round-off next to the largest, as 0
    assert abs(my[0]) < 1e-6 * abs(my).max() and rows["My end i"].unit == "kN·m"
    assert rows["My end j"].values == ("0",)
    assert float(rows["Vz end i"].values[0].replace("−", "-")) < 0 < float(
        rows["Vz end j"].values[0].replace("−", "-"))
    peak = np.abs(my).argmax()
    assert 0 < peak < len(my) - 1
    # As the 3D view's diagrams show it: sagging positive, so the engine's -45 reads +45.
    assert rows["My peak"].values == (diagrams.signed(-my[peak]),)
    length = project.member_length(mid)
    assert rows["My peak"].note == f"x {float(diagram['x'][peak]):.2f} m"
    assert float(diagram["x"][peak]) == pytest.approx(length / 2, rel=1e-6)
    assert rows["Vz end i"].values == (listing.signed(shear[0]),)
    assert shear[0] == pytest.approx(-shear[-1])
    assert list(rows)[-1] == "Peak stress" and rows["Peak stress"].strong
    assert rows["Peak stress"].unit == "MPa"
    # No axial force and no force in Y: round-off next to the others is left out.
    assert "N" not in rows and "Vy" not in rows and "T" not in rows and "Mz" not in rows


def test_a_force_the_same_all_along_a_member_is_one_row_that_says_tension_or_compression(
        solved):
    project, results = solved
    rows = lines(doc_of(("member", 1), solved), "results")
    assert rows["Vz"].kind == "result" and rows["Vz"].unit == "kN"
    assert rows["N end i"].note == "" and "N" not in rows  # self-weight varies it
    column = templates.column()
    column_results = reports.analyze(column)
    studies = done(column, column_results)[1]
    doc = build(("member", 1), column, column_results, studies, "static")
    n = lines(doc, "results")["N"]
    assert (n.values, n.unit, n.note) == (("−100",), "kN", "compression")


def test_a_node_has_its_position_support_loads_and_what_it_does(solved):
    project, results = solved
    free = doc_of(("node", 2), solved)
    assert (free.icon, free.title) == ("pickNode", "Node 2")
    definition = lines(free, "definition")
    assert definition["Position"].values == ("0", "0", "4")
    assert definition["Position"].kind == "boxes"
    assert definition["Position"].unit == "m"
    assert definition["Load"].values == ("Fx 10 kN",)
    assert definition["Members"].values == ("1, 2",)
    assert "Support" not in definition
    results_rows = lines(free, "results")
    assert [name for name in results_rows][:4] == ["Movement", "ux", "uy", "uz"]
    assert results_rows["ux"].indent and results_rows["Movement"].strong
    assert "Rotation" in results_rows and "Reaction" not in results_rows
    support = doc_of(("node", 1), solved)
    held = lines(support, "definition")
    assert held["Support"].values == ("Fixed",) and held["Holds"].values == (
        "ux uy uz rx ry rz",)
    rows = lines(support, "results")
    assert rows["Movement"].values == ("0",) and "ux" not in rows  # held exactly
    assert rows["Reaction"].strong and rows["Reaction"].unit == "kN"
    assert {"Fx", "Fy", "Fz", "My"} <= set(rows)  # the planar frame's support holds a moment


def test_a_section_a_material_and_self_weight_say_what_they_are_and_who_uses_them(solved):
    project, _ = solved
    section = doc_of(("section", "HEB 200"), solved)
    rows = lines(section, "definition")
    assert rows["Used by"].values == ("2 members",) and rows["Members"].values == ("1, 3",)
    assert keys(section) == ["definition", "section", "settings"]  # sections have no results
    (block,) = next(s for s in section.sections if s.key == "section").lines
    assert (block.kind, block.label, block.note) == ("section", "HEB 200", "")
    assert [(label, unit) for label, _value, unit in block.values] == [
        ("A", "mm²"), ("I_{y}", "×10⁶ mm⁴"), ("I_{z}", "×10⁶ mm⁴")]
    material = lines(doc_of(("material", "Steel"), solved), "definition")
    assert material["E"].values == ("200",) and material["E"].unit == "GPa"
    assert material["ν"].values == ("0.3",) and material["Density"].unit == "kg/m³"
    assert material["Used by"].values == ("3 members",)
    weight = doc_of(("self_weight", None), solved)
    assert (weight.icon, weight.title) == ("weight", "Self-weight")
    rows = lines(weight, "definition")
    assert rows["Direction"].values == ("−Z (down)",) and rows["Acts on"].values == ("3 members",)


def test_several_things_at_once_are_a_summary(solved):
    members = doc_of(("many", (("member", 1), ("member", 3))), solved)
    assert (members.icon, members.title, members.subtitle) == ("member", "2 members", "Selected")
    rows = lines(members, "definition")
    assert rows["Members"].values == ("1, 3",)
    assert rows["Total length"].values == ("8 m",)
    assert rows["Sections"].values == ("HEB 200",) and rows["Released"].values == ("0 members",)
    peaks = lines(members, "results")
    assert {"|N| max", "Peak stress"} <= set(peaks) and peaks["Peak stress"].strong
    nodes = doc_of(("many", (("node", 1), ("node", 4))), solved)
    assert nodes.title == "2 nodes"
    rows = lines(nodes, "definition")
    assert rows["Supported"].values == ("2 nodes",)
    assert lines(nodes, "results")["Largest movement"].unit == "mm"
    mixed = doc_of(("many", (("node", 2), ("member", 3))), solved)
    assert mixed.title == "2 items"
    # Seven members are named six, then "and 1 more".
    assert insp._named(list(range(1, 8))) == "1, 2, 3, 4, 5, 6 and 1 more"
    assert insp._named([]) == "none"


def test_a_result_row_says_what_it_shows(solved):
    mode = doc_of(("result", ("mode", "modal", 2)), solved)
    assert (mode.icon, mode.title, mode.subtitle) == (
        "sModal", "Mode 2", "Result · Modal — 6 modes")
    rows = lines(mode, "definition")
    assert rows["Study"].values == ("Modal",) and rows["Frequency"].unit == "Hz"
    deflected = doc_of(("result", ("result", "static", "deflected")), solved)
    assert (deflected.icon, deflected.title) == ("deformed", "Deflected shape")
    assert "Shows" in lines(deflected, "definition")
    table = doc_of(("result", ("table", "static", "Reactions")), solved)
    assert table.icon == "reactions" and lines(table, "definition")["Shows"].values[0].startswith(
        "what the supports")
    buckling = doc_of(("result", ("mode", "buckling", 1)), solved)
    assert lines(buckling, "definition")["Load factor"].unit == ""
    group = doc_of(("result", ("modes", "modal")), solved)
    assert group.title == "Modes"


def test_what_is_not_in_the_project_is_nothing(solved):
    project, _ = solved
    for gone in (("member", 99), ("node", 99), ("section", "none"), ("material", "none"),
                 ("study", "nonlinear"), ("result", ("mode", "transient", 1)),
                 ("many", (("member", 1), ("member", 99))), ("many", (("member", 1),))):
        assert not listing.exists(gone, project), gone
        doc = doc_of(gone, solved)
        assert doc.kind == "none" and doc.hint and doc.title == ""
    assert listing.exists(("many", (("member", 1), ("node", 2))), project)
    assert listing.highlight_of(("many", (("member", 3), ("member", 1))), project) == (
        "members", (1, 3))
    assert listing.highlight_of(("many", (("member", 1), ("node", 2))), project) is None
    assert listing.selected_text(("many", (("member", 1), ("member", 3))), project) == (
        "2 members selected")
    assert listing.selected_text(("many", (("node", 1), ("member", 3))), project) == (
        "2 items selected")
    assert listing.selected_text(("study", "modal"), project) == ""


# ---- the step ----------------------------------------------------------------------------------

def test_results_follow_the_current_study_and_the_mode_the_3d_view_shows(solved):
    project, results = solved
    modes = {views.MODES: 2, views.BUCKLING: 1}
    modal = doc_of(("member", 1), solved, "modal", modes)
    section = next(s for s in modal.sections if s.key == "results")
    assert (section.title, section.qualifier, section.at) == ("Results at", "mode 3", True)
    rows = lines(modal, "results")
    assert rows["Frequency"].values == (f"{results.modal.frequencies[2]:.4g}",)
    assert rows["Frequency"].unit == "Hz" and rows["Frequency"].strong
    assert [label for label in rows if label.startswith("Relative")] == [
        "Relative movement end i", "Relative movement end j"]
    node = lines(doc_of(("node", 2), solved, "modal", modes), "results")
    assert {"Relative movement", "ux", "uy", "uz"} <= set(node)
    # Relative to the largest movement of any node in the shape, which is 1: a shape's size is
    # arbitrary.
    shape = results.modal.shapes[2]
    largest = max(np.linalg.norm(v[:3]) for v in shape.values())
    assert largest > 0 and node["Relative movement"].values == (
        f"{np.linalg.norm(shape[2][:3]) / largest:.4g}",)
    assert node["uz"].values[0] == f"{shape[2][2] / largest:.4g}".replace("-", "−")
    assert rows["Relative movement end j"].values == (
        f"{np.linalg.norm(shape[project.members[1].end][:3]) / largest:.4g}",)
    other = lines(doc_of(("node", 2), solved, "modal", {views.MODES: 0}), "results")
    assert other["Frequency"].values == (f"{results.modal.frequencies[0]:.4g}",)
    assert other["Relative movement"] != node["Relative movement"]
    buckling = doc_of(("member", 1), solved, "buckling", modes)
    assert next(s for s in buckling.sections if s.key == "results").qualifier == (
        "buckling mode 2")
    assert lines(buckling, "results")["Load factor"].values == (
        f"{results.buckling.factors[1]:.4g}",)
    # A step past the last is the last, as the Browser's current mode is.
    last = doc_of(("member", 1), solved, "modal", {views.MODES: 99})
    assert next(s for s in last.sections if s.key == "results").qualifier == "mode 6"


def test_a_section_a_material_and_self_weight_have_no_results_in_any_study(solved):
    for current in ("static", "modal", "buckling"):
        for selection in (("section", "HEB 200"), ("material", "Steel"), ("self_weight", None)):
            doc = doc_of(selection, solved, current)
            assert keys(doc) == (["definition", "section", "settings"] if selection[0] == "section"
                                 else ["definition", "settings"]), (current, selection)


def test_there_are_no_results_without_a_run_or_for_a_study_that_has_none(solved):
    project, results = solved
    studies = done(project, None)[1]
    none = build(("member", 1), project, None, studies, "static")
    assert keys(none) == ["definition", "section", "settings"]
    skipped = reports.Results(mesh=results.mesh, static=results.static,
                              notes=["Natural frequencies skipped: no density."])
    runner = Together()
    runner.started()
    runner.finished(skipped)
    doc = build(("member", 1), project, skipped, runner.studies(project, skipped),
                     "modal")
    assert keys(doc) == ["definition", "section", "settings"]


# ---- the study ---------------------------------------------------------------------------------

def study_lines(doc, key="analysis"):
    return {line.label: line for line in next(s for s in doc.sections if s.key == key).lines}


def test_a_finished_study_says_when_it_ran_and_how_long_it_took(solved):
    project, results = solved
    runner, studies = done(project, results)
    doc = build(("study", "static"), project, results, studies, "static")
    assert (doc.icon, doc.title, doc.subtitle) == ("sStatic", "Static — All loads", "Finished")
    rows = study_lines(doc)
    assert rows["Type"].values == ("Static",) and rows["Type"].note == "linear, beam elements"
    # Analysis says what it is and with what; how it went is Run info
    assert list(rows) == ["Type", "Elements per member"]
    assert rows["Elements per member"].values == ("8",)
    run = study_lines(doc, "run")
    assert run["Status"].kind == "chip" and run["Status"].values == ("Finished",)
    assert run["Status"].note == "in 2.5 s" and run["Ran"].values == (insp.when(100.0),)
    assert "Took" not in run and next(s for s in doc.sections if s.key == "run").layout == "table"
    assert keys(doc) == ["analysis", "run", "results", "settings"]
    brief = study_lines(doc, "results")
    assert brief["Largest movement"].unit == "mm" and brief["Highest stress"].unit == "MPa"
    modal = build(("study", "modal"), project, results, studies, "static")
    assert [line.label for line in next(s for s in modal.sections if s.key == "results").lines] == [
        f"Mode {k}" for k in range(1, 7)]
    assert study_lines(modal, "results")["Mode 1"].unit == "Hz"
    settings = next(s for s in doc.sections if s.key == "settings")
    assert settings.edit and [(line.label, line.values[0]) for line in settings.lines] == [
        ("Planar frame (X–Z)", "Yes"), ("Self-weight", "Included"),
        ("Elements per member", "8")]  # a static study has no modes
    assert settings.summary == "Planar frame, self-weight included, 8 elements per member"
    own = next(s for s in modal.sections if s.key == "settings")
    assert [(line.label, line.values[0]) for line in own.lines][-2:] == [
        ("Elements per member", "8"), ("Modes", "6")]
    assert own.summary.endswith("8 elements per member, 6 modes")


def test_each_state_a_study_can_be_in_says_what_it_is(solved):
    project, results = solved
    runner = Together(clock=iter(range(0, 100, 3)).__next__, wall=lambda: 1_000.0)

    def state_of(kind="static"):
        studies = runner.studies(project, runner_results[0])
        doc = build(("study", kind), project, runner_results[0], studies, kind)
        return doc, study_lines(doc, "run")

    runner_results = [None]
    doc, rows = state_of()
    assert rows["Status"].values == ("Not run",) and rows["Status"].note == ""
    assert "Ran" not in rows
    assert keys(doc) == ["analysis", "run", "settings"]
    runner.started()
    doc, rows = state_of()
    assert rows["Status"].values == ("Running",) and rows["Ran"].values == (insp.when(1_000.0),)
    assert rows["Status"].note == ""  # not yet taken a time
    runner.failed(RuntimeError("boom"))
    doc, rows = state_of()
    assert rows["Status"].values == ("Failed",) and rows["Status"].note == "in 3.0 s"
    runner.started()
    runner.failed(ProjectError("Add a support."))
    doc, rows = state_of("modal")
    assert rows["Status"].values == ("Didn't run",) and rows["Why"].values == ("Add a support.",)
    assert "Ran" not in rows and rows["Status"].note == ""  # it never ran
    runner.started()
    runner.finished(results)
    runner_results[0] = results
    doc, rows = state_of()
    assert rows["Status"].values == ("Finished",) and rows["Status"].note.startswith("in ")
    runner.edited()
    doc, rows = state_of()
    assert rows["Status"].values == ("Out of date",) and "Ran" in rows  # when it last ran
    skipped = reports.Results(mesh=results.mesh, static=results.static,
                              notes=["Natural frequencies skipped: no density."])
    runner.started()
    runner.finished(skipped)
    runner_results[0] = skipped
    doc, rows = state_of("modal")
    assert rows["Status"].values == ("Skipped",) and rows["Why"].values == ("No density.",)
    assert keys(doc) == ["analysis", "run", "settings"]  # the skip note is its Why, not said twice
    stopped = Together(clock=lambda: 0.0, wall=lambda: 5.0)
    stopped.started()
    stopped.stopped()
    assert (stopped.ran, stopped.took) == (None, None)


def test_a_run_stopped_puts_back_when_the_last_one_ran():
    ticks = iter((0.0, 2.0, 10.0, 11.0, 12.0))
    wall = iter((50.0, 60.0, 70.0))
    runner = Together(clock=lambda: next(ticks), wall=lambda: next(wall))
    runner.started()
    runner.finished(object())
    assert (runner.ran, runner.took) == (50.0, 2.0)
    runner.started()
    assert (runner.ran, runner.took) == (60.0, None)
    runner.stopped()
    assert (runner.ran, runner.took) == (50.0, 2.0)  # the run before is the one that stands
    runner.loaded()
    assert (runner.ran, runner.took) == (None, None)
    runner.started()
    runner.finished(None)  # the project changed meanwhile: its results were dropped
    assert (runner.state, runner.ran, runner.took) == ("stale", None, None)


def test_the_times_are_said_as_the_status_bar_says_them():
    assert [runs.seconds(s) for s in (0.04, 0.42, 4.25, 9.94, 9.96, 42.4)] == [
        "0.0 s", "0.4 s", "4.2 s", "9.9 s", "10 s", "42 s"]
    now = time.mktime((2026, 12, 14, 15, 0, 0, 0, 0, -1))
    morning = time.mktime((2026, 12, 14, 9, 5, 7, 0, 0, -1))
    other_day = time.mktime((2026, 12, 13, 23, 59, 0, 0, 0, -1))
    assert insp.when(morning, now) == "09:05:07"
    assert insp.when(other_day, now) == "2026-12-13 23:59"


# ---- load cases and combinations ---------------------------------------------------------------

def loads_doc(selection, project, editable=False):
    """Properties of ``selection`` in ``project``, which no study has run."""
    project.ensure_studies()
    return insp.build(selection, project, {}, runs.StudyRuns().studies(project, {}),
                      next(iter(project.studies)), editable=editable)


def rows(doc, key):
    return next(s.lines for s in doc.sections if s.key == key)


def shown(doc, key):
    """The rows of a section that have a name, as {name: what it shows}."""
    return {line.label: " ".join(filter(None, (*line.values, line.unit)))
            for line in rows(doc, key) if line.label}


def test_a_load_case_has_its_definition_its_total_its_factors_and_what_uses_it():
    """Wind is as the LoadCases board has it."""
    project = bridge()
    doc = loads_doc(("load_case", 3), project)
    assert (doc.icon, doc.title, doc.subtitle) == ("load", "Wind", "Load case · 23 loads")
    assert keys(doc) == ["definition", "total", "psi", "used"]
    assert shown(doc, "definition") == {"Name": "Wind", "Type": "Wind",
                                        "Own weight": "Not included"}
    assert shown(doc, "total") == {"Fx": "0 kN", "Fy": "+28.2 kN", "Fz": "0 kN"}
    pairs, note = rows(doc, "psi")
    assert (pairs.data, pairs.values) == (("ψ0", "ψ1", "ψ2"), ("0.6", "0.2", "0"))
    assert note.values == ("Recommended values. Change them if your National Annex differs.",)
    assert rows(doc, "used")[0].values == ("6 of 10 strength and 3 of 5 service combinations",)

    crowd = loads_doc(("load_case", 2), project)
    assert shown(crowd, "definition")["Category"] == "C: where people gather"
    weight = loads_doc(("load_case", 1), project)
    assert weight.subtitle == "Load case · own weight"
    assert shown(weight, "definition")["Own weight"] == "Included"
    assert "Category" not in shown(weight, "definition")
    assert keys(weight) == ["definition", "total", "used"]  # EN 1990 has no ψ for a dead load


def test_the_psi_factors_say_whose_they_are():
    project = with_combinations()

    def note():
        return rows(loads_doc(("load_case", 3), project), "psi")[1].values[0]

    project.update_load_case(3, replace(project.load_cases[3], psi=(0.5, 0.2, 0.0)))
    assert note() == "Typed values. Clear a box to go back to the recommended one."
    project.update_load_case(3, LoadCase("Rain", "rain"))
    assert rows(loads_doc(("load_case", 3), project), "psi")[0].values == ("", "", "")
    assert note() == ("EN 1990 gives rain no ψ factors. Type those of your National Annex.")
    project.update_load_case(3, LoadCase("Rain", "rain", psi=(0.5, 0.2, 0.0)))
    assert note() == "Typed values: EN 1990 gives rain no ψ factors."
    for kind in ("dead", "earthquake", "other"):  # nothing goes by the ψ factors of these
        project.update_load_case(3, LoadCase("Wind", kind))
        assert "psi" not in keys(loads_doc(("load_case", 3), project))


def test_an_american_projects_load_cases_have_no_psi_factors():
    assert "psi" in keys(loads_doc(("load_case", 3), frame()))  # no combinations yet
    assert "psi" in keys(loads_doc(("load_case", 3), with_combinations(code="en-6.10ab")))
    assert "psi" not in keys(loads_doc(("load_case", 3), with_combinations(code="lrfd-22")))


def test_a_combination_has_a_factor_for_each_load_case_its_reason_and_its_total():
    """ULS-1 is as the Combinations board has it."""
    project = bridge()
    doc = loads_doc(("combination", 1), project)
    assert (doc.icon, doc.title, doc.subtitle) == ("combo", "ULS-1", "Combination · strength")
    assert keys(doc) == ["definition", "factors", "total"]
    assert shown(doc, "definition") == {"Name": "ULS-1", "For": "Strength (ULS)"}
    assert [(line.label, line.data, *line.values) for line in rows(doc, "factors")] == [
        ("Self-weight", "G", "1.35"), ("Crowd 5 kN/m²", "Q", "1.5"), ("Wind", "W", "0.9"),
        ("", None, "EN 1990, 6.10. Crowd leads, so Wind is × ψ₀: 1.5 × 0.6 = 0.9.")]
    assert shown(doc, "total") == {"Fx": "0 kN", "Fy": "+25.38 kN", "Fz": "−945.3 kN"}
    add = rows(doc, "total")[-1]
    assert (add.kind, add.values, add.data) == ("study", ("Add a study of it",), (1, False))
    # One that a person typed has no reason, and a load case it leaves out no factor.
    project.add_combination(Combination("Uplift", "strength", {1: 0.9, 3: -1.5}))
    doc = loads_doc(("combination", 16), project)
    assert [line.values[0] for line in rows(doc, "factors")] == ["0.9", "–", "−1.5"]


def test_what_a_load_case_and_a_combination_are_can_be_edited():
    project = bridge()

    def controls(selection):
        doc = loads_doc(selection, project, editable=True)
        return {c.key: c.text for s in doc.sections for line in s.lines for c in line.controls}

    assert controls(("load_case", 2)) == {
        "load_cases.name": "Crowd 5 kN/m²", "load_cases.type": "Live",
        "load_cases.category": "C: where people gather", "load_cases.self_weight": "",
        "load_cases.psi0": "0.7", "load_cases.psi1": "0.7", "load_cases.psi2": "0.6"}
    assert controls(("combination", 5)) == {
        "combinations.name": "ULS-5", "combinations.purpose": "Strength (ULS)",
        "combinations.factor1": "1.35", "combinations.factor2": "0", "combinations.factor3": "0"}
    assert rows(loads_doc(("combination", 1), project, True), "total")[-1].data == (1, True)


def test_a_member_and_a_node_have_a_row_for_each_load_case_that_loads_them():
    project = frame()
    node = next(iter(project.load_cases[3].node_loads))
    mid = next(iter(project.load_cases[2].member_loads))
    project.add_node_load(node, NodeLoad(fz=-2e3), case=2)
    project.add_member_load(mid, MemberLoad(wx=1e3, axes="local"), case=3)
    for editable in (False, True):
        of_node = shown(loads_doc(("node", node), project, editable), "definition")
        assert of_node["Floor 5 kN/m²"] == "Fz −2 kN" and "Wind" in of_node
        of_member = shown(loads_doc(("member", mid), project, editable), "definition")
        assert of_member["Wind"] == "local wx 1 kN/m" and "Floor 5 kN/m²" in of_member
        assert "Load" not in of_node and "Line load" not in of_member
        load = loads_doc(("member_load", (3, mid)), project, editable)
        assert next(iter(shown(load, "definition").items())) == ("Load case", "Wind")
    alone = templates.portal_frame()  # with one load case nothing names it
    node = next(iter(alone.node_loads))
    assert "Load" in shown(loads_doc(("node", node), alone), "definition")
    assert "Load case" not in shown(loads_doc(("node_load", (1, node)), alone), "definition")


def test_a_total_that_needs_a_section_the_solver_would_refuse_is_left_out():
    project = frame()
    project.sections[project.members[1].section] = SectionDef("general", {})  # with no area
    assert rows(loads_doc(("load_case", 1), project), "total") == ()
    assert shown(loads_doc(("load_case", 3), project), "total")


def test_a_load_case_and_a_combination_are_copied_as_text():
    project = bridge()
    text = insp.copy_text(loads_doc(("load_case", 2), project, editable=True)).split("\n")
    assert text[0] == "Crowd 5 kN/m²\tLoad case · 24 loads"
    assert "Own weight\tno" in text and "ψ0\t0.7\tψ1\t0.7\tψ2\t0.6" in text
    text = insp.copy_text(loads_doc(("combination", 1), project, editable=True)).split("\n")
    assert "Crowd 5 kN/m² (Q)\t1.5" in text and "Fz\t−945.3\tkN" in text
    assert text[-1] == "Fz\t−945.3\tkN"  # not the button under it


# ---- copying -----------------------------------------------------------------------------------

def test_the_rows_are_copied_as_tab_separated_text(solved):
    doc = doc_of(("member", 1), solved)
    text = insp.copy_text(doc)
    rows = text.split("\n")
    assert rows[0] == "Member 1\tNode 1 to 2 · 4 m · HEB 200"
    assert "Definition" in rows and rows[rows.index("Definition") + 1] == "Section\tHEB 200"
    assert "Length\t4 m" in rows
    assert any(row.startswith("N end i\t") and row.split("\t")[2] == "kN" for row in rows)
    assert "Results Static" in rows and rows[-1] == "Elements per member\t8"
    folded = insp.copy_text(doc, {"definition", "settings"}).split("\n")
    assert "Definition" in folded and "Section\tHEB 200" not in folded
    assert folded[-1] == "Study settings"
    position = insp.copy_text(doc_of(("node", 2), solved)).split("\n")
    assert "Position\t0\t0\t4\tm" in position  # a row's cells, its unit last
    assert insp.copy_text(insp.Doc("none")) == ""


def test_a_diagram_that_turns_has_a_peak_row_and_one_that_runs_one_way_has_none(solved):
    """The portal frame's columns have moments that run one way along them; its beam's turns
    near its far end, between a positive end i and an end j of the same sign."""
    for mid in (1, 3):
        rows = lines(doc_of(("member", mid), solved), "results")
        assert not [label for label in rows if label.endswith("peak")], mid
    rows = lines(doc_of(("member", 2), solved), "results")
    assert (rows["My end i"].values, rows["My peak"].values, rows["My end j"].values) == (
        ("−22.45",), ("+38.64",), ("−39.53",))
    assert rows["My peak"].note == "x 2.81 m"
    labels = list(rows)
    assert labels.index("My end i") < labels.index("My peak") < labels.index("My end j")


def test_a_support_has_a_rotation_only_where_it_may_turn_and_a_moment_only_where_it_holds(
        solved, beam):
    rows = lines(doc_of(("node", 1), solved), "results")
    assert "Rotation" not in rows and "Mx" in rows  # held exactly; holds the frame's turn
    project, results = beam
    pinned = build(("node", 1), project, results, done(project, results)[1], "static")
    rows = lines(pinned, "results")
    assert {"Reaction", "Fx", "Fy", "Fz"} <= set(rows)
    assert not {"Mx", "My", "Mz"} & set(rows)  # a pin holds no turn
    assert "Rotation" in rows  # and it turns


def test_a_refused_run_that_is_then_out_of_date_has_no_when_it_ran(solved):
    """A run the project refused never ran: edited after it, the study is out of date, and
    says nothing of when it ran or how long it took, as before the refusal."""
    project, _ = solved
    runner = Together(clock=iter(range(10)).__next__, wall=lambda: 7.0)
    runner.started()
    runner.failed(ProjectError("Add a support."))
    runner.edited()
    doc = build(("study", "static"), project, None, runner.studies(project, None), "static")
    rows = study_lines(doc, "run")
    assert rows["Status"].values == ("Out of date",)
    assert "Ran" not in rows and rows["Status"].note == ""


def test_the_peak_of_a_diagram_is_the_largest_of_the_places_it_turns():
    peak = diagrams.interior_peak
    assert peak(np.array([0.0, 1.0, 0.0, 3.0, 0.0])) == 3  # the larger of two turns
    assert peak(np.array([0.0, -1.0, 0.0, -3.0, 0.0, 2.0, 0.0])) == 3  # below as well as above
    assert peak(np.array([-4.7, -1.0, 4.0, 1.0, -4.8])) == 2  # the sag between hogging ends
    assert peak(np.array([0.0, 1.0, 2.0, 3.0])) is None  # one way along it
    assert peak(np.array([3.0, 2.0, 1.0, -1.0])) is None
    assert peak(np.array([1.0, 2.0])) is None and peak(np.array([1.0, 2.0, 3.0])) is None


# ---- review fixes ------------------------------------------------------------------------------

def value_of(line):
    """A row's value as a float, whatever minus sign it is written with."""
    return float(line.values[0].replace("−", "-"))


def every_value(project, results, current, modes=None):
    """The value text of every row of the results of every node and member, in ``current``."""
    studies = done(project, results)[1]
    out = []
    for selection in [("node", n) for n in project.nodes] + [("member", m)
                                                              for m in project.members]:
        doc = build(selection, project, results, studies, current, modes)
        out += [(selection, line) for s in doc.sections if s.key == "results" for line in s.lines]
    return out


def test_a_members_shape_says_its_largest_movement_along_it_not_only_at_its_ends(beam):
    project, results = beam
    modes = {views.MODES: 0}
    rows = lines(doc_of(("member", 1), beam, "modal", modes), "results")
    # The simply supported beam's first mode is 0 at both ends and 1 at mid-span.
    assert rows["Relative movement end i"].values == ("0",)
    assert rows["Relative movement end j"].values == ("0",)
    assert rows["Largest relative movement"].strong
    assert value_of(rows["Largest relative movement"]) == pytest.approx(1.0, abs=1e-3)
    labels = list(rows)
    assert labels.index("Relative movement end j") < labels.index("Largest relative movement")


def test_round_off_is_cleaned_against_the_largest_of_its_kind_in_the_whole_model():
    project = templates.simply_supported()
    results = reports.analyze(project)
    rows = lines(build(("node", 2), project, results, done(project, results)[1], "static"),
                 "results")
    assert abs(results.static.displacements[2][3:]).max() > 0  # round-off was there
    assert "Rotation" not in rows and "rx" not in rows  # and is no turn at mid-span
    assert not any(line.values[0].count("e−") for line in rows.values())
    end = lines(build(("node", 1), project, results, done(project, results)[1], "static"),
                "results")
    assert "Rotation" in end and value_of(end["ry"]) != 0  # a real turn stays


@pytest.mark.parametrize("template", ["simply_supported", "column", "portal_frame", "cantilever"])
def test_no_row_of_any_study_is_round_off_written_as_a_number(template):
    project = getattr(templates, template)()
    results = reports.analyze(project)
    for current in ("static", "modal", "buckling"):
        for step in range(3):
            if getattr(results, current) is None:
                continue
            modes = {views.MODES: step, views.BUCKLING: step}
            for selection, line in every_value(project, results, current, modes):
                assert not re.search(r"e−(1\d|[2-9]\d)", line.values[0]), (
                    template, current, selection, line)


def test_a_fixed_support_lists_its_moments_even_when_they_are_0_and_a_pin_lists_none():
    project = templates.column()
    project.supports[1] = templates.FIXED
    results = reports.analyze(project)
    rows = lines(build(("node", 1), project, results, done(project, results)[1], "static"),
                 "results")
    assert [rows[name].values for name in ("Mx", "My", "Mz")] == [("0",)] * 3
    held = templates.column()  # holds one turn: its moment alone
    results = reports.analyze(held)
    rows = lines(build(("node", 1), held, results, done(held, results)[1], "static"),
                 "results")
    assert "Mz" in rows and not {"Mx", "My"} & set(rows)
    pinned = templates.simply_supported()
    results = reports.analyze(pinned)
    rows = lines(build(("node", 1), pinned, results, done(pinned, results)[1], "static"),
                 "results")
    assert not {"Mx", "My", "Mz"} & set(rows)


def test_numbers_are_written_with_the_true_minus_in_their_exponents_too(solved):
    assert insp.number(-5.984e-4) == "−5.984e−04"
    assert "-" not in insp.fmt_display("stress", -5.984e-4) and insp.fmt_display(
        "stress", -5.984e-4).startswith("−")
    project, results = solved
    studies = done(project, results)[1]
    for selection in (("node", 2), ("member", 2), ("study", "static"), ("study", "modal")):
        for current in ("static", "modal", "buckling"):
            doc = build(selection, project, results, studies, current)
            text = insp.copy_text(doc)
            assert not re.search(r"\de-\d", text), (selection, current)


def test_a_skipped_study_says_why_once_with_a_capital():
    project = templates.portal_frame()
    results = reports.analyze(project)
    skipped = reports.Results(mesh=results.mesh, static=results.static,
                              notes=["Natural frequencies skipped: no density.", "Check this."])
    runner = Together()
    runner.started()
    runner.finished(skipped)
    doc = build(("study", "modal"), project, skipped, runner.studies(project, skipped),
                     "modal")
    assert study_lines(doc, "run")["Why"].values == ("No density.",)
    notes = [line.values[0] for line in next(s for s in doc.sections if s.key == "notes").lines]
    assert notes == ["Check this."]


# ---- the numbers, against the analysis ----------------------------------------------------------

def test_a_nodes_movement_and_reaction_are_the_analysis_in_mm_and_kn(solved):
    project, results = solved
    static = results.static
    for nid in (2, 3):  # the frame's free corners
        rows = lines(doc_of(("node", nid), solved), "results")
        move = static.displacements[nid]
        assert value_of(rows["Movement"]) == pytest.approx(np.linalg.norm(move[:3]) * 1e3,
                                                           rel=1e-3)
        for name, axis in (("ux", 0), ("uz", 2)):
            assert value_of(rows[name]) == pytest.approx(move[axis] * 1e3, rel=1e-3)
        assert value_of(rows["ry"]) == pytest.approx(move[4], rel=1e-3)
    rows = lines(doc_of(("node", 1), solved), "results")
    reaction = static.reactions[1]
    assert value_of(rows["Reaction"]) == pytest.approx(np.linalg.norm(reaction[:3]) / 1e3,
                                                       rel=1e-3)
    for name, axis in (("Fx", 0), ("Fz", 2)):
        assert value_of(rows[name]) == pytest.approx(reaction[axis] / 1e3, rel=1e-3)
    assert value_of(rows["My"]) == pytest.approx(reaction[4] / 1e3, rel=1e-3)
    assert rows["Fz"].unit == "kN" and rows["My"].unit == "kN·m"


def test_a_members_peak_stress_and_several_members_maxima_are_the_analysis(solved):
    project, results = solved
    static = results.static
    for mid in (1, 2, 3):
        rows = lines(doc_of(("member", mid), solved), "results")
        assert value_of(rows["Peak stress"]) == pytest.approx(
            float(np.max(static.peak_stress[mid])) / 1e6, rel=1e-3)
    both = lines(doc_of(("many", (("member", 1), ("member", 2), ("member", 3))), solved),
                 "results")
    for name, key in (("|N| max", "N"), ("|My| max", "My")):
        scale = 1e3
        expect = max(float(np.abs(static.diagrams[m][key]).max()) for m in (1, 2, 3)) / scale
        assert value_of(both[name]) == pytest.approx(expect, rel=1e-3)
    pair = lines(doc_of(("many", (("member", 1), ("member", 3))), solved), "results")
    assert value_of(pair["|N| max"]) == pytest.approx(
        max(float(np.abs(static.diagrams[m]["N"]).max()) for m in (1, 3)) / 1e3, rel=1e-3)
    assert value_of(pair["Peak stress"]) == pytest.approx(
        max(float(np.max(static.peak_stress[m])) for m in (1, 3)) / 1e6, rel=1e-3)


def test_with_nothing_selected_a_static_study_lists_its_largest_stresses_and_displacement(
        solved):
    """As the SolidStress mockup's Properties has them: Max tension and Max compression, the
    normal stress on the members' surfaces, and Max displacement, then the members the
    stresses are in. The study selected keeps its own brief."""
    project, results = solved
    doc = doc_of(None, solved)
    assert doc.kind == "none" and doc.hint
    brief = next(s for s in doc.sections if s.key == "results")
    assert [line.label for line in brief.lines] == ["Max tension", "Max compression",
                                                    "Max displacement", ""]
    high, low = solids.extremes(results)
    rows = lines(doc, "results")
    assert rows["Max tension"].values[0].startswith("+")
    assert value_of(rows["Max tension"]) == pytest.approx(high[0] / 1e6, rel=1e-3)
    assert value_of(rows["Max compression"]) == pytest.approx(low[0] / 1e6, rel=1e-3)
    assert rows["Max compression"].values[0].startswith("−")
    assert value_of(rows["Max displacement"]) == pytest.approx(
        results.static.peak_movement()[1] * 1e3, rel=1e-3)
    assert (rows["Max tension"].unit, rows["Max displacement"].unit) == ("MPa", "mm")
    assert brief.lines[-1].kind == "text" and brief.lines[-1].values == (
        f"Largest in members {high[1]} (tension) and {low[1]} (compression).",)
    assert "Largest movement" in lines(doc_of(("study", "static"), solved), "results")


def test_the_static_studys_largest_movement_highest_stress_and_applied_force_are_the_analysis(
        solved):
    project, results = solved
    static = results.static
    brief = lines(doc_of(("study", "static"), solved), "results")
    where, move = static.peak_movement()
    assert value_of(brief["Largest movement"]) == pytest.approx(move * 1e3, rel=1e-3)
    assert brief["Largest movement"].note == f"at {results.mesh.describe(where)}"
    member, stress = static.peak_stress_member()
    assert value_of(brief["Highest stress"]) == pytest.approx(stress / 1e6, rel=1e-3)
    assert brief["Highest stress"].note == f"member {member}"
    assert value_of(brief["Applied Fz"]) == pytest.approx(static.applied[2] / 1e3, rel=1e-3)


# ---- a large model -----------------------------------------------------------------------------

def a_large_model(count=20_000):
    """A model of ``count`` members with made-up results, as the analysis would hold them."""
    project = templates.simply_supported()
    project.nodes = {n: (float(n), 0.0, 0.0) for n in range(1, count + 1)}
    project.members = {m: templates.MemberDef(m, m + 1, "Rect 100x300", "Steel")
                       for m in range(1, count)}
    per = project.settings.elements_per_member
    rng = np.random.default_rng(0)
    ids = list(project.nodes) + [("i", m, k) for m in project.members for k in range(1, per)]
    disp = {n: rng.normal(size=6) * 1e-3 for n in ids}
    keys = reports.DIAGRAM_KEYS + ("sigma_max", "sigma_min")
    diagrams = {m: {k: rng.normal(size=4 * per + 1) * 1e3 for k in keys} for m in project.members}
    peaks = {m: np.abs(rng.normal(size=per)) * 1e6 for m in project.members}
    static = reports.StaticResults(disp, {1: np.zeros(6)}, diagrams, peaks,
                                   np.array([0, 0, -1e5]), np.zeros(3))
    modal = reports.ModalResults(np.array([1.0, 2.0]),
                                 [{n: rng.normal(size=6) for n in ids} for _ in range(2)])

    name = "Rect 100x300"
    section = build_section(project.sections[name])

    class Mesh:
        element_count = count * per
        chains = {}
        sections = dict.fromkeys(project.members, section)
        solved_with = dict.fromkeys(project.members, (name, project.sections[name], 0.0))

        def describe(self, nid):
            return f"node {nid}"

    return project, reports.Results(mesh=Mesh(), static=static, modal=modal)


def test_selecting_in_a_large_model_does_not_scan_the_whole_model_each_time():
    project, results = a_large_model()
    runner = Together()
    runner.started()
    runner.finished(results)
    studies = runner.studies(project, results)
    for current, selections in (("modal", (("member", 500), ("node", 500), None)),
                                ("static", (("node", 500), None, ("study", "static")))):
        for selection in selections:
            build(selection, project, results, studies, current)  # works things out once
            began = time.perf_counter()
            for _ in range(5):
                build(selection, project, results, studies, current)
            each = (time.perf_counter() - began) / 5
            assert each < 0.1, (current, selection, each)
    # A later solve is its own: nothing worked out for these results is used for those.
    other = reports.Results(mesh=results.mesh, static=results.static,
                            modal=reports.ModalResults(np.array([1.0]),
                                                       [{1: np.array([5.0, 0, 0, 0, 0, 0]),
                                                         2: np.array([1.0, 0, 0, 0, 0, 0])}]))
    rows = lines(build(("node", 1), project, other, studies, "modal"), "results")
    assert rows["Relative movement"].values == ("1",)
