"""The Member design table (docs/design/mockups/MemberDesign and MemberDesignAisc .dc.html), through
its real widgets: a row for every member, whose lengths are worked out until one is typed; To look
at, which leaves only the members with one to look at; the buttons that take the lengths of a
buckling study and that go back to the automatic ones, as Delete does; its columns, which follow
the design code; what a narrow strip gives up; and what an analysis that runs turns off. What the
rows say is test_design_tables.py's, and what they look like test_design_look.py's.
"""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from flexus.app import views as rules
from flexus.app.designdoc import GREY
from flexus.core.model.project import MemberDesign
from flexus.gui.qt.designtable import CLEAR_TIP, STUDY_TIP
from flexus.gui.qt.look import Look
from flexus.gui.qt.window import NOTHING_TYPED, WAIT
from test_design_doc import CHORDS, bridge, with_code
from test_study_lengths import strut

from .runners import ManualRunner
from .test_design_tab import change
from .test_diagrams_view import roomy
from .test_editing_window import many, ribbon_button
from .test_tables_window import (cell, click_cell, edit_cell, no_held_keys,  # noqa: F401
                                 paste, project, pump, shown, status)

LEFT = Qt.MouseButton.LeftButton
CHORD = 30


@pytest.fixture
def page(window, qtbot):
    """The table of the footbridge's 131 members, which are to be checked to Eurocode 3. Nothing
    holds the 22 pieces of its top chords, 25 to 46, sideways."""
    return _table_of(window, qtbot, bridge())


@pytest.fixture
def struts(window, qtbot):
    """That of a strut of 12 m in three members, of which none is held sideways."""
    return _table_of(window, qtbot, with_code(strut()))


def _table_of(window, qtbot, project):
    roomy(window)
    window.session.load(project)
    with qtbot.waitActive(window):
        window.activateWindow()
    ribbon_button(window, "Design", "Table").click()
    pump()
    return window.table_pages["member_design"]


def press(widget):
    QTest.mouseClick(widget, LEFT)
    pump()


def key(page, which):
    page.view.setFocus()
    QTest.keyClick(page.view, which)
    pump()


def mids(page):
    """The members whose rows show, top to bottom."""
    return [page.model.key_at(row) for row in range(page.model.rowCount())]


# ---- its rows ------------------------------------------------------------------------------------

def test_the_ribbons_table_lists_every_member(window, page):
    assert window.results_panel.current_model_title() == "Member design"
    assert mids(page) == list(range(1, 132))
    assert page.strip.count_text() == "131 members"
    assert page.strip.marked.isVisible() and page.strip.marked.count == 22
    assert page.strip.marked.accessibleName() == "To look at: 22"
    assert (shown(page, CHORD, "length_y"), shown(page, CHORD, "length_z")) == ("3.00", "33.00")
    # members are added in the model, so there is no row to add, and the last line says how to type
    assert page.strip.add is None and page.strip.generate is None
    assert page.foot.accessibleName().startswith(GREY)


def test_the_rows_selected_are_the_members_selected(window, page):
    window.lengths_action.trigger()
    click_cell(page, CHORD, "member")
    assert window.selection == ("member", CHORD)
    assert window.view.design_card.title == "Buckling lengths · Member 30"
    window.select(many("member", 101, 102), reveal=True)
    assert page.selected_keys() == [101, 102]


def test_to_look_at_leaves_the_members_with_a_length_to_look_at(window, page):
    window.apply_look(Look("graphite"))  # the page keeps the look it is given beside its own
    press(page.strip.marked)
    assert mids(page) == list(CHORDS)
    edit_cell(page, CHORD, "length_z", "4.72")
    assert mids(page) == [mid for mid in CHORDS if mid != CHORD]
    assert page.strip.marked.count == 21
    window.undo()
    assert mids(page) == list(CHORDS)
    press(page.strip.marked)
    assert len(mids(page)) == 131
    # with the last of them settled there is nothing more to look for, and all are shown again
    press(page.strip.marked)
    change(window, "Type lengths", lambda project: [
        project.set_member_design(mid, MemberDesign(length_z=5.0)) for mid in CHORDS])
    pump()
    assert page.strip.marked.isHidden() and len(mids(page)) == 131
    window.undo()
    pump()
    assert page.strip.marked.isVisible() and not page.strip.marked.isChecked()


def test_the_filter_goes_with_to_look_at(page):
    page.strip.filter.setText("33.00")  # which only the chords' lengths say
    pump()
    assert mids(page) == list(CHORDS)
    page.strip.filter.setText("ipe")
    pump()
    assert len(mids(page)) == 13 and page.strip.count_text() == "13 of 131 members"
    press(page.strip.marked)
    assert mids(page) == []
    page.strip.filter.setText("chs")
    pump()
    assert mids(page) == list(CHORDS) and page.strip.count_text() == "22 of 131 members"


# ---- typing --------------------------------------------------------------------------------------

def test_a_length_is_typed_over_the_one_worked_out_and_cleared_to_go_back(window, page):
    edit_cell(page, CHORD, "length_z", "4.72")
    assert project(window).member_design == {CHORD: MemberDesign(length_z=4.72)}
    assert shown(page, CHORD, "length_z") == "4.72"
    assert window.session.undo_label == "Change the design of member 30"
    edit_cell(page, CHORD, "length_z", " ")
    assert project(window).member_design == {} and shown(page, CHORD, "length_z") == "33.00"


def test_a_length_that_is_refused_stays_in_its_cell_with_the_reason(window, page):
    edit_cell(page, CHORD, "length_z", "-3")
    assert page.view.has_editor and page.chip.message == (
        "The length about z can't be negative. 0 means held all along.")
    assert project(window).member_design == {}
    # as when the lengths are asked for on the model: the cell is to be put right first
    window.lengths_action.trigger()
    assert window.view.show == rules.MODEL and not window.lengths_action.isChecked()


def test_lengths_are_pasted_from_a_spreadsheet(window, page):
    click_cell(page, CHORD, "length_z")
    paste(page, "4.72\t0.9\n4.79")
    assert project(window).member_design == {
        CHORD: MemberDesign(length_z=4.72, k_z=0.9), CHORD + 1: MemberDesign(length_z=4.79)}


# ---- back to automatic ---------------------------------------------------------------------------

@pytest.fixture
def typed(window, page):
    """The table with something typed for members 30, 31 and 101."""
    change(window, "Type lengths", lambda project: [
        project.set_member_design(mid, MemberDesign(length_z=4.0)) for mid in (30, 31, 101)])
    pump()
    return page


def test_back_to_automatic_is_there_for_members_with_something_typed(window, typed):
    clear = typed.strip.delete
    assert not clear.isEnabled() and clear.toolTip() == CLEAR_TIP
    click_cell(typed, 32, "member")
    assert not clear.isEnabled()
    click_cell(typed, 31, "member")
    assert clear.isEnabled()
    press(clear)
    assert set(project(window).member_design) == {30, 101} and len(project(window).members) == 131
    assert window.selection == ("member", 31) and not clear.isEnabled()


def test_delete_clears_what_was_typed_and_deletes_no_member(window, typed):
    typed.view.selectAll()
    pump()
    key(typed, Qt.Key.Key_Delete)
    assert project(window).member_design == {} and len(project(window).members) == 131
    assert window.dialogs.asked == []  # nothing is lost that Undo doesn't have, nor Flexus
    steps = window.session.undo_steps
    key(typed, Qt.Key.Key_Delete)
    assert window.session.undo_steps == steps and status(window) == NOTHING_TYPED
    key(typed, Qt.Key.Key_Insert)
    assert window.new_form is None and len(mids(typed)) == 131
    window.undo()
    assert set(project(window).member_design) == {30, 31, 101}


# ---- the lengths of the buckling study -----------------------------------------------------------

def test_the_rows_selected_take_the_lengths_of_the_buckling_study(window, struts):
    study = struts.strip.study
    struts.view.selectAll()
    pump()
    assert not study.isEnabled() and study.toolTip() == "Run the buckling study first"
    window.run_all()
    assert study.isEnabled() and study.toolTip() == STUDY_TIP
    press(study)
    typed = project(window).member_design
    assert {mid: round(its.length_z, 2) for mid, its in typed.items()} == {1: 12, 2: 12, 3: 12}
    assert status(window) == "Took the lengths of 3 members from the buckling study."
    assert struts.strip.marked.isHidden()  # none is left to look at
    steps = window.session.undo_steps
    press(study)
    assert window.session.undo_steps == steps
    assert status(window) == "Those members have the buckling study's lengths already."
    window.undo()
    assert project(window).member_design == {}


def test_an_undo_that_brings_the_studys_results_back_offers_its_lengths_again(window, struts):
    """With a New form open in Properties too, which stays as it is."""
    window.run_all()
    click_cell(struts, 2, "member")
    change(window, "Move a node", lambda project: project.update_node(4, 4, (13.0, 0.0, 0.0)))
    assert not struts.strip.study.isEnabled()
    window.add_part("member_load")
    window.undo()
    assert window.new_form is not None and struts.strip.study.isEnabled()


def test_a_buckling_study_in_which_nothing_buckles_has_none_to_take(window, qtbot):
    pulled = _table_of(window, qtbot, with_code(strut(force=1e5)))
    window.run_all()
    pulled.view.selectAll()
    pump()
    assert not pulled.strip.study.isEnabled()
    assert "nothing that buckles" in pulled.strip.study.toolTip()


# ---- its columns and its strip -------------------------------------------------------------------

def test_the_columns_follow_the_design_code(window, page):
    def headings():
        return [column.key for column in page.model.columns]

    metric = headings()
    assert "moment_factor" in metric and "loads_at" in metric
    change(window, "Change the design code", lambda project: with_code(project, "aisc-lrfd"))
    pump()
    assert "loads_at" not in headings()  # AISC 360 has loads act where they do the least harm
    change(window, "Change the design code", lambda project: with_code(project, "en-1993"))
    pump()
    assert headings() == metric
    click_cell(page, 101, "moment_factor")
    assert cell(page, 101, "loads_at").data() == "Top flange"


def test_a_narrow_strip_gives_up_its_filter_first_and_then_the_buttons_names(page):
    strip = page.strip
    assert strip.filter.width() == strip.FILTER and strip.study.named and strip.delete.named
    widths = []
    for width in range(strip.width(), 320, -20):
        strip.resize(width, strip.height())
        strip._place()
        widths.append((strip.filter.width(), strip.study.named))
        assert strip.study.named == strip.delete.named
        assert strip.filter.geometry().right() < strip.marked.geometry().left()
    assert widths[0] == (strip.FILTER, True)
    first = next(k for k, (_, named) in enumerate(widths) if not named)
    assert min(filter_ for filter_, named in widths if named) < strip.FILTER
    assert all(not named for _, named in widths[first:])


# ---- while an analysis runs ----------------------------------------------------------------------

def test_the_table_is_only_to_read_while_an_analysis_runs(window, typed):
    window.jobs.runner = ManualRunner()
    window.run_analysis()
    click_cell(typed, 31, "member")
    assert window.selection == ("member", 31)
    assert not typed.strip.delete.isEnabled() and not typed.strip.study.isEnabled()
    was = dict(project(window).member_design)
    key(typed, Qt.Key.Key_Delete)
    assert status(window) == WAIT and project(window).member_design == was
    press(typed.strip.marked)  # which only looks
    assert set(mids(typed)) == set(CHORDS) - {30, 31}
