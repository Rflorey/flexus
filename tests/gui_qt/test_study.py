"""The study's settings: the dialog that edits them (Studies ▸ Settings, or Edit in
Properties), and the edit the window makes of them. Properties lists them
(test_properties.py)."""


from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QDialog

from flexus.core.model.project import MAX_ELEMENTS, MAX_MODES
from flexus.gui.qt import study
from flexus.gui.qt.dialogs import Dialogs
from flexus.gui.qt.look import current
from flexus.gui.qt.study import StudySettingsDialog

from .allresults import MODAL
from .edits import edit

def settings_shown(window):
    """The Study settings rows Properties lists: [(title, value)]."""
    section = window.properties_panel.doc.sections[-1]
    assert section.key == "settings"
    return [(line.label, line.values[0]) for line in section.lines]


VALUES = {"planar": True, "self_weight": False, "elements_per_member": 6, "modes": 4}


def dialog_of(qtbot, values=VALUES):
    dialog = StudySettingsDialog(values, kind="modal")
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
        ("Self-weight", "Included" if chosen["self_weight"] else "Not included"),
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
