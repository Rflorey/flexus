"""The new window held to the mockups (docs/design/mockups/Main.dc.html), in every look:
each bar and card where the mockups put it and as large, and what each holds where the
mockups' CSS lays it out: the tabs, Run and Stop along the command bar; the ribbon's
groups, rules and collapse button inside its border and padding; the Browser's header and
rows inside its padding; the status bar's items. Then the colours of the window's
background, the cards, the ribbon, the tabs, Run, Stop, the ribbon's buttons and the
status bar as the mockups paint them. The window is drawn at the mockups' size, 1440 by 900
less the title bar, which Windows draws. Last, the keyboard: Tab along the chrome, with its
ring, Space and Enter, and Alt with a tab's first letter.

The colours are worked out here from the looks' CSS, as a browser composites it, Midnight's
glows and see-through cards too, not with the app's own painting, so the two are checked
against each other.
"""

import itertools
import math

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFont, QFontMetrics, QFontMetricsF, QGuiApplication
from PySide6.QtWidgets import QApplication

from flexus.gui import themes
from flexus.gui.qt import icons
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import (CommandTab, FieldButton, GhostButton, PanelHeader,
                                  RibbonButton, RibbonGroup, RibbonRule, RunButton,
                                  restyle_all)
from flexus.gui.qt.look import Look, color_title_bar
from flexus.gui.qt.study import StudySettingsDialog
from flexus.gui.qt.window import BROWSER_WIDTH, PROPERTIES_WIDTH, MainWindow
from flexus.gui.themes import Color, css

from .null_viewport import NullViewport

WIDTH, HEIGHT = 1440, 900  # the mockups' window
#: How far a colour drawn may be from the CSS's, in each channel: the gradients' rounding.
NEAR = 3


def draw(qtbot, dialogs, settings, name):
    """The window in the look ``name``, at the mockups' size, laid out as it starts, and a
    picture of it."""
    look = Look(name)
    appearance = Appearance(None)
    appearance.choose(look.name)
    window = MainWindow(dialogs=dialogs, settings=settings, viewports=NullViewport,
                        appearance=appearance)
    qtbot.addWidget(window)
    window.setMinimumSize(0, 0)
    window.resize(WIDTH, HEIGHT - round(look.px("titleH")))
    with qtbot.waitExposed(window):
        window.show()
    window.reset_layout()
    qtbot.waitUntil(lambda: window.browser.width() == BROWSER_WIDTH, timeout=1000)
    return window, look, window.grab().toImage()


@pytest.fixture(params=themes.NAMES)
def drawn(request, qtbot, dialogs, settings):
    """The window in each look in turn, as draw() makes it."""
    return draw(qtbot, dialogs, settings, request.param)


def at(window, widget):
    """``widget``'s place in the window: (x, y, width, height)."""
    corner = widget.mapTo(window, QPoint(0, 0))
    return corner.x(), corner.y(), widget.width(), widget.height()


def background_at(look, key, x, y, width, height):
    """The colour the look's background ``key`` paints at (x, y) of a box ``width`` by
    ``height``, as CSS composites its layers: radial glows over a colour."""
    bg = css.background(look.token(key))
    color = bg.color or Color(0, 0, 0, 0.0)
    for layer in reversed(bg.layers):
        if isinstance(layer, css.Radial):
            reach = math.hypot((x - layer.cx * width) / layer.rx,
                               (y - layer.cy * height) / layer.ry)
        else:  # linear, top to bottom
            reach = y / height
        stops = layer.stops
        if reach <= stops[0].at:
            stop = stops[0].color
        elif reach >= stops[-1].at:
            stop = stops[-1].color
        else:
            a, b = next((a, b) for a, b in itertools.pairwise(stops)
                        if a.at <= reach <= b.at)
            t = (reach - a.at) / (b.at - a.at)
            stop = Color(*(round(u + (v - u) * t) for u, v in zip(
                (a.color.r, a.color.g, a.color.b), (b.color.r, b.color.g, b.color.b),
                strict=True)), a.color.a + (b.color.a - a.color.a) * t)
        color = stop.over(color)
    return color


def root(look, x, y):
    """The window's background at its pixel (x, y), below the title bar: the mockups lay it
    out, Midnight's glows and all, across their whole page, 1440 by 900, title bar too."""
    return background_at(look, "rootBg", x + 0.5, y + 0.5 + round(look.px("titleH")), WIDTH,
                         HEIGHT)


def pixel(image, x, y):
    found = image.pixelColor(round(x), round(y))
    return found.red(), found.green(), found.blue()


def rgb(color):
    """A QColor or a themes.Color as (red, green, blue)."""
    if isinstance(color, Color):
        return color.r, color.g, color.b
    return color.red(), color.green(), color.blue()


def apart(one, other):
    """How far apart two colours are: the most they differ in a channel."""
    return max(abs(a - b) for a, b in zip(one, other, strict=True))


def near(found, color, within=NEAR):
    return apart(found, rgb(color)) <= within


def farthest(image, box, background):
    """The pixel in ``box`` (x, y, width, height) that differs most from ``background``:
    the strongest ink drawn there."""
    x, y, width, height = (round(v) for v in box)
    return max((pixel(image, i, j) for i in range(x, x + width) for j in range(y, y + height)),
               key=lambda found: apart(found, background))


def settle(qtbot):
    """Let the window lay itself out again, as it does when the events next run."""
    qtbot.wait(20)


# ---- where each part is, and how large -------------------------------------------------------

def test_the_bars_are_as_high_as_the_mockups_and_where_they_put_them(drawn, qtbot):
    window, look, _ = drawn
    px = look.px
    client = HEIGHT - round(px("titleH"))
    assert at(window, window.command_bar)[1::2] == (0, px("cmdH"))
    for tab in window.command_bar.tabs:
        x, y, _, height = at(window, tab)
        assert height == px("cmdTabH") and y + height == px("cmdH") - max(px("tabMb"), 0)
    run = window.command_bar.run_button
    _, y, _, height = at(window, run)
    assert height == px("ctrlH") and y + height == px("cmdH") - px("cmdRightMb")
    assert at(window, window.command_bar.stop_button)[2:] == (px("ctrlH"), px("ctrlH"))
    assert at(window, window.ribbon) == (px("ribMx"), px("cmdH"), WIDTH - 2 * px("ribMx"),
                                          px("ribbonH"))
    for index, tab in enumerate(window.command_bar.tabs):
        tab.click()
        page = window.ribbon.pages.widget(index)
        buttons = page.findChildren(RibbonButton)
        # A page is laid out once it shows, as events next run.
        qtbot.waitUntil(lambda buttons=buttons: all(b.height() == px("ribBtnH")
                                                    for b in buttons), timeout=1000)
        assert buttons and all(b.width() >= 52 for b in buttons)
    assert at(window, window.status_bar) == (0, client - px("statusH"), WIDTH, px("statusH"))


def test_the_command_bar_spreads_its_tabs_and_run_and_stop_as_the_mockups_do(drawn):
    """frameX in from each end of the window, the tabs 2 px apart, Run and Stop 8 px."""
    window, look, _ = drawn
    bar = window.command_bar
    tabs = [at(window, tab) for tab in bar.tabs]
    assert tabs[0][0] == look.px("frameX")
    for (x, _, width, _), (after, _, _, _) in itertools.pairwise(tabs):
        assert after - (x + width) == 2
    run, stop = at(window, bar.run_button), at(window, bar.stop_button)
    assert stop[0] - (run[0] + run[2]) == 8
    assert stop[0] + stop[2] == WIDTH - look.px("frameX")


def test_the_current_tab_is_named_at_600_and_the_others_at_500(drawn, qtbot):
    """As the mockups' tabs: a box of 1 px of border and 12 px of padding each side round
    the name, to the whole px above, the name at 600 in the current tab and 500 in the
    others, which makes the current tab a little wider."""
    window, look, _ = drawn
    tabs = window.command_bar.tabs

    def spare(tab, weight):
        """How much wider the tab is than its CSS box with its name at ``weight``."""
        name = QFontMetricsF(look.font("fs", weight)).horizontalAdvance(tab.text())
        return tab.width() - (1 + 12 + name + 12 + 1)

    for chosen in tabs:
        chosen.click()

        def laid_out(chosen=chosen):
            for tab in tabs:
                assert 0 <= spare(tab, 600 if tab is chosen else 500) < 1, (chosen.text(),
                                                                             tab.text())

        qtbot.waitUntil(laid_out, timeout=1000)  # once the bar is laid out again
        for tab in tabs:
            assert tab.name_font().weight() == (QFont.Weight.DemiBold if tab is chosen
                                                 else QFont.Weight.Medium)


def test_the_ribbon_holds_its_groups_rules_and_collapse_button_inside_its_border(drawn):
    """As the mockups' ribbon: inside its border (ribBw) and its padding, 6 px at each end,
    its groups, each with 6 px of padding; between them rules 1 px wide, 10 px short of the
    border above and below; at its right end the collapse button, 24 px, with a margin of
    6 px above it and 2 px to its right."""
    window, look, image = drawn
    rx, ry, rw, rh = at(window, window.ribbon)
    top, right, bottom, left = css.widths(look.token("ribBw"))
    assert at(window, window.ribbon.collapse) == (rx + rw - right - 6 - 2 - 24, ry + top + 6,
                                                  24, 24)
    page = window.ribbon.pages.currentWidget()
    assert at(window, page.groups[0].buttons[0])[0] == rx + left + 6 + 6
    x = at(window, page.findChildren(RibbonRule)[0])[0] + 4  # the rule's own column
    first, last = ry + top + 10, ry + rh - bottom - 10 - 1
    for row in (first, (first + last) // 2, last):
        assert near(pixel(image, x, row), look.color("border"), 0)
    for column, row in ((x, first - 1), (x, last + 1), (x - 1, first), (x + 1, last)):
        assert near(pixel(image, column, row),
                    look.theme.color("cardBg").over(root(look, column, row)))


def test_each_ribbon_group_is_centred_its_name_on_its_own_line(drawn):
    """As the mockups centre a group inside the ribbon's border: its buttons, ribBtnH high,
    2 px, then its name's line, 13 px, the name centred on it. An odd pixel over goes
    below, where the mockups' pictures, drawn at twice the size, show the text."""
    window, look, _ = drawn
    _, ry, _, rh = at(window, window.ribbon)
    top, _, bottom, _ = css.widths(look.token("ribBw"))
    high = look.px("ribBtnH")
    over = rh - top - bottom - (high + 2 + 13)
    for group in window.ribbon.pages.currentWidget().groups:
        _, y, _, height = at(window, group.buttons[0])
        assert (y, height) == (ry + top + over // 2, high)
        assert at(window, group.label)[1::2] == (y + height + 2, 13)
        assert group.label.alignment() & Qt.AlignmentFlag.AlignVCenter


def test_the_browser_lays_its_header_and_rows_inside_its_padding(drawn):
    """The mockups' Browser has 4 px of padding above and below inside its border, and
    selInset at its sides: its header, 24 px, then its rows, start inside that."""
    window, look, _ = drawn
    bx, by, bw, bh = at(window, window.browser)
    side, head = look.px("cardBw") + look.px("selInset"), look.px("cardBw") + 4
    (header,) = window.browser.findChildren(PanelHeader)
    assert at(window, header) == (bx + side, by + head, bw - 2 * side, 24)
    assert at(window, window.model_panel) == (bx + side, by + head + 24, bw - 2 * side,
                                              bh - 2 * head - 24)
    first_row = next(iter(window.model_panel.rows.values()))
    assert at(window, first_row)[:3] == (bx + side, by + head + 24, bw - 2 * side)


def test_the_status_bar_lays_out_its_items_as_the_mockups(drawn, qtbot):
    """The mockups' status bar: its items from frameX, 16 px apart; the units, a button,
    with 4 px of padding each side, its icon in them; each item's icon, 14 px, then 6 px,
    then its words, on a line as high as their font in the middle of the bar, an odd pixel
    over below, as the mockups' pictures show them. The window's own message too."""
    window, look, _ = drawn
    window.selected.setText("1 member selected")  # the mockups' words
    window.selected.show()
    window.solved_item.setText("Solved in 4.2 s")
    window.solved_item.show()
    items = [window.units, window.selected, window.solved_item]
    qtbot.waitUntil(lambda: all(item.width() > 20 for item in items), timeout=1000)
    boxes = [at(window, widget) for widget in (*items, window.message)]
    assert boxes[0][0] == look.px("frameX")
    for (x, _, width, _), (after, _, _, _) in itertools.pairwise(boxes):
        assert after - (x + width) == 16
    for item, padding in zip(items, (4, 0, 0), strict=True):
        x, _, width, _ = at(window, item)
        words = at(window, item.label)
        assert (words[0], x + width - (words[0] + words[2])) == (x + padding + 14 + 6, padding)
    _, sy, _, sh = at(window, window.status_bar)
    rule = css.rule(look.token("statusRule"))
    top = sy + (round(rule.width) if rule else 0)
    for words in (*(item.label for item in items), window.message):
        _, y, _, height = at(window, words)
        # As high as the font's line, not stretched to the bar: within a pixel, as Linux's
        # font rendering can make a label's line a pixel taller than QFontMetrics.height().
        assert abs(height - QFontMetrics(words.font()).height()) <= 1
        assert y == top + (sy + sh - top - height) // 2
    # The units' icon is painted inside its padding: none of it in the 4 px before.
    image = window.grab().toImage()
    x, y, _, height = at(window, window.units)
    background = pixel(image, x, y + 1)
    muted = rgb(look.color("muted"))
    assert apart(farthest(image, (x, y, 4, height), background), background) <= NEAR
    assert near(farthest(image, (x + 4, y, 14, height), background), look.color("muted"),
                apart(muted, background) // 4)


def test_the_cards_are_where_the_mockups_put_them_and_as_large(drawn):
    window, look, _ = drawn
    px = look.px
    client = HEIGHT - round(px("titleH"))
    top = px("cmdH") + px("ribbonH") + px("pad")
    high = client - px("cmdH") - px("ribbonH") - px("statusH") - 2 * px("pad")  # cardH
    middle = WIDTH - 2 * px("pad") - BROWSER_WIDTH - PROPERTIES_WIDTH - 2 * px("gutter")
    view = high - px("gutter") - (2 * px("cardBw") + px("tlH") + px("ptabH") + px("plotH"))
    beside = px("pad") + BROWSER_WIDTH + px("gutter")
    assert at(window, window.browser) == (px("pad"), top, BROWSER_WIDTH, high)
    assert at(window, window.viewport_card) == (beside, top, middle, view)
    assert at(window, window.bottom) == (beside, top + view + px("gutter"), middle,
                                         high - view - px("gutter"))
    assert at(window, window.properties) == (WIDTH - px("pad") - PROPERTIES_WIDTH, top,
                                             PROPERTIES_WIDTH, high)


def test_a_dialogs_foot_is_as_high_as_the_settings_mockups(qtbot):
    """The Settings mockup's footer: 56 px at the foot of the dialog, ruled off above in
    the border colour."""
    for name in themes.NAMES:
        look = Look(name)
        dialog = StudySettingsDialog({"planar": True, "self_weight": False,
                                      "elements_per_member": 6, "modes": 4})
        qtbot.addWidget(dialog)
        restyle_all(dialog, look)
        with qtbot.waitExposed(dialog):
            dialog.show()
        footer = dialog.footer
        qtbot.waitUntil(lambda footer=footer: footer.height() == 56, timeout=1000)
        x, y, width, height = at(dialog, footer)
        assert (x, y + height, width) == (0, dialog.height(), dialog.width())
        assert near(pixel(dialog.grab().toImage(), width // 2, y), look.color("border"), 0)
        dialog.close()


# ---- the colours they are painted in ----------------------------------------------------------

def test_the_window_is_painted_in_the_looks_colours(drawn):
    window, look, image = drawn
    # The window's background, along the top, over the tabs: where Midnight's glow fades.
    for x in range(150, 1201, 150):
        assert near(pixel(image, x, 4), root(look, x, 4)), x
    # Where the glow changes fastest, laid out over the whole page, title bar and all.
    for x in range(40, 201, 40):
        assert near(pixel(image, x, 2), root(look, x, 2), 2), x
    # A card, below the Browser's rows, and the ribbon, at its far end.
    bx, by, bw, bh = at(window, window.browser)
    x, y = bx + bw // 2, by + bh - 12
    assert near(pixel(image, x, y), look.theme.color("cardBg").over(root(look, x, y)))
    rx, ry, rw, rh = at(window, window.ribbon)
    x, y = rx + rw - 80, ry + rh - 12
    assert near(pixel(image, x, y), look.theme.color("cardBg").over(root(look, x, y)))
    # The current tab, just inside its left edge, and Run.
    tx, ty, _, th = at(window, window.command_bar.tabs[window.command_bar.current()])
    x, y = tx + 4, ty + th // 2 + 4
    tab = css.background(look.token("tabOnBg"))
    assert near(pixel(image, x, y), (tab.color or Color(0, 0, 0, 0.0)).over(root(look, x, y)))
    run = window.command_bar.run_button
    x, y, _, rh = at(window, run)
    assert near(pixel(image, x + 4, y + rh // 2), look.theme.color("accent"))
    # The status bar, at its left end.
    sx, sy, _, sh = at(window, window.status_bar)
    x, y = sx + 2, sy + sh - 3
    status = css.background(look.token("statusBg"))
    assert near(pixel(image, x, y), (status.color or Color(0, 0, 0, 0.0)).over(root(look, x, y)))


def test_the_tabs_not_chosen_are_named_in_the_muted_colour(drawn):
    """The mockups' tabs that aren't the current one: their names in the muted colour,
    which is no darker (no brighter, on the dark looks) than the ink at its strongest."""
    window, look, image = drawn
    muted = rgb(look.color("muted"))
    for tab in window.command_bar.tabs[1:]:
        x, y, width, height = at(window, tab)
        background = pixel(image, x + 1, y + 1)
        reach = apart(farthest(image, (x, y, width, height), background), background)
        assert apart(muted, background) * 3 / 4 <= reach <= apart(muted, background) + 2, (
            tab.text())


def test_draftings_current_tab_is_marked_by_a_rule_inside_its_foot(qtbot, dialogs, settings):
    """Drafting's tab is clear, with an inset shadow, 2 px of the accent, which CSS draws
    inside the tab's 1 px border: on the two rows above its foot, 1 px short of each side,
    with the window's colour between it and the ribbon."""
    window, look, image = draw(qtbot, dialogs, settings, "drafting")
    (shadow,) = look.shadows("tabOnShadow")
    x, y, width, height = at(window, window.command_bar.tabs[window.command_bar.current()])
    foot = y + height - 1  # the border's row
    for column in (x + 1, x + width // 2, x + width - 2):
        for row in (foot - 2, foot - 1):
            assert near(pixel(image, column, row), shadow.color, 0), (column, row)
        for row in (y + 1, foot - 3, foot):
            assert near(pixel(image, column, row), root(look, column, row)), (column, row)
    for column in (x, x + width - 1):  # the border's columns
        assert near(pixel(image, column, foot - 1), root(look, column, foot - 1))


def test_the_current_tab_opens_into_the_ribbon_where_the_look_joins_them(drawn):
    """Where the tabs overlap the ribbon (tabMb -1, Daylight's), the ribbon's top border
    stops under the current tab, which is drawn on in its own colour, as the mockups' tab
    reaches into the ribbon; elsewhere the ribbon's top runs on under it."""
    window, look, image = drawn
    x, _, width, _ = at(window, window.command_bar.tabs[window.command_bar.current()])
    column, row = x + width // 2, round(look.px("cmdH"))  # the ribbon's first row
    if look.px("tabMb") < 0:
        expected = look.theme.color("tabOnBorderB")
    elif css.widths(look.token("ribBw"))[0]:
        expected = look.theme.color("border")
    else:
        expected = look.theme.color("cardBg").over(root(look, column, row))
    assert near(pixel(image, column, row), expected)


def test_a_ribbon_button_that_is_on_sits_on_the_soft_accent_its_icon_in_the_accent(drawn,
                                                                                    qtbot):
    """As the mockups' displays that are on, View's panels: the soft accent behind, the
    icon in the accent; a command that is only that, as Reset, has the card behind it and
    its icon muted."""
    window, look, _ = drawn
    window.command_bar.tabs[3].click()
    page = window.ribbon.pages.widget(3)
    buttons = {button.defaultAction(): button for button in page.findChildren(RibbonButton)}
    qtbot.waitUntil(lambda: all(button.height() == look.px("ribBtnH")
                                for button in buttons.values()), timeout=1000)
    image = window.grab().toImage()
    for action, fill, ink in ((window.panel_actions["browser"], "accentSoft", "accent"),
                              (window.reset_layout_action, None, "muted")):
        x, y, width, height = at(window, buttons[action])
        found = pixel(image, x + 3, y + height // 2)
        behind = look.theme.color("cardBg").over(root(look, x + 3, y + height // 2))
        assert near(found, look.color(fill) if fill else behind)
        icon = (x + width // 2 - 11, y + height // 2 - 18, 22, 21)
        assert near(farthest(image, icon, found), look.color(ink))


def test_a_ribbon_choice_is_named_heavier_when_chosen_a_toggle_never(qtbot, dialogs, settings):
    """As the mockups: the result chosen is named at 600, and their displays that are on,
    toggles, at 500, as when off. The looks are a choice; the panels are toggles."""
    window, _, _ = draw(qtbot, dialogs, settings, "daylight")
    buttons = {button.defaultAction(): button
               for button in window.ribbon.findChildren(RibbonButton)}
    chosen = buttons[window.look_actions["daylight"]]
    assert chosen.isChecked() and chosen.name_font().weight() == QFont.Weight.DemiBold
    assert buttons[window.look_actions["graphite"]].name_font().weight() == QFont.Weight.Medium
    for action in window.panel_actions.values():
        assert action.isChecked() and buttons[action].name_font().weight() == QFont.Weight.Medium


def test_choosing_a_look_or_hiding_a_panel_moves_no_ribbon_button(qtbot, dialogs, settings):
    """A choice is as wide as its name at 600, chosen or not, and a toggle as its name at
    500, on or off: so nothing on the ribbon moves when one is clicked."""
    window, look, _ = draw(qtbot, dialogs, settings, "daylight")
    window.command_bar.tabs[3].click()
    buttons = window.ribbon.pages.widget(3).findChildren(RibbonButton)
    qtbot.waitUntil(lambda: all(b.height() == look.px("ribBtnH") for b in buttons),
                    timeout=1000)

    def places():
        first = at(window, buttons[0])[0]
        return [(at(window, button)[0] - first, button.width()) for button in buttons]

    before = places()
    window.panel_actions["properties"].trigger()
    settle(qtbot)
    assert not window.properties.isVisible() and places() == before
    window.look_actions["graphite"].trigger()  # Inter, as Daylight
    qtbot.waitUntil(lambda: window.look.name == "graphite", timeout=1000)
    settle(qtbot)
    assert places() == before


def test_run_is_drawn_faded_while_it_is_off(qtbot, dialogs, settings):
    """While an analysis runs, Run is off, and drawn at 45 % over the bar, a state the
    mockups don't show. In the looks where Run casts no shadow, the bar under it is the
    window's background."""
    for name in themes.NAMES:
        look = Look(name)
        if look.shadows("runShadow"):
            continue  # its shadow under it too: the glow is look.py's to draw
        window, _, _ = draw(qtbot, dialogs, settings, name)
        window.run_action.setEnabled(False)  # as the window does while an analysis runs
        x, y, _, height = at(window, window.command_bar.run_button)
        accent = look.theme.color("accent")
        faded = Color(accent.r, accent.g, accent.b, 0.45)
        found = pixel(window.grab().toImage(), x + 4, y + height // 2)
        assert near(found, faded.over(root(look, x + 4, y + height // 2))), name
        window.close()


def test_stop_is_muted_whether_or_not_an_analysis_runs(drawn):
    """As the mockups draw it beside a study that has finished: its square muted, on the
    field, in a border. Off, while nothing runs, it only doesn't light up under the
    pointer."""
    window, look, image = drawn
    stop = window.command_bar.stop_button
    x, y, width, height = at(window, stop)
    assert not stop.isEnabled()
    assert near(pixel(image, x + width // 2, y + height // 2), look.color("muted"), 0)
    assert near(pixel(image, x, y + height // 2), look.color("border"), 0)
    window.stop_action.setEnabled(True)  # as while an analysis runs
    image = window.grab().toImage()
    assert near(pixel(image, x + width // 2, y + height // 2), look.color("muted"), 0)


def test_the_bottom_panels_strip_of_tabs_is_ruled_off_from_its_page(drawn):
    """The bottom card's strip of tabs, ptabH high on the alternate panel colour, and a
    1 px rule in the border colour at its foot."""
    window, look, image = drawn
    x, y, width, _ = at(window, window.bottom)
    foot = y + look.px("cardBw") + look.px("ptabH") - 1
    assert near(pixel(image, x + width // 2, foot), look.color("border"), 0)
    assert near(pixel(image, x + width // 2, foot - 1), look.color("panelAlt"), 0)


def test_drafting_rules_its_panels_apart_with_its_gutter_colour(qtbot, dialogs, settings):
    """Drafting's cards are flat and 1 px apart: the gutter between them, its mainBg, shows as
    a rule, and so does its status bar's, above it."""
    window, look, image = draw(qtbot, dialogs, settings, "drafting")
    bx, by, bw, bh = at(window, window.browser)
    assert near(pixel(image, bx + bw, by + bh // 2), look.theme.color("mainBg"))
    rule = css.rule(look.token("statusRule"))
    sx, sy, _, _ = at(window, window.status_bar)
    assert near(pixel(image, sx + 200, sy), rule.color)


def test_panel_headers_and_ribbon_groups_are_named_in_the_looks_label_case(drawn):
    """Daylight, Graphite and Midnight write their section labels in capitals (lblTf);
    Drafting in small capitals (lblCaps): its labels' words in lower case, in a font that
    draws them as small capitals."""
    window, look, _ = drawn
    labels = [(header.title, header.label) for header in window.findChildren(PanelHeader)]
    labels += [(group.title, group.label) for group in window.ribbon.findChildren(RibbonGroup)]
    assert len(labels) > 2
    small_caps = look.token("lblCaps") == "all-small-caps"
    assert small_caps or look.token("lblTf") == "uppercase"
    for title, label in labels:
        assert label.text() == (title.lower() if small_caps else title.upper())
        assert (label.font().capitalization() == QFont.Capitalization.SmallCaps) == small_caps


# ---- the keyboard ------------------------------------------------------------------------------

def chrome_buttons(window):
    return [button for kind in (CommandTab, RunButton, FieldButton, RibbonButton, GhostButton)
            for button in window.findChildren(kind)]


def press(qtbot, key, modifier=Qt.KeyboardModifier.NoModifier):
    """``key`` pressed where the keyboard is, as a person would."""
    qtbot.keyClick(QApplication.focusWidget(), key, modifier)


def test_tab_reaches_every_button_of_the_chrome_and_a_click_gives_none_the_keyboard(window,
                                                                                     qtbot):
    buttons = chrome_buttons(window)
    assert len(buttons) > 20
    assert all(button.focusPolicy() == Qt.FocusPolicy.TabFocus for button in buttons)
    before = QApplication.focusWidget()
    qtbot.mouseClick(window.command_bar.tabs[1], Qt.MouseButton.LeftButton)
    assert window.command_bar.current() == 1 and QApplication.focusWidget() is before


def test_tab_goes_along_the_command_bar_then_the_ribbon_showing_the_ring(window, qtbot):
    """From the start, Tab goes along the command bar, its tabs, Run and Stop, then along
    the ribbon's commands to its collapse button, each in turn showing the ring; Shift+Tab
    goes back."""
    if (QGuiApplication.styleHints().tabFocusBehavior()
            != Qt.TabFocusBehavior.TabFocusAllControls):
        pytest.skip("Tab reaches only text boxes here, as the platform's settings ask")
    window.stop_action.setEnabled(True)  # as while an analysis runs: Stop is on Tab's way
    bar, ribbon = window.command_bar, window.ribbon
    expected = [*bar.tabs, bar.run_button, bar.stop_button,
                *ribbon.pages.widget(0).findChildren(RibbonButton), ribbon.collapse]
    assert not any(button.shows_ring() for button in chrome_buttons(window))
    for button in expected:
        press(qtbot, Qt.Key.Key_Tab)
        assert QApplication.focusWidget() is button and button.shows_ring()
    for button in reversed(expected[:-1]):
        press(qtbot, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        assert QApplication.focusWidget() is button and button.shows_ring()


def test_the_ring_shows_only_when_the_keyboard_brought_the_focus(window, qtbot):
    """The ring, 2 px of the accent just inside a button's edge, shows when Tab or a key
    brings the focus, not when anything else does, and goes when the pointer is used."""
    look = window.look
    tab = window.command_bar.tabs[1]
    x, y, _, height = at(window, tab)

    def edge():
        return pixel(window.grab().toImage(), x + 1, y + height // 2)

    plain = edge()
    assert not near(plain, look.color("accent"))
    tab.setFocus(Qt.FocusReason.MouseFocusReason)
    assert not tab.shows_ring() and edge() == plain
    window.root.setFocus()  # where the window starts: then Tab, Tab
    press(qtbot, Qt.Key.Key_Tab)
    press(qtbot, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is tab and tab.shows_ring()
    assert near(edge(), look.color("accent"), 0)
    qtbot.mouseClick(window.command_bar.tabs[2], Qt.MouseButton.LeftButton)
    assert QApplication.focusWidget() is tab and not tab.shows_ring() and edge() == plain
    press(qtbot, Qt.Key.Key_S, Qt.KeyboardModifier.AltModifier)  # the keyboard again
    assert QApplication.focusWidget() is tab and tab.shows_ring()


def test_space_and_enter_press_the_button_that_has_the_keyboard(window, qtbot):
    window.command_bar.tabs[3].click()
    button = next(button for button in window.ribbon.findChildren(RibbonButton)
                  if button.defaultAction() is window.panel_actions["browser"])
    qtbot.waitUntil(button.isVisible, timeout=1000)
    button.setFocus(Qt.FocusReason.TabFocusReason)
    press(qtbot, Qt.Key.Key_Return)
    assert not window.panel_actions["browser"].isChecked() and not window.browser.isVisible()
    press(qtbot, Qt.Key.Key_Space)
    assert window.panel_actions["browser"].isChecked() and window.browser.isVisible()
    press(qtbot, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
    assert not window.browser.isVisible()


def test_alt_and_a_tabs_first_letter_choose_it_from_anywhere_in_the_window(window, qtbot):
    """Alt+H Home, Alt+S Studies, Alt+R Results, Alt+V View: each shows its ribbon, unfolded
    if it was folded away, and gives its tab the keyboard, with the ring."""
    bar, ribbon = window.command_bar, window.ribbon
    ribbon.set_collapsed(True)
    for index, key in enumerate((Qt.Key.Key_H, Qt.Key.Key_S, Qt.Key.Key_R, Qt.Key.Key_V)):
        press(qtbot, key, Qt.KeyboardModifier.AltModifier)
        assert (bar.current(), ribbon.pages.currentIndex(), ribbon.collapsed) == (index, index,
                                                                                 False)
        assert QApplication.focusWidget() is bar.tabs[index] and bar.tabs[index].shows_ring()
    window.model_panel.setFocus()  # from the panels too
    press(qtbot, Qt.Key.Key_S, Qt.KeyboardModifier.AltModifier)
    assert bar.current() == 1


# ---- the rest ----------------------------------------------------------------------------------

def test_every_command_on_the_ribbon_has_an_icon(window):
    for button in window.ribbon.findChildren(RibbonButton):
        name = button.icon_name()
        assert name.startswith("look:") or icons.path(name), button.defaultAction().text()


def test_the_command_tabs_are_those_that_do_something_so_far(window):
    """Geometry, Model and Loads come with editing: until then they would show nothing."""
    assert [tab.text() for tab in window.command_bar.tabs] == ["Home", "Studies", "Results",
                                                               "View"]


def test_the_title_bar_is_left_to_windows_where_it_cant_be_coloured(window, qapp):
    """Only Windows 11 colours a title bar, and only on Qt's windows platform: offscreen, as
    here, nothing changes and nothing fails."""
    look = window.look
    assert qapp.platformName() != "windows"
    assert color_title_bar(window, look.color("panel"), look.color("text"),
                           look.color("border"), look.dark) is False
