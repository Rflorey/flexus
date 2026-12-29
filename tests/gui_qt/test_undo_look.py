"""Undo and redo, and results that are out of date, held to their mockup
(docs/design/mockups/Undo.dc.html), in every look: the two buttons and the rule in the tab row,
the Undo tooltip, the study card's "Out of date" row, the Browser's line, dot and loop marks, the
muted RESULTS, Properties' note and muted value, the plot's note, and the greyed diagram colours,
their colour map's and the key's. Each part where Chrome lays the mockup out and paints it
(undo_mockup.py, measured by undo_measure.py in headless Edge and copied as measured); colours are
read from the pictures, as ink. At 125 % the borders are whole device pixels (scaled_undo.py, in a
process of its own).
"""

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QToolTip

from flexus.app import stale
from flexus.app import views as rules
from flexus.app.templates import CHS_168, footbridge
from flexus.core.model.project import SectionDef
from flexus.gui import themes
from flexus.gui import palette
from flexus.app.jobs import InlineJobRunner
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.browser import RowRole
from flexus.gui.qt.look import Look, half_up, style_sheet
from flexus.gui.qt.overlays import scale_colors
from flexus.gui.qt.window import TABS, MainWindow

from . import undo_mockup as um
from .pictures import apart, channels, colour_mask, look_scale, pixels_of, rgb
from .test_results_look import shown
from .test_units_look import INK_SLACK, TEXT_SLACK, css, ink_rows, ink_span, inked_like, px

SECTION = "CHS 193.7x10"
MOMENT = next(view for view in rules.FORCES if view.endswith("My"))
#: Where a box stands, to a px on Windows, where Chrome and Qt lay out alike; elsewhere a font
#: engine's widths move a word a few px.
SLACK = 1 if sys.platform == "win32" else 3


def edit_member_7(window, qtbot):
    """What the mockup shows: the footbridge's studies all solved, member 7 selected with its
    bending moment diagram, then member 7's section changed to a new CHS 193.7x10, so that every
    study's results are out of date."""
    window.session.load(footbridge())
    window.run_all()  # every study has results, which the edit makes out of date
    window.select(("member", 7))
    window.view.choose(MOMENT)  # the bending moment diagram, as the mockup draws
    qtbot.wait(20)

    def change(project):
        project.add_section(SECTION, SectionDef(CHS_168.shape, {"d": 0.1937, "t": 0.010}))
        project.members[7].section = SECTION

    window.bridge.edit("Change member 7", change, "Updated member 7.")
    qtbot.wait(30)


@pytest.fixture(params=themes.NAMES)
def edited(request, qtbot, dialogs, settings):
    """The window in the look, on the Results tab, the footbridge's Static study solved, member
    7 selected, then member 7's section changed to a new CHS 193.7x10, as the mockup shows: the
    results are out of date. Gives (window, look, the oracle of the look)."""
    window, look = shown(qtbot, dialogs, settings, request.param, "Results")
    edit_member_7(window, qtbot)
    dialogs.answers.append(("ask_save", "discard"))  # closing a project with changes asks
    return window, look, um.ORACLE[request.param]


@pytest.fixture(params=themes.NAMES)
def drawn(request, qtbot, dialogs, settings):
    """As ``edited``, but with a 3D view that draws (a picture, as the offscreen screen has it),
    which takes longer to open. Gives (window, look)."""
    look = Look(request.param)
    appearance = Appearance(None)
    appearance.choose(request.param)
    window = MainWindow(dialogs=dialogs, settings=settings, appearance=appearance,
                        runner=InlineJobRunner())
    qtbot.addWidget(window)
    window.setMinimumSize(0, 0)
    window.resize(1440, 900 - round(look.px("titleH")))
    with qtbot.waitExposed(window):
        window.show()
    window.reset_layout()
    window.command_bar.tabs[TABS.index("Results")].click()
    qtbot.waitUntil(lambda: window.view.viewport is not None, timeout=3000)
    assert window.view.viewport.kind != "null"
    edit_member_7(window, qtbot)
    dialogs.answers.append(("ask_save", "discard"))
    return window, look


def at_window(widget, window):
    return widget.mapTo(window, QPoint(0, 0))


def rect_in(widget, window):
    p = at_window(widget, window)
    return p.x(), p.y(), widget.width(), widget.height()


def behind_of(image, x, y):
    return px(image, x - 3, y)


# ---- the tab row's buttons ----------------------------------------------------------------------

def test_the_buttons_and_rule_stand_as_the_mockup_draws_them(edited):
    window, look, oracle = edited
    bar = window.command_bar
    title = round(look.px("titleH"))
    undo, redo, rule = (rect_in(w, window)
                        for w in (bar.undo_button, bar.redo_button, bar.history_rule))
    want_undo, want_redo = oracle["undo"]["rect"], oracle["redo"]["rect"]
    want_rule = oracle["rule"]["rect"]
    assert undo[2:] == redo[2:] == (round(want_undo[2]), round(want_undo[3]))
    assert undo[1] + title == pytest.approx(want_undo[1], abs=1)  # the same row as the tabs' end
    assert redo[1] == undo[1]
    assert redo[0] - undo[0] == pytest.approx(want_redo[0] - want_undo[0], abs=1)  # 2 px apart
    assert rule[2:] == (1, 18)
    assert rule[0] - (redo[0] + redo[2]) == pytest.approx(
        want_rule[0] - (want_redo[0] + want_redo[2]), abs=1)
    assert rule[1] + title == pytest.approx(want_rule[1], abs=1)
    # Run follows the rule 8 px on, as the search that the mockup puts between them is laid
    # 8 px from both
    assert bar.run_button.x() - (bar.history_rule.x() + 1) >= 8
    assert not bar.redo_button.isEnabled() and bar.undo_button.isEnabled()


def test_the_buttons_are_painted_in_the_mockups_colours(edited):
    window, look, oracle = edited
    bar = window.command_bar
    image = window.grab().toImage()
    # Undo, on the tab row, ink in the muted colour (the mockup's is in the text colour under
    # the pointer, which a headless window has none of)
    x, y, w, h = rect_in(bar.undo_button, window)
    box = (x + 7, y + 7, x + 23, y + 23)
    behind = px(image, x + 2, y + 2)
    assert inked_like(image, box, behind, themes_color(look, "muted"))
    # Redo, off: faint, 60 % opaque
    x, y, w, h = rect_in(bar.redo_button, window)
    behind = px(image, x + 2, y + 2)
    faint = css(oracle["redo"]["icon"]["color"])[:3]
    want = tuple(round(0.6 * c + 0.4 * b) for c, b in zip(faint, behind, strict=True))
    found = max((px(image, i, j) for i in range(x + 7, x + 23) for j in range(y + 7, y + 23)),
                key=lambda c: apart(c, behind))
    assert apart(found, want) <= max(INK_SLACK * 14, apart(want, behind) // 2 + 4), (found, want)
    # the rule is the border colour, one px wide
    x, y, w, h = rect_in(bar.history_rule, window)
    assert apart(px(image, x, y + 9), css(oracle["rule"]["paint"]["bg"])[:3]) <= 2


def themes_color(look, name):
    c = look.color(name)
    return f"rgb({c.red()}, {c.green()}, {c.blue()})"


def tip_of(button, qtbot):
    """The real tool tip label for ``button``, shown under it."""
    QToolTip.showText(button.mapToGlobal(QPoint(10, button.height() + 2)), button.toolTip(),
                      button)
    qtbot.wait(30)
    labels = [w for w in QApplication.topLevelWidgets()
              if w.metaObject().className() == "QTipLabel" and w.isVisible()]
    assert len(labels) == 1
    return labels[0]


def test_the_tip_says_what_would_be_undone_and_is_the_mockups_box(edited, qtbot):
    """The words, and the tip as Qt draws it, measured: its box the mockup's size, a 1 px border
    in the border colour, the name in the text colour and the key, "(Ctrl+Z)", in the muted."""
    window, look, oracle = edited
    tip = oracle["tip"]
    text = window.undo_action.toolTip()
    assert text == "Undo Change member 7 (Ctrl+Z)"
    assert window.command_bar.undo_button.toolTip() == text
    assert window.command_bar.redo_button.toolTip() == "Nothing to redo"
    label = tip_of(window.command_bar.undo_button, qtbot)
    try:
        want_w, want_h = tip["rect"][2:]
        # the width is the mockup's text plus 2 x 8 px of padding and the border: Qt's text
        # lays out within a px of Chrome's
        # (Drafting's 12.5 px text is drawn at 13, as Qt draws whole pixels: 4 % wider)
        css_px = float(tip["texts"][0]["size"].removesuffix("px"))
        wider = sum(part["w"] for part in tip["texts"]) * (half_up(css_px) / css_px - 1)
        assert abs(label.width() - want_w) <= 1 + math.ceil(wider)
        assert label.height() - want_h == (1 if wider else 0)  # the larger font's line is 1 px more
        image = label.grab().toImage()
        box_colour = css(tip["paint"]["bg"])[:3]
        mid = label.height() // 2
        assert apart(px(image, 0, mid), css(tip["paint"]["bc"])[:3]) <= 3  # the border's 1 px
        assert apart(px(image, 1, mid), box_colour) <= 3  # then the box
        assert apart(px(image, label.width() - 1, mid), css(tip["paint"]["bc"])[:3]) <= 3
        for words, part in zip(("name", "key"), tip["texts"], strict=True):
            left = part["x"] - tip["rect"][0]
            right = left + part["w"]
            box = (left + 1, 3, right - 1, label.height() - 3)
            assert inked_like(image, box, box_colour, part["color"]), words
        # the key is a muted colour, not the name's
        assert tip["texts"][0]["color"] != tip["texts"][1]["color"]
        assert css(tip["texts"][1]["color"])[:3] == tuple(
            channels(look.color("muted")))
    finally:
        QToolTip.hideText()
    rule = next(r for r in style_sheet(look).split("}") if r.strip().startswith("QToolTip"))
    flat = " ".join(rule.split()).lower()
    assert f"background: #ff{hex_of(tip['paint']['bg'])[1:].lower()}" in flat
    assert f"border: 1px solid #ff{hex_of(tip['paint']['bc'])[1:].lower()}" in flat
    assert f"border-radius: {tip['paint']['radius']}" in flat
    assert "padding: 4px 8px" in flat and tip["paint"]["pad"] == "4px 8px 4px 8px"


def test_a_tip_that_ends_in_a_key_is_set_with_the_key_muted_and_other_tips_are_left(
        edited, qtbot):
    window, look, oracle = edited
    button = window.command_bar.redo_button
    label = tip_of(button, qtbot)
    try:
        assert label.margin() == 0 and "Nothing to redo" in label.text()
        assert "<span" not in label.text()  # no key, so nothing set apart
    finally:
        QToolTip.hideText()
    undo = tip_of(window.command_bar.undo_button, qtbot)
    try:
        assert "(Ctrl+Z)</span>" in undo.text() and "<nobr>" in undo.text()
    finally:
        QToolTip.hideText()


def hex_of(colour):
    r, g, b = css(colour)[:3]
    return f"#{r:02X}{g:02X}{b:02X}"


# ---- the study card ------------------------------------------------------------------------------

def test_the_cards_row_says_out_of_date_with_run_and_undo(edited):
    window, look, oracle = edited
    card = window.view.card
    assert card.isVisible() and card.stale == (1, "Undo Change member 7 (Ctrl+Z)")
    image = card.grab().toImage()
    chip = next(c for c in card._stale_laid if c[0] == "chip")
    note = next(c for c in card._stale_laid if c[0] == "note")
    _, cx, cy = chip
    want = oracle["chip"]
    # the chip's box: 20 px high, as wide as its words, warning-coloured
    middle = (int(cx + want["rect"][2] / 2), int(cy + 12))
    assert apart(px(image, *middle), css(want["paint"]["bg"])[:3]) <= 3 or apart(
        px(image, int(cx + 4), int(cy + 12)), css(want["paint"]["bg"])[:3]) <= 3
    # its box is as high as the mockup's, to the painted pixel: the coverage of the warning colour
    # down a column between the loop and the words (edge rows count by their share), where a chip
    # a px too tall, which Qt paints from a half pixel, has edge rows that fill only in part
    column = round(cx + want["icon"]["rect"][0] + want["icon"]["rect"][2] + 1)
    face = css(want["paint"]["bg"])[:3]
    covered = 0.0
    for j in range(int(cy) - 3, int(cy) + 27):
        behind, found = px(image, cx - 3, j), px(image, column, j)
        channel = max(range(3), key=lambda k: abs(face[k] - behind[k]))
        if abs(face[channel] - behind[channel]) > 20:
            covered += max(0.0, min(1.0, (found[channel] - behind[channel])
                                    / (face[channel] - behind[channel])))
    assert covered == pytest.approx(want["rect"][3], abs=0.3)
    # the chip's words are in the colour on the warning, standing on the mockup's baseline: the
    # foot of the letters, whose ink ends a row above the baseline row
    left = cx + want["texts"][0]["x"]
    rows = ink_rows(image, (left, cy + 6, left + 60, cy + 22), face)
    assert abs(rows[1] - (cy + want["texts"][0]["base"])) <= TEXT_SLACK
    # the note: muted words, at the mockup's offset from the chip, as wide as the mockup's (its
    # ink a px or two inside the advance), so that a size a half px off shows
    assert note[1] - cx == pytest.approx(want["rect"][2] + 8, abs=SLACK)
    words = oracle["note"]["texts"][0]
    behind = px(image, note[1] - 3, cy + 12)
    reach = (note[1] - 1, cy + 2, note[1] + words["w"] + 4, cy + 22)
    left_edge, right_edge = ink_span(image, reach, behind)
    assert right_edge - left_edge == pytest.approx(words["w"] - 1.5, abs=INK_SLACK + 1)
    # the buttons: sizes and the gap between them are the mockup's
    run, undo = card.run_button, card.undo_button
    wants = oracle["buttons"]
    assert run.height() == undo.height() == 24
    assert run.width() == pytest.approx(wants[0]["rect"][2], abs=SLACK)
    assert undo.width() == pytest.approx(wants[1]["rect"][2], abs=SLACK)
    assert undo.x() - (run.x() + run.width()) == pytest.approx(
        wants[1]["rect"][0] - (wants[0]["rect"][0] + wants[0]["rect"][2]), abs=1)
    # the border colour, and the accent play
    pic = run.grab().toImage()
    assert apart(px(pic, 0, 12), css(wants[0]["paint"]["bc"])[:3]) <= 8
    assert inked_like(pic, (9, 5, 23, 19), px(pic, 3, 3), oracle_color(wants[0]["icon"]))
    pic = undo.grab().toImage()
    assert inked_like(pic, (9, 5, 23, 19), px(pic, 3, 3), oracle_color(wants[1]["icon"]))


def oracle_color(icon):
    return icon["color"]


def test_the_cards_buttons_say_undo_for_one_edit_and_the_count_for_more(edited):
    window, _, _ = edited
    assert window.view.card.undo_button.text() == "Undo"
    window.session.edit("Another", lambda p: setattr(p.members[7], "roll", 1.0))
    window._show_results()
    assert window.view.card.undo_button.text() == "Undo 2 edits"


# ---- the Browser, Properties and the plot ---------------------------------------------------

def test_the_browser_says_out_of_date_in_the_warning_colour(edited):
    window, look, oracle = edited
    tree = window.browser_panel.tree
    model = tree.model()
    sid = window.current_study
    assert model.index_of(("study", sid)).data(RowRole).subtitle == "Out of date · press Run (F5)"
    image = window.grab().toImage()
    origin = tree.viewport().mapTo(window, QPoint(0, 0))

    def box(key):
        r = tree.visualRect(model.index_of(key))
        return r.translated(origin)

    study = oracle["study"]
    # the dot: 8 px, in the warning colour, 16 px in from the right
    row = box(("study", sid))
    assert apart(px(image, row.right() - 16 + 4, row.top() + row.height() // 2),
                 css(study["dot"]["bg"])[:3]) <= 4
    # another study's loop, in the muted colour
    other = box(("study", next(s for s in window.session.project.studies if s != sid)))
    behind = px(image, other.right() - 40, other.center().y())
    area = (other.right() - 18, other.center().y() - 6, other.right() - 6, other.center().y() + 6)
    assert inked_like(image, area, behind, oracle["marks"][0]["color"])
    # a RESULTS row: its name muted
    result = box(("result", sid, "deflected"))
    behind = px(image, result.right() - 4, result.center().y())
    assert inked_like(image, (result.left() + 40, result.top() + 4, result.left() + 100,
                              result.bottom() - 4), behind,
                      oracle["results"][0]["texts"][0]["color"])


def test_properties_notes_the_results_and_mutes_their_values(edited):
    window, look, oracle = edited
    # The Undo board has no SECTION block: folded, the results are in view as it draws them.
    section = window.properties_panel.section("section")
    if section is not None:
        section.heading.click()
        QApplication.processEvents()
    view = window.properties_panel.section("results")
    note = view.rows[0]
    assert note.line.kind == "stale"
    image = window.grab().toImage()

    def where(widget):
        point = widget.mapTo(window, QPoint(0, 0))
        return point.x(), point.y(), widget.width(), widget.height()

    mark = next(c for c in note.cells if type(c).__name__ == "LoopMark")
    x, y, w, h = where(mark)
    behind = px(image, x + 30, y + 2)
    # the loop in the warning colour, the words muted
    assert inked_like(image, (x, y, x + w, y + h), behind, oracle["pnote"]["icon"]["color"])
    text = next(c for c in note.cells if type(c).__name__ == "Text")
    x, y, w, h = where(text)
    assert inked_like(image, (x, y, x + w, y + h), behind, oracle["pnote"]["texts"][0]["color"])
    # the note's words start 6 px after the loop, as the mockup has them
    left, _ = ink_span(image, (x, y, x + w, y + h), behind)
    assert 0 <= left - (x) <= INK_SLACK + 2
    # a value of the table: muted
    line = next(r for r in view.rows if r.line.kind == "result" and r.line.muted)
    value = [c for c in line.cells if type(c).__name__ == "Text"][1]
    x, y, w, h = where(value)
    assert inked_like(image, (x, y, x + w, y + h), behind, oracle["pvalue"]["texts"][0]["color"])


def test_the_plot_says_it_is_from_the_last_run_and_draws_greyed(edited):
    window, look, oracle = edited
    panel = window.results_panel
    panel.tabs.setCurrentIndex(0)
    plot = panel.plot
    header = plot.header
    assert plot.plot.stale and header._span() == oracle["qnote"]["texts"][0]["text"]
    image = header.grab().toImage()
    gap, title, _, _ = header._metrics()
    x = title + gap  # the title's end and the gap after it
    behind = px(image, header.width() // 2, 1)
    # the loop, 14 px, in the warning colour, centred on the 24 px line; then the note, muted
    assert inked_like(image, (x, 5, x + 14, 19), behind, oracle["qnote"]["icon"]["color"])
    assert inked_like(image, (x + 20, 4, x + 200, 20), behind,
                      oracle["qnote"]["texts"][0]["color"])
    # the chips' glyphs are the greyed colours
    greyed = [look.color(n).name().upper() for n in ("diagPosStale", "diagNegStale")]
    assert [token for token, _ in header.chips()[:2]] == ["diagPosStale", "diagNegStale"]
    assert len(greyed) == 2


def test_the_greyed_diagram_colours_are_the_mockups_and_the_rule_makes_them(edited):
    window, look, oracle = edited
    pos, neg = (look.color(n).name().upper() for n in ("diagPosStale", "diagNegStale"))
    # what the 3D view was given to draw the diagram in
    sent = window.view._tinted
    assert sent["diag_pos"].upper() == pos and sent["diag_neg"].upper() == neg
    # and what the mockup's key and peak labels have
    key = {css_hex(e["stroke"] or e["bg"]) for e in oracle["key"]
           if e["stroke"] or e["bg"] != "rgba(0, 0, 0, 0)"}
    assert pos in key and neg in key
    # the mockup's tokens are what the rule makes of the look's diagram colours: a quarter of the
    # chroma, 4:1 on the panel for the stronger and 3:1 for the weaker
    panel = look.color("panel").name().upper()
    plain = [look.color(n).name().upper() for n in ("diagPos", "diagNeg")]
    strong = 0 if stale.contrast(plain[0], panel) >= stale.contrast(plain[1], panel) else 1
    for i, (colour, greyed) in enumerate(zip(plain, (pos, neg), strict=True)):
        target = min(stale.contrast(colour, panel), 4.0 if i == strong else 3.0)
        assert stale.grey(colour, panel, target) == greyed, (look.name, i)


def css_hex(colour):
    if not colour.startswith("rgb"):
        return colour.upper()
    r, g, b = css(colour)[:3]
    return f"#{r:02X}{g:02X}{b:02X}"


def count_near(image, colour, within=6):
    want = channels(colour)
    return sum(1 for i in range(image.width()) for j in range(image.height())
               if apart(px(image, i, j), want) <= within)


def test_the_diagram_key_and_peaks_are_drawn_greyed(edited):
    window, look, oracle = edited
    key = window.view.key
    assert key.stale is True and key.isVisible()
    image = key.grab().toImage()
    pos, neg = (look.color(n).name() for n in ("diagPosStale", "diagNegStale"))
    plain = (look.color("diagPos").name(), look.color("diagNeg").name())
    # the swatches' outlines are the greyed colours, and nothing is in the diagram's own
    assert count_near(image, pos) >= 10 and count_near(image, neg) >= 10
    assert count_near(image, plain[0], 3) == 0 and count_near(image, plain[1], 3) == 0
    assert all(label.stale for label in window.view.peaks)
    assert not window.view.legend.isVisible()  # a force diagram has no colour bar


def test_the_colour_map_is_greyed_on_the_views_ground(edited):
    window, look, _ = edited
    window.view.choose(rules.DEFLECTED)  # a result with a colour bar
    window.view._send_tint()
    scale = window.view.legend.scale
    assert len(scale) == 4 and scale[3].startswith("#")
    from flexus.gui.qt.overlays import scale_colors

    plain = scale_colors(scale[:3])
    greyed = scale_colors(scale)
    assert len(plain) == len(greyed) > 2
    for before, after in zip(plain, greyed, strict=True):
        # a quarter of the chroma, give or take what the lightness move and rounding do
        assert chroma(after) <= chroma(before) * 0.5 + 3
    assert max(chroma(c) for c in plain) > 2 * max(chroma(c) for c in greyed)
    assert window.view._tinted["scale"] == scale


def test_the_3d_views_colour_table_is_greyed_on_the_ground_it_is_given():
    from flexus.gui.qt.render3d import scale_table

    plain = scale_table(("viridis", 0.0, 1.0))
    greyed = scale_table(("viridis", 0.0, 1.0, "#FFFFFF"))
    assert plain.shape == greyed.shape == (256, 3)
    spread = lambda table: (table.max(axis=1) - table.min(axis=1)).max()  # noqa: E731
    assert spread(greyed) < spread(plain) / 2
    assert (greyed != plain).any()


def drawing_of(window, look):
    """What the 3D view draws, as an array of rows of red, green and blue: without the axes'
    corner and the part under the colour bar, which are not the results', and without the box
    round the selected member's highlight, drawn in the look's accent (Daylight's is nearly the
    members' blue)."""
    picture = rgb(window.view.viewport.image)
    height, width, _ = picture.shape
    drawing = picture[:, :int(0.84 * width)].copy()
    drawing[int(0.82 * height):, :int(0.12 * width)] = 255
    rows, columns = np.where(colour_mask(look.color("accent").name(), drawing, 40))
    if len(rows):
        drawing[max(rows.min() - 4, 0):rows.max() + 5,
                max(columns.min() - 4, 0):columns.max() + 5] = 255
    return drawing


def test_nothing_of_the_out_of_date_3d_picture_is_left_in_colour(drawn, qtbot):
    """The diagrams, the model's lines and supports under them, the contours and the deformed
    shape are all greyed: no pixel within reach of the colours they have while the results are
    the project's (the diagram's two, the members' blue, the supports' green, the colour scale's).
    The selected member's highlight is the accent, which none of these is near."""
    window, look = drawn
    pos, neg = look.color("diagPos").name(), look.color("diagNeg").name()
    drawing = drawing_of(window, look)
    assert window.view.stale is not None and window.view.show == MOMENT
    for colour in (pos, neg, palette.MEMBER, palette.SUPPORT):
        assert pixels_of(colour, drawing, 40) == 0, (look.name, colour)
    # and the greyed diagram is drawn, over the plain model lines
    assert pixels_of(look.color("diagPosStale").name(), drawing, 40) > 100
    for show in (rules.DEFLECTED, rules.STRESS):
        window.view.choose(show)
        qtbot.wait(20)
        drawing = drawing_of(window, look)
        greyed = scale_colors(window.view.legend.scale)
        for colour in look_scale(look.name):
            near_greyed = any(apart(colour, other) <= 16 for other in greyed)
            if not near_greyed:  # a colour of the scale so dark or pale that greying kept it
                assert pixels_of(colour, drawing, 24) == 0, (look.name, show, colour)
        for colour in (palette.MEMBER, palette.SUPPORT):
            assert pixels_of(colour, drawing, 40) == 0, (look.name, show, colour)


def chroma(color):
    return max(color.red(), color.green(), color.blue()) - min(color.red(), color.green(),
                                                              color.blue())


# ---- 125 % ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("scale", ["1.25"])
@pytest.mark.parametrize("name", themes.NAMES)
def test_the_borders_and_rule_are_whole_device_pixels_at_125_percent(scale, name):
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_undo"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale, "FLEXUS_LOOK": name},
                          capture_output=True, text=True, check=True, timeout=240)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["scale"] == float(scale)
    assert seen["rule"] == [1]  # the rule between Redo and Run, one device px wide
    assert seen["button"] == [1]  # the card's buttons' border
    assert seen["heights"] == [round(Look(name).px("ctrlH") * float(scale)),
                               round(24 * float(scale))]
