"""The Loads tab held to the LoadCases and Combinations boards (docs/design/mockups), in every
look at 100 %, in a window of the boards' size with the footbridge that they show: the ribbon's
Loads page, the Browser's load cases and combinations, Properties of a load case and of a
combination, and the tables of combinations and of member loads. Each part is where Chrome lays
the boards out and in the colours that it paints (loads_tab_mockup.py, measured by
loads_tab_measure.py in headless Edge, never the app's own numbers).

As in test_envelope_look.py, a text is held by where its ink starts and ends, as Qt's glyphs
differ from Chrome's.
"""

import sys
from itertools import pairwise

import numpy as np
import pytest

from flexus.gui.qt.browser import RowRole
from flexus.gui.qt.chrome import RibbonRule, laid_out_width
from flexus.gui.qt.tables import cell_font
from flexus.gui.qt.window import TABS

from .loads_tab_mockup import ORACLE
from .pictures import extent, ink, near
from .test_browser import index_of, tree_of
from .test_envelope_look import check_ink, css
from .test_properties_look import panel_picture, rect_of
from .test_results_look import LOOKS, TEXT_SLACK, crop, picture, shown, where
from .test_tables_look import BUTTON_WIDTH

LOADS, COMBINATIONS = ("part", "Loads"), ("part", "Combinations")
#: What each board has selected and open in the Browser, and its table: Wind, the third load
#: case, and ULS-1, the first combination.
BOARDS = {"LoadCases": (("load_case", 3), {LOADS}, "member_loads"),
          "Combinations": (("combination", 1), {COMBINATIONS, ("combinations", "strength")},
                           "combinations")}


@pytest.fixture(params=LOOKS)
def bridge(request, qtbot, dialogs, settings):
    """The window in the look, on the Loads tab, with the boards' footbridge, and the look."""
    window, look = shown(qtbot, dialogs, settings, request.param, "Loads")
    window.new_example("Footbridge 36 m")
    qtbot.wait(20)
    return window, look


def part_of(window, widget):
    """What ``widget`` shows on the screen, as rows of RGB."""
    return crop(picture(window), window, *where(window, widget), widget.width(), widget.height())


def ends(pixels, box):
    """Where the ink in ``box`` (x0, y0, x1, y1) starts and ends: (left, right, top, bottom)."""
    box = [round(v) for v in box]
    found = extent(ink(pixels, box))
    assert found, box
    return np.ravel(found) + np.repeat(box[:2], 2)


def strongest(pixels, box):
    """The colour in ``box`` (x0, y0, x1, y1) that is farthest from its commonest one: what its
    words or its icon are drawn in."""
    x0, y0, x1, y1 = (round(v) for v in box)
    flat = pixels[y0:y1, x0:x1].reshape(-1, 3)
    colours, counts = np.unique(flat, axis=0, return_counts=True)
    return tuple(flat[np.abs(flat - colours[counts.argmax()]).sum(axis=1).argmax()])


def in_ink(drawn, want, slack):
    """Whether ``drawn``, the strongest ink of a thin text, is ``want`` within ``slack``. Off
    Windows its grey is, within 60: Qt gives the letters coloured fringes there."""
    if sys.platform == "win32":
        return near(drawn, want, slack)
    return abs(np.mean(drawn) - np.mean(want)) <= max(slack, 60)


def check_words(pixels, texts, look, at=(0, 0)):
    """Each of ``texts`` (as ORACLE has them) from the px ``at`` of ``pixels``, as check_ink has
    it, but where Qt rounds each letter's advance to a px, as it does but in the tables and the
    ribbon: the end that the text isn't set from may then be up to 4.5 % of its width off. In
    Drafting, whose 12.5 px Qt sets as 13, its top and its bottom may be 1 px more off."""
    for text, x, y, w, h, _, size, *_, theirs in texts:
        x, y = x + at[0], y + at[1]
        box = x - 2, y - 1, x + 1.045 * w + 3, y + h + 1
        if float(size[:-2]) < 10:  # a subscript: in its own box, as the board's was measured
            box = int(x) + 1, int(y), int(x) + int(w) + 1, int(y) + int(h)
        off = ends(pixels, [max(v, 0) for v in box]) - np.repeat(at, 2) - np.ravel(theirs)
        slack, (near_end, far_end) = TEXT_SLACK + 1 + look.dark, sorted(np.abs(off[:2]))
        drafting = look.name == "drafting"
        assert max(near_end, *np.abs(off[2:]) - drafting) <= slack, (text, off)
        assert far_end <= slack + 0.045 * w, (text, off)


def check_icon(pixels, want, at=(0, 0), name="", colour=None, slack=TEXT_SLACK):
    """An icon, (box, colour, ink) as ORACLE has it, from the px ``at`` of ``pixels``: its ink
    within ``slack`` of the board's, in its colour, or in ``colour``."""
    (x, y, w, h), board, theirs = want
    x, y = x + at[0], y + at[1]
    box = x - 1, y - 1, x + w + 1, y + h + 1
    off = ends(pixels, box) - np.repeat(at, 2) - np.ravel(theirs)
    assert np.abs(off).max() <= slack, (name, off)
    assert near(strongest(pixels, box), colour or css(board), 30), (name, strongest(pixels, box))


# ---- the ribbon ----------------------------------------------------------------------------------

def check_ribbon(window, look, tab, want, lit=()):
    """The ribbon's page of ``tab`` against ``want``, as loads_tab_measure.py's ribbon() has it:
    each button's box, its icon and its words in their places and colours, whether it is on, each
    group's name under its buttons, and the rules between the groups. The buttons ``lit``, by name,
    are on though the board draws them off."""
    page = window.ribbon.pages.widget(TABS.index(tab))
    pixels = part_of(window, window.ribbon)
    x0, y0 = where(window, window.ribbon)
    buttons = [button for group in page.groups for button in group.buttons]
    for button, entry in zip(buttons, want["buttons"], strict=True):
        action, (name, *_, colour, theirs) = button.defaultAction(), entry["text"]
        on = action.isChecked()
        assert (action.iconText(), on) == (name, name in lit or entry.get("on", False))
        assert name in lit or action.toolTip() == entry["tip"].replace("’", "'")
        x, y, w, h = entry["rect"]
        left, top = np.subtract(where(window, button), (x0, y0))
        # Each button is a px at most wider than Chrome's, which moves what follows on, and Qt
        # puts the half px that they stand at on the px above.
        assert abs(top - y) <= 0.5 and button.height() == h and abs(button.width() - w) <= 1
        assert abs(left - x) <= 3, name
        accent = look.color("accent").getRgb()[:3] if name in lit else None
        check_icon(pixels, entry["icon"], (left - x, top - y), name, accent, TEXT_SLACK + 0.5)
        box = left + 2, top + 24, left + button.width() - 2, top + h - 1
        off = ends(pixels, box) - np.repeat((left - x, top - y), 2) - np.ravel(theirs)
        assert np.abs(off).max() <= TEXT_SLACK + 0.5, (name, off)
        assert near(strongest(pixels, box), css(colour), 30), name
    for group, entry in zip(page.groups, want["groups"], strict=True):
        assert group.title == entry["name"]
        x, y, w, h = entry["rect"]
        left, top = np.subtract(where(window, group), (x0, y0))
        assert top == y and group.height() == h and abs(group.width() - w) <= 2
        name, tx, ty, tw, th, *_, theirs = entry["text"]
        box = left - x + tx - 2, ty + 2, left - x + tx + tw + 2, ty + th  # clear of a "g" above
        off = (ends(pixels, box) - (left - x, left - x, 0, 0) - np.ravel(theirs))[[0, 1, 3]]
        assert np.abs(off).max() <= TEXT_SLACK + 1, (name, off)
    rules = [widget for widget in page.children() if isinstance(widget, RibbonRule)]
    for rule, ((x, y, w, h), colour) in zip(rules, want["rules"], strict=True):
        left, top = np.subtract(where(window, rule), (x0, y0))
        line = pixels[top:top + rule.height(), left + rule.width() // 2]
        drawn = [near(tuple(px), css(colour), 3) for px in line]
        assert w == 1 and sum(drawn) == h and top + drawn.index(True) == y
        assert abs(left + rule.width() // 2 - x) <= 3


def test_the_ribbons_loads_page_is_the_boards(bridge):
    """Its four groups. Self-weight is on, as a load case includes the members' own weight; the
    board draws it off."""
    window, look = bridge
    check_ribbon(window, look, "Loads", ORACLE[look.name]["ribbon"], lit=("Self-weight",))


# ---- the Browser ---------------------------------------------------------------------------------

def check_row(pixels, tree, index, look, want):
    """The Browser's row at ``index`` of ``tree``, whose picture ``pixels`` is, against ``want``, as
    loads_tab_measure.py's browser() has a row: its size, its ground if it is the current one, and
    its icons. Returns where its px start."""
    rect = tree.visualRect(index)
    name = index.data(RowRole).label
    assert name == want["texts"][0][0]
    assert (rect.width(), rect.height()) == want["rect"][2:]
    at = rect.x() - want["rect"][0], rect.y()
    fill = tuple(pixels[rect.y() + 3, rect.x() + 5])
    soft = look.color("accentSoft").getRgb()[:3]
    assert near(fill, soft, 3) == want["current"], name
    for icon in want["icons"]:
        check_icon(pixels, icon, at, name)
    return at


@pytest.mark.parametrize("board", list(BOARDS))
def test_the_browsers_load_cases_and_combinations_are_the_boards(bridge, qtbot, board):
    """The rows from Loads to the last of the combinations: the current load case's on the soft
    accent with its dot, and its count before it; a combination's sum in the font of the
    numbers, whole."""
    window, look = bridge
    picked, opened, _ = BOARDS[board]
    # The app lists more under them than the board does: with room for all, no scroll bar.
    window.resize(window.width(), window.height() + 250)
    tree = tree_of(window)
    tree.set_open(opened)
    window.select(picked)
    qtbot.wait(20)
    pixels = part_of(window, tree.viewport())
    index = index_of(window, LOADS)
    for want in ORACLE[look.name][board]["browser"]:
        name, at = want["texts"][0][0], check_row(pixels, tree, index, look, want)
        if want["dot"]:
            x, y, w, h = want["dot"]["rect"]
            middle = pixels[round(at[1] + y + h / 2), round(at[0] + x + w / 2)]
            assert near(tuple(middle), css(want["dot"]["bg"]), 3), name
        check_words(pixels, want["texts"][:1], look, at)
        sums = board == "Combinations" and name.startswith("ULS")
        (check_ink if sums else check_words)(pixels, want["texts"][1:],
                                             look.name if sums else look, at)
        index = tree.indexBelow(index)


# ---- Properties ----------------------------------------------------------------------------------

def held(texts):
    """``texts`` as they are compared: (those held at both ends, those held by where they
    start). Words that run on, a load case's name and its letter, or a value and its unit, are one
    text; and a sentence is held by its start, as Qt may break its lines at another word."""
    whole, starts = [], []
    wraps = {a[0] for a, b in pairwise(texts) if a[0] == b[0] and " " in a[0]}
    for text in texts:
        before = whole[-1] if whole else None
        if text[0] in wraps or text[3] > 150:
            starts += [text] if text[0] not in [each[0] for each in starts] else []
        elif starts and "ψ" in starts[-1][0]:  # the rest of its sentence: "0", ": 1.5 × 0.6…"
            continue
        elif (before and -1 < text[1] - before[1] - before[3] < 4.5  # with a space between, or none
              and before[5] == text[5]):
            both = np.array([before[-1], text[-1]])
            whole[-1] = (f"{before[0]} {text[0]}", *before[1:3], text[1] + text[3] - before[1],
                         *before[4:-1], np.stack([both.min(axis=0)[:, 0],
                                                  both.max(axis=0)[:, 1]], axis=1))
        else:
            whole.append(text)
    return whole, starts


def check_texts(pixels, texts, look, top=0, otherwise=()):
    """The ``texts`` of a section whose px start at row ``top`` of ``pixels``. One that starts with
    one of ``otherwise`` the app ends otherwise than the board: it is held by its start, and what
    follows it on its line isn't held."""
    whole, starts = held(texts)
    for text in [text for text in whole + starts if text[0].startswith(tuple(otherwise))]:
        whole, starts = ([other for other in part if other[1] < text[1]
                          or abs(other[2] - text[2]) > 9] for part in (whole, starts))
        starts.append(text)
    check_words(pixels, whole, look, at=(0, top))
    for text, x, y, w, h, *_, theirs in starts:
        box = max(int(x) - 2, 0), top + int(y) - 1, int(x + w), top + int(y + h) + 1
        off = np.subtract(ends(pixels, box)[[0, 2]], (theirs[0][0], theirs[1][0] + top))
        assert np.abs(off).max() <= TEXT_SLACK + 1, (text, off)


def check_sections(window, look, board, narrow=(), otherwise=(), only=None, more=(), rows=0):
    """Properties' sections one under another against ``board``, as loads_tab_measure.py's
    properties() has them without the head: each as high as the board's, with its boxes and its
    words in their places (check_texts, to which ``otherwise`` goes). The boxes of the sections
    ``narrow``, a button's, are as wide as its words are. With ``only``, the title of one of them,
    the others aren't held; the app may show those named in ``more`` under the board's. Chrome lays
    rows of text at parts of a px, so that a section can be up to ``rows`` px higher or lower.
    Returns where each that is held starts."""
    panel = window.properties_panel
    pixels = panel_picture(window, panel).astype(int)
    tops = [rect_of(view.rule, panel)[1] + 1 for view in panel.body.sections]
    named = [view.section.title.split(" {")[0] for view in panel.body.sections]
    found = [each for each in zip(named, tops, [*tops[1:], None], strict=True)
             if only in (None, each[0])]
    board = [want for want in board if only in (None, want["name"])]
    assert [title for title, *_ in found[:len(board)]] == [want["name"] for want in board]
    assert {title for title, *_ in found[len(board):]} <= set(more)
    for (_, top, below), want in zip(found, board, strict=False):
        if below:
            assert abs(below - top - want["rect"][3] - 1) <= rows, want["name"]
        check_texts(pixels, want["texts"], look, top, otherwise)
        for box in want["boxes"]:
            x, y, w, h = (round(v) for v in box["rect"])
            end = 6 if want["name"] in narrow else TEXT_SLACK  # words stand beside it
            for edge, slack in ((x, TEXT_SLACK), (x + w - 1, end)):
                sides = pixels[top + y + h // 2, edge - slack:edge + slack + 1]
                assert any(near(tuple(px), css(box["bc"]), 12) for px in sides), box["rect"]
    return [top for _, top, _ in found[:len(board)]]


@pytest.mark.parametrize("board", list(BOARDS))
def test_properties_of_a_load_case_and_of_a_combination_are_the_boards(bridge, qtbot, board):
    """Definition, Total load, the EN 1990 factors in a row and Used in; or Definition, the factor
    of each load case and Total load."""
    window, look = bridge
    window.select(BOARDS[board][0])
    qtbot.wait(20)
    check_sections(window, look, ORACLE[look.name][board]["properties"][1:],
                   narrow=("Total load",))


# ---- the tables ----------------------------------------------------------------------------------

def table_of(window, qtbot, board):
    """The table of ``board``, opened, with what the board has selected: its page and picture."""
    picked, _, name = BOARDS[board]
    window.open_table(name)
    window.select(picked)
    qtbot.wait(20)
    page = window.table_pages[name]
    return page, part_of(window, page)


def check_grid(pixels, look, view, want, rows, slack, skip=(), over=0):
    """The headings of ``view`` and its ``rows`` against the board's first ones, but for the
    columns to ``skip``: each column's edges within ``slack`` of the board's, and each text, and
    each mark beside one, as far from the edge that it is set from, in its colour. The headings
    have another line, ``over`` px high, over them."""
    header, down = view.horizontalHeader(), view.y() + over
    for index, head in enumerate(want["heads"]):
        x, _, w, h = head["rect"]
        left, width = header.sectionPosition(index), header.sectionSize(index)
        assert header.height() == over + h
        assert abs(left - x) <= slack and abs(width - w) <= slack + 1
        if index in skip:
            continue
        move = left + width - x - w if view.columns[index].align == "right" else left - x
        box = left + 3, down + 2, left + width - 3, down + h - 2
        name, marks = view.columns[index].heading, head.get("icons", ())
        for mark in marks:  # after the words, at the column's right
            check_icon(pixels, mark, (move, down), name, slack=TEXT_SLACK + 0.5)
            box = *box[:2], round(mark[0][0] + move) - 1, box[3]
        off = ends(pixels, box)[:2] - move - (head["texts"][0][-1][0][0],
                                              head["texts"][-1][-1][0][1])
        if head["texts"][0][3] > w - 16:  # too long for the board's column, which it runs out of
            assert box[0] + 4 <= ends(pixels, box)[0] and ends(pixels, box)[1] < box[2] - 4, name
        else:
            near_end, far_end = sorted(np.abs(off))
            words = head["texts"][-1][1] + head["texts"][-1][3] - head["texts"][0][1]
            assert near_end <= TEXT_SLACK + 1, (name, off)
            assert far_end <= TEXT_SLACK + 1 + 0.045 * words, (name, off)
        assert near(strongest(pixels, box), css(head["texts"][0][-2]), 30), name
        for row, cells in zip(rows, want["rows"], strict=False):
            rect = view.visualRect(view.model().index(row, index))
            cell, top = cells[index], down + h + rect.y()
            soft = near(tuple(pixels[top + 3, rect.right() - 2]),
                        look.color("accentSoft").getRgb()[:3], 3)
            assert rect.height() == cell["rect"][3] and soft == ("rgba" not in cell["bg"]), name
            for mark in cell.get("icons", ()):
                check_icon(pixels, mark, (move, top - cell["rect"][1]), name)
            for text in cell["texts"]:  # none in the cell that the board draws as it is typed in
                # The app's section names have an x, a px narrower, for the boards' ×.
                check_ink(pixels, [text], look.name, (move, top - cell["rect"][1]),
                          extra=1 + ("×" in text[0]))
                tx, ty, tw, th = np.add(text[1:5], (move, top - cell["rect"][1], 0, 0))
                drawn = strongest(pixels, (tx - 1, ty, tx + tw + 1, ty + th))
                # A dash is a thin line, which Qt may set between two rows of px.
                assert in_ink(drawn, css(text[-2]), 80 if text[0] == "–" else 45), (
                    name, text[0], drawn)


def check_foot(pixels, look, page, want):
    """The line under the grid: a plus and its words, at the board's height."""
    at = 0, page.height() - want["rect"][3]
    assert page.foot.geometry().getRect() == (*at, *want["rect"][2:])
    check_icon(pixels, want["icon"], at)
    check_ink(pixels, want["texts"], look.name, at, extra=1)


def test_the_combinations_table_is_the_boards(bridge, qtbot):
    """Over it, the count and the three buttons, Generate…, Add and Delete; a column for each
    load case's factors, named with its letter, a unit in it in its own case; a muted dash where
    a case is left out; the selected row on the soft accent. The columns are up to 8 px off the
    board's, so that the longest heading stands inside its own."""
    window, look = bridge
    page, pixels = table_of(window, qtbot, "Combinations")
    want = ORACLE[look.name]["Combinations"]["table"]
    strip = page.strip
    assert (0, 0, *strip.size().toTuple()) == want["strip"]["rect"]
    check_ink(pixels, want["strip"]["texts"][:3], look.name)
    for button, entry, text in zip(strip.buttons, want["strip"]["buttons"],
                                   want["strip"]["texts"][3:], strict=True):
        x, y, w, h = entry["rect"]
        place = button.geometry()
        assert button.text() == text[0] and (place.y(), place.height()) == (y, h)
        assert abs(place.width() - w) <= BUTTON_WIDTH and abs(place.x() - x) <= 2.5, text[0]
        check_ink(pixels, [text], look.name, at=(place.x() - x, 0), extra=1)
        check_icon(pixels, entry["icon"], (place.x() - x, 0), text[0], slack=TEXT_SLACK + 0.5)
    check_grid(pixels, look, page.view, want, range(4), 8)
    check_foot(pixels, look, page, want["foot"])


def test_the_member_loads_of_a_case_are_the_boards(bridge, qtbot):
    """The load case of each row first, then its member, whose numbers keep the chevron's room at
    their right as in the app's other tables, and the loads along its axes."""
    window, look = bridge
    page, _ = table_of(window, qtbot, "LoadCases")
    want, view, model = ORACLE[look.name]["LoadCases"]["table"], page.view, page.model
    rows = [model.row_of((3, member)) for member in (8, 9, 10, 11)]
    view.scrollTo(model.index(rows[0], 0), view.ScrollHint.PositionAtTop)
    qtbot.wait(20)
    check_grid(part_of(window, page), look, view, want, rows, 1, skip=(1,))
    check_foot(part_of(window, page), look, page, want["foot"])


def test_a_load_cases_long_name_is_whole_until_its_rows_chevron_needs_the_room(bridge, qtbot):
    """"Crowd 5 kN/m²", which the board's rows have no example of: as wide as Chrome sets it in
    a row that isn't selected, and clear of the chevron in the selected one."""
    window, look = bridge
    page = window.open_table("member_loads")
    view, model = page.view, page.model
    width = laid_out_width(cell_font(look, view.columns[0]), "Crowd 5 kN/m²", look.px("fs"))
    for selected in (False, True):
        if selected:
            view.selectRow(model.row_of((2, 1)))
        qtbot.wait(20)
        rect = view.visualRect(model.index(model.row_of((2, 1)), 0))
        end = rect.right() - (18 if selected else 2)  # where the chevron starts
        left, right, *_ = ends(part_of(window, view.viewport()),
                               (rect.x() + 3, rect.y() + 2, end, rect.bottom() - 2))
        assert abs(left - rect.x() - look.px("padX")) <= TEXT_SLACK + 1 and right < end - 1
        assert selected or abs(right - left - width) <= TEXT_SLACK + 2
