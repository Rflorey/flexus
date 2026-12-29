"""The new desktop app's files: New, the examples, Open, Save and Save as, the question
about unsaved changes that they and closing the window ask first, and the window's title.
Then the Dialogs that ask the questions, and the bridge that tells the window what
happened to its session.

The window's tests give it FakeDialogs (conftest.py), which answer as each test says. They
edit a project as the person would, with the study's settings, the one part of a project
the window can edit so far.
"""

from pathlib import Path

import pytest
import shiboken6
from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox, QWidget

import flexus
from flexus.app import templates
from flexus.app.browser import part_counts
from flexus.app.session import Event, ProjectSession
from flexus.core.model.project import ProjectError
from flexus.gui.qt.bridge import OUTDATED, SessionBridge
from flexus.gui.qt.dialogs import PROJECT_FILES, Dialogs
from flexus.gui.qt.window import EXAMPLE, NEW, START, MainWindow, file_stem
from flexus.io import native_json

from .allresults import all_results
from .edits import edit

DOCUMENTS = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)


def counts(window):
    """How many members and nodes the Browser says the project has."""
    members, nodes = (int(part.split()[0])
                      for part in window.browser_panel.counts()["Geometry"].split(" · "))
    return {"members": members, "nodes": nodes}


def test_a_new_window_has_a_new_project_with_nothing_unsaved(window):
    assert window.session.project.title == "Untitled" and window.session.path is None
    assert window.windowTitle() == "Untitled[*] — Flexus" and not window.isWindowModified()
    assert window.message.text() == START
    assert window.browser_panel.counts() == part_counts(window.session.project)
    assert not window.export_action.isEnabled()  # no results to export yet


def test_examples_save_and_open(window, dialogs, tmp_path):
    """The Tk window's test of the name, but for its look at the Nodes table, which the new
    window doesn't have yet."""
    window.new_example("3D frame")
    window.run_all()
    assert all_results(window).buckling is not None
    path = tmp_path / "frame.json"
    dialogs.answers.append(("save_path", str(path)))
    assert window.save() and not window.session.dirty  # a new project: Save asks where
    assert window.windowTitle() == "frame.json[*] — Flexus"
    assert window.session.project.title == "frame" and not window.isWindowModified()
    assert window.message.text() == f"Saved {path}"
    saved = native_json.to_dict(window.session.project)
    window.new_example("Cantilever beam")
    assert window.open(path)
    assert native_json.to_dict(window.session.project) == saved
    assert window.windowTitle() == "frame.json[*] — Flexus" and all_results(window) is None
    assert window.message.text() == f"Opened {path}"
    assert counts(window)["members"] == len(native_json.load(path).members) > 0


def test_a_failed_save_as_leaves_the_window_as_it_was(window, dialogs, tmp_path):
    window.new_example("Cantilever beam")
    edit(window)
    title, status = window.windowTitle(), window.message.text()
    target = tmp_path / "missing" / "beam.json"  # a folder that isn't there
    dialogs.answers.append(("save_path", str(target)))
    assert window.save_as() is False
    kind, heading, text = dialogs.asked[-1]
    assert (kind, heading) == ("error", "Couldn't save") and "couldn't be saved" in text
    session = window.session
    assert session.path is None and session.project.title == "Cantilever beam" and session.dirty
    assert window.windowTitle() == title and window.isWindowModified()
    assert window.message.text() == status


def test_each_example_starts_from_its_item_under_examples(window):
    assert [item.text() for item in window.examples.actions()] == list(templates.EXAMPLES)
    for item in window.examples.actions():
        assert item.toolTip() == templates.ABOUT[item.text()]
        item.trigger()
        example = templates.EXAMPLES[item.text()]()
        assert native_json.to_dict(window.session.project) == native_json.to_dict(example)
        assert window.session.path is None and not window.session.dirty
        assert window.windowTitle() == f"{example.title}[*] — Flexus"
        assert window.message.text() == EXAMPLE.format(item.text())
        assert counts(window)["nodes"] == len(example.nodes)


def test_new_starts_a_blank_project(window):
    window.new_example("Portal frame (2D)")
    window.new_action.trigger()
    assert native_json.to_dict(window.session.project) == native_json.to_dict(
        templates.blank())
    assert window.windowTitle() == "Untitled[*] — Flexus" and window.message.text() == NEW
    assert counts(window)["nodes"] == 0


def test_the_title_marks_unsaved_changes(window):
    window.new_example("Cantilever beam")
    assert not window.isWindowModified()
    edit(window)
    assert window.isWindowModified() and window.windowTitle() == "Cantilever beam[*] — Flexus"
    bay = templates.cantilever()
    bay.title = "Bay [*] 2"  # Qt would take its [*] for the mark
    window.session.load(bay)
    assert window.windowTitle() == "Bay [*][*] 2[*] — Flexus" and not window.isWindowModified()


# ---- unsaved changes ---------------------------------------------------------------------
#: Each way to replace the window's project, or to close it, the question is asked before,
#: given the window and another project's file.
WAYS = {"new": lambda window, other: window.new_action.trigger(),
        "example": lambda window, other: window.examples.actions()[2].trigger(),
        "open": lambda window, other: window.open_action.trigger(),
        "open a file": lambda window, other: window.open(other),  # named, not picked
        "close": lambda window, other: window.close()}


@pytest.fixture
def unsaved(window, tmp_path):
    """The window's project, opened from a file of its own, with an edit not saved, and
    another project's file to open instead."""
    path, other = tmp_path / "beam.json", tmp_path / "other.json"
    native_json.save(templates.cantilever(), path)
    native_json.save(templates.space_frame(), other)
    window.open(path)
    edit(window)
    return path, other


def went_ahead(window, way, other):
    """Whether ``way`` replaced the window's project, or closed the window."""
    return {"new": window.session.project.title == "Untitled",
            "example": window.session.project.title == templates.portal_frame().title,
            "open": window.session.path == other,
            "open a file": window.session.path == other,
            "close": not window.isVisible()}[way]


@pytest.mark.parametrize("way", WAYS)
def test_cancel_keeps_the_project_with_its_changes(window, dialogs, unsaved, way):
    path, other = unsaved
    project = window.session.project
    dialogs.answers.append(("ask_save", "cancel"))
    WAYS[way](window, other)
    assert dialogs.asked == [("ask_save",)]  # and not which file to open
    assert window.session.project is project and window.session.dirty and window.isVisible()
    assert native_json.load(path).studies[1].elements_per_member == (
        project.studies[1].elements_per_member - 1)  # not saved


@pytest.mark.parametrize("way", WAYS)
def test_discard_goes_ahead_without_saving(window, dialogs, unsaved, way):
    path, other = unsaved
    modes = window.session.project.studies[1].elements_per_member
    dialogs.answers.append(("ask_save", "discard"))
    if way == "open":
        dialogs.answers.append(("open_path", str(other)))
    WAYS[way](window, other)
    assert went_ahead(window, way, other)
    assert native_json.load(path).studies[1].elements_per_member == modes - 1


@pytest.mark.parametrize("way", WAYS)
def test_save_saves_then_goes_ahead(window, dialogs, unsaved, way):
    path, other = unsaved
    modes = window.session.project.studies[1].elements_per_member
    dialogs.answers.append(("ask_save", "save"))
    if way == "open":
        dialogs.answers.append(("open_path", str(other)))
    WAYS[way](window, other)
    assert went_ahead(window, way, other)
    assert native_json.load(path).studies[1].elements_per_member == modes


@pytest.mark.parametrize("where", [None, "missing"])
def test_nothing_goes_ahead_unless_the_changes_are_saved(window, dialogs, tmp_path, where):
    """Saving a new project asks where, and the person may cancel that, or the file may not
    save: then the project stays, with its changes, as after Cancel."""
    window.new_example("Cantilever beam")
    edit(window)
    project = window.session.project
    target = None if where is None else str(tmp_path / where / "beam.json")
    dialogs.answers += [("ask_save", "save"), ("save_path", target)]
    assert window.close() is False
    assert window.isVisible() and window.session.project is project and window.session.dirty
    assert [asked[0] for asked in dialogs.asked] == (
        ["ask_save", "save_path"] + ([] if where is None else ["error"]))


def test_an_error_while_asking_leaves_the_window_open(window, dialogs, monkeypatch):
    """A bug shouldn't lose the person's work: the window closes only once they agree.
    (PySide6 hands the error from closeEvent on to the code that called close.)"""
    edit(window)

    def broken():
        raise RuntimeError("a box that won't open")

    with monkeypatch.context() as patched, pytest.raises(RuntimeError, match="won't open"):
        patched.setattr(dialogs, "ask_save", broken)
        window.close()
    assert window.isVisible()


def test_nothing_is_asked_when_nothing_is_unsaved(window, dialogs, tmp_path):
    window.new_example("Cantilever beam")
    edit(window)
    path = tmp_path / "beam.json"
    dialogs.answers.append(("save_path", str(path)))
    window.save()
    window.new_action.trigger()
    window.examples.actions()[0].trigger()
    assert window.open(path) and window.close()
    assert [asked[0] for asked in dialogs.asked] == ["save_path"]


def test_save_writes_a_project_to_its_own_file_without_asking(window, dialogs, unsaved):
    path, _ = unsaved
    window.save_action.trigger()
    assert dialogs.asked == [] and not window.session.dirty and not window.isWindowModified()
    assert native_json.load(path).studies[1].elements_per_member == (
        window.session.project.studies[1].elements_per_member)
    assert window.message.text() == f"Saved {path}"


# ---- opening -----------------------------------------------------------------------------
@pytest.mark.parametrize("content, message", [
    (None, "No such file"), ("not JSON", "This file isn't a Flexus project."),
    ('{"format": "a list of shopping"}', "This file isn't a Flexus project.")])
def test_a_file_that_cant_be_opened_says_why_and_changes_nothing(window, dialogs, tmp_path,
                                                                  content, message):
    window.new_example("Portal frame (2D)")
    before = window.session.project, window.windowTitle(), window.message.text()
    path = tmp_path / "bad.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    dialogs.answers.append(("open_path", str(path)))
    window.open_action.trigger()
    [(kind, title, text)] = [asked for asked in dialogs.asked if asked[0] == "error"]
    assert (kind, title) == ("error", "Couldn't open the project") and message in text
    assert (window.session.project, window.windowTitle(), window.message.text()) == before


def test_cancelling_the_file_dialog_opens_nothing(window, dialogs):
    window.new_example("Portal frame (2D)")
    project = window.session.project
    dialogs.answers.append(("open_path", None))
    window.open_action.trigger()
    assert window.session.project is project and window.message.text() == EXAMPLE.format(
        "Portal frame (2D)")


# ---- where files go ----------------------------------------------------------------------
def test_save_as_suggests_a_file_named_after_the_project():
    assert file_stem("Portal frame (2D)") == "Portal frame (2D)"
    assert file_stem('Bay 2: "west" / north?') == "Bay 2- -west- - north-"
    assert file_stem("  ") == file_stem("") == "frame"


def test_the_file_dialogs_start_in_the_folder_last_used(window, dialogs, settings, tmp_path,
                                                        qtbot):
    folder = tmp_path / "projects"
    folder.mkdir()
    window.new_example("Cantilever beam")
    dialogs.answers.append(("save_path", str(folder / "beam.json")))
    window.save_as()
    window.new()
    dialogs.answers += [("open_path", None), ("save_path", None)]
    window.open()
    window.save_as()
    later = MainWindow(dialogs=dialogs, settings=settings)  # the next start
    qtbot.addWidget(later)
    dialogs.answers.append(("save_path", None))
    later.save_as()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    native_json.save(templates.column(), elsewhere / "column.json")
    later.open(elsewhere / "column.json")  # opening a file counts too
    later.new()
    dialogs.answers.append(("save_path", None))
    later.save_as()
    assert dialogs.asked == [
        ("save_path", "Save project as", str(Path(DOCUMENTS) / "Cantilever beam.json")),
        ("open_path", "Open project", str(folder)),
        ("save_path", "Save project as", str(folder / "Untitled.json")),
        ("save_path", "Save project as", str(folder / "Untitled.json")),
        ("save_path", "Save project as", str(elsewhere / "Untitled.json"))]


def test_a_projects_dialogs_start_in_its_own_folder(window, dialogs, settings, tmp_path):
    """Not in the folder last used, which another window of the app may have changed since
    the project was opened."""
    path = tmp_path / "projects" / "beam.json"
    path.parent.mkdir()
    native_json.save(templates.cantilever(), path)
    window.open(path)
    settings.setValue("files/folder", str(tmp_path))  # as the other window opens a file there
    dialogs.answers += [("save_path", None), ("open_path", None)]
    window.save_as()
    window.open()
    assert dialogs.asked == [
        ("save_path", "Save project as", str(path.parent / "Cantilever beam.json")),
        ("open_path", "Open project", str(path.parent))]


def test_a_file_opened_by_a_relative_path_is_kept_by_its_whole_path(window, settings, tmp_path,
                                                                    monkeypatch):
    """As in python -m flexus.gui.qt beam.json: the folder kept for the next start must be
    the project's, whatever folder that starts in."""
    folder = tmp_path / "projects"
    folder.mkdir()
    native_json.save(templates.cantilever(), folder / "beam.json")
    monkeypatch.chdir(folder)
    assert window.open(Path("beam.json"))
    assert window.session.path == folder / "beam.json"
    assert window.message.text() == f"Opened {folder / 'beam.json'}"
    assert settings.value("files/folder") == str(folder)


def test_a_folder_that_has_gone_is_not_suggested(window, dialogs, settings, tmp_path):
    settings.setValue("files/folder", str(tmp_path / "gone"))
    dialogs.answers.append(("open_path", None))
    window.open()
    assert dialogs.asked == [("open_path", "Open project", DOCUMENTS)]


# ---- the dialogs -------------------------------------------------------------------------
def test_the_window_asks_nothing_that_its_stand_in_cannot_answer(dialogs):
    def public(cls):
        return {name for name in vars(cls) if not name.startswith("_")}

    assert public(type(dialogs)) == public(Dialogs)


@pytest.mark.parametrize("button, answer", [(QMessageBox.StandardButton.Save, "save"),
                                            (QMessageBox.StandardButton.Discard, "discard"),
                                            (QMessageBox.StandardButton.Cancel, "cancel")])
def test_unsaved_changes_can_be_saved_discarded_or_kept(qapp, monkeypatch, button, answer):
    asked = []

    def question(parent, title, text, buttons, default):
        asked.append((title, text, buttons, default))
        return button

    monkeypatch.setattr(QMessageBox, "question", question)
    assert Dialogs(None).ask_save() == answer
    buttons = QMessageBox.StandardButton
    assert asked == [("Unsaved changes", "Save the changes to this project first?",
                      buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save)]


@pytest.mark.parametrize("button, answer", [(QMessageBox.StandardButton.Yes, True),
                                            (QMessageBox.StandardButton.No, False)])
def test_a_question_is_answered_yes_or_no(qapp, monkeypatch, button, answer):
    asked = []

    def question(parent, title, text, buttons, default):
        asked.append((title, text, buttons, default))
        return button

    monkeypatch.setattr(QMessageBox, "question", question)
    assert Dialogs(None).confirm("Analysis running", "Stop it and close Flexus?") is answer
    buttons = QMessageBox.StandardButton
    assert asked == [("Analysis running", "Stop it and close Flexus?", buttons.Yes | buttons.No,
                      buttons.Yes)]


def test_information_comes_in_qts_own_box(qapp, modal_boxes):
    modal_boxes.answers.append(QMessageBox.StandardButton.Ok)
    Dialogs(None).info("Export results", "Run the analysis first, then export its results.")
    assert modal_boxes.shown == [("information", "Export results",
                                  "Run the analysis first, then export its results.")]


def test_an_error_box_has_its_details_under_show_details(qtbot, modal_boxes):
    window = QWidget()
    qtbot.addWidget(window)
    modal_boxes.answers.append(QMessageBox.StandardButton.Ok)
    Dialogs(window).error("Couldn't save", "The project couldn't be saved.", "Traceback ...")
    assert modal_boxes.shown == [("QMessageBox", "Couldn't save",
                                  "The project couldn't be saved.")]
    [box] = modal_boxes.dialogs
    assert box.icon() == QMessageBox.Icon.Critical and box.detailedText() == "Traceback ..."
    # Once answered, the box goes, rather than stay with the window, hidden.
    qtbot.waitUntil(lambda: not window.findChildren(QMessageBox), timeout=1000)


def test_about_and_the_open_dialog_use_qts_own(qapp, modal_boxes, tmp_path):
    modal_boxes.answers += [None, (str(tmp_path / "frame.json"), PROJECT_FILES), ("", "")]
    dialogs = Dialogs(None)
    text = f"Flexus {flexus.__version__}"
    dialogs.about("About Flexus", text)
    assert dialogs.open_path("Open project", str(tmp_path)) == str(tmp_path / "frame.json")
    assert dialogs.open_path("Open project") is None  # cancelled
    assert modal_boxes.shown == [("about", "About Flexus", text),
                                 ("getOpenFileName", "Open project", str(tmp_path)),
                                 ("getOpenFileName", "Open project", "")]


def test_the_save_dialog_suggests_a_file_and_adds_json(monkeypatch, tmp_path):
    """With a stand-in for QFileDialog, which records what it is asked: a real one, as it is
    deleted, writes the folders it was given into the file dialog settings that every Qt app
    shares, in the registry on Windows. Each dialog is deleted once answered."""
    made = []

    class SaveDialog:
        AcceptMode = QFileDialog.AcceptMode  # Qt's own, so that a wrong name fails here too
        answers = [QDialog.DialogCode.Accepted, QDialog.DialogCode.Rejected]

        def __init__(self, parent, caption, directory, filter):
            self.asked = [("made", parent, caption, directory, filter)]
            made.append(self)

        def setAcceptMode(self, mode):
            self.asked.append(("setAcceptMode", mode))

        def setDefaultSuffix(self, suffix):
            self.asked.append(("setDefaultSuffix", suffix))

        def exec(self):
            self.asked.append(("exec",))
            return self.answers.pop(0)

        def selectedFiles(self):
            self.asked.append(("selectedFiles",))
            return [self.asked[0][3]]  # the file suggested, as the person took it

        def deleteLater(self):
            self.asked.append(("deleteLater",))

    for name in ("setAcceptMode", "setDefaultSuffix", "exec", "selectedFiles", "deleteLater"):
        assert hasattr(QFileDialog, name)  # nothing that Qt's own dialog can't answer
    monkeypatch.setattr("flexus.gui.qt.dialogs.QFileDialog", SaveDialog)
    window, suggested = object(), tmp_path / "frame.json"
    dialogs = Dialogs(window)
    assert Path(dialogs.save_path("Save project as", suggested)) == suggested
    assert dialogs.save_path("Save project as", suggested) is None  # cancelled
    asked = [("made", window, "Save project as", str(suggested), PROJECT_FILES),
             ("setAcceptMode", QFileDialog.AcceptMode.AcceptSave), ("setDefaultSuffix", "json"),
             ("exec",)]
    assert [dialog.asked for dialog in made] == [asked + [("selectedFiles",), ("deleteLater",)],
                                                asked + [("deleteLater",)]]


# ---- the bridge --------------------------------------------------------------------------
def test_the_bridge_relays_each_event_as_a_signal(qapp, tmp_path):
    session = ProjectSession(templates.cantilever())
    bridge = SessionBridge(session)
    heard = []
    for name in ("loaded", "edited", "saved", "resultsChanged"):
        getattr(bridge, name).connect(lambda *args, name=name: heard.append((name, *args)))
    session.mark_changed()
    session.set_results("results")
    session.mark_changed()
    session.save_as(tmp_path / "beam.json")
    session.load(templates.blank())
    assert heard == [("edited", Event("edited")), ("resultsChanged",),
                     ("edited", Event("edited", dropped_results=True)), ("resultsChanged",),
                     ("saved",), ("loaded",), ("resultsChanged",)]
    bridge.close()
    session.mark_changed()
    assert len(heard) == 7


def test_an_edit_through_the_bridge_says_what_it_did_and_whether_it_cleared_results(qapp):
    session = ProjectSession(templates.cantilever())
    bridge = SessionBridge(session)
    said = []
    bridge.message.connect(said.append)
    assert bridge.edit("Add node 9", lambda p: p.add_node(9, (0.0, 0.0, 9.0)), "Added node 9.") == 9
    session.set_results("results")
    bridge.edit("Change the analysis settings", lambda p: setattr(p.settings, "modes", 3),
                "Analysis settings changed.")
    with pytest.raises(ProjectError, match="already exists"):  # nothing changes, or is said
        bridge.edit("Add node 9", lambda p: p.add_node(9, (0.0, 0.0, 8.0)), "Added node 9.")
    assert said == ["Added node 9.", f"Analysis settings changed. {OUTDATED}"]
    assert session.project.settings.modes == 3 and list(session.project.nodes)[-1] == 9


def test_a_bridge_that_is_deleted_stops_listening(qapp):
    """As when its window is deleted, while the session lives on."""
    session = ProjectSession(templates.cantilever())
    bridge = SessionBridge(session)
    shiboken6.delete(bridge)
    session.mark_changed()  # would raise, emitting from a deleted QObject


def test_the_window_follows_changes_made_elsewhere(window, tmp_path):
    """Whatever changes the session, the window shows it, as later parts of it will."""
    session = window.session
    session.load(templates.portal_frame())
    assert window.windowTitle() == "Portal frame[*] — Flexus"
    assert counts(window)["members"] == len(session.project.members)
    session.mark_changed()
    assert window.isWindowModified()
    session.save_as(tmp_path / "portal.json")
    assert window.windowTitle() == "portal.json[*] — Flexus" and not window.isWindowModified()
