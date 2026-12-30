"""The parts that the design data has in the window, each alone: the card over the 3D view and the
chips on the half waves (flexus.gui.qt.designcards), the stepper's strip while it steps through
members, the long list that a material's Grade box opens (grouplist), and the symbols and
subscripts that headings are painted with (look.label_runs). Where each stands is held to the
boards in test_design_look.py, and what they do together in test_design_tab.py."""

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from flexus.app.designview import CHOSEN, LOOK, PLAIN, DesignView, Key
from flexus.app.editing import Choices
from flexus.gui import themes
from flexus.gui.qt import grouplist
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.designcards import BAR, WAVE, DesignCard, LengthChip
from flexus.gui.qt.diagramcards import SelectionTag
from flexus.gui.qt.grouplist import GroupList
from flexus.gui.qt.look import Look
from flexus.gui.qt.stepper import CHECK, CHECK_GAP, Stepper
from flexus.gui.qt.studycard import PAD_X

from .pictures import colour_mask, rgb

LEFT = Qt.MouseButton.LeftButton
#: Where the lines of a card start, in px from its left: after its border and padding.
START = 1 + PAD_X
LENGTHS = DesignView("Buckling lengths · Member 30", (
    Key("Up and down, about y", CHOSEN),
    Key("Sideways, about z: nothing holds it", LOOK, dashed=True)))
READY = DesignView("Design data", (Key("Ready to check", PLAIN, 109),
                                   Key("Buckling length to look at", LOOK, 22)))


@pytest.fixture(params=themes.NAMES)
def look(request, qapp):
    return Look(request.param)


@pytest.fixture
def holder(qtbot):
    """A widget to put a part in, shown."""
    widget = QWidget()
    qtbot.addWidget(widget)
    widget.resize(700, 400)
    widget.show()
    return widget


def hexed(colour):
    return colour.name().upper()


def grabbed(widget):
    """What ``widget`` paints, as rows of pixels at one to a px."""
    image = widget.grab().toImage()
    assert image.devicePixelRatio() == 1.0
    return rgb(image)


# ---- the card ---------------------------------------------------------------------------------

@pytest.fixture
def card(holder):
    card = DesignCard(holder)
    card.show()
    return card


def test_the_card_has_a_swatch_in_the_colour_of_each_line(card, look):
    restyle_all(card, look)
    card.say(READY, QColor("#8090A0"))
    pixels = grabbed(card)
    for place, colour in enumerate(("#8090A0", hexed(look.color("warning")))):
        top = card._line_top(place)
        bar = pixels[top + 7:top + 9, START + 2:START + BAR[0] - 2]  # inside its round ends
        assert colour_mask(colour, bar, tolerance=9).all(), place
    card.say(LENGTHS, QColor("#8090A0"))
    pixels = grabbed(card)
    drawn = []
    for place, name in enumerate(("accent", "warning")):
        top = card._line_top(place)
        row = pixels[top + 7:top + 9, START:START + WAVE[0]]
        drawn.append(colour_mask(hexed(look.color(name)), row, tolerance=30).any(axis=0))
    whole, dashed = drawn
    assert whole[2:24].all()
    breaks = np.flatnonzero(np.diff(dashed.astype(int)) == -1)
    assert not dashed[2:24].all() and len(breaks) >= 2  # in pieces


def test_the_card_says_itself_to_a_screen_reader(card):
    card.say(READY, QColor("#8090A0"))
    assert card.accessibleName() == "Design data"
    assert card.accessibleDescription() == "Ready to check: 109. Buckling length to look at: 22"
    card.say(LENGTHS, QColor("#8090A0"))
    assert card.accessibleDescription() == (
        "Up and down, about y. Sideways, about z: nothing holds it")


def test_a_line_there_is_no_room_for_is_cut_short_and_the_cards_tip_says_it(card, look):
    restyle_all(card, look)
    card.say(LENGTHS, QColor("#8090A0"))
    whole = card.width()
    assert card.lines == [key.text for key in LENGTHS.keys] and card.toolTip() == ""
    card.fit(whole - 40)
    assert card.width() <= whole - 40 + 1
    assert card.lines[0] == "Up and down, about y" and card.lines[1].endswith("…")
    assert card.toolTip() == "Up and down, about y\nSideways, about z: nothing holds it"
    card.fit(20)  # no room for any of it, and nothing goes wrong
    grabbed(card)
    card.fit(1000)
    assert card.width() == whole and card.toolTip() == ""
    # a count is never cut: the words before it are
    card.say(READY, QColor("#8090A0"))
    wide = card.width()
    card.fit(wide - 60)
    assert card.lines[1].endswith("…") and card.width() <= wide - 60 + 1


# ---- the chips --------------------------------------------------------------------------------

@pytest.mark.parametrize("tone, ground, ink", [(CHOSEN, "accent", "onAccent"),
                                               (LOOK, "warning", "onWarning")])
def test_a_chip_and_its_stem_are_in_the_colour_of_its_wave(holder, look, tone, ground, ink):
    chip = LengthChip(holder)
    restyle_all(chip, look)
    chip.show_length("33.00 m sideways", tone)
    assert chip.accessibleName() == "33.00 m sideways"
    width, height = chip.tag_size()
    chip.put((200.0, 150.0), "up", (150.0, 80.0, width, height))
    chip.show()
    pixels = grabbed(chip)
    colour = hexed(look.color(ground))
    stem = pixels[int(height) + 20, :]  # a row across the stem alone
    assert colour_mask(colour, stem[None], tolerance=9).sum() == LengthChip.STEM_WIDTH == 2
    chip_area = pixels[2:int(height) - 2, 3:int(width) - 3]
    assert colour_mask(colour, chip_area, tolerance=9).mean() > 0.4
    assert colour_mask(hexed(look.color(ink)), chip_area, tolerance=90).sum() > 20  # its words


def test_the_selected_members_tag_keeps_its_thinner_stem(holder, look):
    tag = SelectionTag(holder)
    restyle_all(tag, look)
    tag.show_member(30, "Top chord")
    width, height = tag.tag_size()
    tag.put((200.0, 150.0), "up", (150.0, 80.0, width, height))
    tag.show()
    row = grabbed(tag)[int(height) + 20, :]
    assert colour_mask(hexed(look.color("accent")), row[None], tolerance=9).sum() == 1


# ---- the stepper ------------------------------------------------------------------------------

@pytest.fixture
def strip(holder):
    strip = Stepper(holder)
    strip.resize(700, strip.sizeHint().height())
    strip.show()
    return strip


def on(strip):
    """Which of its controls can be used: previous, play, next and the track."""
    return [part.isEnabled() for part in (strip.previous, strip.play, strip.next, strip.track)]


def test_the_strip_says_how_many_members_are_to_look_at_and_goes_to_the_first(strip, qtbot):
    strip.show_members(22, ("22", "members to look at"))
    assert (strip.words.count_text, strip.words.rest) == ("22", "members to look at")
    assert strip.count == 23 and strip.index == 0 and not strip.track.bare
    assert on(strip) == [False, True, True, True]
    assert strip.track.accessibleDescription() == "22 members to look at"
    assert strip.accessibleName() == "Members to look at stepper"
    assert strip.play.toolTip().startswith("Play through")


def test_the_strip_names_the_member_it_is_at(strip):
    strip.show_members(22, ("22", "members to look at"), 5, "Member 30")
    words = strip.words
    assert (words.noun, words.count_text, words.detail) == ("To look at", "6 / 22", "Member 30")
    assert strip.index == 6 and on(strip) == [True] * 4
    assert strip.track.accessibleDescription() == "Member 6 of 22 to look at, Member 30"
    strip.show_members(22, ("22", "members to look at"), 21, "Member 46")
    assert on(strip) == [True, True, False, True]  # the last


def test_with_none_to_look_at_the_strip_says_so_after_a_tick(strip, look):
    restyle_all(strip, look)
    strip.show_members(0, ("", "All 56 members are ready to check"))
    assert on(strip) == [False] * 4 and strip.track.bare
    assert strip.accessibleName() == "Members to look at stepper (none to look at, controls off)"
    words = strip.words
    ticked = words.natural()
    strip.show_members(0, ("", "All 56 members are ready to check"), ticked=False)
    assert ticked - words.natural() == pytest.approx(CHECK + CHECK_GAP)
    strip.show_loads("load case", ["Dead", "Crowd"], 1)  # and it steps through loads again
    assert not strip.track.bare and on(strip) == [True, True, False, True]
    assert words.rest == "" and not words.ticked


# ---- the list of grades -----------------------------------------------------------------------

GROUPS = (Choices("", "", (("None", "", ""),)),
          Choices("EN 10025-2, plates and shapes", "fy / fu, MPa",
                  tuple((f"S{fy}", f"S{fy}", f"{fy} / {fy + 145}") for fy in (235, 275, 355))),
          Choices("ASTM, shapes and plates", "Fy / Fu, MPa",
                  tuple((f"A{k}", f"A{k}", "345 / 450") for k in range(900, 912))))
LONG = (*GROUPS, Choices("Other", "", tuple((f"B{k}", f"B{k}", "") for k in range(60))))


@pytest.fixture
def opened(holder, qtbot):
    """opened(top): the list of ``groups``, opened for a box ``top`` px from the top of the screen,
    with S275 the choice made; the box; and what the list has said."""
    made = []

    def open_at(top, look="daylight", groups=GROUPS):
        screen = holder.screen().availableGeometry()
        holder.move(screen.left() + 20, screen.top() + top)
        row = QWidget(holder)
        row.setGeometry(10, 0, 240, 26)
        box = QWidget(row)
        box.setGeometry(90, 0, 150, 26)
        row.show()
        shown = GroupList(groups, "S275", "Grade", holder)
        restyle_all(shown, Look(look))
        said = []
        shown.chosen.connect(lambda read: said.append(read))
        shown.closed.connect(lambda: said.append("closed"))
        shown.open_under(box, row)
        made.append(shown)
        return shown, box, said

    yield open_at
    for shown in made:
        shown.close()


def test_the_list_opens_under_its_box_as_wide_as_its_row(opened):
    shown, box, _said = opened(40)
    under = box.mapToGlobal(QPoint(0, box.height())).y() + grouplist.GAP
    assert shown.geometry().top() == under and shown.width() == 240
    assert shown.x() == box.parentWidget().mapToGlobal(QPoint(0, 0)).x()
    assert shown.list.hasFocus() or shown.focusProxy() is shown.list
    assert shown.list.currentItem().text() == "S275"  # the choice made
    assert shown.list.accessibleName() == "Grade"
    assert shown.height() == shown.sizeHint().height()


def test_the_list_opens_over_its_box_where_the_screen_has_more_room_there(opened, holder):
    screen = holder.screen().availableGeometry()
    shown, box, _said = opened(screen.height() - 60)
    bottom = shown.geometry().bottom() + 1
    assert bottom == box.mapToGlobal(QPoint(0, 0)).y() - grouplist.GAP
    assert shown.geometry().top() >= screen.top()


@pytest.mark.parametrize("share, under", [(0.3, True), (0.9, False)])
def test_a_list_longer_than_the_screen_stays_on_it_and_shows_the_choice_made(opened, holder, share,
                                                                            under):
    screen = holder.screen().availableGeometry()
    shown, box, _said = opened(round(share * screen.height()), groups=LONG)
    assert shown.sizeHint().height() > screen.height() > 2 * grouplist.LEAST
    assert screen.contains(shown.geometry())
    assert (shown.y() > box.mapToGlobal(QPoint(0, 0)).y()) == under
    where = shown.list.visualItemRect(shown.list.currentItem())
    assert shown.list.currentItem().text() == "S275"
    assert shown.list.viewport().rect().contains(where)
    shown.list.verticalScrollBar().setValue(10_000)
    assert shown.list.visualItemRect(shown.choices()[-1]).bottom() <= shown.list.viewport().height()


def test_a_click_takes_a_choice_and_a_head_cant_be_taken(opened):
    shown, _box, said = opened(40)
    head, choice = shown.list.item(1), shown.list.item(4)
    assert (head.text(), choice.text()) == ("EN 10025-2, plates and shapes", "S355")
    port = shown.list.viewport()
    QTest.mouseClick(port, LEFT, pos=shown.list.visualItemRect(head).center())
    assert said == [] and shown.isVisible()
    QTest.mouseMove(port, shown.list.visualItemRect(choice).center())
    QTest.mouseClick(port, LEFT, pos=shown.list.visualItemRect(choice).center())
    assert said == ["closed", "S355"] and not shown.isVisible()


def test_the_keys_go_from_choice_to_choice_and_letters_to_the_next(opened):
    shown, _box, said = opened(40)
    QTest.keyClick(shown.list, Qt.Key.Key_Down)
    assert shown.list.currentItem().text() == "S355"
    QTest.keyClick(shown.list, Qt.Key.Key_Down)  # over the head
    assert shown.list.currentItem().text() == "A900"
    QTest.keyClicks(shown.list, "S2")
    assert shown.list.currentItem().text() in ("S235", "S275")
    QTest.keyClick(shown.list, Qt.Key.Key_Home)
    assert shown.list.currentItem().text() == "None"
    QTest.keyClick(shown.list, Qt.Key.Key_Return)
    assert said == ["closed", ""]


def test_escape_takes_nothing(opened):
    shown, _box, said = opened(40)
    QTest.keyClick(shown.list, Qt.Key.Key_Down)
    QTest.keyClick(shown.list, Qt.Key.Key_Escape)
    assert said == ["closed"] and not shown.isVisible()


def test_each_choice_tells_a_screen_reader_its_strengths(opened):
    shown, _box, _said = opened(40)
    item = shown.choices()[3]
    assert item.text() == "S355"
    assert item.data(Qt.ItemDataRole.AccessibleDescriptionRole) == "355 / 500 fy / fu, MPa"


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_choice_made_stands_on_the_soft_accent_and_the_corners_are_cut(opened, name):
    shown, _box, _said = opened(40, name)
    look = Look(name)
    pixels = grabbed(shown)
    where = shown.list.visualItemRect(shown.choices()[2])
    at = shown.list.mapTo(shown, where.center())
    panel, soft = look.color("panel"), look.color("accentSoft")
    alpha = soft.alphaF()
    wanted = QColor(*(round(a * alpha + b * (1 - alpha)) for a, b in zip(
        (soft.red(), soft.green(), soft.blue()), (panel.red(), panel.green(), panel.blue()),
        strict=True)))
    assert colour_mask(hexed(wanted), pixels[at.y() + 8:at.y() + 9, at.x() - 5:at.x() + 5],
                       tolerance=12).all()
    if look.px("r"):
        assert not shown.mask().contains(QPoint(0, 0))
    assert shown.mask().contains(QPoint(shown.width() // 2, 0))


# ---- symbols in headings ----------------------------------------------------------------------

def test_a_heading_keeps_the_case_of_the_symbol_in_it(look):
    words, symbol = look.label_runs("Resistance factors {φ}")
    assert words[0] == look.painted_label("Resistance factors ", 600, "lblSize")[1]
    assert words[0].upper() == "RESISTANCE FACTORS " and symbol[0] == "φ"
    assert words[1].letterSpacing() > 0 and symbol[1].letterSpacing() == 0
    assert words[2] == symbol[2] == 0.0


def test_a_symbols_subscript_is_smaller_and_lower(look):
    letter, below = look.label_runs("{f}_{y}")
    assert (letter[0], below[0]) == ("f", "y") and letter[2] == 0.0 < below[2] < 4.0
    assert below[1].pixelSize() < letter[1].pixelSize() or (
        below[1].pointSizeF() < letter[1].pointSizeF())
    [plain] = look.label_runs("Design code")  # with no symbol, as any other
    assert plain[0] == look.painted_label("Design code", 600, "lblSize")[1] and plain[2] == 0.0
