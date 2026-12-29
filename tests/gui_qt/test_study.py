"""The study's settings: the dialog that edits them (Studies ▸ Settings, or Edit in
Properties), and the edit the window makes of them. Properties lists them
(test_properties.py)."""


import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QDialog

from flexus.core.model.loads import Combination, StudyLoads
from flexus.core.model.project import MAX_ELEMENTS, MAX_MODES
from flexus.gui.qt import study
from flexus.gui.qt.dialogs import Dialogs
from flexus.gui.qt.look import current
from flexus.gui.qt.study import StudySettingsDialog

from .allresults import MODAL, STATIC
from .edits import edit
from .loads_project import board_cases, board_combinations

def settings_shown(window):
    """The Study settings rows Properties lists: [(title, value)]."""
    section = window.properties_panel.doc.sections[-1]
    assert section.key == "settings"
    return [(line.label, line.values[0]) for line in section.lines]


VALUES = {"planar": True, "elements_per_member": 6, "modes": 4}


def dialog_of(qtbot, values=VALUES):
    dialog = StudySettingsDialog(values, kind="modal")
    qtbot.addWidget(dialog)
    return dialog


def test_the_dialog_shows_the_settings_and_gives_back_those_chosen(qtbot):
    dialog = dialog_of(qtbot)
    assert dialog.values() == VALUES
    dialog.planar.click()
    dialog.modes.setValue(9)
    assert dialog.values() == {**VALUES, "planar": False, "modes": 9}


def test_a_number_typed_but_not_entered_counts(qtbot):
    dialog = dialog_of(qtbot)
    dialog.elements.lineEdit().selectAll()
    qtbot.keyClicks(dialog.elements.lineEdit(), "12")
    assert dialog.values()["elements_per_member"] == 12


def test_the_boxes_take_whole_numbers_in_their_range(qtbot):
    dialog = dialog_of(qtbot)
    assert (dialog.elements.minimum(), dialog.elements.maximum()) == (1, MAX_ELEMENTS)
    assert (dialog.modes.minimum(), dialog.modes.maximum()) == (1, MAX_MODES)


def wheel(widget):
    event = QWheelEvent(QPointF(5, 5), QPointF(widget.mapToGlobal(QPoint(5, 5))), QPoint(0, 0),
                        QPoint(0, 120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)


def test_the_wheel_turns_a_box_only_once_it_is_clicked_into(qtbot):
    """So that scrolling past one can't change the model."""
    dialog = dialog_of(qtbot)
    with qtbot.waitExposed(dialog):
        dialog.show()
    box = dialog.modes
    wheel(box)
    assert box.value() == VALUES["modes"]
    box.setFocus()
    qtbot.waitUntil(box.hasFocus, timeout=1000)
    wheel(box)
    assert box.value() == VALUES["modes"] + 1


def test_studies_settings_opens_the_dialog_in_the_look_and_takes_only_ok(monkeypatch):
    """As the window asks, through Dialogs and study.edit: the dialog styled in the app's
    look, its footer 56 px, its words muted and OK its default button, for Enter; OK gives
    back what it shows, Cancel nothing."""
    seen = []

    def answering(code):
        def run(dialog):
            words = dialog.intro.palette().color(dialog.intro.foregroundRole())
            seen.append((dialog.footer.height(), words == current().color("muted"),
                         dialog.ok.isDefault()))
            dialog.modes.setValue(9)  # as the person would, before answering
            return code
        return run

    monkeypatch.setattr(QDialog, "exec", answering(QDialog.DialogCode.Accepted))
    assert Dialogs(None).study_settings(VALUES, "modal") == {**VALUES, "modes": 9}
    monkeypatch.setattr(QDialog, "exec", answering(QDialog.DialogCode.Rejected))
    assert Dialogs(None).study_settings(VALUES, "modal") is None
    assert seen == [(56, True, True)] * 2


# ---- the window ----------------------------------------------------------------------------

def test_studies_settings_asks_and_makes_the_answer_one_edit(window, dialogs):
    window.new_example("Cantilever beam")
    window.choose_study(MODAL)  # the study with modes
    before = study.values_of(window.session.project, MODAL)
    chosen = {**before, "modes": 3, "planar": not before["planar"]}
    dialogs.answers.append(("study_settings", chosen))
    window.study_settings_action.trigger()
    assert dialogs.asked == [("study_settings", before)]
    assert study.values_of(window.session.project, MODAL) == chosen and window.session.dirty
    assert settings_shown(window) == [
        ("Planar frame (X–Z)", "Yes" if chosen["planar"] else "No"),
        ("Self-weight",
         "Included" if window.session.project.self_weight else "Not included"),
        ("Elements per member", str(chosen["elements_per_member"])), ("Modes", "3")]
    assert window.message.text() == "Study settings changed."


def test_the_panel_lists_each_setting_once_however_often_they_change(window):
    window.new_example("Cantilever beam")
    window.choose_study(MODAL)
    height = window.properties_panel.body.height()
    edit(window)
    edit(window)
    assert [title for title, _ in settings_shown(window)] == [
        "Planar frame (X–Z)", "Self-weight", "Elements per member", "Modes"]
    assert window.properties_panel.body.height() == height  # four rows, as before


def test_cancel_or_the_same_settings_change_nothing(window, dialogs):
    window.new_example("Cantilever beam")
    same = study.values_of(window.session.project, window.current_study)
    dialogs.answers += [("study_settings", None), ("study_settings", same)]
    window.study_settings_action.trigger()
    window.study_settings_action.trigger()
    assert not window.session.dirty and len(dialogs.asked) == 2


def test_edit_in_properties_asks_the_same(window, dialogs):
    dialogs.answers.append(("study_settings", None))
    window.properties_panel.edit.click()
    assert [asked[0] for asked in dialogs.asked] == ["study_settings"]


# ---- the study's loads ---------------------------------------------------------------------

def loads_dialog(window, qtbot, study_id=1, kind="static"):
    dialog = StudySettingsDialog(study.values_of(window.session.project, study_id), window,
                                 kind)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def items(box):
    return [box.itemText(i) for i in range(box.count())]


def test_with_one_load_case_there_are_no_loads_to_choose(window, qtbot):
    dialog = loads_dialog(window, qtbot)
    assert not dialog.offers_loads and "loads" not in dialog.values()
    assert all(radio.isHidden() for radio in dialog.radios.values())


def test_a_modal_study_has_no_loads(window, qtbot):
    board_combinations(window.session.project)
    dialog = loads_dialog(window, qtbot, kind="modal")
    assert not dialog.offers_loads and "loads" not in dialog.values()


@pytest.mark.parametrize("kind", ["static", "buckling"])
def test_the_loads_are_all_one_or_an_envelope(window, qtbot, kind):
    project = board_combinations(window.session.project)
    dialog = loads_dialog(window, qtbot, kind=kind)
    assert dialog.radios["all"].isChecked() and dialog.values()["loads"] == StudyLoads()
    assert not dialog.one_list.isEnabled() and not dialog.envelope_list.isEnabled()
    # The cases, a line, and the combinations; a list not chosen offers the first combination.
    assert items(dialog.one_list)[:3] == ["Self-weight", "Crowd 5 kN/m²", "Wind"]
    assert items(dialog.one_list)[3:5] == ["", "ULS-1"] and dialog.one_list.currentText() == "ULS-1"
    assert items(dialog.envelope_list) == [
        "Strength (ULS), 10 combinations", "Service (SLS), 5 combinations",
        "All 15 combinations"]

    dialog.radios["one"].click()
    assert dialog.one_list.isEnabled() and not dialog.envelope_list.isEnabled()
    first = next(iter(project.combinations))
    assert dialog.values()["loads"] == StudyLoads("combination", first)
    dialog.one_list.setCurrentIndex(2)
    assert dialog.values()["loads"] == StudyLoads("case", list(project.load_cases)[2])

    dialog.radios["envelope"].click()
    dialog.envelope_list.setCurrentIndex(1)
    assert not dialog.one_list.isEnabled()
    assert dialog.values()["loads"] == StudyLoads("envelope", "service")


def test_the_dialog_opens_on_what_the_study_applies(window, qtbot):
    project = board_combinations(window.session.project)
    last = list(project.combinations)[-1]
    project.studies[1].loads = StudyLoads("combination", last)
    dialog = loads_dialog(window, qtbot)
    assert dialog.radios["one"].isChecked() and dialog.one_list.currentText() == "SLS-5"
    assert dialog.values()["loads"] == StudyLoads("combination", last)


def test_only_the_sets_that_have_combinations_are_offered(window, qtbot):
    project = board_cases(window.session.project)
    dialog = loads_dialog(window, qtbot)
    assert not dialog.radios["envelope"].isEnabled() and items(dialog.envelope_list) == []
    project.add_combination(Combination("Gust", "strength", {1: 1.0}))
    dialog = loads_dialog(window, qtbot)
    assert items(dialog.envelope_list) == ["Strength (ULS), 1 combination", "All 1 combination"]


def test_the_loads_chosen_are_one_edit_that_leaves_other_studies_alone(window, dialogs):
    window.new_example("Portal frame (2D)")
    board_combinations(window.session.project)
    window.run_all()
    window.choose_study(STATIC)
    values = study.values_of(window.session.project, STATIC)
    loads = StudyLoads("envelope", "strength")
    dialogs.answers.append(("study_settings", {**values, "loads": loads}))
    window.study_settings_action.trigger()
    assert window.session.project.studies[STATIC].loads == loads
    assert window.session.results_of(STATIC) is None
    assert window.session.results_of(MODAL) is not None
    window.undo_action.trigger()
    assert window.session.project.studies[STATIC].loads == StudyLoads()
