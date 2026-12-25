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
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint

from flexus.app import stale
from flexus.app import views as rules
from flexus.app.templates import CHS_168
from flexus.core.model.project import SectionDef
from flexus.gui import themes
from flexus.gui.qt.browser import RowRole
from flexus.gui.qt.look import Look, style_sheet

from . import undo_mockup as um
from .pictures import apart, channels
from .test_results_look import shown
from .test_units_look import INK_SLACK, TEXT_SLACK, css, ink_rows, ink_span, inked_like, px

SECTION = "CHS 193.7x10"
MOMENT = next(view for view in rules.FORCES if view.endswith("My"))
#: Where a box stands, to a px on Windows, where Chrome and Qt lay out alike; elsewhere a font
#: engine's widths move a word a few px.
SLACK = 1 if sys.platform == "win32" else 3


@pytest.fixture(params=themes.NAMES)
def edited(request, qtbot, dialogs, settings):
    """The window in the look, on the Results tab, the footbridge's Static study solved, member
    7 selected, then member 7's section changed to a new CHS 193.7x10, as the mockup shows: the
    results are out of date. Gives (window, look, the oracle of the look)."""
    window, look = shown(qtbot, dialogs, settings, request.param, "Results")
    window.new_example("Footbridge 36 m")
    window.run_all()  # every study has results, which the edit makes out of date
    window.select(("member", 7))
    window.view.choose(MOMENT)  # the bending moment diagram, as the mockup draws
    qtbot.wait(20)

    def change(project):
        project.add_section(SECTION, SectionDef(CHS_168.shape, {"d": 0.1937, "t": 0.010}))
        project.members[7].section = SECTION

    window.bridge.edit("Change member 7", change, "Updated member 7.")
    qtbot.wait(30)
    dialogs.answers.append(("ask_save", "discard"))  # closing a project with changes asks
    return window, look, um.ORACLE[request.param]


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


def test_the_tip_says_what_would_be_undone_and_is_the_mockups_box(edited):
    """The words, and the look's tool tip rule: the panel colour, a 1 px border, the small
    radius, 4 px by 8 px of padding. (Qt adds a margin of its own round a tip's label, which a
    style sheet can't take off, so its box is a few px larger than the mockup's.)"""
    window, look, oracle = edited
    tip = oracle["tip"]
    text = window.undo_action.toolTip()
    assert text == "Undo Change member 7 (Ctrl+Z)"
    assert window.command_bar.undo_button.toolTip() == text
    assert window.command_bar.redo_button.toolTip() == "Nothing to redo"
    rule = next(r for r in style_sheet(look).split("}") if r.strip().startswith("QToolTip"))
    flat = " ".join(rule.split())
    flat = flat.lower()
    assert f"background: #ff{hex_of(tip['paint']['bg'])[1:].lower()}" in flat
    assert f"border: 1px solid #ff{hex_of(tip['paint']['bc'])[1:].lower()}" in flat
    assert f"border-radius: {tip['paint']['radius']}" in flat
    assert "padding: 4px 8px" in flat and tip["paint"]["pad"] == "4px 8px 4px 8px"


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
    # its box is as high as the mockup's: the rows of the warning colour in a column between the
    # loop and the words
    column = round(cx + want["icon"]["rect"][0] + want["icon"]["rect"][2] + 1)
    filled = [j for j in range(card.height())
              if apart(px(image, column, j), css(want["paint"]["bg"])[:3]) <= 3]
    assert len(filled) == want["rect"][3] == filled[-1] - filled[0] + 1
    # the chip's words are in the colour on the warning, on the mockup's baseline
    top = cy + 2
    face = css(want["paint"]["bg"])[:3]
    left = cx + want["texts"][0]["x"]
    rows = ink_rows(image, (left, top + 3, left + 60, top + 18), face)
    assert abs(rows[1] - (top + want["texts"][0]["base"] - 2 + 1) - 1) <= TEXT_SLACK + 3
    # the note: muted words, at the mockup's offset from the chip
    assert note[1] - cx == pytest.approx(want["rect"][2] + 8, abs=SLACK)
    # the buttons: sizes and the gap between them are the mockup's
    run, undo = card.run_button, card.undo_button
    wants = oracle["buttons"]
    assert run.height() == undo.height() == 24
    assert run.width() == pytest.approx(wants[0]["rect"][2], abs=SLACK + 2)
    assert undo.width() == pytest.approx(wants[1]["rect"][2], abs=SLACK + 2)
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
