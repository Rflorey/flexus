"""The project session: the project being edited, its file, unsaved changes and results."""

import json
from pathlib import Path

import pytest

from flexus.app import templates
from flexus.app.session import ProjectSession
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
    real_save = ProjectSession.save

    def save_then_stop(self):
        real_save(self)
        raise KeyboardInterrupt

    monkeypatch.setattr(ProjectSession, "save", save_then_stop)
    with pytest.raises(KeyboardInterrupt):
        session.save_as(tmp_path / "new.json")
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
