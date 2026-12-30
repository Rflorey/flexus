"""The Design tab (docs/design/mockups/DesignCode, MemberDesign and DesignPanels .dc.html), through
its real widgets: the design code with a click to what is missing before members can be checked to
it, how long members are when they buckle, shown on the model, stepped through and played, the
lengths that a buckling study has for them, a material's grade and its strengths by thickness, and
the sections of Properties that fold. What Properties says is test_design_doc.py's, what the model
is drawn with test_design_view.py's, the Member design table test_design_table.py's, and what they
look like test_design_look.py's.
"""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from flexus.app import generating
from flexus.app import views as rules
from flexus.app.designview import CHOSEN, LOOK
from flexus.core.combinations import Options, generate
from flexus.core.model.project import Design, MemberDesign
from flexus.gui.qt import stepper as strip
from flexus.gui.qt.grouplist import GroupList
from flexus.gui.qt.properties import WordsLink
from flexus.gui.qt.window import TABS, WAIT
from test_design_doc import CHORDS, bridge, with_code
from test_study_lengths import strut

from .runners import ManualRunner
from .test_browser import click
from .test_diagrams_view import roomy
from .test_editing_window import (choose, errors_of, field, many, panel, project, ribbon_button,
                                  rows_of, status, type_into)
from .test_loads_tab import menu_of
from .test_results3d import calls
from .test_search import type_in

LEFT = Qt.MouseButton.LeftButton
CODE, STEEL = ("design", None), ("material", "S355")
CODES_ROW = ("part", "Design")  # the Browser's
#: A piece of a top chord, which nothing holds sideways, and a cross-beam, held at both ends.
CHORD, BEAM = ("member", 30), ("member", 101)
LENGTH_Z = "member_design.length_z"
OVERVIEW = "22 members to look at"


@pytest.fixture
def bridged(window, qtbot):
    """The window with the footbridge, which is to be checked to Eurocode 3. Nothing holds the 22
    pieces of its top chords sideways."""
    return _with(window, qtbot, bridge())


@pytest.fixture
def pinned(window, qtbot):
    """The window with a strut of 12 m in three members, 1 to 3, of which none is held sideways."""
    return _with(window, qtbot, with_code(strut()))


def _with(window, qtbot, project):
    window.session.load(project)
    with qtbot.waitActive(window):
        window.activateWindow()
    return window


def shown(window):
    """What the 3D view was last asked to draw of the design data, a designview.DesignView."""
    return calls(window, "show_design")[-1][1]


def said(window):
    """What the stepper under the view says."""
    words = window.stepper.words
    return " ".join(part for part in (words.noun, words.count_text, words.rest, words.detail)
                    if part)


def link(window, words):
    """The link in Properties that says ``words``."""
    return next(cell for view in panel(window).body.sections for row in view.rows
                for cell in row.cells if isinstance(cell, WordsLink) and cell.words == words)


def links(window):
    """What the links in Properties say, top to bottom."""
    return [cell.words for view in panel(window).body.sections for row in view.rows
            for cell in row.cells if isinstance(cell, WordsLink)]


def titles(window):
    return [view.section.title for view in panel(window).body.sections]


def press(widget):
    QTest.mouseClick(widget, LEFT)


def change(window, label, how):
    """Edit the project by ``how``, as another part of the window would."""
    window.bridge.edit(label, how, "Changed.")


def the_model(window):
    """Whether the 3D view shows the model with its loads, and Buckling lengths is not pressed."""
    return window.view.show == rules.MODEL and not window.lengths_action.isChecked()


# ---- the design code ---------------------------------------------------------------------------

def test_the_design_code_lists_what_the_checks_need_and_the_model_shows_where(bridged):
    assert the_model(bridged) and bridged.view.design_card.isHidden()
    ribbon_button(bridged, "Design", "Design code").click()
    assert bridged.selection == CODE and panel(bridged).title.text() == "Design"
    assert titles(bridged) == ["Code", "Partial factors", "Methods", "Ready to check"]
    assert bridged.view.show == rules.DESIGN and said(bridged) == OVERVIEW
    assert shown(bridged).flagged == CHORDS and shown(bridged).waves == ()
    assert bridged.view.design_card.isVisible()
    assert bridged.view.design_card.title == "Design data"
    assert bridged.view.picture_name() == "design data"
    assert not bridged.lengths_action.isChecked()  # it is no member's lengths that show


def test_the_browser_says_the_design_code_and_opens_it(bridged, qtbot):
    assert bridged.browser_panel.counts()["Design"] == "EN 1993-1-1"
    click(qtbot, bridged, CODES_ROW)
    assert bridged.selection == CODE and bridged.view.show == rules.DESIGN
    menu = menu_of(bridged, CODES_ROW)
    assert list(menu) == ["Open the table"]
    menu["Open the table"].trigger()
    assert bridged.results_panel.current_model_title() == "Member design"


def test_choosing_a_code_is_one_edit_that_keeps_the_results(window):
    window.new_example("Portal frame (2D)")
    window.run_action.trigger()
    before = dict(window.session.study_results)
    assert before
    window.design_action.trigger()
    assert titles(window) == ["Code"]
    choose(window, "design.code", "AISC 360-22, LRFD")
    assert project(window).design == Design("aisc-lrfd")
    assert status(window) == "Updated the design code."
    assert titles(window) == ["Code", "Resistance factors {φ}", "Ready to check"]
    after = window.session.study_results
    assert after.keys() == before.keys() and all(after[sid] is before[sid] for sid in before)
    assert window.browser_panel.counts()["Design"] == "AISC 360-22"
    assert window.session.undo_label == "Change the design code"
    window.undo()
    assert not project(window).design.code and titles(window) == ["Code"]


def test_a_partial_factor_that_is_refused_says_why_and_stays_to_be_put_right(bridged):
    bridged.design_action.trigger()
    type_into(field(bridged, "design.gamma_m1"), "9")
    assert "0.5 to 3" in errors_of(bridged)["design.gamma_m1"]
    assert field(bridged, "design.gamma_m1").text() == "9"
    type_into(field(bridged, "design.gamma_m1"), "1.1")
    assert project(bridged).design.gamma_m1 == 1.1 and errors_of(bridged) == {}


def test_the_members_to_look_at_are_a_click_away_from_the_design_code(bridged):
    bridged.design_action.trigger()
    assert links(bridged) == ["22 to look at"]
    press(link(bridged, "22 to look at"))
    assert bridged.selection == many("member", *CHORDS)
    assert panel(bridged).title.text() == "22 members"
    assert bridged.view.show == rules.DESIGN and bridged.lengths_action.isChecked()
    assert bridged.view.design_card.title == "Buckling lengths · 22 members"
    assert {wave.tone for wave in shown(bridged).waves} == {CHOSEN, LOOK}


def test_combinations_to_the_code_are_a_click_away_when_there_are_none(bridged):
    change(bridged, "Change the design code", lambda project: with_code(project, "aisc-lrfd"))
    bridged.design_action.trigger()
    assert links(bridged) == ["22 to look at", "10, from EN 1990"]

    def answer(project):
        options = Options(code="lrfd-22")
        return generating.Answer({}, generate(project.load_cases, options).combinations, options)

    bridged.dialogs.answers.append(("generate", answer))
    press(link(bridged, "10, from EN 1990"))
    assert bridged.dialogs.asked[-1][0] == "generate"
    assert {c.code for c in project(bridged).combinations.values()} == {"lrfd-22"}
    assert links(bridged) == ["22 to look at"]
    # and a link by the keyboard, as Tab reaches it
    chords = link(bridged, "22 to look at")
    chords.setFocus()
    QTest.keyClick(chords, Qt.Key.Key_Return)
    assert bridged.selection == many("member", *CHORDS)


# ---- buckling lengths on the model ---------------------------------------------------------------

def test_buckling_lengths_go_from_the_code_to_the_members_to_look_at(bridged):
    bridged.design_action.trigger()
    ribbon_button(bridged, "Design", "Buckling lengths").click()
    assert bridged.selection == ("member", 25) and bridged.lengths_action.isChecked()
    assert said(bridged) == "To look at 1 / 22 Member 25"
    assert bridged.view.design_card.title == "Buckling lengths · Member 25"
    assert bridged.view.picture_name() == "buckling lengths member 25"
    press(bridged.stepper.next)
    assert bridged.selection == ("member", 26) and said(bridged) == "To look at 2 / 22 Member 26"
    bridged.stepper.stepped.emit(6)  # as the track or End does
    assert bridged.selection == CHORD
    assert [(wave.tone, wave.chip) for wave in shown(bridged).waves] == [
        (CHOSEN, "Member 30 · 3.00 m"), (LOOK, "33.00 m sideways")]
    press(bridged.stepper.previous)
    assert said(bridged) == "To look at 5 / 22 Member 29"
    # the first step is all of them
    for _ in range(5):
        press(bridged.stepper.previous)
    assert bridged.selection is None and said(bridged) == OVERVIEW
    assert not bridged.stepper.previous.isEnabled() and bridged.lengths_action.isChecked()
    assert shown(bridged).title == "Design data"
    ribbon_button(bridged, "Design", "Buckling lengths").click()
    assert the_model(bridged) and bridged.view.design_card.isHidden()
    assert said(bridged) == "Load case 3 / 3 Wind"


def test_buckling_lengths_are_of_what_is_selected(bridged):
    bridged.select(BEAM)
    assert the_model(bridged)
    bridged.lengths_action.trigger()
    assert bridged.selection == BEAM and said(bridged) == OVERVIEW  # it is none of those
    assert bridged.view.design_card.title == "Buckling lengths · Member 101"
    # what isn't a member leaves which of them to look at, marked as over the model
    for selection, mark in (
            (("section", "IPE 300"), ("members", tuple(range(95, 108)))),
            (("node", 5), ("node", 5)),
            (("member_load", (2, 1)), ("member", 1))):
        bridged.select(selection)
        assert bridged.view.show == rules.DESIGN and shown(bridged).title == "Design data"
        assert bridged.view.selection == mark, selection
    bridged.select(many("member", 101, 102))
    assert bridged.view.design_card.title == "Buckling lengths · 2 members"
    # loads are looked at on the model
    bridged.select(("load_case", 2))
    assert the_model(bridged) and said(bridged) == "Load case 2 / 3 Crowd 5 kN/m²"
    bridged.select(CODE)
    assert bridged.view.show == rules.DESIGN and bridged.selection == CODE
    bridged.view.choose(rules.MODEL)
    assert the_model(bridged) and bridged.selection == CODE


def test_a_member_has_only_its_design_open_while_its_lengths_show(bridged):
    bridged.select(CHORD)
    body = panel(bridged).body
    sections = ["definition", "section", "design"]
    assert [view.key for view in body.sections][:3] == sections
    assert [body.is_folded(key) for key in sections] == [False, False, False]
    bridged.lengths_action.trigger()
    assert [body.is_folded(key) for key in sections] == [True, True, False]
    bridged.lengths_action.trigger()
    assert [body.is_folded(key) for key in sections] == [False, False, False]


def test_the_lengths_have_chips_on_the_model_in_place_of_the_members_tag(bridged):
    roomy(bridged)
    view = bridged.view

    def chips():
        view.viewport.rendered.emit()  # which they follow, as the camera turns
        return [chip.text for chip in view.length_chips if chip.isVisible()]

    bridged.select(CHORD)
    assert chips() == [] and view.tag.isVisible()
    bridged.lengths_action.trigger()
    assert chips() == ["Member 30 · 3.00 m", "33.00 m sideways"] and view.tag.isHidden()
    bridged.select(None)
    assert chips() == [] and view.tag.isHidden()


def test_a_length_that_is_refused_stays_with_the_view_that_it_was_typed_over(bridged):
    bridged.select(CHORD)
    bridged.lengths_action.trigger()
    for leave in (bridged.stepper.next.click, bridged.stepper.play.click,
                  lambda: bridged.select(BEAM), bridged.lengths_action.trigger):
        QTest.keyClick(field(bridged, LENGTH_Z), Qt.Key.Key_Escape)  # what was refused before
        type_into(field(bridged, LENGTH_Z), "long", key=None)
        leave()
        assert bridged.selection == CHORD and bridged.view.show == rules.DESIGN
        assert bridged.lengths_action.isChecked() and not bridged.turning.on
        assert said(bridged) == "To look at 6 / 22 Member 30"
        assert LENGTH_Z in errors_of(bridged) and field(bridged, LENGTH_Z).text() == "long"
    type_into(field(bridged, LENGTH_Z), "4.72")
    assert project(bridged).member_design == {30: MemberDesign(length_z=4.72)}
    assert said(bridged) == "21 members to look at"  # it no longer is one of them
    assert shown(bridged).waves[-1].chip == "4.72 m sideways"
    # what is typed goes in as the view turns to the model
    type_into(field(bridged, LENGTH_Z), "5", key=None)
    bridged.lengths_action.trigger()
    assert the_model(bridged) and project(bridged).member_design[30].length_z == 5.0


def test_with_no_length_to_look_at_the_stepper_says_what_is_so(window):
    window.session.load(bridge(typed={mid: MemberDesign(length_z=5.0) for mid in CHORDS}))
    window.design_action.trigger()
    assert said(window) == "All 131 members are ready to check"
    assert not any(button.isEnabled() for button in (
        window.stepper.previous, window.stepper.play, window.stepper.next))
    window.lengths_action.trigger()  # there is no first member to go to
    assert window.selection is None and window.lengths_action.isChecked()
    window.stepper.play.click()
    assert not window.turning.on


# ---- playing them --------------------------------------------------------------------------------

def test_play_goes_through_the_members_to_look_at(pinned, qtbot, monkeypatch):
    monkeypatch.setattr(strip, "PACE", 0.0)
    monkeypatch.setattr(strip, "REST", 0.0)
    pinned.lengths_action.trigger()
    assert pinned.stepper.play.accessibleName() == "Play through the members to look at"
    pinned.view.viewport.calls.clear()
    press(pinned.stepper.play)
    qtbot.waitUntil(lambda: not pinned.turning.on)
    seen = [call[1].title for call in calls(pinned, "show_design")]
    assert seen == [f"Buckling lengths · Member {mid}" for mid in (1, 2, 3)]
    assert pinned.selection == ("member", 3) and said(pinned) == "To look at 3 / 3 Member 3"


def test_playing_stops_at_a_choice_another_view_and_an_edit(bridged, monkeypatch):
    monkeypatch.setattr(strip, "REST", 60.0)  # so that it is still waiting for the next
    monkeypatch.setattr(strip, "PACE", 60.0)
    for stop in (lambda: bridged.select(BEAM),
                 lambda: bridged.select(CODE),
                 lambda: bridged.lengths_action.trigger(),
                 lambda: bridged.view.choose(rules.MODEL),
                 lambda: press(bridged.stepper.next),
                 lambda: change(bridged, "Rename", lambda project: setattr(
                     project, "title", "Another")),
                 lambda: press(bridged.stepper.play)):
        bridged.select(None)
        if not bridged.lengths_action.isChecked():
            bridged.lengths_action.trigger()
        press(bridged.stepper.play)
        assert bridged.turning.on and bridged.selection == ("member", 25)
        stop()
        assert not bridged.turning.on and not bridged.stepper.playing


def test_playing_stops_for_what_is_being_typed_and_leaves_it(bridged, monkeypatch):
    monkeypatch.setattr(strip, "REST", 60.0)
    monkeypatch.setattr(strip, "PACE", 60.0)
    bridged.lengths_action.trigger()
    press(bridged.stepper.play)
    length = field(bridged, LENGTH_Z)
    length.setFocus()
    QTest.keyClicks(length, "4.7")
    bridged.turning._timer.timeout.emit()  # the time of the next one has come
    assert not bridged.turning.on and length.text() == "4.7"
    assert bridged.selection == ("member", 25) and not bridged.session.can_undo


# ---- the lengths of a buckling study -------------------------------------------------------------

def test_a_member_takes_the_length_that_the_buckling_study_found(pinned):
    pinned.select(("member", 2))
    take = "Use 12.00 m, from the buckling study"
    assert take not in links(pinned)
    pinned.run_all()
    pinned.select(("member", 2))
    press(link(pinned, take))
    assert project(pinned).member_design == {2: MemberDesign(length_z=pytest.approx(12, rel=1e-3))}
    assert status(pinned) == "Took the length of member 2 from the buckling study."
    assert take not in links(pinned) and field(pinned, LENGTH_Z).text() == "12.00"
    # the study is as good as it was: the lengths change no analysis
    pinned.select(many("member", 1, 2, 3))
    press(link(pinned, "Use the buckling study's, 12.00 m"))
    assert set(project(pinned).member_design) == {1, 2, 3}
    pinned.undo()
    assert set(project(pinned).member_design) == {2}


def test_what_is_typed_goes_in_before_a_link_is_followed(pinned):
    pinned.run_all()
    pinned.select(("member", 2))
    length = "member_design.length_y"
    type_into(field(pinned, length), "wide", key=None)
    press(link(pinned, "Use 12.00 m, from the buckling study"))
    assert length in errors_of(pinned) and project(pinned).member_design == {}
    type_into(field(pinned, length), "6", key=None)
    press(link(pinned, "Use 12.00 m, from the buckling study"))
    assert project(pinned).member_design == {
        2: MemberDesign(length_y=6.0, length_z=pytest.approx(12.0, rel=1e-3))}


# ---- steel ---------------------------------------------------------------------------------------

def open_grades(window):
    """Click the Grade box: its list."""
    box = field(window, "materials.grade")
    press(box)
    assert isinstance(box.menu, GroupList) and box.menu.isVisible()
    return box.menu


def test_a_materials_grade_is_chosen_from_a_list_in_groups(bridged):
    ribbon_button(bridged, "Design", "Steel grades").click()
    assert bridged.results_panel.current_model_title() == "Materials"
    bridged.select(STEEL)
    grades = open_grades(bridged)
    assert grades.current == "S355" and grades.list.currentItem().text() == "S355"
    assert [item.text() for item in grades.choices()][:3] == ["None", "S235", "S275"]
    heads = [grades.list.item(k).text() for k in range(grades.list.count())
             if not grades.list.item(k).flags() & Qt.ItemFlag.ItemIsEnabled]
    assert heads[0] == "EN 10025-2, plates and shapes" and heads[-1] == "Other materials"
    # a head is nothing to choose, a grade is
    rows = grades.list
    head = next(rows.item(k) for k in range(rows.count()) if rows.item(k).text() == heads[0])
    QTest.mouseClick(rows.viewport(), LEFT, pos=rows.visualItemRect(head).center())
    assert grades.isVisible()
    choose(bridged, "materials.grade", "S275")
    assert not grades.isVisible() and project(bridged).materials["S355"].grade == "S275"
    assert rows_of(bridged)["up to 40 mm"].line.values == ("275", "430")
    bridged.undo()
    assert project(bridged).materials["S355"].grade == "S355"


def test_the_grade_list_goes_by_the_keyboard(bridged):
    bridged.select(STEEL)
    box = field(bridged, "materials.grade")
    box.setFocus()
    QTest.keyClick(box, Qt.Key.Key_Space)
    grades = box.menu
    assert grades.isVisible()
    QTest.keyClick(grades.list, Qt.Key.Key_Down)
    assert grades.list.currentItem().text() == "S450"
    QTest.keyClick(grades.list, Qt.Key.Key_Escape)
    assert not grades.isVisible() and project(bridged).materials["S355"].grade == "S355"
    assert not bridged.session.can_undo
    box = field(bridged, "materials.grade")
    box.setFocus()
    QTest.keyClick(box, Qt.Key.Key_Space)
    QTest.keyClick(box.menu.list, Qt.Key.Key_Up)
    QTest.keyClick(box.menu.list, Qt.Key.Key_Return)
    assert project(bridged).materials["S355"].grade == "S275"


def test_a_new_material_takes_its_properties_from_the_grade(bridged):
    ribbon_button(bridged, "Model", "Material").click()
    assert panel(bridged).title.text() == "New material"
    choose(bridged, "materials.grade", "A992")
    assert field(bridged, "materials.name").text() == "A992"
    QTest.keyClick(field(bridged, "materials.name"), Qt.Key.Key_Return)
    assert project(bridged).materials["A992"].grade == "A992"
    assert bridged.selection == ("material", "A992")


def test_strengths_are_typed_by_thickness_in_place_of_the_grades(bridged):
    bridged.select(STEEL)
    press(link(bridged, "Type my own strengths"))
    steel = project(bridged).materials["S355"]
    assert steel.strengths == ((0.04, 355e6, 490e6), (0.08, 335e6, 470e6))
    type_into(field(bridged, "materials.band:0:fy"), "345")
    type_into(field(bridged, "materials.band:0:thickness"), "16")
    assert project(bridged).materials["S355"].strengths[0] == (0.016, 345e6, 490e6)
    press(link(bridged, "Add a thickness"))
    assert len(project(bridged).materials["S355"].strengths) == 3
    press(link(bridged, "Go back to the strengths of S355"))
    assert project(bridged).materials["S355"].strengths == ()
    assert links(bridged)[-1] == "Type my own strengths"
    for _ in range(5):
        bridged.undo()
    assert project(bridged).materials["S355"] == bridge().materials["S355"]
    assert not bridged.session.can_undo


# ---- Properties' sections ------------------------------------------------------------------------

def test_a_section_that_is_folded_stays_so_for_things_of_its_kind(bridged):
    bridged.select(CHORD)
    view = panel(bridged).body.view("design")
    press(view.heading)
    assert panel(bridged).body.is_folded("design")
    assert not any(cell.isVisible() for row in panel(bridged).body.view("design").rows
                   for cell in row.cells)
    bridged.select(BEAM)
    assert panel(bridged).body.is_folded("design")
    bridged.select(("node", 5))
    bridged.select(CHORD)
    assert panel(bridged).body.is_folded("design")
    # over the lengths it opens as it does there: they are what is looked at
    bridged.lengths_action.trigger()
    assert not panel(bridged).body.is_folded("design")


# ---- while an analysis runs ----------------------------------------------------------------------

def test_the_design_data_is_only_to_read_while_an_analysis_runs(bridged):
    bridged.jobs.runner = ManualRunner()
    bridged.run_analysis()
    bridged.design_action.trigger()  # which edits nothing
    assert bridged.selection == CODE and said(bridged) == OVERVIEW
    assert panel(bridged).body.fields == {}
    bridged.lengths_action.trigger()
    assert bridged.selection == ("member", 25) and panel(bridged).body.fields == {}
    assert links(bridged) == []
    bridged.select(STEEL)
    assert panel(bridged).body.fields == {} and links(bridged) == []
    page = bridged.ribbon.pages.widget(TABS.index("Design"))
    buttons = [button for group in page.groups for button in group.buttons]
    assert [b.isEnabled() for b in buttons] == [True] * 4
    assert WAIT not in {b.defaultAction().toolTip() for b in buttons}


# ---- the search ----------------------------------------------------------------------------------

def test_the_search_finds_the_design_tabs_commands(bridged):
    found = {c.name: c.where for c in bridged._search_commands()}
    assert [found[name] for name in ("Design code", "Buckling lengths", "Member design table",
                                     "Steel grades")] == [
        "Design ▸ Code", "Design ▸ Members", "Design ▸ Members", "Design ▸ Materials"]
    type_in(bridged, "design code")
    QTest.keyClick(bridged.search.edit, Qt.Key.Key_Return)
    assert bridged.selection == CODE and bridged.view.show == rules.DESIGN
