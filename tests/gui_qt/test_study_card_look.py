"""The study card and the view cube over the 3D view held to the mockups
(docs/design/mockups/Main.dc.html), in every look, as test_results_look.py holds the legend:
each box where Chrome puts it (results_mockup.py, measured in headless Edge, never the app's
own numbers), the picture against Edge's but for the glyphs, each text's ink where the
mockup's is, the colours sampled per look, and the edges one device pixel at 125 % and 150 %.

The card is given the words the mockup is measured with (the app's own words, as the oracle
states them: results_measure.STATES), so the boxes and the ink are compared like for like;
what the tab says for each study and step is held in test_study_card.py.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtTest import QTest

from flexus.app import views as rules
from flexus.gui.qt.look import Look
from flexus.gui.qt.viewcube import FACES, LABELS

from .pictures import extent, ink, near
from .results_mockup import ORACLE
from .test_results_look import (
    LEVEL, LOOKS, TEXT_SLACK, check_ink, crop, inner_width, level_of, picture, reference,
    shown, snapped, text_mask, where,
)

#: How far the cube's picture may be from the mockup's on average: a drawn shape of flat
#: colours, whose edges differ by the smoothing only, is held to a fraction of LEVEL.
CUBE_LEVEL = 1.5
#: The Deformation menu's options, the app's own list (views.SCALES), which the oracle's pages
#: were measured with too (results_measure.STATES).
SCALES = ["Auto", "×1", "×10", "×50", "×100"]
#: What each state of the card says, as the oracle's pages were made to say it:
#: (first line's pieces, quantities, the one chosen, the scale's text).
STATES = {
    "static": ([("Static — All loads", "head")],
               [(rules.DEFLECTED, "Displacement", "disp"), (rules.STRESS, "Stress", "stress")],
               rules.DEFLECTED, "×50"),
    "modal": ([("Modal", "head"), ("·", "dot"), ("Mode 3 of 6", "step"), ("·", "dot"),
               ("12.35 Hz", "mono")],
              [(rules.MODES, "Mode shape", "sModal")], rules.MODES, "Auto"),
    "buckling": ([("Buckling", "head"), ("·", "dot"), ("Mode 1 of 3", "step"), ("·", "dot"),
                  ("factor 4.21", "mono")],
                 [(rules.BUCKLING, "Buckling shape", "sBuckling")], rules.BUCKLING, "Auto"),
}
COMBOS = [(kind, name) for kind in STATES for name in LOOKS]


def stated(qtbot, dialogs, settings, name, kind):
    """The window in look ``name`` with a solved project and the card saying ``kind``'s words."""
    window, look = shown(qtbot, dialogs, settings, name)
    window.run_analysis()
    tab = window.view
    pieces, quantities, current, scale = STATES[kind]
    # The mockup draws its Utilisation icon on the quantity, so the card is given that one: the
    # icon's ink can then be held to the mockup's.
    quantities = [(view, name_, "util") for view, name_, _ in quantities]
    tab.card.show_card(pieces, quantities, current, (scale, SCALES))
    tab.place_overlays()
    qtbot.wait(20)
    assert tab.card.isVisible()
    return window, look


def card_pictures(window, name, kind):
    card = window.view.card
    vx, vy = where(window, window.view)
    want = ORACLE[("Main", name)]["study"][kind]
    x, y, w, h = want["rect"]
    ours = crop(picture(window), window, vx + card.x(), vy + card.y(), card.width(), card.height())
    return ours, reference("Main", name, f"study-{kind}"), want


def relative(want, rect):
    """``rect``, an oracle rectangle of the view, in the card's own px as Chrome's device
    pixels put it: the card's top left snapped, and each edge after it."""
    cx, cy = snapped(want["rect"][0]), snapped(want["rect"][1])
    x, y, w, h = rect
    left, top = snapped(x) - cx, snapped(y) - cy
    return left, top, snapped(x + w) - snapped(x), snapped(y + h) - snapped(y)


@pytest.mark.parametrize(("kind", "name"), COMBOS)
def test_the_card_stands_where_the_mockup_has_it_and_its_selects_are_as_wide_as_theirs(
        qtbot, dialogs, settings, kind, name):
    """12 px in from the top left, padded 10 and 12, a line of 18, 8 apart from the selects,
    each select as wide as its widest option, the label 6 px before its select, to the px."""
    window, look = stated(qtbot, dialogs, settings, name, kind)
    want = ORACLE[("Main", name)]["study"][kind]
    card = window.view.card
    assert (card.x(), card.y()) == (12, 12)
    assert (card.width(), card.height()) == relative(want, want["rect"])[2:]
    assert card.width() <= window.view.width() - 128
    [(_, quantity, *_), (_, scale, *_)] = want["selects"]
    assert card.quantity.geometry().getRect() == relative(want, quantity)
    assert card.scale.geometry().getRect() == relative(want, scale)
    assert card.quantity.accessibleName() == "Result quantity"
    # The cards of the look are the look's own radius and border colour.
    assert want["radius"] == f"{look.px('r'):g}px" and want["bw"] == "1px 1px 1px 1px"


@pytest.mark.parametrize(("kind", "name"), COMBOS)
def test_each_text_of_the_card_starts_where_chrome_starts_it_to_half_a_px(
        qtbot, dialogs, settings, kind, name):
    """The pieces of the first line follow each other as Chrome sets them, each its own width
    and 6 px of gap, in the weights and fonts the mockup has; and the label stands where it does."""
    window, look = stated(qtbot, dialogs, settings, name, kind)
    want = ORACLE[("Main", name)]["study"][kind]
    card = window.view.card
    boxes = card.piece_boxes()
    texts = [(t[0], t[1] - want["rect"][0]) for t in want["texts"]]
    assert [text for text, _ in boxes] == [text for text, _ in texts]
    for (text, x), (_, wanted) in zip(boxes, texts, strict=True):
        assert abs(x - wanted) <= 0.5, (kind, name, text, x, wanted)


@pytest.mark.skipif(sys.platform != "win32",
                    reason="ink weight is compared with Chrome on Windows; other platforms' "
                           "font engines draw text heavier or lighter")
def test_the_first_lines_texts_are_set_in_the_weights_the_mockup_has(
        qtbot, dialogs, settings):
    """Each text's ink in Daylight, where Qt draws as heavily as Chrome, as much as Edge's
    within 10 %: a weight a step off, 500 for 600, is 15 % more or less (the other looks are
    lighter in Qt than in Chrome, which sets text on a dark ground a little bolder)."""
    window, look = stated(qtbot, dialogs, settings, "daylight", "modal")
    ours, ref, want = card_pictures(window, "daylight", "modal")
    checked = 0
    for text, x, y, w, h, *_ in want["texts"]:
        if text not in ("Modal", "Mode 3 of 6", "12.35 Hz"):
            continue
        left, top = int(x - 12), int(y - 12)  # the card stands at 12, 12 in the view
        masses = []
        for shot in (ours, ref):
            part = shot[top:top + int(h) + 1, left:left + int(w) + 1]
            behind = np.median(part.reshape(-1, 3), axis=0)
            masses.append(np.abs(part - behind).max(axis=2).sum())
        assert 0.9 <= masses[0] / masses[1] <= 1.1, (text, masses)
        checked += 1
    assert checked == 3


@pytest.mark.parametrize(("kind", "name"), COMBOS)
def test_the_cards_picture_is_the_mockups_but_for_the_glyphs(
        qtbot, dialogs, settings, kind, name):
    """The card, its border and the selects' boxes within a few levels of Edge's, the texts
    and icons masked; every text's ink where Chrome's is."""
    window, look = stated(qtbot, dialogs, settings, name, kind)
    ours, ref, want = card_pictures(window, name, kind)
    assert ours.shape == ref.shape
    cx, cy = snapped(want["rect"][0]), snapped(want["rect"][1])
    texts = [(t[0], t[1] - cx, t[2] - cy, t[3], t[4], *t[5:8]) for t in want["texts"]]
    keep = text_mask(ours.shape[:2], texts)
    for _, (sx, sy, sw, sh), *_ in want["selects"]:
        x, y, w, h = relative(want, (sx, sy, sw, sh))
        keep[y + 3:y + h - 3, x + 3:x + w - 3] = False  # a select's inside: icon, text, chevron
    level = level_of(ours, ref, keep)
    print(f"card {kind} {name}: {level:.2f}")
    assert level <= LEVEL
    check_ink(ours, ref, texts, (0, 0), f"card {kind} {name}", extra=int(look.dark))


@pytest.mark.parametrize(("kind", "name"), COMBOS)
def test_the_selects_text_icon_and_chevron_are_where_the_mockups_are(
        qtbot, dialogs, settings, kind, name):
    """In each select the text's ink (between the icon's room and the chevron's) within
    TEXT_SLACK of Edge's, the icon 16 px and the chevron 14 px where theirs are."""
    window, look = stated(qtbot, dialogs, settings, name, kind)
    ours, ref, want = card_pictures(window, name, kind)
    for index, (_, (sx, sy, sw, sh), *_) in enumerate(want["selects"]):
        x, y, w, h = relative(want, (sx, sy, sw, sh))
        # The icon and the chevron, in the selects' own px: those of the oracle inside it.
        left = x + (30 if index == 0 else 9)
        right = x + w - (28 if index == 0 else 26)
        box = (left, y + 3, right, y + h - 3)
        in_ours, in_ref = extent(ink(ours, box)), extent(ink(ref, box))
        assert in_ours and in_ref, (kind, name, index)
        slack = TEXT_SLACK + (name == "drafting")
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= slack, (
                    kind, name, index, in_ours, in_ref)
    # The icons: the quantity's (the mockup's own, given to the card here) and the chevrons,
    # their ink within a px of the mockup's.
    cx, cy = snapped(want["rect"][0]), snapped(want["rect"][1])
    for index, ((ix, iy, iw, ih), _color) in enumerate(want["icons"]):
        box = (snapped(ix) - cx - 1, snapped(iy) - cy - 1, snapped(ix + iw) - cx + 1,
               snapped(iy + ih) - cy + 1)
        in_ours = extent(ink(ours, box, threshold=16))
        assert in_ours, (kind, name, ix)
        in_ref = extent(ink(ref, box, threshold=16))
        assert in_ref, (kind, name, ix)
        for axis in (0, 1):
            for side in (0, 1):
                # The quantity's icon is the mockup's own, so it stands where theirs does.
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= int(index > 0), (
                    kind, name, ix, in_ours, in_ref)


@pytest.mark.parametrize("name", LOOKS)
def test_the_dots_between_the_cards_pieces_are_the_faint_colour(qtbot, dialogs, settings, name):
    """The "·" is held by its place, not its glyph (Qt takes it from another font than Chrome
    does), so its colour is held here: its strongest pixel as far from the background as
    Edge's, within a few levels."""
    window, look = stated(qtbot, dialogs, settings, name, "modal")
    ours, ref, want = card_pictures(window, name, "modal")
    cx, cy = snapped(want["rect"][0]), snapped(want["rect"][1])
    dots = [t for t in want["texts"] if t[0] == "·"]
    assert len(dots) == 2
    for _, x, y, w, h, *_ in dots:
        box = (int(x - cx), int(y - cy), int(x - cx + w) + 1, int(y - cy + h) + 1)
        strongest = []
        for shot in (ours, ref):
            part = shot[box[1]:box[3], box[0]:box[2]].astype(int)
            behind = np.median(part.reshape(-1, 3), axis=0)
            far = np.abs(part - behind).max(axis=2)
            strongest.append(part[np.unravel_index(far.argmax(), far.shape)])
        # By its lightness: Edge's smoothing of a dot has coloured fringes, Qt's has none.
        assert abs(strongest[0].mean() - strongest[1].mean()) <= 45, (name, strongest)


@pytest.mark.parametrize("name", LOOKS)
def test_the_cards_colours_are_the_overlays_over_the_views_background(
        qtbot, dialogs, settings, name):
    """Its colour inside the border at its corners and middle, as Edge draws the translucent
    overlay over the view's gradient; its border; the selects' fields and borders."""
    window, look = stated(qtbot, dialogs, settings, name, "static")
    ours, ref, want = card_pictures(window, name, "static")
    h, w, _ = ours.shape
    for px_x, px_y in ((4, 4), (w - 5, 4), (w - 5, h - 5), (4, h - 5), (w // 2, 5)):
        assert near(tuple(ours[px_y, px_x]), tuple(ref[px_y, px_x]), 4), (px_x, px_y)
    assert near(tuple(ours[h // 2, 0]), tuple(ref[h // 2, 0]), 4)  # border, left
    assert near(tuple(ours[0, w // 2]), tuple(ref[0, w // 2]), 4)  # border, top
    for _, (sx, sy, sw, sh), *_ in want["selects"]:
        x, y, bw, bh = relative(want, (sx, sy, sw, sh))
        for px_x, px_y in ((x, y + bh // 2), (x + bw // 2, y), (x + bw // 2, y + bh - 1),
                           (x + 4, y + 4), (x + bw - 5, y + bh - 5)):
            assert near(tuple(ours[px_y, px_x]), tuple(ref[px_y, px_x]), 6), (px_x, px_y)


# ---- the view cube -----------------------------------------------------------------------------

def cube_pictures(window, name):
    cube = window.view.cube
    vx, vy = where(window, window.view)
    want = ORACLE[("Main", name)]["cube"]
    ours = crop(picture(window), window, vx + cube.x(), vy + cube.y(), cube.width(), cube.height())
    return ours, reference("Main", name, "cube"), want


def with_cube(qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name)
    window.run_analysis()
    window.view.place_overlays()
    qtbot.wait(20)
    return window, look


@pytest.mark.parametrize("name", LOOKS)
def test_the_cube_is_76_px_square_8_down_and_22_in_from_the_right_and_clear_of_the_legend(
        qtbot, dialogs, settings, name):
    window, look = with_cube(qtbot, dialogs, settings, name)
    cube, tab = window.view.cube, window.view
    want = ORACLE[("Main", name)]["cube"]
    assert want["rect"][2:] == (76, 76)
    assert (cube.width(), cube.height(), cube.y()) == (76, 76, want["rect"][1]) and cube.y() == 8
    assert tab.width() - (cube.x() + cube.width()) == 22
    assert inner_width(name) - (want["rect"][0] + 76) == 22
    assert cube.isVisible() and tab.legend.isVisible()
    assert cube.y() + cube.height() < tab.legend.y()  # the legend, at 96, is under it
    assert tab.card.x() + tab.card.width() <= cube.x()  # and the card is beside it
    assert cube.accessibleName() == (
        "View cube: front, left and top faces visible; select a face to orient the view")


@pytest.mark.parametrize("name", LOOKS)
def test_the_cubes_faces_are_the_mockups_polygons_and_its_picture_is_edges_but_for_the_glyphs(
        qtbot, dialogs, settings, name):
    window, look = with_cube(qtbot, dialogs, settings, name)
    ours, ref, want = cube_pictures(window, name)
    assert ours.shape == ref.shape == (76, 76, 3)
    texts = [(t[0], t[1] - want["rect"][0], t[2] - want["rect"][1], t[3], t[4])
             for t, _ in want["texts"]]
    keep = text_mask(ours.shape[:2], texts, grow=(2, 2))
    level = level_of(ours, ref, keep)
    print(f"cube {name}: {level:.2f}")
    assert level <= CUBE_LEVEL
    # Edge and Qt smooth a polygon's edges alike: no pixel outside the labels is far off.
    assert np.abs(ours - ref).max(axis=2)[keep].max() <= 12
    # Each face's colour, away from its label, and the edge's colour, as Edge draws them.
    for (view, *_), probe in zip(FACES, ((16, 30), (55, 56), (45, 14)), strict=True):
        assert near(tuple(ours[probe[1], probe[0]]), tuple(ref[probe[1], probe[0]]), 6), view
    edge = tuple(int(v) for v in want["polygons"][0][2][4:-1].split(", "))
    assert edge == tuple(look.color("cubeEdge").getRgb()[:3])


@pytest.mark.parametrize("name", LOOKS)
def test_the_cubes_labels_are_slanted_on_their_faces_where_the_mockups_are(
        qtbot, dialogs, settings, name):
    """FRONT, TOP and LEFT in bold muted capitals: each text's ink within a px of the
    mockup's, and in the muted colour."""
    window, look = with_cube(qtbot, dialogs, settings, name)
    ours, ref, want = cube_pictures(window, name)
    for (text, x, y, w, h, *_), _color in want["texts"]:
        left, top = int(x - want["rect"][0]), int(y - want["rect"][1])
        box = (max(left - 1, 0), max(top - 1, 0), min(left + int(w) + 2, 76),
               min(top + int(h) + 2, 76))
        # The text's ink, which is darker than a face and its edge, in each picture.
        dark_ours = ink(ours, box, threshold=60)
        dark_ref = ink(ref, box, threshold=60)
        in_ours, in_ref = extent(dark_ours), extent(dark_ref)
        assert in_ours and in_ref, text
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= TEXT_SLACK + 1, (
                    text, in_ours, in_ref)


# ---- what the pointer and keyboard do to it ------------------------------------------------------

def face_point(view):
    """A point inside the face ``view``, away from its label, in the cube's px."""
    return QPoint(*{"Left": (16, 30), "Front": (55, 56), "Top": (45, 14)}[view])


@pytest.mark.parametrize("name", LOOKS)
def test_the_face_under_the_pointer_is_tinted_in_the_looks_soft_accent(
        qtbot, dialogs, settings, name):
    window, look = with_cube(qtbot, dialogs, settings, name)
    cube = window.view.cube
    before = picture(window)
    vx, vy = where(window, window.view)
    soft = tuple(look.color("accentSoft").getRgb()[:3])
    for view in ("Front", "Top", "Left"):
        point = face_point(view)
        QTest.mouseMove(cube, point)
        qtbot.wait(20)
        assert cube.hover == view
        now = picture(window)
        mapped = cube.mapTo(window, point)
        x, y = mapped.x(), mapped.y()
        assert near(tuple(now[y, x]), soft, 3), (view, tuple(now[y, x]), soft)
        assert not near(tuple(before[y, x]), soft, 3)
    QTest.mouseMove(cube, QPoint(2, 2))  # a corner of the box, off every face
    qtbot.wait(20)
    assert cube.hover is None


# ---- the edges at other display scales -----------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_cards_and_cubes_edges_are_one_device_pixel_at_125_and_150_percent(scale, name):
    """The card's border, a select's border and the cube's edges, each one device pixel
    thick wherever the scale puts them, with no faint second line beside (tests/gui_qt/
    scaled_card.py, in a process of its own, as a scale can't be changed once the app is up)."""
    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_card"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale, "FLEXUS_LOOK": name},
                          capture_output=True,
                          text=True, check=True, timeout=120)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["scale"] == float(scale)
    for name, (across, down, stray) in seen["parts"].items():
        assert across and set(across) == {1} and set(down) == {1}, (name, across, down)
        assert stray == 0, (name, stray)
    # The cube's edge is smoothed between device pixels: two soft pixels at most, one of them
    # at least half the edge's colour.
    assert seen["cube"]["soft"] <= 2 and seen["cube"]["strongest"] >= 0.5, seen["cube"]


def test_the_cube_faces_are_the_mockups_in_every_look_and_all_the_labels_are_there():
    assert [view for view, *_ in FACES] == ["Left", "Front", "Top"]
    assert [text for _, text, *_ in LABELS] == ["FRONT", "TOP", "LEFT"]
    for name in LOOKS:
        want = ORACLE[("Main", name)]["cube"]
        look = Look(name)
        assert [fill for _, fill, _ in want["polygons"]] == [
            "rgb({}, {}, {})".format(*look.color(token).getRgb()[:3]) for _, _, token in FACES]


def test_the_card_is_measured_with_the_apps_own_scales():
    """The oracle's pages and these tests use the app's Deformation options, so a change to
    the app's list shows up here rather than as a few pixels of width elsewhere."""
    from flexus.gui.qt import views
    from . import results_measure

    app = [text if text == rules.AUTO else f"×{text}" for text in views.SCALES]
    assert SCALES == app
    for _line, _quantities, scales in results_measure.STATES.values():
        assert sorted(scales) == sorted(app)
