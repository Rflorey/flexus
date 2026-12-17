"""The new window held to the mockups (docs/design/mockups/Main.dc.html), in every look:
each bar and card where the mockups put it and as large, and the colours of the window's
background, the cards, the ribbon, the current tab, Run and the status bar as the mockups
paint them. The window is drawn at the mockups' size, 1440 by 900 less the title bar, which
Windows draws.

The colours are worked out here from the looks' CSS, as a browser composites it, Midnight's
glows and see-through cards too, not with the app's own painting, so the two are checked
against each other.
"""

import itertools
import math

import pytest
from PySide6.QtCore import QPoint

from flexus.gui import themes
from flexus.gui.qt import icons
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import RibbonButton
from flexus.gui.qt.look import Look, color_title_bar
from flexus.gui.qt.window import BROWSER_WIDTH, PROPERTIES_WIDTH, MainWindow
from flexus.gui.themes import Color, css

from .null_viewport import NullViewport

WIDTH, HEIGHT = 1440, 900  # the mockups' window
#: How far a colour drawn may be from the CSS's, in each channel: the gradients' rounding.
NEAR = 3


@pytest.fixture(params=themes.NAMES)
def drawn(request, qtbot, dialogs, settings):
    """The window in the look ``request.param``, at the mockups' size, laid out as it starts,
    and a picture of it."""
    look = Look(request.param)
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


def pixel(image, x, y):
    found = image.pixelColor(x, y)
    return found.red(), found.green(), found.blue()


def near(found, color):
    return all(abs(a - b) <= NEAR for a, b in zip(found, (color.r, color.g, color.b), strict=True))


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


# ---- the colours they are painted in ----------------------------------------------------------

def test_the_window_is_painted_in_the_looks_colours(drawn):
    window, look, image = drawn
    width, height = image.width(), image.height()

    def root(x, y):
        return background_at(look, "rootBg", x, y, width, height)

    # The window's background, along the top, over the tabs: where Midnight's glow fades.
    for x in range(150, 1201, 150):
        assert near(pixel(image, x, 4), root(x, 4)), x
    # A card, below the Browser's rows, and the ribbon, at its far end.
    bx, by, bw, bh = at(window, window.browser)
    x, y = bx + bw // 2, by + bh - 12
    assert near(pixel(image, x, y), look.theme.color("cardBg").over(root(x, y)))
    rx, ry, rw, rh = at(window, window.ribbon)
    x, y = rx + rw - 80, ry + rh - 12
    assert near(pixel(image, x, y), look.theme.color("cardBg").over(root(x, y)))
    # The current tab, just inside its left edge, and Run.
    tx, ty, _, th = at(window, window.command_bar.tabs[window.command_bar.current()])
    x, y = tx + 4, ty + th // 2 + 4
    tab = css.background(look.token("tabOnBg"))
    assert near(pixel(image, x, y), (tab.color or Color(0, 0, 0, 0.0)).over(root(x, y)))
    run = window.command_bar.run_button
    x, y, _, rh = at(window, run)
    assert near(pixel(image, x + 4, y + rh // 2), look.theme.color("accent"))
    # The status bar, at its left end.
    sx, sy, _, sh = at(window, window.status_bar)
    x, y = sx + 2, sy + sh - 3
    status = css.background(look.token("statusBg"))
    assert near(pixel(image, x, y), (status.color or Color(0, 0, 0, 0.0)).over(root(x, y)))


def test_drafting_rules_its_panels_apart_with_its_gutter_colour(qtbot, dialogs, settings):
    """Drafting's cards are flat and 1 px apart: the gutter between them, its mainBg, shows as
    a rule, and so does its status bar's, above it."""
    look = Look("drafting")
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
    image = window.grab().toImage()
    bx, by, bw, bh = at(window, window.browser)
    assert near(pixel(image, bx + bw, by + bh // 2), look.theme.color("mainBg"))
    rule = css.rule(look.token("statusRule"))
    sx, sy, _, _ = at(window, window.status_bar)
    assert near(pixel(image, sx + 200, sy), rule.color)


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
