"""The Browser's keyboard, model and keeping of its groups, where U3's review found them
short: type-ahead over what shows, a large model's names and keypad *, the keyboard's row
after the filter or an update, Filter from the keyboard, the model's consistency, groups
opened again after an update, and presses on the card's margins.

Clicks and keys go to the real widgets, as in test_browser.py, whose helpers these use.
"""

from dataclasses import replace

import pytest
from PySide6.QtCore import QModelIndex, QPoint, Qt, qInstallMessageHandler
from PySide6.QtTest import QAbstractItemModelTester, QTest
from PySide6.QtWidgets import QApplication

from flexus.app import browser as listing
from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef
from flexus.gui.qt.browser import RowRole

from .edits import edit
from .runners import ManualRunner
from .test_browser import (LEFT, click, current_key, end_run, index_of, key, rect_of,
                           shown_rows, tree_of)


def big(count, sections=1):
    """A project of ``count`` nodes in a line and the members between them."""
    project = Project(title="Long")
    project.add_material("Steel", MaterialDef(E=210e9, nu=0.3, rho=7850.0))
    for n in range(sections):
        project.add_section(f"Box{n}", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    project.nodes = {n: (float(n), 0.0, 0.0) for n in range(1, count + 1)}
    project.members = {m: MemberDef(m, m + 1, f"Box{m % sections}", "Steel")
                       for m in range(1, count)}
    project.members[count] = MemberDef(count, 1, "Box0", "Steel")
    return project


@pytest.fixture
def portal(window):
    window.new_example("Portal frame (2D)")
    return window


@pytest.fixture
def manual(window):
    """The window running its analyses on a ManualRunner, which the test ends by hand."""
    window.jobs.runner = ManualRunner()
    return window


@pytest.fixture
def quick_typing():
    """A short pause between keys makes a new word: the tests wait just past it."""
    before = QApplication.keyboardInputInterval()
    QApplication.setKeyboardInputInterval(30)
    yield 60
    QApplication.setKeyboardInputInterval(before)


def type_word(tree, qtbot, word, pause):
    qtbot.wait(pause)
    QTest.keyClicks(tree, word)


# ---- type-ahead (R8) ---------------------------------------------------------------------------

def test_type_ahead_walks_the_rows_shown_after_the_keyboards_row(portal, qtbot, quick_typing):
    """R8: a letter goes to the next row whose name starts with it, below the keyboard's row
    and round, passing by the headings; the same letter again goes on to the next, and
    letters typed together make a word that is looked for from the keyboard's row."""
    window = portal
    window.run_analysis()
    tree = tree_of(window)
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    tree.setCurrentIndex(index_of(window, ("part", "Geometry")))
    seen = []
    for _ in range(7):
        type_word(tree, qtbot, "s", quick_typing)
        seen.append(current_key(window))
    assert seen == [("part", "Sections"), ("part", "Supports"), ("load", 0, 0),
                    ("study", "static"), ("result", "static", "stress"),
                    ("part", "Sections"), ("part", "Supports")]
    # From above RESULTS, "r" reaches Reactions, past the heading of that name.
    tree.setCurrentIndex(index_of(window, ("part", "Geometry")))
    type_word(tree, qtbot, "r", quick_typing)
    assert current_key(window) == ("table", "static", "Reactions")
    # A word is looked for from the row it has reached: "st" from Sections is Static.
    tree.setCurrentIndex(index_of(window, ("part", "Geometry")))
    type_word(tree, qtbot, "st", quick_typing)
    assert current_key(window) == ("study", "static")
    type_word(tree, qtbot, "STR", quick_typing)  # whatever the case
    assert current_key(window) == ("result", "static", "stress")


def test_type_ahead_passes_by_headings_and_stays_where_nothing_matches(portal, qtbot,
                                                                       quick_typing):
    """R8: the headings can't be reached by typing their names, and a word nothing starts
    with leaves the keyboard's row where it is."""
    window = portal
    tree = tree_of(window)
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    tree.setCurrentIndex(index_of(window, ("part", "Materials")))
    type_word(tree, qtbot, "studi", quick_typing)
    assert current_key(window) != ("heading", "studies")
    assert current_key(window) == ("study", "static")  # "stu" has none: "st" had Static
    type_word(tree, qtbot, "zzz", quick_typing)
    assert current_key(window) == ("study", "static")


def test_type_ahead_on_a_large_model_makes_no_rows_for_a_word_nothing_starts_with(window, qtbot,
                                                                                  quick_typing):
    """R1.4: its 20,000 members' names come from LazyRows.name, so looking down all of them
    for a letter none starts with makes none of the rows, and the Display and screen
    readers' texts of the members do not either."""
    window.session.load(big(20_000))
    tree = tree_of(window)
    tree.expand(index_of(window, ("part", "Geometry")))
    tree.expand(index_of(window, ("group", "Members")))
    members = index_of(window, ("group", "Members"))
    rows = tree.model().row_at(members).children
    assert isinstance(rows, listing.LazyRows)
    made = rows._make.cache_info().misses
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    tree.setCurrentIndex(members)
    type_word(tree, qtbot, "q", quick_typing)
    assert current_key(window) == ("group", "Members")
    model = tree.model()
    for row in (0, 1, 19_999):
        index = model.index(row, 0, members)
        for role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            assert model.data(index, role) == rows.name(rows.keys[row])
    assert model.data(model.index(2, 0, members)) == "Member 3"
    for row in range(model.rowCount(members)):
        model.data(model.index(row, 0, members), Qt.ItemDataRole.DisplayRole)
    assert rows._make.cache_info().misses - made < 20  # a few, for the sizes and the rest


# ---- keypad * ----------------------------------------------------------------------------------

def test_keypad_star_opens_the_groups_under_the_row_and_nothing_else(portal, qtbot):
    """R8: * opens the group the keyboard is on and the groups under it; the rows that are
    no groups, members and nodes, are not kept as open."""
    window = portal
    tree = tree_of(window)
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    tree.setCurrentIndex(index_of(window, ("part", "Geometry")))
    key(window, Qt.Key.Key_Asterisk, Qt.KeyboardModifier.KeypadModifier)
    for group in (("part", "Geometry"), ("group", "Nodes"), ("group", "Members")):
        assert tree.isExpanded(index_of(window, group))
    assert {k[0] for k in tree.open_keys} <= {"part", "group", "modes"}
    assert not tree.isExpanded(index_of(window, ("part", "Materials")))


def test_keypad_star_on_a_large_model_does_not_walk_its_members(window, qtbot):
    """R1.4, R8: on 20,000 members, * opens Geometry, Nodes and Members, and keeps their
    three keys, not 40,004; the rows of the members are not made to find that out."""
    window.session.load(big(20_000))
    tree = tree_of(window)
    members = index_of(window, ("group", "Members"))
    rows = tree.model().row_at(members).children
    made = rows._make.cache_info().misses
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    tree.setCurrentIndex(index_of(window, ("part", "Geometry")))
    key(window, Qt.Key.Key_Asterisk, Qt.KeyboardModifier.KeypadModifier)
    assert {("part", "Geometry"), ("group", "Nodes"), ("group", "Members")} <= tree.open_keys
    assert len(tree.open_keys) < 12, len(tree.open_keys)
    assert rows._make.cache_info().misses - made < 600  # the rows on screen, not 20,000


# ---- the keyboard's row ------------------------------------------------------------------------

def test_the_keyboards_row_is_not_left_in_a_group_closed_when_the_filter_closes(portal, qtbot):
    """R6.4: the keyboard's row, on a member the filter found, is on the nearest row shown
    above it, the group that hides it, when the filter closes: it shows, and Down goes on
    from it."""
    window = portal
    panel = window.browser_panel
    tree = tree_of(window)
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    key(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(panel.field, "member 2")
    QTest.keyClick(panel.field, Qt.Key.Key_Return)
    QTest.keyClick(panel.field, Qt.Key.Key_Tab)
    for _ in range(5):
        key(window, Qt.Key.Key_Down)
        if current_key(window) == ("member", 2):
            break
    assert current_key(window) == ("member", 2)
    key(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(panel.field, Qt.Key.Key_Escape)
    QTest.keyClick(panel.field, Qt.Key.Key_Escape)
    assert not panel.field.isVisible()
    assert current_key(window) == ("part", "Geometry")
    assert tree.visualRect(tree.currentIndex()).height() > 0
    key(window, Qt.Key.Key_Down)
    assert current_key(window) == ("part", "Materials")


def test_the_keyboards_row_leaves_a_heading_that_rows_replaced_put_it_on(portal, qtbot):
    """R8: the keyboard is on a result; the view bar shows another study's, the results are
    replaced, and the keyboard's row is not left on the RESULTS heading but on the nearest
    row it can be on, above."""
    window = portal
    window.run_analysis()
    tree = tree_of(window)
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    tree.setCurrentIndex(index_of(window, ("table", "static", "Reactions")))
    window.view.choose("Mode shapes")
    index = tree.currentIndex()
    assert index.flags() & Qt.ItemFlag.ItemIsEnabled
    assert index.data(RowRole).kind in ("study", "result", "group", "part")
    key(window, Qt.Key.Key_Up)
    assert tree.currentIndex().flags() & Qt.ItemFlag.ItemIsEnabled


# ---- Filter from the keyboard ------------------------------------------------------------------

def test_the_filter_button_closed_from_the_keyboard_keeps_the_ring(portal, qtbot):
    """R6, R8: Space on the Filter button opens the field; Space on it again closes it and
    gives the list the keyboard, with the ring, since the keyboard did it; a click of the
    mouse closes it without."""
    window = portal
    panel = window.browser_panel
    tree = tree_of(window)
    panel.filter_button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(panel.filter_button, Qt.Key.Key_Space)
    assert panel.field.isVisible() and panel.field.hasFocus()
    panel.filter_button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(panel.filter_button, Qt.Key.Key_Space)
    assert not panel.field.isVisible()
    assert tree.hasFocus() and tree.shows_ring()
    qtbot.mouseClick(panel.filter_button, LEFT)
    assert panel.field.isVisible()
    qtbot.mouseClick(panel.filter_button, LEFT)
    assert not panel.field.isVisible()
    assert tree.hasFocus() and not tree.shows_ring()
    # A press that was the mouse's does not make the next Space the mouse's.
    qtbot.mouseClick(panel.filter_button, LEFT)
    panel.filter_button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(panel.filter_button, Qt.Key.Key_Space)
    assert tree.shows_ring()


def test_a_press_on_the_cards_padding_or_the_fields_margin_hides_the_ring(portal, qtbot):
    """R8: the pointer is in use after a press anywhere in the Browser's card: on its padding
    left of the list, or the margin round the filter's field."""
    window = portal
    panel = window.browser_panel
    tree = tree_of(window)
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    key(window, Qt.Key.Key_Down)
    assert tree.shows_ring()
    where = tree.mapTo(window.browser, tree.rect().topLeft()) + tree.rect().topLeft()
    where.setX(1)
    QTest.mouseClick(window.browser, LEFT, pos=where)
    assert not tree.shows_ring()
    panel.open_filter()
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    key(window, Qt.Key.Key_Down)
    assert tree.shows_ring()
    QTest.mouseClick(panel.field_row, LEFT, pos=QPoint(2, 1))
    assert not tree.shows_ring()
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    key(window, Qt.Key.Key_Down)
    QTest.mouseClick(panel.field, LEFT, pos=QPoint(40, 6))
    assert not tree.shows_ring()


# ---- the model ---------------------------------------------------------------------------------

def test_the_model_is_consistent_through_every_kind_of_change(portal, manual, qtbot):
    """Qt's own checks of a model (QAbstractItemModelTester), through study switches,
    results that change shape, a run's messages, the filter on and off, and groups opened
    and closed: none fails, so each signal leaves the model telling the same of itself."""
    window = portal
    tree = tree_of(window)
    failures = []
    previous = qInstallMessageHandler(lambda _mode, _context, text: failures.append(text))
    try:
        tester = QAbstractItemModelTester(
            tree.model(), QAbstractItemModelTester.FailureReportingMode.Warning)
        window.run_analysis()
        handle = window.jobs.runner.jobs[-1][0]
        handle.progress = (0.5, "Natural frequencies: solving")
        window.jobs.poll()
        end_run(window)
        for study in ("modal", "buckling", "static", "modal"):
            click(qtbot, window, ("study", study))
        tree.expand(index_of(window, ("modes", "modal")))
        for group in (("part", "Geometry"), ("group", "Members"), ("part", "Sections")):
            tree.expand(index_of(window, group))
            tree.collapse(index_of(window, group))
        window.browser_panel.open_filter()
        for text in ("mode", "member 2", "zzz", "static", ""):
            window.browser_panel.field.setText(text)
            window.browser_panel.field.apply_now()
            window.browser_panel.show_studies(tuple(tree.model().study_rows[:2]))
            window.browser_panel.show_studies(tree.model().study_rows)
        window.browser_panel.close_filter()
        edit(window)
        window.browser_panel.collapse_all()
        window.dialogs.answers.append(("ask_save", "discard"))
        window.new_example("3D frame")
        assert tester is not None
        assert tree.model().index(tree.model().rowCount(), 0) == QModelIndex()
    finally:
        qInstallMessageHandler(previous)
    assert not [text for text in failures if "FAIL" in text or "Model" in text], failures


# ---- groups put in anew ------------------------------------------------------------------------

def test_a_results_group_opened_comes_back_open_after_a_study_switch(portal, qtbot):
    """R4, R2: Modal's mode shapes opened, the study switched to Static and back: the group
    is open as it was, kept as the person's, and stays so after the filter has come and
    gone."""
    window = portal
    window.run_analysis()
    tree = tree_of(window)
    click(qtbot, window, ("study", "modal"))
    click(qtbot, window, ("modes", "modal"))
    modes = ("modes", "modal")
    assert tree.isExpanded(index_of(window, modes)) and modes in tree.open_keys
    click(qtbot, window, ("study", "static"))
    click(qtbot, window, ("study", "modal"))
    assert tree.isExpanded(index_of(window, modes))
    edit(window)
    window.run_analysis()
    assert tree.isExpanded(index_of(window, modes))


def test_a_group_the_filter_opened_stays_open_when_rows_are_replaced(portal, qtbot):
    """R6.3: the filter on "mode 2" has opened the mode shapes' group under RESULTS; the
    rows replaced, with one more under it, the group is open still; one the person
    closed while the filter stood stays closed."""
    window = portal
    window.run_analysis()
    panel = window.browser_panel
    tree = tree_of(window)
    model = tree.model()
    click(qtbot, window, ("study", "modal"))
    panel.open_filter()
    panel.field.setText("mode 2")
    panel.field.apply_now()
    modes = ("modes", "modal")
    assert tree.isExpanded(index_of(window, modes))
    rows = model.result_rows
    group = next(row for row in rows if row.key == modes)
    more = replace(group, children=(*group.children, replace(group.children[1],
                                                             key=("mode", "modal", 99))))
    fewer = tuple(more if row is group else row for row in rows)
    panel.show_results(model.results_title, fewer)
    assert shown_rows(window) == ["Results", "Modes 1–6", "Mode 2", "Mode 2"]
    assert tree.isExpanded(index_of(window, modes))
    panel.show_results(model.results_title, rows)
    assert tree.isExpanded(index_of(window, modes))
    tree.collapse(index_of(window, modes))
    panel.show_results(model.results_title, fewer)
    assert not tree.isExpanded(index_of(window, modes))
    panel.close_filter()


# ---- a pick in the 3D view ---------------------------------------------------------------------

def test_a_pick_in_the_3d_view_scrolls_its_row_into_view_and_a_click_does_not(window, qtbot):
    """R3.4, D5: with the members open in a long list, a pick of one far down scrolls it
    into view, and one hidden by a closed group scrolls nothing and opens nothing; a click
    on the model's own row, or any other selection, leaves the scroll where it is."""
    window.session.load(big(300))
    window.resize(window.width(), 640)
    tree = tree_of(window)
    for group in (("part", "Geometry"), ("group", "Members")):
        tree.expand(index_of(window, group))
    qtbot.waitUntil(lambda: tree.verticalScrollBar().maximum() > 0, timeout=2000)
    bar = tree.verticalScrollBar()
    bar.setValue(0)
    window.select(("member", 250))  # not a pick: nothing scrolls
    qtbot.wait(20)
    assert bar.value() == 0
    window.view.viewport.picked.emit(("member", 250))
    qtbot.wait(20)
    assert bar.value() > 0
    rect = rect_of(window, ("member", 250))
    assert 0 <= rect.top() and rect.bottom() <= tree.viewport().height()
    tree.collapse(index_of(window, ("group", "Members")))
    bar.setValue(0)
    window.view.viewport.picked.emit(("member", 100))
    qtbot.wait(20)
    assert bar.value() == 0
    assert not tree.isExpanded(index_of(window, ("group", "Members")))


# ---- a new project -----------------------------------------------------------------------------

def test_a_new_or_opened_project_makes_static_current(portal, qtbot, dialogs, tmp_path):
    """R4.2: whatever study was current, a new example or an opened file starts at Static,
    its row the current one."""
    window = portal
    window.run_analysis()
    path = tmp_path / "frame.json"
    dialogs.answers.append(("save_path", str(path)))
    assert window.save()
    for action in (lambda: window.new_example("3D frame"), lambda: window.open(path)):
        click(qtbot, window, ("study", "modal"))
        assert window.current_study == "modal"
        action()
        assert window.current_study == "static"
        current = [r.key for r in tree_of(window).model().top if r.kind == "study" and r.current]
        assert current == [("study", "static")]
