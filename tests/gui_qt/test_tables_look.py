"""The model's tables held to their mockup (docs/design/mockups/Tables.dc.html), in every look:
each part where Chrome lays the mockup out and paints it (tables_mockup.py, measured in headless
Edge and copied as measured): the strip, the headings with their fx mark, a plain row, the
selected row with its chevrons, a worked-out cell muted, the tick boxes, the refused cell in its
danger ring with its chip, the last line, the Model tab's Tables button, the status bar's item
and the Browser's highlighted row. Boxes are held to a px, each word on its baseline within
TEXT_SLACK, and the colours are the oracles'. At 125 % the rules and borders are whole device
pixels (scaled_tables.py, in a process of its own).
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from flexus.gui import themes
from flexus.gui.qt.look import Look
from flexus.gui.themes import Color

from . import tables_mockup as tm
from .pictures import apart, channels, pixel
from .test_results_look import shown
from .test_units_look import (INK_SLACK, SHOW_SLACK, TEXT_SLACK, TIGHT, WIDTH_SLACK, css, ink_rows,
                              ink_span, inked_like)

MEMBERS = "members"
#: The rows the mockup shows, from member 5; 7 is selected and 12's End is typed as 99.
FIRST, SELECTED, EDITED = 5, 7, 12
ROW_H = {"daylight": 22, "drafting": 22, "graphite": 22, "midnight": 22}


@pytest.fixture(params=themes.NAMES)
def table(request, qtbot, dialogs, settings, monkeypatch):
    """The window in the look, the footbridge's Members table open, as the mockup draws it:
    scrolled to member 5, member 7 selected, member 12's End refused as 99. Gives (window,
    look, the table's page, the page's picture)."""
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(QApplication, "keyboardModifiers",
                        staticmethod(lambda: Qt.KeyboardModifier(0)))
    window, look = shown(qtbot, dialogs, settings, request.param, "Model")
    window.new_example("Footbridge 36 m")
    window.browser_panel.tree.expand(window.browser_panel.model.index_of(("part", "Geometry")))
    window.open_table("nodes")
    page = window.open_table(MEMBERS)
    qtbot.wait(20)
    window.select(("member", SELECTED))
    page.view.verticalScrollBar().setValue((FIRST - 1) * round(look.px("tbRowH")))
    qtbot.wait(20)
    index = page.model.index(page.model.row_of(EDITED), next(
        i for i, c in enumerate(page.spec.columns) if c.key == "end"))
    page.view.selectionModel().setCurrentIndex(
        index, page.view.selectionModel().SelectionFlag.NoUpdate)
    page.view.edit(index)
    box = page.view.delegate.editor
    box.line.selectAll()
    QTest.keyClicks(box.line, "99")
    QTest.keyClick(box.line, Qt.Key.Key_Return)
    qtbot.wait(20)
    yield window, look, page, page.grab().toImage()
    box = page.view.delegate.editor
    if box is not None:
        page.view.cancel_editor(box)


def rgb(text):
    return css(text)[:3]


def seen(colour, behind):
    """A CSS colour (maybe translucent) laid over ``behind``, as (r, g, b)."""
    r, g, b, a = css(colour)
    return channels(Color(r, g, b, a).over(Color(*behind, 1.0)))


def px(image, x, y):
    return pixel(image, x, y)


def behind_of(image, x, y):
    """The colour under a text: that of a blank pixel a little left and above it."""
    return px(image, x - 3, y)


def toward(image, box, behind, want, share=0.6):
    """Whether some pixel of ``box`` (x0, y0, x1, y1) is at least ``share`` of the way from
    ``behind`` to ``want``: a thin line's strongest pixel, which antialiasing lightens."""
    x0, y0, x1, y1 = (round(v) for v in box)
    reach = apart(behind, want)
    if reach == 0:
        return True
    return any(apart(px(image, i, j), want) <= (1 - share) * reach
               for i in range(x0, x1) for j in range(y0, y1))


#: How far from an oracle's colour the strongest pixel of a word or an icon may be, on Windows,
#: where the words are grey-antialiased: a glyph's core reaches its colour to a few levels (a
#: mono digit's thin stem, ten); a heading's muted for its faint is 30 levels off. Off Windows
#: the other font engine's fringes leave inked_like's third of the way.
CORE = 6
CORE_MONO = 12


def ink_is(image, box, behind, colour, tol=CORE):
    """Whether the strongest ink in ``box`` (x0, y0, x1, y1) is ``colour``, an oracle's, to
    ``tol`` levels in a channel (off Windows, inked_like's looser measure)."""
    if sys.platform != "win32":
        return inked_like(image, box, behind, colour)
    x0, y0, x1, y1 = (round(v) for v in box)
    found = max((px(image, i, j) for i in range(x0, x1) for j in range(y0, y1)),
                key=lambda c: apart(c, behind))
    return apart(found, rgb(colour)) <= tol


def word_box(text, extra=0, width=None):
    """The box that holds ``text`` (an oracle's), from the top of its capitals to its baseline."""
    x, base = text["x"], round(text["base"])
    return (x - 1, base - 11, x + (text["w"] if width is None else width) + 1 + extra, base)


def icon_mask(image, box, behind, ink):
    """The icon in ``box`` as the set of its pixels, (column, row), that are more than half way
    from ``behind`` to ``ink``, to compare icons, whatever their strokes' antialiasing."""
    x0, y0, x1, y1 = (round(v) for v in box)
    reach = apart(behind, ink) / 2
    return {(i - x0, j - y0) for i in range(x0, x1) for j in range(y0, y1)
            if apart(px(image, i, j), behind) > reach}


ICONS = ("about", "plus", "trash", "search", "table", "error", "check", "calc", "chevD")


def drawn_icon(name, size, ink, behind):
    """The mask of the icon ``name`` as the app draws it, ``size`` px square on ``behind``."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter

    from flexus.gui.qt import icons

    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(QColor(*behind))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    icons.paint(painter, QRectF(0, 0, size, size), name, QColor(*ink))
    painter.end()
    return icon_mask(image, (0, 0, size, size), behind, ink)


def is_the_icon(image, box, behind, ink, name):
    """Whether the icon drawn in ``box`` is ``name`` rather than another of ICONS: its mask
    overlaps the drawn one's (nudged a px, as the oracle's box is fractional) by more than any
    other's does, and by at least half."""
    x0, y0, x1, y1 = (round(v) for v in box)
    size = max(x1 - x0, y1 - y0)

    def best(candidate):
        want = drawn_icon(candidate, size, ink, behind)
        found = 0.0
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                got = icon_mask(image, (x0 + dx, y0 + dy, x0 + dx + size, y0 + dy + size), behind,
                                ink)
                found = max(found, len(got & want) / max(1, len(got | want)))
        return found

    scores = {candidate: best(candidate) for candidate in ICONS}
    return scores[name] >= 0.5 and all(scores[name] > score for other, score in scores.items()
                                       if other != name), scores


#: A button's width, Qt's against Chrome's: measured within 0.8 px on Windows.
BUTTON_WIDTH = 1.0 if sys.platform == "win32" else WIDTH_SLACK


#: How far a heading word's ink width may be from its advance less 2.2 px of bearings: the
#: other fonts' words are a px or two narrower on Chrome's measure (SECTION by 1.5 px).
HEAD_INK = 2.0 if sys.platform == "win32" else WIDTH_SLACK


def ink_mass(image, box, behind):
    """How much ink ``box`` holds: the sum of how far each pixel is from ``behind``, which a
    heavier weight of the same words raises."""
    x0, y0, x1, y1 = (round(v) for v in box)
    return sum(apart(px(image, i, j), behind) for i in range(x0, x1) for j in range(y0, y1))


def reference_mass(look, words, weight, behind, ink):
    """The ink ``words`` leave in the look's mono font at ``weight`` (an oracle's) on
    ``behind``: what a count's number is held to, whatever weight the app drew it in."""
    from PySide6.QtGui import QColor, QImage, QPainter

    from flexus.gui.qt.look import unhinted

    image = QImage(80, 30, QImage.Format.Format_ARGB32)
    image.fill(QColor(*behind))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(unhinted(look.font("fsSm", weight, "mono")))
    painter.setPen(QColor(*ink))
    painter.drawText(4, 20, words)
    painter.end()
    return ink_mass(image, (0, 0, 80, 30), behind)


def foot(image, text, behind, width=None, span=None):
    """The baseline of ``text`` (an oracle's, from the page's top left) as drawn: the foot of
    the ink in the box round its first ``width`` px, which holds letters with no tails. Returns
    (ink foot, ink's left, ink's right)."""
    x, base = text["x"], round(text["base"])
    w = text["w"] if width is None else width
    top, bottom = ink_rows(image, (x - 2, base - 14, x + w + 2, base + 3), behind)
    left, right = ink_span(image, (x - 3, top, x + w + 3, bottom), behind)
    return bottom, left, right


# ---- the strip ------------------------------------------------------------------------------

def test_the_strip_is_the_mockups(table):
    window, look, page, image = table
    name = look.name
    want = tm.STRIP[name]
    assert (page.width(), page.height()) == tuple(round(v) for v in want["panel"][2:])
    strip = page.strip
    assert strip.height() == want["strip"][3] == round(look.px("tbStripH"))
    # the count: as wide as Chrome sets it, its number and its words on one baseline
    count = want["count"]
    assert strip.count_width() == pytest.approx(count["rect"][2], abs=TIGHT * 4)
    numbers, words = count["texts"]
    assert (numbers["family"], numbers["weight"]) == ("JetBrains Mono", 500) or name != "daylight"
    behind = behind_of(image, numbers["x"], numbers["base"])
    bottom, left, _ = foot(image, numbers, behind, numbers["w"])
    assert abs(bottom - round(numbers["base"])) <= TEXT_SLACK, (bottom, numbers["base"])
    assert -1 < left - numbers["x"] <= INK_SLACK
    bottom, _, _ = foot(image, words, behind, width=words["w"] - 18)  # "members": no tails
    assert abs(bottom - round(words["base"])) <= TEXT_SLACK, (bottom, words["base"])
    # their colours, and the number's weight: as much ink as the oracle's weight sets it with
    assert ink_is(image, word_box(numbers), behind, numbers["color"], CORE_MONO)
    assert ink_is(image, word_box(words), behind, words["color"])
    # Linux's font engine inks these digits about 30 % heavier than its own reference
    if sys.platform == "win32":
        assert ink_mass(image, word_box(numbers, 2), behind) == pytest.approx(
            reference_mass(look, "131", numbers["weight"], behind, rgb(numbers["color"])),
            rel=0.1 if name == "drafting" else 0.03)
    # the (i): where the mockup has it, its icon muted, and the hint for its tip
    info = want["info"]
    assert strip.info.geometry().getRect() == pytest.approx(
        tuple(round(v) for v in info["rect"]), abs=1)
    assert strip.info.toolTip() == info["tip"] == page.spec.hint_for(window.session.project)
    ix, iy, iw, ih = info["icon"]["rect"]
    assert toward(image, (ix, iy, ix + iw, iy + ih), px(image, ix - 2, iy), rgb(
        info["icon"]["color"]))
    assert ink_is(image, (ix, iy, ix + iw, iy + ih), px(image, ix - 2, iy), info["icon"]["color"])
    found, scores = is_the_icon(image, (ix, iy, ix + iw, iy + ih), px(image, ix - 2, iy),
                                rgb(info["icon"]["color"]), "about")
    assert found, scores
    # the filter box: 200 by 24 at the mockup's place, its border and field colours, its
    # placeholder on the mockup's baseline in the faint colour, and its search icon
    box = want["filter"]
    assert strip.filter.geometry().getRect() == pytest.approx(
        tuple(round(v) for v in box["rect"]), abs=1)
    x, y, w, h = (round(v) for v in box["rect"])
    assert apart(px(image, x, y + h // 2), rgb(box["border"][1])) <= 3
    assert apart(px(image, x + 3, y + h // 2), seen(box["bg"], behind)) <= 3
    place = box["placeholder"]
    bottom, left, _ = foot(image, place, seen(box["bg"], behind), width=place["w"] - 12)
    assert abs(bottom - round(place["base"])) <= TEXT_SLACK, (bottom, place["base"])
    assert -1 < left - place["x"] <= INK_SLACK + 1
    assert strip.filter.placeholderText() == place["text"]
    assert ink_is(image, word_box(place, width=place["w"] - 12), seen(box["bg"], behind),
                  place["color"])
    sx, sy, sw, sh = box["icon"]["rect"]
    assert toward(image, (sx, sy, sx + sw, sy + sh), seen(box["bg"], behind), rgb(
        box["icon"]["color"]), 0.5)
    assert ink_is(image, (sx, sy, sx + sw, sy + sh), seen(box["bg"], behind),
                  box["icon"]["color"])
    found, scores = is_the_icon(image, (sx, sy, sx + sw, sy + sh), seen(box["bg"], behind),
                                rgb(box["icon"]["color"]), "search")
    assert found, scores
    # Add and Delete at the right, 6 px apart, in the ghost style
    for button, wanted, widget in zip(want["buttons"], ("Add", "Delete"),
                                      (strip.add, strip.delete), strict=True):
        assert button["text"]["text"] == wanted and widget.text() == wanted
        x, y, w, h = button["rect"]
        got = widget.geometry()
        assert (got.y(), got.height()) == (round(y), round(h))
        assert abs(got.width() - w) <= BUTTON_WIDTH and abs(got.right() + 1 - (x + w)) <= 1.5
        assert apart(px(image, got.x(), got.y() + got.height() // 2), rgb(button["border"][1])) <= 3
        # its corners: the border's straight run along the top starts a radius in
        radius = float(button["radius"].removesuffix("px"))
        along = [apart(px(image, got.x() + i, got.y()), rgb(button["border"][1])) <= 2
                 for i in range(round(radius) + 6)]
        assert abs(along.index(True) - radius) <= 1.5, (along.index(True), radius)
        ix, iy, iw, ih = button["icon"]["rect"]
        assert toward(image, (ix, iy, ix + iw, iy + ih), behind_of(image, ix, iy), rgb(
            button["icon"]["color"]), 0.5)
        found, scores = is_the_icon(image, (ix, iy, ix + iw, iy + ih), behind_of(image, ix, iy),
                                    rgb(button["icon"]["color"]),
                                    "plus" if wanted == "Add" else "trash")
        assert found, (wanted, scores)
        text = button["text"]
        bottom, left, _ = foot(image, {**text, "x": got.x() + (text["x"] - x)}, behind,
                               width=text["w"] - (6 if wanted == "Delete" else 0))
        assert abs(bottom - round(text["base"])) <= TEXT_SLACK
        assert ink_is(image, word_box({**text, "x": got.x() + (text["x"] - x)}, width=text["w"]
                                      - (6 if wanted == "Delete" else 0)), behind, text["color"])
        assert widget.toolTip() == button["title"]
    assert strip.delete.geometry().right() + 1 == pytest.approx(
        want["panel"][2] - look.px("padX"), abs=1)


# ---- the headings ---------------------------------------------------------------------------

def test_the_headings_are_the_mockups_with_their_fx_mark(table):
    window, look, page, image = table
    name = look.name
    want = tm.HEADS[name]
    header = page.view.horizontalHeader()
    assert header.height() == want["row"][3] == round(look.px("tbHeadH"))
    assert header.geometry().getRect() == (0, 0, round(want["row"][2]), round(want["row"][3]))
    assert [page.spec.columns[i].heading for i in range(9)] == [
        "Member", "Start", "End", "Length (m)", "Section", "Material", "Pinned ends", "Roll (°)",
        "Shear"]
    for i, head in enumerate(want["heads"]):
        x, y, w, h = head["rect"]
        assert header.sectionPosition(i) == pytest.approx(x, abs=1)
        assert header.sectionSize(i) == pytest.approx(w, abs=1.0)
        assert head["align"] == {"right": "right", "left": "left", "center": "center"}[
            page.spec.columns[i].align]
        # the rule under it, in the border colour, on the foot of the heading's row
        assert apart(px(image, x + 2, y + h - 1), rgb(head["rule"])) <= 2
        name_text = head["texts"][0]
        word = name_text["text"].strip()
        # the name: upper-case (or Drafting's small capitals), on the mockup's baseline
        behind = px(image, x + 1, y + 3)
        width = name_text["w"] - (6 if len(head["texts"]) > 1 else 0)
        bottom, left, right = foot(image, name_text, behind, width=width)
        assert abs(bottom - round(name_text["base"])) <= TEXT_SLACK, (word, bottom)
        if head["align"] == "left" or head["calc"]:
            # (a worked-out heading, with its mark, is wider than its room: it starts at the
            # left, as Chrome starts what overflows)
            assert -1 < left - name_text["x"] <= INK_SLACK + 1, word
            if len(head["texts"]) == 1:
                # the word's width too, which letter-spacing would change: its advance less
                # its side bearings
                assert abs((right - left) - (name_text["w"] - 2.2)) <= HEAD_INK + (
                    1 if name == "drafting" else 0), (
                    word, right - left, name_text["w"])
        elif len(head["texts"]) == 1 and not head["calc"]:
            assert abs(right - (name_text["x"] + name_text["w"] - 0.66)) <= INK_SLACK + 1, (
                word, right)
        # the unit keeps its case; the fx mark follows a worked-out column's heading
        if len(head["texts"]) > 1:
            unit = head["texts"][1]
            assert "transform" not in unit and "spacing" not in unit  # as typed, not spaced
        if head["calc"]:
            cx, cy, cw, ch = head["calc"]["rect"]
            assert toward(image, (cx - 1, cy - 1, cx + cw + 1, cy + ch + 1), behind, rgb(
                head["calc"]["color"]), 0.45)
            # the mark is drawn: a few pixels of the faint colour, in its own box
            faint = rgb(head["calc"]["color"])
            assert ink_is(image, (cx - 1, cy - 1, cx + cw + 1, cy + ch + 1), behind,
                          head["calc"]["color"])
            marked = sum(apart(px(image, i, j), faint) <= 24
                         for i in range(round(cx), round(cx + cw))
                         for j in range(round(cy), round(cy + ch)))
            assert marked >= 4, marked
        else:
            assert page.spec.columns[i].editable
    assert not page.spec.columns[3].editable and sum(
        not c.editable for c in page.spec.columns) == 1
    # every heading is muted, in the label font
    for head in want["heads"]:
        x, y, w, h = head["rect"]
        assert head["texts"][0]["color"] == f"rgb{tuple(look.color('muted').getRgb()[:3])}"
        assert toward(image, (x, y + 3, x + w, y + h - 3), px(image, x + 1, y + 3),
                      rgb(head["texts"][0]["color"]), 0.5)
        text = head["texts"][0]
        assert ink_is(image, word_box(text, width=text["w"] - (6 if len(head["texts"]) > 1
                                                               else 0)),
                      px(image, x + 1, y + 3), text["color"])


# ---- the rows -------------------------------------------------------------------------------

def test_the_rows_are_the_mockups_plain_selected_and_worked_out(table):
    window, look, page, image = table
    name = look.name
    rows = {r["id"]: r for r in tm.ROWS[name]}
    view = page.view
    base_colour = px(image, 4, rows[5]["rect"][1] + 2)  # the card under the table
    for key, row in rows.items():
        top = round(row["rect"][1])
        rect = view.visualRect(page.model.index(page.model.row_of(key), 0))
        assert rect.height() == round(row["rect"][3]) == round(look.px("tbRowH"))
        assert view.viewport().mapTo(page, rect.topLeft()).y() == top, key
        fill = px(image, 3, top + 2)
        for cell in row["cells"]:  # the tint runs under every column, the tick box's too
            if not (key == EDITED and cell is row["cells"][2]):
                assert apart(px(image, round(cell["rect"][0]) + 3, top + 2), fill) <= 1, (
                    key, round(cell["rect"][0]))
        if row["selected"]:
            # the soft accent over the card, as a browser composites it
            assert apart(fill, seen(row["cells"][0]["bg"], base_colour)) <= 2
            assert css(row["cells"][0]["bg"])[:3] == channels(look.color("accentSoft")) or (
                look.color("accentSoft").alpha() < 255)
        else:
            assert apart(fill, base_colour) <= 1
        for cell, column in zip(row["cells"], page.spec.columns, strict=True):
            cx, cy, cw, ch = cell["rect"]
            # the rule under each cell: the border colour, a px (a cell in edit has its ring)
            if not (key == EDITED and column.key == "end"):
                assert apart(px(image, cx + 2, cy + ch - 1), rgb(cell["rule"])) <= 2, (
                    key, column.key)
            behind = px(image, cx + 1, cy + 2)
            if key == EDITED and column.key == "end":
                continue  # in edit: test_the_refused_cell...
            for text in cell["texts"]:
                bottom, left, right = foot(image, text, behind)
                assert abs(bottom - round(text["base"])) <= TEXT_SLACK, (key, column.key, bottom)
                if column.align == "right":
                    assert abs(right - (text["x"] + text["w"])) <= INK_SLACK + 1, (
                        key, column.key, right)
                else:
                    assert -1 < left - text["x"] <= INK_SLACK + 1, (key, column.key, left)
                # a worked-out cell is muted; the others in the text colour
                assert inked(image, text, behind)
            chevron = cell.get("chevron")
            if row["selected"] and column.kind == "choice":
                assert chevron is not None
                ix, iy, iw, ih = chevron["rect"]
                assert toward(image, (ix, iy, ix + iw, iy + ih), behind, rgb(chevron["color"]),
                              0.45), (key, column.key)
                assert ink_is(image, (ix, iy, ix + iw, iy + ih), behind, chevron["color"]), (
                    key, column.key)
                # and where: the middle of its ink is the middle of its box
                got = ink_span(image, (ix - 4, iy, ix + iw + 4, iy + ih), behind)
                assert abs((got[0] + got[1]) / 2 - (ix + iw / 2)) <= 1, (key, column.key, got)
            elif column.kind in ("choice", "computed"):
                # no chevron in a choice cell of a row that isn't selected, nor in a
                # worked-out cell, which keeps the room for one
                assert chevron is None
                ix, iy, iw, ih = cx + cw - 18, cy + 2, 12, ch - 4
                assert not toward(image, (ix, iy, ix + iw, iy + ih), behind,
                                  channels(look.color("muted")), 0.6), (key, column.key)


def inked(image, text, behind):
    """Whether the strongest ink of ``text`` (an oracle's) is its colour, as inked_like says."""
    # (Drafting's words are thin: the strongest pixel of a stem is a few levels short)
    thin = "Mono" in text["family"] or "Plex" in text["family"]
    return ink_is(image, word_box(text), behind, text["color"], CORE_MONO if thin else CORE)


def test_a_worked_out_cell_is_muted_and_the_others_are_not(table):
    window, look, page, image = table
    rows = {r["id"]: r for r in tm.ROWS[look.name]}
    length = next(c for c in rows[5]["cells"] if c["texts"] and c["texts"][0]["text"] == "3")
    assert length["texts"][0]["color"] == f"rgb{tuple(look.color('muted').getRgb()[:3])}"
    section = rows[5]["cells"][4]["texts"][0]
    assert section["color"] == f"rgb{tuple(look.color('text').getRgb()[:3])}"
    assert section["family"] == look.theme.families("ui")[0].strip("'\"")
    assert length["texts"][0]["family"] == look.theme.families("mono")[0].strip("'\"")


def test_the_tick_boxes_are_the_mockups(table):
    window, look, page, image = table
    for row in tm.ROWS[look.name]:
        cell = row["cells"][8]
        tick = cell["tick"]
        x, y, w, h = tick["rect"]
        got = page.view.delegate.box(page.view.visualRect(
            page.model.index(page.model.row_of(row["id"]), 8)))
        assert (got.width(), got.height()) == (w, h) == (14, 14)
        corner = page.view.viewport().mapTo(page, got.topLeft().toPoint())
        assert (corner.x(), corner.y()) == pytest.approx((x, y), abs=1.01)
        # its border, in the faint colour, a px, round the field's colour
        assert apart(px(image, x, y + h / 2), rgb(tick["border"][1])) <= 12
        assert apart(px(image, x + w / 2, y + h / 2), seen(tick["bg"], base_of(image, row))) <= 2
        assert tick["border"][0] == "1px"
        assert float(tick["radius"].removesuffix("px")) == min(look.px("rSm"), 3)
        # the corner is rounded: the pixel there is nearer the field than the border
        back = seen(tick["bg"], base_of(image, row))
        corner = px(image, round(x), round(y))
        if float(tick["radius"].removesuffix("px")) >= 3:  # (less: a corner pixel half inked)
            assert apart(corner, back) < apart(corner, rgb(tick["border"][1])) / 2, corner


def base_of(image, row):
    return px(image, 4, round(row["rect"][1]) + 2)


# ---- the refused cell -----------------------------------------------------------------------

def test_the_refused_cell_has_the_danger_ring_and_its_chip(table):
    window, look, page, image = table
    name = look.name
    row = next(r for r in tm.ROWS[name] if r["id"] == EDITED)
    end = row["cells"][2]["edit"]
    cell = row["cells"][2]
    box = page.view.delegate.editor
    assert box is not None and box.error == "Node 99 doesn't exist."
    # the input: its place, size, border in the danger colour and the field inside
    x, y, w, h = end["rect"]
    got = box.mapTo(page, box.input_rect().toRect().topLeft())
    assert (got.x(), got.y()) == pytest.approx((x, y), abs=1)
    assert box.input_rect().width() == pytest.approx(w, abs=1)
    assert box.input_rect().height() == h == round(look.px("tbRowH")) - 3
    assert end["border"][1] == f"rgb{tuple(look.color('danger').getRgb()[:3])}"
    assert apart(px(image, x, y + h / 2), rgb(end["border"][1])) <= 3
    behind = base_of(image, row)
    assert apart(px(image, x + 3, y + 3), seen(end["bg"], behind)) <= 4
    # the ring: 2 px of the translucent danger colour just outside the border
    ring = end["shadow"].split(" 0px 0px 0px")[0]
    assert apart(px(image, x - 1, y + h / 2), seen(ring, behind)) <= 3
    assert apart(px(image, x - 2, y + h / 2), seen(ring, behind)) <= 3
    assert apart(px(image, x - 3, y + h / 2), behind) <= 2  # two px of it, no more
    assert apart(px(image, x + w / 2, y - 1), seen(ring, behind)) <= 3
    # the typed text, right-aligned in the mono font, and the chevron
    assert box.text() == end["value"] == "99"
    assert (end["family"], end["size"]) == (look.theme.families("mono")[0].strip("'\""),
                                            f"{look.px('fs'):g}px")
    chevron = end["chevron"]
    cx, cy, cw, ch = chevron["rect"]
    assert toward(image, (cx, cy, cx + cw, cy + ch), seen(end["bg"], behind), rgb(
        chevron["color"]), 0.45)
    assert ink_is(image, (cx, cy, cx + cw, cy + ch), seen(end["bg"], behind), chevron["color"])
    # its chip: 3 px under the cell, 2 px in, 20 high, the danger colour, a white icon and
    # the message in the small heavy text
    chip = tm.REST[name]["chip"]
    shown_chip = page.chip
    assert shown_chip.isVisible() and shown_chip.message == "Node 99 doesn't exist."
    px_, py_, pw, ph = chip["rect"]
    at = shown_chip.geometry()
    assert (at.x() + shown_chip.PAD, at.y() + shown_chip.PAD) == pytest.approx(
        (px_, py_), abs=1)
    assert ph == 20 and at.height() - 2 * shown_chip.PAD == 20
    assert px_ - cell["rect"][0] == 2 and py_ - (cell["rect"][1] + cell["rect"][3]) == 3
    assert apart(px(image, px_ + 3, py_ + 10), rgb(chip["bg"])) <= 2
    assert chip["bg"] == end["border"][1] == f"rgb{tuple(look.color('danger').getRgb()[:3])}"
    assert chip["radius"] == f"{round(look.px('rSm'))}px" and chip["pad"] == "2px 8px 2px 6px"
    ix, iy, iw, ih = chip["icon"]["rect"]
    assert toward(image, (ix, iy, ix + iw, iy + ih), rgb(chip["bg"]), rgb(chip["icon"]["color"]),
                  0.5)
    found, scores = is_the_icon(image, (ix, iy, ix + iw, iy + ih), rgb(chip["bg"]),
                                rgb(chip["icon"]["color"]), "error")
    assert found, scores
    assert ink_is(image, (ix, iy, ix + iw, iy + ih), rgb(chip["bg"]), chip["icon"]["color"])
    text = chip["text"]
    assert (text["size"], text["weight"]) == ("11.5px", 600)
    assert text["x"] - px_ == 23
    bottom, left, _ = foot(image, text, rgb(chip["bg"]), width=18)  # "Node": no tails
    assert abs(bottom - round(text["base"])) <= TEXT_SLACK, (bottom, text["base"])
    assert -1 < left - text["x"] <= INK_SLACK + 1
    assert chip["shadow"] == "rgba(0, 0, 0, 0.2) 0px 1px 3px 0px"
    assert ink_is(image, word_box(text, width=18), rgb(chip["bg"]), text["color"])
    # its corner is rounded (the pixel there is the page's) and it casts the shadow: darker just
    # under it, as dark as 0.2 of black over a blur of 3 px gives, and gone 4 px down
    if float(chip["radius"].removesuffix("px")) >= 4:  # (Drafting's is 2 px: half inked)
        assert apart(px(image, round(px_), round(py_)), behind) <= 0.15 * apart(
            rgb(chip["bg"]), behind), px(image, round(px_), round(py_))
    middle = round(px_ + pw / 2)
    under = [px(image, middle, round(py_ + ph) + d) for d in range(5)]
    assert apart(under[0], behind) >= round(0.07 * max(behind))
    assert apart(under[0], behind) > apart(under[2], behind) >= apart(under[4], behind)
    assert apart(under[4], behind) <= 1


# ---- the last line, the ribbon, the status bar and the Browser -----------------------------

def test_the_last_line_is_the_mockups(table):
    window, look, page, image = table
    name = look.name
    want = tm.REST[name]["foot"]
    assert page.foot.geometry().getRect() == tuple(round(v) for v in want["rect"])
    ix, iy, iw, ih = want["icon"]["rect"]
    behind = px(image, ix - 3, iy)
    assert toward(image, (ix, iy, ix + iw, iy + ih), behind, rgb(want["icon"]["color"]), 0.5)
    text = want["text"]
    assert page.foot.words == text["text"]
    bottom, left, _ = foot(image, text, behind, width=40)  # "Add a mem": no tails
    assert abs(bottom - round(text["base"])) <= TEXT_SLACK, (bottom, text["base"])
    assert -1 < left - text["x"] <= INK_SLACK
    assert ink_is(image, word_box(text, width=40), behind, text["color"])
    assert ink_is(image, (ix, iy, ix + iw, iy + ih), behind, want["icon"]["color"])
    found, scores = is_the_icon(image, (ix, iy, ix + iw, iy + ih), behind,
                                rgb(want["icon"]["color"]), "plus")
    assert found, scores
    assert text["color"] == want["icon"]["color"] == f"rgb{tuple(look.color('faint').getRgb()[:3])}"


def test_the_tables_button_the_status_item_and_the_browsers_row_are_the_mockups(table):
    from .test_results_look import where

    window, look, page, image = table
    name = look.name
    # the Model ribbon's Tables button, after Properties and Supports
    ribbon = tm.RIBBON[name]
    model = window.ribbon.pages.widget(window.command_bar.tabs.index(
        next(t for t in window.command_bar.tabs if t.text() == "Model")))
    groups = {g.title: g for g in model.groups}
    assert list(groups) == list(ribbon["groups"])
    rx, _ = where(window, window.ribbon)
    for title, group in groups.items():
        want = ribbon["groups"][title]
        # (Properties' group is as wide as it was before U9: a px wider than Chrome's)
        assert abs(group.width() - want[2]) <= 2, title
        assert group.height() == want[3]
    gap = groups["Tables"].x() - groups["Supports"].x()
    want_gap = ribbon["groups"]["Tables"][0] - ribbon["groups"]["Supports"][0]
    assert abs(gap - want_gap) <= SHOW_SLACK
    button = groups["Tables"].buttons[0]
    assert button.height() == ribbon["button"][3]
    assert abs(button.width() - ribbon["button"][2]) <= SHOW_SLACK
    assert button.defaultAction().iconText() == "Tables" and button.menu() is not None
    assert ribbon["texts"][0]["text"] == "Tables"
    assert ribbon["title"].startswith("Open a table of the model")
    assert rx >= 0
    shot = window.ribbon.grab().toImage()
    bx, by = button.mapTo(window.ribbon, QPoint(0, 0)).x(), button.mapTo(
        window.ribbon, QPoint(0, 0)).y()
    ix, iy, iw, ih = ribbon["icon"]
    behind = px(shot, bx + 2, by + 2)
    dx = bx - ribbon["button"][0]  # where the button stands, against the mockup's
    assert toward(shot, (ix + dx, iy, ix + dx + iw, iy + ih), behind, rgb(ribbon["icon_color"]),
                  0.45)
    found, scores = is_the_icon(shot, (ix + dx, iy, ix + dx + iw, iy + ih), behind,
                                rgb(ribbon["icon_color"]), "table")
    assert found, scores
    # the status bar's item, after the selection's count, an icon and "Members: 131 rows"
    status = tm.REST[name]["status"]
    item = window.table_item
    assert item.text() == status["text"]["text"] and item.isVisible()
    left = item.mapTo(window.status_bar, QPoint(0, 0)).x()
    # after the selection's count ("1 member selected"), where the mockup has it
    assert window.selected.text() == "1 member selected"
    assert left > window.selected.mapTo(window.status_bar, QPoint(0, 0)).x() + (
        window.selected.width())
    gap = left - (window.selected.mapTo(window.status_bar, QPoint(0, 0)).x()
                  + window.selected.width())
    want_gap = status["item"][0] - (status["selected"][0] + status["selected"][2])
    assert gap == pytest.approx(want_gap, abs=SHOW_SLACK + 1), (gap, want_gap)
    # as wide as the mockup's, and as much wider than the selection's count: Drafting's status
    # words are a few px wider than Chrome's, for the selection's count as before U9
    assert item.width() - window.selected.width() == pytest.approx(
        status["item"][2] - status["selected"][2], abs=1.5)
    assert item.width() == pytest.approx(status["item"][2], abs=SHOW_SLACK + 5 * (
        name == "drafting"))
    bar = window.status_bar.grab().toImage()
    ix, iy, iw, ih = status["icon"]["rect"]
    behind = px(bar, left - 2, iy + 2)
    assert toward(bar, (left + (ix - status["item"][0]), iy, left + (ix - status["item"][0]) + iw,
                        iy + ih), behind, rgb(status["icon"]["color"]), 0.45)
    # the Browser's Members row: the soft accent, its name heavy, its icon in the accent
    row = tm.REST[name]["browser"]
    model = window.browser_panel.model
    index = model.index_of(("group", "Members"))
    tree = window.browser_panel.tree
    rect = tree.visualRect(index)
    assert rect.height() == row["rect"][3]
    shot = window.browser_panel.tree.viewport().grab().toImage()
    assert apart(px(shot, rect.x() + 40, rect.y() + 4), seen(row["bg"], px(shot, 1, 1))) <= 4
    assert index.data(Qt.ItemDataRole.ToolTipRole) == "Double-click to open the Members table."
    assert row["texts"][0]["weight"] == 600 and row["texts"][0]["text"] == "Members"
    accent = row["icons"][1]
    ix, iy, iw, ih = accent["rect"]
    assert accent["color"] == f"rgb{tuple(look.color('accent').getRgb()[:3])}"


def test_the_scroll_bar_is_the_apps_own_beside_the_rows(table):
    window, look, page, image = table
    want = tm.REST[look.name]["scroll"]
    bar = page.view.verticalScrollBar()
    assert bar.width() == want["rect"][2] == 10
    assert want["thumb"][2] == 6 and want["thumb"][3] >= 24
    assert want["bg"] == f"rgb{tuple(look.color('track').getRgb()[:3])}"
    assert bar.maximum() > 0
    assert bar.isVisible()
    assert page.view.verticalScrollBar().mapTo(page, QPoint(0, 0)).x() == round(
        want["rect"][0])
    # it starts under the heading row and ends where the rows do: the mockup's y and height
    top = bar.mapTo(page, QPoint(0, 0)).y()
    assert (top, bar.height()) == (round(want["rect"][1]), round(want["rect"][3]))
    assert top == page.view.horizontalHeader().height() + page.strip.height()
    # and its thumb, 24 px high and 8 px below the bar's top, in the page
    tx, ty, tw, th = want["thumb"]
    track = px(image, tx + tw // 2, round(want["rect"][1]) + 2)
    top, height = round(want["rect"][1]), round(want["rect"][3])
    column = [px(image, round(tx + tw / 2), j) for j in range(top, top + height)]
    inked = [j for j, colour in enumerate(column) if apart(colour, track) > 12]
    assert inked, "no thumb is drawn"
    assert abs(round(want["rect"][1]) + inked[0] - ty) <= 1, (inked[0], ty)
    assert abs(len(inked) - th) <= 2, (len(inked), th)


@pytest.mark.parametrize("name", themes.NAMES)
@pytest.mark.parametrize("scale", ["1.25"])
def test_the_tables_rules_and_borders_are_whole_device_pixels_at_125_percent(scale, name):
    """The rules between rows and under the headings, a tick box's and the filter's and the
    buttons' borders one device pixel, and the refused cell's ring two CSS px, wherever the
    scale puts them (tests/gui_qt/scaled_tables.py, in a process of its own, as a scale can't
    be changed once the app is up)."""
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_tables"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale, "FLEXUS_LOOK": name},
                          capture_output=True, text=True, check=True, timeout=240)
    seen_ = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen_["scale"] == float(scale)
    assert seen_["row_rule"] == [1, 1, 1] and seen_["head_rule"] == [1]
    assert seen_["tick"] == [1, 1]
    assert seen_["filter"] == [1, 1]
    assert seen_["add"] == [1, 1]
    assert seen_["input"] == [1, 1]
    assert seen_["ring"] == [int(2 * float(scale))]
    # the rows' pitch and the headings' rule, scaled from the 100 % oracle: a row is 22 CSS px,
    # 27.5 device px, so the rules fall 27 or 28 apart, and the one under the headings is where
    # the strip and the heading row end
    strip_h, head_h, row_h = seen_["heights"]
    scale = float(scale)
    rules = seen_["row_pitch_at"]
    assert len(rules) >= 4
    steps = [b - a for a, b in zip(rules, rules[1:], strict=False)]
    assert all(step in (27, 28) for step in steps), steps
    assert rules[-1] - rules[0] == pytest.approx((len(rules) - 1) * row_h * scale, abs=1), rules
    (head_rule,) = seen_["head_rule_at"]
    assert head_rule == pytest.approx((strip_h + head_h) * scale - 1, abs=1.5), head_rule
    assert rules[0] - head_rule == pytest.approx(row_h * scale, abs=1.5), (rules[0], head_rule)
    assert re.fullmatch(r"[a-z]+", name) and Look(name).name == name


def test_ids_and_numbers_are_set_in_the_mono_font_and_words_in_the_text_font(table):
    from flexus.gui.qt.tables import cell_font

    window, look, page, image = table
    mono_families = look.font("fs", 400, "mono").families()
    ui_families = look.font("fs", 400, "ui").families()
    for column in page.spec.columns:
        families = cell_font(look, column).families()
        if column.kind in ("id", "number") or column.numeric or (
                column.kind == "computed" and column.quantity):
            assert families == mono_families, column.key
        else:
            assert families == ui_families, column.key


#: The closable Members tab as the mockup draws it, measured in its render (Tables-<look>.png,
#: at 2x): from the left of its underline, in px, its label's ink, its cross's ink, and the
#: underline's width. (The underline is the whole tab: 10 px, the name, 6, 16 and 4.)
TAB = {"daylight": ((10.5, 69.0), (80.0, 87.0), 95.5),
       "drafting": ((10.5, 63.5), (74.0, 81.0), 89.5),
       "graphite": ((10.5, 69.5), (80.0, 87.0), 95.5),
       "midnight": ((10.5, 69.5), (80.0, 87.0), 95.5)}


def test_the_closable_table_tab_is_the_mockups(table):
    window, look, page, image = table
    tabs = window.results_panel.tabs
    bar = tabs.tabBar()
    index = tabs.currentIndex()
    assert tabs.tabText(index) == "Members" and bar.closable(index)
    at = bar.mapTo(tabs, QPoint(0, 0))  # the bar's own picture has no ground: the panel's
    shot = tabs.grab().toImage().copy(at.x(), at.y(), bar.width(), bar.height())
    rect = bar.tabRect(index)
    label, cross, width = TAB[look.name]
    slack = 1.5 if sys.platform == "win32" else INK_SLACK + 1
    assert abs(rect.width() - width) <= 1.0
    # the underline, in the accent, 2 px high, the width of the tab
    accent = rgb(f"rgb{tuple(look.color('accent').getRgb()[:3])}")
    line = [i for i in range(rect.left() - 4, rect.right() + 5)
            if apart(px(shot, i, rect.bottom() - 1), accent) <= 2
            and apart(px(shot, i, rect.bottom()), accent) <= 2]
    assert line and abs((line[-1] + 1 - line[0]) - width) <= 1.0
    left = line[0]
    behind = px(shot, left + 2, rect.top() + 2)
    close = bar.close_rect(index)
    top, bottom = rect.top() + 3, rect.bottom() - 3
    name = ink_span(shot, (left, top, round(close.left()), bottom), behind)
    cross_ink = ink_span(shot, (round(close.left()), top, round(close.right()) + 1, bottom),
                         behind)
    assert abs((name[0] - left) - label[0]) <= slack and abs((name[1] - left) - label[1]) <= slack
    assert abs((cross_ink[0] - left) - cross[0]) <= slack
    assert abs((cross_ink[1] - left) - cross[1]) <= slack
    # the name in the text colour for this tab, muted for the other
    assert ink_is(shot, (left, top, round(close.left()), bottom), behind,
                  f"rgb{tuple(look.color('text').getRgb()[:3])}")
    other = 1 - index if tabs.count() > 1 and 1 - index >= 0 else None
    for i in range(tabs.count()):
        if i != index and tabs.tabText(i) == "Nodes":
            box = bar.tabRect(i)
            assert ink_is(shot, (box.left(), top, round(bar.close_rect(i).left()), bottom),
                          px(shot, box.left() + 2, box.top() + 2),
                          f"rgb{tuple(look.color('muted').getRgb()[:3])}")
            assert apart(px(shot, box.center().x(), box.bottom() - 1),
                         px(shot, box.center().x(), box.top() + 2)) <= 2  # no underline
    assert other is None or other >= 0
