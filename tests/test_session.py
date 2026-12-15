"""The project session: the project being edited, its file, unsaved changes and results."""

import json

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


def test_revisions_are_never_reused():
    a, b = ProjectSession(templates.blank()), ProjectSession(templates.blank())
    seen = {a.revision, b.revision}
    for _ in range(3):
        a.mark_changed()
        b.load(templates.blank())
        seen |= {a.revision, b.revision}
    assert len(seen) == 8


def test_save_as_names_the_project_after_its_file(tmp_path):
    session = ProjectSession(templates.cantilever())
    session.mark_changed()
    with pytest.raises(ValueError, match="no file yet"):
        session.save()
    session.save_as(tmp_path / "beam.json")
    assert session.path == tmp_path / "beam.json" and session.project.title == "beam"
    assert not session.dirty
    assert native_json.to_dict(native_json.load(session.path)) == native_json.to_dict(
        session.project)


def test_setting_the_path_changes_only_where_save_writes(tmp_path):
    session = ProjectSession(templates.cantilever())
    session.mark_changed()
    title = session.project.title
    session.path = tmp_path / "copy.json"
    assert session.dirty and session.project.title == title
    session.save()
    assert not session.dirty and (tmp_path / "copy.json").exists()


def test_a_failed_save_leaves_the_project_unsaved(tmp_path):
    session = ProjectSession(templates.cantilever(), tmp_path)  # a folder isn't a file
    session.mark_changed()
    with pytest.raises(OSError):
        session.save()
    assert session.dirty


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


def test_mark_saved_treats_the_project_as_saved():
    session = ProjectSession(templates.cantilever())
    session.mark_changed()
    session.mark_saved()
    assert not session.dirty
