"""The design data held to the DesignCode, MemberDesign, MemberDesignAisc and DesignPanels boards
(docs/design/mockups), in every look at 100 %: the ribbon's Design page, the Browser's Design row,
Properties of the design code, of a member, of several, of a steel grade and of a section, the card
and the chips over the 3D view, the stepper's strip, the Member design table and the list that a
material's Grade box opens. Each part is where Chrome lays the boards out and in the colours that
it paints (design_mockup.py, measured by design_measure.py in headless Edge, never the app's own
numbers).

The boards call three members T6, C7 and G2, which the app calls 30, 101 and 21. The card, the
chips and the strip are given the boards' own words, so that they are compared like for like; in
Properties and the table a text that names a member is held by where it starts. What the app says is
held in test_design_doc.py, test_design_tab.py and test_design_table.py.
"""

from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.app.designview import CHOSEN, LOOK, DesignView, Key
from flexus.app.editing import Choices
from flexus.app.templates import EXAMPLES
from flexus.core.model.project import MemberDesign
from flexus.gui import palette
from flexus.gui.qt.browser import RowRole
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.grouplist import GroupList
from flexus.gui.qt.look import Look

from .design_mockup import ORACLE
from .pictures import near, rgb
from .test_browser import index_of, tree_of
from .test_envelope_look import check_controls, check_ink, corners, css
from .test_loads_tab_look import (check_grid, check_icon, check_ribbon, check_row, check_sections,
                                  check_words, ends, part_of)
from .test_model_loads_look import over_view
from .test_properties_look import panel_picture
from .test_results_look import LOOKS, TEXT_SLACK, crop, picture, shown, where
from .test_tables_look import BUTTON_WIDTH

CODE = ("design", None)
#: What each board shows: its example, and what it has selected.
BOARDS = {"DesignCode": ("Footbridge 36 m", CODE),
          "MemberDesign": ("Footbridge 36 m", ("member", 30)),
          "MemberDesignAisc": ("Office frame", ("member", 21))}
#: The lengths sideways that MemberDesign has typed for the first five pieces of a top chord.
TYPED = {25: 8.50, 26: 6.33, 27: 5.45, 28: 5.01, 29: 4.79}
#: What a text begins with that says which members hold one or are to look at, whom the app calls
#: otherwise: it is held by its start.
NAMES = "Held at", "T1 to T22"
#: The room that Properties needs to show all that the DesignPanels board has without a scroll bar.
TALL = 1500


@pytest.fixture(params=LOOKS)
def look(request):
    return request.param


@pytest.fixture
def opened(qtbot, dialogs, settings, look):
    """``opened(board)``: the window in the look, on the Design tab, as ``board`` shows it."""
    window, _ = shown(qtbot, dialogs, settings, look, "Design")

    def open_board(board):
        example, picked = BOARDS[board]
        project = dict(EXAMPLES)[example]()
        if board == "MemberDesign":
            for mid, length in TYPED.items():
                project.set_member_design(mid, MemberDesign(length_z=length))
        window.session.load(project)
        if board != "DesignCode":
            window.lengths_action.trigger()
        window.select(picked)
        qtbot.wait(20)
        return window

    return open_board


def solved(window):
    """Run the buckling study, whose lengths Properties then has to take, with the lengths showing
    again after it if they were."""
    lengths = window.lengths_action.isChecked()
    [study] = [sid for sid, study in window.session.project.studies.items()
               if study.kind == "buckling"]
    window.choose_study(study)
    window.run_analysis()
    window.show_lengths(lengths)


# ---- the ribbon and the Browser ------------------------------------------------------------------

@pytest.mark.parametrize("board", ["DesignCode", "MemberDesign"])
def test_the_ribbons_design_page_is_the_boards(opened, board):
    """Its three groups; Buckling lengths is on the soft accent while they show."""
    window = opened(board)
    check_ribbon(window, window.look, "Design", ORACLE[window.look.name][board]["ribbon"])


@pytest.mark.parametrize("board", list(BOARDS))
def test_the_browsers_design_row_is_the_boards(opened, board):
    """Design, with the code's short name at the right."""
    window = opened(board)
    tree, want = tree_of(window), ORACLE[window.look.name][board]["browser"]
    pixels = part_of(window, tree.viewport())
    index = index_of(window, ("part", "Design"))
    assert index.data(RowRole).count == want["texts"][1][0]
    at = check_row(pixels, tree, index, window.look, want)
    check_words(pixels, want["texts"], window.look, at)


# ---- Properties ----------------------------------------------------------------------------------

def longer(section, start, by=16):
    """``section`` of a board with a line more, ``by`` px high, in the text that starts with
    ``start``: the app's names for the members in it are longer."""
    [y] = [text[2] + 9 for text in section["texts"] if text[0].startswith(start)]

    def lower(rect):
        return (rect[0], rect[1] + by * (rect[1] > y), *rect[2:])

    texts = [(text[0], *lower(text[1:5]), text[5] + by * (text[2] > y), *text[6:-1],
              tuple(np.add(ends, by * k * (text[2] > y)) for k, ends in enumerate(text[-1])))
             for text in section["texts"]]
    return {**section, "texts": texts, "rect": (*section["rect"][:3], section["rect"][3] + by),
            "boxes": [{**box, "rect": lower(box["rect"])} for box in section["boxes"]]}


def check_head(pixels, head, look):
    """Properties' head against the board's, which stands 4 px lower than this one, the Main and
    the LoadCases boards' own: the icon on its tile, the title, and the words under it, looked for
    clear of the tail of a "g" in the title. Those that go on with a member's name are held by
    where they start."""
    check_icon(pixels, head["icons"][0], (0, -4), "the tile's")
    for (text, x, y, w, h, *_, theirs), clear in zip(head["texts"], (0, 3), strict=True):
        box = x - 2, y - 4 + clear, x + 1.045 * w + 3, y - 3 + h
        off = ends(pixels, box) - (0, 0, -4, -4) - np.ravel(theirs)
        named = text.startswith(("Member", "Top chord", "Girder"))
        assert np.abs(off[[0, 2, 3]]).max() <= TEXT_SLACK + 1 + look.dark, (text, off)
        assert named or abs(off[1]) <= TEXT_SLACK + 1 + 0.045 * w, (text, off)


def check_properties(window, board, only=None):
    """Properties against ``board``: its sections, with each icon in them. The results, if there are
    any, and the study's settings are under them, as under those of anything else selected."""
    tops = check_sections(window, window.look, board, otherwise=NAMES, only=only,
                          more=("Results", "Results at", "Study settings"), rows=1.5)
    pixels = panel_picture(window, window.properties_panel).astype(int)
    for top, want in zip(tops, [each for each in board if only in (None, each["name"])],
                         strict=True):
        for icon in want["icons"]:
            check_icon(pixels, icon, (0, top), want["name"])


@pytest.mark.parametrize("board", list(BOARDS))
def test_properties_is_the_boards(opened, qtbot, board):
    """Of the design code, its factors, its methods and what is ready to check; of a member, its
    lengths about each axis, what holds it there, and its strength."""
    window = opened(board)
    window.resize(window.width(), TALL)
    if board == "MemberDesign":
        solved(window)
        window.select(BOARDS[board][1])
    qtbot.wait(20)
    [head, *sections] = ORACLE[window.look.name][board]["properties"]
    if board == "MemberDesignAisc" and window.look.name != "drafting":
        # "(members 20 to 22)", where the board has "(G1 to G3)", and so a line more
        sections = [longer(each, "Held at nodes 2 and 4") if each["name"] == "Design" else each
                    for each in sections]
    check_head(panel_picture(window, window.properties_panel).astype(int), head, window.look)
    check_properties(window, sections)


@pytest.mark.parametrize("panel, picked", [
    ("A steel grade", ("material", "S355")),
    ("Several members at once", ("many", tuple(("member", mid) for mid in range(25, 47)))),
    ("A beam", ("member", 101)),
    ("A section", ("section", "CHS 168.3x8")),
    ("The US code", CODE)])
def test_properties_of_the_other_things_are_the_boards(opened, qtbot, panel, picked):
    """The strengths of a steel grade by thickness; 22 members, with what their fields have in
    common; a beam, which can buckle sideways and twist; how a section is made, which says what
    curve it buckles on; and the resistance factors of the US code."""
    window = opened("DesignCode" if panel != "The US code" else "MemberDesignAisc")
    window.resize(window.width(), TALL)
    if panel == "Several members at once":
        solved(window)
    window.select(picked)
    want = ORACLE[window.look.name]["DesignPanels"][panel]["sections"]
    # The board has each panel in a card, 2 px narrower than it is in the looks that have none.
    browser, middle, properties = window.main.sizes()
    over = properties - want[0]["rect"][2] - 2 * (window.look.name in ("daylight", "midnight"))
    window.main.setSizes([browser, middle + over, properties - over])
    qtbot.wait(20)
    # Of a section, and of several members, the board has only some of what the app says over it.
    check_properties(window, want,
                     only="Design" if panel in ("A section", "Several members at once") else None)


# ---- over the 3D view ----------------------------------------------------------------------------

#: What the boards' cards and chips say of the member that is selected, by their own name for it:
#: the card's line on its half wave sideways, and the first chip.
WAVES = {"MemberDesign": ("T6", Key("Sideways, about z: nothing holds it", LOOK, dashed=True),
                          "T6 · 3.00 m"),
         "MemberDesignAisc": ("G2", Key("Sideways, about z", CHOSEN, dashed=True),
                              "G2 · 30.00 ft up and down")}


def drawn_in(pixels, box, colour, slack=12):
    """Where in ``box`` (x0, y0, x1, y1) of ``pixels`` there is ``colour``: (x, y, w, h)."""
    x0, y0, x1, y1 = (round(v) for v in box)
    there = np.abs(pixels[y0:y1, x0:x1] - css(colour)).max(axis=2) <= slack
    rows, columns = np.flatnonzero(there.any(axis=1)), np.flatnonzero(there.any(axis=0))
    assert len(rows), (box, colour)
    return (x0 + int(columns[0]), y0 + int(rows[0]), int(columns[-1] - columns[0]) + 1,
            int(rows[-1] - rows[0]) + 1)


@pytest.mark.parametrize("board", list(BOARDS))
def test_the_card_over_the_view_is_the_boards(opened, qtbot, board):
    """Its title and its lines: how many members are ready to check, and to look at, after a bar in
    the colour that they are drawn in, which for the first is the blue of all the app's lines, where
    the board draws the model in grey; or which half wave is which, after a piece of its line, whole
    or dashed, in the colour of what is to look at where nothing holds the member."""
    window = opened(board)
    look, view, card = window.look, window.view, window.view.design_card
    want = ORACLE[look.name][board]["card"]
    assert card.isVisible() and not (view.loads_card.isVisible() or view.card.isVisible())
    if board in WAVES:
        name, sideways, _ = WAVES[board]
        card.say(DesignView(f"Buckling lengths · {name}",
                            (Key("Up and down, about y", CHOSEN), sideways)), card.members)
        qtbot.wait(20)
    assert card.geometry().getRect() == corners(want["rect"])
    x, y, w, h = corners(want["rect"])
    pixels = crop(picture(window), window, *where(window, view), x + w + 4, y + h + 4)
    assert near(tuple(pixels[y + 4, x + 4]), over_view(want["bg"], look.name, y + 4,
                                                       view.height()), 4)
    assert near(tuple(pixels[y, x + 40]), css(want["bc"]), 6)
    check_ink(pixels, want["texts"], look.name)
    lines = "rgb({}, {}, {})".format(*QColor(palette.MEMBER).getRgb()[:3])
    for k, bar in enumerate(want["bars"]):
        left, top, wide, high = corners(bar["rect"])
        found = drawn_in(pixels, (left - 3, top - 3, left + wide + 3, top + high + 3),
                         bar["bg"] if k else lines)
        assert found == (left, top, wide, high)
    for (left, top, *_), (colour, _, dashes) in want["lines"]:
        line, ground = pixels[round(top) + 4, round(left) + 1:], pixels[round(top) + 1, round(left)]
        for k in range(24):  # a px of a dash, 6 px long, of a gap, 3.5 px, or partly of both
            at = k % 9.5
            if dashes == "none" or at <= 5:
                assert near(tuple(line[k]), css(colour), 12), k
            elif 6 <= at <= 8.5:
                assert near(tuple(line[k]), tuple(ground), 12), k


@pytest.mark.parametrize("board", list(WAVES))
def test_the_chips_on_the_half_waves_are_the_boards(opened, qtbot, monkeypatch, board):
    """A chip on each of the member's two half waves, with its length, in the wave's colour, at the
    end of a stem from its crest: over the wave up and down, under the one sideways. The stems are
    all as long as the MemberDesign board has them; MemberDesignAisc's are shorter."""
    window = opened(board)
    look, view = window.look, window.view
    up, sideways = view._design.waves
    crests = np.array([wave.curve[wave.at] for wave in (up, sideways)])
    # The stand-in for the 3D view has the member near its edge: it is put in the middle here.
    project = view.viewport.project
    move = np.divide(view.size().toTuple(), 2) - project(crests)[0].mean(axis=0)
    monkeypatch.setattr(view.viewport, "project",
                        lambda points: (project(points)[0] + move, project(points)[1]))
    name = WAVES[board][0]  # which the member's own tag need not say too
    monkeypatch.setattr("flexus.app.designview.MEMBER", name)
    view._design = replace(view._design, waves=(replace(up, chip=WAVES[board][2]), sideways))
    view.viewport.rendered.emit()  # which places the chips
    qtbot.wait(20)
    assert view.tag.isHidden()
    pixels = crop(picture(window), window, *where(window, view), *view.size().toTuple())
    xy, _ = view.viewport.project(crests)
    origin = view.viewport.widget.mapTo(view, QPoint(0, 0)).toTuple()
    for chip, crest, want in zip(view.length_chips, xy + origin,
                                 ORACLE[look.name][board]["chips"], strict=True):
        assert chip.isVisible() and chip.text == want["texts"][0][0]
        (_, _, stem, _), colour = want["stem"]
        over = chip.side == "up"
        assert over == (want["chip"]["rect"][1] < 0)
        x, y, w, h = want["chip"]["rect"]
        y = -46 if over else 26  # after a stem of 26 px
        left, top = crest + (x, y)
        found = drawn_in(pixels, (left - 3, top - 3, left + w + 3, top + h + 3),
                         want["chip"]["bg"], 3)
        assert np.abs(np.subtract(found[:1] + found[2:3], (left, w))).max() <= 1.01
        middle = round(crest[1] + (-13 if over else 13))
        row = pixels[middle, round(crest[0]) - 6:round(crest[0]) + 7]
        inside = [k for k, px in enumerate(row) if near(tuple(px), css(colour), 12)]
        assert len(inside) == stem == inside[-1] - inside[0] + 1 and abs(inside[0] - 5) <= 1
        # The stem runs from the crest to the chip, whose other edge is as far off as the board's.
        far = found[1] if over else found[1] + found[3]
        assert abs(far - (top if over else top + h)) <= 1.01
        down = y - want["chip"]["rect"][1]
        check_ink(pixels, want["texts"], look.name, crest + (0, down), extra=1)


@pytest.mark.parametrize("board", list(BOARDS))
def test_the_strip_through_the_members_to_look_at_is_the_boards(opened, qtbot, board):
    """"22 members to look at" at its first step, all of them, with Previous off; "To look at 1 / 17
    · T6" after a track in the accent as far as its thumb; and with none left, "All 56 members are
    ready to check" after a tick and a bare track, with its controls off."""
    window = opened(board)
    look, stepper = window.look, window.stepper
    want = ORACLE[look.name][board]["strip"]
    if board == "MemberDesign":
        stepper.show_members(17, ("17", "members to look at"), 0, "T6")
        qtbot.wait(20)
    assert (0, 0, *stepper.size().toTuple()) == want["rect"]
    pixels = crop(picture(window), window, *where(window, stepper), stepper.width(),
                  stepper.height())
    check_controls(stepper, pixels, {name.replace("member to look ats", "members to look at"): each
                                     for name, each in want["buttons"].items()})
    check_ink(pixels, want["texts"], look.name)
    on = [each["opacity"] == "1" for each in want["buttons"].values()]
    for icon in [icon for icon, there in zip(want["icons"], [*on, True], strict=False) if there]:
        check_icon(pixels, icon)
    track, *done = want["bars"]
    x, y, w, h = corners(track["rect"])
    left, top, wide, high = drawn_in(pixels, (x - 3, y - 3, x + w + 4, y + h + 3), track["bg"], 3)
    assert (top, high) == (y, h) and abs(left + wide - x - w) <= TEXT_SLACK + 1
    assert [bar["rect"][0] for bar in done] == [x] * len(done) and bool(want["thumb"]) == any(on)
    if not any(on):
        assert abs(left - x) <= 1
    for bar in done:
        middle = tuple(pixels[y + h // 2, x + round(bar["rect"][2] / 2)])
        assert near(middle, css(bar["bg"]), 3)
    for thumb in want["thumb"]:
        x, y, w, h = corners(thumb["rect"])
        ring = drawn_in(pixels, (x + w // 2, y - 3, x + w + 3, y + h + 3), thumb["bc"], 40)
        assert abs(ring[0] + ring[2] - x - w) <= TEXT_SLACK
        assert abs(ring[1] - y) <= 1 and abs(ring[3] - h) <= 1
        assert near(tuple(pixels[y + h // 2, x + w // 2]), css(thumb["bg"]), 3)


# ---- the Member design table ---------------------------------------------------------------------

@pytest.mark.parametrize("board, first", [("MemberDesign", 24), ("MemberDesignAisc", 17)])
def test_the_member_design_table_is_the_boards(opened, qtbot, board, first):
    """The line over the grid, with To look at while there are members to look at, and the two
    buttons, half as strong while there is nothing for them to do; the line of headings over their
    columns; the headings; the rows, worked-out values faint, typed ones in the text's colour, one
    to look at in the warning's with its sign; and the line under the grid."""
    window = opened(board)
    look, page = window.look, window.open_table("member_design")
    view, model, want = page.view, page.model, ORACLE[look.name][board]["table"]
    view.scrollTo(model.index(model.row_of(first), 0), view.ScrollHint.PositionAtTop)
    qtbot.wait(20)
    pixels = part_of(window, page)
    check_strip(pixels, page.strip, look, want["bar"])
    check_over(pixels, view, look, want["over"])
    rows = [model.row_of(first + k) for k in range(len(want["rows"]))]
    check_grid(pixels, look, view, want, rows, 8, skip=(0,), over=want["over"]["rect"][3])
    foot = want["foot"]
    at = 0, page.height() - foot["rect"][3]
    assert page.foot.geometry().getRect() == (*at, *foot["rect"][2:])
    check_ink(pixels, foot["texts"], look.name, at, extra=1)


def check_strip(pixels, strip, look, want):
    """The line over the grid: the count, its (i), the filter, To look at, and the two buttons."""
    assert (0, 0, *strip.size().toTuple()) == want["rect"]
    counts = [text for text in want["texts"] if text[1] < want["filter"]["rect"][0]]
    check_ink(pixels, counts, look.name)
    info, *buttons = want["buttons"]
    parts = [(strip.info, info), (strip.filter, want["filter"])]
    if len(buttons) == 3:
        parts.append((strip.marked, buttons.pop(0)))
    assert strip.marked.isVisible() == (len(parts) == 3)
    for widget, entry in [*parts, *zip(strip.buttons, buttons, strict=True)]:
        x, y, w, h = entry["rect"]
        place = widget.geometry()
        assert (place.y(), place.height()) == (y, h)
        assert abs(place.width() - w) <= BUTTON_WIDTH and abs(place.x() - x) <= 2.5
        at = place.x() - x, 0
        shown = 1.0 if widget.isEnabled() else 0.5
        words = [text for text in want["texts"] if x < text[1] < x + w]
        check_ink(pixels, words, look.name, at, extra=1)
        [icon] = [icon for icon in want["icons"] if x < icon[0][0] < x + w][:1]
        ground = pixels[y + 3, place.x() + place.width() // 2]
        colour = np.multiply(css(icon[1]), shown) + ground * (1 - shown)
        check_icon(pixels, icon, at, colour=tuple(colour), slack=TEXT_SLACK + 0.5)


def check_over(pixels, view, look, want):
    """The headings over several columns: each in the middle over them, over a line across them."""
    header, down = view.horizontalHeader(), view.y()
    groups = header.over()
    assert header.over_height() == want["rect"][3]
    for (_, first, last), text, line in zip(groups, want["texts"], want["rules"], strict=True):
        (x, y, w, _), colour = line
        left = header.sectionPosition(first) + 6
        width = header.sectionPosition(last) + header.sectionSize(last) - 6 - left
        assert abs(left - x) <= 8 and abs(left + width - x - w) <= 8
        move = left + width / 2 - x - w / 2
        check_ink(pixels, [text], look.name, (move, down), extra=1)
        across = drawn_in(pixels, (left - 4, down + y - 2, left + width + 4, down + y + 3), colour,
                          3)
        assert across == (left, down + y, width, 1)


# ---- the list of grades --------------------------------------------------------------------------

def test_the_list_of_grades_is_the_boards(qtbot, look):
    """Under its box and as wide as its row: a small heavy heading for each standard, with the unit
    at its right, and under it each grade with its strengths, the choice made on the soft accent
    and heavier. The DesignPanels board shows a few of each, which are what is given here."""
    want = ORACLE[look]["DesignPanels"]["A new material"]["list"]
    groups = []
    for head in want["heads"]:
        x, y, w, h = head["rect"]
        below = [other["rect"][1] for other in want["heads"] if other["rect"][1] > y]
        items = [option for option in want["options"]
                 if y < option["rect"][1] < min(below, default=1000)]
        title, unit = (text[0] for text in head["texts"])
        groups.append(Choices(title, unit, tuple((option["texts"][0][0],) * 2
                                                 + (option["texts"][1][0],) for option in items)))
    holder = QWidget()
    qtbot.addWidget(holder)
    row, x = QWidget(holder), -want["under"][0]
    box = QWidget(row)
    screen = holder.screen().availableGeometry()
    high = Look(look).px("ctrlH")
    holder.setGeometry(screen.left() + 20, screen.top() + 20, 400, 100)
    row.setGeometry(10, 0, round(want["rect"][2]), high)
    box.setGeometry(round(x), 0, 180, high)
    holder.show()
    shown_list = GroupList(groups, "S355", "Grade", holder)
    restyle_all(shown_list, Look(look))
    shown_list.open_under(box, row)
    qtbot.wait(20)
    assert shown_list.width() == want["rect"][2] == want["under"][2]
    assert shown_list.y() - box.mapToGlobal(QPoint(0, 0)).y() == round(want["under"][1])
    assert shown_list.sizeHint().height() == want["rect"][3]
    pixels = rgb(shown_list.grab().toImage()).astype(int)
    shown_list.close()
    assert near(tuple(pixels[30, 0]), css(want["bc"]), 3)
    high = pixels.shape[0]
    for entry in [*want["heads"], *want["options"]]:
        x, y, w, h = corners(entry["rect"])
        if y + h > high:  # a list longer than the screen scrolls
            continue
        soft = "rgba" not in entry["bg"]
        assert near(tuple(pixels[y + 2, x + w // 2]), css(entry["bg"] if soft else want["bg"]), 3)
        check_words(pixels, entry["texts"], Look(look))


def test_the_form_for_a_new_material_is_as_high_as_the_boards(opened, qtbot, look):
    """Its name, its grade, and the three numbers of the steel."""
    window = opened("DesignCode")
    window.add_part("material")
    qtbot.wait(20)
    [want] = ORACLE[look]["DesignPanels"]["A new material"]["sections"]
    panel = window.properties_panel
    views = panel.body.sections
    assert views[0].section.title == want["name"]
    foot = views[0].rows[4].box.geometry().bottom() + 1 + 16 - views[0].rule.y() - 1
    assert abs(foot - want["rect"][3]) <= 1
