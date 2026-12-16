"""The project session: the project being edited, its file, unsaved changes and results."""

import json
from pathlib import Path

import pytest

from flexus.app import templates
from flexus.app.session import Event, ProjectSession
from flexus.core.model.project import ProjectError
from flexus.io import native_json


def state(session):
    return (session.project, session.path, session.revision, session.dirty, session.results)


def test_a_new_session_has_nothing_unsaved_and_no_results():
    project = templates.cantilever()
    session = ProjectSession(project)
    assert session.project is project and session.path is None
    assert not session.dirty and session.results is None


def test_an_edit_leaves_the_project_unsaved_and_drops_its_results():
    session = ProjectSession(templates.cantilever())
    before = session.revision
    assert session.mark_changed() is False  # there were no results to drop
    assert session.dirty and session.revision != before
    session.set_results("results")
    assert session.results == "results"
    assert session.mark_changed() is True and session.results is None


def test_no_two_states_share_a_revision():
    a, b = ProjectSession(templates.blank()), ProjectSession(templates.blank())
    seen = {a.revision, b.revision}
    for _ in range(3):
        a.mark_changed()
        b.load(templates.blank())
        seen |= {a.revision, b.revision}
    assert len(seen) == 8


def test_paths_given_as_text_become_paths(tmp_path):
    path = tmp_path / "beam.json"
    native_json.save(templates.cantilever(), path)
    assert ProjectSession(templates.blank(), str(path)).path == path
    assert ProjectSession(templates.blank(), "").path is None
    session = ProjectSession(templates.blank())
    session.open(str(path))
    assert session.path == path
    session.save_as(str(tmp_path / "copy.json"))
    assert session.path == tmp_path / "copy.json"


def test_results_change_neither_the_revision_nor_unsaved_changes():
    session = ProjectSession(templates.cantilever())
    for _ in range(2):  # saved, then edited
        before = (session.revision, session.dirty)
        session.set_results("results")
        assert (session.revision, session.dirty) == before
        session.mark_changed()


def test_save_as_names_the_project_after_its_file(tmp_path):
    session = ProjectSession(templates.cantilever())
    session.mark_changed()
    with pytest.raises(ValueError, match="no file yet"):
        session.save()
    session.set_results("results")
    revision = session.revision
    session.save_as(tmp_path / "beam.json")
    assert session.path == tmp_path / "beam.json" and session.project.title == "beam"
    assert not session.dirty
    assert session.revision == revision and session.results == "results"  # still current
    assert native_json.to_dict(native_json.load(session.path)) == native_json.to_dict(
        session.project)


def test_save_as_without_a_file_changes_nothing(tmp_path):
    session = ProjectSession(templates.cantilever(), tmp_path / "beam.json")
    before = state(session)
    for path in ("", None, Path(), ".", Path(tmp_path.anchor)):
        with pytest.raises(ValueError, match="needs a file"):
            session.save_as(path)
    assert state(session) == before


def test_a_failed_save_as_changes_nothing(tmp_path):
    for path in (None, tmp_path / "beam.json"):  # a new project, and one with a file
        session = ProjectSession(templates.cantilever(), path)
        session.mark_changed()
        before, title = state(session), session.project.title
        with pytest.raises(OSError):
            session.save_as(tmp_path / "missing" / "other.json")
        assert state(session) == before and session.project.title == title


def test_a_failed_save_leaves_the_project_unsaved(tmp_path):
    session = ProjectSession(templates.cantilever(), tmp_path)  # a folder isn't a file
    session.mark_changed()
    with pytest.raises(OSError):
        session.save()
    assert session.dirty


def test_an_interrupted_save_as_leaves_the_project_unsaved(tmp_path, monkeypatch):
    # Stopped just after the new file was written: the project still belongs to its old file,
    # which doesn't hold the edits.
    session = ProjectSession(templates.cantilever(), tmp_path / "old.json")
    session.mark_changed()
    real_write = ProjectSession._write

    def write_then_stop(self):
        real_write(self)
        raise KeyboardInterrupt

    monkeypatch.setattr(ProjectSession, "_write", write_then_stop)
    with pytest.raises(KeyboardInterrupt):
        session.save_as(tmp_path / "new.json")
    assert (tmp_path / "new.json").exists()
    assert session.path == tmp_path / "old.json" and session.dirty


def test_open_starts_on_the_file_and_changes_nothing_if_it_cant(tmp_path):
    path = tmp_path / "frame.json"
    native_json.save(templates.portal_frame(), path)
    session = ProjectSession(templates.blank())
    session.mark_changed()
    session.set_results("results")
    before = state(session)

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"format": "something-else"}), encoding="utf-8")
    with pytest.raises(ProjectError):
        session.open(bad)
    with pytest.raises(OSError):
        session.open(tmp_path / "missing.json")
    assert state(session) == before

    session.open(path)
    assert session.path == path and not session.dirty and session.results is None
    assert session.revision != before[2]
    assert native_json.to_dict(session.project) == native_json.to_dict(native_json.load(path))


# ---- events, for front ends ------------------------------------------------------------

def listen(session):
    """What a listener hears from ``session``: each event, with the session's state as the
    listener sees it then."""
    heard = []
    session.subscribe(lambda event: heard.append(
        (event, session.path, session.project.title, session.dirty, session.results)))
    return heard


def test_each_change_is_heard_once_it_is_complete(tmp_path):
    session = ProjectSession(templates.cantilever())
    heard = listen(session)
    session.mark_changed()
    session.set_results("results")
    session.mark_changed()  # drops the results
    path = tmp_path / "beam.json"
    session.save_as(path)
    session.save()
    revision = session.revision
    session.mark_changed()
    assert session.accept_results("old", revision) is False  # heard of by no one
    assert session.accept_results("new", session.revision) is True
    session.open(path)
    session.load(templates.blank())
    assert heard == [
        (Event("edited"), None, "Cantilever beam", True, None),
        (Event("results"), None, "Cantilever beam", True, "results"),
        (Event("edited", dropped_results=True), None, "Cantilever beam", True, None),
        (Event("saved"), path, "beam", False, None),  # renamed after its new file
        (Event("saved"), path, "beam", False, None),
        (Event("edited"), path, "beam", True, None),
        (Event("results"), path, "beam", True, "new"),
        (Event("loaded"), path, "beam", False, None),
        (Event("loaded"), None, "Untitled", False, None)]


def test_nothing_is_heard_of_a_change_that_fails(tmp_path):
    session = ProjectSession(templates.cantilever())
    heard = listen(session)
    bad = tmp_path / "bad.json"
    bad.write_text("not a project", encoding="utf-8")
    for path, error in ((bad, ProjectError), (tmp_path / "missing.json", OSError)):
        with pytest.raises(error):
            session.open(path)
    with pytest.raises(ValueError, match="no file yet"):
        session.save()
    with pytest.raises(OSError):
        session.save_as(tmp_path / "missing" / "beam.json")
    with pytest.raises(ValueError, match="needs a file"):
        session.save_as("")
    assert heard == []


def test_a_listener_hears_nothing_once_it_stops():
    session = ProjectSession(templates.cantilever())
    once, always = [], []

    def hear_once(event):
        once.append(event)
        stop_once()  # while the event is being delivered: the next listener still hears it

    stop_once = session.subscribe(hear_once)
    stop_always = session.subscribe(always.append)
    session.mark_changed()
    session.mark_changed()
    stop_always()
    stop_always()  # stopping twice does no harm
    session.mark_changed()
    assert once == [Event("edited")] and always == [Event("edited")] * 2


def test_a_listener_that_fails_leaves_the_change_made(tmp_path):
    """The exception reaches the code that made the change, but the change stands, so a
    front end never shows a file name, say, that the session then takes back."""
    session = ProjectSession(templates.cantilever())
    session.mark_changed()
    heard = listen(session)

    def fail(event):
        raise RuntimeError(f"a listener's bug, on {event.kind}")

    session.subscribe(fail)
    with pytest.raises(RuntimeError, match="on saved"):
        session.save_as(tmp_path / "beam.json")
    assert session.path == tmp_path / "beam.json" and session.project.title == "beam"
    assert not session.dirty and len(heard) == 1  # the listener before it heard
