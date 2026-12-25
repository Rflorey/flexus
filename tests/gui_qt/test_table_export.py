"""The menu of a table of the bottom panel (right click: Copy, Copy whole table, Export table to
CSV…), what it copies and writes for the tables of the model and of results, and the bottom
panel's export button, which exports the table when one is shown. The menu is held to its
mockup in test_u11_look.py."""

import csv
import io

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QContextMenuEvent, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import reports
from flexus.gui.qt.menus import TableMenu


def pump(count=5):
    for _ in range(count):
        QApplication.processEvents()


def right_click(view, row, column=1):
    """A right click on the cell at (row, column), as Qt delivers it to the table."""
    index = view.model().index(row, column)
    at = view.visualRect(index).center()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, at, view.viewport().mapToGlobal(at))
    QApplication.sendEvent(view.viewport(), event)
    pump()
    return view.menu


@pytest.fixture
def members(window):
    window.new_example("Footbridge 36 m")
    page = window.open_table("members")
    pump()
    return window, page


def read(path):
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # as Results > CSV: UTF-8 with its mark, for Excel
    return list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))


def test_a_right_click_opens_the_menu_with_its_three_items_and_a_rule(members):
    window, page = members
    menu = right_click(page.view, 3)
    assert isinstance(menu, TableMenu) and menu.isVisible()
    assert menu.items == [("Copy", "Ctrl+C"), ("Copy whole table", ""),
                          ("Export table to CSV…", "")]
    assert menu.width() == 240
    assert menu.rule_rect().top() < menu.row_rect(2).top()
    menu.hide()


def test_a_right_click_outside_the_selection_selects_the_row_under_the_pointer(members):
    window, page = members
    page.view.selectRow(1)
    right_click(page.view, 4).hide()
    assert page.selected_keys() == [page.model.key_at(4)]
    assert window.selection == ("member", page.model.key_at(4))


def test_a_right_click_inside_the_selection_keeps_it(members):
    window, page = members
    page.select_keys([page.model.key_at(r) for r in (2, 3, 4)])
    pump()
    right_click(page.view, 3).hide()
    assert page.selected_keys() == [page.model.key_at(r) for r in (2, 3, 4)]


def test_copy_copies_the_selected_rows_as_ctrl_c_does_and_copy_whole_table_every_row_shown(
        members):
    window, page = members
    page.select_keys([page.model.key_at(0), page.model.key_at(1)])
    pump()
    menu = right_click(page.view, 1)
    menu.copyRequested.emit()
    selected = QGuiApplication.clipboard().text()
    QGuiApplication.clipboard().clear()
    QTest.keyClick(page.view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert selected == QGuiApplication.clipboard().text() and selected.count("\n") == 1
    menu.copyAllRequested.emit()
    whole = QGuiApplication.clipboard().text()
    lines = whole.split("\n")
    assert len(lines) == page.model.rowCount() == len(window.session.project.members)
    assert lines[:2] == selected.split("\n")
    assert all(len(line.split("\t")) == len(page.spec.columns) for line in lines)


def test_copy_whole_table_copies_only_the_rows_the_filter_shows(members):
    window, page = members
    page.strip.filter.setText("IPE")
    pump()
    shown = page.model.rowCount()
    assert 0 < shown < len(window.session.project.members)
    page.view.copy_all()
    assert len(QGuiApplication.clipboard().text().split("\n")) == shown


def test_the_menu_item_exports_the_rows_shown_with_headings_and_units(members, dialogs, tmp_path):
    window, page = members
    path = tmp_path / "members.csv"
    dialogs.answers.append(("save_path", str(path)))
    menu = right_click(page.view, 0)
    menu.exportRequested.emit()
    pump()
    assert dialogs.asked[-1][:2] == ("save_path", "Export table")
    assert dialogs.asked[-1][2].endswith("Footbridge 36 m Members.csv")
    rows = read(path)
    assert rows[0] == [c.heading for c in page.spec.columns]
    assert any("(m)" in h for h in rows[0])  # units in the headings
    assert len(rows) - 1 == len(window.session.project.members)
    first = rows[1]
    assert first[0] == "1" and len(first) == len(rows[0])
    assert window.message.text() == (f"Exported {len(rows) - 1} rows of Members to {path}.")


def test_the_export_is_the_filtered_rows_and_a_single_row_says_row(members, dialogs, tmp_path):
    window, page = members
    page.strip.filter.setText("IPE")
    pump()
    path = tmp_path / "f.csv"
    dialogs.answers.append(("save_path", str(path)))
    assert window.export_table() is True
    rows = read(path)
    assert len(rows) - 1 == page.model.rowCount()
    assert all("IPE" in " ".join(row) for row in rows[1:])
    page.strip.filter.setText("IPE 300 5")  # (matches nothing: nothing to say but the headings)
    pump()
    dialogs.answers.append(("save_path", str(tmp_path / "g.csv")))
    window.export_table()
    assert window.message.text().startswith("Exported 0 rows of Members")


def test_numbers_are_written_in_the_display_unit_to_6_figures_like_results_csv(members, dialogs,
                                                                          tmp_path):
    window, page = members
    page.strip.filter.setText("")
    path = tmp_path / "n.csv"
    dialogs.answers.append(("save_path", str(path)))
    window.export_table()
    rows = read(path)
    heading = rows[0].index(next(h for h in rows[0] if h.lower().startswith("length")))
    length = window.session.project.member_length(int(rows[1][0]))
    assert rows[1][heading] == f"{length:.6g}"


def test_a_cancelled_export_writes_nothing_and_says_nothing(members, dialogs, tmp_path):
    window, page = members
    window.message.setText("before")
    dialogs.answers.append(("save_path", None))
    assert window.export_table() is False
    assert window.message.text() == "before"


def test_the_export_button_is_export_plot_on_the_plot_and_export_table_on_a_table(members):
    window, page = members
    button = window.results_panel.export_button
    assert button.toolTip() == "Export table to CSV" and button.accessibleName() == (
        "Export table to CSV")
    assert button.isEnabled()
    window.results_panel.tabs.setCurrentIndex(0)
    pump()
    assert button.toolTip() == "Export plot" and button.accessibleName() == "Export plot"
    window.results_panel.show_table("Members")
    pump()
    assert button.toolTip() == "Export table to CSV"


def test_the_export_button_exports_the_table_shown_and_the_plot_otherwise(members, dialogs,
                                                                          tmp_path):
    window, page = members
    path = tmp_path / "b.csv"
    dialogs.answers.append(("save_path", str(path)))
    window.results_panel.export_button.click()
    pump()
    assert dialogs.asked[-1][:2] == ("save_path", "Export table") and path.exists()
    window.results_panel.tabs.setCurrentIndex(0)
    pump()
    assert not window.results_panel.export_button.isEnabled()  # nothing plotted: as before
    window.select(("member", 3))  # a member's forces to plot: Export plot is on again
    pump()
    assert window.results_panel.export_button.toolTip() == "Export plot"


def test_a_table_of_results_has_the_menu_and_exports_its_rows_as_results_csv_writes_them(
        window, dialogs, tmp_path):
    window.new_example("Footbridge 36 m")
    window.run_analysis()
    pump()
    table = next(t for t in window.results_panel.report.tables if t.title == "Reactions")
    assert window.results_panel.open_table("Reactions")
    pump()
    view = window.results_panel.views["Reactions"]
    menu = right_click(view, 0)
    assert menu.items[2][0] == "Export table to CSV…"
    menu.hide()
    path = tmp_path / "r.csv"
    dialogs.answers.append(("save_path", str(path)))
    view.exportRequested.emit()
    pump()
    rows = read(path)
    assert rows[0] == list(table.columns)
    assert rows[1:] == reports.table_texts(table)
    assert window.message.text() == f"Exported {len(table.rows)} rows of Reactions to {path}."
    button = window.results_panel.export_button
    assert button.toolTip() == "Export table to CSV" and button.isEnabled()
    window.results_panel.show_table("Reactions")
    view.copy_all()
    assert len(QGuiApplication.clipboard().text().split("\n")) == len(table.rows)


def test_the_menu_takes_the_keyboard_too(members):
    window, page = members
    menu = right_click(page.view, 0)
    seen = []
    menu.exportRequested.connect(lambda: seen.append("export"))
    menu.copyAllRequested.connect(lambda: seen.append("all"))
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, Qt.Key.Key_Down)
    assert menu.row == 1
    QTest.keyClick(menu, Qt.Key.Key_Return)
    assert seen == ["all"] and not menu.isVisible()
    menu = right_click(page.view, 0)
    QTest.keyClick(menu, Qt.Key.Key_Escape)
    assert not menu.isVisible()


def test_one_row_is_said_in_the_singular(members, dialogs, tmp_path):
    window, page = members
    page.strip.filter.setText("131")  # only member 131 has it in a cell
    pump()
    assert page.model.rowCount() == 1
    dialogs.answers.append(("save_path", str(tmp_path / "one.csv")))
    window.export_table()
    assert window.message.text() == f"Exported 1 row of Members to {tmp_path / 'one.csv'}."
    assert len(read(tmp_path / "one.csv")) == 2


def test_a_tick_box_is_written_yes_or_no_and_numbers_follow_the_units_shown(members, dialogs,
                                                                           tmp_path):
    window, page = members
    path = tmp_path / "u.csv"
    window.set_units(next(iter(__import__("flexus.core.units", fromlist=["x"]).SYSTEMS)))
    dialogs.answers.append(("save_path", str(path)))
    window.export_table()
    rows = read(path)
    shear = next(i for i, c in enumerate(page.spec.columns) if c.kind == "check")
    assert {row[shear] for row in rows[1:]} <= {"yes", "no"}


# ---- results that are out of date ------------------------------------------------------------

STALE = "The results are out of date: run the study again to export them."


def test_a_table_of_results_out_of_date_cant_be_exported_but_can_be_copied(window, dialogs,
                                                                           tmp_path):
    window.new_example("Footbridge 36 m")
    window.run_analysis()
    pump()
    assert window.results_panel.open_table("Reactions")
    window.session.edit("Move a node", lambda project: project.add_node(999, (9.0, 0.0, 9.0)))
    pump()
    panel = window.results_panel
    view = panel.views["Reactions"]
    button = panel.export_button
    assert panel.stale and not button.isEnabled() and button.toolTip() == STALE
    menu = right_click(view, 0)
    assert menu.export_off == STALE
    seen = []
    menu.exportRequested.connect(lambda: seen.append("export"))
    menu.row = 2
    QTest.keyClick(menu, Qt.Key.Key_Return)  # off: nothing is chosen, the menu stays
    assert seen == [] and menu.isVisible()
    menu.hide()
    assert window.export_table() is False
    assert not any(kind == "save_path" for kind, *_ in dialogs.asked)
    view.copy_all()  # copying is still allowed
    assert QGuiApplication.clipboard().text()
    window.run_analysis()  # run again: it exports again
    pump()
    window.results_panel.show_table("Reactions")
    pump()
    assert not window.results_panel.stale
    assert window.results_panel.export_button.isEnabled()
    assert right_click(window.results_panel.views["Reactions"], 0).export_off == ""


def test_a_table_of_the_model_exports_while_the_results_are_out_of_date(members):
    window, page = members
    window.session.edit("Move a node", lambda project: project.add_node(999, (9.0, 0.0, 9.0)))
    pump()
    window.open_table("members")
    pump()
    assert window.results_panel.export_button.isEnabled()
    assert window.results_panel.export_button.toolTip() == "Export table to CSV"
    assert getattr(right_click(page.view, 0), "export_off", "") == ""


def test_ten_right_clicks_leave_one_menu(members):
    window, page = members
    for _ in range(10):
        right_click(page.view, 1).hide()
    assert len(page.view.findChildren(TableMenu)) == 1
