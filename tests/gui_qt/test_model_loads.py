"""Which loads the model is shown with, in the window, through the real widgets: those of every load
case, of one, or of a combination, chosen on the card over the model, with the stepper and by what
is selected. The card, the arrows, the stepper, the Browser, Properties and the tables of loads
always agree. Also what choosing them does not change, what an edit does to them, Play, results in
the same view, a project with nothing to choose, and a model of 20,000 members.

The project is the mockups' footbridge (LoadCases and Combinations .dc.html), whose load cases are
its own weight, a crowd on 24 members and a wind on 23. The 3D view is a NullViewport. What the card
and the stepper look like is test_model_loads_look.py's.
"""

import statistics
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flexus.app import views as rules
from flexus.core.model.project import Combination, LoadCase, MemberLoad, StudyDef, StudyLoads
from flexus.gui.qt import stepper as strip
from flexus.gui.qt.loadscard import ALL_CASES, THIS_CASE

from test_envelopes import STRENGTH, bridge

from .runners import ManualRunner
from .test_browser import click, selected_keys, tree_of
from .test_browser_fixes import big
from .test_diagrams_view import roomy
from .test_results3d import calls
from .test_search import type_in
from .test_tables_window import cell, click_cell, edit_cell, paste, pump

LEFT = Qt.MouseButton.LeftButton
WEIGHT, CROWD, WIND = 1, 2, 3  # the footbridge's load cases


@pytest.fixture
def bridged(window):
    """The window, as large as the mockups', with the footbridge, its wind the current load case,
    and its table of member loads open."""
    project = bridge(2)
    project.current_case = WIND
    roomy(window).session.load(project)
    window.open_table("member_loads")
    return window


def case(lid):
    return StudyLoads("case", lid)


def combination(cid):
    return StudyLoads("combination", cid)


def said(window):
    """What the window says the model is shown with: the card, the stepper and the table."""
    card, words = window.view.loads_card, window.stepper.words
    assert card.isVisible() and not window.view.card.isVisible()
    which = f" · {card.which.value}" if card.which.isVisible() else ""
    return (f"{card.title}: {card.choice.shown}{which}", card.note,
            f"{words.noun} {words.count_text} · {words.detail}",
            window.table_pages["member_loads"].strip.count_text())


def dot(window):
    """The load case with the Browser's dot, the current one."""
    loads = next(row for row in window.browser_panel.model.top if row.key == ("part", "Loads"))
    [current] = [row.label for row in loads.children if row.current]
    return current


def arrows(window):
    """{member: what the labels of its loads say} of the arrows that the model has now."""
    scene = next(call[1] for call in reversed(window.view.viewport.calls)
                 if call[0] in ("show_model", "show_loads"))
    found = {}
    for drawn in scene.loads:
        owners = drawn.owner[::len(drawn.owner) // len(drawn.values)]
        for owner, (_, text) in zip(owners, drawn.labels, strict=True):
            found.setdefault(scene.members.ids[owner], []).append(text)
    return found


def choose(window, name):
    """Open the card's menu with a click and choose ``name`` in it. Returns what it offered."""
    card = window.view.loads_card
    QTest.mouseClick(card.choice, LEFT)
    assert card.menu.isVisible()
    offered = [action.text() for action in card.menu.actions()]
    [ticked] = [action.text() for action in card.menu.actions() if action.isChecked()]
    assert ticked == card.choice.shown
    next(action for action in card.menu.actions() if action.text() == name).trigger()
    card.menu.hide()
    return offered


def press(window, words):
    """Click This case or All cases on the card."""
    which = window.view.loads_card.which
    box = which.segment(which.choices.index(words))
    QTest.mouseClick(which, LEFT, pos=box.center().toPoint())


def head(window):
    return window.properties_panel.body.doc.title


ALL = ("Load case: Wind · All cases", "New loads go into Wind.", "Load case 3 / 3 · Wind",
       "47 member loads")
OF_WIND = ("Load case: Wind · This case", *ALL[1:3], "23 member loads in Wind")
OF_CROWD = ("Load case: Crowd 5 kN/m² · This case", "New loads go into Crowd 5 kN/m².",
            "Load case 2 / 3 · Crowd 5 kN/m²", "24 member loads in Crowd 5 kN/m²")
ULS_1 = ("Combination: ULS-1", "1.35 G + 1.5 Q + 0.9 W", "Combination 1 / 15 · ULS-1",
         "47 member loads")


# ---- choosing the loads --------------------------------------------------------------------------

def test_a_project_opens_with_every_load_cases_loads(bridged):
    assert said(bridged) == ALL and dot(bridged) == "Wind"
    assert arrows(bridged)[1] == ["7.5 kN/m", "0.6 kN/m"] and len(arrows(bridged)) == 35
    stepper = bridged.stepper
    assert [c.isEnabled() for c in (stepper.previous, stepper.play, stepper.next)] == [
        True, True, False]
    assert (stepper.track.minimum(), stepper.track.maximum()) == (0, 2)
    assert [c.accessibleName() for c in (stepper.previous, stepper.play, stepper.next)] == [
        "Previous load case", "Play through the load cases", "Next load case"]


def test_stepping_to_a_load_case_changes_the_card_the_dot_the_arrows_and_the_table(bridged):
    QTest.mouseClick(bridged.stepper.previous, LEFT)
    assert said(bridged) == OF_CROWD and dot(bridged) == "Crowd 5 kN/m²"
    assert arrows(bridged)[1] == ["7.5 kN/m"] and len(arrows(bridged)) == 24
    assert bridged.table_item.text() == "Member loads: 24 rows"
    # The table's rows are listed in the Browser under that load case.
    assert bridged.browser_panel.model.source == ("case", CROWD)
    # Its own weight has no arrows, and there is nothing before it.
    bridged.stepper.track.setFocus()
    QTest.keyClick(bridged.stepper.track, Qt.Key.Key_Left)
    assert arrows(bridged) == {} and dot(bridged) == "Self-weight"
    assert said(bridged)[3] == "0 member loads in Self-weight"
    assert not bridged.stepper.previous.isEnabled()


def test_this_case_and_all_cases_leave_the_current_one(bridged):
    press(bridged, THIS_CASE)
    assert said(bridged) == OF_WIND and arrows(bridged)[1] == ["0.6 kN/m"]
    press(bridged, ALL_CASES)
    assert said(bridged) == ALL and dot(bridged) == "Wind"
    assert arrows(bridged)[1] == ["7.5 kN/m", "0.6 kN/m"]
    # The keyboard goes from the dropdown to the two, and from there to the cube.
    card = bridged.view.loads_card
    card.choice.setFocus()
    QTest.keyClick(card.choice, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is card.which
    QTest.keyClick(card.which, Qt.Key.Key_Left)
    assert said(bridged) == OF_WIND
    QTest.keyClick(card.which, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is bridged.view.cube


def test_either_card_leads_to_a_load_case_or_a_combination(bridged):
    offered = choose(bridged, "ULS-1")
    assert offered == ["Self-weight", "Crowd 5 kN/m²", "Wind", "",
                       *(f"ULS-{k}" for k in range(1, 11)), *(f"SLS-{k}" for k in range(1, 6))]
    assert said(bridged) == ULS_1 and dot(bridged) == "Wind"
    # The loads times their factors: 1.5 × 7.5 of the crowd, and 0.9 × 0.6 of the wind.
    assert arrows(bridged)[1] == ["11.25 kN/m", "0.54 kN/m"]
    # The third has no wind, so its arrows aren't drawn.
    QTest.mouseClick(bridged.stepper.next, LEFT)
    QTest.mouseClick(bridged.stepper.next, LEFT)
    assert said(bridged)[:2] == ("Combination: ULS-3", "1.35 G + 1.5 Q")
    assert arrows(bridged)[1] == ["11.25 kN/m"]
    assert choose(bridged, "Crowd 5 kN/m²") == offered
    assert said(bridged) == OF_CROWD and dot(bridged) == "Crowd 5 kN/m²"


def test_a_sum_too_long_for_the_card_is_cut_with_all_of_it_in_the_tip(bridged):
    def longer(project):
        for k in range(12):
            project.add_load_case(LoadCase(f"Snow {k}", "snow"))
        project.add_combination(Combination("Long", "strength", dict.fromkeys(
            project.load_cases, 1.35)))

    bridged.bridge.edit("Add load cases", longer, "Added.")
    bridged.select(("combination", 16))
    card = bridged.view.loads_card
    assert card.note.startswith("1.35 G + 1.35 Q + 1.35 W") and card.note.endswith("…")
    assert card.toolTip() == card.loads.note and len(card.loads.note) > len(card.note)
    assert card.geometry().right() < bridged.view.cube.geometry().left()


# ---- what is selected ----------------------------------------------------------------------------

def test_a_load_case_or_combination_is_shown_wherever_it_is_selected(bridged, qtbot):
    tree_of(bridged).expandAll()
    click(qtbot, bridged, ("case", CROWD), x=80)
    assert bridged.selection == ("load_case", CROWD) and said(bridged) == OF_CROWD
    assert bridged.selected.text() == "Crowd 5 kN/m² selected"
    click(qtbot, bridged, ("combination", 1))
    assert said(bridged) == ULS_1
    bridged.select_problem(("load_case", WIND))  # a link in the Problems tab
    assert said(bridged) == OF_WIND
    search = type_in(bridged, "ULS-1")
    hit = next(h for h in search.results.parts if h.label == "ULS-1")
    while search.popup.items[search.selected] is not hit:
        QTest.keyClick(search.edit, Qt.Key.Key_Down)
    QTest.keyClick(search.edit, Qt.Key.Key_Return)
    pump()
    assert bridged.selection == ("combination", 1) and said(bridged) == ULS_1


def test_a_selected_load_case_goes_with_what_the_card_and_the_stepper_show(bridged):
    bridged.select(("load_case", WIND))
    QTest.mouseClick(bridged.stepper.previous, LEFT)
    assert bridged.selection == ("load_case", CROWD) and head(bridged) == "Crowd 5 kN/m²"
    assert selected_keys(bridged) == [("case", CROWD)]
    choose(bridged, "ULS-1")
    assert bridged.selection == ("combination", 1) and head(bridged) == "ULS-1"
    choose(bridged, "Wind")
    press(bridged, ALL_CASES)
    assert bridged.selection == ("load_case", WIND) and said(bridged) == ALL
    # Choosing its row again shows it alone again.
    bridged.select(("load_case", WIND))
    assert said(bridged) == OF_WIND
    # Anything else that is selected stays, and the table selects its loads of those shown.
    bridged.select(("member", 4))
    page = bridged.table_pages["member_loads"]
    assert page.selected_keys() == [(WIND, 4)]
    QTest.mouseClick(bridged.stepper.previous, LEFT)
    assert bridged.selection == ("member", 4) and page.selected_keys() == [(CROWD, 4)]


def test_selecting_a_load_that_is_not_shown_shows_its_load_case(bridged):
    bridged.select(("member_load", (CROWD, 5)))
    assert said(bridged) == ALL  # it is among them
    press(bridged, THIS_CASE)
    assert said(bridged) == OF_WIND
    bridged.select(("member_load", (CROWD, 6)))
    assert said(bridged) == OF_CROWD and bridged.selection == ("member_load", (CROWD, 6))
    assert bridged.table_pages["member_loads"].selected_keys() == [(CROWD, 6)]
    # ULS-3 has the crowd, and no wind. In the table too, which lists every load of it.
    bridged.show_loads(combination(3))
    bridged.select(("member_load", (CROWD, 5)))
    assert bridged.shown_loads == combination(3)
    page = bridged.table_pages["member_loads"]
    click_cell(page, (WIND, 7), "member")
    assert said(bridged) == OF_WIND and page.selected_keys() == [(WIND, 7)]


def test_a_value_that_is_refused_keeps_the_loads_shown(bridged):
    bridged.select(("load_case", WIND))
    field = bridged.properties_panel.field("load_cases.name")
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "Crowd 5 kN/m²")  # which another has
    QTest.mouseClick(bridged.stepper.previous, LEFT)
    assert field.error and field.text() == "Crowd 5 kN/m²"
    assert said(bridged) == OF_WIND and bridged.selection == ("load_case", WIND)
    # Moving on again lets go of it.
    QTest.mouseClick(bridged.stepper.previous, LEFT)
    assert said(bridged) == OF_CROWD and head(bridged) == "Crowd 5 kN/m²"


def test_a_new_form_stays_open_while_other_loads_are_looked_at(bridged):
    bridged.select(("load_case", WIND))
    bridged.add_actions["member_load"].trigger()
    field = bridged.properties_panel.field("member_loads.wz")
    field.setText("-2.5")
    QTest.mouseClick(bridged.stepper.previous, LEFT)
    assert said(bridged) == OF_CROWD and bridged.new_form is not None
    assert bridged.properties_panel.field("member_loads.wz").text() == "-2.5"


# ---- what it does not change, and edits ----------------------------------------------------------

def test_choosing_loads_is_no_edit(bridged):
    bridged.run_all()
    bridged.view.choose(rules.MODEL)
    session = bridged.session
    revision, results = session.revision, session.study_results
    for loads in (case(CROWD), combination(2), case(WIND), StudyLoads()):
        bridged.show_loads(loads)
        bridged.select(("load_case", WEIGHT))
    assert (session.revision, session.study_results) == (revision, results)
    assert not session.dirty and not session.can_undo and not bridged.isWindowModified()
    assert not any(study.state == "stale" for study in bridged.studies.studies(
        session.project, session.study_results))


def test_what_is_deleted_or_undone_makes_way_for_every_load_case(bridged, dialogs):
    bridged.select(("load_case", CROWD))
    dialogs.answers.append(("confirm", True))
    bridged.delete_action.trigger()
    assert bridged.shown_loads == StudyLoads() and bridged.selection is None
    assert said(bridged)[0].endswith("· All cases") and arrows(bridged)[1] == ["0.6 kN/m"]
    # A combination, gone with the undo of adding it.
    bridged.bridge.edit("Add a combination", lambda project: project.add_combination(
        Combination("Wind alone", "service", {WIND: 2.0})), "Added.")
    cid = max(bridged.session.project.combinations)
    bridged.select(("combination", cid))
    assert arrows(bridged)[1] == ["1.2 kN/m"]
    bridged.undo()
    assert bridged.shown_loads == StudyLoads() and arrows(bridged)[1] == ["0.6 kN/m"]


def test_a_load_case_added_and_selected_is_shown_until_it_is_undone(bridged):
    snow = LoadCase("Snow", "snow", member_loads={7: MemberLoad(wz=-1e3)})
    lid = bridged.bridge.edit("Add a load case", lambda project: project.add_load_case(snow),
                              "Added.")
    assert said(bridged)[0] == "Load case: Wind · All cases"
    bridged.select(("load_case", lid))
    assert said(bridged) == ("Load case: Snow · This case", "New loads go into Snow.",
                             "Load case 4 / 4 · Snow", "1 member load in Snow")
    assert arrows(bridged) == {7: ["1 kN/m"]}
    bridged.undo()
    assert said(bridged)[3] == "47 member loads" and bridged.shown_loads == StudyLoads()
    # Another project starts with all of its own.
    bridged.show_loads(combination(4))
    another = bridge(2)
    another.current_case = CROWD
    bridged.session.load(another)
    assert said(bridged)[0] == "Load case: Crowd 5 kN/m² · All cases"


def test_the_loads_shown_follow_an_edit(bridged):
    bridged.show_loads(combination(1))
    bridged.bridge.edit("Change a load", lambda project: project.update_member_load(
        1, 1, MemberLoad(wz=-10e3), CROWD, CROWD), "Changed.")
    assert arrows(bridged)[1] == ["15 kN/m", "0.54 kN/m"] and said(bridged) == ULS_1
    bridged.select(("combination", 1))
    field = bridged.properties_panel.field("combinations.factor3")
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "2")
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert said(bridged)[:2] == ("Combination: ULS-1", "1.35 G + 1.5 Q + 2 W")
    assert arrows(bridged)[1] == ["15 kN/m", "1.2 kN/m"]


def test_the_labels_and_the_picture_say_which_loads_and_in_which_units(bridged):
    assert bridged.view.picture_name() == "model"
    bridged.show_loads(case(WIND))
    assert bridged.view.picture_name() == "model Wind"
    bridged.show_loads(combination(1))
    assert bridged.view.picture_name() == "model ULS-1"
    if not bridged.view.labels:
        bridged.view.labels_action.trigger()
    before = len(calls(bridged, "set_labels"))
    assert bridged.set_units("US · kip, ft")
    assert len(calls(bridged, "set_labels")) > before  # the arrows' labels are made again
    assert arrows(bridged)[1] == ["0.7709 kip/ft", "0.037 kip/ft"]


# ---- the tables of loads -------------------------------------------------------------------------

def test_rows_pasted_without_a_load_case_go_into_the_current_one(bridged):
    page = bridged.table_pages["member_loads"]
    bridged.show_loads(case(CROWD))
    page.view.setCurrentIndex(cell(page, (CROWD, 24), "member"))
    paste(page, "24\t0\t0\t-7.5\n40\t0\t0\t-1\n41\t0\t0\t-1")
    assert page.strip.count_text() == "26 member loads in Crowd 5 kN/m²"
    assert page.selected_keys() == [(CROWD, 40), (CROWD, 41)]
    assert arrows(bridged)[40] == arrows(bridged)[41] == ["1 kN/m"]


def test_a_load_given_another_load_case_is_followed_there(bridged):
    page = bridged.table_pages["member_loads"]
    bridged.show_loads(case(WIND))
    lone = next(m for m in bridged.session.project.load_cases[WIND].member_loads
                if m not in bridged.session.project.load_cases[CROWD].member_loads)
    edit_cell(page, (WIND, lone), "case", "Crowd 5 kN/m²", Qt.Key.Key_Tab)
    assert said(bridged)[0] == OF_CROWD[0]
    assert said(bridged)[3] == "25 member loads in Crowd 5 kN/m²"
    assert bridged.selection == ("member_load", (CROWD, lone))
    # Tab went on to the next cell of the same load.
    assert page.view.has_editor and page.view.delegate.cell == cell(page, (CROWD, lone), "member")


def test_a_load_case_with_a_long_name_leaves_the_tables_buttons_clear(bridged):
    long = "Wind on the near side with the crowd off"  # as long as a name may be
    bridged.bridge.edit("Rename", lambda project: project.update_load_case(
        WIND, LoadCase(long, "wind", member_loads=project.load_cases[WIND].member_loads)), "")
    bridged.show_loads(case(WIND))
    top = bridged.table_pages["member_loads"].strip
    assert top.count_text() == f"23 member loads in {long}" and top.toolTip() == ""
    bridged.resize(1100, 700)
    pump()
    assert top.toolTip() == top.count_text()  # as it is cut short
    assert top.filter.geometry().right() < top.add.geometry().left()


# ---- playing -------------------------------------------------------------------------------------

@pytest.fixture
def quick(monkeypatch):
    """Each load case or combination shows for no longer than it takes."""
    monkeypatch.setattr(strip, "PACE", 0.0)
    monkeypatch.setattr(strip, "REST", 0.0)


def test_play_goes_through_the_load_cases_or_the_combinations(bridged, qtbot, quick):
    bridged.select(("load_case", WIND))
    press(bridged, ALL_CASES)
    seen = []
    bridged.view.viewport.calls.clear()
    QTest.mouseClick(bridged.stepper.play, LEFT)
    assert bridged.stepper.play.accessibleName() == "Pause"
    seen.append(bridged.shown_loads)
    qtbot.waitUntil(lambda: not bridged.turning.on)
    assert seen == [case(WEIGHT)]  # from the first, after all of them
    assert len(calls(bridged, "show_loads")) == 3 and said(bridged) == OF_WIND
    assert bridged.selection == ("load_case", WIND)
    assert bridged.stepper.play.accessibleName() == "Play through the load cases"
    choose(bridged, "SLS-3")
    bridged.view.viewport.calls.clear()
    QTest.mouseClick(bridged.stepper.play, LEFT)
    qtbot.waitUntil(lambda: not bridged.turning.on)
    assert len(calls(bridged, "show_loads")) == 2 and bridged.shown_loads == combination(15)


def test_playing_stops_at_a_choice_another_view_an_edit_and_a_run(bridged, monkeypatch):
    monkeypatch.setattr(strip, "REST", 60.0)  # so that it is still waiting for the next
    monkeypatch.setattr(strip, "PACE", 60.0)
    bridged.run_all()

    def play():
        bridged.view.choose(rules.MODEL)
        bridged.show_loads(StudyLoads())
        QTest.mouseClick(bridged.stepper.play, LEFT)
        assert bridged.turning.on and bridged.shown_loads == case(WEIGHT)

    for stop in (lambda: choose(bridged, "ULS-2"),
                 lambda: bridged.select(("load_case", CROWD)),
                 lambda: bridged.view.choose(rules.DEFLECTED),
                 lambda: bridged.bridge.edit("Rename", lambda project: setattr(
                     project, "title", "Another"), "Renamed."),
                 lambda: bridged.run_action.trigger(),
                 lambda: QTest.mouseClick(bridged.stepper.play, LEFT)):
        play()
        stop()
        assert not bridged.turning.on and not bridged.stepper.playing


def test_playing_stops_for_what_is_being_typed_and_leaves_it(bridged, monkeypatch):
    monkeypatch.setattr(strip, "PACE", 60.0)
    bridged.select(("load_case", WIND))
    press(bridged, ALL_CASES)
    QTest.mouseClick(bridged.stepper.play, LEFT)
    field = bridged.properties_panel.field("load_cases.name")
    field.setFocus()
    QTest.keyClicks(field, "Hal")
    bridged.turning._timer.timeout.emit()  # the time of the next one has come
    assert not bridged.turning.on and field.text() == "Hal"
    assert bridged.selection == ("load_case", WEIGHT) and not bridged.session.can_undo
    QTest.keyClick(field, Qt.Key.Key_Escape)


# ---- over results --------------------------------------------------------------------------------

def test_a_result_has_the_studys_card_and_stepper_and_the_model_its_loads(bridged):
    bridged.show_loads(case(CROWD))
    window, study = bridged, StudyDef("Strength envelope", "static", 2, 12, 3, STRENGTH)
    window.bridge.edit("Change a study", lambda project: project.studies.update({1: study}),
                       "Changed.", drops=(), model=False)
    window.run_action.trigger()
    assert window.view.show == rules.DEFLECTED
    assert window.view.card.isVisible() and not window.view.loads_card.isVisible()
    assert window.stepper.words.count_text == "Envelope"
    QTest.mouseClick(window.stepper.next, LEFT)
    assert window.view.card.combination.shown == "ULS-1"
    # Choosing loads turns the view to the model, as choosing a study turns it to its result.
    window.view.viewport.calls.clear()
    window.select(("load_case", WIND))
    assert window.view.show == rules.MODEL and said(window) == OF_WIND
    assert [call[0] for call in window.view.viewport.calls if call[0].startswith("show")] == [
        "show_model"]  # drawn once, with the wind on it
    window.view.choose(rules.STRESS)
    assert window.view.card.isVisible() and not window.view.loads_card.isVisible()
    assert window.stepper.words.detail == "ULS-1"  # as it was left
    # A load leaves the result there: the model has its load case once it is looked at.
    window.select(("member_load", (CROWD, 6)))
    assert window.view.show == rules.STRESS and dot(window) == "Crowd 5 kN/m²"
    window.view.choose(rules.MODEL)
    assert said(window) == OF_CROWD and arrows(window)[1] == ["7.5 kN/m"]


def test_the_loads_can_be_looked_at_while_an_analysis_runs(bridged):
    bridged.jobs.runner = ManualRunner()
    bridged.run_action.trigger()
    assert bridged.jobs.running
    QTest.mouseClick(bridged.stepper.previous, LEFT)
    assert said(bridged) == OF_CROWD
    choose(bridged, "ULS-1")
    assert said(bridged) == ULS_1
    [(handle, _, _)] = bridged.jobs.runner.jobs
    bridged.stop_analysis()
    assert handle.cancelled


# ---- nothing to choose ---------------------------------------------------------------------------

def test_one_load_case_and_no_combination_has_no_card_and_todays_stepper(window):
    roomy(window).new_example("Simply supported beam")
    window.open_table("member_loads")
    assert not window.view.loads_card.isVisible() and window.view.loads_offered is None
    stepper = window.stepper
    words = (stepper.words.noun, stepper.words.count_text, stepper.words.detail)
    assert words == ("Load case", "1 / 1", "All loads")
    assert stepper.accessibleName() == "Load case stepper (one load case, controls off)"
    assert window.table_pages["member_loads"].strip.count_text() == "2 member loads"
    window.select(("member_load", (1, 2)))
    window.show_loads(case(1))
    assert window.shown_loads == StudyLoads() and not window.view.loads_card.isVisible()
    assert window.browser_panel.model.source == ("part", "Loads")
    assert window.view.picture_name() == "model"


def test_one_load_case_and_a_combination_can_be_told_apart(window):
    roomy(window).new_example("Simply supported beam")
    window.bridge.edit("Add a combination", lambda project: project.add_combination(
        Combination("Twice", "strength", {1: 2.0})), "Added.")
    window.open_table("member_loads")
    assert said(window) == ("Load case: Load case 1 · All cases", "New loads go into Load case 1.",
                            "Load case 1 / 1 · Load case 1", "2 member loads")
    stepper = window.stepper
    assert not any(c.isEnabled() for c in (stepper.previous, stepper.play, stepper.next))
    assert stepper.accessibleName() == "Load case stepper (one load case, controls off)"
    assert choose(window, "Twice") == ["Load case 1", "", "Twice"]
    assert arrows(window) == {1: ["20 kN/m"], 2: ["20 kN/m"]}


# ---- a large model -------------------------------------------------------------------------------

def test_choosing_a_load_case_of_20000_members_takes_no_longer_than_drawing_the_model(window):
    """With a load of each of three load cases on every member, and their table open: held to what
    drawing the model again takes, here and now, as each edit does."""
    project = big(20_000)
    members = list(project.members)
    for load in (MemberLoad(wz=-1e3), MemberLoad(wy=2e3), MemberLoad(wz=-5e2)):
        project.add_load_case(LoadCase(f"Case {len(project.load_cases)}", "live",
                                       member_loads=dict.fromkeys(members, load)))
    window.session.load(project)
    window.open_table("member_loads")
    everything = window.view.model_loads

    def timed(act, *args):
        begun = time.perf_counter()
        act(*args)
        return time.perf_counter() - begun

    drawing, choosing = [], []
    for lid in (2, 3, 4):
        drawing.append(timed(window.view.refresh, window.session.project, None, everything))
        choosing.append(timed(window.show_loads, case(lid)))
        assert window.table_pages["member_loads"].strip.count_text() == (
            f"20000 member loads in Case {lid - 1}")
        assert len(window.view.viewport.calls[-1][1].loads[0].values) == 20_000
    assert statistics.median(choosing) < statistics.median(drawing), (choosing, drawing)
