"""The study's settings: the dialog that edits them (Studies ▸ Settings, or Edit in
Properties), the edit the window makes of them, and the panel that lists them."""

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication

from flexus.core.model.project import MAX_ELEMENTS, MAX_MODES
from flexus.gui.qt import study
from flexus.gui.qt.study import StudySettingsDialog

VALUES = {"planar": True, "self_weight": False, "elements_per_member": 6, "modes": 4}


def dialog_of(qtbot, values=VALUES):
    dialog = StudySettingsDialog(values)
    qtbot.addWidget(dialog)
    return dialog


def test_the_dialog_shows_the_settings_and_gives_back_those_chosen(qtbot):
    dialog = dialog_of(qtbot)
    assert dialog.values() == VALUES
    dialog.self_weight.click()
    dialog.modes.setValue(9)
    assert dialog.values() == {**VALUES, "self_weight": True, "modes": 9}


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


def test_the_panel_lists_the_settings_as_titles_and_values():
    from flexus.core.model.project import Settings

    described = study.described(Settings(elements_per_member=4, planar=True, self_weight=False,
                                         modes=6))
    assert described == [("Planar frame (X–Z)", "Yes"), ("Self-weight", "Not included"),
                         ("Elements per member", "4"), ("Modes", "6")]


# ---- the window ----------------------------------------------------------------------------

def test_studies_settings_asks_and_makes_the_answer_one_edit(window, dialogs):
    window.new_example("Cantilever beam")
    before = study.values_of(window.session.project.settings)
    chosen = {**before, "modes": 3, "planar": not before["planar"]}
    dialogs.answers.append(("study_settings", chosen))
    window.study_settings_action.trigger()
    assert dialogs.asked == [("study_settings", before)]
    assert study.values_of(window.session.project.settings) == chosen and window.session.dirty
    assert window.properties_panel.settings_rows.values() == study.described(
        window.session.project.settings)
    assert window.message.text() == "Study settings changed."


def test_cancel_or_the_same_settings_change_nothing(window, dialogs):
    window.new_example("Cantilever beam")
    same = study.values_of(window.session.project.settings)
    dialogs.answers += [("study_settings", None), ("study_settings", same)]
    window.study_settings_action.trigger()
    window.study_settings_action.trigger()
    assert not window.session.dirty and len(dialogs.asked) == 2


def test_edit_in_properties_asks_the_same(window, dialogs):
    dialogs.answers.append(("study_settings", None))
    window.properties_panel.edit.click()
    assert [asked[0] for asked in dialogs.asked] == ["study_settings"]
