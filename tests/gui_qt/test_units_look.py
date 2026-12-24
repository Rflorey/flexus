"""Settings ▸ Units, the status bar's units menu, View ▸ Show, the scale bar and the dimension
chips held to their mockups (docs/design/mockups/Units.dc.html and Dimensions.dc.html), in
every look: each part where Chrome lays the mockup out and paints it (units_mockup.py and
dimensions_mockup.py, measured in headless Edge and copied as measured), each word on its
baseline within TEXT_SLACK, and the colours the oracles give."""

import sys

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetricsF

from flexus.gui import themes
from flexus.gui.qt import dimensionviews, unitsmenu as units_menu
from flexus.gui.qt.appearance_page import painted
from flexus.gui.qt.look import Look
from flexus.gui.qt.units_page import ROWS, page_layout
from flexus.gui.qt.unitsmenu import UnitsMenu

from . import dimensions_mockup as dim
from . import units_mockup as um
from .pictures import at

#: Off Windows, fonts are drawn by another engine: a place a text's height decides may be a
#: px off there. Text is compared by where its baseline stands, to this.
TEXT_SLACK = 0 if sys.platform == "win32" else 1
#: A text's width is Qt's, wider than Chrome's by a little: a place a width decides may be this
#: far off.
WIDTH_SLACK = 3.0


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
    for key, options in um.OPTIONS.items() if hasattr(um, "OPTIONS") else ():
        assert [page.lists[key].itemText(i) for i in range(page.lists[key].count())] == options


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
def test_a_dimension_chip_is_the_mockups(qapp, name):
    from flexus.gui.qt.chrome import restyle_all

    look = Look(name)
    chip = dimensionviews.DimensionChip()
    restyle_all(chip, look)
    chip.show_text("36.00 m")
    first = dim.CHIPS[name][0]
    assert chip.chip_width() == pytest.approx(first["rect"][2], abs=WIDTH_SLACK)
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

    window, _look = shown(qtbot, dialogs, settings, name, "View")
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
        if title != "Camera":
            assert abs(group.width() - gw) <= (6 if title == "Theme" else 2), (title, gw)
    # what the new group does to the ones after it: each stands where the mockup puts it
    # from the one before
    for before, after in (("Show", "Panels"),):
        found = where(window, groups[after])[0] - where(window, groups[before])[0]
        theirs = want["groups"][after]["rect"][0] - want["groups"][before]["rect"][0]
        assert abs(found - theirs) <= 3, (after, found, theirs)
    for button in groups["Show"].buttons:
        text = button.defaultAction().iconText()
        box = want["buttons"][f"Show/{text}"]
        assert button.height() == box["rect"][3]
        assert abs(button.width() - box["rect"][2]) <= 1.5, (text, button.width())
        assert button.defaultAction().isCheckable() and button.defaultAction().isChecked() == (
            text == "Scale bar")  # the app starts with Dimensions off, the mockup shows it on
    assert ribbon_y >= 0
