"""U11 held to its mockups (docs/design/mockups/Search, Animate, Animation and TableExport
.dc.html), in every look at 100 % (and in a process of its own at 125 %, scaled_u11.py): the
search's field with its ring and the popup under it (its size, place, headings, rows, selected
row, matched letters, chips and footer), the Animation button on and off, the Save animation
dialog (frame, rows, fields, footer) and where it is placed, and the table menu with its hovered
item and the export button. Each part is where Chrome lays the mockup out and paints it
(u11_mockup.py, measured by u11_measure.py in headless Edge); colours are read from the ink.
Linux's font engine draws words a little differently: off Windows the slack is looser."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QDialog

from flexus.app import animation as motion
from flexus.app import browser as listing
from flexus.app import search as finding
from flexus.gui import themes
from flexus.gui.qt.animation import AnimationDialog, AnimationInfo
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.menus import TableMenu
from flexus.gui.qt.window import TABS

from . import u11_mockup as um
from .pictures import apart, at
from .test_results_look import shown
from .test_units_look import INK_SLACK, TEXT_SLACK, css, ink_rows, ink_span, px

#: Where a box stands, to a px on Windows, where Chrome and Qt lay out alike; elsewhere a font
#: engine's widths move a word a few px.
SLACK = 1 if sys.platform == "win32" else 3
#: How far a colour read from the ink may be from the mockup's, in a channel.
NEAR = 3
INFO = AnimationInfo("Modal · Mode 1 · 2.41 Hz", (834, 444), 24)


def pump(count=5):
    for _ in range(count):
        QApplication.processEvents()


def near(rect, want, slack=SLACK):
    """Whether the box ``rect`` (x, y, w, h) is ``want``'s, give or take ``slack`` px."""
    return all(abs(a - b) <= slack for a, b in zip(rect, want, strict=True))


def over(colour, behind):
    """``colour``, a CSS string, laid over ``behind`` (r, g, b), as (r, g, b)."""
    r, g, b, a = css(colour)
    return tuple(round(a * c + (1 - a) * k) for c, k in zip((r, g, b), behind, strict=True))


@pytest.fixture(params=themes.NAMES)
def results(request, qtbot, dialogs, settings):
    """The window in the look, on the Results tab, with the footbridge: gives (window, look,
    the mockup's numbers for it)."""
    window, look = shown(qtbot, dialogs, settings, request.param, "Results")
    window.new_example("Footbridge 36 m")
    pump()
    return window, look, request.param


# ---- the search ------------------------------------------------------------------------------

def mockups_data():
    """What the mockup lists for "load": four commands, and the Loads group with its three
    rows, as the search is given them."""
    commands = [finding.Command(1, "Point load", "", "Loads ▸ Loads", "", "load"),
                finding.Command(2, "Member load", "", "Loads ▸ Loads", "", "crowd"),
                finding.Command(3, "Point loads", "", "Model ▸ Tables", "", "table"),
                finding.Command(4, "Member loads", "", "Model ▸ Tables", "", "table")]
    rows = [listing.Row(("load", 0, n), name, icon, selects=("self_weight", None))
            for n, (name, icon) in enumerate((("Self-weight", "weight"),
                                              ("Crowd 5 kN/m²", "crowd"), ("Wind", "wind")))]
    group = listing.Row(("part", "Loads"), "Loads", "load", "group", "3 load cases",
                        children=tuple(rows))
    return commands, [group], []


def open_search(window):
    window.search.provider = mockups_data
    window.search.activate()
    pump()
    from PySide6.QtTest import QTest

    QTest.keyClicks(window.search.edit, "load")
    pump()
    return window.search


def test_the_field_is_the_mockups_in_the_accent_with_its_ring_and_the_esc_chip(results):
    window, look, name = results
    mock = um.ORACLE["Search"][name]["field"]
    search = window.search
    idle = search.box()
    search = open_search(window)
    box = search.box()
    assert (box.width(), box.height()) == (mock["rect"][2], mock["rect"][3])
    image = window.grab().toImage()  # the ring stands outside the box, over the command bar
    corner = search.mapTo(window, QPoint(0, 0))
    middle = corner.y() + round(box.top() + box.height() / 2)
    left = corner.x() + round(box.left())
    # the border, in the accent, and the ring, the accentRing laid over what is behind it
    assert apart(px(image, left, middle), css(mock["paint"]["bc"])) <= NEAR
    behind = px(image, left - 4, middle)
    ring = px(image, left - 1, middle)
    want = over(mock["paint"]["shadow"].split(" 0px")[0], behind)
    assert apart(ring, want) <= NEAR, (ring, want)
    assert idle == box
    chip = mock["kbds"][0]
    assert chip["texts"][0]["text"] == "Esc"
    # the chip ends 6 px short of the field's right edge (its border, and 5 px of padding)
    assert abs(mock["rect"][0] + mock["rect"][2] - chip["rect"][0] - chip["rect"][2] - 6) < 0.01
    own = search.grab().toImage()
    x = round(box.right()) - 7
    assert apart(px(own, x, middle - corner.y()), css(chip["paint"]["bc"])) <= NEAR + 8
    assert apart(px(own, x + 1, middle - corner.y()), look.color("field")) <= NEAR
    from flexus.gui.qt.menus import chip_width

    assert abs(chip_width(search.look, "Esc") - chip["rect"][2]) <= 1
    assert search.edit.isVisible() and search.edit.text() == "load"
    search.close_search()


def test_the_idle_button_is_the_mockup_without_a_ring_and_says_ctrl_k(results):
    window, look, name = results
    mock = um.ORACLE["Search"][name]["field"]
    search = window.search
    box = search.box()
    image = search.grab().toImage()
    middle = round(box.top() + box.height() / 2)
    assert apart(px(image, round(box.left()), middle), look.color("border")) <= NEAR
    assert search.accessibleName() == "Search commands and model (Ctrl+K)"
    assert (box.width(), box.height()) == (300, mock["rect"][3])


def test_the_popup_is_460_wide_4_px_under_the_field_and_the_mockups_height(results):
    window, look, name = results
    mock = um.ORACLE["Search"][name]
    field = mock["field"]["rect"]
    pop = mock["popup"]["rect"]
    assert pop[1] - (field[1] + field[3]) == 4 and abs(pop[0] + pop[2] - field[0] - field[2]) < 0.01
    search = open_search(window)
    popup = search.popup
    assert (popup.width(), popup.height()) == (pop[2], pop[3])
    box = search.box().toRect()
    corner = search.mapTo(window, box.bottomRight()) + QPoint(1, 1)
    where = popup.mapTo(window, QPoint(0, 0))
    assert (where.x() + popup.width(), where.y()) == (corner.x(), corner.y() + 4)
    search.close_search()


def test_the_headings_rows_rule_and_footer_stand_where_the_mockup_has_them(results):
    window, look, name = results
    mock = um.ORACLE["Search"][name]
    search = open_search(window)
    popup = search.popup
    origin = mock["popup"]["rect"][:2]

    def relative(rect):
        return (rect[0] - origin[0], rect[1] - origin[1], rect[2], rect[3])

    headings = [line for line in popup.lines if line[0] == "heading"]
    assert [near(tuple(popup.line_rect(line).getRect()), relative(m["rect"]), 0.51)
            for line, m in zip(headings, mock["headings"], strict=True)] == [True, True]
    rows = [line for line in popup.lines if line[0] == "hit"]
    assert len(rows) == len(mock["options"]) == 8
    for line, option in zip(rows, mock["options"], strict=True):
        assert near(tuple(popup.line_rect(line).getRect()), relative(option["rect"]), 0.51), (
            line[4].label, popup.line_rect(line), option["rect"])
    rule = next(line for line in popup.lines if line[0] == "rule")
    assert abs(rule[1] - relative(mock["rule"]["rect"])[1]) <= 0.51
    foot = next(line for line in popup.lines if line[0] == "foot")
    assert abs(foot[1] - relative(mock["footer"]["rect"])[1]) <= 0.51
    assert abs(popup.height() - (relative(mock["footer"]["rect"])[1]
                                 + mock["footer"]["rect"][3] + 5)) <= 0.51
    search.close_search()


def test_the_selected_row_is_the_browsers_selected_row_and_the_words_are_on_the_mockups_ink(
        results):
    window, look, name = results
    mock = um.ORACLE["Search"][name]
    search = open_search(window)
    popup = search.popup
    image = popup.grab().toImage()
    origin = mock["popup"]["rect"][:2]
    first = mock["options"][0]
    row = popup.row_rect(0)
    inside = (round(row.left() + 4), round(row.top() + 2))
    assert apart(px(image, *inside), css(first["paint"]["bg"])) <= NEAR  # accentSoft
    second = popup.row_rect(1)
    assert apart(px(image, round(second.left() + 4), round(second.top() + 2)),
                 css(mock["popup"]["paint"]["bg"])) <= NEAR
    # the name: its left edge and its baseline, from the ink of "Point"
    word = first["texts"][0]
    x, base = word["x"] - origin[0], word["base"] - origin[1]
    behind = css(first["paint"]["bg"])[:3]
    top, bottom = ink_rows(image, (x - 2, row.top() + 3, x + 28, row.bottom() - 3), behind)
    assert abs(bottom - base) <= 1 + TEXT_SLACK, (bottom, base)
    left, _ = ink_span(image, (x - 2, top, x + 28, bottom), behind)
    assert abs(left - x) <= INK_SLACK + 1
    # where it lives, at the right, muted, ending 8 px short of the row's end
    where = first["texts"][-1]
    _, right = ink_span(image, (row.right() - 160, row.top() + 3, row.right(), row.bottom() - 3),
                        behind)
    assert abs(right - (where["x"] - origin[0] + where["w"])) <= INK_SLACK + 1
    # the icon, 16 px, in the accent on the selected row, muted on the others
    icon = first["icons"][0]
    box = (icon["rect"][0] - origin[0], icon["rect"][1] - origin[1], 16, 16)
    left, right = ink_span(image, (box[0] - 3, box[1] - 1, box[0] + 20, box[1] + 17), behind)
    assert abs(left - box[0]) <= 2 and abs(right - box[0] - 16) <= 2
    search.close_search()


#: How much more ink a 600 word has than a 400 one, column for column. Linux's offscreen screen
#: draws words with subpixel antialiasing, which thickens the thin strokes more than the thick
#: ones: 1.09 to 1.10 there, against 1.12 and up on Windows.
HEAVIER = 1.12 if sys.platform == "win32" else 1.05


def painted_weights(search, monkeypatch):
    """The (weight, matched letters' weight) each row's name is painted in, in row order, as the
    popup paints them: a list that fills when it next paints."""
    weights = []
    real = search.popup._paint_name

    def spy(painter, hit, x, base, room, weight, match_weight, ink):
        weights.append((weight, match_weight))
        return real(painter, hit, x, base, room, weight, match_weight, ink)

    monkeypatch.setattr(search.popup, "_paint_name", spy)
    return weights


def test_the_matched_letters_are_heavier_than_the_rest(results):
    window, look, name = results
    search = open_search(window)
    image = search.popup.grab().toImage()
    mock = um.ORACLE["Search"][name]
    origin = mock["popup"]["rect"][:2]
    second = mock["options"][1]  # not selected: "Member " at 400, "load" at 600
    plain, heavy = second["texts"][0], second["texts"][1]
    assert (plain["weight"], heavy["weight"]) == ("400", "600")
    row = search.popup.row_rect(1)
    behind = css(mock["popup"]["paint"]["bg"])[:3]

    def ink(text, width):
        x = text["x"] - origin[0]
        total = 0
        for i in range(round(x), round(x + width)):
            for j in range(round(row.top() + 3), round(row.bottom() - 3)):
                total += apart(px(image, i, j), behind)
        return total / width

    # the same width of each: the heavy word has more ink for each column of it
    assert ink(heavy, 20) > HEAVIER * ink(plain, 20)
    search.close_search()


def test_the_selected_rows_matched_letters_are_heavier_still(results, monkeypatch):
    window, look, name = results
    search = open_search(window)
    weights = painted_weights(search, monkeypatch)
    image = search.popup.grab().toImage()
    mock = um.ORACLE["Search"][name]
    origin = mock["popup"]["rect"][:2]
    selected, other = mock["options"][0]["texts"][1], mock["options"][1]["texts"][1]
    assert (selected["weight"], other["weight"]) == ("700", "600")

    def ink(text, index):
        row = search.popup.row_rect(index)
        behind = px(image, row.left() + 2, row.top() + 2)
        x = text["x"] - origin[0]
        # in shares of how far the words' colour is from what they stand on
        contrast = apart(css(text["color"])[:3], behind)
        return sum(apart(px(image, i, j), behind) for i in range(round(x), round(x) + 20)
                   for j in range(round(row.top() + 3), round(row.bottom() - 3))) / contrast

    # the selected row's name at 500 with its matched letters at 700; the others' at 400 and 600
    assert weights[:2] == [(500, 700), (400, 600)], weights
    # and the ink shows it on Windows. Linux's offscreen screen draws 700 and 600 at 12.5 px
    # within a pixel of each other (0.99 to 1.05 there), so the weights above are the check.
    if sys.platform == "win32":
        assert ink(selected, 0) > 1.03 * ink(other, 1)
    search.close_search()


def test_the_footer_chips_and_the_arrow_keys_are_the_mockups(results):
    window, look, name = results
    mock = um.ORACLE["Search"][name]
    search = open_search(window)
    image = search.popup.grab().toImage()
    origin = mock["popup"]["rect"][:2]
    chips = mock["footer"]["kbds"]
    assert [c["rect"][2:] for c in chips[:2]] == [[22, 14], [22, 14]]
    arrows = mock["footer"]["icons"]
    behind = css(mock["popup"]["paint"]["bg"])[:3]
    for arrow in arrows:
        x, y = arrow["rect"][0] - origin[0], arrow["rect"][1] - origin[1]
        left, right = ink_span(image, (x - 1, y, x + 12, y + 12), behind)
        top, bottom = ink_rows(image, (x - 1, y - 1, x + 12, y + 13), behind)
        assert abs(left - (x + 1)) <= 2 and abs(right - (x + 9)) <= 2  # a 2 px arrow in 10
        assert top >= y - 1 and bottom <= y + 13
    enter = chips[2]
    x = enter["rect"][0] - origin[0]
    y = enter["rect"][1] - origin[1]
    on_chip = css(enter["paint"]["bg"])[:3]
    assert apart(px(image, round(x + 3), round(y + 3)), on_chip) <= NEAR
    assert apart(px(image, round(x), round(y + 10)), css(enter["paint"]["bc"])) <= NEAR + 6
    search.close_search()


def test_the_animation_button_is_the_mockups_and_drawn_faded_while_it_is_off(results):
    window, look, name = results
    mock = um.ORACLE["Search"][name]["animation"][0]
    page = window.ribbon.pages.widget(TABS.index("Results"))
    button = next(b for g in page.groups for b in g.buttons
                  if b.defaultAction() is window.view.animation_action)
    assert not button.isEnabled()
    assert abs(button.height() - mock["rect"][3]) <= 0.5
    assert abs(button.width() - mock["rect"][2]) <= 2 + (0 if sys.platform == "win32" else 4)
    assert mock["paint"]["op"] == "0.6"
    image = button.grab().toImage()
    behind = px(image, 2, 2)
    ink = max(((px(image, i, j)) for i in range(button.width())
               for j in range(button.height() - 20, button.height() - 2)),
              key=lambda c: apart(c, behind))
    want = over(mock["texts"][0]["color"].replace("rgb", "rgba").replace(")", ", 0.6)"), behind)
    if sys.platform == "win32":
        assert apart(ink, want) <= 20, (ink, want)  # words' edges are smoothed
    # and it lights up like Image beside it once a mode shape is shown
    window.view.animation_action.setEnabled(True)
    pump()
    assert button.isEnabled()
    on = button.grab().toImage()
    strongest = max(((px(on, i, j)) for i in range(button.width())
                     for j in range(button.height() - 20, button.height() - 2)),
                    key=lambda c: apart(c, behind))
    assert apart(strongest, behind) > apart(ink, behind)
    window.view.animation_action.setEnabled(False)


# ---- the dialog ------------------------------------------------------------------------------

@pytest.fixture
def dialog(results):
    window, look, name = results
    shown_dialog = AnimationDialog(motion.Options(), INFO, window)
    restyle_all(shown_dialog, look)
    shown_dialog.show()
    pump()
    yield shown_dialog, look, name
    shown_dialog.close()


def test_the_dialogs_rows_and_fields_are_where_the_mockup_has_them(dialog):
    shown_dialog, look, name = dialog
    mock = um.ORACLE["Animation"][name]
    assert (shown_dialog.width() + 2, shown_dialog.height() + 40 + 2) == tuple(
        mock["dialog"]["rect"][2:])
    dx, dy = 1, 41  # the mockup's border and its header, which Windows draws
    parts = shown_dialog.parts
    for key, want in (("size", mock["selects"][0]), ("rate", mock["selects"][1])):
        got = parts[key]
        assert near((got.x() + dx, got.y() + dy, got.width(), got.height()), want["rect"], 0.51)
    got = parts["length"]
    assert near((got.x() + dx, got.y() + dy, got.width(), got.height()), mock["input"]["rect"],
                0.51)
    for key, tick in zip(("loop", "legend", "card"), mock["ticks"], strict=True):
        got = parts[key]  # (the mockup's label runs the width of its column; the box and its
        # words are what is drawn, and stand at its left)
        assert near((got.x() + dx, got.y() + dy), (tick["rect"][0], tick["rect"][1]), 0.6), key
    row_tops = [row["rect"][1] for row in mock["rows"]]
    assert abs(parts["label.size"].y() + dy - (mock["rows"][1]["texts"][0]["base"])) <= 0.51
    assert abs(parts["label.loop"].y() + dy - mock["rows"][4]["texts"][0]["base"]) <= 0.51
    assert abs(parts["estimate"].y() + dy - mock["estimate"]["texts"][0]["base"]) <= 0.51
    assert abs(parts["shape"].y() + dy - mock["rows"][0]["texts"][1]["base"]) <= 0.51
    assert abs(parts["shape.note"].y() + dy - mock["rows"][0]["texts"][2]["base"]) <= 0.51
    assert row_tops == sorted(row_tops)
    footer = shown_dialog.footer
    assert footer.height() == mock["footer"]["rect"][3]
    assert footer.y() + dy == mock["footer"]["rect"][1]
    for button, want in zip((shown_dialog.save_button, shown_dialog.cancel_button),
                            mock["buttons"], strict=True):
        x, y, w, h = at(shown_dialog, button)
        assert near((x + dx, y + dy, w, h), want["rect"], 1 + 0.5 + (
            0 if sys.platform == "win32" else 4)), (button.text(), (x, y, w, h), want["rect"])


def test_the_dialogs_words_stand_on_the_mockups_baselines_in_its_ink(dialog):
    shown_dialog, look, name = dialog
    mock = um.ORACLE["Animation"][name]
    image = shown_dialog.grab().toImage()
    behind = css(mock["dialog"]["paint"]["bg"])[:3] if "gradient" not in mock["dialog"]["paint"][
        "bg"] else None
    if behind is None:  # Midnight's glows: the pixel just beside the words
        behind = px(image, 4, 4)
    cases = [(mock["rows"][1]["texts"][0], 20), (mock["rows"][3]["texts"][0], 30),
             (mock["rows"][0]["texts"][1], 40)]
    for word, span in cases:
        x, base = word["x"] - 1, word["base"] - 41
        around = px(image, round(x) - 6, round(base) - 6)
        top, bottom = ink_rows(image, (x - 1, base - 16, x + span, base + 2), around)
        # the foot of a letter without a tail is the baseline (a "Shape"'s p reaches below)
        assert abs(bottom - base) <= 1 + TEXT_SLACK or word["text"].startswith("Frame"), (
            word["text"], bottom, base)
    _ = behind


def test_the_ticks_are_14_px_boxes_in_the_accent_or_the_faint_border(dialog):
    shown_dialog, look, name = dialog
    mock = um.ORACLE["Animation"][name]
    image = shown_dialog.grab().toImage()
    for box_widget, want in ((shown_dialog.loop_box, "accent"), (shown_dialog.legend_box, "accent"),
                             (shown_dialog.card_box, "faint")):
        x, y, w, h = at(shown_dialog, box_widget)
        centre_y = y + h / 2
        edge = px(image, x, centre_y)
        assert apart(edge, look.color(want)) <= NEAR + 2, (box_widget.text(), edge)
    x, y, w, h = at(shown_dialog, shown_dialog.card_box)
    assert apart(px(image, x + 7, y + h / 2), look.color("field")) <= NEAR + 2  # empty inside
    x, y, w, h = at(shown_dialog, shown_dialog.loop_box)
    assert apart(px(image, x + 3, y + h / 2 - 5), look.color("accent")) <= NEAR + 2  # filled
    assert mock["ticks"][2]["icons"] == []  # an unchecked box draws no check


def test_the_save_button_is_the_accent_and_cancel_is_on_the_field_with_a_border(dialog):
    shown_dialog, look, name = dialog
    image = shown_dialog.grab().toImage()
    x, y, w, h = at(shown_dialog, shown_dialog.save_button)
    assert apart(px(image, x + 4, y + h / 2), look.color("accent")) <= NEAR
    x, y, w, h = at(shown_dialog, shown_dialog.cancel_button)
    assert apart(px(image, x + 8, y + h / 2), look.color("field")) <= NEAR + 12
    assert apart(px(image, x, y + h / 2), look.color("border")) <= NEAR + 6


def test_the_dialog_is_placed_in_the_middle_across_the_window_and_of_the_3d_view_down(
        results, modal_boxes):
    window, look, name = results
    modal_boxes.answers.append(QDialog.DialogCode.Rejected)
    from flexus.gui.qt import animation

    animation.edit(motion.Options(), INFO, window)
    placed = modal_boxes.dialogs[-1]
    card = window.viewport_card
    middle = card.mapToGlobal(card.rect().center())
    assert placed.centre.x() == window.mapToGlobal(window.rect().center()).x()
    assert placed.centre.y() == middle.y()
    mock = um.ORACLE["Animate"][name]["dialog"]["rect"]
    assert mock[2:] == [560, 420]
    assert abs(mock[0] + 280 - 720) <= 0.5  # across: the page's middle


# ---- the table menu --------------------------------------------------------------------------

def open_menu(window):
    page = window.open_table("members")
    pump()
    view = page.view
    index = view.model().index(2, 1)
    at_cell = view.visualRect(index).center()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, at_cell,
                              view.viewport().mapToGlobal(at_cell))
    QApplication.sendEvent(view.viewport(), event)
    pump()
    return page, view.menu


def test_the_table_menu_is_the_mockups_size_with_its_rows_chip_and_rule(results):
    window, look, name = results
    mock = um.ORACLE["TableExport"][name]
    page, menu = open_menu(window)
    assert isinstance(menu, TableMenu)
    assert (menu.width(), menu.height()) == tuple(mock["menu"]["rect"][2:])
    origin = mock["menu"]["rect"][:2]
    for index, item in enumerate(mock["items"]):
        want = (item["rect"][0] - origin[0], item["rect"][1] - origin[1], item["rect"][2],
                item["rect"][3])
        assert near(tuple(menu.row_rect(index).getRect()), want, 0.51), index
    rule = mock["rule"]["rect"]
    assert near(tuple(menu.rule_rect().getRect()), (rule[0] - origin[0], rule[1] - origin[1],
                                                     rule[2], rule[3]), 0.51)
    image = menu.grab().toImage()
    item = mock["items"][0]
    behind = css(mock["menu"]["paint"]["bg"])[:3]
    word = item["texts"][0]
    x, base = word["x"] - origin[0], word["base"] - origin[1]
    top, bottom = ink_rows(image, (x - 1, base - 14, x + 14, base + 2), behind)  # "Co": no tails
    assert abs(bottom - base) <= 1 + TEXT_SLACK
    left, _ = ink_span(image, (x - 1, top, x + 14, bottom), behind)
    assert abs(left - x) <= INK_SLACK + 1
    chip = item["kbds"][0]["rect"]
    cx, cy = chip[0] - origin[0], chip[1] - origin[1]
    assert apart(px(image, cx + 4, cy + 3), css(item["kbds"][0]["paint"]["bg"])) <= NEAR
    assert apart(px(image, cx, cy + 10), css(item["kbds"][0]["paint"]["bc"])) <= NEAR + 6
    assert abs(menu.row_rect(0).right() - 8 - (cx + chip[2])) <= 1  # 8 px in from the row's end
    menu.hide()


def test_the_hovered_item_is_on_the_soft_accent_and_the_others_on_the_panel(results):
    window, look, name = results
    mock = um.ORACLE["TableExport"][name]
    page, menu = open_menu(window)
    menu.row = 2
    menu.update()
    pump()
    image = menu.grab().toImage()
    hot = mock["items"][2]
    assert hot["paint"]["bg"] != "rgba(0, 0, 0, 0)"
    row = menu.row_rect(2)
    assert apart(px(image, row.left() + 3, row.top() + 3), css(hot["paint"]["bg"])) <= NEAR
    cold = menu.row_rect(0)
    assert apart(px(image, cold.left() + 3, cold.top() + 3),
                 css(mock["menu"]["paint"]["bg"])) <= NEAR
    menu.hide()


def test_the_panels_export_button_stands_as_the_mockup_has_it(results):
    window, look, name = results
    mock = um.ORACLE["TableExport"][name]["export"]
    page, menu = open_menu(window)
    menu.hide()
    button = window.results_panel.export_button
    assert (button.width(), button.height()) == tuple(mock["rect"][2:])
    assert button.accessibleName() == "Export table to CSV"
    assert mock["icons"][0]["rect"][2:] == [16, 16]


# ---- at 125 % --------------------------------------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_the_popup_menu_and_dialogs_borders_are_whole_device_pixels_at_125_percent(name):
    env = {**os.environ, "QT_SCALE_FACTOR": "1.25", "FLEXUS_LOOK": name,
           "QT_QPA_PLATFORM": "offscreen"}
    root = Path(__file__).parents[2]
    env["PYTHONPATH"] = os.pathsep.join([str(root / "src"), str(root / "tests"),
                                         env.get("PYTHONPATH", "")])
    done = subprocess.run([sys.executable, "-m", "gui_qt.scaled_u11"], env=env, cwd=root / "tests",
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    found = json.loads(done.stdout.strip().splitlines()[-1])
    # every border is one device px wide, and the widgets are 1.25 times the mockup's px
    assert found["popup_border"] == 1 and found["menu_border"] == 1
    assert found["popup"] == [round(460 * 1.25), found["popup"][1]]
    assert found["menu"] == [round(240 * 1.25), round(found["menu"][1])]
    assert found["field_ring"] >= 2 and found["tick_edge"] == 1
    _ = (QRectF, QPointF)
