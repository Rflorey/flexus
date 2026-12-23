"""The Properties panel held to the mockups (docs/design/mockups/Main.dc.html,
Dynamics.dc.html and Multibody.dc.html), in every look: the panel given each mockup's own
content (properties_docs.py), at the mockups' size, with every head, rule, heading, row and
box where Chrome puts it (properties_mockup.py, measured in headless Edge, never the app's
own numbers); the boxes, rules and tile in the colours the looks paint, the picture against
the mockup's reference but for the glyphs, each text's ink where the mockup's is; a new look
laid out at once; and the panel's own behaviour measured the same way, folded.

Qt's glyphs differ from Chrome's, so text is held to the reference only by where its ink
starts and ends, within TEXT_SLACK: off Windows, text antialiases with coloured fringes,
lands between pixels and FreeType rounds its ascent its own way, so two px more. Never is
text compared pixel for pixel.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QWidget

from flexus.gui import themes
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import Card, restyle_all
from flexus.gui.qt.look import Look
from flexus.gui.qt.properties import mixed_line
from flexus.gui.qt.window import PROPERTIES_WIDTH, MainWindow

from . import properties_docs as docs
from .null_viewport import NullViewport
from .pictures import NEAR, apart, near, on_screen, rgb
from .properties_mockup import BODY

WIDTH, HEIGHT = 1440, 900  # the mockups' window
#: A text's ink may start or end a px away from where Chrome's does: Qt hints glyphs differently,
#: and off Windows lighter, the glyphs land between pixels and FreeType rounds the ascent its
#: own way, so some rows' words sit 3 px from Chrome's: three. In Drafting a px more: Qt
#: sets IBM Plex at 13 px where Chrome sets it at 12.5, 4 % wider.
TEXT_SLACK = 1 if sys.platform == "win32" else 3
COMBOS = [(screen, look) for screen in docs.DOCS for look in themes.NAMES]


def drawn(qtbot, dialogs, settings, screen, name, fold=()):
    """The window in the look ``name`` at the mockups' size, its Properties given the mockup
    ``screen``'s content, ``fold`` the keys of the sections folded; the window, the panel,
    and the picture of the panel as an array, which starts at the panel's top-left."""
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
    qtbot.waitUntil(lambda: window.properties.width() == PROPERTIES_WIDTH, timeout=1000)
    panel = window.properties_panel
    panel.show_doc(docs.DOCS[screen]())
    for key in fold:
        panel.section(key).heading.setChecked(False)
    qtbot.wait(20)
    return window, panel, look


def panel_picture(window, panel):
    corner = panel.mapTo(window, QPoint(0, 0))
    image = rgb(on_screen(window))
    return image[corner.y():corner.y() + panel.height(), corner.x():corner.x() + panel.width()]


def reference_of(screen, name):
    """The mockup's picture of the panel (properties_reference/), as Edge draws the page the
    oracle was measured on, with the fonts the app bundles: from the panel's top-left."""
    path = Path(__file__).parent / "properties_reference" / f"{screen.lower()}-{name}.png"
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def oracle(screen, name):
    return BODY[(screen, name)]


def rect_of(widget, panel):
    """``widget``'s box in the panel's body, in px: (x, y, width, height)."""
    corner = widget.mapTo(panel.body, QPoint(0, 0))
    return corner.x(), corner.y(), widget.width(), widget.height()


def pairs(screen, name, panel):
    """(oracle section, the panel's SectionView, rows held to it) for each section of the
    mockup the Doc stands for."""
    found = []
    for section in oracle(screen, name)["sections"]:
        held = docs.COMPARED[screen].get(section["name"])
        if held is None:
            continue
        view = panel.section(docs.KEYS[section["name"]])
        assert view is not None, section["name"]
        found.append((section, view, held))
    return found


#: Where Qt sets a text wider than Chrome does, so that it wraps where Chrome's just fits, the
#: px a row is taller for it: IBM Plex Sans at 12.5 px is 4 % wider in Qt ("Newton–Raphson" is
#: 104.0 px there, 100.1 in Chrome), and Drafting's Solver value, 178.4 px of 178.7, wraps.
TALLER = {("Main", "drafting", "Solver"): 18}


def level_rows(screen, name, view, held):
    """How many of the first ``held`` rows of ``view`` are laid on the mockup's with no shift:
    those before the first that TALLER says is taller in Qt."""
    for index, row in enumerate(view.rows[:held]):
        if (screen, name, row.line.label) in TALLER:
            return index
    return held


# ---- where everything is -----------------------------------------------------------------------

@pytest.mark.parametrize(("screen", "name"), COMBOS)
def test_the_head_rules_headings_and_rows_are_where_the_mockup_puts_them(
        qtbot, dialogs, settings, screen, name):
    """The head's tile 32 px, the title and subtitle in lines of 20 and 16, 6 px down; each
    section 1 px under its rule, its heading 16 px in, its rows 8 px apart, a table's 6 px
    under its heading (a px more for Drafting's qualified one), Study settings' header 8
    px down: every box of each at the px Chrome puts it, relative to its section, since the
    Doc leaves some of a mockup's rows out."""
    window, panel, look = drawn(qtbot, dialogs, settings, screen, name,
                                fold=("settings",) if screen == "Multibody" else ())
    want = oracle(screen, name)
    assert panel.body.width() == want["head"]["rect"][2]
    assert rect_of(panel.tile, panel)[:2] == want["head"]["tile"][:2]
    assert rect_of(panel.tile, panel)[2:] == want["head"]["tile"][2:]
    title, subtitle = want["head"]["lines"]
    assert rect_of(panel.title, panel)[:2] == tuple(round(v) for v in title[:2])
    assert rect_of(panel.title, panel)[3] == title[3]
    assert rect_of(panel.subtitle, panel)[:2] == tuple(round(v) for v in subtitle[:2])
    assert rect_of(panel.body.sections[0].rule, panel)[1] == want["rules"][0]
    for section, view, held in pairs(screen, name, panel):
        top = rect_of(view.rule, panel)[1]
        assert top + 1 == section["rect"][1] or section is not want["sections"][0]  # the first
        if section["heading"]:
            x, y, w, h = section["heading"][0]
            hx, hy, hw, hh = rect_of(view.heading, panel)
            assert hy - top == y - section["rect"][1] + 1, (section["name"], "heading")
            assert hh == h and hx == 0 and hw == panel.body.width()
        if section["header"]:
            x, y, w, h = section["header"]["rect"]
            hx, hy, hw, hh = rect_of(view.heading, panel)
            assert (hx, hy - top, hh) == (x, y - section["rect"][1] + 1, h)
            edit = section["header"]["buttons"][1][0]
            ex, ey, ew, eh = rect_of(panel.edit, panel)
            assert (ex + ew, ey - top, eh) == (round(edit[0] + edit[2]), edit[1] - section[
                "rect"][1] + 1, edit[3])
        drift = 0
        for row, oracle_row in zip(view.rows[:held], section["rows"][:held], strict=False):
            rx, ry, rw, rh = rect_of(row.box, panel)
            ox, oy, ow, oh = oracle_row["rect"]
            extra = TALLER.get((screen, name, row.line.label), 0)
            assert (rx, ry - top, rw, rh) == (
                round(ox), round(oy - section["rect"][1] + 1) + drift, round(ow),
                round(oh) + extra), (section["name"], row.line)
            drift += extra


@pytest.mark.parametrize("name", themes.NAMES)
def test_the_folded_settings_stand_as_the_mockups_say_it_in_a_line(
        qtbot, dialogs, settings, name):
    """Multibody's Study settings folded: its header, then what it says in a line, 18 px
    lines of the small muted text, 16 px of room under them."""
    screen = "Multibody"
    window, panel, look = drawn(qtbot, dialogs, settings, screen, name, fold=("settings",))
    section = oracle(screen, name)["sections"][-1]
    view = panel.section("settings")
    assert not view.heading.isChecked() and view.summary.box.isVisible()
    top = rect_of(view.rule, panel)[1]
    assert rect_of(view.summary.box, panel)[1] - top == section["rows"][0]["rect"][1] - section[
        "rect"][1] + 1
    assert rect_of(view.summary.box, panel)[3] == section["rows"][0]["rect"][3]
    assert panel.body.height() == top + 1 + section["rect"][3]


@pytest.mark.parametrize("name", themes.NAMES)
def test_a_mono_value_makes_its_settings_row_a_px_taller_as_the_looks_mono_font_does(name):
    """Main's Study settings: "Increments" and "Tolerance" are 27 px high in Daylight,
    Graphite and Midnight, whose JetBrains Mono reaches a px lower than Inter, and 26 in
    Drafting."""
    look = Look(name)
    settings = next(s for s in oracle("Main", name)["sections"] if s["name"] == "Study settings")
    heights = {row["texts"][0][0]: row["rect"][3] for row in settings["rows"]}
    assert heights["Increments"] == 8 + mixed_line(look) == heights["Tolerance"]
    assert heights["Material"] == 26


# ---- what is painted ---------------------------------------------------------------------------

def mask_texts(shape, section_texts, origin_y=0):
    """True where nothing is a text of ``section_texts`` (the oracle's, in the panel's px):
    each text's box a few px wider each way, for Qt's wider glyphs."""
    keep = np.ones(shape, bool)
    for text in section_texts:
        _, x, y, w, h = text[:5]
        keep[max(0, int(y) - 3 - origin_y):int(y + h) + 4 - origin_y,
             max(0, int(x) - 4):int(x + w) + 8] = False
    return keep


def texts_of(section):
    out = []
    if section["heading"]:
        out += list(section["heading"][1])
    if section["header"]:
        out += list(section["header"]["texts"])
    for row in section["rows"]:
        out += list(row["texts"])
        for _tag, (x, y, w, h), *_ in row["boxes"]:
            out.append(("box", x + 1, y + 1, w - 2, h - 2))  # the select's own text
    return out


@pytest.mark.parametrize(("screen", "name"), COMBOS)
def test_the_picture_matches_the_mockups_but_for_the_glyphs(
        qtbot, dialogs, settings, screen, name):
    """Each section, row by row from its rule, against the mockup's reference picture, its
    texts masked in both: within 4 levels a channel on average, and the same with the head
    and the rule over each section."""
    window, panel, look = drawn(qtbot, dialogs, settings, screen, name,
                                fold=("settings",) if screen == "Multibody" else ())
    want = oracle(screen, name)
    app = panel_picture(window, panel).astype(int)
    reference = reference_of(screen, name)
    width = want["head"]["rect"][2]
    # The head: tile, rule and all, texts masked.
    head_h = want["head"]["rect"][3] + 1
    head_texts = want["head"]["texts"]
    keep = mask_texts((head_h, width), head_texts)
    keep[8:40, 16:48] = keep[8:40, 16:48] & False  # the tile's icon, which differs by size
    keep[8:40, 12:52] = False
    level = float(np.abs(app[:head_h, :width] - reference[:head_h, :width])[keep].mean())
    print(f"{screen} {name}: head {level:.2f}")
    assert level <= 4, ("head", level)
    for section, view, held in pairs(screen, name, panel):
        top = rect_of(view.rule, panel)[1]
        ref_top = section["rect"][1] - 1
        held = level_rows(screen, name, view, held)
        rows = section["rows"][:held]
        last = max((r["rect"][1] + r["rect"][3] for r in rows), default=section["rect"][1] + 1)
        if section["header"]:
            last = max(last, section["header"]["rect"][1] + section["header"]["rect"][3])
        elif not rows and section["heading"]:
            last = section["heading"][0][1] + section["heading"][0][3]
        height = last - ref_top + 1
        texts = [(t[0], t[1], t[2] - ref_top, t[3], t[4]) for t in texts_of(section)]
        keep = mask_texts((height, width), texts)
        # The chevron a heading shows when folded, drawn by the app, and the icons.
        part = np.abs(app[top:top + height, :width] - reference[ref_top:ref_top + height,
                                                                :width]).max(axis=2)
        # The icon of the Edit button and chevron: 14 px glyphs at the rows' places.
        for glyph in _glyphs(section, ref_top):
            x, y, w, h = glyph
            keep[y:y + h, x:x + w] = False
        level = float(part[keep].mean())
        print(f"{screen} {name}: {section['name']} {level:.2f}")
        assert level <= 4, (section["name"], level)


def _glyphs(section, ref_top):
    """The icons of a section: the chevron and Edit's, as (x, y, w, h) in its crop."""
    out = []
    header = section["header"]
    if header:
        for (x, y, w, h), _ in header["buttons"]:
            out.append((int(x) - 1, int(y - ref_top) - 1, int(w) + 2, int(h) + 2))
    return out


def ink(pixels, box, behind=None, threshold=48):
    """Which pixels of ``box`` (x0, y0, x1, y1) are drawn on: those far from the commonest
    colour in it, or from ``behind``."""
    x0, y0, x1, y1 = box
    part = pixels[y0:y1, x0:x1]
    if behind is None:
        colours, counts = np.unique(part.reshape(-1, 3), axis=0, return_counts=True)
        behind = colours[counts.argmax()]
    return np.abs(part - np.array(behind)).max(axis=2) > threshold


def extent(flags):
    """((first, last) column, (first, last) row) of True in ``flags``, or None."""
    rows, columns = np.flatnonzero(flags.any(axis=1)), np.flatnonzero(flags.any(axis=0))
    if not len(rows):
        return None
    return (int(columns[0]), int(columns[-1])), (int(rows[0]), int(rows[-1]))


@pytest.mark.parametrize(("screen", "name"), COMBOS)
def test_each_texts_ink_is_where_the_mockups_is(qtbot, dialogs, settings, screen, name):
    """Each text of the rows held to the mockup, in a box 1 px wider and higher each way: the
    ink's first and last column and its top and bottom row, within TEXT_SLACK of the
    reference's, for the texts that are in one place by their left edge (names, values of the
    stack, wrapped lines) or their right (the results' values)."""
    window, panel, look = drawn(qtbot, dialogs, settings, screen, name,
                                fold=("settings",) if screen == "Multibody" else ())
    app = panel_picture(window, panel).astype(int)
    reference = reference_of(screen, name)
    checked = 0
    for section, view, held in pairs(screen, name, panel):
        top = rect_of(view.rule, panel)[1]
        ref_top = section["rect"][1] - 1
        held = level_rows(screen, name, view, held)
        for row, oracle_row in zip(view.rows[:held], section["rows"][:held], strict=False):
            if not row.line.values or not row.line.values[0] and row.line.kind == "plain":
                continue  # a row that stands in for the mockup's chips and inputs
            for text, x, y, w, h, *_ in oracle_row["texts"]:
                dy = top - ref_top
                if len(text) < 2 and text in "xyz":  # a subscript: held on all four sides
                    box = (int(x), int(y) - 1, int(x + w) + 2, int(y + h) + 2)
                    in_app = extent(ink(app, (box[0], box[1] + dy, box[2], box[3] + dy)))
                    in_ref = extent(ink(reference, box))
                    assert in_app and in_ref, (section["name"], text)
                    for axis in (0, 1):
                        for side in (0, 1):
                            assert abs(in_app[axis][side] - in_ref[axis][side]) <= 1, (
                                screen, name, text, in_app, in_ref)
                    continue
                base = len(text) < 2 and text in "MVFur"  # a letter with a subscript after it
                dy = top - ref_top
                box = (max(0, int(x) - 2), int(y) - 1, int(x + w) + 3, int(y + h) + 2)
                in_app = extent(ink(app, (box[0], box[1] + dy, box[2], box[3] + dy)))
                in_ref = extent(ink(reference, box))
                assert in_app and in_ref, (section["name"], text)
                if base:  # held by where it starts, which an indent moves
                    assert abs(in_app[0][0] - in_ref[0][0]) <= TEXT_SLACK + (
                        1 if name == "drafting" else 0), (
                        screen, name, text, in_app, in_ref)
                    continue
                # A text that ends where its place does (a result's value at the end of its
                # column, a unit at the row's end) is held by its right edge, else its left.
                ox, oy, ow, oh = oracle_row["rect"]
                ends = (ox + ow, ox + 0.57 * ow)
                edge = 1 if any(abs(x + w - end) < 1.5 for end in ends) else 0
                slack = TEXT_SLACK + (1 if name == "drafting" else 0)
                assert abs(in_app[0][edge] - in_ref[0][edge]) <= slack, (
                    screen, name, section["name"], text, in_app, in_ref)
                for side in (0, 1):
                    assert abs(in_app[1][side] - in_ref[1][side]) <= slack, (
                        screen, name, section["name"], text, "rows", in_app, in_ref)
                checked += 1
    assert checked >= 3


# ---- the colours -------------------------------------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_boxes_rules_and_the_tile_are_painted_in_the_looks_colours(
        qtbot, dialogs, settings, name):
    """Main's Definition: each box's field colour inside and its border colour on its edge,
    a rule's border colour, the tile's soft accent, and the panel's own background, where
    no box is, the card's: read from the picture, against what the reference shows."""
    window, panel, look = drawn(qtbot, dialogs, settings, "Main", name)
    want = oracle("Main", name)
    app = panel_picture(window, panel)
    reference = reference_of("Main", name)
    section = panel.section("definition")
    top = rect_of(section.rule, panel)[1]
    oracle_section = want["sections"][0]

    def colour(picture, x, y):
        return tuple(int(v) for v in picture[round(y), round(x)])

    for oracle_row in oracle_section["rows"]:
        for _tag, (x, y, w, h), *_ in oracle_row["boxes"]:
            dy = top - (oracle_section["rect"][1] - 1)
            for px, py in ((x + 6, y + 3), (x + w - 6, y + h - 4)):  # inside, off the text
                assert near(colour(app, px, py + dy), colour(reference, px, py),
                            NEAR + 1), (name, "field", px, py)
            for px, py in ((x + w / 2, y), (x + w / 2, y + h - 1), (x, y + h / 2),
                           (x + w - 1, y + h / 2)):  # the border, on each side
                assert near(colour(app, px, py + dy), colour(reference, px, py),
                            NEAR + 3), (name, "border", px, py)
    for section, view, _ in pairs("Main", name, panel):
        y, ref_y = rect_of(view.rule, panel)[1], section["rect"][1] - 1
        assert near(colour(app, 150, y), colour(reference, 150, ref_y), NEAR), (name, "rule", y)
        assert near(colour(app, 150, y), look.color("border"), NEAR + 2)
    x, y, w, h = want["head"]["tile"]
    assert near(colour(app, x + w // 2, y + 2), look.color("accentSoft"), NEAR + 1)
    assert near(colour(app, x + w // 2, y + 2), colour(reference, x + w // 2, y + 2), NEAR + 1)


@pytest.mark.parametrize("name", themes.NAMES)
def test_a_fields_box_has_the_looks_corners_and_height(qtbot, dialogs, settings, name):
    """The mockups' selects: ctrlH high, the look's corner radius r (the corner's own pixel
    is the card's, not the field's), a border of 1 px."""
    window, panel, look = drawn(qtbot, dialogs, settings, "Main", name)
    row = panel.section("definition").rows[0]
    box = next(c for c in row.cells if c.__class__.__name__ == "FieldBox")
    assert box.height() == round(look.px("ctrlH"))
    bx, by, bw, bh = rect_of(box, panel)
    app = panel_picture(window, panel)

    def colour(x, y):
        return tuple(int(v) for v in app[y, x])

    behind = colour(bx + bw // 2, by - 2)
    if look.px("r") >= 3:  # a rounded corner leaves the card's colour in its corner pixel
        assert apart(colour(bx, by), behind) <= NEAR + 1, (name, colour(bx, by), behind)
    assert apart(colour(bx + bw // 2, by), colour(bx, by + bh // 2)) <= NEAR + 3  # one border


# ---- the look changes --------------------------------------------------------------------------

def test_a_new_look_lays_the_panel_out_at_once(qtbot, dialogs, settings):
    """Daylight to Drafting: the rows are re-made in its fonts and sizes, as tall as the
    oracle's (ctrlH 26 against 30) without anything laying the panel out again."""
    window, panel, look = drawn(qtbot, dialogs, settings, "Main", "daylight")
    before = rect_of(panel.section("definition").rows[0].box, panel)[3]
    window.look_actions["drafting"].trigger()
    qtbot.waitUntil(lambda: rect_of(panel.section("definition").rows[0].box, panel)[3] != before,
                    timeout=1000)
    want = oracle("Main", "drafting")
    qtbot.waitUntil(lambda: panel.body.width() == want["head"]["rect"][2], timeout=1000)
    rows = panel.section("definition").rows
    assert [rect_of(row.box, panel)[1:] [:1][0] for row in rows] == [
        round(row["rect"][1]) for row in want["sections"][0]["rows"]]
    assert rect_of(rows[0].box, panel)[3] == want["sections"][0]["rows"][0]["rect"][3] == 26


@pytest.mark.parametrize("name", themes.NAMES)
def test_a_card_has_a_border_only_in_a_look_that_gives_it_one(qtbot, name):
    """A card's edge is a border only in a look whose cards have one (Daylight, Midnight); in
    Drafting and Graphite, whose cards have none, it is the card's own fill, as the mockups
    draw them."""
    look = Look(name)
    holder = QWidget()
    qtbot.addWidget(holder)
    holder.resize(120, 140)
    card = Card("card", parent=holder)
    card.setGeometry(10, 10, 80, 100)
    restyle_all(holder, look)
    image = card.grab().toImage()
    middle = image.height() // 2

    def colour(x):
        c = image.pixelColor(x, middle)
        return c.red(), c.green(), c.blue(), c.alpha()

    if look.px("cardBw") > 0:
        assert colour(0) != colour(6), name
    else:
        assert colour(0) == colour(6), name


@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_rules_and_borders_are_one_device_pixel_at_125_and_150_percent(scale):
    """The panel's rules and boxes and a card's border, drawn at a display scale that puts
    them between device pixels: each exactly 1 device pixel thick, with no faint second line
    beside it (tests/gui_qt/scaled_lines.py, in a process of its own, as a scale can't be
    changed once the application is up)."""
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_lines"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale}, capture_output=True,
                          text=True, check=True, timeout=120)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["scale"] == float(scale)
    for name, (across, down, stray) in seen["parts"].items():
        if name.startswith("rule"):
            assert down == [1], (name, down)
        else:
            assert across == [1, 1] and down == [1, 1], (name, across, down)
        assert stray == 0, (name, stray)


# ---- a study's Run info --------------------------------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_a_studys_status_chip_stands_at_the_values_column_with_its_time_beside_it(
        qtbot, dialogs, settings, name):
    """The Dynamics mockup's Run info: plain rows 26 px high with no gap, the first "Status
    [Finished] in 11.8 s": its chip at the values' column (the mockup's 110.11 px in Daylight,
    where the app had it 9 px left of that), 20 px high and as wide as the mockup's, and the
    time 8 px after it."""
    from flexus.gui.qt.properties import Chip

    window, panel, look = drawn(qtbot, dialogs, settings, "Dynamics", name)
    section = next(s for s in oracle("Dynamics", name)["sections"] if s["name"] == "Run info")
    first = section["rows"][0]
    finished = next(t for t in first["texts"] if t[0] == "Finished")
    beside = next(t for t in first["texts"] if t[0].startswith("in "))
    view = panel.section("run")
    rows = view.rows[:2]
    assert [row.line.label for row in rows] == ["Status", "Steps"]
    status = rows[0]
    chip = next(cell for cell in status.cells if isinstance(cell, Chip))
    mockup_x = finished[1] - 16  # its text starts after 6 px of padding, a 6 px dot and 4 px gap
    assert abs(rect_of(status.box, panel)[0] + chip.x() - mockup_x) <= 0.5, (chip.x(), mockup_x)
    # (Qt sets "Finished" a px narrower than Chrome, so its chip and the time after it are too.)
    # Its width, and so where the time beside it starts, follow the word's: wider off Windows.
    reach = TEXT_SLACK + 1
    assert chip.height() == 20 and abs(chip.width() - (beside[1] - 8 - mockup_x)) <= reach
    note = next(cell for cell in status.cells if not isinstance(cell, Chip) and
                cell.text() == "in 11.8 s")
    assert abs(rect_of(status.box, panel)[0] + note.x() - beside[1]) <= reach
    # Every row 26 px high and no gap between them, as the mockup's table has them.
    for row, oracle_row in zip(rows, section["rows"][:2], strict=True):
        assert rect_of(row.box, panel)[3] == oracle_row["rect"][3] == 26
    assert rect_of(rows[1].box, panel)[1] - rect_of(rows[0].box, panel)[1] == 26
