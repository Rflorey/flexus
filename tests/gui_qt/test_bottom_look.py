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

from .panel_mockup import PANEL, PLOT_STYLE
from .pictures import ink, near
from .test_results_look import (LEVEL, LOOKS, TEXT_SLACK, check_centroids, check_ink, crop,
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
#: How far the plot's lines may be from Edge's: the mean, over the pixels of the grid, the axes,
#: the curves and the playhead in Edge's picture (not the card or the fills), of how far the
#: two pictures differ once each is smoothed over 3 by 3 px, which takes away the half pixel
#: that Chrome's svg and ours put an edge apart. Measured 0.9 to 2.4; with the grid erased it is
#: 4.4 or more, and with the curve black, 14.
LINE_LEVEL = 3.0
#: How far the playhead's dashes may be from Edge's: the accent in its column, as a share of
#: the whole, and the distance between one dash and the next, in px.
DASH_SHARE, DASH_PERIOD = 0.06, 0.03
#: How far the mean of a circle's box (the curve's ends, the playhead's ring and dot) may be
#: from Edge's, in levels of a channel. Measured 2.5 to 6; with a circle left out, 30 or more.
DISC_LEVEL = 8.0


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
    for rect, chip in zip(rects, want["chips"], strict=True):
        x, y, w, h = chip["rect"]
        assert (rect.height(), y - hy) == (h, rect.top()) == (22, 1)
        assert close(rect.left(), x - hx, EDGE) and close(rect.width(), w, EDGE), (rect, chip)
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
    # Chrome sets light text on dark a little heavier or wider (and check_ink allows Drafting's
    # 12.5 px text, which Qt draws at 13, a px more).
    check_ink(ours, ref, texts, (0, 0), f"title line {name}", 1 if look.dark else 0)
    chip_texts = shift([t for chip in want["chips"] for t in chip["texts"]], -hx, -hy)
    # Along the line: 1 px, but light text on dark, and Drafting's sub-script, Qt's 13 px for
    # its 12.5, a little more. Elsewhere than Windows, whose fonts set text a little
    # differently, TEXT_SLACK along and 1 px up or down: Drafting's sub-script sits half a
    # pixel lower there.
    if sys.platform == "win32":
        along, across = (1.3 if look.dark else 1.6 if name == "drafting" else None), 0.4
    else:
        along, across = None, 1.0
    check_centroids(ours, ref, chip_texts, (0, 0), f"title chips {name}", along=along,
                    across=across)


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

def colour_of(look, token):
    colour = look.color(token)
    return np.array([colour.red(), colour.green(), colour.blue()], dtype=int)


def line_mask(ref, look, keep):
    """Where Edge's picture has a line of the plot: pixels of it within reach of the colour of
    the grid, the axes, either curve, the Vz curve or the playhead, away from the card's own
    (a pale grid is not far from it, so the reach is the half of its distance), outside the
    texts."""
    background = ref[3, 3]
    mask = np.zeros(keep.shape, bool)
    for token in ("border", "faint", "diagPos", "diagNeg", "text", "accent"):
        colour = colour_of(look, token)
        reach = min(90.0, 0.45 * np.abs(colour - background).max())
        mask |= np.abs(ref - colour).max(axis=2) <= reach
    return mask & keep


def line_level(ours, ref, mask):
    from scipy.ndimage import uniform_filter

    def smooth(image):
        return uniform_filter(image.astype(float), size=(3, 3, 1))

    return float(np.abs(smooth(ours) - smooth(ref)).max(axis=2)[mask].mean())


def dashes(image, column, look, rows=(14, 50)):
    """The playhead's dashes in ``image`` along ``column`` (and two px either side), over
    ``rows``, the top panel above the peak's ring: the accent's coverage, summed, and the
    distance between the first dash's middle and the last's, over their number less one, in px."""
    accent, background = colour_of(look, "accent"), image[3, 3]
    reach = np.linalg.norm(background - accent)
    near = image[:, column - 2:column + 3].astype(float)
    cover = np.clip(1 - np.linalg.norm(near - accent, axis=2) / reach, 0, 1).sum(axis=1)
    rows = np.arange(*rows)
    centres, run = [], []
    for row in list(rows) + [rows[-1] + 1]:
        if row <= rows[-1] and cover[row] > 0.6:
            run.append(row)
        elif run:
            centres.append(sum(r * cover[r] for r in run) / sum(cover[r] for r in run))
            run = []
    period = (centres[-1] - centres[0]) / (len(centres) - 1) if len(centres) > 1 else None
    return float(cover[rows].sum()), period, len(centres)


def check_playhead(ours, ref, column, look, label):
    """The dashes of the playhead are as many, as heavy and as far apart as Edge's."""
    mine, theirs = dashes(ours, column, look), dashes(ref, column, look)
    assert abs(mine[0] - theirs[0]) <= DASH_SHARE * theirs[0], (label, "accent", mine, theirs)
    assert mine[2] == theirs[2] and mine[2] >= 5, (label, "dashes", mine, theirs)
    if theirs[1] is not None:
        assert abs(mine[1] - theirs[1]) <= DASH_PERIOD, (label, "period", mine, theirs)


def check_discs(ours, ref, circles, label):
    """The box of each circle (the curve's two end dots, the playhead's ring, its dot) is as
    Edge's, on average."""
    for tag, circle in zip(("first", "last", "ring", "dot"), circles, strict=True):
        x, y, w, h = circle["rect"]
        box = (slice(int(y) - 1, int(y + h) + 2), slice(int(x) - 1, int(x + w) + 2))
        level = float(np.abs(ours[box] - ref[box]).max(axis=2).mean())
        assert level <= DISC_LEVEL, (label, tag, level)


def check_plot_picture(ours, ref, want, look, label):
    """Edge's picture of the plot against ours: everything but the glyphs within LEVEL, the
    lines (grid, axes, curves, playhead) within LINE_LEVEL, the playhead's dashes, and the
    circles. Each of these fails where its part is left out or wrong (see the next test)."""
    ours, ref = ours.astype(int), ref.astype(int)
    texts = [(t[0], t[1], t[2], t[3], t[4], *t[5:]) for t in want["texts"]]
    keep = text_mask(ours.shape[:2], texts, grow=(4, 3))
    level = level_of(ours, ref, keep)
    lines = line_level(ours, ref, line_mask(ref, look, keep))
    print(f"{label}: {level:.2f}, lines {lines:.2f}")
    assert level <= LEVEL, (label, "whole", level)
    assert lines <= LINE_LEVEL, (label, "lines", lines)
    ring = want["circles"][2]["rect"]
    check_playhead(ours, ref, int(ring[0] + ring[2] / 2), look, label)
    check_discs(ours, ref, want["circles"], label)


@pytest.mark.parametrize("name", LOOKS)
def test_the_plots_picture_is_the_mockups_but_for_the_glyphs(qtbot, dialogs, settings, name):
    """The grid, axes, ticks, both curves and their fills, the playhead and the end points
    within a few levels of Edge's picture of the mockup's svg, every text masked, and the
    lines, the dashes and the circles each held on their own; each text's ink, its numbers, axis
    title, panel labels and chips, where Chrome's is."""
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["svg"]
    vx, vy, vw, vh = want["rect"]
    ours, ref = plot_part(window, name, vx, vy, vw, vh)
    assert ours.shape == ref.shape
    check_plot_picture(ours, ref, want, look, f"plot {name}")
    texts = [(t[0], t[1], t[2], t[3], t[4], *t[5:]) for t in want["texts"]]
    # Chrome sets small text on the subpixels of the screen, which fringes its ink by a px.
    check_ink(ours, ref, texts, (0, 0), f"plot {name}", 1)


@pytest.mark.parametrize("name", LOOKS)
def test_the_plots_picture_check_fails_where_the_grid_the_playhead_or_the_curve_is_wrong(
        qtbot, dialogs, settings, name):
    """Each of three edits made to our picture in turn, and the check that holds the whole to
    Edge's finds it: the grid erased, the playhead erased, the curve painted black. (Before
    the line and dash checks, a mean over the whole figure let all three through.)"""
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["svg"]
    vx, vy, vw, vh = want["rect"]
    ours, ref = plot_part(window, name, vx, vy, vw, vh)
    check_plot_picture(ours, ref, want, look, "unedited")
    background = ours[3, 3]
    ring = want["circles"][2]["rect"]
    column = int(ring[0] + ring[2] / 2)

    def erase_grid(image):
        image[np.abs(image.astype(int) - colour_of(look, "border")).max(axis=2) < 4] = background

    def erase_playhead(image):
        near = np.abs(image.astype(int) - colour_of(look, "accent")).max(axis=2) < 80
        near[:, :column - 1] = near[:, column + 2:] = False
        image[near] = background

    def black_curve(image):
        for token in ("diagPos", "diagNeg"):
            image[np.abs(image.astype(int) - colour_of(look, token)).max(axis=2) < 30] = 0

    for edit in (erase_grid, erase_playhead, black_curve):
        edited = ours.copy()
        edit(edited)
        assert (edited != ours).any(), edit.__name__
        with pytest.raises(AssertionError):
            check_plot_picture(edited, ref, want, look, edit.__name__)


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
            assert near(tuple(image[at]), tuple(colour_of(token).astype(int)), 8), (token, at)
    # The ring round it is the sign's colour too, the card's inside (and the ring, the dots and
    # the playhead's dashes are held to Edge's by check_plot_picture).
    for image in (ours, ref):
        assert near(tuple(image[middle[0], middle[1] + 5]), tuple(colour_of("diagPos").astype(int)),
                    70)
    accent = look.color("accent")
    wanted = (accent.red(), accent.green(), accent.blue())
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
    check_ink(ours, ref, texts, (0, 0), f"status {name}", 2 if name == "drafting" else 0)


@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_plots_lines_and_the_cards_are_whole_device_pixels_at_125_and_150_percent(scale):
    """The grid is one device pixel thick across and down, with nothing faint beside it, the
    underline of the tab shown is whole device pixels of the accent, and in the real card (the
    window's bottom card, in a process of its own with the scale set, as a scale can't be
    changed once the application is up; tests/gui_qt/scaled_panel.py): the strip's rule is one
    device pixel, each chip's border one on each side, the playhead one column of the accent
    with no spill beside it, the badge's edges whole pixels, and no text wider than what holds
    it."""
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_panel"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale}, capture_output=True,
                          text=True, check=True, timeout=180)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["scale"] == float(scale)
    assert seen["across"] and set(seen["across"]) == {1}, seen["across"]  # each vertical, 1 px
    assert seen["down"] and set(seen["down"]) == {1}, seen["down"]  # each horizontal, 1 px
    assert seen["stray"] == 0
    rows = seen["accent_rows"]
    assert rows == list(range(rows[0], rows[0] + len(rows))) and len(rows) >= 2  # whole, in a row
    assert seen["faint"] == 0
    card = seen["card"]
    assert card["rule"] == [1], card["rule"]  # the rule under the strip
    assert card["chips"] and all(chip["down"] == [1, 1] and chip["across"] == [1, 1]
                                 for chip in card["chips"]), card["chips"]
    playhead = card["playhead"]
    assert len(playhead["columns"]) == 1 and playhead["rows"] >= 1, playhead  # one column
    assert playhead["spill"] == 0, playhead  # the pixels beside it are the card's, not tinted
    assert all(end[0] <= 6 and end[1] <= 6 for end in card["badge"]), card["badge"]
    assert card["wide"] == [], card["wide"]
    assert card["status"]["ink_right"] < card["status"]["width"], card["status"]  # not clipped


# ---- what the figure's lines are made of, as the page says -------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_figures_lines_have_the_colours_widths_caps_dashes_and_halo_of_the_mockups_svg(
        qtbot, dialogs, settings, name):
    """Each stroke of the svg in Diagrams.dc.html, by what it says (PLOT_STYLE): the grid in
    border, the axes and ticks in faint, the curve 2 px with round caps in the sign's colours,
    the shear 1.5 px in the text colour, the playhead 1 px in the accent dashed 2 on 3 off, and
    the corner labels and readout with a 3 px halo in the panel's colour: in the figure's
    artists, and as colours in the picture against Edge's."""
    from flexus.gui.qt.plot import MplBackend

    window, look = panel_window(qtbot, dialogs, settings, name)
    canvas = window.results_panel.plot.canvas
    figure, drawn = MplBackend()._figure(canvas.plot, look, canvas.width(), canvas.height(), 1.0,
                                         1.5, solid=False, meet=True)
    paint, s = drawn.painter, canvas.layout().s
    pt, hair = 0.72, 0.72  # a px in points, and a device pixel at ratio 1

    def rgba(token):
        return tuple(paint.c[token])

    def lines(token, **want):
        found = [line for line in figure.axes[0].lines
                 if tuple(np.round(line.get_color(), 4)) == tuple(np.round(rgba(token), 4))
                 and all(getattr(line, "get_" + key)() == pytest.approx(value, abs=1e-6)
                         for key, value in want.items())]
        assert found, (token, want)
        return found

    grid, axes = PLOT_STYLE["grid"], PLOT_STYLE["axes"]
    assert len(lines(grid["token"], linewidth=grid["width"] * hair)) >= 14  # rules and verticals
    assert len(lines(axes["token"], linewidth=axes["width"] * hair)) >= 8  # edges, floors, ticks
    curve, shear = PLOT_STYLE["curve"], PLOT_STYLE["shear"]
    for token in ("diagPos", "diagNeg"):
        for line in lines(token, linewidth=curve["width"] * s * pt, solid_capstyle=curve["cap"]):
            assert line.get_solid_joinstyle() == "round"
    for line in lines(shear["token"], linewidth=shear["width"] * s * pt,
                      solid_capstyle=shear["cap"]):
        assert line.get_solid_joinstyle() == "round"
    head = PLOT_STYLE["playhead"]
    [playhead] = lines(head["token"], linewidth=head["width"] * hair)
    on, off = playhead._unscaled_dash_pattern[1]
    assert (on * hair / pt, off * hair / pt) == pytest.approx(
        (head["dash"][0] * s, head["dash"][1] * s), abs=1e-6)
    halo = PLOT_STYLE["halo"]
    haloed = [t for t in figure.axes[0].texts if t.get_path_effects()]
    assert len(haloed) >= 4  # the two corner labels, the direction, the readout
    for text in haloed:
        [effect] = text.get_path_effects()
        assert effect._gc["linewidth"] == pytest.approx(halo["width"] * s * pt, abs=1e-6)
        assert tuple(np.round(effect._gc["foreground"], 4)) == tuple(
            np.round(rgba(halo["token"]), 4))
    ring = PLOT_STYLE["ring"]
    circles = {round(p.get_radius(), 4): p for p in figure.axes[0].patches
               if type(p).__name__ == "Circle"}
    assert round(ring["radius"] * s, 4) in circles and round(ring["dot"] * s, 4) in circles
    assert circles[round(ring["radius"] * s, 4)].get_linewidth() == pytest.approx(
        ring["width"] * s * pt)
    # The picture: each colour is where Edge has it, whole pixels of it in ours and in Edge's.
    want = PANEL[("Diagrams", name)]["svg"]
    vx, vy, vw, vh = want["rect"]
    ours, ref = plot_part(window, name, vx, vy, vw, vh)
    for token, least in ((grid["token"], 600), (axes["token"], 400), (shear["token"], 250)):
        colour = colour_of(look, token)
        for image in (ours, ref):
            whole = (np.abs(image.astype(int) - colour).max(axis=2) <= 6).sum()
            assert whole >= least, (token, whole)


@pytest.mark.parametrize("name", LOOKS)
def test_the_export_and_maximise_glyphs_are_muted_and_the_underline_is_the_accent_2_px(
        qtbot, dialogs, settings, name):
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["strip"]
    sx, sy, sw, sh = want["rect"]
    ours = part(window, sx, sy, sw, sh).astype(int)
    ref = reference("Diagrams", name, "panel-strip").astype(int)
    muted = colour_of(look, PLOT_STYLE["buttons"])
    for x, y, w, h in want["icons"]:
        box = (slice(int(y - sy), int(y - sy + h)), slice(int(x - sx), int(x - sx + w)))
        # Some pixel of Edge's glyph is the colour whole; the strokes of ours, Qt's antialiasing
        # of a 1.2 px line, come to within 40 levels of it at the best.
        mine, theirs = (np.abs(image[box] - muted).max(axis=2).min() for image in (ours, ref))
        assert mine <= 40 and theirs <= 4, (x, y, mine, theirs)
    underline = PLOT_STYLE["underline"]
    accent = colour_of(look, underline["token"])
    x, y, w, h = want["tabs"][0]["rect"]
    middle = int(x - sx + w / 2)
    for image in (ours, ref):
        deep = [row for row in range(int(h) - 6, int(h) + 1)
                if np.abs(image[row, middle] - accent).max() <= 4]
        assert len(deep) == underline["depth"], deep


# ---- the figure's parts, one by one ------------------------------------------------------------

def muted_extent(image, look, box):
    """The first and last column, and the first and last row, of the pixels in ``box`` (x0, y0, x1,
    y1) that are near the muted colour, the label's ink, which the grid's lighter lines and the
    frame's faint ones are not."""
    x0, y0, x1, y1 = box
    muted = colour_of(look, "muted")
    near_ink = np.abs(image[y0:y1, x0:x1].astype(int) - muted).max(axis=2) < 90
    columns, rows = np.nonzero(near_ink.any(axis=0))[0], np.nonzero(near_ink.any(axis=1))[0]
    return columns.min() + x0, columns.max() + x0, rows.min() + y0, rows.max() + y0


@pytest.mark.parametrize("name", LOOKS)
def test_the_sagging_label_ends_where_the_mockups_does_4_px_short_of_the_frame(
        qtbot, dialogs, settings, name):
    """"Sagging + (down)" at the top panel's right: its ink measured on the rows above the frame
    line (the frame's own is not the label's) in ours and Edge's, and its centre."""
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["svg"]
    vx, vy, vw, vh = want["rect"]
    ours, ref = plot_part(window, name, vx, vy, vw, vh)
    text = next(t for t in want["texts"] if t[0].startswith("Sagging"))
    x, y, w, h = text[1:5]
    lay = window.results_panel.plot.canvas.layout()
    frame = int(lay.panels[0][1])  # the row of the frame line: only those above it
    box = (int(x) - 6, int(y) + 2, int(x + w) + 8, frame)
    mine, theirs = muted_extent(ours, look, box), muted_extent(ref, look, box)
    for axis in range(4):
        assert abs(mine[axis] - theirs[axis]) <= TEXT_SLACK, (name, mine, theirs)
    assert mine[1] <= lay.right - 2, (name, "touches the frame", mine, lay.right)
    check_centroids(ours[:frame].astype(int), ref[:frame].astype(int), [text], (0, 0),
                    f"sagging label {name}")


def chip_width(image, look, x, y, w, h):
    """How wide the accent's chip is in ``image``, from where its left and right edges are:
    each by the accent's coverage in the 7 px about it, along the middle row, clear of its
    words and of its corners."""
    accent, background = colour_of(look, "accent"), image[3, 3].astype(int)
    reach = np.linalg.norm(background - accent)
    row = int(y + h / 2)

    def covered(left, right):
        pixels = image[row, left:right].astype(float)
        return float(np.clip(1 - np.linalg.norm(pixels - accent, axis=1) / reach, 0, 1).sum())

    left, right = int(x) + 3, int(x + w) - 3
    return (right + covered(right, right + 7)) - (left - covered(left - 7, left))


@pytest.mark.parametrize("name", LOOKS)
def test_the_x_chip_is_37_px_wide_as_the_mockups_unless_its_words_need_more(
        qtbot, dialogs, settings, name):
    from flexus.gui.qt.plot import CHIP_WIDTH, MplBackend

    assert CHIP_WIDTH == PLOT_STYLE["chip"]["width"] == 37
    window, look = panel_window(qtbot, dialogs, settings, name)
    canvas = window.results_panel.plot.canvas
    plot = canvas.plot
    lay = canvas.layout()

    def drawn(plot, at):
        figure, painted = MplBackend()._figure(plot, look, canvas.width(), canvas.height(), 1.0,
                                               at, solid=False, meet=True)
        painted.draw()
        chip = next(p for p in figure.axes[0].patches if type(p).__name__ == "FancyBboxPatch")
        return chip.get_window_extent().width, painted.painter

    for at in (0.0, 1.5, 2.81, 3.0):  # "0.00" to "3.00": inside it
        assert drawn(plot, at)[0] == pytest.approx(37 * lay.s, abs=0.01), at
    # Words that need more than the 37 px take what they do, with 3 px each side.
    plot_long = plots.MemberPlot("B7", 300.0, plot.x * 100, plot.top, plot.strip)
    width, painter = drawn(plot_long, 215.55)
    assert width > 37 * lay.s + 1
    assert width == pytest.approx(painter.width_of("215.55", "mono", 10.5, 600) + 6 * lay.s,
                                  abs=0.01)
    # And its picture: its width from where its edges are, as Edge's.
    x, y, w, h = want_chip(name)
    mine, theirs = (chip_width(image, look, x, y, w, h) for image in plot_part(
        window, name, *PANEL[("Diagrams", name)]["svg"]["rect"]))
    assert abs(mine - theirs) <= 0.6, (name, mine, theirs)
    assert abs(mine - w) <= 1.0, (name, mine, w)


def want_chip(name):
    return PANEL[("Diagrams", name)]["svg"]["chip"]["rect"]


@pytest.mark.parametrize("name", ["graphite", "daylight"])
def test_the_diagram_changes_colour_on_the_zero_line_as_the_mockups_does(
        qtbot, dialogs, settings, name):
    """Down a column where the curve crosses zero (two of them, as B7's My does): the pixel row
    the zero line is in has both colours in it, as Chrome's clip does, in ours and Edge's, and
    ours is as Edge's there."""
    window, look = panel_window(qtbot, dialogs, settings, name)
    want = PANEL[("Diagrams", name)]["svg"]
    vx, vy, vw, vh = want["rect"]
    ours, ref = plot_part(window, name, vx, vy, vw, vh)
    lay = window.results_panel.plot.canvas.layout()
    zero = int((lay.panels[0][0] + lay.panels[0][1]) / 2)
    pos, neg = colour_of(look, "diagPos"), colour_of(look, "diagNeg")
    background = ours[3, 3].astype(int)
    stations = np.linspace(0.0, 3.0, 41)
    for first, second in ((6, 7), (33, 34)):  # where My changes sign
        x = stations[first] + (stations[second] - stations[first]) * (
            MY[first] / (MY[first] - MY[second]))
        column = int(round(lay.px(x)))
        for image in (ours.astype(int), ref.astype(int)):
            row = image[zero, column]  # the zero line's own row: neither colour whole, both there
            assert np.abs(row - neg).max() > 24 and np.abs(row - pos).max() > 24, (name, row)
            above, below = image[zero - 1, column], image[zero + 1, column]
            assert np.abs(above - background).max() > 24 and np.abs(below - background).max() > 24
        assert np.abs(ours[zero, column].astype(int) - ref[zero, column].astype(int)).max() <= 24, (
            name, column, ours[zero, column], ref[zero, column])
