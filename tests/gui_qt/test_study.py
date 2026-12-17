"""The study's settings: the dialog that edits them (Studies ▸ Settings, or Edit in
Properties), the edit the window makes of them, and the panel that lists them, as the
mockups' table (docs/design/mockups/Main.dc.html)."""

import math

import numpy as np
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QDialog

from flexus.core.model.project import MAX_ELEMENTS, MAX_MODES, Settings
from flexus.gui.qt import study
from flexus.gui.qt.dialogs import Dialogs
from flexus.gui.qt.look import Look, apply, current, load_fonts
from flexus.gui.qt.study import FIRST_COLUMN, SettingsRows, StudySettingsDialog

from .edits import edit
from .pictures import rgb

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
    assert Dialogs(None).study_settings(VALUES) == {**VALUES, "modes": 9}
    monkeypatch.setattr(QDialog, "exec", answering(QDialog.DialogCode.Rejected))
    assert Dialogs(None).study_settings(VALUES) is None
    assert seen == [(56, True, True)] * 2


def test_the_panel_lists_the_settings_as_titles_and_values():
    described = study.described(Settings(elements_per_member=4, planar=True, self_weight=False,
                                         modes=6))
    assert described == [("Planar frame (X–Z)", "Yes"), ("Self-weight", "Not included"),
                         ("Elements per member", "4"), ("Modes", "6")]


def drawn_rows(qtbot, width, settings):
    """The panel's rows of ``settings``, ``width`` px wide, in Daylight, and where their
    lines are drawn: (rows, [(x, top) of the first ink of each value])."""
    load_fonts()
    # The app's palette in Daylight too, whatever look a test before left it in: it fills
    # the rows' background (review: after test_look's dark looks, no ink showed).
    apply(QApplication.instance(), Look("daylight"))
    rows = SettingsRows()
    qtbot.addWidget(rows)
    rows.set_look(Look("daylight"))
    rows.show_settings(settings)
    rows.resize(width, rows.heightForWidth(width))
    pixels = rgb(rows.grab().toImage()).astype(int)
    background = pixels[0, -1]
    column = round(0.32 * width + 9) - 3  # the values', and a little before it
    drawn = np.abs(pixels[:, column:] - background).max(axis=2) > 60
    tops = [top for top in range(1, len(drawn)) if drawn[top].any() and not drawn[top - 1].any()]
    return rows, [(column + np.flatnonzero(drawn[top:top + 8].any(axis=0))[0], top)
                  for top in tops]


def in_values_column(x, width):
    """Whether a value's first ink at ``x`` starts it 9 px past the first 32 % of ``width``:
    in the pixel that point falls in, or a glyph's bearing of 2 px further on."""
    column = 0.32 * width + 9
    return math.floor(column) <= x <= column + 2


def test_the_panels_rows_are_26_px_apart_with_their_values_past_the_first_third(qtbot):
    """The mockups' table: each title in the first 32 % of the width less 8 px, its value 9 px
    past that, each row 4 px, a line of 18 and 4 px again."""
    settings = Settings(elements_per_member=4, planar=True, self_weight=True, modes=4)
    rows, values = drawn_rows(qtbot, 600, settings)  # wide enough that no title wraps
    assert rows.height() == 4 * 26 and len(values) == 4
    (_, yes), (_, included), (_, four), (_, other_four) = values
    assert included - yes == 26 and other_four - four == 26  # alike letters, alike tops
    assert all(in_values_column(x, 600) for x, _ in values)


def test_the_panels_titles_wrap_as_the_mockups_table_wraps_them(qtbot):
    """In Daylight's Properties, 266 px inside its padding: "Planar frame (X–Z)" and
    "Elements per member" take two lines, which makes their rows 4 + 2 × 18 + 4 px high."""
    settings = Settings(elements_per_member=4, planar=True, self_weight=True, modes=4)
    rows, values = drawn_rows(qtbot, 266, settings)
    assert rows.height() == 44 + 26 + 44 + 26 and len(values) == 4
    (_, yes), (_, included), (_, four), (_, other_four) = values
    assert included - yes == 44 and other_four - four == 44  # alike letters, alike tops
    assert all(in_values_column(x, 266) for x, _ in values)


# ---- the window ----------------------------------------------------------------------------

def test_studies_settings_asks_and_makes_the_answer_one_edit(window, dialogs):
    window.new_example("Cantilever beam")
    before = study.values_of(window.session.project.settings)
    chosen = {**before, "modes": 3, "planar": not before["planar"]}
    dialogs.answers.append(("study_settings", chosen))
    window.study_settings_action.trigger()
    assert dialogs.asked == [("study_settings", before)]
    assert study.values_of(window.session.project.settings) == chosen and window.session.dirty
    assert window.properties_panel.settings_rows.values() == [
        ("Planar frame (X–Z)", "Yes" if chosen["planar"] else "No"),
        ("Self-weight", "Included" if chosen["self_weight"] else "Not included"),
        ("Elements per member", str(chosen["elements_per_member"])), ("Modes", "3")]
    assert window.message.text() == "Study settings changed."


def test_the_panel_lists_each_setting_once_however_often_they_change(window):
    window.new_example("Cantilever beam")
    rows = window.properties_panel.settings_rows
    height = rows.height()
    edit(window)
    edit(window)
    assert [title for title, _ in rows.values()] == [
        "Planar frame (X–Z)", "Self-weight", "Elements per member", "Modes"]
    assert rows.height() == height  # four rows, as before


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


def test_at_the_narrowest_the_rows_columns_keep_apart(qtbot):
    """Dragged as narrow as Properties goes, a title or value too wide for its column ends
    in an ellipsis rather than running into the next column (review: "Elements" ran into
    its "8" at 160 px): the 17 px between the columns stays clear."""
    load_fonts()
    apply(QApplication.instance(), Look("daylight"))
    rows = SettingsRows()
    qtbot.addWidget(rows)
    rows.set_look(Look("daylight"))
    rows.show_settings(Settings(elements_per_member=8, planar=False, self_weight=True,
                                modes=12))
    width = 110
    rows.resize(width, rows.heightForWidth(width))
    pixels = rgb(rows.grab().toImage()).astype(int)
    first = FIRST_COLUMN * width
    between = pixels[:, math.ceil(first - 8) + 1:math.floor(first + 9) - 1]
    assert np.abs(between - pixels[0, -1]).max() < 60

