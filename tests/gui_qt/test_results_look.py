"""U5's parts held to the mockups (docs/design/mockups/Main.dc.html and Diagrams.dc.html), in
every look: the Results ribbon's buttons, the colour legend and the viewport's tools over the
3D view, the stepper strip at the top of the bottom panel, and the zoom in the status bar,
each at the mockups' size with every box where Chrome puts it (results_mockup.py, measured in
headless Edge, never the app's own numbers), the picture against Edge's but for the glyphs,
each text's ink where the mockup's is, and the colours sampled per look. Rules and borders
are one device pixel at 125 % and 150 % too.

As in test_properties_look.py, Qt's glyphs differ from Chrome's, so text is held to the
reference only by where its ink starts and ends, within TEXT_SLACK, never pixel for pixel.
"""

import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QWidget

from flexus.app.jobs import InlineJobRunner
from flexus.gui import themes
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.look import Look
from flexus.gui.qt.overlays import legend_name, mark_texts, scale_colors
from flexus.gui.qt.window import PROPERTIES_WIDTH, TABS, MainWindow

from .null_viewport import NullViewport
from .pictures import extent, ink, near, on_screen, rgb
from .results_mockup import ORACLE

WIDTH, HEIGHT = 1440, 900  # the mockups' window
#: A text's ink may start or end a px away from where Chrome's does on Windows, and three
#: elsewhere (see test_properties_look.py).
TEXT_SLACK = 1 if sys.platform == "win32" else 3
#: How far the picture of a part may be from the mockup's on average, a level of a channel,
#: with its texts and icons masked: smoothing differs at the edges of a gradient and a curve.
LEVEL = 4
LOOKS = themes.NAMES


class Stub:
    """What a result's legend is given: a viz.FrameSequence's quantity, range and values."""

    def __init__(self, quantity="Utilisation (N+M)", low=0.0, high=1.0):
        self.quantity, self.value_range = quantity, (low, high)
        self.point_values = np.linspace(low, high, 5)
        self.segment_values = None


def shown(qtbot, dialogs, settings, name, page="Results"):
    """The window in the look ``name`` at the mockups' size, on the ribbon's ``page``."""
    look = Look(name)
    appearance = Appearance(None)
    appearance.choose(name)  # which makes it the app's look
    window = MainWindow(dialogs=dialogs, settings=settings, viewports=NullViewport,
                        appearance=appearance, runner=InlineJobRunner())
    qtbot.addWidget(window)
    window.setMinimumSize(0, 0)
    window.resize(WIDTH, HEIGHT - round(look.px("titleH")))
    with qtbot.waitExposed(window):
        window.show()
    window.reset_layout()
    qtbot.waitUntil(lambda: window.properties.width() == PROPERTIES_WIDTH, timeout=1000)
    window.command_bar.tabs[TABS.index(page)].click()
    qtbot.waitUntil(lambda: window.view.viewport is not None, timeout=3000)
    window.new_example("Portal frame (2D)")
    qtbot.wait(20)
    return window, look


def inner_width(name, screen="Main"):
    """The width of the mockup's 3D view inside its border."""
    width, border = ORACLE[(screen, name)]["viewport"][2], ORACLE[(screen, name)]["viewport"][4]
    return width - 2 * border


def picture(window):
    return rgb(on_screen(window)).astype(int)


def reference(screen, name, part):
    path = Path(__file__).parent / "results_reference" / f"{screen.lower()}-{name}-{part}.png"
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def where(window, widget):
    """``widget``'s top left in ``window``'s pixels, plus the title bar the mockups' pages
    have above the window: the page's px."""
    corner = widget.mapTo(window, QPoint(0, 0))
    return corner.x(), corner.y() + round(Look(window.look.name).px("titleH"))


def crop(pixels, window, x, y, w, h):
    """The part of the window's ``pixels`` at page px (x, y, w, h)."""
    top = y - round(window.look.px("titleH"))
    return pixels[top:top + h, x:x + w]


def text_mask(shape, texts, origin=(0, 0), grow=(3, 2)):
    """True where no text of ``texts`` is, each (text, x, y, w, h, ...) a box grown by
    ``grow`` px, in a picture whose top left is ``origin`` in the texts' px."""
    keep = np.ones(shape, bool)
    for _, x, y, w, h, *_ in texts:
        keep[max(0, int(y - origin[1] - grow[1])):int(y + h - origin[1] + grow[1] + 1),
             max(0, int(x - origin[0] - grow[0])):int(x + w - origin[0] + grow[0] + 1)] = False
    return keep


def level_of(ours, ref, keep):
    """How far two pictures are apart over the pixels ``keep`` holds: the mean of the most
    any channel differs."""
    return float(np.abs(ours - ref).max(axis=2)[keep].mean())


def check_ink(ours, ref, texts, origin, label, extra=0):
    """Each of ``texts`` (as the oracle has them), whose picture starts at ``origin``: the ink
    of ours first and last column and top and bottom row within TEXT_SLACK of the reference's, and
    ``extra`` more where Chrome sets light text on dark a little bolder than Qt does."""
    height, width, _ = ours.shape
    for text, x, y, w, h, *_ in texts:
        if text == "·":  # Qt takes it from another font than Chrome does: held by its place
            continue
        left, top = int(x - origin[0]), int(y - origin[1])
        box = (max(left - 2, 0), max(top - 1, 0), min(left + int(w) + 4, width),
               min(top + int(h) + 2, height))
        in_ours, in_ref = extent(ink(ours, box)), extent(ink(ref, box))
        assert in_ours and in_ref, (label, text)
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= TEXT_SLACK + extra + (
                    label.endswith("drafting") or " drafting" in label), (
                    label, text, in_ours, in_ref)


def centroid(pixels, box):
    """Where the ink of ``pixels`` in ``box`` (x0, y0, x1, y1) is centred, (x, y), weighing each
    pixel by how far it is from the box's corner pixel's colour: unlike an ink's first and last
    row, a baseline that is a little off moves it."""
    x0, y0, x1, y1 = box
    part = pixels[y0:y1, x0:x1]
    weight = np.abs(part - part[0, 0]).sum(axis=2).astype(float)
    ys, xs = np.mgrid[0:weight.shape[0], 0:weight.shape[1]]
    return x0 + (weight * xs).sum() / weight.sum(), y0 + (weight * ys).sum() / weight.sum()


def check_centroids(ours, ref, texts, origin, label, along=None, across=0.4):
    """Each of ``texts``' ink is centred within ``along`` px of the reference's across the line
    and ``across`` px up or down: the slack of check_ink would let a whole row's difference
    through on every text, which is a baseline that is off. Along the line, 1 px on Windows
    and TEXT_SLACK elsewhere, whose fonts set words a little wider than Chrome on Windows."""
    if along is None:
        along = 1.0 if sys.platform == "win32" else TEXT_SLACK
    height, width, _ = ours.shape
    for text, x, y, w, h, *_ in texts:
        if text == "·":
            continue
        left, top = int(x - origin[0]), int(y - origin[1])
        box = (max(left - 2, 0), max(top - 1, 0), min(left + int(w) + 4, width),
               min(top + int(h) + 2, height))
        (ox, oy), (rx, ry) = centroid(ours, box), centroid(ref, box)
        assert abs(oy - ry) <= across, (label, text, "up or down", oy - ry)
        assert abs(ox - rx) <= along, (label, text, "along", ox - rx)


def snapped(value):
    """A px of Chrome's layout as the device pixel it paints at: halves round up."""
    return int(np.floor(value + 0.5))


# ---- the colour legend ------------------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_legend_stands_where_the_mockup_has_it_and_is_laid_out_as_it_is(
        qtbot, dialogs, settings, name):
    """100 px wide, 96 px down and 12 in from the right, 212 high: the unit and name 16 and
    14 px lines, the 12 by 150 bar, the marks 4 px ticks and mono numbers, to the px."""
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Main", name)]["legend"]
    legend = window.view.legend
    legend.show_sequence(Stub())
    window.view.place_overlays()
    x, y, w, h = want["rect"]
    # The window's middle column is wider than the mockups' (the Browser and Properties keep
    # theirs), so what stands from the right edge is held to its distance from it.
    from_right = inner_width(name) - x
    assert (legend.x(), legend.y(), legend.width(), legend.height()) == (
        window.view.width() - from_right, 96, w, h) and from_right == 100 + 12
    assert legend.accessibleName() == "Colour legend: Utilisation (N+M), 0 to 1" == legend_name(
        Stub())
    head, unit = want["texts"][:2]
    assert (head[0], unit[0]) == ("Utilisation", "N+M") == (legend.heading, legend.unit)
    assert [text for _, text in legend.marks] == ["0.00", "0.25", "0.50", "0.75", "1.00"]
    assert mark_texts([0, 0.25, 0.5, 0.75, 1]) == ["0.00", "0.25", "0.50", "0.75", "1.00"]


@pytest.mark.parametrize("name", LOOKS)
def test_the_legends_picture_is_the_mockups_but_for_the_glyphs(qtbot, dialogs, settings, name):
    """Card, border, bar and ticks within a few levels of Edge's picture, texts masked; each
    text's ink where Chrome's is."""
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Main", name)]["legend"]
    window.view.legend.show_sequence(Stub())
    window.view.place_overlays()
    qtbot.wait(20)
    legend = window.view.legend
    vx, vy = where(window, window.view)
    x, y, w, h = want["rect"]
    ours = crop(picture(window), window, vx + legend.x(), vy + legend.y(), w, h)
    ref = reference("Main", name, "legend")
    assert ours.shape == ref.shape
    texts = [(t[0], t[1] - x, t[2] - y, t[3], t[4], *t[5:]) for t in want["texts"]]
    keep = text_mask(ours.shape[:2], texts)
    level = level_of(ours, ref, keep)
    print(f"legend {name}: {level:.2f}")
    assert level <= LEVEL
    check_ink(ours, ref, texts, (0, 0), f"legend {name}")


@pytest.mark.parametrize("name", LOOKS)
def test_the_legends_tick_marks_are_on_the_mockups_rows(qtbot, dialogs, settings, name):
    """Each of the five marks on the row Chrome puts it, the first and last included, where a
    half falls to the row below (Python's round would take it to the even one)."""
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Main", name)]["legend"]
    window.view.legend.show_sequence(Stub())
    window.view.place_overlays()
    qtbot.wait(20)
    legend = window.view.legend
    vx, vy = where(window, window.view)
    x, y, w, h = want["rect"]
    ours = crop(picture(window), window, vx + legend.x(), vy + legend.y(), w, h)
    ref = reference("Main", name, "legend")
    for tick in want["ticks"]:
        left, top = int(tick[0] - x), int(tick[1] - y)
        box = (left, top - 3, left + 4, top + 4)
        in_ours, in_ref = extent(ink(ours, box, threshold=8)), extent(ink(ref, box, threshold=8))
        assert in_ours and in_ref, tick
        assert in_ours[1] == in_ref[1], (tick, in_ours, in_ref)


@pytest.mark.parametrize("name", LOOKS)
def test_the_legends_card_is_the_overlay_colour_over_the_views_background(
        qtbot, dialogs, settings, name):
    """Its colour at its top left inside the border and at its foot, as Edge draws it over
    the view's gradient, and its border and ticks in the looks' own colours."""
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Main", name)]["legend"]
    window.view.legend.show_sequence(Stub())
    window.view.place_overlays()
    qtbot.wait(20)
    vx, vy = where(window, window.view)
    x, y, w, h = want["rect"]
    legend = window.view.legend
    ours = crop(picture(window), window, vx + legend.x(), vy + legend.y(), w, h)
    ref = reference("Main", name, "legend")
    for px_x, px_y in ((4, 4), (w - 5, h - 5), (w // 2, 4), (w // 2, h - 4)):
        assert near(tuple(ours[px_y, px_x]), tuple(ref[px_y, px_x]), 4), (px_x, px_y)
    # The border: 1 px, in the overlay's border colour, where Edge draws it.
    assert near(tuple(ours[h // 2, 0]), tuple(ref[h // 2, 0]), 4)
    assert near(tuple(ours[0, w // 2]), tuple(ref[0, w // 2]), 4)
    assert near(tuple(ours[h // 2, 1]), tuple(ref[h // 2, 1]), 4)


@pytest.mark.parametrize("name", LOOKS)
def test_the_legends_bar_is_the_looks_own_colour_scale(qtbot, dialogs, settings, name):
    """The bar at its foot is the scale's low end, at its top the high end, and in between
    the nine stops, within a few levels, as Edge draws the mockup's gradient."""
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Main", name)]["legend"]
    window.view.legend.show_sequence(Stub())
    window.view.place_overlays()
    qtbot.wait(20)
    vx, vy = where(window, window.view)
    x, y, w, h = want["rect"]
    bx, by, bw, bh = want["bar"]
    legend = window.view.legend
    ours = crop(picture(window), window, vx + legend.x(), vy + legend.y(), w, h)
    ref = reference("Main", name, "legend")
    column = int(bx - x + bw / 2)
    for row in range(int(by - y) + 3, int(by - y + bh) - 3, 7):
        assert near(tuple(ours[row, column]), tuple(ref[row, column]), 8), row
    colours = scale_colors(window.view.colors["scale"])
    assert len(colours) == 9 and colours[0] != colours[-1]


# ---- the viewport's tools --------------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_tools_stand_where_the_mockup_has_them_each_button_28_px(
        qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Main", name)]["tools"]
    tools, tab = window.view.tools, window.view
    x, y, w, h = want["rect"]
    assert (tools.width(), tools.height()) == (w, h)
    assert tools.x() == snapped((tab.width() - w) / 2) and tools.y() == snapped(y)
    assert tools.y() == tab.height() - 12 - h
    assert tools.accessibleName() == "Viewport tools"
    names = {button.accessibleName(): button for button in tools.findChildren(QWidget)
             if button.accessibleName() and button is not tools}
    assert set(want["buttons"]) <= set(names)
    for label, (bx, by, bw, bh) in want["buttons"].items():
        button = names[label]
        assert (button.x(), button.y(), button.width(), button.height()) == (
            snapped(bx) - snapped(x), snapped(by) - snapped(y), bw, bh), label
    rx, ry, rw, rh = want["rule"]
    assert tools.divider.width() == 1 + 8 and tools.divider.height() == rh


@pytest.mark.parametrize("name", LOOKS)
def test_the_tools_picture_is_the_mockups_but_for_the_icons(qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Main", name)]["tools"]
    vx, vy = where(window, window.view)
    x, y, w, h = want["rect"]
    tools = window.view.tools
    left, top = snapped(x) - 2, snapped(y) - 2  # in the mockup's view
    ours = crop(picture(window), window, vx + tools.x() - 2, vy + tools.y() - 2, w + 4, h + 4)
    ref = reference("Main", name, "tools")
    assert ours.shape == ref.shape
    keep = np.ones(ours.shape[:2], bool)
    for bx, by, bw, bh in want["buttons"].values():
        keep[int(snapped(by) - top):int(snapped(by) - top + bh),
             int(snapped(bx) - left):int(snapped(bx) - left + bw)] = False
    level = level_of(ours, ref, keep)
    print(f"tools {name}: {level:.2f}")
    assert level <= LEVEL
    # Each icon drawn in the muted colour, 18 px, where Edge's is: its ink within the box.
    for label, (bx, by, bw, bh) in want["buttons"].items():
        box = (int(snapped(bx) - left), int(snapped(by) - top),
               int(snapped(bx) - left + bw), int(snapped(by) - top + bh))
        in_ours, in_ref = extent(ink(ours, box)), extent(ink(ref, box))
        assert in_ours and in_ref, label
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= 2, (label, in_ours, in_ref)


# ---- the stepper strip -------------------------------------------------------------------------

#: What the mockups' two steppers say, which the strip is given to be drawn as they are: the
#: Diagrams' one load case with its controls off, and Main's increment 18 of 20.
STEPPERS = {"Diagrams": ("load case", 1, 0, "SLS-1"), "Main": ("increment", 20, 17, "λ = 0.90")}
STEPPER_COMBOS = [(screen, name) for screen in STEPPERS for name in LOOKS]


def stepped(qtbot, dialogs, settings, screen, name):
    window, look = shown(qtbot, dialogs, settings, name)
    window.stepper.show_steps(*STEPPERS[screen])
    qtbot.wait(20)
    return window, look


def card_pictures(window, screen, name):
    """The window's picture of the bottom card's top, and Edge's, 78 px of it: the stepper
    strip, and the tab strip under it."""
    want = ORACLE[(screen, name)]["stepper"]
    x, y = where(window, window.bottom)
    w = window.bottom.width()
    assert w == want["card"][2] and window.bottom.height() == want["card"][3]
    return crop(picture(window), window, x, y, w, 78), reference(screen, name, "card"), want


@pytest.mark.parametrize(("screen", "name"), STEPPER_COMBOS)
def test_the_stepper_strips_parts_are_where_the_mockup_puts_them(
        qtbot, dialogs, settings, screen, name):
    """The strip tlH high with its rule under it, the three buttons btn px square 2 px apart
    and 8 px in, the track after them 12 px on and flexible, the words after it, to the px."""
    window, look = stepped(qtbot, dialogs, settings, screen, name)
    want = ORACLE[(screen, name)]["stepper"]
    stepper = window.stepper
    cx, cy = where(window, window.bottom)

    def rel(widget):
        x, y = where(window, widget)
        return x - cx, y - cy, widget.width(), widget.height()

    assert rel(stepper) == tuple(want["row"]) == (
        want["row"][0], want["row"][0], window.bottom.width() - 2 * want["row"][0],
        round(look.px("tlH")))
    for label, (box, _bg, _color, _op) in want["buttons"].items():
        [button] = [b for b in (stepper.previous, stepper.play, stepper.next)
                    if b.accessibleName() == label]
        x, y, w, h = rel(button)
        assert (x, y, w, h) == (snapped(box[0]), snapped(box[1]), box[2], box[3]), label
    x, y, w, h = rel(stepper.track)
    assert (x, w) == (snapped(want["track"][0] - 7), snapped(want["track"][2] + 14)) or (
        abs(x - (want["track"][0] - 7)) <= 1 and abs(w - (want["track"][2] + 14)) <= 1)
    assert h == 24
    # The words follow the track 12 px on, and end where the row's padding begins.
    words = stepper.words
    wx, _, ww, _ = rel(words)
    assert abs(wx - snapped(want["words"][0][1])) <= 1
    assert abs(wx + ww - snapped(want["words"][-1][1] + want["words"][-1][3])) <= 1


@pytest.mark.parametrize(("screen", "name"), STEPPER_COMBOS)
def test_the_stepper_strips_picture_is_the_mockups_but_for_the_glyphs(
        qtbot, dialogs, settings, screen, name):
    """The strip and the tab strip under it, its texts and icons masked, within a few
    levels of Edge's: the rule, the track, its fill, its ticks and the thumb in the looks'
    colours, the buttons faint and fainter off, Play on the soft accent."""
    window, look = stepped(qtbot, dialogs, settings, screen, name)
    ours, ref, want = card_pictures(window, screen, name)
    assert ours.shape == ref.shape
    keep = text_mask(ours.shape[:2], want["words"])
    # The tab strip's own texts and buttons are the panel's, held in the Browser's tests.
    keep[want["row"][3] + 1:, :] = False
    for x, y, w, h in want["icons"]:
        keep[int(y) - 1:int(y + h) + 2, int(x) - 1:int(x + w) + 2] = False
    level = level_of(ours, ref, keep)
    print(f"stepper {screen} {name}: {level:.2f}")
    assert level <= LEVEL
    check_ink(ours, ref, want["words"], (0, 0), f"stepper {screen} {name}")
    check_centroids(ours, ref, want["words"], (0, 0), f"stepper {screen} {name}")


@pytest.mark.parametrize(("screen", "name"), STEPPER_COMBOS)
def test_the_steppers_icons_are_16_px_and_where_the_mockups_are(
        qtbot, dialogs, settings, screen, name):
    window, look = stepped(qtbot, dialogs, settings, screen, name)
    ours, ref, want = card_pictures(window, screen, name)
    for x, y, w, h in want["icons"]:
        box = (int(x) - 1, int(y) - 1, int(x + w) + 2, int(y + h) + 2)
        in_ours, in_ref = extent(ink(ours, box, threshold=16)), extent(ink(ref, box, threshold=16))
        assert in_ours and in_ref, (x, y)
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= 1, (x, y, in_ours, in_ref)


# ---- the Results ribbon ------------------------------------------------------------------------

def result_buttons(window):
    """The Results ribbon's buttons by their names, with the ribbon: {name: button}."""
    page = window.ribbon.pages.widget(TABS.index("Results"))
    return {button.defaultAction().iconText(): button for group in page.groups
            for button in group.buttons if not button.isHidden()}


@pytest.mark.parametrize("name", LOOKS)
def test_the_ribbons_buttons_are_the_mockups_size_and_height_and_their_names_are_too(
        qtbot, dialogs, settings, name):
    """Each button the app has of the mockups' ribbon is as wide and high, at the same height
    in the ribbon, as the mockup's, and a group's buttons are as far apart."""
    window, look = shown(qtbot, dialogs, settings, name)
    window.run_analysis()
    window.view.choose("Deflected shape")
    qtbot.wait(20)
    want = ORACLE[("Main", name)]["ribbon"]
    ribbon_x, ribbon_y = where(window, window.ribbon)
    buttons = result_buttons(window)
    found = 0
    for text, (_x, y, w, h), *_ in want["buttons"]:
        if text not in buttons:
            continue
        button = buttons[text]
        bx, by = where(window, button)
        found += 1
        # A button of a choice is as wide as its name in the heavier weight, a px more.
        assert abs(button.width() - round(w)) <= 2 and button.height() == h, text
        assert abs(by - ribbon_y - snapped(y)) <= 1, text  # Qt's centring rounds down
    assert found >= 7  # Displacement, Stress, Deformed, Undeformed ghost, Labels, Image, CSV
    assert {"Mode shape", "Buckling shape"} <= set(
        action.iconText() for action in window.view.quantity_actions.values())
    # What the engine has no data or code for isn't there: hidden until it works.
    for left_out in ("Utilisation", "Reactions", "Contours", "Pick node", "Pick member",
                     "Path plot", "Report"):
        assert left_out not in buttons


@pytest.mark.parametrize("name", LOOKS)
def test_the_ribbons_picture_is_the_mockups_where_the_buttons_are_alike(
        qtbot, dialogs, settings, name):
    """The buttons that are in the state the mockup draws them in (Deformed, Undeformed ghost
    and Labels, Image and CSV, with Stress off), their boxes within a few levels of Edge's,
    the icons and names masked, and each name's ink where Edge's is."""
    window, look = shown(qtbot, dialogs, settings, name)
    window.run_analysis()
    window.view.choose("Deflected shape")
    window.view.set_labels(False)  # as the mockup has it
    qtbot.wait(20)
    want = ORACLE[("Main", name)]["ribbon"]
    ribbon_x, ribbon_y = where(window, window.ribbon)
    pixels = picture(window)
    ref = reference("Main", name, "ribbon")
    buttons = result_buttons(window)
    checked = 0
    for text, (x, y, _w, h), *_ in want["buttons"]:
        if text not in ("Stress", "Deformed", "Undeformed ghost", "Labels", "Image", "CSV"):
            continue
        bx, by = where(window, buttons[text])
        width = buttons[text].width()
        ours = crop(pixels, window, bx, by, width, h)
        theirs = ref[snapped(y):snapped(y) + h, snapped(x):snapped(x) + width]
        assert ours.shape == theirs.shape, text
        keep = np.ones(ours.shape[:2], bool)
        keep[2:-2, 6:-6] = False  # the icon and the name, which are held apart
        level = level_of(ours, theirs, keep)
        assert level <= LEVEL, (text, level)
        box_ours = (0, 26, ours.shape[1], h - 1)
        in_ours, in_ref = extent(ink(ours, box_ours)), extent(ink(theirs, box_ours))
        assert in_ours and in_ref, text
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= TEXT_SLACK + 1, (
                    text, in_ours, in_ref)
        # The name's ink is centred where Chrome's is, not a row low.
        sub_ours, sub_ref = ours[26:h - 1], theirs[26:h - 1]
        cols = slice(3, ours.shape[1] - 3)
        (ox, oy), (rx, ry) = (centroid(part[:, cols], (0, 0, part[:, cols].shape[1],
                                                       part.shape[0]))
                              for part in (sub_ours, sub_ref))
        assert abs(oy - ry) <= 0.4 and abs(ox - rx) <= 1.5, (text, ox - rx, oy - ry)
        checked += 1
    assert checked == 6


# ---- the status bar's zoom ----------------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_status_bars_zoom_is_the_mockups_button(qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Main", name)]["status"]
    zoom = window.zoom
    # Its width is its words', which Linux's fonts set a little wider than Chrome on Windows.
    reach = 1 if sys.platform == "win32" else TEXT_SLACK
    assert zoom.width() == round(want["rect"][2]) or abs(zoom.width() - want["rect"][2]) <= reach
    assert zoom.text() == "100%" and zoom.accessibleName() == "Zoom 100%"
    zx, zy = where(window, zoom)
    sx, sy = where(window, window.status_bar)
    assert abs((zx - sx) + zoom.width() - (1440 - round(look.px("frameX")))) <= 1
    assert zy - sy <= snapped(want["rect"][1])  # an item fills the bar's height


@pytest.mark.parametrize(("screen", "name"), STEPPER_COMBOS)
def test_the_tracks_thumb_ticks_and_the_off_buttons_are_the_mockups_size_and_strength(
        qtbot, dialogs, settings, screen, name):
    """The thumb 14 px round, each tick 1 by 5 px, found where Edge's ink is within a px; and
    the icons of buttons that are off no darker than Edge's (faint, and 60 % of that)."""
    window, look = stepped(qtbot, dialogs, settings, screen, name)
    ours, ref, want = card_pictures(window, screen, name)

    def same_ink(rect, reach=1, threshold=16):
        x, y, w, h = rect
        box = (int(x) - 3, int(y) - 3, int(x + w) + 3, int(y + h) + 3)
        in_ours, in_ref = extent(ink(ours, box, threshold=threshold)), extent(
            ink(ref, box, threshold=threshold))
        assert in_ours and in_ref, rect
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= reach, (
                    rect, in_ours, in_ref)

    same_ink(want["thumb"], reach=1 if screen == "Diagrams" else 0)
    if screen == "Main":  # the ring is centred where the mockup's is, not a third of a px off
        x, y, w, h = want["thumb"]
        box = (int(x) - 2, int(y) + 2, int(x + w) + 3, int(y + h) - 1)
        (ox, oy), (rx, ry) = centroid(ours, box), centroid(ref, box)
        assert abs(ox - rx) <= 0.2 and abs(oy - ry) <= 0.3, (ox - rx, oy - ry)
    same_ink(want["ticks"][0], threshold=8)
    same_ink(want["ticks"][-1], threshold=8)
    if screen == "Diagrams":  # the controls off
        for x, y, w, h in want["icons"]:
            part = (slice(int(y), int(y + h)), slice(int(x), int(x + w)))
            assert abs(ours[part].min() - ref[part].min()) <= 30, (x, y)


def test_the_last_mode_has_no_next_and_the_first_no_previous(window):
    stepper = window.stepper
    stepper.show_steps("mode", 3, 2, "40 Hz")
    assert stepper.previous.isEnabled() and not stepper.next.isEnabled()
    stepper.show_steps("mode", 3, 0, "10 Hz")
    assert not stepper.previous.isEnabled() and stepper.next.isEnabled()


@pytest.mark.parametrize("name", LOOKS)
def test_the_thumb_is_ringed_in_the_accent_where_the_steps_are_on(
        qtbot, dialogs, settings, name):
    window, look = stepped(qtbot, dialogs, settings, "Main", name)
    ours, ref, want = card_pictures(window, "Main", name)
    x, y, w, h = want["thumb"]
    row = slice(int(x), int(x + w) + 1)
    middle = int(y + h / 2)
    # The ring's strongest pixel along the thumb's middle row, in each picture.
    strongest = [min(map(tuple, picture[middle, row]), key=lambda c: sum(c))
                 for picture in (ours, ref)]
    assert near(strongest[0], strongest[1], 24), strongest


@pytest.mark.parametrize(("screen", "name"), STEPPER_COMBOS)
def test_the_tracks_parts_are_the_sizes_the_mockup_gives_them(screen, name):
    from flexus.gui.qt import stepper

    want = ORACLE[(screen, name)]["stepper"]
    assert tuple(want["thumb"][2:]) == (stepper.THUMB, stepper.THUMB)
    assert all(tick[2:] == (1, stepper.TICK_LENGTH) for tick in want["ticks"])
    assert want["track"][3] == stepper.BAR_THICK
    assert want["thumb_border"] and want["row"][3] == round(Look(name).px("tlH"))


# ---- the ribbon's border and rules at other display scales ----------------------------

@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_ribbons_border_and_rules_are_one_device_pixel_at_125_and_150_percent(scale, name):
    """The ribbon's border, where the look has one, and the rules between its groups, each one
    device pixel thick wherever the scale puts it, with no fainter second line beside
    (tests/gui_qt/scaled_ribbon.py, in a process of its own, as a scale can't be changed once
    the app is up)."""
    import json
    import os
    import subprocess

    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_ribbon"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale, "FLEXUS_LOOK": name,
                               "PYTHONPATH": os.pathsep.join(
                                   [str(root / "src"), str(root), os.environ.get(
                                       "PYTHONPATH", "")])},
                          capture_output=True, text=True, check=True, timeout=120)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["scale"] == float(scale)
    edges = {"daylight": ("top", "bottom", "left", "right"), "midnight": ("top", "bottom",
                                                                          "left", "right"),
             "drafting": ("top", "bottom"), "graphite": ()}[name]
    for part, (runs, stray) in seen["parts"].items():
        if part.startswith("rule") or part in edges:
            assert runs == [1], (part, runs)
        if part.startswith("rule") or part in edges or part in ("top", "left", "right"):
            assert stray == 0, (part, stray)


@pytest.mark.parametrize("ratio", [1.0, 1.25, 1.5])
def test_a_card_over_the_interactive_view_paints_every_pixel_its_window_shows(qtbot, ratio):
    """Over the interactive view a card is a window of its own (WA_NativeWindow), which shows
    black wherever the card leaves a pixel unpainted: its corners outside the curve, and its
    edges at 125 or 150 %, where they fall inside a device pixel. There it paints the view's
    background under the card first, to the last device pixel."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QRegion

    from flexus.gui.qt.overlays import Frosted

    class Card(Frosted):
        def paintEvent(self, _event):  # noqa: N802
            self.paint_card(QPainter(self))

    card = Card()
    qtbot.addWidget(card)
    card.resize(121, 61)
    card.set_backdrop(QColor("#FFFFFF"), QColor("#E4E9F0"), 600, 100)

    def drawn():
        image = QImage(round(121 * ratio), round(61 * ratio), QImage.Format.Format_ARGB32)
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.GlobalColor.transparent)
        card.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        rows = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(),
                                                                  image.bytesPerLine())
        # Copied while the image lives: its memory goes with it.
        return rows[:, :4 * image.width()].reshape(image.height(), image.width(), 4).copy()

    card.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
    pixels = drawn()
    assert (pixels[..., 3] == 255).all()  # every pixel, corners and edges
    blue, green, red = pixels[0, 0, :3]
    assert min(red, green, blue) > 240  # the view's background at the card's top, near white

