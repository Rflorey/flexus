"""The Browser's behaviour (flexus.gui.qt.browser, U3 spec §4): the model tree and its
groups, the selection it shares with the 3D view, Properties and the status bar, load cases and
combinations, today's analysis as three studies through a run, the current study's results,
Filter, Collapse all, the keyboard, the mouse, tooltips and screen readers.

Clicks and keys go to the real widgets, at the rows' places; what is drawn is read from the
screen (pictures.on_screen), so a row changed but not drawn again fails. Each test's
docstring names the spec's ids.
"""

import math
import time
from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QAccessible, QGuiApplication, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import templates
from flexus.app import views as rules
from flexus.app.browser import part_counts
from flexus.app.jobs import JobEvent
from flexus.core.model.project import MaterialDef, MemberDef, Project, ProjectError, SectionDef
from flexus.gui.qt.browser import RowRole, SelectedRole
from test_load_cases import with_combinations

from .allresults import all_results
from .edits import edit, edit_model
from .pictures import apart, at, near, on_screen, pixel
from .runners import ManualRunner

LEFT = Qt.MouseButton.LeftButton


# ---- helpers ----------------------------------------------------------------------------------

def tree_of(window):
    return window.browser_panel.tree


def index_of(window, key):
    index = tree_of(window).model().index_of(key)
    assert index.isValid(), key
    return index


def rect_of(window, key):
    return tree_of(window).visualRect(index_of(window, key))


def click(qtbot, window, key, x=None, double=False):
    """Click the row ``key`` at ``x`` px into it (its middle by default), as a person would."""
    rect = rect_of(window, key)
    where = QPoint(rect.center().x() if x is None else x, rect.center().y())
    viewport = tree_of(window).viewport()
    if double:
        # As a platform sends a double-click: press, release, then a press that is also a
        # double-click, and its release. (QTest's mouseDClick sends the double-click alone.)
        qtbot.mouseClick(viewport, LEFT, pos=where)
        qtbot.mousePress(viewport, LEFT, pos=where)
        qtbot.mouseDClick(viewport, LEFT, pos=where)
        qtbot.mouseRelease(viewport, LEFT, pos=where)
    else:
        qtbot.mouseClick(viewport, LEFT, pos=where)


def key(window, which, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(tree_of(window), which, modifier)


def point(window, key):
    """Move the pointer onto the row ``key``, as the platform tells the list (QTest maps a
    place to a window offscreen otherwise than Qt does, a row or so off at times)."""
    viewport = tree_of(window).viewport()
    where = rect_of(window, key).center()
    QApplication.sendEvent(viewport, QMouseEvent(
        QEvent.Type.MouseMove, QPointF(where), QPointF(viewport.mapToGlobal(where)),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))


def shown_rows(window):
    """The labels of the rows the list shows, in order, as the view lays them out."""
    tree = tree_of(window)
    labels, index = [], tree.model().index(0, 0)
    while index.isValid():
        labels.append(index.data(RowRole).label)
        index = tree.indexBelow(index)
    return labels


def current_key(window):
    index = tree_of(window).currentIndex()
    return index.data(RowRole).key if index.isValid() else None


def row_pixel(window, key, x, y, image=None):
    """The colour on screen at (x, y) px into the row ``key``."""
    tree = tree_of(window)
    rect = rect_of(window, key)
    corner = tree.viewport().mapTo(window, rect.topLeft())
    image = on_screen(window) if image is None else image
    return pixel(image, corner.x() + x, corner.y() + y)


def farthest_in_row(window, key, box, image=None):
    """The colour in the box (x, y, width, height) of the row ``key`` farthest from the
    colour at its left edge's middle, its background: the strongest ink there."""
    image = on_screen(window) if image is None else image
    x, y, w, h = box
    behind = row_pixel(window, key, 1, rect_of(window, key).height() // 2, image)
    found = [row_pixel(window, key, i, j, image) for i in range(x, x + w)
             for j in range(y, y + h)]
    return max(found, key=lambda colour: apart(colour, behind)), behind


def mark_box(window, key):
    """The right-hand end of the row ``key``, where its mark (a check or Run's play) is drawn:
    the row scrolled into view and measured now, as a run's results can make the list
    scroll and move a study out of sight (at CI's window size on Linux, whose window parts
    are taller), and the whole last 30 px, so the box holds the mark however the row's
    height and width round."""
    tree_of(window).scrollTo(index_of(window, key))
    rect = rect_of(window, key)
    return rect.width() - 32, 1, 30, rect.height() - 2


def highlights(window):
    return [call for call in window.view.viewport.calls if call[0] == "highlight"]


def selected_keys(window):
    """The keys of the rows the model draws selected, of those made so far."""
    model = tree_of(window).model()
    found = []

    def walk(parent):
        for row in range(model.rowCount(parent)):
            index = model.index(row, 0, parent)
            if index.data(SelectedRole):
                found.append(index.data(RowRole).key)
            if tree_of(window).isExpanded(index):
                walk(index)

    from PySide6.QtCore import QModelIndex
    walk(QModelIndex())
    return found


@pytest.fixture
def portal(window):
    window.new_example("Portal frame (2D)")
    return window


@pytest.fixture
def manual(window):
    """The window running its analyses on a ManualRunner, which leaves each running until
    the test ends it."""
    window.jobs.runner = ManualRunner()
    return window


def end_run(window, kind="done", **event):
    """End the analysis that runs: done with its own outcome, unless given another."""
    handle, fn, args = window.jobs.runner.jobs[-1]
    if kind == "done" and "result" not in event:
        event["result"] = fn(*args)
    handle.ended.append(JobEvent(kind, **event))
    window.jobs.poll()


# ---- the model tree --------------------------------------------------------------------------

def test_the_browser_lists_the_projects_parts_with_their_counts(window):
    """B1, R1, D4: the parts in the mockups' order with U2's counts, but Loads counts
    Self-weight: the portal frame "3 loads", the 3D frame "4 loads" (U2: 2 and 3)."""
    window.new_example("Portal frame (2D)")
    assert window.browser_panel.counts() == {
        "Geometry": "3 members · 4 nodes", "Materials": "Steel", "Sections": "2",
        "Supports": "2", "Connections": "0 releases", "Loads": "3 loads", "Design": "no code"}
    assert shown_rows(window)[:13] == [
        "Geometry", "Materials", "Sections", "HEB 200", "IPE 300", "Supports", "Connections",
        "Loads", "Self-weight", "Node 2", "Member 2", "Design", "Studies"]
    window.new_example("3D frame")
    assert window.browser_panel.counts() == {
        "Geometry": "8 members · 8 nodes", "Materials": "Steel", "Sections": "2",
        "Supports": "4", "Connections": "0 releases", "Loads": "4 loads", "Design": "no code"}
    for name in templates.EXAMPLES:
        window.new_example(name)
        assert window.browser_panel.counts() == part_counts(window.session.project)


def test_a_click_anywhere_on_a_group_opens_and_closes_it(portal, qtbot):
    """B2, R2.1, R2.3: on the chevron, the name or the count; a double-click opens once;
    the rows under it then come at the next places; nothing else changes."""
    window = portal
    tree = tree_of(window)
    geometry = ("part", "Geometry")
    below = rect_of(window, ("part", "Materials")).top()
    for x in (8, 60, tree.viewport().width() - 20):
        click(qtbot, window, geometry, x)
        assert tree.isExpanded(index_of(window, geometry))
        assert rect_of(window, ("group", "Nodes")).top() == below
        assert shown_rows(window)[:4] == ["Geometry", "Nodes", "Members", "Materials"]
        click(qtbot, window, geometry, x)
        assert not tree.isExpanded(index_of(window, geometry))
        assert rect_of(window, ("part", "Materials")).top() == below
    click(qtbot, window, geometry, 60, double=True)
    assert tree.isExpanded(index_of(window, geometry))
    click(qtbot, window, geometry, 60, double=True)
    assert not tree.isExpanded(index_of(window, geometry))
    assert window.selection is None and window.current_study == 1


def test_a_press_that_leaves_its_row_does_nothing(portal, qtbot):
    """R9: a click acts on release, on the row pressed."""
    window = portal
    tree = tree_of(window)
    start = rect_of(window, ("part", "Geometry")).center()
    end = rect_of(window, ("part", "Materials")).center()
    qtbot.mousePress(tree.viewport(), LEFT, pos=start)
    qtbot.mouseRelease(tree.viewport(), LEFT, pos=end)
    assert not tree.isExpanded(index_of(window, ("part", "Geometry")))
    assert not tree.isExpanded(index_of(window, ("part", "Materials")))
    qtbot.mouseClick(tree.viewport(), Qt.MouseButton.RightButton, pos=start)
    assert not tree.isExpanded(index_of(window, ("part", "Geometry")))


def test_the_keyboard_opens_closes_and_walks_into_groups(portal, qtbot):
    """B3, R2.2, R8: → opens a group then goes in; ← goes out then closes; Space and Enter
    open and close; Home and End; PageDown."""
    window = portal
    tree = tree_of(window)
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    assert current_key(window) == ("part", "Geometry")
    geometry = index_of(window, ("part", "Geometry"))
    key(window, Qt.Key.Key_Right)
    assert tree.isExpanded(geometry) and current_key(window) == ("part", "Geometry")
    key(window, Qt.Key.Key_Right)
    assert current_key(window) == ("group", "Nodes")
    key(window, Qt.Key.Key_Left)
    assert current_key(window) == ("part", "Geometry")
    key(window, Qt.Key.Key_Left)
    assert not tree.isExpanded(geometry)
    for which in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
        key(window, which)
        assert tree.isExpanded(geometry)
        key(window, which)
        assert not tree.isExpanded(geometry)
    key(window, Qt.Key.Key_End)
    assert current_key(window)[0] == "result" or current_key(window) == ("note", "results") \
        or current_key(window)[0] == "study"
    key(window, Qt.Key.Key_Home)
    assert current_key(window) == ("part", "Geometry")
    key(window, Qt.Key.Key_PageDown)
    assert current_key(window) != ("part", "Geometry")


def test_clicking_a_member_selects_it_everywhere(portal, qtbot):
    """B4, R3.3, R3.5: the 3D view marks it, once; Properties heads it; the status bar
    counts it; and its row is drawn in the soft accent, on screen."""
    window = portal
    window.browser_panel.tree.expand(index_of(window, ("part", "Geometry")))
    window.browser_panel.tree.expand(index_of(window, ("group", "Members")))
    before = len(highlights(window))
    click(qtbot, window, ("member", 2))
    assert window.selection == ("member", 2)
    assert highlights(window)[before:] == [("highlight", "member", 2)]
    assert window.view.selection == ("member", 2)
    panel = window.properties_panel
    assert (panel.title.text(), panel.subtitle.text()) == ("Member 2",
                                                           "Node 2 to 3 · 6 m · IPE 300")
    assert panel.tile.icon == "member"
    assert window.selected.isVisible() and window.selected.text() == "1 member selected"
    look = window.look
    assert near(row_pixel(window, ("member", 2), 4, 4), look.color("accentSoft"), 0)
    # Under Loads too, which is open: member 2 carries a load (R3.2).
    assert selected_keys(window) == [("member", 2), ("load", 2, (1, 2))]
    click(qtbot, window, ("member", 3))
    assert highlights(window)[-1] == ("highlight", "member", 3)
    assert not near(row_pixel(window, ("member", 2), 4, 4), look.color("accentSoft"))
    assert selected_keys(window) == [("member", 3)]


def test_a_pick_in_the_3d_view_marks_its_rows_and_opens_nothing(portal, qtbot):
    """B5, R3.2, R3.4, D5: Geometry stays closed; once it is open, node 1's rows under Nodes
    and Supports are drawn selected, and a pick whose row is below what shows is scrolled
    into view."""
    window = portal
    tree = tree_of(window)
    before = len(highlights(window))
    window.view.viewport.picked.emit(("node", 1))
    assert window.selection == ("node", 1)
    assert highlights(window)[before:] == [("highlight", "node", 1)]  # once: the view's own
    assert not tree.isExpanded(index_of(window, ("part", "Geometry")))
    assert not tree.isExpanded(index_of(window, ("part", "Supports")))
    for group in (("part", "Geometry"), ("group", "Nodes"), ("part", "Supports")):
        tree.expand(index_of(window, group))
    assert selected_keys(window) == [("node", 1), ("support", 1)]
    look = window.look
    for row in (("node", 1), ("support", 1)):
        assert near(row_pixel(window, row, 4, 4), look.color("accentSoft"), 0)
    # A long list: the picked row, out of sight, is scrolled into view.
    window.resize(window.width(), 640)
    qtbot.waitUntil(lambda: tree.verticalScrollBar().maximum() > 0, timeout=2000)
    tree.verticalScrollBar().setValue(0)
    window.view.viewport.picked.emit(("node", 4))
    qtbot.wait(20)
    rect = rect_of(window, ("node", 4))
    assert 0 <= rect.top() and rect.bottom() <= tree.viewport().height()


def test_a_section_or_material_selects_its_members(portal, qtbot):
    """B6, R3.5, R3.6: HEB 200 marks members 1 and 3 in the 3D view, heads Properties and
    counts two members; Steel all three; Self-weight marks nothing and counts nothing."""
    window = portal
    click(qtbot, window, ("section", "HEB 200"))
    assert highlights(window)[-1] == ("highlight", "members", (1, 3))
    panel = window.properties_panel
    assert (panel.title.text(), panel.subtitle.text()) == (
        "HEB 200", "Section · HEB 200 · 2 members")
    assert panel.tile.icon == "section"
    assert window.selected.text() == "2 members selected" and window.selected.isVisible()
    assert panel.section("results") is None  # no results yet
    tree_of(window).expand(index_of(window, ("part", "Materials")))
    click(qtbot, window, ("material", "Steel"))
    assert highlights(window)[-1] == ("highlight", "members", (1, 2, 3))
    assert (panel.title.text(), panel.subtitle.text()) == (
        "Steel", "Material · E 200 GPa · 3 members")
    assert window.selected.text() == "3 members selected"
    click(qtbot, window, ("load", 0, (1, 0)))
    assert window.selection == ("self_weight", None)
    assert highlights(window)[-1] == ("highlight", None, None)
    assert not window.selected.isVisible()
    assert (panel.title.text(), panel.subtitle.text()) == (
        "Self-weight", "Gravity on every member, downwards (−Z)")
    assert panel.tile.icon == "weight" and panel.title.isVisible()


def test_escape_a_click_below_the_rows_and_a_new_project_clear_the_selection(portal, qtbot):
    """B7, R3.7."""
    window = portal
    tree = tree_of(window)
    for clear in ("escape", "below", "new"):
        click(qtbot, window, ("section", "IPE 300"))
        assert window.selection == ("section", "IPE 300")
        if clear == "escape":
            key(window, Qt.Key.Key_Escape)
        elif clear == "below":
            qtbot.mouseClick(tree.viewport(), LEFT,
                             pos=QPoint(40, tree.viewport().height() - 4))
        else:
            window.new_example("Portal frame (2D)")
        assert window.selection is None, clear
        assert window.view.selection is None and not window.selected.isVisible()
        assert window.properties_panel.picked is None
        assert selected_keys(window) == []


def test_the_selection_survives_an_edit_where_it_still_exists(portal, qtbot):
    """B8, R3.7: kept, and not marked a second time in the 3D view, which an edit's redraw
    marks itself; a member gone after an edit is cleared."""
    window = portal
    calls = window.view.viewport.calls
    click(qtbot, window, ("section", "IPE 300"))
    before = len(calls)
    edit_model(window)
    assert window.selection == ("section", "IPE 300")
    assert window.properties_panel.title.text() == "IPE 300"
    # The redraw draws the model and marks the selection, once: the window adds no mark.
    assert [call[0] for call in calls[before:]] == ["show_model", "highlight"]
    assert calls[-1] == ("highlight", "members", (2,))
    assert selected_keys(window) == [("section", "IPE 300")]
    window.view.viewport.picked.emit(("member", 2))
    assert highlights(window)[-1] == ("highlight", "member", 2)
    before = len(calls)
    edit_model(window)
    assert window.selection == ("member", 2)
    assert [call[0] for call in calls[before:]] == ["show_model", "highlight"]

    def drop_member(project):
        project.delete_member(2)

    window.bridge.edit("Delete member 2", drop_member, "Deleted.")
    assert window.selection is None and highlights(window)[-1] == ("highlight", None, None)
    assert not window.selected.isVisible()


def test_choosing_a_result_keeps_the_selection(portal, qtbot):
    """B9, R3.8: a member selected and Modal current are both drawn in the soft accent, as
    in the Multibody mockup, and choosing a result of a study changes neither."""
    window = portal
    window.run_all()
    tree = tree_of(window)
    tree.expand(index_of(window, ("part", "Geometry")))
    tree.expand(index_of(window, ("group", "Members")))
    window.choose_study(2)
    click(qtbot, window, ("member", 1))
    assert window.current_study == 2 and window.selection == ("member", 1)
    soft = window.look.color("accentSoft")
    tree.scrollTo(index_of(window, ("study", 2)))  # below what shows with Geometry open
    image = on_screen(window)
    assert near(row_pixel(window, ("member", 1), 4, 4, image), soft, 0)
    assert near(row_pixel(window, ("study", 2), 4, 4, image), soft, 0)
    click(qtbot, window, ("table", 2, "Natural frequencies"))
    assert window.selection == ("member", 1) and window.current_study == 2


def test_choosing_a_study_makes_it_current_and_replaces_the_selection(portal, qtbot):
    """U5b: a study row is selected as well as made current (Properties lists its Analysis),
    so it takes the selection from the member; choosing a member again selects that."""
    window = portal
    window.run_all()
    tree = tree_of(window)
    tree.expand(index_of(window, ("part", "Geometry")))
    tree.expand(index_of(window, ("group", "Members")))
    click(qtbot, window, ("member", 1))
    click(qtbot, window, ("study", 2))
    assert window.current_study == 2 and window.selection == ("study", 2)
    soft = window.look.color("accentSoft")
    tree.scrollTo(index_of(window, ("study", 2)))
    image = on_screen(window)
    assert near(row_pixel(window, ("study", 2), 4, 4, image), soft, 0)
    assert not near(row_pixel(window, ("member", 1), 4, 4, image), soft, 0)
    click(qtbot, window, ("member", 1))
    assert window.current_study == 2 and window.selection == ("member", 1)


# ---- load cases and combinations -------------------------------------------------------------

CHEVRON = 2 + 22 + 8  # the middle of the chevron of a row one level down


@pytest.fixture
def cased(window):
    """The portal frame with three load cases, 1 its own weight, 2 a floor load and 3 a wind, and
    the combinations of EN 1990 for them, the strength ones listed."""
    window.session.load(with_combinations())
    tree_of(window).set_open({("part", "Loads"), ("part", "Combinations"),
                              ("combinations", "strength")})
    return window


def current_cases(window):
    """The load cases whose rows have the current one's dot."""
    rows = window.browser_panel.model.model_rows
    loads = next(row for row in rows if row.key == ("part", "Loads"))
    return [row.key[1] for row in loads.children if row.current]


def test_a_load_case_opens_by_its_chevron_and_is_selected_by_the_rest_of_its_row(cased, qtbot):
    tree, wind = tree_of(cased), ("case", 3)
    click(qtbot, cased, wind, CHEVRON)
    assert tree.isExpanded(index_of(cased, wind)) and cased.selection is None
    assert "Node 2" in shown_rows(cased) and current_cases(cased) == [1]
    click(qtbot, cased, wind)
    assert cased.selection == ("load_case", 3) and selected_keys(cased) == [wind]
    assert tree.isExpanded(index_of(cased, wind))  # as it was
    # It is the current one now, which new loads go into, wherever it is selected.
    assert cased.session.project.current_case == 3 and current_cases(cased) == [3]
    cased.select(("load_case", 2))
    assert cased.session.project.current_case == 2 and current_cases(cased) == [2]
    assert not cased.session.dirty and not cased.session.can_undo
    click(qtbot, cased, wind, CHEVRON)
    assert not tree.isExpanded(index_of(cased, wind))
    assert cased.selection == ("load_case", 2)


def test_the_keyboard_opens_a_load_case_and_selects_it(cased, qtbot):
    tree = tree_of(cased)
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    tree.setCurrentIndex(index_of(cased, ("case", 1)))
    key(cased, Qt.Key.Key_Down)
    key(cased, Qt.Key.Key_Down)
    assert cased.selection == ("load_case", 3) and current_cases(cased) == [3]
    key(cased, Qt.Key.Key_Right)
    assert tree.isExpanded(index_of(cased, ("case", 3)))
    key(cased, Qt.Key.Key_Down)
    assert cased.selection == ("node_load", (3, 2))
    tree.setCurrentIndex(index_of(cased, ("case", 2)))
    key(cased, Qt.Key.Key_Space)
    assert cased.selection == ("load_case", 2) and not tree.isExpanded(
        index_of(cased, ("case", 2)))


def test_a_combinations_row_is_one_line_high_and_selects_it(cased, qtbot):
    row = ("combination", 2)
    assert rect_of(cased, row).height() == rect_of(cased, ("part", "Loads")).height()
    click(qtbot, cased, row)
    assert cased.selection == row and selected_keys(cased) == [row]
    assert cased.selected.text() == "ULS-2 selected"
    assert cased.properties_panel.title.text() == "ULS-2"


def test_delete_asks_for_a_load_case_and_a_typed_combination_but_not_a_generated_one(
        cased, qtbot):
    click(qtbot, cased, ("combination", 2))
    key(cased, Qt.Key.Key_Delete)
    assert 2 not in cased.session.project.combinations and cased.dialogs.asked == []
    assert cased.message.text() == "Deleted combination ULS-2."
    cased.session.edit("x", lambda p: p.update_combination(
        1, replace(p.combinations[1], factors={1: 1.0})))
    click(qtbot, cased, ("combination", 1))
    cased.dialogs.answers.append(("confirm", True))
    key(cased, Qt.Key.Key_Delete)
    assert cased.dialogs.asked.pop()[2] == "Delete combination ULS-1?"
    click(qtbot, cased, ("case", 3))
    cased.dialogs.answers.append(("confirm", True))
    key(cased, Qt.Key.Key_Delete)
    assert "Delete load case Wind" in cased.dialogs.asked.pop()[2]
    assert list(cased.session.project.load_cases) == [1, 2] and cased.selection is None
    assert cased.session.project.current_case == 2 and current_cases(cased) == [2]


# ---- studies --------------------------------------------------------------------------------

def test_todays_analysis_is_three_studies_with_static_current(portal, qtbot):
    """B10, R4.1, R4.2, R12: their titles and icons, Static current, its state spelt on its
    second line; no Nonlinear, Transient or Multibody study."""
    window = portal
    model = tree_of(window).model()
    studies = [row for row in model.top if row.kind == "study"]
    assert [(row.label, row.icon, row.current) for row in studies] == [
        ("Static — All loads", "sStatic", True), ("Modal — 6 modes", "sModal", False),
        ("Buckling — All loads", "sBuckling", False)]
    assert studies[0].subtitle == "Not run · press Run (F5)"
    look = window.look
    assert rect_of(window, ("study", 1)).height() == look.px("rowH") + 10
    assert rect_of(window, ("study", 2)).height() == look.px("rowH")
    window.session.project.settings.modes = 8  # D1: a new modal study is named by the modes
    window.new_study("modal")  # it starts with, as the first is
    assert [row.label for row in tree_of(window).model().top if row.kind == "study"][3] == (
        "Modal — 8 modes")


def test_add_study_opens_the_menu_of_new_study(portal, qtbot):
    """+ Add study, beside STUDIES: a click, or Space from the keyboard, opens Studies ▸ New
    study's menu, whose kinds each add a study; it is off while an analysis runs."""
    window = portal
    button = tree_of(window).add_study
    assert button.isVisible() and button.menu() is window.new_study_menu
    assert button.toolTip() == window.new_study_action.toolTip()
    before = len(window.session.project.studies)
    for press in (lambda: qtbot.mouseClick(button, LEFT), lambda: button.click()):
        seen = []

        def choose(seen=seen):
            menu = QApplication.activePopupWidget()
            seen.append([a.text() for a in menu.actions()])
            menu.actions()[2].trigger()
            menu.close()

        QTimer.singleShot(50, choose)
        press()
        qtbot.waitUntil(lambda seen=seen: bool(seen), timeout=2000)
        assert seen == [["Static", "Modal", "Buckling"]]
    kinds = [study.kind for study in window.session.project.studies.values()]
    assert kinds[before:] == ["buckling", "buckling"]
    window.jobs.runner = ManualRunner()
    window.run_analysis()
    assert not button.isEnabled()
    end_run(window, "cancelled")
    assert button.isEnabled()


def test_add_study_stays_beside_studies(portal, qtbot):
    """It goes where the heading goes, as groups open, the list scrolls, the panel is sized and
    the look changes, 2 px clear of the rows' right end; the filter hides it with the heading."""
    window = portal
    tree = tree_of(window)
    button = tree.add_study

    def beside():
        qtbot.wait(10)
        heading = rect_of(window, ("heading", "studies"))
        box = button.geometry()
        return ((box.top(), box.height()) == (heading.top(), 24) and button.isVisible()
                and box.left() + box.width() == heading.width() - tree.bleed - 2)

    assert beside()
    first = button.geometry()
    window.browser_panel.reveal_row(("part", "Geometry"))
    tree.expand(tree.model().index_of(("group", "Members")))
    assert beside() and button.geometry().top() > first.top()
    window.resize(window.width(), 480)
    window.new_example("Footbridge 36 m")
    tree.set_open({("part", "Geometry"), ("group", "Nodes")})
    assert beside()
    bar = tree.verticalScrollBar()
    for value in (0, 40, bar.maximum()):
        bar.setValue(value)
        assert beside()
    for name in ("drafting", "midnight"):
        window.look_actions[name].trigger()
        assert beside()
    window.browser_panel.set_filter("IPE")
    qtbot.wait(10)
    assert not button.isVisible()
    window.browser_panel.set_filter("")
    assert beside()


def test_choosing_a_study_lists_its_results_and_shows_its_first(portal, qtbot):
    """B11, R4.2, R5.1, D12: the RESULTS heading's name, its rows, and the 3D view's first
    result: the mode shapes at the mode last shown."""
    window = portal
    window.run_all()
    model = tree_of(window).model()
    assert window.view.show == rules.DEFLECTED  # after a run, as U2
    window.choose_study(2)
    window.view.choose(rules.MODES, 2)
    window.choose_study(1)
    assert window.current_study == 1 and window.view.show == rules.DEFLECTED
    click(qtbot, window, ("study", 2))
    assert window.current_study == 2
    assert (window.view.show, window.view.modes[rules.MODES]) == (rules.MODES, 2)
    heading = next(row for row in model.top if row.key == ("heading", "results"))
    assert heading.count == "6 modes"
    results = [row.label for row in model.top[model.top.index(heading) + 1:]]
    assert results == ["Modes 1–6", "Natural frequencies"]
    assert model.top[-2].subtitle.startswith("current: 3, f = ")
    click(qtbot, window, ("study", 3))
    assert window.view.show == rules.BUCKLING
    assert [row.label for row in model.top][-2:] == ["Buckling modes 1–3", "Load factors"]
    click(qtbot, window, ("study", 1))
    assert window.view.show == rules.DEFLECTED
    assert [row.label for row in model.top][-5:] == [
        "Deflected shape", "Stress", "Displacements", "Member forces", "Reactions"]
    heading = next(row for row in model.top if row.key == ("heading", "results"))
    assert heading.count == "All loads"


def test_a_run_takes_the_studies_through_running_to_finished(portal, manual, qtbot):
    """B12, R4.3–R4.5, D2, D3, U7: a study runs on its own. While it runs, the current one's
    line follows the analysis's messages and Stop makes it "Stopping…"; the others stay as
    they were; at the end, a check in the muted colour and "Finished · 24 elements"; and a
    study that isn't current shows Run's play in the accent while it runs."""
    window = portal
    window.run_analysis()
    model = tree_of(window).model()
    studies = {row.key[1]: row for row in model.top if row.kind == "study"}
    assert {sid: row.mark for sid, row in studies.items()} == {1: "running", 2: "", 3: ""}
    assert studies[1].subtitle == "Running…"
    handle = window.jobs.runner.jobs[-1][0]
    for message in ("Static analysis: solving", "Static analysis: member forces and stresses"):
        handle.progress = (None, message)
        window.jobs.poll()
        studies = {row.key[1]: row for row in model.top if row.kind == "study"}
        assert studies[1].subtitle == f"Running · {message}"
    window.stop_analysis()
    studies = {row.key[1]: row for row in model.top if row.kind == "study"}
    assert studies[1].subtitle == "Stopping…"
    assert next(row for row in model.top if row.key == ("note", "results")).label == (
        "Running the analysis…")
    end_run(window)  # it ends, as one asked to stop may, with its results
    studies = {row.key[1]: row for row in model.top if row.kind == "study"}
    assert studies[1].subtitle == "Finished · 24 elements"
    assert [studies[sid].mark for sid in (2, 3)] == ["", ""]
    # A study that isn't current, running: the accent's play where a check would be.
    window.choose_study(2)
    window.run_analysis()
    look = window.look
    window.choose_study(1)
    ink, _ = farthest_in_row(window, ("study", 2), mark_box(window, ("study", 2)))
    assert near(ink, look.color("accent"), 24)
    end_run(window)
    click(qtbot, window, ("study", 2))
    modal = next(row for row in model.top if row.key == ("study", 2))
    assert modal.subtitle == "Finished · 6/6 modes"
    ink, behind = farthest_in_row(window, ("study", 1), mark_box(window, ("study", 1)))
    assert near(ink, look.color("muted"), apart(behind, look.color("muted")) // 3)


def test_a_skipped_study_says_why(window, qtbot):
    """B13, R4.3, R4.4: the portal frame with no density: Modal's mark a warning in the
    muted colour; current, "Skipped · natural frequencies need…"; RESULTS' note; the whole
    note in its tooltip."""
    project = templates.portal_frame()
    project.materials["Steel"].rho = 0.0
    project.self_weight = False
    window.session.load(project)
    window.run_all()
    model = tree_of(window).model()
    modal = next(row for row in model.top if row.key == ("study", 2))
    assert modal.mark == "skipped"
    rect = rect_of(window, ("study", 2))
    ink, behind = farthest_in_row(window, ("study", 2),
                                  (rect.width() - 18, (rect.height() - 12) // 2, 12, 12))
    look = window.look
    assert near(ink, look.color("muted"), apart(behind, look.color("muted")) // 3)
    click(qtbot, window, ("study", 2))
    modal = next(row for row in model.top if row.key == ("study", 2))
    assert modal.subtitle.startswith("Skipped · natural frequencies need a density")
    note = next(row for row in model.top if row.kind == "note")
    assert note.label.startswith("Skipped: natural frequencies need a density")
    tip = index_of(window, ("study", 2)).data(Qt.ItemDataRole.ToolTipRole)
    assert tip.endswith("\n\n" + all_results(window).notes[0])
    assert window.view.show == rules.MODEL  # its study has no results to show


def test_a_refused_or_failed_run_says_so(portal, manual, qtbot, dialogs):
    """B14, R4.3, R4.4: a ProjectError "Didn't run", a RuntimeError "Failed", both marks in
    the warning colour, of the study that ran and no other."""
    window = portal
    look = window.look
    for error, state, line in ((ProjectError("Add a support."), "didnt_run",
                                "Didn't run · Add a support."),
                               (RuntimeError("singular"), "failed",
                                "Failed · something went wrong in the solver")):
        window.run_analysis()
        end_run(window, "failed", error=error, details="Traceback")
        model = tree_of(window).model()
        studies = {row.key[1]: row for row in model.top if row.kind == "study"}
        assert [studies[sid].mark for sid in (1, 2, 3)] == [state, "", ""]
        assert studies[1].subtitle == line
        window.choose_study(2)  # so that the row of the study that failed isn't the current's
        rect = rect_of(window, ("study", 1))
        ink, _ = farthest_in_row(window, ("study", 1),
                                 (rect.width() - 18, (rect.height() - 12) // 2, 12, 12))
        assert near(ink, look.color("warning"), 24)
        window.choose_study(1)
    dialogs.asked.clear()


def test_an_edit_or_a_change_during_the_run_puts_the_studies_out_of_date(portal, manual,
                                                                          qtbot):
    """B15, R4.3, U7: after an edit of the model, loops for every study that had run and
    RESULTS' rows muted; a study's own settings make only its own out of date; a run whose project
    changed while it ran (U2's CHANGED) is out of date too."""
    window = portal
    for sid in (1, 2):
        window.choose_study(sid)
        window.run_analysis()
        end_run(window)
    window.choose_study(1)
    edit_model(window)
    model = tree_of(window).model()
    studies = {row.key[1]: row for row in model.top if row.kind == "study"}
    assert [studies[sid].mark for sid in (1, 2, 3)] == ["stale", "stale", ""]
    assert studies[1].subtitle == "Out of date · press Run (F5)"
    # RESULTS keeps listing the last run's results, muted, rather than a note
    results = [row for row in model.top if row.kind == "result"]
    assert results and all(row.muted for row in results)
    assert not any(row.kind == "note" for row in model.top)
    window.session.load(templates.portal_frame())
    window.run_analysis()
    window.session.mark_changed()  # the project changes while it runs
    end_run(window)
    studies = {row.key[1]: row for row in tree_of(window).model().top if row.kind == "study"}
    assert studies[1].mark == "stale"


def test_stopping_a_run_puts_the_states_back(portal, manual):
    """B16, R4.3: a study stopped is as it was before Run."""
    window = portal
    window.run_analysis()
    end_run(window)
    model = tree_of(window).model()
    before = [row for row in model.top if row.kind == "study"]
    window.run_analysis()
    assert [row.mark for row in model.top if row.kind == "study"] == ["running", "", ""]
    window.stop_analysis()
    end_run(window, "cancelled")
    assert [row for row in model.top if row.kind == "study"] == before


# ---- results ------------------------------------------------------------------------------------

def test_a_result_row_shows_it_in_the_3d_view_or_the_bottom_panel(portal, qtbot):
    """B17, R5.2: Deflected shape and Stress set the view; Mode 3 the mode shapes at mode 3
    in one drawing; Reactions the bottom panel's tab, shown first if View hid it."""
    window = portal
    window.run_all()
    viewport = window.view.viewport
    click(qtbot, window, ("result", 1, "stress"))
    assert window.view.show == rules.STRESS
    click(qtbot, window, ("result", 1, "deflected"))
    assert window.view.show == rules.DEFLECTED
    click(qtbot, window, ("study", 2))
    tree_of(window).expand(index_of(window, ("modes", 2)))
    drawn = len(viewport.calls)
    click(qtbot, window, ("mode", 2, 3))
    assert (window.view.show, window.view.modes[rules.MODES]) == (rules.MODES, 2)
    assert [call[0] for call in viewport.calls[drawn:]] == ["show_result"]  # one drawing
    assert window.stepper.index == 2 and window.stepper.noun == "mode"
    modes = next(row for row in tree_of(window).model().top if row.key == ("modes", 2))
    assert modes.subtitle.startswith("current: 3, f = ")
    window.view.choose(rules.MODEL)  # Modal stays current, its rows listed
    drawn = len(viewport.calls)
    click(qtbot, window, ("mode", 2, 2))
    assert (window.view.show, window.view.modes[rules.MODES]) == (rules.MODES, 1)
    assert [call[0] for call in viewport.calls[drawn:]] == ["show_result"]  # still one
    click(qtbot, window, ("study", 1))
    window.panel_actions["bottom"].trigger()
    assert not window.bottom.isVisible()
    click(qtbot, window, ("table", 1, "Reactions"))
    tabs = window.results_panel.tabs
    assert window.bottom.isVisible() and window.panel_actions["bottom"].isChecked()
    assert tabs.tabText(tabs.currentIndex()) == "Reactions"
    click(qtbot, window, ("table", 1, "Displacements"))
    assert tabs.tabText(tabs.currentIndex()) == "Displacements"
    # Only the study row selected something: the result rows leave the selection as it is.
    assert window.selection == ("study", 1)


def test_the_ribbon_the_stepper_and_the_browser_agree(portal, qtbot):
    """B18, R5.3: the Mode shape quantity on the ribbon (the current study's, the modal one),
    and the stepper's mode the Browser's "current: k"; Model leaves the current study; after a
    run with Modal current, a view of the model turns to the mode shapes."""
    window = portal
    window.run_all()
    window.choose_study(2)  # which shows its first result, as its ribbon quantity would
    assert window.current_study == 2 and window.view.show == rules.MODES
    assert window.view.quantity_actions[rules.MODES].isChecked()
    window.stepper.next.click()
    assert window.stepper.index == 1
    model = tree_of(window).model()
    modes = next(row for row in model.top if row.key == ("modes", 2))
    assert modes.subtitle.startswith("current: 2, f = ")
    window.view.quantity_actions[rules.MODES].trigger()  # ticked, so this turns it off
    assert window.current_study == 2 and window.view.show == rules.MODEL
    window.choose_study(1)
    window.view.choose(rules.STRESS)
    assert window.current_study == 1
    click(qtbot, window, ("study", 2))
    window.view.choose(rules.MODEL)
    window.run_analysis()
    assert window.view.show == rules.MODES and window.current_study == 2


# ---- Filter and Collapse all -------------------------------------------------------------------

def test_the_filter_shows_matches_and_escape_clears_then_closes(portal, qtbot):
    """B19, R6, D8: the button checked and the field focused; "ipe" shows Sections, opened,
    with IPE 300 only, and hides the other parts and the STUDIES heading; "zzz" the note;
    Escape clears, Escape closes, and the groups open before are open again; Ctrl+F opens it
    from the list."""
    window = portal
    panel = window.browser_panel
    tree = tree_of(window)
    tree.collapse(index_of(window, ("part", "Sections")))
    qtbot.mouseClick(panel.filter_button, LEFT)
    assert panel.filter_button.isChecked() and panel.field.isVisible()
    assert panel.field.hasFocus()
    QTest.keyClicks(panel.field, "ipe")
    assert shown_rows(window)[0] == "Geometry"  # not yet: 150 ms after the last key
    qtbot.waitUntil(lambda: shown_rows(window) == ["Sections", "IPE 300"], timeout=2000)
    QTest.keyClick(panel.field, Qt.Key.Key_Backspace)
    QTest.keyClick(panel.field, Qt.Key.Key_E)
    QTest.keyClick(panel.field, Qt.Key.Key_Return)  # at once
    assert shown_rows(window) == ["Sections", "IPE 300"]
    panel.field.clear()
    QTest.keyClicks(panel.field, "zzz")
    QTest.keyClick(panel.field, Qt.Key.Key_Return)
    assert shown_rows(window) == ["Nothing matches “zzz”."]
    QTest.keyClick(panel.field, Qt.Key.Key_Escape)
    assert panel.field.text() == "" and panel.field.isVisible()
    assert shown_rows(window)[:2] == ["Geometry", "Materials"]
    QTest.keyClick(panel.field, Qt.Key.Key_Escape)
    assert not panel.field.isVisible() and not panel.filter_button.isChecked()
    assert tree.hasFocus()
    assert not tree.isExpanded(index_of(window, ("part", "Sections")))  # as before
    assert tree.isExpanded(index_of(window, ("part", "Loads")))
    key(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert panel.field.isVisible() and panel.field.hasFocus()
    qtbot.mouseClick(panel.filter_button, LEFT)  # the button closes it too
    assert not panel.field.isVisible()
    assert tree.hasFocus() and not tree.shows_ring()  # by the pointer: no ring
    # A new project closes it, and lists everything.
    panel.open_filter()
    QTest.keyClicks(panel.field, "ipe")
    QTest.keyClick(panel.field, Qt.Key.Key_Return)
    window.session.load(templates.portal_frame())
    assert not panel.field.isVisible() and not panel.filter_button.isChecked()
    assert panel.field.text() == "" and shown_rows(window)[:3] == ["Geometry", "Materials",
                                                                    "Sections"]


def test_the_filter_field_is_drawn_under_the_header(portal, qtbot):
    """L10, D8: the field under the header, 2 px down, the look's control height, the list
    4 px under it; its placeholder and name; Clear the filter only while it holds text."""
    window = portal
    panel = window.browser_panel
    look = window.look
    panel.open_filter()
    qtbot.waitUntil(lambda: panel.field.isVisible(), timeout=1000)
    qtbot.wait(20)
    field = at(panel, panel.field)
    assert field == (0, 26, panel.width(), look.px("ctrlH"))
    assert at(panel, panel.tree)[1] == 26 + look.px("ctrlH") + 4
    assert panel.field.placeholderText() == "Filter by name"
    assert panel.field.accessibleName() == "Filter the browser"
    assert not panel.field.clear_action.isVisible()
    QTest.keyClicks(panel.field, "x")
    assert panel.field.clear_action.isVisible()
    panel.field.clear_action.trigger()
    assert panel.field.text() == "" and not panel.field.clear_action.isVisible()
    panel.close_filter()
    qtbot.wait(20)
    assert at(panel, panel.tree)[1] == 24


def test_filtering_keeps_the_selection_and_the_current_study(portal, qtbot):
    """B20, R6.5."""
    window = portal
    window.run_all()
    click(qtbot, window, ("section", "IPE 300"))
    window.choose_study(3)
    panel = window.browser_panel
    panel.open_filter()
    QTest.keyClicks(panel.field, "300")
    QTest.keyClick(panel.field, Qt.Key.Key_Return)
    assert shown_rows(window) == ["Sections", "IPE 300"]
    assert window.selection == ("section", "IPE 300")
    assert window.current_study == 3
    assert selected_keys(window) == [("section", "IPE 300")]
    assert near(row_pixel(window, ("section", "IPE 300"), 4, 4),
                window.look.color("accentSoft"), 0)


def test_member_forces_is_lit_while_the_3d_view_draws_a_diagram(portal):
    """The Diagrams, Undo and Envelope mockups draw its row as a selected one while a member
    force's diagram is shown, and with the deflected shape or the stress no result's."""
    window = portal
    window.run_all()
    window.choose_study(1)
    forces, tree = ("table", 1, "Member forces"), tree_of(window)
    on_screen(window)

    def drawn():
        """The row as it is drawn, and whether it is said to be in the 3D view."""
        tree.scrollTo(index_of(window, forces))
        image = on_screen(window)  # first, as the list lays its rows out as it paints
        rect = rect_of(window, forces)
        corner = tree.viewport().mapTo(window, rect.topLeft())
        said = index_of(window, forces).data(Qt.ItemDataRole.AccessibleDescriptionRole)
        return image.copy(QRect(corner, rect.size())), said

    plain, said = drawn()
    assert said == ""
    tree.model().set_source(forces)  # drawn as a selected row is
    selected, _ = drawn()
    tree.model().set_source(None)
    assert selected != plain and drawn()[0] == plain
    for view, lit in ((rules.FORCES[-1], True), (rules.STRESS, False), (rules.FORCES[0], True),
                      (rules.DEFLECTED, False), (rules.FORCES[0], True), (rules.MODEL, False)):
        window.view.choose(view)
        image, said = drawn()
        assert image == (selected if lit else plain), view
        assert said == ("in the 3D view" if lit else ""), view


def test_collapse_all_closes_every_group_and_keeps_the_rest(portal, qtbot):
    """B21, R7: the results' groups too; the selection, the current study and the filter's
    text stay; the keyboard's row goes to the row at the top it was under."""
    window = portal
    window.run_all()
    tree = tree_of(window)
    click(qtbot, window, ("study", 2))
    tree.expand(index_of(window, ("modes", 2)))
    tree.expand(index_of(window, ("part", "Geometry")))
    tree.expand(index_of(window, ("group", "Members")))
    click(qtbot, window, ("member", 3))
    tree.setCurrentIndex(index_of(window, ("member", 3)))
    qtbot.mouseClick(window.browser_panel.collapse_button, LEFT)
    for group in (("part", "Geometry"), ("part", "Sections"), ("part", "Loads"),
                  ("modes", 2)):
        assert not tree.isExpanded(index_of(window, group)), group
    assert tree.open_keys == set()
    assert window.selection == ("member", 3) and window.current_study == 2
    assert current_key(window) == ("part", "Geometry")
    edit(window)  # closed stays closed
    assert not tree.isExpanded(index_of(window, ("part", "Sections")))
    panel = window.browser_panel
    panel.open_filter()
    QTest.keyClicks(panel.field, "ipe")
    QTest.keyClick(panel.field, Qt.Key.Key_Return)
    panel.collapse_all()
    assert panel.field.text() == "ipe"


# ---- the keyboard --------------------------------------------------------------------------

def test_the_arrow_keys_pass_over_the_headings_and_select_model_rows(portal, qtbot):
    """B22, R8, D6: Down from the last part lands on Static, not STUDIES; on a member the
    selection follows; on a study or a result it doesn't; Space makes a study current;
    type-ahead."""
    window = portal
    window.run_all()
    tree = tree_of(window)
    tree.collapse_all()
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    tree.setCurrentIndex(index_of(window, ("part", "Design")))
    key(window, Qt.Key.Key_Down)
    assert current_key(window) == ("study", 1)
    key(window, Qt.Key.Key_Up)
    assert current_key(window) == ("part", "Design")
    key(window, Qt.Key.Key_Down)
    key(window, Qt.Key.Key_Down)
    assert current_key(window) == ("study", 2) and window.current_study == 1
    key(window, Qt.Key.Key_Space)
    assert window.current_study == 2
    tree.setCurrentIndex(index_of(window, ("part", "Geometry")))
    key(window, Qt.Key.Key_Right)
    key(window, Qt.Key.Key_Right)  # Nodes
    key(window, Qt.Key.Key_Right)  # open Nodes
    key(window, Qt.Key.Key_Down)  # Node 1
    assert current_key(window) == ("node", 1) and window.selection == ("node", 1)
    key(window, Qt.Key.Key_Down)
    assert window.selection == ("node", 2)
    assert highlights(window)[-1] == ("highlight", "node", 2)
    tree.setCurrentIndex(index_of(window, ("study", 3)))
    key(window, Qt.Key.Key_Down)
    assert current_key(window) == ("modes", 2)  # past RESULTS
    assert window.selection == ("node", 2) and window.current_study == 2
    tree.setCurrentIndex(index_of(window, ("part", "Geometry")))
    QTest.keyClicks(tree, "nat")
    assert current_key(window) == ("table", 2, "Natural frequencies")
    QTest.keyClick(tree, Qt.Key.Key_Return)
    tabs = window.results_panel.tabs
    assert tabs.tabText(tabs.currentIndex()) == "Natural frequencies"


def test_the_ring_shows_only_while_the_keyboard_is_in_use(portal, qtbot):
    """B23, R8.3, L7: none as the window opens; Tab into the list: 2 px of the accent just
    inside its row's left edge; a click: none; a key: back."""
    window = portal
    tree = tree_of(window)
    look = window.look
    geometry = ("part", "Geometry")
    middle = rect_of(window, geometry).height() // 2
    assert not tree.shows_ring()
    assert not near(row_pixel(window, geometry, 0, middle), look.color("accent"))
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    assert tree.shows_ring() and current_key(window) == geometry
    image = on_screen(window)
    for x in (0, 1):
        assert near(row_pixel(window, geometry, x, middle, image), look.color("accent"), 0)
    assert not near(row_pixel(window, geometry, 2, middle, image), look.color("accent"))
    click(qtbot, window, ("part", "Materials"))
    assert tree.hasFocus() and not tree.shows_ring()
    assert not near(row_pixel(window, ("part", "Materials"), 0, middle),
                    look.color("accent"))
    key(window, Qt.Key.Key_Down)
    assert tree.shows_ring()
    current = current_key(window)
    assert near(row_pixel(window, current, 0, rect_of(window, current).height() // 2),
                look.color("accent"), 0)
    key(window, Qt.Key.Key_Shift)  # a modifier alone: still on
    assert tree.shows_ring()
    qtbot.mouseClick(window.browser_panel.collapse_button, LEFT)
    assert not tree.shows_ring()


def test_tab_goes_filter_collapse_all_field_then_the_tree(portal, qtbot):
    """B24, R8.2: after the ribbon's collapse button."""
    if (QGuiApplication.styleHints().tabFocusBehavior()
            != Qt.TabFocusBehavior.TabFocusAllControls):
        pytest.skip("Tab reaches only text boxes here, as the platform's settings ask")
    window = portal
    panel = window.browser_panel
    window.ribbon.collapse.setFocus(Qt.FocusReason.TabFocusReason)
    order = []
    for _ in range(3):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        order.append(QApplication.focusWidget())
    assert order == [panel.filter_button, panel.collapse_button, panel.tree]
    assert panel.tree.shows_ring()
    panel.open_filter()
    panel.collapse_button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(panel.collapse_button, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is panel.field
    QTest.keyClick(panel.field, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is panel.tree
    QTest.keyClick(panel.tree, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() not in (panel.tree, panel.field)  # one stop
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Backtab,
                   Qt.KeyboardModifier.ShiftModifier)
    assert QApplication.focusWidget() is panel.tree


# ---- the mouse, tooltips and screen readers ---------------------------------------------------

def test_hover_fills_rows_that_act_and_nothing_else(portal, qtbot):
    """B25, R9, D7: a group under the pointer takes the alternate panel colour; a heading
    stays the card; a selected row keeps the soft accent; the pointer stays the arrow."""
    window = portal
    tree = tree_of(window)
    look = window.look
    card = row_pixel(window, ("part", "Materials"), 4, 4)
    point(window, ("part", "Materials"))
    assert near(row_pixel(window, ("part", "Materials"), 4, 4), look.color("panelAlt"), 0)
    assert near(row_pixel(window, ("part", "Materials"), 200, 20), look.color("panelAlt"), 0)
    point(window, ("heading", "studies"))
    assert near(row_pixel(window, ("part", "Materials"), 4, 4), card, 0)
    assert near(row_pixel(window, ("heading", "studies"), 4, 4), card, 0)
    point(window, ("part", "Connections"))  # it can't open: it doesn't act
    assert near(row_pixel(window, ("part", "Connections"), 4, 4), card, 0)
    point(window, ("study", 2))
    assert near(row_pixel(window, ("study", 2), 4, 4), look.color("panelAlt"), 0)
    click(qtbot, window, ("section", "IPE 300"))
    point(window, ("section", "IPE 300"))
    assert near(row_pixel(window, ("section", "IPE 300"), 4, 4), look.color("accentSoft"), 0)
    point(window, ("study", 1))
    assert near(row_pixel(window, ("study", 1), 4, 4), look.color("accentSoft"), 0)
    tree.leaveEvent(QEvent(QEvent.Type.Leave))  # the pointer leaves the list
    assert near(row_pixel(window, ("study", 1), 4, 4), look.color("accentSoft"), 0)
    assert tree.viewport().cursor().shape() == Qt.CursorShape.ArrowCursor


def test_tooltips_and_screen_reader_names(portal, qtbot):
    """B26, R10: each kind's tip; the list a tree named Browser, its rows named by their
    names and described by their right text, second line and state; the buttons' names."""
    window = portal
    window.run_all()
    tree = tree_of(window)
    tree.expand(index_of(window, ("part", "Geometry")))
    tree.expand(index_of(window, ("group", "Nodes")))
    tree.expand(index_of(window, ("group", "Members")))
    tips = {key: index_of(window, key).data(Qt.ItemDataRole.ToolTipRole) for key in (
        ("node", 3), ("member", 1), ("support", 1), ("load", 1, (1, 2)), ("section", "IPE 300"),
        ("study", 2), ("result", 1, "deflected"), ("table", 1, "Reactions"),
        ("part", "Geometry"))}
    assert tips == {
        ("node", 3): "Node 3 at (6, 0, 4) m",
        ("member", 1): "Member 1: node 1 to 2, 4 m, HEB 200, Steel",
        ("support", 1): "Node 1: Fixed",
        ("load", 1, (1, 2)): "Node 2: Fx 10 kN",
        ("section", "IPE 300"): "IPE 300. Used by 1 member.",
        ("study", 2): "Modal — 6 modes: Finished · 6/6 modes",
        ("result", 1, "deflected"): "Show the deflected shape in the 3D view",
        ("table", 1, "Reactions"): "Show the Reactions table in the bottom panel",
        ("part", "Geometry"): None}
    click(qtbot, window, ("section", "IPE 300"))
    item = QAccessible.queryAccessibleInterface(tree)
    assert item.role() == QAccessible.Role.Tree
    assert item.text(QAccessible.Text.Name) == "Browser"
    rows = {}
    for n in range(item.childCount()):
        child = item.child(n)
        if child is not None and child.role() == QAccessible.Role.TreeItem:
            rows[child.text(QAccessible.Text.Name)] = child.text(QAccessible.Text.Description)
    assert rows["Geometry"] == "3 members · 4 nodes"
    assert rows["IPE 300"] == "selected"
    assert rows["Static — All loads"] == "Finished · 24 elements, current study"
    assert rows["Modal — 6 modes"] == "Finished"
    panel = window.browser_panel
    assert [panel.filter_button.accessibleName(), panel.collapse_button.accessibleName()] == [
        "Filter the browser", "Collapse all"]
    assert [panel.filter_button.toolTip(), panel.collapse_button.toolTip()] == [
        "Filter the browser", "Collapse all"]
    model = tree.model()
    heading = index_of(window, ("heading", "studies"))
    assert model.flags(heading) == Qt.ItemFlag.NoItemFlags
    assert model.flags(index_of(window, ("node", 3))) == Qt.ItemFlag.ItemIsEnabled


def test_only_a_studys_row_has_a_context_menu(portal, qtbot):
    """B30, R11, D11, U7: no menu from a right click, Shift+F10 or the Menu key on the model's
    rows or the results'; a study's row has one (test_studies_window.py)."""
    window = portal
    tree = tree_of(window)
    tree.setCurrentIndex(index_of(window, ("part", "Sections")))
    tree.setFocus(Qt.FocusReason.TabFocusReason)
    for which, modifier in ((Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier),
                            (Qt.Key.Key_Menu, Qt.KeyboardModifier.NoModifier)):
        QTest.keyClick(tree, which, modifier)
        assert QApplication.activePopupWidget() is None and tree.menu is None
    qtbot.mouseClick(tree.viewport(), Qt.MouseButton.RightButton,
                     pos=rect_of(window, ("part", "Sections")).center())
    assert QApplication.activePopupWidget() is None and tree.menu is None
    window.run_all()
    qtbot.mouseClick(tree.viewport(), Qt.MouseButton.RightButton,
                     pos=rect_of(window, ("result", 1, "stress")).center())
    assert tree.menu is None


# ---- size, edits and long texts -----------------------------------------------------------------

def test_a_large_model_opens_and_selects_quickly(window, qtbot):
    """B27, R1.4: 20,000 members: Geometry ▸ Members opens within 4 s (CI's slow runners; a
    third of a second here); scrolled to the end, the last is clicked and marked."""
    project = Project(title="Long")
    project.add_material("Steel", MaterialDef(E=210e9, nu=0.3, rho=7850.0))
    project.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    count = 20_000
    project.nodes = {n: (float(n), 0.0, 0.0) for n in range(1, count + 1)}
    project.members = {m: MemberDef(m, m + 1, "Box", "Steel") for m in range(1, count)}
    project.members[count] = MemberDef(count, 1, "Box", "Steel")
    start = time.perf_counter()
    window.session.load(project)
    loaded = time.perf_counter() - start
    assert loaded < 4.0, loaded
    tree = tree_of(window)
    tree.expand(index_of(window, ("part", "Geometry")))
    start = time.perf_counter()
    tree.expand(index_of(window, ("group", "Members")))  # laid out as it opens
    took = time.perf_counter() - start
    assert took < 4.0, took
    assert len(shown_rows(window)) > 20_000
    tree.scrollToBottom()
    qtbot.wait(20)
    last = ("member", count)
    tree.scrollTo(index_of(window, last))
    click(qtbot, window, last)
    assert highlights(window)[-1] == ("highlight", "member", count)
    assert window.properties_panel.title.text() == f"Member {count}"


def test_open_groups_are_kept_across_edits_and_reset_by_a_new_project(portal, qtbot):
    """B28, R1.6, D9: Sections and Loads open at first; open Geometry, close Sections: an
    edit keeps them so, and the keyboard's row; a new project puts back the first."""
    window = portal
    tree = tree_of(window)
    assert tree.isExpanded(index_of(window, ("part", "Sections")))
    assert tree.isExpanded(index_of(window, ("part", "Loads")))
    assert not tree.isExpanded(index_of(window, ("part", "Geometry")))
    click(qtbot, window, ("part", "Geometry"))
    click(qtbot, window, ("part", "Sections"))
    tree.setCurrentIndex(index_of(window, ("group", "Members")))
    edit(window)
    assert tree.isExpanded(index_of(window, ("part", "Geometry")))
    assert not tree.isExpanded(index_of(window, ("part", "Sections")))
    assert current_key(window) == ("group", "Members")
    window.session.load(templates.portal_frame())  # a new project
    assert not tree.isExpanded(index_of(window, ("part", "Geometry")))
    assert tree.isExpanded(index_of(window, ("part", "Sections")))


def test_a_long_right_text_gives_way_to_the_name(window, qtbot):
    """B29, §3.5: a single material's name, which may be 40 characters, is cut short with
    "…" rather than drawn over the name and the icon, and still ends 6 px in."""
    look = window.look
    tree = tree_of(window)
    materials = ("part", "Materials")
    window.session.load(templates.portal_frame())  # "Steel": short
    rect = rect_of(window, materials)
    short = on_screen(window)
    from PySide6.QtGui import QFontMetricsF
    name_end = math.ceil(46 + QFontMetricsF(look.font("fs", 400)).horizontalAdvance(
        "Materials"))
    project = templates.portal_frame()
    long_name = "M" * 40
    project.update_material("Steel", long_name, project.materials["Steel"])
    window.session.load(project)
    image = on_screen(window)
    # The icon and the name are drawn whole, as beside a short count...
    assert all(row_pixel(window, materials, x, y, image) == row_pixel(window, materials, x, y,
                                                                      short)
               for x in range(0, name_end + 2) for y in range(rect.height()))
    behind = row_pixel(window, materials, 2, rect.height() // 2, image)
    columns = [x for x in range(rect.width())
               if any(apart(row_pixel(window, materials, x, y, image), behind) > 60
                      for y in range(4, rect.height() - 4))]
    runs = []
    for x in columns:
        if runs and x == runs[-1][1] + 1:
            runs[-1][1] = x
        else:
            runs.append([x, x])
    after = [run for run in runs if run[0] > name_end]
    assert after and after[0][0] >= name_end + 6 - 1
    assert rect.width() - 6 - 3 <= after[-1][1] < rect.width() - 6
    assert tree.model().row_at(index_of(window, materials)).count == long_name


def test_a_runs_messages_while_filtering_change_only_the_studies(portal, manual, qtbot):
    """R4.5, R6.3, §5.3: with the filter on "member 2", each message of a run changes the
    studies' rows alone: the model's part of the list is the same rows, not filtered again,
    and the groups the person closed stay closed."""
    window = portal
    panel = window.browser_panel
    tree = tree_of(window)
    panel.open_filter()
    QTest.keyClicks(panel.field, "member 2")
    QTest.keyClick(panel.field, Qt.Key.Key_Return)
    model = tree.model()
    first = model.top[0]
    assert first.label == "Geometry" and tree.isExpanded(index_of(window, ("group", "Members")))
    tree.collapse(index_of(window, ("part", "Loads")))
    window.run_all()
    handle = window.jobs.runner.jobs[-1][0]
    for message in ("Static analysis: solving", "Buckling: solving"):
        handle.progress = (None, message)
        window.jobs.poll()
        assert model.top[0] is first
        assert tree.isExpanded(index_of(window, ("group", "Members")))
        assert not tree.isExpanded(index_of(window, ("part", "Loads")))
    assert shown_rows(window) == ["Geometry", "Members", "Member 2", "Loads"]
    end_run(window)
