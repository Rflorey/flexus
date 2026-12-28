"""X3's parts held to the solid members' boards (docs/design/mockups/Solid.dc.html and
SolidStress.dc.html), in every look: the viewport's tools with their Lines | Solid control,
its chosen segment and its tooltip, and the Normal stress legend with Tension and Compression
at the ends of its diverging bar, each where Chrome puts it (solid_mockup.py, measured by
solid_measure.py in headless Edge), the picture against Edge's but for the glyphs, and each
text's ink where the board's is. As in test_results_look.py, text is held to the reference
only by where its ink starts and ends.
"""

import math
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from flexus.app import viz
from flexus.gui import themes
from flexus.gui.qt.look import half_up
from flexus.gui.qt.overlays import (LINES, SOLID, diverging_marks, legend_name, mark_texts,
                                    scale_colors)

from .pictures import apart, extent, ink, near
from .solid_mockup import ORACLE
from .test_results_look import (LEVEL, TEXT_SLACK, check_ink, crop, level_of, picture, shown,
                                snapped, text_mask, where)

LOOKS = themes.NAMES
#: Where a box stands against Chrome's, which lays out in 64ths of a px: to the px.
SLACK = 1.0


def reference(screen, name, part):
    path = Path(__file__).parent / "solid_reference" / f"{screen.lower()}-{name}-{part}.png"
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def css(colour):
    """"rgb(1, 2, 3)" or "rgba(1, 2, 3, 0.5)" as its numbers."""
    return tuple(float(v) for v in colour[colour.index("(") + 1:-1].split(","))


def solid_window(qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name, page="View")
    window.view.set_solid(True)  # as the board has it
    window.view.place_overlays()
    qtbot.wait(20)
    return window, look


# ---- the Lines | Solid control -----------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_tools_and_their_lines_or_solid_stand_where_the_board_has_them(
        qtbot, dialogs, settings, name):
    """The bar 40 px high, now that the 30 px control is in it, centred 12 px up from the
    view's foot; its buttons, rules and control where Chrome lays them out, from its left; the
    control's two segments alike, each as wide as Chrome makes them."""
    window, look = solid_window(qtbot, dialogs, settings, name)
    want = ORACLE[("Solid", name)]["tools"]
    tools, tab = window.view.tools, window.view
    x, y, w, h = want["rect"]
    assert abs(tools.width() - w) <= SLACK and tools.height() == h == 40
    assert tools.x() == snapped((tab.width() - tools.width()) / 2)
    assert tools.y() == tab.height() - 12 - h
    names = {child.accessibleName(): child for child in tools.findChildren(QWidget)
             if child.accessibleName() and child is not tools}
    for label, (bx, by, bw, bh) in want["buttons"].items():
        button = names[label]
        assert abs(button.x() - (bx - x)) <= SLACK and button.y() == by - y, label
        assert (button.width(), button.height()) == (bw, bh), label
    rules = [tools.divider, tools.divider2]
    for rule, (rx, ry, _, rh) in zip(rules, want["rules"], strict=True):
        assert abs(rule.x() + 4 - (rx - x)) <= SLACK and (rule.y(), rule.height()) == (ry - y, rh)
    control = tools.members_as
    gx, gy, gw, gh = want["group"]["rect"]
    assert control is names["Draw members as"]
    assert abs(control.x() - (gx - x)) <= SLACK and control.y() == gy - y
    assert abs(control.width() - gw) <= SLACK and control.height() == gh == 30
    for index, radio in enumerate(want["radios"]):
        box = control.segment(index)
        rx, ry, rw, rh = radio["rect"]
        assert control.choices[index] == radio["text"]
        assert abs(box.x() - (rx - gx)) <= SLACK and box.y() == ry - gy
        assert abs(box.width() - rw) <= SLACK and box.height() == rh == 24
    assert [r["checked"] for r in want["radios"]] == [False, True]
    assert control.value == SOLID


@pytest.mark.parametrize("name", LOOKS)
def test_the_tools_picture_is_the_boards_but_for_the_icons_and_words(
        qtbot, dialogs, settings, name):
    """The bar, its rules and the control, Solid on the soft accent, within a few levels of
    Edge's picture, the icons and the words masked; each icon's ink and each word's where
    Edge's is."""
    window, look = solid_window(qtbot, dialogs, settings, name)
    want = ORACLE[("Solid", name)]["tools"]
    vx, vy = where(window, window.view)
    x, y, w, h = want["rect"]
    tools = window.view.tools
    ref = reference("Solid", name, "tools")
    ours = crop(picture(window), window, vx + tools.x() - 2, vy + tools.y() - 2,
                ref.shape[1], ref.shape[0])
    assert ours.shape == ref.shape
    left, top = x - 2, y - 2
    keep = np.ones(ours.shape[:2], bool)
    for bx, by, bw, bh in want["buttons"].values():
        keep[int(by - top):int(by - top + bh), int(bx - left):int(bx - left + bw)] = False
    words = [(t[0], t[1] - left, t[2] - top, t[3], t[4]) for t in want["texts"]]
    keep &= text_mask(ours.shape[:2], words)
    level = level_of(ours, ref, keep)
    print(f"tools {name}: {level:.2f}")
    assert level <= LEVEL
    check_ink(ours, ref, words, (0, 0), f"tools {name}")
    for label, (bx, by, bw, bh) in want["buttons"].items():
        box = (int(bx - left), int(by - top), int(bx - left + bw), int(by - top + bh))
        in_ours, in_ref = extent(ink(ours, box)), extent(ink(ref, box))
        assert in_ours and in_ref, label
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= 2, (label, in_ours,
                                                                            in_ref)


@pytest.mark.parametrize("name", LOOKS)
def test_the_chosen_segment_is_on_the_soft_accent_and_the_other_on_the_field(
        qtbot, dialogs, settings, name):
    window, look = solid_window(qtbot, dialogs, settings, name)
    want = ORACLE[("Solid", name)]["tools"]
    control = window.view.tools.members_as
    image = control.grab().toImage()
    lines, solid = (control.segment(k) for k in (0, 1))

    def at(box, dx, dy):
        colour = image.pixelColor(int(box.left() + dx), int(box.top() + dy))
        return colour.red(), colour.green(), colour.blue()

    soft = css(want["radios"][1]["bg"])[:3]
    assert apart(at(solid, 3, 3), tuple(round(c) for c in soft)) <= 3
    assert apart(at(lines, 3, 3), at(lines, lines.width() - 3, lines.height() - 3)) <= 2
    assert apart(at(lines, 3, 3), at(solid, 3, 3)) > 3
    assert [r["weight"] for r in want["radios"]] == [500, 600]
    assert all(r["size"] == "12.5px" for r in want["radios"])
    window.view.set_solid(False)
    assert control.value == LINES
    image = control.grab().toImage()
    assert apart(at(control.segment(0), 3, 3), tuple(round(c) for c in soft)) <= 3


def tip_of(widget, qtbot):
    """The real tool tip label for ``widget``, shown under it."""
    QToolTip.showText(widget.mapToGlobal(QPoint(10, widget.height() + 2)), widget.toolTip(),
                      widget)
    qtbot.wait(30)
    labels = [w for w in QApplication.topLevelWidgets()
              if w.metaObject().className() == "QTipLabel" and w.isVisible()]
    assert len(labels) == 1
    return labels[0]


@pytest.mark.parametrize("name", LOOKS)
def test_the_controls_tip_is_the_boards_with_its_key_muted(qtbot, dialogs, settings, name):
    """"Draw members as solids (Ctrl+L)", its box the board's width, the key in the muted
    colour."""
    window, look = solid_window(qtbot, dialogs, settings, name)
    tip = ORACLE[("Solid", name)]["tip"]
    control = window.view.tools.members_as
    assert control.toolTip() == "Draw members as solids (Ctrl+L)"
    assert [t[0] for t in tip["texts"]] == ["Draw members as solids", "(Ctrl+L)"]
    label = tip_of(control, qtbot)
    try:
        assert "(Ctrl+L)</span>" in label.text() and "<nobr>" in label.text()
        css_px = float(tip["texts"][0][6].removesuffix("px"))
        wider = sum(t[3] for t in tip["texts"]) * (half_up(css_px) / css_px - 1)
        assert abs(label.width() - tip["rect"][2]) <= 1 + math.ceil(wider)
        muted = look.color("muted")
        assert css(tip["texts"][1][9])[:3] == (muted.red(), muted.green(), muted.blue())
    finally:
        QToolTip.hideText()


# ---- the Normal stress legend ------------------------------------------------------------

class Stress:
    """What the legend is given of the normal stress on the solids: its quantity, its range
    symmetric about 0, its values, its own colour scale and the words at its ends."""

    quantity, value_range = "Normal stress (MPa)", (-150.0, 150.0)
    values = point_values = np.linspace(-127.5, 134.7, 7)
    segment_values = None
    scale, ends = viz.DIVERGING, viz.STRESS_ENDS


def legend_window(qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name)
    window.view.legend.show_sequence(Stress())
    window.view.place_overlays()
    qtbot.wait(20)
    return window, look


def inner_width(name):
    _, _, width, _, border = ORACLE[("SolidStress", name)]["viewport"]
    return width - 2 * border


@pytest.mark.parametrize("name", LOOKS)
def test_the_normal_stress_legend_stands_where_the_board_has_it_and_says_what_it_does(
        qtbot, dialogs, settings, name):
    """112 px wide, 96 px down and 12 in from the right, 254 high; Normal stress, MPa, then
    Tension over the bar and Compression under it, marked +150, +75, 0, −75 and −150."""
    window, look = legend_window(qtbot, dialogs, settings, name)
    want = ORACLE[("SolidStress", name)]["legend"]
    legend = window.view.legend
    x, y, w, h = want["rect"]
    from_right = inner_width(name) - x
    assert (legend.x(), legend.y(), legend.width(), legend.height()) == (
        window.view.width() - from_right, 96, w, h) and (from_right, w, h) == (124, 112, 254)
    words = [t[0] for t in want["texts"]]
    assert words == ["Normal stress", "MPa", "Tension", "+150", "+75", "0", "−75", "−150",
                     "Compression"]
    assert (legend.heading, legend.unit, legend.ends) == ("Normal stress", "MPa",
                                                          ("Tension", "Compression"))
    assert [text for _, text in legend.marks] == words[3:8]
    assert mark_texts(diverging_marks(150.0), signed=True) == words[3:8]
    assert legend.accessibleName() == (
        "Colour legend: normal stress, −150 to +150 MPa; tension positive, compression "
        "negative") == legend_name(Stress())


@pytest.mark.parametrize("name", LOOKS)
def test_the_normal_stress_legends_picture_is_the_boards_but_for_the_glyphs(
        qtbot, dialogs, settings, name):
    """Card, border, the diverging bar and its ticks within a few levels of Edge's picture,
    texts masked; each text's ink where Chrome's is; the bar red at its top, grey in the
    middle and blue at its foot, the board's nine stops."""
    window, look = legend_window(qtbot, dialogs, settings, name)
    want = ORACLE[("SolidStress", name)]["legend"]
    legend = window.view.legend
    vx, vy = where(window, window.view)
    x, y, w, h = want["rect"]
    ours = crop(picture(window), window, vx + legend.x(), vy + legend.y(), w, h)
    ref = reference("SolidStress", name, "legend")
    assert ours.shape == ref.shape
    texts = [(t[0], t[1] - x, t[2] - y, t[3], t[4]) for t in want["texts"]]
    keep = text_mask(ours.shape[:2], texts)
    level = level_of(ours, ref, keep)
    print(f"legend {name}: {level:.2f}")
    assert level <= LEVEL
    check_ink(ours, ref, texts, (0, 0), f"legend {name}")
    bx, by, bw, bh = want["bar"]
    column = int(bx - x + bw / 2)
    for row in range(int(by - y) + 3, int(by - y + bh) - 3, 7):
        assert near(tuple(ours[row, column]), tuple(ref[row, column]), 8), row
    board = [tuple(map(int, stop)) for stop in
             re.findall(r"rgb\((\d+), (\d+), (\d+)\)", want["bar_gradient"])]
    stops = scale_colors(viz.DIVERGING)
    assert len(board) == len(stops) == 9
    for ours_stop, wanted in zip(stops, board, strict=True):
        found = (ours_stop.red(), ours_stop.green(), ours_stop.blue())
        assert apart(found, wanted) <= 2, (found, wanted)
    for tick in want["ticks"]:
        left, top = int(tick[0] - x), int(tick[1] - y)
        box = (left, top - 3, left + 4, top + 4)
        in_ours, in_ref = extent(ink(ours, box, threshold=8)), extent(ink(ref, box, threshold=8))
        assert in_ours and in_ref and in_ours[1] == in_ref[1], (tick, in_ours, in_ref)
    assert TEXT_SLACK >= 1
