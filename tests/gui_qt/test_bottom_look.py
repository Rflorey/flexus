"""The bottom panel held to the mockups (docs/design/mockups/Diagrams.dc.html and Main.dc.html),
in every look: the tab strip (heights, the text's ink within TEXT_SLACK, the active tab's
underline, the Problems badge, Export plot and Maximise), the Plot tab's title line, legend chips,
panel frames, fills, the playhead and its chips, and the status bar's warning item, each where
Chrome puts it (panel_mockup.py, measured in headless Edge, never the app's own numbers) with the
picture against Edge's but for the glyphs. The plot is the mockup's own member B7, drawn from the
numbers the mockup draws.

As in test_results_look.py, Qt's and matplotlib's glyphs differ from Chrome's, so text is held to
the reference only by where its ink starts and ends, within TEXT_SLACK, never pixel for pixel.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from flexus.app import diagrams, plots
from flexus.app.problems import WARNING, Problem

from .panel_mockup import PANEL
from .pictures import ink, near
from .test_results_look import (LEVEL, LOOKS, check_centroids, check_ink, crop,
                                level_of, picture, reference, shown, text_mask, where)

#: The curves the Diagrams mockup draws for member B7, as its panels' values: its My (sagging
#: positive, drawn down, -6 to 6) and Vz (up, -12 to 12), 41 stations along 3.00 m.
MY = [-4.68, -3.84, -3.02, -2.26, -1.54, -0.86, -0.22, 0.36, 0.9, 1.4, 1.86, 2.28, 2.64, 2.98,
      3.26, 3.5, 3.68, 3.84, 3.94, 4.0, 4.02, 4.0, 3.92, 3.82, 3.66, 3.46, 3.22, 2.92, 2.58, 2.22,
      1.8, 1.32, 0.82, 0.26, -0.34, -0.98, -1.66, -2.38, -3.16, -3.98, -4.84]
VZ = [-11.2, -10.64, -10.08, -9.52, -8.96, -8.4, -7.84, -7.28, -6.72, -6.16, -5.6, -5.04, -4.48,
      -3.92, -3.36, -2.8, -2.24, -1.6, -1.04, -0.48, 0.08, 0.64, 1.2, 1.76, 2.32, 2.88, 3.44, 4.0,
      4.56, 5.12, 5.68, 6.24, 6.8, 7.36, 7.92, 8.48, 9.04, 9.6, 10.16, 10.72, 11.28]
SHORT = "Member B21 is short (0.12 m)"
#: How far an edge or a box may be from Chrome's, in px: a half px is rounded either way.
EDGE = 1.0


def mockup_plot():
    """The plot of member B7 as the Diagrams mockup draws it."""
    x = np.linspace(0.0, 3.0, 41)
    top = plots.Panel(diagrams.force_named("My"), np.array(MY), 6.0, True, -1)
    strip = plots.Panel(diagrams.force_named("Vz"), np.array(VZ), 12.0, False, 1)
    return plots.MemberPlot("B7", 3.0, x, top, strip)


def panel_window(qtbot, dialogs, settings, name):
    """The window in the look ``name`` at the mockups' size, its bottom panel showing B7's plot
    and one warning, as the Diagrams mockup does."""
    window, look = shown(qtbot, dialogs, settings, name)
    window.results_panel.show_problems([Problem(WARNING, SHORT, None)])
    window.results_panel.plot.show_plot(mockup_plot())
    # The mockup's svg keeps its aspect ratio in the wide cards of Drafting and Graphite, leaving
    # the sides empty; the app's figure fills the card, unless asked to meet the mockup.
    window.results_panel.plot.canvas.meet = True
    qtbot.wait(40)
    return window, look


def card_origin(window):
    return where(window, window.bottom)


def part(window, x, y, w, h):
    """The window's picture at (x, y, w, h) of the bottom card, in page px."""
    cx, cy = card_origin(window)
    return crop(picture(window), window, cx + x, cy + y, w, h)


def shift(texts, x, y):
    """Texts (text, x, y, w, h, ...) moved by (x, y)."""
    return [(t[0], t[1] + x, t[2] + y, t[3], t[4], *t[5:]) for t in texts]


def close(a, b, within=EDGE):
    return abs(a - b) <= within


# ---- the card and the strip -------------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_bottom_card_stands_where_the_mockup_has_it_and_lays_out_its_parts(
        qtbot, dialogs, settings, name):
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]
    cx, cy, cw, ch = want["card"]
    assert card_origin(window) == (cx, cy)
    assert (window.bottom.width(), window.bottom.height()) == (cw, ch)
    panel = window.results_panel
    bottom = window.bottom

    def at(widget):
        return widget.mapTo(bottom, widget.rect().topLeft()).toTuple()

    sx, sy, sw, sh = want["strip"]["rect"]
    px, py, pw, ph = want["panel"]
    vx, vy, vw, vh = want["svg"]["rect"]
    hx, hy, hw, hh = want["header"]["rect"]
    assert at(panel.tabs.tabBar()) == (want["strip"]["tabs"][0]["rect"][0], sy)
    assert panel.tabs.tabBar().height() == sh - 1 == round(look.px("ptabH")) - 1
    assert at(panel.plot) == (px, py) and panel.plot.size().toTuple() == (pw, ph)
    assert at(panel.plot.header) == (hx, hy) and panel.plot.header.size().toTuple() == (hw, hh)
    assert at(panel.plot.canvas) == (vx, vy)
    assert panel.plot.canvas.size().toTuple() == (vw, vh)


@pytest.mark.parametrize("screen", ["Diagrams", "Main"])
@pytest.mark.parametrize("name", LOOKS)
def test_the_tabs_are_where_the_mockup_has_them_with_the_badge_and_the_buttons(
        qtbot, dialogs, settings, name, screen):
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[(screen, name)]["strip"]
    bar = window.results_panel.tabs.tabBar()
    want_y = want["rect"][1]
    assert [bar.tabText(i) for i in range(bar.count())] == [t["name"] for t in want["tabs"]]
    left = want["tabs"][0]["rect"][0]
    for i, tab in enumerate(want["tabs"]):
        x, y, w, h = tab["rect"]
        rect = bar.tabRect(i)
        # Qt draws Drafting's 12.5 px text at 13, which makes its tabs a px or two wider.
        slack = 2.5 if name == "drafting" else EDGE
        assert close(rect.x() + left, x, slack) and close(rect.width(), w, slack), (
            tab["name"], rect, tab["rect"])
        assert rect.height() == h and y == want_y
    # The badge: 18 px high, as wide as its number needs, 6 px after the name.
    bx, by, bw, bh = want["badge"]["rect"]
    assert bar.badge(1) == 1 and (bw, bh) == (18, 18)
    name_end = want["tabs"][1]["text"][1] + want["tabs"][1]["text"][3]
    assert close(bx - name_end, 6, 0.5)
    # Export plot and Maximise: 26 px, 2 px apart, centred on the strip.
    panel = window.results_panel
    for label, button in (("Export plot", panel.export_button),
                          ("Maximise panel", panel.tabs.maximise_button)):
        x, y, w, h = want["buttons"][label]
        corner = button.mapTo(window.bottom, button.rect().topLeft())
        assert (w, h) == (26, 26) == (button.width(), button.height()), label
        assert close(corner.x(), x, 0.5) and close(corner.y(), y, 0.5 + 0.5), label
        assert button.accessibleName() == label


@pytest.mark.parametrize("name", LOOKS)
def test_the_strips_picture_is_the_mockups_but_for_the_glyphs(qtbot, dialogs, settings, name):
    """The strip's colour and rule, the underline of the tab shown, and the badge's chip within
    a few levels of Edge's picture, texts and icons masked; each text's ink where Chrome's is,
    and its centre."""
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["strip"]
    sx, sy, sw, sh = want["rect"]
    ours = part(window, sx, sy, sw, sh)
    ref = reference("Diagrams", name, "panel-strip")
    assert ours.shape == ref.shape
    texts = [t["text"] for t in want["tabs"]] + [want["badge"]["text"]]
    texts = shift(texts, -sx, -sy)
    icons = [("", x - sx, y - sy, w, h) for x, y, w, h in want["icons"]]
    keep = text_mask(ours.shape[:2], texts + icons)
    level = level_of(ours, ref, keep)
    print(f"strip {name}: {level:.2f}")
    assert level <= LEVEL
    check_ink(ours, ref, texts, (0, 0), f"strip {name}")
    check_centroids(ours, ref, texts, (0, 0), f"strip {name}")


@pytest.mark.parametrize("name", LOOKS)
def test_the_tab_shown_is_ruled_in_the_accent_two_px_deep_and_no_other(
        qtbot, dialogs, settings, name):
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["strip"]
    sx, sy, sw, sh = want["rect"]
    ours = part(window, sx, sy, sw, sh)
    ref = reference("Diagrams", name, "panel-strip")
    accent = look.color("accent")
    wanted = (accent.red(), accent.green(), accent.blue())
    for i, tab in enumerate(want["tabs"]):
        x, y, w, h = tab["rect"]
        middle = int(x - sx + w / 2)
        for row in range(int(h) - 2, int(h)):  # the two rows above the strip's rule
            assert near(tuple(ours[row, middle]), wanted, 4) == (i == 0), (tab["name"], row)
            assert near(tuple(ref[row, middle]), wanted, 4) == (i == 0), (tab["name"], row, "ref")
        assert not near(tuple(ours[int(h) - 3, middle]), wanted, 4)  # and 2 rows only


@pytest.mark.parametrize("name", LOOKS)
def test_the_badge_is_the_warning_colour_with_its_number_in_the_on_warning_ink(
        qtbot, dialogs, settings, name):
    window, look = panel_window(qtbot, dialogs, settings, name)
    strip = PANEL[("Diagrams", name)]["strip"]
    want = strip["badge"]
    sx, sy, sw, sh = strip["rect"]
    ours = part(window, sx, sy, sw, sh)
    ref = reference("Diagrams", name, "panel-strip")
    x, y, w, h = want["rect"]
    left, top = int(x - sx), int(y - sy)
    warning, on = look.color("warning"), look.color("onWarning")
    wanted = (warning.red(), warning.green(), warning.blue())
    for dx, dy in ((4, 9), (w - 5, 9), (9, 3), (9, h - 4)):  # clear of the number, inside the chip
        assert near(tuple(ours[top + int(dy), left + int(dx)]), wanted, 4)
        assert near(tuple(ref[top + int(dy), left + int(dx)]), wanted, 4)
    # The corners are rounded off, as Chrome rounds them: off the chip, the strip shows.
    assert not near(tuple(ours[top, left]), wanted, 8)
    assert not near(tuple(ref[top, left]), wanted, 8)
    number = want["text"]
    box = (int(number[1] - sx) - 2, int(number[2] - sy) - 1,
           int(number[1] - sx + number[3]) + 3, int(number[2] - sy + number[4]) + 2)
    mine = ink(ours, box, behind=wanted, threshold=60)
    theirs = ink(ref, box, behind=wanted, threshold=60)
    assert mine.any() and theirs.any()
    centre = np.array((on.red(), on.green(), on.blue()))
    lit = ours[box[1]:box[3], box[0]:box[2]][mine]
    assert np.abs(lit - centre).max(axis=1).min() < 30  # some of the number is in the ink colour


# ---- the title line ---------------------------------------------------------------------------

def plot_part(window, name, x, y, w, h):
    """The window's picture at (x, y, w, h) of the bottom card, with Edge's, cropped to the
    mockup's Plot tab: (ours, ref, the tab's (x, y) in the card)."""
    px, py, pw, ph = PANEL[("Diagrams", name)]["panel"]
    ref = reference("Diagrams", name, "panel-plot")
    return part(window, x, y, w, h), ref[int(y - py):int(y - py) + h, int(x - px):int(x - px) + w]


@pytest.mark.parametrize("name", LOOKS)
def test_the_title_line_and_its_chips_are_where_the_mockup_has_them(qtbot, dialogs, settings,
                                                                     name):
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["header"]
    header = window.results_panel.plot.header
    hx, hy, hw, hh = want["rect"]
    assert header.size().toTuple() == (hw, hh)
    # Each chip: 22 px high, the same px apart, its right edge the row's.
    rects = header.chip_rects()
    assert len(rects) == len(want["chips"]) == 3
    slack = 2.0 if name == "drafting" else EDGE  # Qt draws Drafting's 12.5 px text at 13
    for rect, chip in zip(rects, want["chips"], strict=True):
        x, y, w, h = chip["rect"]
        assert (rect.height(), y - hy) == (h, rect.top()) == (22, 1)
        assert close(rect.left(), x - hx, slack) and close(rect.width(), w, slack), (rect, chip)
    assert close(rects[-1].right(), hw, 0.5)


@pytest.mark.parametrize("name", LOOKS)
def test_the_title_lines_picture_is_the_mockups_but_for_the_glyphs(qtbot, dialogs, settings,
                                                                    name):
    """Chips' cards, borders and glyphs within a few levels of Edge's picture, the words masked;
    the ink of the title, its span and each chip's words where Chrome's is."""
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["header"]
    hx, hy, hw, hh = want["rect"]
    ours, ref = plot_part(window, name, hx, hy, hw, hh)
    assert ours.shape == ref.shape
    texts = [*want["title"], want["subtitle"], *(t for chip in want["chips"]
                                                    for t in chip["texts"])]
    texts = shift(texts, -hx, -hy)
    keep = text_mask(ours.shape[:2], texts)
    level = level_of(ours, ref, keep)
    print(f"title line {name}: {level:.2f}")
    assert level <= LEVEL
    # The chips' own colours, sampled: the card inside, the border on its edge.
    panel_alt, border = look.color("panelAlt"), look.color("border")
    for chip in want["chips"]:
        x, y, w, h = chip["rect"]
        left, top = int(x - hx + 0.5), int(y - hy + 0.5)
        assert near(tuple(ours[top + 11, left + 4]), tuple(ref[top + 11, left + 4]), 6)
        assert near(tuple(ours[top + 11, left + 4]),
                    (panel_alt.red(), panel_alt.green(), panel_alt.blue()), 6)
        edge = (top, left + int(w / 2))
        assert near(tuple(ours[edge]), tuple(ref[edge]), 12), chip["rect"]
        assert near(tuple(ours[edge]), (border.red(), border.green(), border.blue()), 14)
    # Chrome sets light text on dark, and Drafting's 12.5 px text, a little heavier or wider.
    extra = 1 if look.dark or name == "drafting" else 0
    check_ink(ours, ref, texts, (0, 0), f"title line {name}", extra)


@pytest.mark.parametrize("name", LOOKS)
def test_the_chips_glyphs_are_a_stroke_and_a_dot_in_the_signs_colours(qtbot, dialogs, settings,
                                                                       name):
    """18 by 8 px: a 2 px line (1.5 for the shear's, in the text's colour) and a dot of radius
    2.2 on its middle, in diagPos, diagNeg and the text colour: the pixel at the dot's middle
    is that colour in the mockup's picture and in ours."""
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["header"]
    hx, hy, hw, hh = want["rect"]
    ours, ref = plot_part(window, name, hx, hy, hw, hh)
    for chip, token in zip(want["chips"], ("diagPos", "diagNeg", "text"), strict=True):
        gx, gy, gw, gh = chip["glyph"][0]
        centre = (int(gy - hy + gh / 2), int(gx - hx + gw / 2))
        colour = look.color(token)
        wanted = (colour.red(), colour.green(), colour.blue())
        assert near(tuple(ours[centre]), wanted, 10), (token, ours[centre])
        assert near(tuple(ref[centre]), wanted, 10), (token, ref[centre])
        end = (centre[0], int(gx - hx + 2))  # the stroke, 2 px from its left end
        assert near(tuple(ours[end]), tuple(ref[end]), 40), (token, ours[end], ref[end])


# ---- the figure ---------------------------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_plots_picture_is_the_mockups_but_for_the_glyphs(qtbot, dialogs, settings, name):
    """The grid, axes, ticks, both curves and their fills, the playhead and the end points
    within a few levels of Edge's picture of the mockup's svg, every text masked; each text's
    ink, its numbers, axis title, panel labels and chips, where Chrome's is."""
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["svg"]
    vx, vy, vw, vh = want["rect"]
    ours, ref = plot_part(window, name, vx, vy, vw, vh)
    assert ours.shape == ref.shape
    texts = [(t[0], t[1], t[2], t[3], t[4], *t[5:]) for t in want["texts"]]
    keep = text_mask(ours.shape[:2], texts, grow=(4, 3))
    level = level_of(ours, ref, keep)
    print(f"plot {name}: {level:.2f}")
    assert level <= LEVEL
    # Chrome sets small text on the subpixels of the screen, which fringes its ink by a px.
    check_ink(ours, ref, texts, (0, 0), f"plot {name}", 1)


def accent_rows(image, column, accent, top=8, bottom=112):
    """How many rows of ``image`` in ``column`` (or beside it) are in the accent."""
    return sum(near(tuple(image[row, column]), accent, 60)
               or near(tuple(image[row, column - 1]), accent, 60) for row in range(top, bottom))


@pytest.mark.parametrize("name", LOOKS)
def test_the_plots_fills_playhead_dots_and_chips_are_drawn_in_the_looks_colours(
        qtbot, dialogs, settings, name):
    """Sampled in our picture and in Edge's, where the mockup draws them: the sagging fill (diagPos
    at 26 % over the card) and the hogging fill (diagNeg), the dots at the curve's ends, the
    peak's ring and dot, the accent playhead's dashes and the x chip's fill."""
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["svg"]
    vx, vy, vw, vh = want["rect"]
    ours, ref = plot_part(window, name, vx, vy, vw, vh)
    card = ref[3, 3]  # the card's colour, clear of the figure
    theme = window.look.theme

    def colour_of(token):
        colour = theme.color(token)
        return np.array([colour.r, colour.g, colour.b], dtype=float)

    first, last, ring, dot = want["circles"]
    middle = (int(ring["rect"][1] + ring["rect"][3] / 2), int(ring["rect"][0]
                                                               + ring["rect"][2] / 2))
    left_end = (int(first["rect"][1] + first["rect"][3] / 2),
                int(first["rect"][0] + first["rect"][2] / 2))
    # The zero line is the peak's 4.02 units (5 px each) over its dip. Inside the sagging fill, 6 px
    # under it, and inside the hogging fill, 6 px over it.
    zero = middle[0] - round(4.02 * 5 * want["scale"][2])
    for point, token in (((zero + 6, middle[1] - 60), "diagPos"),
                         ((zero - 6, left_end[1] + 40), "diagNeg")):
        expected = 0.74 * card + 0.26 * colour_of(token)
        assert near(tuple(ours[point]), tuple(np.round(expected).astype(int)), 8), (token, point)
        assert near(tuple(ours[point]), tuple(ref[point]), 8), (token, "against Edge's")
    # The two end dots and the peak's: the sign's colour at the middle of each.
    for circle, token in ((first, "diagNeg"), (last, "diagNeg"), (dot, "diagPos")):
        at = (int(circle["rect"][1] + circle["rect"][3] / 2),
              int(circle["rect"][0] + circle["rect"][2] / 2))
        for image in (ours, ref):
            assert near(tuple(image[at]), tuple(colour_of(token).astype(int)), 24), (token, at)
    # The ring round it is the sign's colour too, the card's inside.
    for image in (ours, ref):
        assert near(tuple(image[middle[0], middle[1] + 5]), tuple(colour_of("diagPos").astype(int)),
                    70)
    # The playhead's dashes, accent, in the column through the peak: as many in ours as in Edge's.
    accent = look.color("accent")
    wanted = (accent.red(), accent.green(), accent.blue())
    mine, theirs = (accent_rows(image, middle[1], wanted) for image in (ours, ref))
    assert mine >= 5 and abs(mine - theirs) <= max(3, 0.3 * theirs), (mine, theirs)
    # The x chip's fill is the accent, ours and theirs, on its left, clear of the number.
    x, y, w, h = want["chip"]["rect"]
    for image in (ours, ref):
        assert near(tuple(image[int(y + h / 2), int(x + 3)]), wanted, 20), name


@pytest.mark.parametrize("screen", ["Diagrams", "Main"])
@pytest.mark.parametrize("name", LOOKS)
def test_the_status_bars_warning_is_where_the_mockup_has_it(qtbot, dialogs, settings, name,
                                                             screen):
    """After the units, the selection and the time, as the mockup's: its icon in the warning
    colour, then the first problem in the muted ink, 6 px apart, within a px of Chrome's places,
    the picture against Edge's but for its words."""
    window, look = shown(qtbot, dialogs, settings, name)
    want = PANEL[(screen, name)]["status"]
    window.selected.setText("1 member selected")
    window.selected.show()
    window.solved_item.setText("Solved in 4.2 s")
    window.solved_item.show()
    item = window.problem_item
    item.setText(SHORT)
    item.setToolTip(SHORT)
    item.show()
    qtbot.wait(40)
    x, y, w, h = want["rect"]
    left = item.mapTo(window.status_bar, item.rect().topLeft())
    # 16 px after the time, as the mockup's items are, wherever the units, the selection and the
    # time put it: those are not this change's.
    solved = window.solved_item
    assert item.x() - (solved.x() + solved.width()) == 16 and item.height() >= h
    assert (item.icon, item.tone) == ("warn", "warning")
    assert window.status_bar.height() == want["footer"][3]
    # Its picture: the icon, and the words' ink where Chrome's is.
    fx, fy = where(window, window.status_bar)
    ours = crop(picture(window), window, fx + left.x() - 2, fy, int(w) + 8, 24)
    ref = reference(screen, name, "panel-status")[:, int(x) - 2:int(x) + int(w) + 6]
    assert ours.shape == ref.shape
    text = want["text"]
    texts = [(text[0], text[1] - x + 2, text[2], text[3], text[4], *text[5:])]
    # (Qt draws Drafting's 11.5 px label at 12, a label's words a few px longer than Chrome's.)
    icon_box = ("", want["icon"][0] - x + 2, want["icon"][1], 14, 14)
    keep = text_mask(ours.shape[:2], [*texts, icon_box],
                     grow=(8, 2) if name == "drafting" else (3, 2))
    # Chrome puts the item a fraction of a px on, and antialiases its icon there: as near as a
    # px either way (Drafting's rule over its status bar moves its middle by one).
    level = min(level_of(np.roll(np.roll(ours, dx, axis=1), dy, axis=0), ref, keep)
                for dx in (-2, -1, 0, 1, 2) for dy in (-1, 0, 1))
    assert level <= LEVEL, level
    icon = want["icon"]
    warning = look.color("warning")
    probe = (int(icon[1] + icon[3] / 2 + 3), int(icon[0] - x + 2 + icon[2] / 2))
    assert ink(ours, (probe[1] - 3, probe[0] - 3, probe[1] + 4, probe[0] + 4)).any()
    lit = ours[probe[0] - 6:probe[0] + 3, probe[1] - 6:probe[1] + 7].reshape(-1, 3)
    assert min(max(abs(c - w) for c, w in zip(pixel, (warning.red(), warning.green(),
                                                      warning.blue()), strict=True))
               for pixel in lit) < 40  # some of the icon is the warning's colour
    check_ink(ours, ref, texts, (0, 0), f"status {name}", 4 if name == "drafting" else 0)


@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_plots_lines_and_the_tab_underline_are_whole_device_pixels_at_125_and_150_percent(
        scale):
    """The grid is one device pixel thick across and down, with nothing faint beside it, and the
    underline of the tab shown is whole device pixels of the accent (tests/gui_qt/scaled_panel.py,
    in a process of its own, as a scale can't be changed once the application is up)."""
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_panel"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale}, capture_output=True,
                          text=True, check=True, timeout=120)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["scale"] == float(scale)
    assert seen["across"] and set(seen["across"]) == {1}, seen["across"]  # each vertical, 1 px
    assert seen["down"] and set(seen["down"]) == {1}, seen["down"]  # each horizontal, 1 px
    assert seen["stray"] == 0
    rows = seen["accent_rows"]
    assert rows == list(range(rows[0], rows[0] + len(rows))) and len(rows) >= 2  # whole, in a row
    assert seen["faint"] == 0
