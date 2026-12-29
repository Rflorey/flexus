"""The Generate combinations dialog and Study settings' loads held to their boards
(docs/design/mockups/Generate, GenerateAisc and StudyLoads .dc.html), in every look at 100 %:
each part where Chrome lays the board out (loads_mockup.py, measured by loads_measure.py in
headless Edge), its words on their baselines, read from the ink, and its colours the look's
tokens."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF

from flexus.core.model.loads import StudyLoads
from flexus.gui import themes
from flexus.gui.qt import study
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.generate import GROUP, GenerateDialog
from flexus.gui.qt.look import Look

from .loads_mockup import ORACLE
from .loads_project import board_combinations
from .pictures import apart, channels, pixel, rgb
from .test_section_look import NEAR, SLACK, WIDE, Differences, ink_box, want, words


@pytest.fixture(params=themes.NAMES)
def look(request, window):
    window.appearance.choose(request.param)
    window.new_example("Cantilever beam")
    board_combinations(window.session.project)
    return Look(request.param)


def shown(dialog, look, qtbot):
    restyle_all(dialog, look)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def placed(dialog, widget, box=None):
    """A widget's box, or ``box`` of its own, in the dialog's px."""
    box = QRectF(widget.rect()) if box is None else box
    return box.translated(QPointF(widget.mapTo(dialog, QPoint(0, 0)))).getRect()


def check_buttons(d, dialog, oracle, buttons):
    for button, entry, width in zip(buttons, oracle["buttons"], (WIDE, SLACK), strict=True):
        if width == WIDE and dialog.look.name == "drafting":
            width += 4  # its 12.5 px words are drawn at 13, 6 px wider in a long label
        d.rect(button.text(), placed(dialog, button), want(entry), (width, SLACK, width, SLACK))


@pytest.mark.parametrize("screen, code", [("Generate", "en-6.10"), ("GenerateAisc", "lrfd-22")])
def test_the_generate_dialog_is_the_boards(look, window, qtbot, screen, code):
    dialog = shown(GenerateDialog(window.session.project, window), look, qtbot)
    dialog.setFixedSize(998, 658)  # the test's screen may be lower
    dialog.choose_code(code)
    dialog.cancel_button.setFocus()
    oracle = ORACLE[screen][look.name]
    image = dialog.grab().toImage()
    pixels = rgb(image)
    d = Differences()
    # The codes: the board's four, then ASCE 7-16's two, under them.
    for item, entry in zip(dialog.items.values(), oracle["items"], strict=False):
        d.rect(item.text(), placed(dialog, item), want(entry))
    body = dialog.body
    lists = []
    for lid in dialog.cases:
        lists += [body.types[lid]] + ([] if body.categories[lid].isHidden()
                                      else [body.categories[lid]])
    for widget, entry in zip(lists, oracle["lists"], strict=True):
        d.rect(widget.accessibleName(), placed(dialog, widget, widget.box), want(entry))
    ticks = [c for c in body.choices.values() if not c.isHidden()]
    for choice, entry in zip(ticks, oracle["boxes"], strict=True):
        d.rect(choice.text(), placed(dialog, choice, choice.box), want(entry))
    model = dialog.list.model()
    rows, groups = iter(oracle["rows"]), iter(oracle["groups"])
    for index, row in enumerate(model.entries):
        entry = next(groups if row[0] == GROUP else rows)
        box = QRectF(dialog.list.visualRect(model.index(index)))
        # A row is as wide as the list, its scroll bar's place too: it draws the board's width.
        d.rect(f"row {index}", placed(dialog, dialog.list.viewport(), box), want(entry),
               (SLACK, SLACK, 11, SLACK))
    check_buttons(d, dialog, oracle, (dialog.add_button, dialog.cancel_button))
    for name, entry, width in (
            ("LOAD CASES", oracle["heads"][0], 80), ("Wind", oracle["names"][-1], 32),
            ("INCLUDE", oracle["heads"][1], 50), ("note", oracle["note"], 60),
            ("count", oracle["count"], 60), ("ULS-1", oracle["rows"][0], 30)):
        words(d, pixels, name, entry["texts"][0], width)
    words(d, pixels, "the sum", oracle["rows"][0]["texts"][1], 24)
    apart_text = oracle["rows"][0]["texts"][2]
    x, base = apart_text["x"] - 1, apart_text["base"] - 41
    _left, right, bottom = ink_box(pixels, x - 6, base - 11, x + apart_text["w"] + 4, base + 1)
    d.at("what sets it apart ends", right, x + apart_text["w"], 2.5)
    assert d.bad == []
    assert [row[1] for row in model.entries if row[0] != GROUP] == [
        entry["texts"][0]["text"] for entry in oracle["rows"]]
    # The current code on the soft accent, the columns' rules, a box and Add, in the tokens.
    item = dialog.items[code]
    x, y, w, h = placed(dialog, item)
    assert apart(pixel(image, x + w - 8, y + h / 2), channels(look.color("accentSoft"))) <= NEAR \
        or look.theme.color("accentSoft").a < 1
    for rule_x in (195, 527):
        assert apart(pixel(image, rule_x, 590), channels(look.color("border"))) <= NEAR
    for widget, box in ((ticks[0], ticks[0].box), (dialog.add_button, None)):
        x, y, _w, h = placed(dialog, widget, box)
        assert apart(pixel(image, x + 2, y + h / 2), channels(look.color("accent"))) <= NEAR


def test_the_study_dialogs_loads_are_the_boards(look, window, qtbot):
    project = window.session.project
    project.studies[1].loads = StudyLoads("envelope", "strength")
    project.settings.planar = False
    dialog = shown(study.StudySettingsDialog(study.values_of(project, 1), window), look, qtbot)
    dialog.cancel.setFocus()
    oracle = ORACLE["StudyLoads"][look.name]
    image = dialog.grab().toImage()
    pixels = rgb(image)
    d = Differences()
    assert (dialog.width(), dialog.height()) == (438, 458)
    for radio, entry in zip(dialog.radios.values(), oracle["radios"], strict=True):
        d.rect(radio.text(), placed(dialog, radio, radio.box), want(entry))
    wide = (WIDE, SLACK, WIDE, SLACK)  # they start where the words before them end
    for widget, entry in zip((dialog.one_list, dialog.envelope_list), oracle["lists"],
                             strict=True):
        d.rect(widget.accessibleName(), placed(dialog, widget, widget.box), want(entry), wide)
    d.rect("elements", placed(dialog, dialog.elements), want(oracle["field"]), wide)
    d.rect("planar", placed(dialog, dialog.planar, dialog.planar.box), want(oracle["box"]))
    check_buttons(d, dialog, oracle, (dialog.ok, dialog.cancel))
    for name, entry, width in (("Loads", oracle["loads"], 36),
                               ("THIS STUDY", oracle["heads"][0], 60),
                               ("THE MODEL", oracle["heads"][1], 60)):
        words(d, pixels, name, entry["texts"][0], width)
    assert d.bad == []
    assert dialog.envelope_list.currentText() == "Strength (ULS), 10 combinations"
    assert dialog.one_list.currentText() == "ULS-1" and not dialog.one_list.isEnabled()
    assert [r.text() for r in dialog.radios.values()] == [
        c["texts"][0]["text"] for c in oracle["choices"]]
    assert dialog.about.text() == oracle["about"][0]["texts"][0]["text"]
    x, y, w, h = placed(dialog, dialog.radios["envelope"], dialog.radios["envelope"].box)
    assert apart(pixel(image, x + 2, y + h / 2), channels(look.color("accent"))) <= NEAR
    assert apart(pixel(image, x + w / 2, y + h / 2), channels(look.color("onAccent"))) <= NEAR
