"""An envelope's results held to the Envelope mockup (docs/design/mockups/Envelope.dc.html), in
every look: the study card's third dropdown, the stepper's words and ticks, the labels of member
B7's two peaks, the plot's chips, curves, marks and numbers, and the table of two columns in
Properties with the setting that names the loads. Each part stands where Chrome puts it, in the
colours that it paints (envelope_mockup.py, measured in headless Edge, never the app's own
numbers). The parts are given the mockup's own words, so that they are compared like for like; what
the window says of a real envelope is held in test_envelope_view.py.

As in test_results_look.py, Qt's and matplotlib's glyphs differ from Chrome's, so a text is held
only by where its ink starts and ends, within TEXT_SLACK.
"""

import re
import sys
from dataclasses import replace
from functools import cache

import numpy as np
import pytest

from flexus.app import diagrams, plots
from flexus.app import views as rules
from flexus.app.inspector import HINT, Doc, Line, Section
from flexus.gui.qt.look import Look, load_fonts
from flexus.gui.qt.plot import MplBackend
from flexus.gui.qt.properties import CombinationLink

from test_envelope_results import loads_of, strength

from .envelope_mockup import CURVES, ORACLE
from .pictures import extent, ink, near, rgb
from .test_diagrams_look import CARD_SCALES
from .test_properties_look import panel_picture, rect_of
from .test_results_look import LOOKS, TEXT_SLACK, crop, picture, shown, snapped, where

NAMES = [f"ULS-{k}" for k in range(1, 11)]
MY = "Bending moment My"
#: How far an edge or a box may be from Chrome's, in px: a half px is rounded either way.
EDGE = 1.0


def css(colour):
    """"rgb(15, 118, 110)" as (15, 118, 110)."""
    return tuple(int(v) for v in re.findall(r"\d+", colour)[:3])


def corners(rect):
    """The whole px that Chrome paints ``rect``, (x, y, w, h), at."""
    x, y, w, h = rect
    left, top = snapped(x), snapped(y)
    return left, top, snapped(x + w) - left, snapped(y + h) - top


def check_ink(pixels, texts, name, at=(0, 0), extra=0):
    """The ink of each of ``texts`` (as ORACLE has them) in ``pixels``, a picture in the look
    ``name`` whose px ``at`` is the texts' origin, starts and ends within TEXT_SLACK of where
    Chrome's does, or ``extra`` more. It has 1 px more in the dark looks, whose light text Chrome
    sets a little bolder than Qt; 1 more at its top, as Qt makes some capitals a row taller; and in
    Drafting, whose texts of 11.5 and 12.5 px Qt sets at 12 and 13, 1 px, or 4.5 % of its width at
    its sides: as in every look off Windows, where Qt spaces the letters its own way."""
    drafting = name == "drafting"
    wider = drafting or sys.platform != "win32"
    for text, x, y, w, h, _, size, *_, want in texts:
        if text == "·":  # Qt takes it from another font than Chrome does
            continue
        left, top = int(x + at[0]), int(y + at[1])
        box = max(left - 2, 0), max(top - 1, 0), left + int(w) + 4, top + int(h) + 2
        if float(size[:-2]) < 10:  # a subscript: in its own box, as the mockup's was measured
            box = left + 1, top, left + int(w) + 1, top + int(h)
        found = extent(ink(pixels, box))
        assert found, (name, text)
        ours = np.ravel(found) + np.repeat([box[0] - at[0], box[1] - at[1]], 2)
        aside = max(1, 0.045 * w) * wider
        slack = (TEXT_SLACK + extra + Look(name).dark
                 + np.array([aside, aside, 1 + drafting, drafting]))
        assert (np.abs(ours - np.ravel(want)) <= slack).all(), (name, text, ours, want)


# ---- the study card's third dropdown -------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_cards_third_dropdown_is_the_mockups(qtbot, dialogs, settings, name):
    """The combination shown after the scale, on the same line: the card, its three dropdowns,
    their texts and chevrons where Chrome puts them, and the third drawn as the others."""
    window, look = shown(qtbot, dialogs, settings, name)
    window.run_all()
    tab, want = window.view, ORACLE[name]["card"]
    card = tab.card
    card.show_card([("Static — Strength envelope", "head")],
                   [(force, force, "forces") for force in rules.FORCES], MY,
                   (CARD_SCALES[0], CARD_SCALES), "Scale", combinations=NAMES)
    tab.place_overlays()
    qtbot.wait(20)
    assert card.geometry().getRect() == corners(want["rect"])
    pixels = crop(picture(window), window, *where(window, tab), card.x() + card.width() + 4,
                  card.y() + card.height() + 4)
    selects = card.quantity, card.scale, card.combination
    for select, wanted, (chevron, chevron_ink) in zip(selects, want["selects"],
                                                      want["chevrons"], strict=True):
        x, y, w, h = corners(wanted["rect"])
        assert (card.x() + select.x(), card.y() + select.y(), *select.size().toTuple()) == (
            x, y, w, h), select.shown
        slack = TEXT_SLACK + (name == "drafting")
        left, right = (30 if select is card.quantity else 9), (26 if select is card.scale else 28)
        for box, within, theirs in (
                ((x + left, y + 3, x + w - right, y + h - 3), slack, wanted["ink"]),
                ((snapped(chevron[0]) - 1, snapped(chevron[1]) - 1, snapped(chevron[0]) + 15,
                  snapped(chevron[1]) + 15), 1, chevron_ink)):
            found = extent(ink(pixels, box, threshold=48 if theirs is wanted["ink"] else 16))
            assert found, select.shown
            ours = [v + start for ends, start in zip(found, box, strict=False) for v in ends]
            away = np.subtract(ours, np.ravel(theirs))
            assert np.abs(away).max() <= within, (select.shown, ours, theirs)
            assert abs(away[2] + away[3]) <= 1, select.shown  # not a whole px up or down
    third = want["selects"][2]
    assert card.combination.accessibleName() == third["name"] == "Combination shown"
    assert third["radius"] == f"{look.px('r'):g}px"
    # Its border and its field are those of the one beside it.
    (x, y, _, h), (x3, y3, *_) = (corners(each["rect"]) for each in want["selects"][1:])
    for at in ((0, h // 2), (30, 0), (30, h - 1), (4, 4), (5, h - 5)):
        beside, ours = pixels[y + at[1], x + at[0]], pixels[y3 + at[1], x3 + at[0]]
        assert near(tuple(ours), tuple(beside), 2), at
    check_ink(pixels, want["texts"], name)


# ---- the stepper ---------------------------------------------------------------------------------

def check_controls(stepper, pixels, want):
    """``stepper``'s buttons in ``pixels``, its picture, are ``want``, the mockup's by name: those
    that are off fainter, and none on the soft accent that Play has over a mode's."""
    behind = pixels[2, 60]
    for button in (stepper.previous, stepper.play, stepper.next):
        wanted = want[button.accessibleName()]
        x, y, w, h = corners(wanted["rect"])
        corner = button.mapTo(stepper, button.rect().topLeft())
        assert (corner.x(), corner.y(), button.width(), button.height()) == (x, y, w, h)
        assert button.isEnabled() == (wanted["opacity"] == "1")
        assert wanted["bg"] == "rgba(0, 0, 0, 0)" and near(tuple(pixels[y + 4, x + w // 2]),
                                                           tuple(behind), 2)
        # The icon's colour, as strong as its opacity makes it, and nowhere stronger.
        part = pixels[y + 6:y + h - 6, x + 6:x + w - 6].reshape(-1, 3) - behind
        solid = float(wanted["opacity"]) * (np.array(css(wanted["color"])) - behind)
        assert np.abs(part - solid).max(axis=1).min() <= 6, button.accessibleName()
        assert np.abs(part).max() <= np.abs(solid).max() + 6, button.accessibleName()


def check_stepper(window, want, name):
    """``window``'s stepper, at its first step or its last, is ``want``, the mockup's strip: its
    buttons; its track, in the accent as far as the thumb, with a tick for each step; and its
    words."""
    stepper = window.stepper
    assert (0, 0, *stepper.size().toTuple()) == want["rect"]
    pixels = crop(picture(window), window, *where(window, stepper), stepper.width(),
                  stepper.height())
    check_controls(stepper, pixels, want["buttons"])
    assert len(want["ticks"]) == stepper.track.maximum() + 1
    for x, y, _, h in want["ticks"]:
        left, top = snapped(x) - 3, int(y) + 2  # clear of the thumb, which is over one of them
        found = extent(ink(pixels, (left, top, left + 7, top + h), threshold=16))
        assert found and found[0][0] == found[0][1] and abs(found[0][0] - 3) <= 1, x
        assert abs(found[1][1] + 1 + top - (y + h)) <= 1
        assert near(tuple(pixels[top, left + found[0][0]]), css(want["tick_color"]), 3)
    [bar] = want["done"] or [want["track"]]
    x, y, w, h = corners(bar["rect"])
    assert near(tuple(pixels[y + h // 2, x + w // 2]), css(bar["bg"]), 3)
    x, y, w, h = corners(want["thumb"]["rect"])
    last = stepper.track.value() == stepper.track.maximum()
    assert last or stepper.track.value() == 0
    # The half of the thumb that the track doesn't run to, and the ring's colour at its edge.
    left = x + w // 2 if last else x - 3
    found = extent(ink(pixels, (left, y - 3, left + w // 2 + 3, y + h + 3), threshold=60))
    edge = left + found[0][last]
    assert abs(edge - (x + w - 1 if last else x)) <= 1
    assert abs(found[1][0] - 3) <= 1 and abs(found[1][1] - 2 - h) <= 1
    assert near(tuple(pixels[y + h // 2, edge]), css(want["thumb"]["bc"]), 24)
    check_ink(pixels, want["texts"], name)


@pytest.mark.parametrize("name", LOOKS)
def test_the_stepper_stands_at_the_envelope_with_a_tick_for_each_combination(
        qtbot, dialogs, settings, name):
    """"Envelope · 10 combinations" after a track with eleven ticks, its thumb at the first."""
    window, look = shown(qtbot, dialogs, settings, name)
    window.stepper.show_envelope(NAMES, None)
    qtbot.wait(20)
    assert len(ORACLE[name]["strip"]["ticks"]) == 11 and not window.stepper.previous.isEnabled()
    check_stepper(window, ORACLE[name]["strip"], name)


# ---- the labels in the 3D view -------------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_labels_of_a_members_peaks_name_the_combination(qtbot, dialogs, settings, name):
    """"+5.99 · ULS-3" under its point and "−7.28 · ULS-1" beside its, the member's own tag
    saying which member it is: the chip, its two texts, the dot in the colour of the sign."""
    window, look = shown(qtbot, dialogs, settings, name)
    label = window.view.peaks[0]
    for want, side in zip(ORACLE[name]["peaks"][:2], ("down", "right"), strict=True):
        value, by = (text[0] for text in want["texts"])
        label.show_peak("B7", float(value.replace("−", "-")), "kN·m", by[2:], named=False)
        assert label.texts == ("", value, by)
        x, y, w, h = want["chip"]["rect"]
        width, height = label.chip_size()
        assert height == h == 22 and abs(width - w) <= EDGE
        assert want["chip"]["radius"] == f"{look.px('rSm'):g}px"
        # The chip is put where the mockup has it: with a stem 4 px longer than the Diagrams
        # mockup's, which is the one that the app draws all its labels with.
        label.set_backdrop(*window.view._backdrop(), 100)
        label.put((300.0, 200.0), side, (300.0 + x, 200.0 + y, width, height))
        label.show()
        qtbot.wait(20)
        pixels = rgb(label.grab().toImage()).astype(int)
        at = label._anchor.x(), label._anchor.y()
        assert near(tuple(pixels[int(at[1]), int(at[0])]), css(want["dot"]["bg"]), 3)
        assert want["dot"]["rect"] == (-5.0, -5.0, 10, 10)
        check_ink(pixels, want["texts"], name, at=at, extra=1)


# ---- the plot ------------------------------------------------------------------------------------

@cache
def mockup_plot():
    """The plot of the footbridge's member 7 under its strength envelope, which the mockup calls B7
    and draws with the same numbers, written to the two decimals that its labels have."""
    project, results, sid = strength()
    plot = plots.member_plot(project, results, 7, diagrams.force_named("My"),
                             loads_of(project, sid, results))

    def rounded(panel):
        high, low = (np.round(values, 2) for values in panel.curves)
        return replace(panel, values=high, extremes=replace(panel.extremes, high=high, low=low))

    return replace(plot, member="B7", top=rounded(plot.top), strip=rounded(plot.strip))


@pytest.fixture
def fonts(qapp):
    """The bundled fonts, by which the plot's texts are placed, without a window that loads them."""
    load_fonts()


def figure_of(look):
    """The matplotlib figure of the plot at the size that the mockup draws it for."""
    return MplBackend()._figure(mockup_plot(), look, 820, 150, 1.0, None, solid=False)[0]


def over(image, card):
    """The pixels of ``image``, a figure on nothing, over the colour ``card``."""
    rows = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width(), 4)
    share = rows[..., 3:] / 255
    return np.round(rows[..., :3] * share + np.array(card) * (1 - share)).astype(int)


@pytest.mark.parametrize("name", LOOKS)
def test_the_plots_title_line_has_a_chip_for_each_curve(qtbot, dialogs, settings, name):
    """Largest beside a line and Smallest beside a dashed one, at the right of the title."""
    window, look = shown(qtbot, dialogs, settings, name)
    window.results_panel.plot.show_plot(mockup_plot())
    qtbot.wait(20)
    header, want = window.results_panel.plot.header, ORACLE[name]["title"]
    assert (0, 0, *header.size().toTuple()) == want["rect"]
    for rect, chip in zip(header.chip_rects(), want["chips"], strict=True):
        assert np.abs(np.subtract(rect.getRect(), chip["rect"])).max() <= EDGE, (rect, chip)
        assert float(chip["radius"][:-2]) == look.px("rChip")
    pixels = crop(picture(window), window, *where(window, header), header.width(),
                  header.height())
    check_ink(pixels, want["texts"], name)
    for (rect, (stroke, width, dash)), chip in zip(want["glyphs"], header.chip_rects(),
                                                   strict=True):
        # How much of each px along the line is inked, by what the mockup's stroke says.
        start, x = chip.left() + 10, np.arange(int(chip.left()) + 9, int(chip.left()) + 28)
        ends = ([(0, 16)] if dash == "none" else
                [(at, min(at + 6, 16)) for at in range(0, 16, 9)])
        assert width == "2px" and dash in ("none", "6px, 3px")
        inked = sum(np.clip(np.minimum(x + 1, start + b) - np.maximum(x, start + a), 0, 1)
                    for a, b in ends)
        middle = snapped(rect[1] + rect[3] / 2)
        line, card = pixels[middle - 1, x], pixels[middle - 5, x[0]]
        share = np.abs(line - card).max(axis=1) / np.abs(np.array(css(stroke)) - card).max()
        assert np.abs(share - inked).max() <= 0.3, (name, dash, np.round(share, 2), inked)


@pytest.mark.parametrize("name", LOOKS)
def test_the_plots_curves_are_the_mockups(fonts, name):
    """The largest solid and the smallest dashed, 2 px in the colour of each side of the zero
    line, and the strip's 1.5 px in the text's colour, through the mockup's points."""
    look = Look(name)
    axes = figure_of(look).axes[0]
    for points, (stroke, width, dash) in zip(CURVES, ORACLE[name]["plot"]["strokes"], strict=True):
        px = 0.72 * float(width[:-2])  # in points
        found = [line for line in axes.lines
                 if len(line.get_xdata()) == len(points)
                 and line.get_linewidth() == pytest.approx(px)
                 and near(tuple(round(255 * v) for v in line.get_color()[:3]), css(stroke), 0)
                 and (line._unscaled_dash_pattern[1] is None) == (dash == "none")]
        assert found, (stroke, width, dash)
        for line in found:
            assert np.abs(np.array(line.get_xydata()) - points).max() < 0.1, (stroke, dash)
            if dash != "none":  # matplotlib counts them in line widths
                dashes = np.multiply(line._unscaled_dash_pattern[1], line.get_linewidth() / 0.72)
                assert [f"{v:g}px" for v in dashes] == dash.split(", ")


@pytest.mark.parametrize("name", LOOKS)
def test_the_plots_picture_is_the_mockups(fonts, name):
    """Its numbers and names, the two marks on their points with the value and the combination,
    and the colours that the bands are filled with."""
    look, want = Look(name), ORACLE[name]["plot"]
    pixels = over(MplBackend().render(mockup_plot(), look, 820, 150, 1.0, None),
                  want["samples"]["card"][1])
    check_ink(pixels, want["texts"], name, extra=1)
    for (x, y), colour in want["samples"].values():
        assert near(tuple(pixels[y, x]), colour, 5), (name, (x, y), pixels[y, x])
    rings = [patch for patch in figure_of(look).axes[0].patches
             if type(patch).__name__ == "Circle"]
    assert len(rings) == len(want["circles"]) == 4  # a ring and a dot at each mark
    for ring, (x, y, w, h) in zip(rings, want["circles"], strict=True):
        assert np.abs(np.subtract(ring.center, (x + w / 2, y + h / 2))).max() < 0.1
        assert ring.get_radius() == pytest.approx(w / 2)


# ---- Properties ----------------------------------------------------------------------------------

def mockup_doc():
    """What the mockup's Properties says of B7's results and of the study's settings."""
    def row(label, unit, high, high_by, low, low_by=None):
        links = (high_by, NAMES.index(high_by)), low_by and (low_by, NAMES.index(low_by))
        return Line("extremes", label, (high, low), unit, links=links)

    return Doc("member", "member", "Member B7", "Bottom chord", (
        Section("results", "Results", (
            Line("columns", "", ("Largest", "Smallest")),
            row("N", "kN", "+614.6", "ULS-3", "+23.4", "ULS-9"),
            row("Vz", "kN", "+17.6", "ULS-1", "−17.4", "ULS-3"),
            row("My", "kN·m", "+5.99", "ULS-3", "−7.28", "ULS-1"),
            row("Peak stress", "MPa", "199.6", "ULS-3", "–"),
            Line("hint", "", (HINT,))), "table", "Strength envelope"),
        Section("settings", "Study settings", (
            Line("setting", "Solver", ("Linear",)),
            Line("setting", "Loads", ("Envelope of Strength (ULS), 10 combinations",)),
            Line("setting", "Elements per member", ("8",))), "table", edit=True)))


@pytest.mark.parametrize("name", LOOKS)
def test_the_table_of_an_envelopes_results_is_the_mockups(qtbot, dialogs, settings, name):
    """LARGEST and SMALLEST over their columns; each component's name over its unit, and each
    value over its combination, in the accent; what a click does, under them. And in Study
    settings, the loads."""
    window, look = shown(qtbot, dialogs, settings, name)
    panel = window.properties_panel
    panel.show_doc(mockup_doc())
    qtbot.wait(20)
    pixels = panel_picture(window, panel).astype(int)
    assert panel.body.width() == ORACLE[name]["results"]["rect"][2]
    results, study = panel.section("results"), panel.section("settings")
    check_ink(pixels, ORACLE[name]["results"]["texts"], name,
              at=(0, rect_of(results.rule, panel)[1] + 1))
    # Qt may break the lines of the long value at another word, so these are held by their places.
    [row] = [row for row in study.rows if row.line.label == "Loads"]
    lines = [text for text in ORACLE[name]["settings"]["texts"]
             if text[0] == "Loads" or text[0].startswith("Envelope of")]
    for cell, (_, x, y, *_) in zip(row.cells, lines, strict=True):
        place = x, y + rect_of(study.rule, panel)[1] + 1
        assert np.abs(np.subtract(rect_of(cell, panel)[:2], place)).max() <= 1.5, cell.text()
    links = [cell for row in results.rows for cell in row.cells
             if isinstance(cell, CombinationLink)]
    wanted = [text for text in ORACLE[name]["results"]["texts"] if text[0].startswith("ULS")]
    assert [link.text() for link in links] == [text[0] for text in wanted] and len(links) == 7
    for link, (_, _, _, _, _, _, _, weight, _, colour, _) in zip(links, wanted, strict=True):
        x, y, w, h = rect_of(link, panel)
        strongest = np.abs(pixels[y:y + h, x:x + w] - css(colour)).max(axis=2).min()
        assert weight == 400 and strongest <= 60, (link.text(), strongest)
