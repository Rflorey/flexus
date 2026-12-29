"""The Generate combinations dialog: what it lists for each code, what it gives, the edit the
window makes of that, and why it stays open. Its look is held in test_loads_look.py."""

import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from flexus.app import generating
from flexus.core import combinations
from flexus.core.model.loads import Combination, LoadCase, StudyLoads
from flexus.gui.qt import generate
from flexus.gui.qt.generate import GROUP, GenerateDialog

from .loads_mockup import ORACLE
from .loads_project import board_cases


@pytest.fixture
def project(window):
    window.new_example("Cantilever beam")
    return board_cases(window.session.project)


@pytest.fixture
def made(window, qtbot):
    """made(): the dialog over the window for its project, shown."""
    def open_dialog():
        dialog = GenerateDialog(window.session.project, window)
        qtbot.addWidget(dialog)
        dialog.show()
        return dialog

    return open_dialog


def listed(dialog):
    """The list's rows: a heading's words, or (name, sum, what sets it apart)."""
    return [row[1] if row[0] == GROUP else row[1:] for row in dialog.list.model().entries]


def boards(screen):
    return [tuple(t["text"] for t in row["texts"]) for row in ORACLE[screen]["daylight"]["rows"]]


def key(widget, code, modifiers=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(widget, code, modifiers)


def test_it_opens_on_en_1990_and_lists_what_the_board_does(project, made):
    dialog = made()
    assert [item.text() for item in dialog.items.values()] == list(combinations.CODES.values())
    assert dialog.items["en-6.10"].current
    rows = listed(dialog)
    assert rows[0] == "Strength (ULS) · 10" and rows[11] == "Service (SLS) · 5"
    assert [row for row in rows if isinstance(row, tuple)] == boards("Generate")
    assert dialog.add_button.text() == "Add 15 combinations"


def test_an_american_code_lists_what_its_board_does(project, made):
    dialog = made()
    dialog.items["lrfd-22"].click()
    rows = [row for row in listed(dialog) if isinstance(row, tuple)]
    # ASCE 7-22 numbers its combinations (1a) to (5a), which the board writes without the a.
    assert [(n, s, w.replace("a)", ")")) for n, s, w in rows] == boards("GenerateAisc")
    assert [listed(dialog)[0], listed(dialog)[-2]] == ["Strength (LRFD) · 5", "Service · 1"]
    assert dialog.body.categories[2].isHidden()


@pytest.mark.parametrize("code", list(combinations.CODES))
def test_every_code_makes_a_list(project, made, code):
    dialog = made()
    dialog.items[code].click()
    assert dialog.add_button.isEnabled() and dialog.list.model().rowCount() > 3


def test_unticked_rows_stay_out_and_any_option_ticks_them_again(project, made):
    dialog = made()
    model = dialog.list.model()
    model.toggle(model.index(1))
    assert dialog.add_button.text() == "Add 14 combinations"
    assert "ULS-1" not in [c.name for c in dialog.answer().combinations]
    dialog.body.choices["frequent"].click()
    assert dialog.add_button.text() == f"Add {len(dialog.made)} combinations"
    assert len(dialog.answer().combinations) == len(dialog.made) > 15
    for index in range(1, model.rowCount()):
        model.toggle(model.index(index))
    assert not dialog.add_button.isEnabled()
    model.toggle(model.index(1))
    assert dialog.add_button.text() == "Add 1 combination"


def test_the_answer_is_one_edit_of_the_project(window, project, made):
    dialog = made()
    dialog.apply()
    assert dialog.result() == QDialog.DialogCode.Accepted
    answer = dialog.answer()
    assert answer.cases == {}
    window.bridge.edit(generating.LABEL, lambda p: generate.apply(p, answer),
                       generating.added_message(len(answer.combinations)))
    assert window.message.text() == "Added 15 combinations."
    after = window.session.project
    assert len(after.combinations) == 15 and after.generated_with == combinations.Options()
    window.undo_action.trigger()
    assert not window.session.project.combinations


def test_it_opens_again_on_what_was_generated_before(project, made):
    dialog = made()
    dialog.items["asd-16"].click()
    generate.apply(project, dialog.answer())
    again = made()
    assert again.items["asd-16"].current and again.options == dialog.options


def test_a_type_and_a_category_chosen_are_given_back(project, made):
    dialog = made()
    lid = list(project.load_cases)[1]
    category = dialog.body.categories[lid]
    category.setCurrentIndex(category.findData("E"))
    assert dialog.answer().cases[lid].category == "E"
    assert "1.5 Q + 0.9 W" in listed(dialog)[1][1]
    category.setCurrentIndex(category.findData("C"))
    assert dialog.answer().cases == {}
    dialog.body.types[lid].setCurrentIndex(dialog.body.types[lid].findData("other"))
    assert dialog.left_out[lid].startswith("Choose its type")
    assert category.isHidden() and dialog.answer().cases[lid].kind == "other"
    assert project.load_cases[lid].kind == "live"  # not yet
    generate.apply(project, dialog.answer())
    assert project.load_cases[lid].kind == "other"


def test_s_ds_is_asked_for_an_earthquake_in_an_american_code(project, made):
    quake = project.add_load_case(LoadCase("Quake", "earthquake"))
    dialog = made()
    assert dialog.body.sds.isHidden()
    dialog.items["lrfd-22"].click()
    assert not dialog.body.sds.isHidden() and quake in dialog.left_out
    before = len(dialog.made)
    QTest.keyClicks(dialog.body.sds, "1.0")
    assert quake not in dialog.left_out and len(dialog.made) > before
    assert dialog.answer().options.sds == 1.0
    dialog.body.sds.selectAll()
    QTest.keyClicks(dialog.body.sds, "lots")
    assert "S_DS" in dialog.error and not dialog.add_button.isEnabled()
    dialog.body.sds.selectAll()
    key(dialog.body.sds, Qt.Key.Key_Delete)
    assert quake in dialog.left_out and dialog.add_button.isEnabled()


def test_an_american_codes_choices_name_the_loads_there_are(project, made):
    dialog = made()
    dialog.items["lrfd-22"].click()
    choice, half = dialog.body.choices["leave_out"], dialog.body.choices["half_live"]
    assert choice.text() == "Live load left out where it helps" and not half.isHidden()
    project.add_load_case(LoadCase("Snow", "snow"))
    dialog = made()
    dialog.items["lrfd-22"].click()
    assert dialog.body.choices["leave_out"].text() == "Live and snow left out where they help"
    kinds = dialog.body.types
    for lid in (2, 4):  # with only dead and wind, there is nothing to leave out
        kinds[lid].setCurrentIndex(kinds[lid].findData("wind"))
    assert dialog.body.choices["leave_out"].isHidden()
    assert dialog.body.choices["half_live"].isHidden()


def test_several_dead_load_cases_may_take_the_same_factor(project, made):
    dialog = made()
    each, together = (dialog.body.choices[k] for k in ("dead_at_one", "dead_together"))
    assert together.isHidden()  # there is one dead load case
    floor = project.add_load_case(LoadCase("Floor finishes", "dead"))
    dialog = made()
    each, together = (dialog.body.choices[k] for k in ("dead_at_one", "dead_together"))
    assert not together.isHidden() and not together.isChecked()
    apart = {(c.factors[1], c.factors[floor]) for c in dialog.made if c.purpose == "strength"}
    assert apart == {(1.35, 1.35), (1.35, 1.0), (1.0, 1.35), (1.0, 1.0)}
    together.click()
    same = {(c.factors[1], c.factors[floor]) for c in dialog.made if c.purpose == "strength"}
    assert same == {(1.35, 1.35), (1.0, 1.0)} and dialog.answer().options.dead_together
    each.click()  # then they are all at 1.35, together or not
    assert together.isHidden()
    dialog.items["lrfd-22"].click()
    assert each.isHidden() and together.isHidden()


def test_nothing_to_include_says_so(project, made):
    dialog = made()
    dialog.body.choices["strength"].click()
    dialog.body.choices["service"].click()
    assert dialog.error == generating.NOTHING_WANTED and dialog.list.isHidden()
    assert not dialog.add_button.isEnabled()


def test_too_many_combinations_say_so(project, made):
    for number in range(12):
        project.add_load_case(LoadCase(f"Floor {number}", "live"))
    dialog = made()
    assert dialog.error.startswith("That makes more than 1,000")
    assert not dialog.add_button.isEnabled() and dialog.list.isHidden()


def test_a_study_that_runs_one_that_would_go_keeps_the_dialog_open(window, project, made):
    generate.apply(project, made().answer())
    last = list(project.combinations)[-1]
    project.studies[1].loads = StudyLoads("combination", last)
    dialog = made()
    dialog.body.choices["service"].click()  # SLS-5 would be gone
    dialog.apply()
    assert dialog.isVisible() and "would be gone" in dialog.note.text
    assert len(project.combinations) == 15
    dialog.body.choices["service"].click()
    assert dialog.note.text == generating.FOOTNOTE
    dialog.apply()
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_typed_combinations_keep_their_names(project, made):
    project.add_combination(Combination("ULS-1", "strength", {1: 1.0}))
    assert made().made[0].name == "ULS-2"


def test_the_keyboard_ticks_adds_and_cancels(project, made, qtbot):
    dialog = made()
    dialog.list.setFocus()
    key(dialog.list, Qt.Key.Key_Space)
    assert dialog.add_button.text() == "Add 14 combinations"
    key(dialog.list, Qt.Key.Key_Down)
    key(dialog.list, Qt.Key.Key_Space)
    assert dialog.add_button.text() == "Add 13 combinations"
    key(dialog.list, Qt.Key.Key_Return)
    assert dialog.result() == QDialog.DialogCode.Accepted
    dialog = made()
    key(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible() and dialog.result() == QDialog.DialogCode.Rejected


def test_tab_goes_in_reading_order(project, made):
    dialog = made()
    dialog.items["en-6.10"].setFocus()
    seen = []
    for _ in range(40):
        seen.append(dialog.focusWidget())
        dialog.focusNextChild()
    body = dialog.body
    order = [*dialog.items.values(), body.types[1], body.types[2], body.categories[2],
             body.types[3], body.choices["strength"], body.choices["service"],
             body.choices["frequent"], body.choices["quasi_permanent"],
             body.choices["dead_at_one"], body.choices["leave_out"], dialog.list,
             dialog.add_button, dialog.cancel_button]
    assert seen[:len(order)] == order


def test_edit_gives_the_answer_or_nothing(window, project, monkeypatch):
    monkeypatch.setattr(QDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    assert len(generate.edit(project, window).combinations) == 15
    monkeypatch.setattr(QDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    assert generate.edit(project, window) is None


def test_more_cases_than_fit_scroll(project, made):
    for number in range(12):
        project.add_load_case(LoadCase(f"Gust {number}", "wind"))
    dialog = made()
    assert dialog.scroll.verticalScrollBar().maximum() > 0


def test_a_long_list_makes_and_scrolls_quickly(project, made):
    for number in range(5):
        project.add_load_case(LoadCase(f"Floor {number}", "live"))
    start = time.perf_counter()
    dialog = made()
    assert 200 < len(dialog.made) <= 1000
    bar = dialog.list.verticalScrollBar()
    for step in range(20):
        bar.setValue(bar.maximum() * step // 20)
        dialog.list.viewport().grab()
    assert time.perf_counter() - start < 5.0
