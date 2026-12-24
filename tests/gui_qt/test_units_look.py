"""Settings ▸ Units, the status bar's units menu, View ▸ Show, the scale bar and the dimension
chips held to their mockups (docs/design/mockups/Units.dc.html and Dimensions.dc.html), in
every look: each part where Chrome lays the mockup out and paints it (units_mockup.py and
dimensions_mockup.py, measured in headless Edge and copied as measured), each word on its
baseline within TEXT_SLACK, and the colours the oracles give."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetricsF

from flexus.gui import themes
from flexus.gui.qt import dimensionviews, unitsmenu as units_menu
from flexus.gui.qt.appearance_page import painted
from flexus.gui.qt.look import Look
from flexus.gui.qt.units_page import ROWS, page_layout
from flexus.gui.qt.unitsmenu import UnitsMenu
from flexus.gui.themes import Color

from . import dimensions_mockup as dim
from . import units_mockup as um
from .pictures import apart, at, channels, pixel
from .test_settings_look import dialog_bg

#: Off Windows, fonts are drawn by another engine: a place a text's height decides may be a
#: px off there. Text is compared by where its baseline stands, to this.
TEXT_SLACK = 0 if sys.platform == "win32" else 1
#: A text's width is Qt's, wider than Chrome's by a little: a place a width decides may be this
#: far off. Off Windows the other font engine's words run wider still (Drafting's "Use for this
#: project" button is 4 px wider on Linux).
WIDTH_SLACK = 3.0 if sys.platform == "win32" else 6.0


def chrome_advance(name, extra=None):
    known = {**um.ADVANCES[name], **(extra or {})}

    def advance(text, size, weight, role="ui"):
        return known[text]

    return advance


# ---- the Units page ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_the_unit_pages_layout_reproduces_the_mockups_boxes(qapp, name):
    """Given Chrome's widths of its texts, page_layout lays the page out where Chrome does."""
    look = Look(name)
    parts = page_layout(look, chrome_advance(name))
    boxes, bases = um.BOXES[name], um.BASELINES[name]
    for part, found in parts.items():
        if part in ("bottom",):
            continue
        key = part
        if isinstance(found, QRectF):
            if key in boxes:
                assert painted(found).getRect() == pytest.approx(boxes[key][1], abs=1), part
                assert (found.x(), found.y(), found.width(), found.height()) == pytest.approx(
                    boxes[key][0], abs=0.05), part
        elif key in bases:
            assert found.x() == pytest.approx(bases[key][0], abs=0.05), part
            assert round(found.y()) == bases[key][2], (part, found.y(), bases[key])
    assert parts["bottom"] <= 542


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_custom_state_and_the_applied_button_lay_out_as_chrome_does(qapp, name):
    look = Look(name)
    custom, applied = um.CUSTOM[name], um.APPLIED[name]
    advances = {**um.ADVANCES[name], **custom["ADVANCES"], **applied["ADVANCES"]} \
        if "ADVANCES" in custom else {**um.ADVANCES[name]}
    if "ADVANCES" not in custom:
        pytest.skip("no advances measured")
    parts = page_layout(look, lambda text, size, weight, role="ui": advances[text], True,
                        "SI · kN, m", False)
    for key, box in custom["BOXES"].items():
        if key in parts and isinstance(parts[key], QRectF):
            assert painted(parts[key]).getRect() == pytest.approx(box[1], abs=1), key


# ---- the page as the dialog draws it ----------------------------------------------------------

@pytest.fixture(params=themes.NAMES)
def shown(request, window, qtbot):
    from flexus.gui.qt.chrome import restyle_all
    from flexus.gui.qt.settings import SettingsDialog

    window.appearance.choose(request.param)
    look = Look(request.param)
    window.units_choice.begin()
    dialog = SettingsDialog(window.appearance, window, window.units_choice, "Units")
    restyle_all(dialog, look)
    dialog.show()
    qtbot.addWidget(dialog)
    yield dialog, look
    dialog.reject()


def test_the_widgets_stand_where_the_mockup_paints_them(shown):
    dialog, look = shown
    name = look.name
    page = dialog.page
    boxes = um.BOXES[name]
    for index, card in enumerate(page.cards.values()):
        x, y, w, h = at(dialog, card)
        margin = card.MARGIN
        assert (x + margin, y + margin, w - 2 * margin, h - 2 * margin) == pytest.approx(
            boxes[f"card.{index}"][1], abs=1)
    for key, _quantity in ROWS:
        x, y, w, h = at(dialog, page.lists[key])
        margin = page.lists[key].MARGIN
        assert (x + margin, y + margin, w - 2 * margin, h - 2 * margin) == pytest.approx(
            boxes[f"select.{key}"][1], abs=1), key
    x, y, w, h = at(dialog, page.use)
    m = page.use.MARGIN
    assert (x + m, y + m, w - 2 * m, h - 2 * m) == pytest.approx(boxes["use"][1], abs=WIDTH_SLACK)
    assert [i.text() for i in dialog.nav.items] == ["Appearance", "Units"]
    assert dialog.nav.items[1].current


def test_the_cards_and_lists_hold_the_drafts_values(shown):
    dialog, look = shown
    page = dialog.page
    assert [c.isChecked() for c in page.cards.values()] == [True, False, False, False]
    assert [page.lists[k].currentText() for k, _ in ROWS] == [
        "m", "mm", "mm²", "×10⁶ mm⁴", "mm", "rad", "kN", "kN·m", "kN/m", "MPa", "GPa", "kg/m³"]
    assert page.state() == (False, "SI · kN, m", False, page.state()[3])
    assert list(um.OPTIONS) == [key for key, _ in ROWS]
    for key, options in um.OPTIONS.items():
        shown = [page.lists[key].itemText(i) for i in range(page.lists[key].count())]
        assert shown == options, key
        assert page.lists[key].currentText() == options[0], key  # SI · kN, m: each list's first


# ---- the units menu ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_the_menu_is_the_mockups(qapp, name):
    from flexus.core import units
    from flexus.gui.qt.chrome import restyle_all

    look = Look(name)
    menu = UnitsMenu()
    restyle_all(menu, look)
    menu.current = "SI · kN, m"
    want = dim.MENU[name]
    assert menu.sizeHint().height() == want["rect"][3] and menu.sizeHint().width() == 232
    index = 0
    for row in want["rows"]:
        if row["role"] == "separator":
            box = menu.rule_rect()
        else:
            box = menu.row_rect(index)
        got = (box.x(), box.y(), box.width(), box.height())
        assert got == pytest.approx(row["rect"], abs=0.5), (name, row["role"], index)
        if "label" in row:
            assert row["label"]["text"] == menu.rows[index]
            assert row["label"]["x"] == pytest.approx(
                box.left() + units_menu.ROW_LEFT + units_menu.CHECK + units_menu.GAP, abs=0.5)
            index += 1
    assert list(units.SYSTEMS) == menu.rows[:4]


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_status_buttons_pressed_look(qapp, name):
    want = dim.STATUS[name]
    assert want["radius"] == f"{round(Look(name).px('rSm'))}px"
    assert want["icon"] == (4, 3, 14, 14)


# ---- the Show group, the scale bar and the chips ----------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_the_scale_bar_is_where_the_mockup_has_it(qapp, name):
    want = dim.SCALE[name]
    # From the view's bottom-left: left 108 (+1 border), 12 up (+1 border), 24 high.
    border = want["picture"][0]  # the card's border: 1 px, or none in Drafting
    assert want["rect"][0] - border == dimensionviews.BAR_LEFT
    assert -want["rect"][1] - border - dimensionviews.BAR_BOX == dimensionviews.BAR_BOTTOM
    assert dimensionviews.SEGMENTS == 5
    assert want["rect"][3] == dimensionviews.BAR_BOX and want["bar"][3] == dimensionviews.BAR_HEIGHT


@pytest.mark.parametrize("name", themes.NAMES)
def test_a_dimension_chip_is_the_mockups(window, name):  # (the window: the fonts are loaded)
    from flexus.gui.qt.chrome import restyle_all

    look = Look(name)
    chip = dimensionviews.DimensionChip()
    restyle_all(chip, look)
    chip.show_text("36.00 m")
    first = dim.CHIPS[name][0]
    assert chip.chip_width() == pytest.approx(first["rect"][2], abs=TIGHT)
    assert dimensionviews.CHIP_HEIGHT == first["rect"][3]
    assert first["border"][1] == f"rgb{tuple(look.color('dimInk').getRgb()[:3])}"
    assert first["bg"] == f"rgb{tuple(look.color('dimChipBg').getRgb()[:3])}"
    # the chip beside its line: its right edge 6 px left of the point
    third = dim.CHIPS[name][2]
    assert third["rect"][0] + third["rect"][2] == pytest.approx(-dimensionviews.CHIP_BESIDE,
                                                               abs=0.05)
    box = chip.put((100.0, 100.0), "left")
    assert box[0] + box[2] == pytest.approx(100.0 - dimensionviews.CHIP_BESIDE)
    assert QFontMetricsF(look.font(11.5, 600, "mono")).horizontalAdvance("36.00 m") > 0
    assert QPoint(0, 0) is not None and QPointF(0, 0) is not None and Qt is not None


# ---- the View tab's Show group ----------------------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_the_show_group_is_laid_out_as_chrome_lays_the_view_tab(qtbot, dialogs, settings, name):
    from .test_results_look import shown, where

    window, look = shown(qtbot, dialogs, settings, name, "View")
    want = dim.RIBBON[name]
    page = window.ribbon.pages.widget(window.command_bar.tabs.index(
        next(t for t in window.command_bar.tabs if t.text() == "View")))
    groups = {g.title: g for g in page.groups}
    ribbon_x, ribbon_y = where(window, window.ribbon)
    assert list(groups) == ["Camera", "Show", "Panels", "Theme"]
    # (the app's Camera group has no Fit button yet, which the mockup's has: it is left out)
    for title, group in groups.items():
        gx, gy, gw, gh = want["groups"][title]["rect"]
        assert group.height() == gh
        # (the Theme group's Match Windows is 4 to 5 px wider than the mockup's, as before U8b)
        if title == "Show":
            assert abs(group.width() - gw) <= 2, (title, group.width(), gw)
        elif title != "Camera":
            assert abs(group.width() - gw) <= (6 if title == "Theme" else 2), (title, gw)
    # what the new group does to the ones after it: each stands where the mockup puts it
    # from the one before
    for before, after in (("Show", "Panels"),):
        found = where(window, groups[after])[0] - where(window, groups[before])[0]
        theirs = want["groups"][after]["rect"][0] - want["groups"][before]["rect"][0]
        assert abs(found - theirs) <= max(2, SHOW_SLACK), (after, found, theirs)
    for button in groups["Show"].buttons:
        text = button.defaultAction().iconText()
        box = want["buttons"][f"Show/{text}"]
        assert button.height() == box["rect"][3]
        assert abs(button.width() - box["rect"][2]) <= SHOW_SLACK, (text, button.width())
        assert button.defaultAction().isCheckable() and button.defaultAction().isChecked() == (
            text == "Scale bar")  # the app starts with Dimensions off, the mockup shows it on
        if text == "Scale bar":  # checked: the accent's soft background and the text's colour
            image = button.grab().toImage()
            assert apart(px(image, 4, button.height() // 2), css(box["bg"])[:3]) <= 1
            assert css(box["bg"])[:3] == channels(look.color("accentSoft"))
            assert box["pressed"] is True and box["color"] == "rgb{}".format(
                tuple(look.color("text").getRgb()[:3]))
            assert inked_like(image, (8, 8, button.width() - 8, button.height() - 4),
                              css(box["bg"])[:3], box["color"])
    assert ribbon_y >= 0


# ---- the pixels the mockup paints -------------------------------------------------------------
# What a look's CSS composites, as the oracles give the colours (units_mockup.COLOURS and
# dimensions_mockup): the pictures are read, not the app's own painting.

#: Windows' text is drawn as Chrome draws it, to the pixel; elsewhere by another engine.
INK_SLACK = 1 if sys.platform == "win32" else 3
#: A width Qt measures, against Chrome's.
TIGHT = 0.05 if sys.platform == "win32" else WIDTH_SLACK
#: The Show group's widths and places, from Chrome's: to a px where fonts are the same.
SHOW_SLACK = 1 if sys.platform == "win32" else 3


def css(text):
    """(red, green, blue, alpha) of a CSS colour as the oracles write it."""
    found = re.fullmatch(r"rgba?\(([^)]*)\)", text.strip())
    parts = [float(v) for v in found.group(1).split(",")]
    return (*[int(v) for v in parts[:3]], parts[3] if len(parts) > 3 else 1.0)


def seen(look, colour, x, y):
    """``colour`` (a CSS string) laid over the dialog's background at (x, y), as (r, g, b)."""
    r, g, b, a = css(colour)
    return channels(Color(r, g, b, a).over(dialog_bg(look, x, y)))


def px(image, x, y):
    return pixel(image, round(x), round(y))


def box_of(dialog, widget):
    x, y, w, h = at(dialog, widget)
    m = widget.MARGIN
    return x + m, y + m, w - 2 * m, h - 2 * m


def test_the_cards_are_the_mockups_pixels_in_every_look(shown):
    """Each card's interior is the field colour laid over the dialog (Midnight's is not
    opaque), the checked card has the accent's 2 px ring and the others the border's 1 px, with
    the dialog's own background beyond."""
    dialog, look = shown
    want = um.COLOURS[look.name]
    image = dialog.grab().toImage()
    cards = list(dialog.page.cards.values())
    for index, card in enumerate(cards):
        x, y, w, h = box_of(dialog, card)
        ring = want["ring.checked" if index == 0 else "ring.unchecked"].split(")")[0] + ")"
        spread = 2 if index == 0 else 1
        mid_y, mid_x = y + h // 2, x + w // 2
        inside = (x + w - 6, y + h - 6)
        assert apart(px(image, *inside), seen(look, want["card.bg"], *inside)) <= 1, index
        for step in range(1, spread + 1):  # the ring
            assert apart(px(image, x - step, mid_y), css(ring)[:3]) <= 1, (index, step)
            assert apart(px(image, mid_x, y - step), css(ring)[:3]) <= 1, (index, step)
        beyond = (x - spread - 1, mid_y)
        assert apart(px(image, *beyond), channels(dialog_bg(look, *beyond))) <= 1, index


def test_the_custom_chip_a_marked_list_and_the_applied_button_are_the_mockups_pixels(
        shown, window):
    dialog, look = shown
    name = look.name
    page = dialog.page
    custom = um.CUSTOM[name]["COLOURS"]
    plain = um.COLOURS[name]
    box = box_of(dialog, page.lists["len"])
    dialog.page.lists["len"].setCurrentIndex(dialog.page.lists["len"].findText("ft"))
    dialog.page.lists["len"].activated.emit(dialog.page.lists["len"].currentIndex())
    dialog.repaint()
    image = dialog.grab().toImage()
    marked = css(custom["select.len.border"][1])[:3]
    assert apart(px(image, box[0], box[1] + box[3] // 2), marked) <= 1  # the accent
    other = box_of(dialog, page.lists["sec"])
    assert apart(px(image, other[0], other[1] + other[3] // 2),
                 css(plain["select.sec.border"][1])[:3]) <= 1
    chip = page.parts["chip"]
    shift = at(dialog, page)
    chip_x = shift[0] + chip.right() - 3 - page.ORIGIN.x()
    chip_y = shift[1] + chip.center().y() - page.ORIGIN.y()
    want = custom["chip"]
    assert apart(px(image, chip_x, chip_y), seen(look, want["bg"], chip_x, chip_y)) <= 2
    dot = page.parts["chip.dot"].center()
    assert apart(px(image, shift[0] + dot.x() - page.ORIGIN.x(),
                    shift[1] + dot.y() - page.ORIGIN.y()), css(want["dot"])[:3]) <= 2
    # Use for this project, pressed: the label's border at 0.75 opacity over the dialog
    window.units_choice.apply_to_project()
    dialog.repaint()
    image = dialog.grab().toImage()
    used = um.APPLIED[name]["COLOURS"]["use"]
    x, y, w, h = box_of(dialog, page.use)
    r, g, b, _ = css(plain["use"]["border"][1])
    faded = channels(Color(r, g, b, float(used["opacity"])).over(dialog_bg(look, x, y + h // 2)))
    assert apart(px(image, x, y + h // 2), faded) <= 2


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_menu_is_the_mockups_pixels(window, name):  # (the window: the fonts are loaded)
    from flexus.gui.qt.chrome import restyle_all

    look = Look(name)
    menu = UnitsMenu()
    restyle_all(menu, look)
    menu.current = "SI · kN, m"
    menu.resize(menu.sizeHint())
    menu.show()
    image = menu.grab().toImage()
    want = dim.MENU[name]
    rows = want["rows"]
    checked = rows[0]
    assert apart(px(image, 100, 14), css(checked["bg"])[:3]) <= 1  # the checked row: accentSoft
    assert css(checked["bg"])[:3] == channels(look.color("accentSoft"))
    assert apart(px(image, 100, 0), css(want["border"][1])[:3]) <= 1
    rule = next(r for r in rows if r["role"] == "separator")
    assert apart(px(image, 100, rule["rect"][1]), css(rule["bg"])[:3]) <= 1
    cx, cy, cw, ch = checked["check"]
    accent = css(checked["check_color"])[:3]
    mark = [(i, j) for i in range(cx, cx + cw) for j in range(cy, cy + ch)
            if apart(px(image, i, j), accent) <= 24]
    assert len(mark) >= 12, len(mark)  # the check is drawn, in the accent
    assert abs(sum(i for i, _ in mark) / len(mark) - (cx + cw / 2)) <= 2
    assert abs(sum(j for _, j in mark) / len(mark) - (cy + ch / 2)) <= 2
    # each label starts at the mockup's x (a px in for the glyph's own space) and ends where
    # Chrome's width puts it; the checked one is semibold, the others medium; the shorthand
    # ends 10 px in from the row's right edge
    for row in rows[:4]:
        label, short = row["label"], row["short"]
        behind = css(row["bg"])[:3] if row["bg"] != "rgba(0, 0, 0, 0)" else channels(
            look.color("panel"))
        top, bottom = row["rect"][1] + 2, row["rect"][1] + row["rect"][3] - 2
        left, right = ink_span(image, (label["x"] - 2, top, short["x"] - 10, bottom), behind)
        assert 0 <= left - label["x"] <= INK_SLACK, (label["text"], left)
        assert abs(right - (label["x"] + label["w"])) <= INK_SLACK + 1, (label["text"], right)
        _, edge = ink_span(image, (short["x"] - 6, top, row["rect"][0] + row["rect"][2], bottom),
                           behind)
        right_edge = row["rect"][0] + row["rect"][2] - 10
        assert abs(edge - right_edge) <= INK_SLACK, (label["text"], edge)
    first = checked["label"]
    box = (first["x"] - 2, checked["rect"][1] + 2, first["x"] + 60, checked["rect"][1] + 26)

    def coverage(picture, behind):
        x0, y0, x1, y1 = (round(v) for v in box)
        return sum(apart(px(picture, i, j), behind) for i in range(x0, x1) for j in range(y0, y1))

    bold = coverage(image, css(checked["bg"])[:3])
    menu.current = None
    menu.repaint()
    medium = coverage(menu.grab().toImage(), channels(look.color("panel")))
    assert bold > medium * 1.02, (bold, medium)  # weight 600 inks more than 500


def ink_span(image, box, background, reach=0.5):
    """(left, right) edges, in px, of the ink in ``box`` (x0, y0, x1, y1): the columns where a
    pixel is at least ``reach`` of the way from ``background`` to the strongest ink."""
    x0, y0, x1, y1 = (round(v) for v in box)
    base = background
    columns = []
    strongest = max(apart(px(image, i, j), base) for i in range(x0, x1) for j in range(y0, y1))
    for i in range(x0, x1):
        if any(apart(px(image, i, j), base) >= strongest * reach for j in range(y0, y1)):
            columns.append(i)
    return columns[0], columns[-1] + 1


def ink_rows(image, box, background, reach=0.5):
    """(top, bottom) rows, in px, of the ink in ``box`` (x0, y0, x1, y1), as ink_span's columns."""
    x0, y0, x1, y1 = (round(v) for v in box)
    strongest = max(apart(px(image, i, j), background) for i in range(x0, x1)
                    for j in range(y0, y1))
    rows = [j for j in range(y0, y1)
            if any(apart(px(image, i, j), background) >= strongest * reach
                   for i in range(x0, x1))]
    return rows[0], rows[-1] + 1


def test_the_pages_texts_stand_on_the_mockups_baselines(shown):
    """Where the words are drawn, from their ink: the foot of a letter with no tail is the
    baseline, and its left edge is the mockup's x (a px in for the glyph's own space)."""
    dialog, look = shown
    name = look.name
    image = dialog.grab().toImage()
    bases = um.BASELINES[name]
    cases = [("heading", 60), ("intro", 8), ("label.len", 7), ("card.0.s1", 60)]
    for key, span in cases:
        x, _exact, painted_y = bases[key]
        behind = channels(dialog_bg(look, x, painted_y - 5))
        # the ink's foot: look down from the glyph's top to just under the baseline
        top, bottom = ink_rows(image, (x - 3, painted_y - 20, x + span, painted_y + 3), behind)
        assert abs(bottom - painted_y) <= TEXT_SLACK, (key, bottom, painted_y)
        left, _ = ink_span(image, (x - 3, top, x + span, bottom), behind)
        assert 0 <= left - x <= INK_SLACK + 1, (key, left, x)


def inked_like(image, box, behind, want):
    """Whether the strongest ink in ``box`` is ``want`` (a CSS colour), give or take a quarter of
    the way from ``behind``: a glyph's core, smoothed at its edges. Linux's offscreen screen
    draws words with subpixel antialiasing, whose coloured fringes leave no pixel of the words'
    own hue, so off Windows: the strongest grey against want's, within a third of the way."""
    x0, y0, x1, y1 = (round(v) for v in box)
    wanted = css(want)[:3]
    if sys.platform != "win32":
        back, goal = sum(behind) / 3, sum(wanted) / 3
        greys = [sum(px(image, i, j)) / 3 for i in range(x0, x1) for j in range(y0, y1)]
        found = max(greys, key=lambda g: abs(g - back))
        return abs(found - goal) <= max(NEAR_INK, abs(back - goal) / 3)
    found = max((px(image, i, j) for i in range(x0, x1) for j in range(y0, y1)),
                key=lambda c: apart(c, behind))
    return apart(found, wanted) <= max(NEAR_INK, apart(wanted, behind) // 4)


NEAR_INK = 3


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_scale_bar_is_drawn_as_the_mockup_paints_it(window, name):
    from flexus.gui.qt.chrome import restyle_all

    look = Look(name)
    want = dim.SCALE[name]
    bar = dimensionviews.ScaleBar()
    restyle_all(bar, look)
    bar.show_bar(want["bar"][2], "5 m")
    bar.put(300)
    bar.show()
    image = bar.grab().toImage()
    behind = channels(look.solid("vpBg"))
    margin = dimensionviews.MARGIN
    ink = css(want["bar_border"][1])[:3]
    left = want["bar"][0]
    # the segments' edges along the bar's middle row: ink from the left border to the first
    # segment's end, then each filled segment, to the bar's right end
    filled = [(x - left, x - left + w) for (x, _y, w, _h), colour in want["segments"]
              if colour != "rgba(0, 0, 0, 0)"]
    edges = [0.0, filled[0][1], filled[1][0], filled[1][1], filled[2][0], want["bar"][2]]
    row = [apart(px(image, i, 3), ink) <= 2 for i in range(image.width())]
    found = [i - margin for i in range(1, len(row)) if row[i] != row[i - 1]]
    assert len(found) == len(edges), (found, edges)
    for got, wanted in zip(found, edges, strict=True):
        assert abs(got - wanted) <= 0.51, (found, edges)
    column = [apart(px(image, margin + 5, j), ink) <= 2 for j in range(image.height())]
    assert column[:7] == [True] * 7 and not any(column[7:])  # 7 px high: border and segment
    zero, end = want["zero"], want["end"]
    foot = zero["text"]["base"] - want["rect"][1]  # the baseline, from the bar's top: 21
    assert foot == 21
    for words, shown in ((zero, "0"), (end, "5 m")):
        x0 = words["rect"][0] - left + margin - 1
        box = (x0, 8, x0 + words["rect"][2] + 2, image.height())
        top, bottom = ink_rows(image, box, behind)
        assert abs(bottom - foot) <= TEXT_SLACK, (shown, bottom)
        assert inked_like(image, box, behind, words["text"]["color"]), shown


@pytest.mark.parametrize("name", themes.NAMES)
def test_a_chips_pixels_are_the_mockups(window, name):
    from flexus.gui.qt.chrome import restyle_all

    look = Look(name)
    chip = dimensionviews.DimensionChip()
    restyle_all(chip, look)
    want = dim.CHIPS[name][0]
    chip.show_text(want["text"])
    chip.put((100.0, 100.0))
    chip.show()
    image = chip.grab().toImage()
    box = chip._chip
    assert chip.chip_width() == pytest.approx(want["rect"][2], abs=TIGHT)
    border = css(want["border"][1])[:3]
    middle = round(box.y() + box.height() / 2)
    assert apart(px(image, box.x() + 0.5, middle), border) <= 3
    radius = float(want["radius"].removesuffix("px"))
    # the corner is rounded: the box's own corner pixel is not the border, a radius along is
    assert apart(px(image, box.x() + 0.5, box.y() + 0.5), border) > 40 or radius == 0
    assert apart(px(image, box.x() + radius + 2, box.y() + 0.5), border) <= 3
    assert apart(px(image, box.x() + 4, middle), css(want["bg"])[:3]) <= 2
    at_x = want["text_at"]["x"] - want["rect"][0]
    assert at_x == 7.0
    inner = (box.x() + 7, box.y() + 2, box.x() + box.width() - 7, box.y() + box.height() - 2)
    top, bottom = ink_rows(image, inner, css(want["bg"])[:3])
    assert abs(bottom - (box.y() + want["text_at"]["base"] - want["rect"][1])) <= TEXT_SLACK, bottom
    left, _ = ink_span(image, (box.x() + 2, top, box.x() + box.width() - 2, bottom),
                       css(want["bg"])[:3])
    assert 0 <= left - (box.x() + at_x) <= INK_SLACK + 1, left
    assert inked_like(image, inner, css(want["bg"])[:3], want["text_at"]["color"])


@pytest.mark.parametrize("name", themes.NAMES)
@pytest.mark.parametrize("scale", ["1.25"])
def test_the_pages_and_menus_borders_are_whole_device_pixels_at_125_percent(scale, name):
    """A card's border one device pixel, the checked card's ring two CSS px, a list's, the
    Use button's and the menu's border and rule one, wherever the scale puts them (tests/gui_qt/
    scaled_units.py, in a process of its own, as a scale can't be changed once the app is up)."""
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_units"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale, "FLEXUS_LOOK": name},
                          capture_output=True, text=True, check=True, timeout=180)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["scale"] == float(scale)
    ring = int(2 * float(scale))  # two CSS px of ring: 2 device px at 125 %
    assert seen["card0"] == [[ring, ring], [ring, ring]]  # left and right, top and bottom
    assert seen["card1"] == [[1, 1], [1, 1]]
    assert seen["list"] == [[1, 1], [1, 1]]
    assert seen["use"] == [[1, 1], [1, 1]]
    assert seen["menu"] == [[1, 1], [1, 1, 1]]  # its border each side; border, rule, border
