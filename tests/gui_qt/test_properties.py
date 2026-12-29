"""The Properties panel's behaviour (flexus.gui.qt.properties), read-only: what it shows for
each thing that can be selected and for each state of a study, what its results follow, how
its sections fold and keep that, how it scrolls, how its text is selected and copied, and
what a screen reader hears. Clicks and keys go to the real widgets; what the mockups' geometry
and colours are is test_properties_look.py's."""

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QAccessible, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from flexus.app import templates
from flexus.app import views as rules
from flexus.app.jobs import JobEvent
from flexus.core.model.project import ProjectError
from flexus.gui.qt.properties import NAME_MIN, FieldBox, Text
from flexus.gui.qt.window import PROPERTIES_WIDTH

from .allresults import all_results
from .edits import edit, edit_model
from .pictures import on_screen, rgb
from .runners import ManualRunner
from .test_browser import click, index_of, tree_of


@pytest.fixture
def portal(window):
    window.new_example("Portal frame (2D)")
    return window


@pytest.fixture
def solved(portal):
    portal.run_all()  # the tests' runner solves at once
    return portal


@pytest.fixture
def manual(window):
    window.jobs.runner = ManualRunner()
    window.new_example("Portal frame (2D)")
    return window


def end_run(window, kind="done", **event):
    handle, fn, args = window.jobs.runner.jobs[-1]
    if kind == "done" and "result" not in event:
        event["result"] = fn(*args)
    handle.ended.append(JobEvent(kind, **event))
    window.jobs.poll()


def cells_of(row):
    """The text of each cell of a row, in the whole (a cell too narrow for its text shows an
    ellipsis, with the whole in its tip)."""
    return [c.full if isinstance(c, Text) else c.accessibleName() for c in row.cells]


def texts(panel, key=None):
    """The text of each cell the panel draws, in order: all, or those of the section ``key``."""
    views = panel.body.sections if key is None else [panel.section(key)]
    return [cells_of(row) for view in views for row in view.rows]


def row_of(panel, key, label):
    """The cells' texts of the row labelled ``label`` in the section ``key``: a name that
    wraps is in two."""
    view = panel.section(key)
    for row in view.rows:
        if row.line.label == label:
            return cells_of(row)
    raise AssertionError((key, label, [r.line.label for r in view.rows]))


def open_groups(window):
    tree = tree_of(window)
    for key in (("part", "Geometry"), ("group", "Nodes"), ("group", "Members"),
                ("part", "Supports"), ("part", "Connections"), ("part", "Loads"),
                ("part", "Sections"), ("part", "Materials")):
        index = index_of(window, key)
        if not tree.isExpanded(index):
            tree.expand(index)


# ---- each thing that can be selected -----------------------------------------------------------

def test_a_member_picked_shows_its_section_material_length_releases_and_results(solved, qtbot):
    open_groups(solved)
    click(qtbot, solved, ("member", 2))
    panel = solved.properties_panel
    assert (panel.title.text(), panel.tile.icon) == ("Member 2", "member")
    assert not panel.empty.isVisible()
    assert [view.key for view in panel.body.sections] == [
        "definition", "section", "results", "settings"]
    assert row_of(panel, "definition", "Section") == ["Section", "IPE 300"]
    assert row_of(panel, "definition", "Material") == ["Material", "Steel"]
    assert row_of(panel, "definition", "Length") == ["Length", "6 m"]
    assert row_of(panel, "definition", "Releases") == ["Releases", "none"]
    boxes = [c for row in panel.section("definition").rows for c in row.cells
             if isinstance(c, FieldBox)]
    assert [b.text() for b in boxes] == ["IPE 300", "Steel", "none"]  # read-only boxes
    assert not hasattr(boxes[0], "setCurrentIndex")
    results = [row.line.label for row in panel.section("results").rows]
    assert "My end i" in results and results[-1] == "Peak stress"
    assert panel.section("results").heading.accessibleName() == "Results Static"


def test_a_node_a_support_a_release_and_a_load_picked_in_the_browser(solved, qtbot):
    """A support's, a release's and a load's rows in the Browser stand for a node or a
    member: Properties shows that."""
    project = solved.session.project
    project.members[2].releases = "start"
    edit_model(solved)  # the project as edited: out of date, but it has the release
    open_groups(solved)
    panel = solved.properties_panel
    click(qtbot, solved, ("support", 1))
    assert (panel.title.text(), panel.picked) == ("Node 1", ("node", 1))
    assert row_of(panel, "definition", "Support")[-1] == "Fixed"
    assert row_of(panel, "definition", "Position") == ["Position", "0", "0", "0", "m"]
    assert panel.section("results").section.lines[0].kind == "stale"  # out of date, greyed
    click(qtbot, solved, ("release", 2))
    assert (panel.title.text(), panel.picked) == ("Member 2", ("member", 2))
    assert row_of(panel, "definition", "Releases")[-1] == "start"
    click(qtbot, solved, ("load", 1, (1, 2)))
    assert panel.title.text() == "Node 2"
    assert row_of(panel, "definition", "Load")[-1].startswith("Fx 10")
    click(qtbot, solved, ("load", 0, (1, 0)))
    assert (panel.title.text(), panel.tile.icon) == ("Self-weight", "weight")
    assert row_of(panel, "definition", "Direction")[-1] == "−Z (down)"


def test_a_node_shows_its_movement_and_a_support_its_reactions(solved, qtbot):
    open_groups(solved)
    panel = solved.properties_panel
    click(qtbot, solved, ("node", 2))
    labels = [row.line.label for row in panel.section("results").rows]
    assert labels[:5] == ["Movement", "ux", "uy", "uz", "Rotation"]
    assert row_of(panel, "results", "Movement")[-1] == "mm"
    click(qtbot, solved, ("node", 1))
    labels = [row.line.label for row in panel.section("results").rows]
    assert labels[0] == "Movement" and "Reaction" in labels and "ux" not in labels
    assert row_of(panel, "results", "Movement")[1] == "0"


def test_a_section_and_a_material_say_who_uses_them(solved, qtbot):
    open_groups(solved)
    panel = solved.properties_panel
    click(qtbot, solved, ("section", "HEB 200"))
    assert (panel.title.text(), panel.tile.icon) == ("HEB 200", "section")
    assert row_of(panel, "definition", "Used by")[-1] == "2 members"
    assert [v.key for v in panel.body.sections] == ["definition", "section", "settings"]
    click(qtbot, solved, ("material", "Steel"))
    assert row_of(panel, "definition", "Members")[-1] == "1, 2, 3"
    assert row_of(panel, "definition", "E") == ["E", "200", "GPa"]  # a box to type in (U8)


def test_several_things_selected_at_once_are_a_summary(solved):
    panel = solved.properties_panel
    solved.select(("many", (("member", 1), ("member", 3))))
    assert (panel.title.text(), panel.subtitle.text()) == ("2 members", "Selected")
    assert row_of(panel, "definition", "Total length")[-1] == "8 m"
    assert row_of(panel, "results", "Peak stress")[-1] == "MPa"
    assert solved.selected.text() == "2 members selected"
    solved.select(("many", (("node", 1), ("member", 3))))
    assert panel.title.text() == "2 items"
    solved.select(None)
    assert panel.picked is None and panel.empty.isVisible()


def test_a_study_and_a_result_row_selected_show_their_own(solved):
    panel = solved.properties_panel
    solved.select(("study", 2))
    assert (panel.title.text(), panel.subtitle.text(), panel.tile.icon) == (
        "Modal — 6 modes", "Finished", "sModal")
    assert [v.key for v in panel.body.sections] == ["analysis", "run", "results", "settings"]
    assert row_of(panel, "run", "Status")[-2:-1] == ["Finished"]
    assert row_of(panel, "results", "Mode 1")[-1] == "Hz"
    solved.select(("result", ("mode", 2, 3)))
    assert (panel.title.text(), panel.subtitle.text()) == ("Mode 3", "Result · Modal — 6 modes")
    frequency = all_results(solved).modal.frequencies[2]
    assert row_of(panel, "definition", "Frequency")[-1] == f"{frequency:.4g} Hz"
    solved.select(("study", "nonlinear"))  # no such study: nothing
    assert panel.picked is None


def test_nothing_selected_shows_how_to_pick_and_the_current_study(window, qtbot):
    window.new_example("Portal frame (2D)")
    panel = window.properties_panel
    assert panel.empty.isVisible() and not panel.title.isVisible()
    assert [v.key for v in panel.body.sections] == ["analysis", "run", "settings"]
    assert row_of(panel, "analysis", "Type")[-2:] == ["Static", "linear, beam elements"]
    assert row_of(panel, "run", "Status") == ["Status", "Not run"]
    click(qtbot, window, ("study", 2))
    assert row_of(panel, "analysis", "Type")[-2:] == ["Modal", "natural frequencies"]


# ---- the studies' states -----------------------------------------------------------------------

def test_a_study_goes_through_running_to_finished_in_properties(manual, qtbot):
    window = manual
    panel = window.properties_panel
    assert row_of(panel, "run", "Status") == ["Status", "Not run"]
    window.run_analysis()
    assert row_of(panel, "run", "Status") == ["Status", "Running"]  # no time yet
    assert row_of(panel, "run", "Ran")  # started
    assert not panel.edit.isEnabled()
    end_run(window)
    status = row_of(panel, "run", "Status")
    assert status[:2] == ["Status", "Finished"] and status[-1].startswith("in ")
    assert status[-1].endswith(" s")
    # with nothing selected, the largest stresses and movement, as the SolidStress board has
    rows = {row.line.label: row for row in panel.section("results").rows}
    assert list(rows)[:3] == ["Max tension", "Max compression", "Max displacement"]
    assert rows["Max displacement"].line.unit == "mm"
    assert " ".join(cells_of(rows["Max displacement"])).endswith("mm")
    assert " ".join(cells_of(rows[""])).startswith("Largest in member")
    assert panel.edit.isEnabled()
    edit(window)  # a change of the settings: what ran is out of date, its results kept greyed
    assert row_of(panel, "run", "Status")[1] == "Out of date"
    assert panel.section("results") is not None
    assert window.session.results_of(window.current_study) is None


def test_a_run_refused_failed_or_stopped_says_so_in_properties(manual, dialogs):
    window = manual
    panel = window.properties_panel
    window.run_all()
    end_run(window, "failed", error=ProjectError("Add a support."), details="")
    assert row_of(panel, "run", "Status")[1] == "Didn't run"
    assert panel.section("run").rows[-1].line.values == ("Add a support.",)
    assert row_of(panel, "run", "Why")[-1] == "Add a support."
    assert "Ran" not in [row.line.label for row in panel.section("run").rows]
    window.run_all()
    end_run(window, "failed", error=RuntimeError("singular"), details="Traceback")
    assert row_of(panel, "run", "Status")[1] == "Failed" and row_of(panel, "run", "Status")[-1]
    window.run_all()
    window.stop_analysis()
    end_run(window, "cancelled")
    assert row_of(panel, "run", "Status")[1] == "Failed"  # as before the run
    dialogs.asked.clear()


def test_a_skipped_study_says_why_and_shows_the_notes(window):
    project = templates.portal_frame()
    project.materials["Steel"].rho = 0.0
    project.self_weight = False
    window.session.load(project)
    window.run_all()
    window.select(("study", 2))
    panel = window.properties_panel
    assert row_of(panel, "run", "Status")[1] == "Skipped"
    why = next(row for row in panel.section("run").rows if row.line.label == "Why")
    assert why.line.values[0].startswith("Natural frequencies need a density")
    assert " ".join(cells_of(why)[1:]) == why.line.values[0]  # wrapped over its lines
    assert panel.section("notes") is None  # the skip note is its Why, not said again


# ---- what the results follow -------------------------------------------------------------------

def test_results_follow_the_current_study_and_the_3d_views_mode(solved, qtbot):
    open_groups(solved)
    panel = solved.properties_panel
    click(qtbot, solved, ("member", 1))
    results = all_results(solved)
    assert panel.section("results").section.qualifier == "Static"
    solved.choose_study(2)
    view = panel.section("results").section
    assert (view.title, view.qualifier) == ("Results at", "mode 1")
    solved.view.choose(rules.MODES, 2)  # the Mode box of the 3D view
    assert panel.section("results").section.qualifier == "mode 3"
    assert row_of(panel, "results", "Frequency")[1] == f"{results.modal.frequencies[2]:.4g}"
    solved.show_result(("mode", 2, 5))  # a row of the Browser's Modes
    assert panel.section("results").section.qualifier == "mode 5"
    solved.choose_study(3)
    assert panel.section("results").section.qualifier == "buckling mode 1"
    solved.choose_study(1)
    assert panel.section("results").section.qualifier == "Static"
    # A result of the 3D view that the current study hasn't has no place there: its study is
    # chosen first, as the Browser's rows do, and Properties follows.
    solved.choose_study(2)
    solved.view.choose(rules.MODES, 1)
    assert panel.section("results").section.qualifier == "mode 2"


def test_results_go_when_the_project_is_edited(solved, qtbot):
    open_groups(solved)
    click(qtbot, solved, ("member", 1))
    panel = solved.properties_panel
    assert panel.section("results") is not None
    edit(solved)
    # the results aren't the project's now: Properties lists them out of date, muted
    lines = panel.section("results").section.lines
    assert lines[0].kind == "stale" and all(line.muted for line in lines[1:])
    assert solved.session.results_of(solved.current_study) is None
    assert panel.picked == ("member", 1)  # still picked


# ---- folding -----------------------------------------------------------------------------------

def test_a_section_folds_by_its_heading_and_keeps_it_for_its_kind(solved, qtbot):
    open_groups(solved)
    panel = solved.properties_panel
    click(qtbot, solved, ("member", 1))
    heading = panel.section("definition").heading
    assert heading.isChecked() and panel.section("definition").rows[0].box.isVisible()
    heading.click()
    assert not heading.isChecked()
    assert not any(row.box.isVisible() for row in panel.section("definition").rows)
    # Where the folded heading sits under the head, whose subtitle may wrap to two lines
    # for one member and not another (it does on Linux, whose glyphs are wider).
    def under_head():
        return (panel.section("definition").heading.geometry().y()
                - panel.subtitle.geometry().bottom())

    folded = under_head()
    # Another member is another thing of the same kind: still folded; a node's is not.
    click(qtbot, solved, ("member", 2))
    assert not panel.section("definition").heading.isChecked()
    assert not any(row.box.isVisible() for row in panel.section("definition").rows)
    assert under_head() == folded
    click(qtbot, solved, ("node", 2))
    assert panel.section("definition").heading.isChecked()
    assert all(row.box.isVisible() for row in panel.section("definition").rows)
    click(qtbot, solved, ("member", 3))
    assert not panel.section("definition").heading.isChecked()
    panel.section("definition").heading.click()
    assert panel.section("definition").rows[0].box.isVisible()
    # What was folded is kept through a new project too: it is the session's.
    panel.section("results").heading.click()
    solved.new_example("Cantilever beam")
    solved.run_all()
    solved.select(("member", 1))
    assert not panel.section("results").heading.isChecked()
    assert panel.section("definition").heading.isChecked()


def test_study_settings_fold_under_their_chevron_as_before(solved):
    panel = solved.properties_panel
    solved.select(("member", 1))
    toggle = panel.settings_toggle
    first = panel.section("settings").rows[0].box
    assert toggle.isChecked() and first.isVisible()
    toggle.click()
    assert not first.isVisible() and panel.section("settings").summary.box.isVisible()
    assert panel.section("settings").summary.cells[0].text().startswith("Planar frame, self-weight")
    toggle.click()
    assert first.isVisible() and not panel.section("settings").summary.box.isVisible()


def test_the_keyboard_reaches_every_fold(solved, qtbot):
    panel = solved.properties_panel
    solved.select(("member", 1))
    with qtbot.waitActive(solved):
        solved.activateWindow()
    headings = [view.heading for view in panel.body.sections]
    assert len(headings) == 4
    for heading in headings:
        assert heading.focusPolicy() & Qt.FocusPolicy.TabFocus
        heading.setFocus(Qt.FocusReason.TabFocusReason)
        assert heading.hasFocus() and heading.shows_ring()
        QTest.keyClick(heading, Qt.Key.Key_Space)
        assert not heading.isChecked()
        QTest.keyClick(heading, Qt.Key.Key_Return)
        assert heading.isChecked()
    names = [h.accessibleName() for h in headings]
    assert names == ["Definition", "Section", "Results Static", "Study settings"]
    headings[0].click()
    assert headings[0].accessibleDescription() == "folded"
    headings[0].click()
    assert headings[0].accessibleDescription() == "expanded"


def test_a_fold_that_is_focused_keeps_the_keyboard_through_a_change(solved, qtbot):
    panel = solved.properties_panel
    solved.select(("member", 1))
    heading = panel.section("definition").heading
    heading.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(heading, Qt.Key.Key_Space)
    assert panel.section("definition").heading is heading and heading.hasFocus()


# ---- scrolling ---------------------------------------------------------------------------------

def test_the_panel_scrolls_when_taller_than_the_window_and_its_header_stays(solved, qtbot):
    panel = solved.properties_panel
    solved.select(("member", 1))
    solved.setMinimumSize(0, 0)
    solved.resize(1000, 520)
    solved.reset_layout()
    qtbot.waitUntil(lambda: panel.verticalScrollBar().maximum() > 0, timeout=1000)
    bar = panel.verticalScrollBar()
    header = solved.properties.layout().itemAt(0).widget()
    before = header.mapTo(solved, QPoint(0, 0))
    assert bar.maximum() == panel.body.height() - panel.viewport().height()
    top = panel.section("settings").heading.mapTo(panel.viewport(), QPoint(0, 0)).y()
    bar.setValue(bar.maximum())
    after = panel.section("settings").heading.mapTo(panel.viewport(), QPoint(0, 0)).y()
    assert after == top - bar.maximum()
    assert header.mapTo(solved, QPoint(0, 0)) == before  # the header stays
    assert 0 <= after < panel.viewport().height()  # the last section is in view
    QTest.mouseClick(panel.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    bar.setValue(0)
    panel.section("settings").heading.setFocus(Qt.FocusReason.TabFocusReason)
    assert bar.value() > 0  # the keyboard brings the fold into view
    assert panel.body.width() == panel.viewport().width()  # the bar takes its own room


def test_a_panel_that_fits_has_no_scroll_bar(window, qtbot):
    window.new_example("Portal frame (2D)")
    window.setMinimumSize(0, 0)
    window.resize(1440, 900)
    window.reset_layout()
    panel = window.properties_panel
    window.select(("node", 1))
    qtbot.waitUntil(lambda: panel.width() >= PROPERTIES_WIDTH - 2, timeout=1000)
    assert panel.body.height() <= panel.viewport().height()
    assert panel.verticalScrollBar().maximum() == 0 and not panel.verticalScrollBar().isVisible()
    assert not panel.horizontalScrollBar().isVisible()  # it never scrolls sideways
    assert panel.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff


# ---- copying -----------------------------------------------------------------------------------

def test_ctrl_c_copies_the_selected_text_or_the_rows(solved, qtbot):
    panel = solved.properties_panel
    solved.select(("member", 1))
    with qtbot.waitActive(solved):
        solved.activateWindow()
    clipboard = QGuiApplication.clipboard()
    clipboard.setText("")
    cell = next(c for c in panel.section("definition").rows[2].cells
                if isinstance(c, QLabel) and c.text() == "4 m")
    assert cell.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
    cell.setFocus()
    cell.setSelection(0, 1)
    QTest.keySequence(cell, "Ctrl+C")
    assert clipboard.text() == "4"  # what is selected
    cell.setSelection(0, 0)
    panel.setFocus()
    clipboard.setText("")
    QTest.keySequence(panel, "Ctrl+C")
    text = clipboard.text()
    rows = text.split("\n")
    assert rows[0] == "Member 1\tNode 1 to 2 · 4 m · HEB 200"
    assert "Length\t4 m" in rows and "Section\tHEB 200" in rows
    assert "Elements per member\t8" in rows  # a static study has no modes
    panel.section("definition").heading.click()  # folded: its rows are not copied
    panel.copy()
    assert "Section\tHEB 200" not in clipboard.text().split("\n")
    assert "Definition" in clipboard.text().split("\n")


def test_every_cells_text_can_be_selected_with_the_mouse(solved):
    panel = solved.properties_panel
    solved.select(("node", 2))
    flag = Qt.TextInteractionFlag.TextSelectableByMouse
    labels = panel.body.findChildren(QLabel)
    assert len(labels) > 20
    shown = [label for label in labels if label.isVisibleTo(panel.body) and label.text()
             and label is not panel.empty]
    assert shown and all(label.textInteractionFlags() & flag for label in shown)


# ---- screen readers ----------------------------------------------------------------------------

def test_a_screen_reader_hears_each_row(solved):
    panel = solved.properties_panel
    solved.select(("node", 2))

    def said(widget):
        return QAccessible.queryAccessibleInterface(widget).text(QAccessible.Text.Name)

    assert said(panel) == "Properties"
    names = [said(row.box) for view in panel.body.sections for row in view.rows]
    assert "Position: 0, 0, 4 m" in names
    assert "Load: Fx 10 kN" in names and "Members: 1, 2" in names
    assert any(name.startswith("Movement: ") and name.endswith(" mm") for name in names)
    assert "Planar frame (X–Z): Yes" in names
    assert said(panel.title) == "Node 2" and said(panel.subtitle) == "At (0, 0, 4) m"
    solved.select(("member", 2))
    names = [said(row.box) for view in panel.body.sections for row in view.rows]
    assert "Section: IPE 300" in names
    assert any(name.startswith("My end i: ") and name.endswith(" kN·m") for name in names)


# ---- the pieces --------------------------------------------------------------------------------

def test_edit_in_properties_asks_the_studys_settings(window, dialogs):
    window.new_example("Portal frame (2D)")
    dialogs.answers.append(("study_settings", None))
    window.properties_panel.edit.click()
    assert [asked[0] for asked in dialogs.asked] == ["study_settings"]


def test_the_panel_lists_each_setting_after_each_change(window, qtbot):
    panel = window.properties_panel
    for change in (lambda: window.new_example("Portal frame (2D)"), window.new,
                   lambda: edit(window)):
        change()
        qtbot.wait(20)
        cells = texts(panel, "settings")
        assert len(cells) == 3  # the current study is Static, which has no modes
        assert [row.line.label for row in panel.section("settings").rows] == [
            "Planar frame (X–Z)", "Self-weight", "Elements per member"]
        assert cells[2][-1] == str(window.session.project.studies[1].elements_per_member)
        assert cells[0][-1] == ("Yes" if window.session.project.settings.planar else "No")


def test_a_value_too_wide_for_its_column_keeps_to_it(window, qtbot):
    """At the narrowest the panel goes, a value ends in an ellipsis rather than running left
    over the names (review: "F6.597")."""
    from flexus.app.inspector import Doc, Line, Section

    panel = window.properties_panel
    doc = Doc("member", "member", "A very long title that cannot possibly fit in this room",
              "and a subtitle", (Section("results", "Results", (
                  Line("result", "Fx", ("-12345.678",), "kN"),
                  Line("result", "Peak", ("6.597",), "mm")), "table"),))
    panel.show_doc(doc)
    window.setMinimumSize(0, 0)
    window.resize(1000, 700)
    window.main.setSizes([100, 640, 160])
    qtbot.waitUntil(lambda: panel.width() < 200, timeout=1000)
    qtbot.wait(20)
    inner = panel.body.width() - 2 * round(panel.look.px("padX"))
    value = panel.section("results").rows[0].cells[1]
    assert value.x() + value.width() <= round(0.57 * inner) + 1
    assert value.x() >= NAME_MIN - 1  # the name column keeps its least
    assert value.text().endswith("…") and value.toolTip() == "-12345.678"
    kept = panel.section("results").rows[1].cells[1]  # a number that fits once names give room
    assert kept.text() == "6.597" and not kept.toolTip()
    assert kept.x() < round(0.32 * inner)
    title = panel.title
    assert title.text().endswith("…") and title.toolTip() == doc.title
    pixels = rgb(on_screen(window))
    assert pixels.shape[0] > 0


def test_the_hint_shows_while_nothing_is_picked_and_a_pick_of_nothing_is_nothing(window):
    window.new_example("Portal frame (2D)")
    panel = window.properties_panel
    assert panel.picked is None and panel.empty.isVisible()
    window.view.viewport.picked.emit(("member", 99))
    assert panel.picked is None and not window.selected.isVisible()
    window.view.viewport.picked.emit(("member", 2))
    assert panel.picked == ("member", 2) and not panel.empty.isVisible()
    window.view.viewport.picked.emit(None)
    assert panel.picked is None and panel.empty.isVisible()


def test_a_panel_shown_twice_with_the_same_doc_is_not_made_again(solved):
    panel = solved.properties_panel
    solved.select(("member", 1))
    cell = panel.section("definition").rows[0].cells[0]
    solved.select(("member", 1))
    assert panel.section("definition").rows[0].cells[0] is cell


def test_a_folded_heading_shows_its_chevron_at_its_right_and_an_open_one_does_not(solved):
    panel = solved.properties_panel
    solved.select(("member", 1))
    heading = panel.section("definition").heading
    pad = round(panel.look.px("padX"))
    solved.setMinimumSize(0, 0)

    def chevron_ink():
        image = rgb(heading.grab().toImage())
        part = image[:, heading.width() - pad - 14:heading.width() - pad].astype(int)
        return bool((np.abs(part - image[0, 2]).max(axis=2) > 60).any())

    assert not chevron_ink()
    heading.click()
    QApplication.sendEvent(solved, QEvent(QEvent.Type.Leave))
    assert chevron_ink()
    heading.click()
    heading.setFocus(Qt.FocusReason.TabFocusReason)
    assert chevron_ink()  # the keyboard on an open one shows it, as it shows a ring


# ---- review fixes ------------------------------------------------------------------------------

def focus_name():
    focus = QApplication.focusWidget()
    return None if focus is None else (type(focus).__name__, focus.accessibleName())


def test_the_keyboard_stays_on_a_fold_when_the_panel_is_made_again(portal, qtbot):
    panel = portal.properties_panel
    portal.select(("member", 1))
    with qtbot.waitActive(portal):
        portal.activateWindow()
    panel.section("definition").heading.setFocus(Qt.FocusReason.TabFocusReason)
    portal.run_all()  # its results arrive: the panel is made again
    now = panel.section("definition").heading
    assert now.hasFocus() and now.shows_ring()
    # Where its fold is gone, the panel has the keyboard, not the ribbon.
    portal.select(("member", 1))
    panel.section("results").heading.setFocus(Qt.FocusReason.TabFocusReason)
    portal.select(("section", "HEB 200"))
    assert panel.section("results") is None
    assert QApplication.focusWidget() is panel


def test_tab_goes_down_the_folds_and_reaches_edit_where_it_stands(solved, qtbot):
    panel = solved.properties_panel
    solved.select(("member", 1))
    with qtbot.waitActive(solved):
        solved.activateWindow()
    panel.setFocus(Qt.FocusReason.TabFocusReason)
    reached = []
    while len(reached) < 6:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        if not hasattr(QApplication.focusWidget(), "control"):  # the fields of U8 are between
            reached.append(focus_name())
    assert reached == [("Heading", "Definition"), ("Heading", "Section"),
                       ("DialogButton", "Edit section…"), ("Heading", "Results Static"),
                       ("Heading", "Study settings"), ("EditButton", "Edit the study's settings")]
    solved.select(("node", 2))  # made again: the order holds
    panel.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    assert focus_name() == ("Heading", "Definition")
    while focus_name()[0] != "EditButton":
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)


def narrow(window, qtbot, doc):
    panel = window.properties_panel
    panel.show_doc(doc)
    window.setMinimumSize(0, 0)
    window.resize(1000, 700)
    window.main.setSizes([100, 640, 160])
    qtbot.waitUntil(lambda: panel.width() < 200, timeout=1000)
    qtbot.wait(20)
    return panel


def test_a_box_too_narrow_for_its_text_ends_in_an_ellipsis_and_copies_the_whole(window, qtbot):
    from flexus.app.inspector import Doc, Line, Section

    long = "Pipe 168.3x7.1 with its coating"
    doc = Doc("member", "member", "Member 1", "", (Section("definition", "Definition", (
        Line("box", "Section", (long,)), Line("boxes", "Value", ("123456.789",), unit="m"))),))
    panel = narrow(window, qtbot, doc)
    with qtbot.waitActive(window):
        window.activateWindow()
    box = next(c for c in panel.section("definition").rows[0].cells if isinstance(c, FieldBox))
    assert box.text().endswith("…") and box.toolTip() == long
    box.setFocus()
    box.setSelection(0, 3)
    clipboard = QGuiApplication.clipboard()
    clipboard.setText("")
    QTest.keySequence(box, "Ctrl+C")
    assert clipboard.text() == long  # never the ellipsis
    number = next(c for c in panel.section("definition").rows[1].cells if isinstance(c, FieldBox))
    assert number.text().endswith("…") and number.toolTip() == "123456.789"


def test_a_results_value_takes_room_from_its_name_and_a_wrapped_name_keeps_its_subscript(
        window, qtbot):
    from flexus.app.inspector import Doc, Line, Section

    doc = Doc("member", "member", "Member 1", "", (Section("results", "Results", (
        Line("result", "My end i", ("−12.5",), "kN·m"),
        Line("result", "N", ("−4125.5",), "kN")), "table"),))
    panel = narrow(window, qtbot, doc)
    inner = panel.body.width() - 2 * round(panel.look.px("padX"))
    row = panel.section("results").rows[0]
    name = row.cells[0]
    value = next(c for c in row.cells if c.full == "−12.5")
    assert value.text() == "−12.5" and not value.toolTip()  # whole, not "−1…"
    assert value.x() < round(0.32 * inner)  # the name column gave it room
    wrapped = [c for c in row.cells if isinstance(c, Text) and c.runs]
    assert [c.text() for c in wrapped] == ["My"]  # on its first line, still a subscript
    assert name.text() == "My"


def test_a_folded_study_settings_line_sets_its_numbers_in_the_mono_font(solved):
    panel = solved.properties_panel
    solved.select(("study", 1))
    panel.section("settings").heading.setChecked(False)
    look = panel.look
    words, mono = look.font("fsSm").families(), look.font("fsSm", 400, "mono").families()
    assert words != mono
    runs = [run for cell in panel.section("settings").summary.cells for run in cell.runs]
    numbers = [text for text, font, _ in runs if font.families() == mono]
    assert numbers == ["8"]  # elements per member (a static study has no modes)
    assert all(font.families() == words for text, font, _ in runs if text not in numbers)
    assert "".join(text for text, _, _ in runs).startswith("Planar frame, self-weight")


def test_choosing_a_study_lists_properties_once_and_a_new_look_makes_the_panel_once(
        solved, monkeypatch):
    from flexus.gui.qt import window as window_module
    from flexus.gui.qt.look import Look

    builds = []
    real = window_module.inspector.build
    monkeypatch.setattr(window_module.inspector, "build",
                        lambda *args, **kw: builds.append(1) or real(*args, **kw))
    solved.choose_study(2)  # which also shows its first mode in the 3D view
    assert len(builds) == 1
    panel = solved.properties_panel
    made = []
    rebuild = panel.body._rebuild
    monkeypatch.setattr(panel.body, "_rebuild", lambda: made.append(1) or rebuild())
    solved.apply_look(Look("midnight"))
    assert len(made) == 1
