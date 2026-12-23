"""The tables of results, as the Tk window's Results tab shows them, opened as closable tabs of
the bottom panel from the Browser's Results rows, and Export to CSV. The summary of an analysis
is in the Log (test_bottom_log.py). Then what the window says of an analysis that can't run.
The window runs each analysis at once here (conftest.py's InlineJobRunner). The tabs sit on the
bottom panel's strip, as the mockups draw it (docs/design/mockups/Main.dc.html), with Export
plot and Maximise at its right."""

import csv
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QItemSelection, QItemSelectionModel, QPoint, QStandardPaths, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from flexus.app import reports, templates
from flexus.core import units
from flexus.gui import themes
from flexus.gui.qt.look import Look
from flexus.gui.qt.panels import PanelTabBar
from flexus.gui.qt.results import FIRST, NUMBERS, ReportTableModel, ReportTableView

from .allresults import all_results, give_results
from .pictures import rgb

DOCUMENTS = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)


FIXED = ["Plot", "Problems", "Log", "Jobs"]


def titles(panel):
    """The titles of the bottom panel's tabs."""
    return [panel.tabs.tabText(i) for i in range(panel.tabs.count())]


def open_table(window, title):
    """Open the table ``title`` as the Browser's Results row does, and return its view."""
    study = {"Natural frequencies": 2, "Buckling": 3}.get(title, 1)  # the study it is of
    window.show_result(("table", study, title))
    return window.results_panel.views[title]


def test_analysis_problems_open_a_dialog(window, dialogs):
    window.run_all()  # an empty project
    assert dialogs.asked == [("error", "Can't run the analysis",
                              "Add at least one member before running an analysis.")]
    assert all_results(window) is None
    assert window.message.text() == "The analysis didn't run. The message says what to fix."


def test_the_pointer_is_busy_while_the_analysis_starts_but_not_over_its_box(window, dialogs,
                                                                          runner, monkeypatch):
    """Busy while the runner copies the project, or here, runs the analysis at once, but
    not over the box that says why it couldn't run."""
    pointers = []

    def pointer():
        cursor = QApplication.overrideCursor()
        pointers.append(None if cursor is None else cursor.shape())

    submit = runner.submit
    monkeypatch.setattr(runner, "submit", lambda *job: pointer() or submit(*job))
    monkeypatch.setattr(dialogs, "error", lambda *box: pointer())
    window.run_all()  # an empty project
    assert pointers == [Qt.CursorShape.WaitCursor, None]


@pytest.mark.parametrize("name", list(templates.FIRST_EXAMPLES))
def test_each_table_opens_as_a_tab_after_jobs_when_chosen_in_the_browser(window, name):
    window.new_example(name)
    panel = window.results_panel
    assert titles(panel) == FIXED
    window.run_all()
    project = window.session.project
    assert titles(panel) == FIXED  # a run opens none: Properties shows the results
    for sid in (1, 2, 3):  # each study has its own report, whose tables open as its tabs
        window.choose_study(sid)
        tables = reports.tables(window.session.results_of(sid), project)
        assert titles(panel) == FIXED
        for opened, table in enumerate(tables, 1):
            view = open_table(window, table.title)
            assert titles(panel) == [*FIXED, *(t.title for t in tables[:opened])]
            assert panel.tabs.currentWidget() is panel.tabs.widget(panel.tabs.count() - 1)
            notes = [label.text() for label in panel.tabs.currentWidget().findChildren(QLabel)]
            assert notes == ([table.note] if table.note else []) and view.model().table == table
    notes = len(window.session.results_of(3).notes)  # the last study's, which said it last
    assert window.message.text().endswith(
        f" See Problems for {notes} note{'s' if notes > 1 else ''}." if notes else ".")


def test_choosing_a_table_again_shows_it_and_a_cross_closes_it(window):
    window.new_example("Portal frame (2D)")
    window.run_all()
    panel = window.results_panel
    bar = panel.tabs.tabBar()
    first = open_table(window, "Reactions")
    open_table(window, "Displacements")
    assert titles(panel) == [*FIXED, "Reactions", "Displacements"]
    assert open_table(window, "Reactions") is first  # not opened twice
    assert titles(panel) == [*FIXED, "Reactions", "Displacements"]
    assert panel.tabs.tabText(panel.tabs.currentIndex()) == "Reactions"
    assert [bar.closable(i) for i in range(bar.count())] == [False] * 4 + [True, True]
    closed = []
    panel.tableClosed.connect(closed.append)
    box = bar.close_rect(4)
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=box.center().toPoint())
    assert titles(panel) == [*FIXED, "Displacements"] and closed == ["Reactions"]
    assert [bar.closable(i) for i in range(bar.count())] == [False] * 4 + [True]  # it moved up
    assert "Reactions" not in panel.views
    panel.close_table(1)  # Problems is no table: nothing happens
    assert titles(panel) == [*FIXED, "Displacements"]
    QTest.mouseClick(bar, Qt.MouseButton.MiddleButton,
                     pos=bar.tabRect(4).center())  # a middle click closes it too
    assert titles(panel) == FIXED and bar.count() == 4
    open_table(window, "Reactions")  # and it can be opened again
    assert titles(panel) == [*FIXED, "Reactions"]


def test_a_table_reads_as_in_the_tk_window(window):
    window.new_example("Portal frame (2D)")
    window.run_all()
    model = open_table(window, "Reactions").model()
    rows, columns = model.table.rows, model.table.columns
    assert [model.headerData(c, Qt.Orientation.Horizontal) for c in range(len(columns))] == \
        columns
    for r, row in enumerate(rows):
        assert [model.index(r, c).data() for c in range(len(row))] == \
            [str(row[0]), *(units.fmt(value) for value in row[1:])]
    alignments = [Qt.AlignmentFlag(model.index(0, c).data(Qt.ItemDataRole.TextAlignmentRole))
                  for c in range(len(columns))]
    assert alignments == [FIRST] + [NUMBERS] * (len(columns) - 1)  # the node centred
    total = len(rows) - 1
    assert model.index(total, 0).data() == "Total" and model.index(total, 6).data() == "—"
    assert model.index(total, 0).data(Qt.ItemDataRole.FontRole).bold()
    assert model.index(0, 0).data(Qt.ItemDataRole.FontRole) is None
    assert not model.flags(model.index(0, 1)) & Qt.ItemFlag.ItemIsEditable


def test_each_column_fits_its_heading_and_every_cell(qtbot):
    """By Qt's own measure of every cell, for numbers of each form units.fmt writes, and
    in the first column, names as long as those of 20,000 members and the bold Total."""
    numbers = [-1.234e-05, -0.001234, -1234567.0, 0.0, None, 98765.4, -8.765e+12]
    table = reports.Table("Member forces",
                          ["Member", *(f"Q{i} (kN)" for i in range(len(numbers)))],
                          [[name, *numbers] for name in (1, 20000, "Total")])
    view = ReportTableView(table)
    qtbot.addWidget(view)
    header = view.horizontalHeader()
    header.setResizeContentsPrecision(-1)  # every cell
    for column, heading in enumerate(table.columns):
        needed = max(view.sizeHintForColumn(column), header.sectionSizeHint(column))
        assert view.columnWidth(column) >= needed, heading


def test_a_large_table_is_laid_out_without_reading_its_cells(qtbot, monkeypatch):
    """Qt's resizeColumnsToContents reads the first 1,000 cells of each column, which held
    the window up for most of a second as it showed the tables of 2,000 members."""
    read = []
    data = ReportTableModel.data

    def reading(self, index, role=Qt.ItemDataRole.DisplayRole):
        read.append(index.row())
        return data(self, index, role)

    monkeypatch.setattr(ReportTableModel, "data", reading)
    rows = [[k, 0.5 * k, -1.234e-05 * k] for k in range(1, 20001)]
    view = ReportTableView(reports.Table("Member forces", ["Member", "Length (m)",
                                                           "N max (kN)"], rows))
    qtbot.addWidget(view)
    assert read == []
    assert view.model().index(19999, 0).data() == "20000"  # read as the view shows it
    assert read == [19999]


def test_ctrl_c_copies_the_selected_cells_as_export_to_csv_writes_them(window, qtbot,
                                                                       tmp_path):
    window.new_example("Portal frame (2D)")
    window.run_all()
    path = tmp_path / "results.csv"
    reports.write_csv(all_results(window), window.session.project, path)
    rows = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()))
    view = open_table(window, "Reactions")
    model = view.model()
    first = rows.index(["Reactions"]) + 2  # under the table's title and headings
    exported = rows[first:first + model.rowCount()]
    view.selectAll()
    qtbot.keyClick(view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QGuiApplication.clipboard().text() == "\n".join("\t".join(row) for row in exported)
    block = QItemSelection(model.index(0, 1), model.index(1, 2))
    view.selectionModel().select(block, QItemSelectionModel.SelectionFlag.ClearAndSelect)
    qtbot.keyClick(view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QGuiApplication.clipboard().text() == "\n".join("\t".join(row[1:3])
                                                         for row in exported[:2])


def test_results_export_to_csv(window, dialogs, tmp_path):
    window.new_example("Portal frame (2D)")
    window.export_results()  # nothing solved yet
    assert dialogs.asked == [("info", "Export results",
                              "Run the analysis first, then export its results.")]
    assert not window.export_action.isEnabled()
    window.run_all()
    exported = tmp_path / "exported.csv"
    dialogs.answers.append(("save_path", str(exported)))
    window.export_action.trigger()  # Results ▸ CSV, as in the Tk window
    project = window.session.project  # the current study's results, with its own settings
    report = replace(project, settings=project.study_settings(project.studies[1]))
    reports.write_csv(window.session.results_of(1), report, tmp_path / "direct.csv")
    assert exported.read_bytes() == (tmp_path / "direct.csv").read_bytes()
    assert dialogs.asked[-1] == ("save_path", "Export results",
                                 str(Path(DOCUMENTS) / "Portal frame results.csv"))
    assert window.message.text() == f"Results saved to {exported}"


@pytest.mark.parametrize("where", [None, "missing"])
def test_an_export_that_is_cancelled_or_fails_writes_nothing(window, dialogs, tmp_path, where):
    window.new_example("Cantilever beam")
    window.run_all()
    status = window.message.text()
    target = None if where is None else tmp_path / where / "results.csv"
    dialogs.answers.append(("save_path", None if target is None else str(target)))
    assert window.export_results() is False
    errors = [asked for asked in dialogs.asked if asked[0] == "error"]
    if target is None:
        assert errors == []
    else:
        [(_, title, text)] = errors
        assert title == "Couldn't export" and "No such file or directory" in text
        assert not target.parent.exists()
    assert window.message.text() == status


def test_results_that_come_another_way_are_reported_too(window):
    """Such as results kept by the session, which undo will bring back: the window works
    out their report itself."""
    window.new_example("Cantilever beam")
    project = window.session.project
    results = reports.analyze(project)
    give_results(window, results)
    table = reports.tables(results, project)[0]
    assert open_table(window, table.title).model().table == table
    assert window.export_action.isEnabled()
    window.new_example("3D frame")  # another project, with no results yet
    assert titles(window.results_panel) == FIXED and not window.export_action.isEnabled()
    assert not window.results_panel.open_table(table.title)  # nothing to open


def test_running_again_keeps_the_table_that_was_showing(window):
    window.new_example("Portal frame (2D)")
    window.run_all()
    tabs = window.results_panel.tabs
    open_table(window, "Reactions")
    window.run_all()
    assert tabs.tabText(tabs.currentIndex()) == "Reactions"
    assert open_table(window, "Reactions").model().table == reports.tables(
        all_results(window), window.session.project)[1]  # now of the new results


# ---- the bottom panel's strip ------------------------------------------------------------------

def at(parent, widget):
    """``widget``'s place in ``parent``: (x, y, width, height)."""
    corner = widget.mapTo(parent, QPoint(0, 0))
    return corner.x(), corner.y(), widget.width(), widget.height()


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_strip_is_drawn_as_the_mockups(window, name):
    """Its tabs 4 px in, each as high as the strip less its rule, the one chosen ruled
    underneath in the accent; at its right, 6 px in and centred on it, Export plot and then
    Maximise, 26 px square and 2 px apart."""
    look = Look(name)
    window.look_actions[name].trigger()
    window.new_example("Portal frame (2D)")
    window.run_all()
    tabs = window.results_panel.tabs
    open_table(window, "Reactions")
    tabs.setCurrentIndex(2)  # one with tabs on both sides
    bar, high = tabs.tabBar(), round(look.px("ptabH")) - 1
    assert isinstance(bar, PanelTabBar) and at(tabs, bar)[:2] == (4, 0)
    assert all(bar.tabRect(index).height() == high for index in range(bar.count()))
    # The accent's rule, 2 px at the foot of the tab chosen, and under no other.
    pixels = rgb(window.grab().toImage()).astype(int)
    left, top, _, _ = at(window, bar)
    accent = look.color("accent")
    wanted = np.array([accent.red(), accent.green(), accent.blue()])
    for index in range(bar.count()):
        rect = bar.tabRect(index)
        rule = pixels[top + high - 2:top + high, left + rect.left() + 1:left + rect.right()]
        ruled = (np.abs(rule - wanted).max(axis=2) < 40).all()
        assert ruled == (index == tabs.currentIndex()), bar.tabText(index)
    export, maximise = window.results_panel.export_button, tabs.maximise_button
    assert export.isVisible() and export.parent() is tabs.corner is maximise.parent()
    x, y, width, height = at(tabs, export)
    assert (width, height) == (26, 26) and at(tabs, maximise) == (x + 26 + 2, y, 26, 26)
    assert x + 26 + 2 + 26 == tabs.width() - 6
    assert abs(y + 13 - high / 2) <= 0.5  # centred, to the half pixel the mockups have


def test_maximise_makes_the_panel_fill_the_middle_and_restores_it(window, qtbot):
    """The panel takes the room it shares with the 3D view, then gives it back at the sizes
    before; and the 3D view comes back too if the panel is hidden meanwhile. The splitter
    lays them out as events next run, as after a click."""
    tabs, middle = window.results_panel.tabs, window.middle
    button = tabs.maximise_button
    before = middle.sizes()
    assert button.toolTip() == "Maximise panel"
    button.click()
    assert tabs.maximised and window.viewport_card.isHidden()
    assert button.toolTip() == "Restore panel"
    qtbot.waitUntil(lambda: at(middle, window.bottom)[1::2] == (0, middle.height()),
                    timeout=1000)
    button.click()
    assert not tabs.maximised and window.viewport_card.isVisible()
    assert button.toolTip() == "Maximise panel"
    qtbot.waitUntil(lambda: middle.sizes() == before, timeout=1000)
    button.click()
    window.panel_actions["bottom"].trigger()  # View ▸ Panels ▸ Bottom panel, off
    assert not tabs.maximised and window.viewport_card.isVisible()
    window.panel_actions["bottom"].trigger()
    qtbot.waitUntil(lambda: middle.sizes() == before, timeout=1000)


def test_a_click_on_maximise_leaves_no_keyboard_ring_where_the_keyboard_lands(picture_window,
                                                                              qtbot):
    """The 3D view's card hides, and with it the view, which had the keyboard from a click
    in it; Qt passes the keyboard on as Tab would, but a click did it, so no button shows
    the keyboard's ring (review: Home showed it, and Space then changed the ribbon)."""
    from PySide6.QtTest import QTest

    from flexus.gui.qt.chrome import _Button

    window = picture_window
    window.new_example("3D frame")
    with qtbot.waitActive(window):
        window.activateWindow()
    view = window.view.viewport.widget
    qtbot.waitUntil(view.isVisible, timeout=2000)
    view.setFocus(Qt.FocusReason.MouseFocusReason)  # as a click in the view gives it
    qtbot.waitUntil(view.hasFocus, timeout=1000)
    QTest.mouseClick(window.results_panel.tabs.maximise_button, Qt.MouseButton.LeftButton)
    assert window.viewport_card.isHidden()
    landed = QApplication.focusWidget()
    assert isinstance(landed, _Button)  # where Qt puts it, so the test means something
    assert not landed.shows_ring()
    QTest.keyClick(landed, Qt.Key.Key_Tab)  # the keyboard's own move still shows it
    moved = QApplication.focusWidget()
    assert isinstance(moved, _Button) and moved.shows_ring()
    window.results_panel.tabs.set_maximised(False)


@pytest.mark.parametrize("start, target", [("midnight", "daylight"), ("daylight", "midnight")])
def test_the_bottom_strip_takes_a_new_looks_height(window, qtbot, start, target):
    """Daylight's strip is 31 px and Midnight's 33: a look changed while the window is open
    gives the tabs the new height (review: they kept the old one, so the accent rule sat on
    the strip's rule or 2 px above it)."""
    window.look_actions[start].trigger()
    tabs = window.results_panel.tabs
    window.look_actions[target].trigger()
    want = round(Look(target).px("ptabH")) - 1
    qtbot.waitUntil(lambda: tabs.tabBar().height() == want, timeout=1000)


@pytest.mark.parametrize("name", themes.NAMES)
def test_no_line_crosses_the_bottom_strips_corner_buttons(window, qtbot, name):
    """In document mode QTabWidget draws a tab bar's base under its corner widget: a line in
    the card's colour across Export and Maximise (review). The card paints the strip alone."""
    window.look_actions[name].trigger()
    window.setMinimumSize(0, 0)
    window.resize(1440, 900)  # room for the four tabs, so no scroll buttons stand beside them
    corner = window.results_panel.tabs.corner
    qtbot.waitUntil(lambda: corner.isVisible() and corner.width() > 0, timeout=1000)
    left, top = corner.mapTo(window, QPoint(0, 0)).toTuple()
    image = window.grab().toImage()
    for y in range(top, top + corner.height()):
        under, beside = image.pixelColor(left + 1, y), image.pixelColor(left - 3, y)
        assert max(abs(a - b) for a, b in zip(under.getRgb()[:3], beside.getRgb()[:3],
                                              strict=True)) <= 2, (name, y, under.name())


def test_a_look_chosen_after_runs_restyles_the_notes_of_the_last(window, qtbot):
    """Not those of a report shown before, whose pages are gone."""
    window.new_example("Cantilever beam")
    for _ in range(2):
        window.run_analysis()
        qtbot.wait(20)  # the pages of the report before are deleted as events run
    tables = reports.tables(window.session.results_of(1), window.session.project)
    for table in tables:
        open_table(window, table.title)
    window.look_actions["midnight"].trigger()
    notes = window.results_panel.notes
    assert len(notes) == len([table for table in tables if table.note]) > 0
    muted = Look("midnight").color("muted")
    assert all(note.palette().color(note.foregroundRole()) == muted for note in notes)
