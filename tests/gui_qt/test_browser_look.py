"""The Browser held to the mockups (docs/design/mockups/Main.dc.html, Dynamics.dc.html and
Multibody.dc.html), in every look: row_layout to the numbers Chrome lays the mockups out
with; the window given each mockup's own rows (docs/design/tools/browser_rows.py), at the
mockups' size, with every row, icon, chevron, mark and dot where the mockup puts it, each
text on the mockup's line, and the colours the looks' CSS paints; the picture against the
mockup's but for the glyphs; a new look laid out at once; and at 125 % and 150 %.

The oracle is browser_mockup.py, measured in headless Edge, never the app's own numbers.
Qt's glyphs differ from Chrome's, so text is held to the reference only by where its ink
starts and ends; off Windows, fonts are hinted more lightly, so a text's ink rows may be a
px off there (TEXT_SLACK). Each test's docstring names the spec's ids.
"""

import importlib.util
import json
import math
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint

from flexus.app.browser import Row
from flexus.gui import themes
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.browser import RowRole, row_height, row_layout
from flexus.gui.qt.look import Look
from flexus.gui.qt.window import BROWSER_WIDTH, MainWindow

from .browser_mockup import (BASELINES, BOXES, BUTTON_ICON, FLOW, HEADINGS, NAV, ROWS,
                             TREE_TOP)
from .null_viewport import NullViewport
from .pictures import NEAR, apart, at, background_at, channels, near, on_screen, pixel, rgb

DESIGN = Path(__file__).resolve().parents[2] / "docs" / "design"
WIDTH, HEIGHT = 1440, 900  # the mockups' window
#: Off Windows, a place a text's ink decides may be a px off.
TEXT_SLACK = 0 if sys.platform == "win32" else 1
#: The mockups' screens, by the reference pictures' names.
REFERENCES = {"Main": "fea", "Dynamics": "dynamics", "Multibody": "multibody"}


def load_tool():
    spec = importlib.util.spec_from_file_location("browser_rows",
                                                  DESIGN / "tools" / "browser_rows.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


browser_rows = load_tool()


def listed(mockup):
    """The mockup's rows in the order its Browser lists them, open groups' rows and all,
    with their depths, headings left out."""
    flat = []

    def walk(rows, depth):
        for row in rows:
            flat.append((row, depth))
            if row.key in mockup.open:
                walk(row.children, depth + 1)

    walk(mockup.model, 0)
    walk(mockup.studies, 0)
    walk(mockup.results, 0)
    return flat


def draw(qtbot, dialogs, settings, name, screen="Main"):
    """The window in the look ``name`` at the mockups' size, its Browser given the mockup
    ``screen``'s own rows in the state it shows them; and pictures of the Browser's card, the
    app's and the mockup's, as arrays."""
    look = Look(name)
    appearance = Appearance(None)
    appearance.choose(name)  # which makes it the app's look
    window = MainWindow(dialogs=dialogs, settings=settings, viewports=NullViewport,
                        appearance=appearance)
    qtbot.addWidget(window)
    window.setMinimumSize(0, 0)
    window.resize(WIDTH, HEIGHT - round(look.px("titleH")))
    with qtbot.waitExposed(window):
        window.show()
    window.reset_layout()
    qtbot.waitUntil(lambda: window.browser.width() == BROWSER_WIDTH, timeout=1000)
    mockup = browser_rows.rows(screen)
    panel = window.browser_panel
    panel.show_model(mockup.model, fresh=False)
    panel.show_studies(mockup.studies)
    panel.show_results(mockup.results_title, mockup.results)
    panel.tree.set_open(mockup.open)
    panel.show_selection(mockup.selected)
    qtbot.wait(20)
    app = rgb(on_screen(window))
    x, y, w, h = at(window, window.browser)
    card = app[y:y + h, x:x + w]
    title = round(look.px("titleH"))
    (cx, cy, cw, ch), _ = NAV[name]
    reference = np.asarray(Image.open(DESIGN / "reference" / f"{REFERENCES[screen]}-{name}.webp")
                           .convert("RGB"))[cy + title:cy + title + ch, cx:cx + cw]
    return window, look, card, reference.astype(int)


@pytest.fixture(params=themes.NAMES)
def drawn(request, qtbot, dialogs, settings):
    return draw(qtbot, dialogs, settings, request.param)


def tree_box(look_name, row, box):
    """A box (x, y, size) in tree px of a measured ``row`` as (x0, y0, x1, y1) in card px."""
    content_x = NAV[look_name][1][0]
    x, y, size = box
    return (content_x + x, row["top"] + y, content_x + x + size, row["top"] + y + size)


def ink(card, box, behind, threshold=40):
    """Which pixels of ``box`` (x0, y0, x1, y1) in ``card`` are drawn on: those more than
    ``threshold`` levels from ``behind``."""
    x0, y0, x1, y1 = box
    part = card[y0:y1, x0:x1].astype(int)
    return np.abs(part - np.array(behind)).max(axis=2) > threshold


def extent(flags):
    """The first and last index where ``flags`` holds, or None."""
    found = np.flatnonzero(flags)
    return None if not len(found) else (int(found[0]), int(found[-1]))


def colour(card, x, y):
    return tuple(int(v) for v in card[y, x])


def rows_of(image, box, behind, share):
    """Which pixels of ``box`` in ``image`` are more than ``share`` of the way from ``behind``
    to its strongest ink."""
    x0, y0, x1, y1 = box
    apart_ = np.abs(image[y0:y1, x0:x1] - np.array(behind)).max(axis=2)
    return apart_ > share * apart_.max()


def behind_row(card, look_name, top):
    """The colour behind a row whose top is ``top`` in card px: 12 px in and 2 down, inside a
    fill's rounded corner, above its chevron and icon."""
    return colour(card, NAV[look_name][1][0] + 12, top + 2)


# ---- row_layout --------------------------------------------------------------------------------

def place(box):
    """A box's (x, y), or None."""
    return None if box is None else box[:2]


@pytest.mark.parametrize("screen", list(REFERENCES))
@pytest.mark.parametrize("name", themes.NAMES)
def test_row_layout_reproduces_the_mockups_numbers(screen, name):
    """F0, L3, L4, L5: for every row and heading of the three mockups in every look, the
    boxes of the chevron, icon, mark and dot, where the name starts and how much room it
    has, every text's exact baseline, and each row's height, are Chrome's, within 0.01 px."""
    look = Look(name)
    mockup = browser_rows.rows(screen)
    rows = listed(mockup)
    measured = ROWS[screen][name]
    assert len(rows) == len(measured) == 22
    w = BOXES[name]["w"]
    for (row, depth), found in zip(rows, measured, strict=True):
        h = found["h"]
        assert (depth, row_height(look, row)) == (found["depth"], h), row.label
        layout = row_layout(look, row, depth, w, h)
        assert place(layout.chevron) == found["chevron"], row.label
        assert place(layout.icon) == tuple(found["icon"][1:]), row.label
        assert place(layout.mark) == found["mark"], row.label
        assert place(layout.dot) == found["dot"], row.label
        assert all(box is None or box[2] == size for box, size in (
            (layout.chevron, 16), (layout.icon, 16), (layout.mark, 12), (layout.dot, 8)))
        # The room the name has before the right padding, a mark or the dot.
        assert abs(layout.room - found["room"]) < 0.01, (row.label, layout.room)
        texts = found["texts"]
        name_text = texts[0]
        assert layout.name[0] == name_text[1] and abs(layout.name[1] - name_text[2]) < 0.01
        for text, x, exact, _painted, _size, _weight, right in texts[1:]:
            if x == name_text[1]:  # a second line, under the name
                assert abs(layout.subtitle - exact) < 0.01, (row.label, text)
            else:  # a count, ending at the right padding
                assert abs(layout.count[0] - right) < 0.01, (row.label, text)
                assert abs(layout.count[1] - exact) < 0.01, (row.label, text)
    for heading in HEADINGS[screen][name][1:]:
        row = Row(("heading", heading["title"].lower()), heading["title"], kind="heading",
                  count=heading["right"][0] if heading["right"] else "")
        assert row_height(look, row) == heading["h"] == 24
        layout = row_layout(look, row, 0, w, 24)
        x, exact, _ = heading["text"]
        assert layout.name[0] == x and abs(layout.name[1] - exact) < 0.01
        if heading["right"]:
            _, right, exact, _ = heading["right"]
            assert abs(layout.count[0] - right) < 0.01 and abs(layout.count[1] - exact) < 0.01


@pytest.mark.parametrize("name", themes.NAMES)
def test_load_cases_and_combinations_are_laid_out_as_the_s1_boards_have_them(name):
    """The LoadCases and Combinations boards: a load case is a row under Loads, one line high
    though it is the current one, whose dot stands 3 px clear, its count before it; what the
    combinations are for has no icon, so its name is where that would be, and a combination's
    is under it; a sum ends where the counts do, on the baseline of the board's picture."""
    look, w = Look(name), BOXES[name]["w"]
    h = round(look.px("rowH"))
    down = (h - 16) / 2
    case = Row(("case", 3), "Wind", "wind", "group", "23 loads", selects=("load_case", 3))
    layout = row_layout(look, case, 1, w, h)
    assert (layout.chevron, layout.icon) == ((24, down, 16), (46, down, 16))
    assert (layout.name[0], layout.count[0], layout.dot) == (68, w - 6, None)
    current = replace(case, current=True)
    assert row_height(look, current) == h
    layout = row_layout(look, current, 1, w, h)
    assert (layout.count[0], layout.dot) == (w - 28, (w - 19, (h - 8) / 2, 8))
    purpose = Row(("combinations", "strength"), "Strength (ULS)", kind="group", count="10")
    layout = row_layout(look, purpose, 1, w, h)
    assert (layout.chevron, layout.icon, layout.name[0]) == ((24, down, 16), None, 46)
    combination = Row(("combination", 1), "ULS-1", count="1.35 G + 1.5 Q", mono=True)
    layout = row_layout(look, combination, 2, w, h)
    assert (layout.chevron, layout.icon, layout.name[0], layout.count[0]) == (None, None, 46,
                                                                              w - 6)
    assert round(layout.count[1]) == {"daylight": 18, "drafting": 16, "graphite": 17,
                                      "midnight": 18}[name]


def test_the_spec_tables_agree_with_the_measurements():
    """The literals of §3.4 and §3.5 are the measured numbers, painted: so a test holding the
    app to either holds it to Chrome."""
    for name in themes.NAMES:
        rows = ROWS["Main"][name]
        boxes, lines = BOXES[name], BASELINES[name]
        one = next(row for row in rows if row["h"] == rows[0]["h"] and row["chevron"])
        two = next(row for row in rows if row["dot"])
        assert (one["icon"][2], two["icon"][2]) == boxes["glyph_y"]
        assert next(row["mark"] for row in rows if row["mark"]) == boxes["mark"]
        assert two["dot"] == boxes["dot"]
        assert one["texts"][1][6] == boxes["count_right"]
        assert (one["texts"][0][3], one["texts"][1][3]) == (lines["name"], lines["count"])
        assert (two["texts"][0][3], two["texts"][1][3]) == (lines["first"], lines["second"])
        heading = HEADINGS["Main"][name][2]
        assert heading["text"][2] == lines["heading"]
        assert heading["right"][1] == boxes["results_right"]
        assert heading["right"][3] == lines["heading_right"]


# ---- the window, given the mockups' rows ----------------------------------------------------

def test_the_rows_are_where_the_mockup_puts_them(drawn):
    """F1, L1, L4: every row's and heading's box, in card px, the mockup's; the header's
    buttons' boxes; the list's top."""
    window, look, _, _ = drawn
    panel = window.browser_panel
    tree = panel.tree
    content_x, _, w = NAV[look.name][1]
    assert at(window.browser, tree)[:3] == (content_x, TREE_TOP[look.name], w)
    for button, key in ((panel.filter_button, "filter"), (panel.collapse_button, "collapse")):
        assert at(window.browser, button) == BOXES[look.name][key], key
    flow = FLOW["Main"][look.name][1:]  # the MODEL header is the panel's own
    index, places = tree.model().index(0, 0), []
    while index.isValid():
        rect = tree.visualRect(index)
        corner = tree.viewport().mapTo(window.browser, rect.topLeft())
        places.append((index.data(RowRole).label, corner.x(), corner.y(), rect.width(),
                       rect.height()))
        index = tree.indexBelow(index)
    assert len(places) == len(flow) == 24
    for (label, x, y, width, height), (part, top, high) in zip(places, flow, strict=True):
        assert (label.lower(), x, y, width, height) == (
            part.removeprefix("heading: ").lower(), content_x, top, w, high), part


def test_icons_chevrons_marks_and_the_dot_are_in_their_boxes(drawn):
    """F2, L6: in each row, the ink of the chevron, the icon, the study's mark and the dot
    lies inside its box, and starts and ends where the mockup's does, within a px."""
    window, look, card, reference = drawn
    for row in ROWS["Main"][look.name]:
        for part in ("chevron", "icon", "mark", "dot"):
            found = row[part]
            if found is None:
                continue
            size = {"chevron": 16, "icon": 16, "mark": 12, "dot": 8}[part]
            x, y = found[-2:]
            x0, y0, x1, y1 = tree_box(look.name, row, (x, y, size))
            reach = (x0 - 2, y0 - 2, x1 + 2, y1 + 2)
            behind_app = colour(card, x1 + 2, (y0 + y1) // 2)
            behind_ref = colour(reference, x1 + 2, (y0 + y1) // 2)
            drawn_app = ink(card, reach, behind_app)
            drawn_ref = ink(reference, reach, behind_ref)
            assert drawn_app.any(), (row["texts"][0][0], part)
            inside = np.zeros_like(drawn_app)
            inside[2:-2, 2:-2] = True
            assert not (drawn_app & ~inside).any(), (row["texts"][0][0], part)
            for axis in (0, 1):
                app_span, ref_span = extent(drawn_app.any(axis=axis)), extent(
                    drawn_ref.any(axis=axis))
                assert all(abs(a - b) <= 1 for a, b in zip(app_span, ref_span, strict=True)), (
                    row["texts"][0][0], part, axis, app_span, ref_span)


def text_box(look_name, row, text, size):
    """Where a measured text's line is, in card px: its first few glyphs, from its x (or for
    a count, back from its right edge) and the line's height round its baseline."""
    content_x = NAV[look_name][1][0]
    label, x, _exact, painted, _size, _weight, right = text
    high = 14 if size >= 12.5 else 13
    top = row["top"] + painted - high
    bottom = row["top"] + painted + 4
    if is_left(row, text):
        return (content_x + math.floor(x) - 2, top, content_x + math.floor(x) + 28, bottom)
    return (content_x + math.ceil(right) - 28, top, content_x + math.ceil(right) + 2, bottom)


def is_left(row, text):
    """Whether a measured text starts at the name's x: the name, or a second line under it,
    rather than a count, which ends at the right."""
    return text is row["texts"][0] or text[1] == row["texts"][0][1]


def text_style(look, row, text):
    """The font and colour the spec draws a measured text in (L5): a name at fs, 600 on a
    filled row; a count or second line at fsSm 400, muted."""
    if text is row["texts"][0]:
        return look.font("fs", 600 if row["fill"] else 400), look.color("text")
    return look.font("fsSm", 400), look.color("muted")


def qt_drawn(look, card, row, text, behind):
    """The card as it would be with ``text`` alone drawn by Qt where the mockup puts it, in
    the spec's font and colour, over ``behind``: a name from its x, a count to its right
    edge, on the mockup's painted baseline. As an array of the card's size."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter

    content_x = NAV[look.name][1][0]
    label, x, _exact, painted, _size, _weight, right = text
    font, ink_colour = text_style(look, row, text)
    image = QImage(card.shape[1], card.shape[0], QImage.Format.Format_RGB32)
    image.fill(QColor(*behind))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(font)
    painter.setPen(ink_colour)
    if not is_left(row, text):
        x = right - QFontMetricsF(font).horizontalAdvance(label)
    painter.drawText(QPointF(content_x + x, row["top"] + painted), label)
    painter.end()
    return rgb(image).astype(int)


def heading_drawn(look, card, heading, behind):
    """The card as it would be with only a heading's title drawn by Qt, in the look's label
    font and case (Look.painted_label), from the mockup's x on its painted baseline."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QImage, QPainter

    content_x = NAV[look.name][1][0]
    x, _, painted = heading["text"]
    font, text = look.painted_label(heading["title"])
    image = QImage(card.shape[1], card.shape[0], QImage.Format.Format_RGB32)
    image.fill(QColor(*behind))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(font)
    painter.setPen(look.color("muted"))
    painter.drawText(QPointF(content_x + x, heading["top"] + painted), text)
    painter.end()
    return rgb(image).astype(int)


def test_the_texts_sit_on_the_mockups_lines(drawn):
    """F3, L5, L13: each name's, count's and second line's ink starts and ends on the rows
    where Qt draws the same words, in the spec's font, on the mockup's painted baseline
    (exact on Windows, a px off elsewhere), from the name's x or to the count's right edge;
    and against the mockup's own picture, where Chrome's glyphs differ (Qt's hinting draws
    Inter's capitals up to 2 px taller, and Chrome sets a baseline between px, a fifth of a
    px of ink below it): the strong ink ends on the mockup's row within a px, and starts
    within 2; names start, and counts end, where the mockup's do, within a px."""
    window, look, card, reference = drawn
    slack = TEXT_SLACK
    content_x = NAV[look.name][1][0]

    for row in ROWS["Main"][look.name]:
        background = behind_row(card, look.name, row["top"])
        behind_ref = behind_row(reference, look.name, row["top"])
        for text in row["texts"]:
            size = float(text[4].removesuffix("px"))
            box = text_box(look.name, row, text, size)
            app_ink = ink(card, box, background, 60)
            here = ink(qt_drawn(look, card, row, text, background), box, background, 60)
            for axis in (1, 0):
                found, wanted = extent(app_ink.any(axis=axis)), extent(here.any(axis=axis))
                if axis == 0:  # only the fixed end: Qt's own elision may cut the far one
                    found, wanted = ((found[0], wanted[0]) if is_left(row, text)
                                     else (found[1], wanted[1]))
                    found, wanted = (found,), (wanted,)
                assert all(abs(a - b) <= slack for a, b in zip(found, wanted, strict=True)), (
                    text[0], axis, found, wanted)
            # Against the mockup's picture: its strong ink, 3/4 of the way to the text's.
            app_rows = extent(rows_of(card, box, background, 0.75).any(axis=1))
            ref_rows = extent(rows_of(reference, box, behind_ref, 0.75).any(axis=1))
            assert abs(app_rows[1] - ref_rows[1]) <= 1 + slack, (text[0], app_rows, ref_rows)
            assert abs(app_rows[0] - ref_rows[0]) <= 2 + slack, (text[0], app_rows, ref_rows)
            app_cols = extent(ink(card, box, background, 60).any(axis=0))
            ref_cols = extent(ink(reference, box, behind_ref, 60).any(axis=0))
            end = 0 if is_left(row, text) else 1
            assert abs(app_cols[end] - ref_cols[end]) <= 1 + slack, (text[0], app_cols,
                                                                     ref_cols)
    for heading in HEADINGS["Main"][look.name][1:]:
        top = heading["top"]
        background = behind_row(card, look.name, top)
        behind_ref = behind_row(reference, look.name, top)
        x, _, painted = heading["text"]
        # The title as Qt draws it in the look's label font and case, on the mockup's line:
        # its ink starts and ends where the app's does, across and down.
        whole = (content_x + x - 2, top + painted - 12, content_x + x + 80, top + painted + 3)
        here = heading_drawn(look, card, heading, background)
        for axis in (0, 1):
            found = extent(ink(card, whole, background, 60).any(axis=axis))
            wanted = extent(ink(here, whole, background, 60).any(axis=axis))
            assert all(abs(a - b) <= slack for a, b in zip(found, wanted, strict=True)), (
                heading["title"], axis, found, wanted)
        box = (content_x + x - 2, top + painted - 12, content_x + x + 40, top + painted + 3)
        app_rows = extent(rows_of(card, box, background, 0.75).any(axis=1))
        ref_rows = extent(rows_of(reference, box, behind_ref, 0.75).any(axis=1))
        assert abs(app_rows[1] - ref_rows[1]) <= 1 + slack, (heading["title"], app_rows,
                                                             ref_rows)
        if heading["right"]:
            _, right, _, painted = heading["right"]
            box = (content_x + right - 30, top + painted - 13, content_x + right + 2,
                   top + painted + 4)
            app_ink, ref_ink = ink(card, box, background, 60), ink(reference, box, behind_ref, 60)
            app_rows = extent(rows_of(card, box, background, 0.75).any(axis=1))
            ref_rows = extent(rows_of(reference, box, behind_ref, 0.75).any(axis=1))
            assert abs(app_rows[1] - ref_rows[1]) <= 1 + slack
            assert abs(extent(app_ink.any(axis=0))[1] - extent(ref_ink.any(axis=0))[1]) <= 1


#: Words are held pixel for pixel against the same words drawn here, which only Windows'
#: hinting allows: it lands glyphs on whole px. Linux's lighter hinting lands them between
#: px, and its screen antialiases them otherwise than an image does.
EXACT_TEXT = pytest.mark.skipif(sys.platform != "win32",
                                reason="glyphs are drawn pixel for pixel alike only on Windows")


@EXACT_TEXT
def test_each_text_is_in_its_font_its_colour_and_its_place(drawn):
    """F3, L5: every name, count and second line of the FEA mockup's rows, pixel for pixel
    as Qt draws the same words in the spec's font and colour, from the mockup's x or to its
    right edge, on its painted baseline: a text a px off, in another weight or colour, fails."""
    window, look, card, _ = drawn
    for row in ROWS["Main"][look.name]:
        background = behind_row(card, look.name, row["top"])
        for text in row["texts"]:
            size = float(text[4].removesuffix("px"))
            x0, y0, x1, y1 = text_box(look.name, row, text, size)
            here = qt_drawn(look, card, row, text, background)
            worst = np.abs(card[y0:y1, x0:x1].astype(int) - here[y0:y1, x0:x1]).max()
            assert worst <= 8, (text[0], worst)


def test_the_rows_are_painted_in_the_looks_colours(drawn):
    """F4, L2, L6, L7: the current study's fill the soft accent, exactly, its icon and its
    dot the accent; the checks muted, the chevrons faint, the names in the text colour, the
    counts and headings muted, as the strongest ink in each box; and under the rows, the
    card over the window's background, Midnight's glow too: the list paints nothing of its
    own there."""
    window, look, card, _ = drawn
    content_x = NAV[look.name][1][0]
    rows = ROWS["Main"][look.name]
    current = next(row for row in rows if row["dot"])
    fill = colour(card, content_x + 3, current["top"] + 3)
    assert near(fill, look.color("accentSoft"), 0)

    def strongest(box, behind):
        x0, y0, x1, y1 = box
        part = card[y0:y1, x0:x1].reshape(-1, 3).astype(int)
        return tuple(part[np.abs(part - np.array(behind)).max(axis=1).argmax()])

    def text_like(box, behind, want, slack):
        """Whether the words in ``box`` are in ``want``: on Windows their strongest ink, within
        ``slack``. Linux's offscreen screen draws words with subpixel antialiasing, whose
        coloured fringes leave no pixel of the words' own hue (muted grey's strongest pixel
        is (81, 141, 202) there), so off Windows: their darkest or lightest grey, against
        want's, which still tells the muted words from the text colour's."""
        if sys.platform == "win32":
            return near(strongest(box, behind), want, slack)
        x0, y0, x1, y1 = box
        grey = card[y0:y1, x0:x1].astype(int).mean(axis=2).ravel()
        back, wanted = sum(channels(behind)) / 3, sum(channels(want)) / 3
        found = grey[np.abs(grey - back).argmax()]
        return abs(found - wanted) <= max(slack, abs(back - wanted) // 4)

    icon = tree_box(look.name, current, (*current["icon"][1:], 16))
    assert near(strongest(icon, fill), look.color("accent"), NEAR + 2)
    x0, y0, x1, y1 = tree_box(look.name, current, (*current["dot"], 8))
    assert near(colour(card, (x0 + x1) // 2, (y0 + y1) // 2), look.color("accent"), 0)
    for row in rows:
        behind = behind_row(card, look.name, row["top"])
        for part, token in (("mark", "muted"), ("chevron", "faint")):
            if row[part] is not None:
                size = 12 if part == "mark" else 16
                found = strongest(tree_box(look.name, row, (*row[part][-2:], size)), behind)
                assert near(found, look.color(token), NEAR + 2), (row["texts"][0][0], part)
        for text in row["texts"]:
            size = float(text[4].removesuffix("px"))
            box = text_box(look.name, row, text, size)
            want = text_style(look, row, text)[1]
            # Not every font's stems fill a whole px (Drafting's 12.5 px text, drawn at 13):
            # the strongest ink comes within an eighth of the way from the background.
            reach = apart(want, behind)
            slack = max(NEAR + 2, reach // 8) if sys.platform == "win32" else reach // 3
            assert text_like(box, behind, want, slack), text[0]
    for heading in HEADINGS["Main"][look.name][1:]:
        behind = behind_row(card, look.name, heading["top"])
        x, _, painted = heading["text"]
        box = (content_x + x, heading["top"] + painted - 10, content_x + x + 40,
               heading["top"] + painted + 1)
        want = look.color("muted")
        slack = NEAR + 4 if sys.platform == "win32" else apart(want, behind) // 3
        assert text_like(box, behind, want, slack), heading["title"]
    # Under the rows and below them, the card over the window's background.
    bx, by, _, _ = at(window, window.browser)
    title = round(look.px("titleH"))
    for x, y in ((content_x + 150, rows[0]["top"] + 1), (content_x + 3, rows[0]["top"] + 1),
                 (content_x + 150, rows[-1]["top"] + rows[-1]["h"] + 3)):
        under = background_at(look, "rootBg", bx + x + 0.5, by + y + 0.5 + title, WIDTH, HEIGHT)
        assert near(colour(card, x, y), look.theme.color("cardBg").over(under)), (x, y)


def text_mask(name, screen="Main"):
    """Where the mockup's texts are, in card px, as a mask: each text's box, from its x to its
    right edge, its line round its baseline, a few px wider each way for Qt's wider text."""
    content_x = NAV[name][1][0]
    card = NAV[name][0]
    mask = np.zeros((card[3], card[2]), bool)
    for row in ROWS[screen][name]:
        for _, x, _, painted, _, _, right in row["texts"]:
            mask[row["top"] + painted - 15:row["top"] + painted + 6,
                 max(0, content_x + math.floor(x) - 4):content_x + math.ceil(right) + 12] = True
    for heading in HEADINGS[screen][name]:
        top = heading["top"]
        x, _, painted = heading["text"]
        mask[top + painted - 13:top + painted + 5, content_x + x - 3:content_x + x + 70] = True
        if heading["right"]:
            _, right, _, painted = heading["right"]
            mask[top + painted - 14:top + painted + 6,
                 content_x + math.floor(right) - 110:content_x + math.ceil(right) + 3] = True
        for _, (bx, by, bw, bh) in heading["buttons"]:
            if bw > 30:  # Add study: its name, after its plus
                mask[by:by + bh, math.floor(bx) + 20:math.ceil(bx + bw)] = True
    return mask


def test_the_browser_matches_the_mockups_picture_but_for_the_glyphs(drawn):
    """F5, L13: the card against the mockup's, every text masked in both: within 4 levels a
    channel on average, and least where they are laid on each other with no shift (more at a
    px either way)."""
    window, look, card, reference = drawn
    mask = ~text_mask(look.name)
    high, wide = mask.shape

    def mean_apart(dx, dy):
        app = card.astype(int)[2 + dy:high - 2 + dy, 2 + dx:wide - 2 + dx]
        ref = reference[2:high - 2, 2:wide - 2]
        kept = mask[2:high - 2, 2:wide - 2]
        return float(np.abs(app - ref)[kept].mean())

    level = mean_apart(0, 0)
    print(f"{look.name}: the card is {level:.2f} levels a channel from the mockup's")
    assert level <= 4, level
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        assert mean_apart(dx, dy) > level, (dx, dy)


def test_add_study_is_where_the_mockup_has_it(drawn):
    """+ Add study at the right of STUDIES: as wide as the mockup's within a px, ending and
    standing where it does, its plus and its name in the accent on the bare card."""
    window, look, card, reference = drawn
    ((name, (bx, by, bw, bh)),) = HEADINGS["Main"][look.name][1]["buttons"]
    button = window.browser_panel.tree.add_study
    (left, top, _, _), (x, y, w, h) = at(window, window.browser), at(window, button)
    assert (button.accessibleName(), y - top, h) == (name, by, bh)
    assert x - left + w == pytest.approx(bx + bw, abs=0.5) and w == pytest.approx(bw, abs=1.5)
    accent, behind = look.color("accent"), behind_row(card, look.name, by)
    x0, end = x - left, x - left + w
    for part in ((x0 + 6, by + 6, x0 + 18, by + 18), (x0 + 22, by + 4, end - 5, by + 20)):
        inked = ink(card, part, behind)
        strongest = card[part[1]:part[3], part[0]:part[2]][inked].astype(int)
        strongest = strongest[np.abs(strongest - np.array(behind)).max(axis=1).argmax()]
        slack = NEAR + 2 if sys.platform == "win32" else apart(accent, behind) // 3
        assert near(tuple(strongest), accent, slack), part
    bare = (x0, by, x0 + 5, by + bh), (end - 5, by, end, by + bh)
    assert not any(ink(card, part, behind).any() for part in bare)  # no box round it
    # Its name ends, and stands on the line, where the mockup's does.
    box, ref = (x0 + 22, by + 2, end, by + 22), behind_row(reference, look.name, by)
    for axis, which in ((0, 1), (1, 1)):
        found = extent(rows_of(card, box, behind, 0.6).any(axis=axis))[which]
        wanted = extent(rows_of(reference, box, ref, 0.6).any(axis=axis))[which]
        assert abs(found - wanted) <= 1 + TEXT_SLACK, (axis, found, wanted)


def test_drafting_rows_are_square_and_full_width(qtbot, dialogs, settings):
    """F6, L7: Drafting's fill, the current study's, from the card's x 0 to 271, square."""
    window, look, card, _ = draw(qtbot, dialogs, settings, "drafting")
    current = next(row for row in ROWS["Main"]["drafting"] if row["dot"])
    top, bottom = current["top"], current["top"] + current["h"] - 1
    fill = look.color("accentSoft")
    for x in (0, 1, 135, 270, 271):
        for y in (top, bottom):
            assert near(colour(card, x, y), fill, 0), (x, y)
    assert not near(colour(card, 0, top - 1), fill) and not near(colour(card, 0, bottom + 1),
                                                                 fill)


def test_a_selected_entity_looks_as_multibodys_boom_pin(qtbot, dialogs, settings):
    """F7, L7: Multibody's rows, Boom pin R2 selected: the soft accent behind it, its icon
    in the accent, its name heavier than the same row's name drawn unselected, its count
    still muted."""
    for name in themes.NAMES:
        window, look, card, _ = draw(qtbot, dialogs, settings, name, "Multibody")
        rows = ROWS["Multibody"][name]
        pin = next(row for row in rows if row["fill"] and not row["dot"])
        assert pin["texts"][0][0] == "Boom pin R2"
        content_x = NAV[name][1][0]
        fill = colour(card, content_x + 3, pin["top"] + 3)
        assert near(fill, look.color("accentSoft"), 0)
        icon = tree_box(name, pin, (*pin["icon"][1:], 16))
        part = card[icon[1]:icon[3], icon[0]:icon[2]].reshape(-1, 3).astype(int)
        strongest = tuple(part[np.abs(part - np.array(fill)).max(axis=1).argmax()])
        assert near(strongest, look.color("accent"), NEAR + 2)
        box = text_box(name, pin, pin["texts"][0], 13)
        heavy = ink(card, box, fill, 60).sum()
        count_box = text_box(name, pin, pin["texts"][1], 12)
        part = card[count_box[1]:count_box[3], count_box[0]:count_box[2]].reshape(-1, 3)
        strongest = tuple(part.astype(int)[np.abs(part.astype(int) - np.array(fill))
                                           .max(axis=1).argmax()])
        want = look.color("muted")
        slack = NEAR + 2 if sys.platform == "win32" else apart(want, fill) // 3
        assert near(strongest, want, slack)
        window.browser_panel.show_selection(None)
        qtbot.wait(20)
        plain = rgb(on_screen(window))
        x, y, w, h = at(window, window.browser)
        plain = plain[y:y + h, x:x + w]
        behind = colour(plain, content_x + 3, pin["top"] + 3)
        assert not near(behind, look.color("accentSoft"))
        assert heavy > ink(plain, box, behind, 60).sum() * 1.1, name
        window.close()


def test_a_new_look_lays_the_rows_out_again(window, qtbot):
    """F8, L2: Daylight, then Drafting, then Graphite, with the Browser shown: every row's
    height is the new look's at once, the current study rowH + 10."""
    window.new_example("Portal frame (2D)")
    tree = window.browser_panel.tree
    for name in ("daylight", "drafting", "graphite", "midnight"):
        window.look_actions[name].trigger()
        look = Look(name)
        index = tree.model().index(0, 0)
        while index.isValid():
            row = index.data(RowRole)
            wanted = 24 if row.kind == "heading" else look.px("rowH") + (
                10 if row.subtitle or row.current else 0)
            assert tree.visualRect(index).height() == wanted, (name, row.label)
            index = tree.indexBelow(index)


def test_the_header_buttons_and_the_filter_field_take_the_look(drawn, qtbot):
    """F9, L8, L10: the header's icons muted, 14 px, 5 px in; under the pointer the
    alternate panel colour and the icon in the text colour; Filter, checked, the soft
    accent; the field on the look's field colour in its border, the accent's once it has
    the keyboard."""
    window, look, card, _ = drawn
    panel = window.browser_panel
    for button in (panel.filter_button, panel.collapse_button):
        image = rgb(on_screen(window))
        x, y, w, h = at(window, button)
        bx, by, size = BUTTON_ICON
        behind = tuple(int(v) for v in image[y + 1, x + 1])
        icon = image[y + by:y + by + size, x + bx:x + bx + size].reshape(-1, 3).astype(int)
        strongest = tuple(icon[np.abs(icon - np.array(behind)).max(axis=1).argmax()])
        assert near(strongest, look.color("muted"), NEAR + 2)
        around = image[y:y + h, x:x + w].astype(int)
        edge = np.ones((h, w), bool)
        edge[by:by + size, bx:bx + size] = False
        assert (np.abs(around - np.array(behind)).max(axis=2)[edge] <= NEAR).all()
        qtbot.mouseMove(button, QPoint(w // 2, h // 2))
        qtbot.waitUntil(lambda x=x, y=y, h=h: near(pixel(on_screen(window), x + 1, y + h // 2),
                                                  look.color("panelAlt"), 0), timeout=2000)
        image = rgb(on_screen(window))
        icon = image[y + by:y + by + size, x + bx:x + bx + size].reshape(-1, 3).astype(int)
        lit = tuple(icon[np.abs(icon - np.array(look.color("panelAlt").getRgb()[:3]))
                         .max(axis=1).argmax()])
        assert near(lit, look.color("text"), NEAR + 2)
    qtbot.mouseMove(window.browser_panel.tree.viewport(), QPoint(100, 300))
    panel.open_filter()
    qtbot.wait(20)
    x, y, w, h = at(window, panel.filter_button)
    assert near(pixel(on_screen(window), x + 1, y + h // 2), look.color("accentSoft"), 0)
    fx, fy, fw, fh = at(window, panel.field)
    image = on_screen(window)
    assert near(pixel(image, fx + fw // 2, fy), look.color("accent"), NEAR + 2)  # focused
    assert near(pixel(image, fx + fw - 40, fy + fh // 2), look.color("field"), NEAR)
    panel.tree.setFocus()
    qtbot.wait(20)
    image = on_screen(window)
    assert near(pixel(image, fx + fw // 2, fy), look.color("border"), NEAR + 2)
    assert near(pixel(image, fx, fy + fh // 2), look.color("border"), NEAR + 2)


# ---- at 125 % and 150 % ------------------------------------------------------------------------

#: Run in a child, offscreen, at the scale QT_SCALE_FACTOR gives: the window in each look with
#: the FEA mockup's rows, a picture of the Browser's card, and where the current study's row
#: and its dot are, in the card's px.
SCALED = r"""
import importlib.util, json, sys
from pathlib import Path
from flexus.gui.qt import boot
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.window import MainWindow

tool = Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("browser_rows", tool)
browser_rows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(browser_rows)
app = boot.application()
facts = {}


class Quiet:
    def __getattr__(self, name):
        raise RuntimeError(name)


for name in ("daylight", "drafting", "graphite", "midnight"):
    appearance = Appearance(None)
    appearance.choose(name)
    window = MainWindow(dialogs=Quiet(), settings=None, appearance=appearance)
    window.setMinimumSize(0, 0)
    window.resize(1440, 868)
    window.show()
    window.reset_layout()
    mockup = browser_rows.rows("Main")
    panel = window.browser_panel
    panel.show_model(mockup.model, fresh=False)
    panel.show_studies(mockup.studies)
    panel.show_results(mockup.results_title, mockup.results)
    panel.tree.set_open(mockup.open)
    for _ in range(10):
        app.processEvents()
    tree = panel.tree
    index = tree.model().index_of(mockup.current)
    rect = tree.visualRect(index)
    corner = tree.viewport().mapTo(window.browser, rect.topLeft())
    image = window.browser.grab().toImage()
    path = sys.argv[1] + f"/{name}.png"
    image.save(path)
    rows = []
    index = tree.model().index(0, 0)
    while index.isValid():
        r = tree.visualRect(index)
        top = tree.viewport().mapTo(window.browser, r.topLeft())
        rows.append([top.x(), top.y(), r.width(), r.height()])
        index = tree.indexBelow(index)
    facts[name] = {"path": path, "ratio": image.devicePixelRatio(),
                   "bleed": getattr(tree, "bleed", 0),
                   "current": [corner.x(), corner.y(), rect.width(), rect.height()],
                   "rows": rows}
    window.close()
print(json.dumps(facts))
"""


@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_browser_at_125_and_150_percent(tmp_path, scale):
    """T-125, L12: at Windows' 125 % and 150 %, the current study's fill covers whole device
    rows, none above or below it partly the soft accent; the dot is round, as high as it
    is wide; no text crosses its row. In a child, offscreen: nothing shows."""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=scale,
               FLEXUS_VIEWPORT="none")
    out = subprocess.run([sys.executable, "-c", SCALED, str(tmp_path),
                          str(DESIGN / "tools" / "browser_rows.py")], capture_output=True,
                         encoding="utf-8", errors="replace", env=env, cwd=tmp_path, timeout=300)
    assert out.returncode == 0, out.stderr
    ratio = float(scale)
    from PySide6.QtGui import QImage

    for name, found in json.loads(out.stdout.splitlines()[-1]).items():
        look = Look(name)
        assert found["ratio"] == ratio
        image = QImage(found["path"])
        fill = look.color("accentSoft")
        x, y, w, h = found["current"]
        top, bottom = math.floor(y * ratio + 0.5), math.floor((y + h) * ratio + 0.5) - 1
        column = round((x + w / 2) * ratio)
        for row in range(top, bottom + 1):
            found_colour = pixel(image, column, row)
            # Text crosses the middle column of a row only within its lines, the fill shows
            # at the row's own top and foot, whole device rows.
            if row in (top, bottom):
                assert near(found_colour, fill, 1), (name, row, found_colour)
        for row in (top - 1, bottom + 1):
            assert apart(pixel(image, column, row), fill) > 2 * NEAR, (name, row)
        if scale == "1.25" and name in ("daylight", "midnight"):
            # Chrome's card has a border of 1 device px, not 1.25, so its content is wider:
            # its fill covers device px 4 to 336, as the mockups' pictures at 125 % show.
            middle = round((y + h / 2) * ratio) - 6
            covered = [i for i in range(image.width()) if near(pixel(image, i, middle), fill, 1)]
            assert (covered[0], covered[-1]) == (4, 336), (name, covered[0], covered[-1])
        # The dot: as many device px across as down, its middle the accent.
        dx = round((x + w - found["bleed"] - 16 + 4) * ratio)
        dy = round((y + (h - 8) / 2 + 4) * ratio)
        accent = look.color("accent")
        assert near(pixel(image, dx, dy), accent, 2), name
        across = [i for i in range(-8, 9) if apart(pixel(image, dx + i, dy), accent) <= 40]
        down = [i for i in range(-8, 9) if apart(pixel(image, dx, dy + i), accent) <= 40]
        assert abs(len(across) - len(down)) <= 1 and 8 * ratio - 2 <= len(across) <= 8 * ratio + 1
        # Each row's text keeps to it: the pixel row between two rows of names carries no
        # ink from either, at the names' column.
        for (_, r_y, _, _), (_, next_y, _, _) in zip(found["rows"], found["rows"][1:],
                                                         strict=False):
            edge = math.floor(next_y * ratio + 0.5)
            behind = pixel(image, round(4 * ratio), edge)
            for px in range(round(50 * ratio), round(120 * ratio)):
                assert apart(pixel(image, px, edge), behind) <= 60 or \
                    apart(pixel(image, px, edge), fill) <= 60, (name, r_y, px)
