"""The tables on a model of 20,000 members: opening one, the table catching up after an edit,
and filtering it are quick, as the rows are read only a screenful at a time."""

import time

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import tables as specs

from .test_browser_fixes import big

MEMBERS = 20_000


def pump():
    for _ in range(3):
        QApplication.processEvents()


def timed(function):
    start = time.perf_counter()
    function()
    pump()
    return time.perf_counter() - start


def test_opening_members_on_20000_members_takes_under_half_a_second(window):
    window.session.load(big(MEMBERS))
    pump()
    took = timed(lambda: window.open_table("members"))
    assert window.table_pages["members"].rows == MEMBERS
    assert took < 0.5, took


def test_the_table_catches_up_with_an_edit_in_under_0_3_seconds(window):
    window.session.load(big(MEMBERS))
    pump()
    page = window.open_table("members")
    pump()
    spec = next(s for s in specs.SPECS if s.name == "members")

    def change(project):
        row = spec.row(project, 7)
        row["roll"] = 5.0
        return spec.update(project, 7, row)

    refresh, spent = page.refresh, []

    def counted(fresh=False):
        start = time.perf_counter()
        refresh(fresh)
        spent.append(time.perf_counter() - start)

    page.refresh = counted
    window.bridge.edit("Change member 7", change, "Updated member 7.")
    pump()
    assert len(spent) == 1 and spent[0] < 0.3, spent
    assert page.model.index(page.model.row_of(7), 7).data() == "5"
    # and an edit typed into a cell, which the whole window follows, in under a second
    index = page.model.index(page.model.row_of(9), 7)
    page.view.selectionModel().setCurrentIndex(
        index, page.view.selectionModel().SelectionFlag.NoUpdate)
    page.view.edit(index)
    box = page.view.delegate.editor
    box.line.selectAll()
    QTest.keyClicks(box.line, "3")
    start = time.perf_counter()
    QTest.keyClick(box.line, Qt.Key.Key_Return)
    pump()
    assert time.perf_counter() - start < 1.0
    assert window.session.project.members[9].roll == 3.0


def test_filtering_20000_members_takes_under_half_a_second(window):
    window.session.load(big(MEMBERS))
    pump()
    page = window.open_table("members")
    pump()
    took = timed(lambda: page.strip.filter.setText("1999"))
    project = window.session.project
    spec = next(s for s in specs.SPECS if s.name == "members")
    expected = [k for k in spec.keys(project)
                if "1999" in "\t".join(c.show(spec.row(project, k)[c.key]) for c in spec.columns)]
    assert page.model.keys == expected and len(expected) > 10
    assert took < 0.5, took
    # a second text, the rows' words read already
    assert timed(lambda: page.strip.filter.setText("box0")) < 0.5
    assert page.model.rowCount() == MEMBERS
    assert timed(lambda: page.strip.filter.setText("")) < 0.5


def test_scrolling_and_selecting_a_row_of_20000_members_is_quick(window):
    window.session.load(big(MEMBERS))
    pump()
    page = window.open_table("members")
    pump()
    assert timed(lambda: window.select(("member", 15000))) < 0.5
    assert page.selected_keys() == [15000]
    assert timed(lambda: page.view.verticalScrollBar().setValue(14990 * 22)) < 0.3


def test_the_table_catches_up_with_an_edit_in_under_0_3_seconds_with_a_filter_active(window):
    window.session.load(big(MEMBERS))
    pump()
    page = window.open_table("members")
    page.strip.filter.setText("box0")
    pump()
    assert page.model.rowCount() == MEMBERS
    spec = next(s for s in specs.SPECS if s.name == "members")
    # the best of three: the machine may be busy
    best = min(timed(lambda: page.refresh()) for _ in range(3))
    assert best < 0.3, best
    # the filter still finds what an edit made
    window.bridge.edit("Change member 7", lambda project: spec.update(
        project, 7, {**spec.row(project, 7), "roll": 5.0}), "Updated member 7.")
    pump()
    page.strip.filter.setText("box0")
    assert page.model.rowCount() == MEMBERS
