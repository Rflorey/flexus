"""The session's history (ProjectSession.undo, redo): each edit keeps the state it leaves, undo
and redo move between states and bring back each one's project, revision and results, and
results that an edit makes out of date are kept as stale results until a run replaces them."""

from dataclasses import replace

import pytest

from flexus.app import session as sessions
from flexus.app import templates
from flexus.app.session import Event, ProjectSession
from flexus.core.model.project import MaterialDef, MemberDef, Project, ProjectError, SectionDef


def roll(session, value, label=None, **kwargs):
    return session.edit(label or f"Roll {value}",
                        lambda p: setattr(p.members[1], "roll", float(value)), **kwargs)


@pytest.fixture
def session():
    return ProjectSession(templates.cantilever())


def studies(session):
    return list(session.project.studies)


def test_undo_and_redo_restore_the_project_and_its_revision(session):
    first, revision = session.project, session.revision
    roll(session, 1)
    second, second_revision = session.project, session.revision
    roll(session, 2)
    assert session.undo_steps == 2 and session.undo_label == "Roll 2"
    session.undo()
    assert session.project is second and session.revision == second_revision
    assert session.undo_label == "Roll 1" and session.redo_label == "Roll 2"
    session.undo()
    assert session.project is first and session.revision == revision
    assert session.undo_label is None and not session.can_undo and session.redo_steps == 2
    session.redo()
    assert session.project is second and session.revision == second_revision
    session.redo()
    assert session.project.members[1].roll == 2.0 and not session.can_redo
    assert session.redo_label is None


def test_what_undo_restored_is_as_it_was_and_not_changed_by_what_follows(session):
    roll(session, 1)
    session.undo()
    roll(session, 5)  # an edit of the restored project must not change the one it left
    session.undo()
    assert session.project.members[1].roll == 0.0
    session.redo()
    assert session.project.members[1].roll == 5.0


def test_dirty_follows_the_revision_and_is_false_again_at_the_saved_state(session, tmp_path):
    session.save_as(tmp_path / "a.json")
    assert not session.dirty
    roll(session, 1)
    roll(session, 2)
    assert session.dirty
    session.undo(2)
    assert not session.dirty
    session.redo()
    assert session.dirty
    session.undo()
    assert not session.dirty
    roll(session, 3)
    session.save()  # the state after the edit is saved
    roll(session, 4)
    session.undo()
    assert not session.dirty
    session.undo()
    assert session.dirty


def test_the_history_survives_save_and_save_as_which_names_every_state_alike(session, tmp_path):
    roll(session, 1)
    session.save_as(tmp_path / "named.json")
    assert session.undo_steps == 1
    session.undo()
    assert session.project.title == "named"
    session.redo()
    assert session.project.title == "named" and session.undo_steps == 1


def test_an_edit_clears_what_redo_could_make_again(session):
    roll(session, 1)
    roll(session, 2)
    session.undo(2)
    assert session.redo_steps == 2
    roll(session, 3)
    assert session.redo_steps == 0 and not session.can_redo and session.undo_steps == 1
    with pytest.raises(ValueError):
        session.redo()


def test_an_edit_that_is_refused_changes_nothing_in_the_history(session):
    roll(session, 1)
    session.undo()
    with pytest.raises(ProjectError):
        session.edit("Add node", lambda p: p.add_node(1, (0, 0, 0)))
    assert session.undo_steps == 0 and session.redo_steps == 1


def test_undo_and_redo_say_what_they_did_in_one_event_each(session):
    heard = []
    session.subscribe(heard.append)
    roll(session, 1, "First", model=True)
    roll(session, 2, "Second", model=False)
    roll(session, 3, "Third")
    heard.clear()
    event = session.undo()
    assert heard == [event] and event.kind == "edited" and event.step == "undo"
    assert (event.label, event.steps, event.model) == ("Third", 1, True)
    session.undo()  # the second changed no model
    assert (heard[-1].label, heard[-1].model) == ("Second", False)
    session.redo()
    assert (heard[-1].step, heard[-1].label, heard[-1].model) == ("redo", "Second", False)
    session.redo()
    heard.clear()
    event = session.undo(3)
    assert len(heard) == 1 and event.steps == 3 and event.label == "Third"
    assert event.model  # two of the three did
    event = session.redo(2)
    assert len(heard) == 2 and (event.steps, event.label, event.step) == (2, "First", "redo")
    assert event.model
    assert session.redo_label == "Third" and session.undo_label == "Second"


def test_undo_of_edits_that_changed_no_model_says_so(session):
    roll(session, 1, model=False)
    roll(session, 2, model=False)
    assert not session.undo(2).model
    assert not session.redo(2).model


def test_undo_and_redo_refuse_more_than_there_is(session):
    roll(session, 1)
    for steps in (0, 2, -1):
        with pytest.raises(ValueError):
            session.undo(steps)
    session.undo()
    with pytest.raises(ValueError):
        session.undo()
    for steps in (0, 2):
        with pytest.raises(ValueError):
            session.redo(steps)
    assert session.undo_steps == 0 and session.redo_steps == 1


def test_the_results_solved_for_a_state_come_back_with_it(session):
    first, other = studies(session)[:2]
    session.set_study_results(first, "A")
    session.set_results("whole A")
    roll(session, 1)
    assert session.results_of(first) is None and session.results is None
    session.set_study_results(first, "B")
    session.set_study_results(other, "C")
    session.set_results("whole B")
    session.undo()
    assert session.results_of(first) == "A" and session.results_of(other) is None
    assert session.results == "whole A" and session.study_results == {first: "A"}
    session.redo()
    assert session.results_of(first) == "B" and session.results_of(other) == "C"
    assert session.results == "whole B"
    session.undo()
    session.set_study_results(first, "A2")  # solved after returning: kept with that state
    session.redo()
    session.undo()
    assert session.results_of(first) == "A2"


def test_undo_says_which_studies_results_came_back_and_which_went(session):
    first, second = studies(session)[:2]
    session.set_study_results(first, "A")
    roll(session, 1)
    session.set_study_results(second, "B")
    heard = []
    session.subscribe(heard.append)
    event = session.undo()
    assert event.restored_studies == (first,) and event.dropped_studies == (second,)
    assert event.dropped_results and event.edited_studies == (second,)
    event = session.redo()
    assert event.restored_studies == (second,) and event.dropped_studies == (first,)
    assert event.dropped_results
    roll(session, 2)  # nothing solved in the new state
    event = session.undo()
    assert event.restored_studies == (second,) and not event.dropped_results


def test_a_study_whose_results_differ_from_those_now_is_restored_and_one_that_is_alike_is_not(
        session):
    first, second = studies(session)[:2]
    session.set_study_results(first, "A")
    session.set_study_results(second, "S")
    roll(session, 1, drops=(first,))  # the second's results stay
    session.set_study_results(first, "B")  # solved again for the new state
    event = session.undo()
    assert session.results_of(first) == "A" and event.restored_studies == (first,)
    assert session.results_of(second) == "S"  # the very same results, so not restored again
    assert event.dropped_studies == ()
    event = session.redo()
    assert event.restored_studies == (first,) and session.results_of(first) == "B"


def test_results_of_the_whole_analysis_that_a_step_takes_away_count_as_dropped(session):
    roll(session, 1)
    session.set_results("whole")
    event = session.undo()
    assert session.results is None and event.dropped_results
    assert event.dropped_studies == () and event.restored_studies == ()
    event = session.redo()
    assert session.results == "whole" and not event.dropped_results


def test_an_edit_makes_results_stale_not_gone(session):
    first, second = studies(session)[:2]
    session.set_study_results(first, "A")
    session.set_study_results(second, "B")
    session.set_results("whole")
    solved_at = session.revision
    roll(session, 1)
    assert session.results_of(first) is None and session.results is None
    assert session.stale_of(first) == ("A", solved_at)
    assert session.stale_of(second) == ("B", solved_at)
    assert session.stale_results == ("whole", solved_at)
    assert session.stale_study_results == {first: ("A", solved_at), second: ("B", solved_at)}
    assert session.steps_back_to(solved_at) == 1


def test_an_edit_that_drops_some_studies_keeps_the_others_current(session):
    first, second = studies(session)[:2]
    session.set_study_results(first, "A")
    session.set_study_results(second, "B")
    solved_at = session.revision
    heard = []
    session.subscribe(heard.append)
    roll(session, 1, drops=(first,))
    assert session.results_of(second) == "B" and session.results_of(first) is None
    assert session.stale_of(first) == ("A", solved_at) and session.stale_of(second) is None
    assert heard[0].dropped_studies == (first,) and heard[0].edited_studies == (first,)
    assert not heard[0].all_studies
    # the one that stayed is stale after the next edit, solved at the first revision
    roll(session, 2)
    assert session.stale_of(second) == ("B", solved_at)
    assert session.stale_of(first) == ("A", solved_at)
    assert session.steps_back_to(solved_at) == 2


def test_stale_results_are_kept_through_later_edits_until_a_run_replaces_them(session):
    first = studies(session)[0]
    session.set_study_results(first, "A")
    solved_at = session.revision
    roll(session, 1)
    roll(session, 2)
    roll(session, 3)
    assert session.stale_of(first) == ("A", solved_at)
    assert session.steps_back_to(solved_at) == 3
    assert session.accept_study_results(first, "B", session.revision)
    assert session.stale_of(first) is None and session.results_of(first) == "B"
    roll(session, 4)
    assert session.stale_of(first)[0] == "B"
    assert session.steps_back_to(session.stale_of(first)[1]) == 1
    # a study never has both
    session.set_study_results(first, "C")
    assert session.stale_of(first) is None


def test_a_refused_run_leaves_the_stale_results(session):
    first = studies(session)[0]
    session.set_study_results(first, "A")
    revision = session.revision
    roll(session, 1)
    assert not session.accept_study_results(first, "B", revision)  # the project changed
    assert session.stale_of(first)[0] == "A" and session.results_of(first) is None


def test_stale_whole_analysis_results_are_replaced_by_a_run(session):
    session.set_results("whole")
    solved_at = session.revision
    roll(session, 1)
    assert session.stale_results == ("whole", solved_at)
    assert session.accept_results("new", session.revision)
    assert session.stale_results is None and session.results == "new"


def test_stale_results_return_to_current_when_undone_back_to_their_state(session):
    first = studies(session)[0]
    session.set_study_results(first, "A")
    solved_at = session.revision
    roll(session, 1)
    roll(session, 2)
    session.undo(session.steps_back_to(solved_at))
    assert session.revision == solved_at and session.results_of(first) == "A"
    assert session.stale_of(first) is None
    session.redo(2)
    assert session.stale_of(first) == ("A", solved_at)


def test_steps_back_to_counts_the_states_in_the_past(session):
    first = session.revision
    roll(session, 1)
    second = session.revision
    roll(session, 2)
    assert session.steps_back_to(second) == 1 and session.steps_back_to(first) == 2
    assert session.steps_back_to(session.revision) is None  # not in the past
    assert session.steps_back_to(-5) is None
    session.undo()
    assert session.steps_back_to(first) == 1 and session.steps_back_to(second) is None


def test_a_deleted_studys_stale_results_are_let_go(session):
    first, second = studies(session)[:2]
    session.set_study_results(second, "B")
    session.edit("Delete study", lambda p: p.delete_study(second), drops=(second,))
    assert session.stale_of(second) is None
    session.undo()
    assert session.results_of(second) == "B"


def test_studies_only_edits_and_the_units_change_are_steps(session):
    first = studies(session)[0]
    session.edit("Add study", lambda p: p.add_study("static"), drops=(), model=False)
    new = studies(session)[-1]
    session.edit("Rename study", lambda p: p.rename_study(new, "Mine"), drops=(), model=False)
    session.edit("Delete study", lambda p: p.delete_study(new), drops=(), model=False)
    units = session.project.units
    session.edit("Change the units", lambda p: setattr(
        p, "units", replace(units, labels=("mm", *units.labels[1:]))))
    assert session.project.units != units
    assert session.undo_steps == 4
    session.undo(4)
    assert new not in session.project.studies and first in session.project.studies
    assert session.project.units == units
    session.redo(3)
    assert new not in session.project.studies
    session.undo()
    assert session.project.studies[new].name == "Mine"
    session.undo()
    assert session.project.studies[new].name != "Mine"


def test_load_open_and_mark_changed_clear_the_history(session, tmp_path):
    first = studies(session)[0]
    session.set_study_results(first, "A")
    roll(session, 1)
    roll(session, 2)
    session.undo()
    assert session.can_undo and session.can_redo and session.stale_of(first)
    session.load(templates.portal_frame())
    assert not session.can_undo and not session.can_redo
    assert session.stale_study_results == {} and session.stale_results is None
    roll(session, 1)
    path = tmp_path / "p.json"
    session.save_as(path)
    session.set_study_results(studies(session)[0], "A")
    roll(session, 2)
    session.undo()
    session.open(path)
    assert not session.can_undo and not session.can_redo and session.stale_study_results == {}
    roll(session, 3)
    session.set_study_results(studies(session)[0], "A")
    roll(session, 4)
    session.undo()
    assert session.mark_changed() is True  # the results undo brought back are dropped
    assert not session.can_undo and not session.can_redo
    assert session.stale_study_results == {} and session.stale_results is None
    assert session.results_of(studies(session)[0]) is None


def test_mark_changed_tells_as_it_did():
    session = ProjectSession(templates.cantilever())
    session.set_results("r")
    heard = []
    session.subscribe(heard.append)
    assert session.mark_changed() is True
    assert heard == [Event("edited", dropped_results=True)]
    assert heard[0].all_studies and heard[0].step == "edit"


def test_the_history_keeps_at_most_a_hundred_edits(session, monkeypatch):
    for i in range(130):
        roll(session, i)
    assert session.undo_steps == sessions.HISTORY == 100
    session.undo(100)
    assert session.project.members[1].roll == 29.0  # the first 30 edits were let go
    assert not session.can_undo
    session.redo(100)
    assert session.project.members[1].roll == 129.0


def test_a_large_model_keeps_fewer_edits():
    project = Project(title="Long")
    project.add_material("Steel", MaterialDef(E=210e9, nu=0.3, rho=7850.0))
    project.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    count = 2000
    project.nodes = {n: (float(n), 0.0, 0.0) for n in range(1, count + 1)}
    project.members = {m: MemberDef(m, m + 1, "Box", "Steel") for m in range(1, count)}
    assert sessions.history_limit(project) == 100
    for count, kept in ((5_000, 100), (10_000, 99), (20_000, 49), (500_000, 10)):
        big = Project(title="x", nodes=dict.fromkeys(range(count)),
                      members=dict.fromkeys(range(count)))
        assert sessions.history_limit(big) == kept
    session = ProjectSession(project)
    for _ in range(sessions.HISTORY + 5):
        session.edit("e", lambda p: None)
    assert session.undo_steps == 100


def test_the_future_is_bounded_too(session):
    for i in range(sessions.HISTORY):
        roll(session, i)
    session.undo(sessions.HISTORY)
    assert session.redo_steps == sessions.HISTORY
    session.redo(sessions.HISTORY)
    assert session.undo_steps == sessions.HISTORY


# ---- a run made after an undo is what redo comes back to --------------------------------------
def test_a_run_made_after_undo_is_the_stale_result_of_the_states_redo_brings_back(session):
    first = studies(session)[0]
    session.set_study_results(first, "R0")
    roll(session, 1)  # S1
    roll(session, 2)  # S2
    session.undo()  # at S1, with S2 to redo
    assert session.stale_of(first)[0] == "R0"
    session.set_study_results(first, "R1")  # a run at S1
    session.redo()
    assert session.results_of(first) is None and session.stale_of(first)[0] == "R1"
    session.undo()
    assert session.results_of(first) == "R1"


def test_a_run_after_undo_and_before_redo_of_an_edit_is_stale_there(session):
    first = studies(session)[0]
    roll(session, 1)
    session.undo()
    session.set_study_results(first, "R")
    session.redo()
    assert session.results_of(first) is None and session.stale_of(first)[0] == "R"


def test_a_run_reaches_only_the_future_states_without_results_of_their_own(session):
    first = studies(session)[0]
    roll(session, 1)  # S1
    roll(session, 2)  # S2
    roll(session, 3)  # S3
    session.undo(3)  # at S0
    session.redo(2)  # at S2
    session.set_study_results(first, "R2")  # S3 is the future
    session.undo(2)  # at S0, the future S1, S2, S3
    session.redo(2)  # at S2 again, which has R2
    assert session.results_of(first) == "R2"
    session.undo(2)
    session.set_study_results(first, "R0")  # S1 gets R0 as stale, S2 has R2 of its own: stop
    session.redo()
    assert session.stale_of(first)[0] == "R0"
    session.redo()
    assert session.results_of(first) == "R2" and session.stale_of(first) is None
    session.redo()
    assert session.stale_of(first)[0] == "R2"


def test_a_run_of_the_whole_analysis_after_undo_is_stale_in_the_future_too(session):
    roll(session, 1)
    session.undo()
    session.set_results("W")
    session.redo()
    assert session.results is None and session.stale_results[0] == "W"


def test_a_run_after_undo_does_not_give_a_study_to_states_that_lack_it(session):
    session.edit("Add study", lambda p: p.add_study("static"), drops=(), model=False)
    new = studies(session)[-1]
    session.undo()
    session.set_study_results(studies(session)[0], "R")
    session.redo()
    assert new in session.project.studies and session.stale_of(new) is None
    assert session.stale_of(studies(session)[0])[0] == "R"


# ---- undoing back to a study's results ---------------------------------------------------------
def test_steps_back_to_results_counts_to_where_that_study_had_them(session):
    first, second = studies(session)[:2]
    session.set_study_results(first, "A")
    session.edit("Rename study", lambda p: p.rename_study(second, "Mine"), drops=(), model=False)
    roll(session, 1)
    assert session.stale_of(first)[0] == "A"
    assert session.steps_back_to_results(first) == 1  # the rename is not part of the way back
    assert session.steps_back_to(session.stale_of(first)[1]) == 2  # the solved revision is
    session.undo(1)
    assert session.results_of(first) == "A"
    assert session.project.studies[second].name == "Mine"


def test_steps_back_to_results_is_the_nearest_state_that_has_those_very_results(session):
    first, second = studies(session)[:2]
    session.set_study_results(first, "A")
    session.edit("Rename study", lambda p: p.rename_study(second, "Mine"), drops=(), model=False)
    roll(session, 1)
    # the rename left the results current, so the state before the edit has them: one step
    assert session.steps_back_to_results(first) == 1
    assert session.steps_back_to_results(second) is None  # no stale results
    assert session.steps_back_to_results(-5) is None


def test_steps_back_to_results_is_none_when_the_history_let_them_go(session):
    first = studies(session)[0]
    session.set_study_results(first, "A")
    for i in range(3):
        roll(session, i)
    session.undo(3)
    session.redo(3)
    assert session.steps_back_to_results(first) == 3
    session.set_study_results(first, "B")
    assert session.steps_back_to_results(first) is None  # current results, none stale


# ---- the history's share of memory -------------------------------------------------------------
import numpy as np  # noqa: E402


class Fat:
    """Results that hold numpy arrays of a known size."""

    def __init__(self, kilobytes, shared=None):
        self.data = {"a": np.zeros(kilobytes * 128), "list": [np.zeros(0)]}  # 128 floats = 1 KB
        self.other = (shared,) if shared is not None else ()


def test_results_size_sums_the_arrays_reachable_once_each():
    from dataclasses import dataclass

    @dataclass
    class Box:
        a: object
        b: object

    array = np.zeros(1000)
    assert sessions.results_size(Box(array, [array, {"x": (array,)}])) == 8000
    assert sessions.results_size(Box(np.zeros(10), Box(np.zeros(5), "text"))) == 120
    assert sessions.results_size("string") == 0 and sessions.results_size(None) == 0


def test_results_size_measures_a_long_collection_by_a_sample_exactly_when_its_items_are_alike():
    many = [{"forces": np.zeros(100), "name": "e"} for _ in range(5000)]  # 800 bytes each
    assert sessions.results_size(many) == 5000 * 800
    shared = np.zeros(1000)
    assert sessions.results_size([shared] * 5000) == 8000  # one array, however many times


def test_results_size_takes_no_longer_for_a_bigger_model():
    import time

    def timed(n):
        items = [{"forces": np.zeros(12), "ends": (np.zeros(6), np.zeros(6))} for _ in range(n)]
        start = time.perf_counter()
        sessions.results_size({"elements": items, "more": list(items)})
        return time.perf_counter() - start

    timed(100)
    assert timed(200_000) < 0.5  # the whole walk takes seconds; the sample copies the lists only


@pytest.fixture
def small_budget(monkeypatch):
    monkeypatch.setattr(sessions, "RESULTS_BUDGET", 10_000)  # 10 KB


def test_the_history_holds_results_within_the_budget_and_drops_the_oldest(session, small_budget):
    first = studies(session)[0]
    runs = []
    for i in range(8):  # 8 runs of 4 KB, each after an edit
        roll(session, i)
        runs.append(Fat(4))
        session.set_study_results(first, runs[-1])
    kept = {id(s.solved[first][0]) for s in (*session._past, *session._future)
            if first in s.solved}
    assert len(kept) == 2  # 2 x 4 KB <= 10 KB; the current one is the third and isn't counted
    assert id(runs[-1]) not in kept and session.results_of(first) is runs[-1]
    assert id(runs[-2]) in kept and id(runs[-3]) in kept  # the nearest are kept
    for state in session._past:
        for pair in (*state.solved.values(), *state.stale.values()):
            assert id(pair[0]) in kept or pair[0] is runs[-1]


def test_undo_to_a_state_whose_results_went_shows_the_study_as_not_run(session, small_budget):
    first = studies(session)[0]
    for i in range(6):
        session.set_study_results(first, Fat(4))
        roll(session, i)
    session.set_study_results(first, Fat(4))
    session.undo(6)
    assert session.results_of(first) is None and session.stale_of(first) is None
    assert session.project.members[1].roll == 0.0
    session.redo(6)
    assert session.results_of(first) is not None


def test_the_current_results_are_never_dropped_however_big(session, small_budget):
    first = studies(session)[0]
    big = Fat(50)  # five times the budget
    session.set_study_results(first, big)
    roll(session, 1)
    assert session.stale_of(first)[0] is big
    roll(session, 2)
    assert session.stale_of(first)[0] is big
    session.set_results(Fat(50))
    assert session.stale_of(first)[0] is big


def test_results_shared_by_states_are_counted_once_and_dropped_from_all(session, small_budget):
    first = studies(session)[0]
    shared = Fat(6)
    session.set_study_results(first, shared)
    roll(session, 1)  # stale in the current state, solved in the past
    roll(session, 2)
    session.set_study_results(first, Fat(1))
    # `shared` is only in history now: 6 KB, within the 10 KB budget, held by two states
    held = [s for s in session._past if first in s.solved or first in s.stale]
    assert len(held) == 2
    second = studies(session)[1]
    session.set_study_results(second, Fat(6))
    roll(session, 3)
    session.set_study_results(second, Fat(1))  # now another 6 KB is history only: over budget
    gone = [s for s in session._past
            if any(p[0] is shared for p in (*s.solved.values(), *s.stale.values()))]
    assert gone == []


def test_the_future_is_dropped_after_the_past(session, small_budget):
    first = studies(session)[0]
    old, now, later = Fat(6), Fat(1), Fat(6)
    session.set_study_results(first, old)
    roll(session, 1)
    session.set_study_results(first, now)
    roll(session, 2)
    session.set_study_results(first, later)
    session.undo()  # `old` is in the past, `later` in the future: 12 KB, over the 10 KB budget
    assert session.results_of(first) is now
    assert session.undo_steps == 1 and session.redo_steps == 1
    assert first not in session._past[0].solved  # the oldest went
    assert session._future[0].solved[first][0] is later  # the nearer one stays
    session.undo()
    assert session.results_of(first) is None  # as `old` was let go


def test_undo_and_redo_keep_the_budget_too(session, small_budget):
    first = studies(session)[0]
    for i in range(5):
        session.set_study_results(first, Fat(4))
        roll(session, i)
    session.set_study_results(first, Fat(4))
    for _ in range(3):
        session.undo()
    session.redo(3)
    ids = {id(p[0]) for s in (*session._past, *session._future)
           for p in (*s.solved.values(), *s.stale.values())}
    current = {id(p[0]) for p in (*session._solved.values(), *session._stale.values())}
    assert len(ids - current) * 4_096 <= 10_000
