"""Today's one analysis seen as three studies (flexus.app.studies): their names, their states
through every event of a run, and what each state says, as the U3 spec's R4.3 and R4.4
tables have them.

They need only NumPy and SciPy, so they run in the core-only CI job too.
"""

import pytest

from flexus.app import reports, templates
from flexus.app.studies import (BUCKLING, DIDNT_RUN, DONE, FAILED, KINDS, MODAL, NOT_RUN,
                                RUNNING, SKIPPED, STALE, STATE_NAMES, STATIC, Study,
                                loads_of_new, name_of)
from together import Together
from flexus.core.model.project import Combination, ProjectError, StudyLoads


@pytest.fixture(scope="module")
def portal():
    """The portal frame example and its results: every study finishes."""
    project = templates.portal_frame()
    return project, reports.analyze(project)


def states(runs, project, results=None):
    return {study.kind: study.state for study in runs.studies(project, results)}


def lines(runs, project, results=None):
    return {study.kind: study.line for study in runs.studies(project, results)}


def test_todays_three_studies_in_order_with_their_names():
    """R4.1, D1: Static and Buckling by their loads, Modal by the modes it asks for."""
    project = templates.portal_frame()
    studies = Together().studies(project, None)
    assert [study.kind for study in studies] == list(KINDS) == ["static", "modal", "buckling"]
    assert [study.title for study in studies] == ["Static — All loads", "Modal — 6 modes",
                                                  "Buckling — All loads"]
    assert [study.name for study in studies] == ["All loads", "6 modes", "All loads"]


def test_study_names_follow_the_settings():
    """P14, D1: Modes 8 makes "Modal — 8 modes", and one mode is "1 mode"."""
    project = templates.portal_frame()
    project.settings.modes = 8
    assert name_of(MODAL, project) == "8 modes"
    assert Study(MODAL, name_of(MODAL, project), NOT_RUN, "").title == "Modal — 8 modes"
    project.settings.modes = 1
    assert name_of(MODAL, project) == "1 mode"
    project.settings.buckling_modes = 7
    assert name_of(BUCKLING, project) == name_of(STATIC, project) == "All loads"


def test_a_new_study_runs_the_strength_envelope_unless_one_of_its_kind_does():
    project = templates.portal_frame()
    project.ensure_studies()
    project.add_combination(Combination("SLS-1", "service", {1: 1.0}))
    everything, strength = StudyLoads(), StudyLoads("envelope", "strength")
    assert [loads_of_new(kind, project) for kind in KINDS] == [everything] * 3
    project.add_combination(Combination("ULS-1", "strength", {1: 1.35}))
    assert [loads_of_new(kind, project) for kind in KINDS] == [strength, everything, strength]
    project.add_study(STATIC, loads=loads_of_new(STATIC, project))
    assert [loads_of_new(kind, project) for kind in KINDS] == [everything, everything, strength]


def test_study_states_through_every_event(portal):
    """P9, R4.3: each row of the table, from each state it can come from."""
    project, results = portal
    runs = Together()
    assert states(runs, project) == dict.fromkeys(KINDS, NOT_RUN)
    runs.started()
    assert states(runs, project) == dict.fromkeys(KINDS, RUNNING)
    runs.stopping()
    assert states(runs, project) == dict.fromkeys(KINDS, RUNNING)
    assert lines(runs, project) == dict.fromkeys(KINDS, "Stopping…")
    runs.finished(results)
    assert states(runs, project, results) == dict.fromkeys(KINDS, DONE)
    # An edit puts what had run out of date; results the session dropped with it.
    runs.edited()
    assert states(runs, project) == dict.fromkeys(KINDS, STALE)
    runs.edited()  # and again
    assert states(runs, project) == dict.fromkeys(KINDS, STALE)
    # The project changed while it ran: its results dropped, out of date.
    runs.started()
    runs.finished(None)
    assert states(runs, project) == dict.fromkeys(KINDS, STALE)
    # Refused by the project, or failed otherwise; each edited is out of date.
    for error, state in ((ProjectError("Add a support."), DIDNT_RUN),
                         (RuntimeError("singular"), FAILED)):
        runs.loaded()
        runs.started()
        runs.failed(error)
        assert states(runs, project) == dict.fromkeys(KINDS, state)
        runs.edited()
        assert states(runs, project) == dict.fromkeys(KINDS, STALE)
    # Not run stays not run through an edit; a new project puts everything back.
    runs.loaded()
    runs.edited()
    assert states(runs, project) == dict.fromkeys(KINDS, NOT_RUN)
    runs.started()
    runs.edited()  # while it runs: still running
    assert states(runs, project) == dict.fromkeys(KINDS, RUNNING)
    runs.loaded()
    assert states(runs, project, None) == dict.fromkeys(KINDS, NOT_RUN)


@pytest.mark.parametrize("before", ["not run", "finished", "didn't run", "failed", "stale"])
def test_stopping_puts_back_exactly_what_starting_found(portal, before):
    """P9: stopped() leaves each study as it was before Run, its message too."""
    project, results = portal
    runs = Together()
    kept = None
    if before == "finished":
        runs.started()
        runs.finished(results)
        kept = results
    elif before == "didn't run":
        runs.started()
        runs.failed(ProjectError("Node 3 has no member."))
    elif before == "failed":
        runs.started()
        runs.failed(ValueError("boom"))
    elif before == "stale":
        runs.started()
        runs.finished(None)
    found = runs.studies(project, kept)
    runs.started()
    runs.progressed("Natural frequencies: solving")
    runs.stopping()
    runs.stopped()
    assert runs.studies(project, kept) == found
    assert not runs.stopping_now


def test_an_edit_while_it_runs_makes_stopping_go_back_to_out_of_date(portal):
    """R4.3: what had run, edited while a new run goes on, is out of date if it is stopped;
    what had never run stays not run."""
    project, results = portal
    runs = Together()
    runs.started()
    runs.finished(results)
    runs.started()
    runs.edited()
    runs.stopped()
    assert states(runs, project) == dict.fromkeys(KINDS, STALE)
    runs.loaded()
    runs.started()
    runs.edited()
    runs.stopped()
    assert states(runs, project) == dict.fromkeys(KINDS, NOT_RUN)


@pytest.mark.parametrize("error", [ProjectError("Add a support."), RuntimeError("singular")],
                         ids=["refused", "failed"])
def test_an_edit_during_a_run_after_a_refused_or_failed_run_ends_out_of_date(portal, error):
    """R4.3: a run that was refused or failed had run, so edited while the next one goes on
    and then stopped, the studies are out of date, not as they were."""
    project, _results = portal
    runs = Together()
    runs.started()
    runs.failed(error)
    runs.started()
    runs.edited()
    assert states(runs, project) == dict.fromkeys(KINDS, RUNNING)
    runs.stopped()
    assert states(runs, project) == dict.fromkeys(KINDS, STALE)
    assert runs.error == ""


def test_each_states_mark_line_and_note(portal):
    """P10, R4.4: every cell of the table: the line the current study shows, the note RESULTS
    lists without results, and the state's name."""
    project, results = portal
    runs = Together()
    (study, *_) = runs.studies(project, None)
    assert (study.state, study.line, study.results_note) == (
        NOT_RUN, "Not run · press Run (F5)", "Press Run (F5) to see results.")
    runs.started()
    assert lines(runs, project)[STATIC] == "Running…"
    assert runs.progressed("Static analysis: solving")
    assert not runs.progressed("Static analysis: solving")  # no change, nothing to draw
    assert lines(runs, project) == dict.fromkeys(KINDS, "Running · Static analysis: solving")
    assert runs.studies(project, None)[1].results_note == "Running the analysis…"
    runs.stopping()
    assert lines(runs, project)[MODAL] == "Stopping…"
    runs.finished(results)
    assert lines(runs, project, results) == {STATIC: "Finished · 24 elements",
                                              MODAL: "Finished · 6/6 modes",
                                              BUCKLING: "Finished · 3/3 modes"}
    assert not runs.progressed("late")  # only while running
    runs.edited()
    study = runs.studies(project, None)[0]
    assert (study.line, study.results_note) == ("Out of date · press Run (F5)",
                                                "Out of date. Press Run (F5) again.")
    runs.started()
    runs.failed(ProjectError("Add at least one support."))
    study = runs.studies(project, None)[2]
    assert (study.state, study.line, study.note, study.results_note) == (
        DIDNT_RUN, "Didn't run · Add at least one support.", "Add at least one support.",
        "No results: the analysis didn't run.")
    runs.started()
    runs.failed(ZeroDivisionError("division by zero"))
    study = runs.studies(project, None)[1]
    assert (study.state, study.line, study.note, study.results_note) == (
        FAILED, "Failed · something went wrong in the solver", "",
        "No results: the analysis failed.")
    assert STATE_NAMES == {NOT_RUN: "Not run", RUNNING: "Running", DONE: "Finished",
                           SKIPPED: "Skipped", DIDNT_RUN: "Didn't run", FAILED: "Failed",
                           STALE: "Out of date"}


def test_a_skipped_study_says_why_from_the_analysis_note():
    """P10: the portal frame with no density skips its natural frequencies, and says why;
    a cantilever, in no compression, skips buckling."""
    project = templates.portal_frame()
    project.materials["Steel"].rho = 0.0
    project.self_weight = False
    results = reports.analyze(project)
    runs = Together()
    runs.started()
    runs.finished(results)
    static, modal, buckling = runs.studies(project, results)
    assert (static.state, buckling.state, modal.state) == (DONE, DONE, SKIPPED)
    assert modal.note == results.notes[0] and modal.note.startswith("Natural frequencies "
                                                                     "skipped: ")
    assert modal.line == ("Skipped · natural frequencies need a density for every material, "
                          "and 'Steel' has none. Set it on the Materials tab.")
    assert modal.results_note == ("Skipped: natural frequencies need a density for every "
                                  "material, and 'Steel' has none. Set it on the Materials tab.")
    cantilever = templates.cantilever()
    results = reports.analyze(cantilever)
    buckling = runs.studies(cantilever, results)[2]
    assert buckling.state == SKIPPED
    assert buckling.line == ("Skipped · no member is in compression under these loads, so "
                             "nothing can buckle.")


def test_fewer_modes_found_than_asked_are_counted_so():
    """P10, D2: one element with three free directions has only three modes to find."""
    project = templates.cantilever()
    project.settings.elements_per_member = 1
    results = reports.analyze(project)
    runs = Together()
    runs.started()
    runs.finished(results)
    assert lines(runs, project, results)[MODAL] == "Finished · 3/6 modes"
    assert lines(runs, project, results)[STATIC] == "Finished · 1 element"


def test_results_that_came_another_way_are_finished():
    """Results the session holds, which no run of this StudyRuns gave, as undo will bring
    back: the studies are finished, or skipped."""
    project = templates.portal_frame()
    results = reports.analyze(project)
    assert states(Together(), project, results) == dict.fromkeys(KINDS, DONE)
