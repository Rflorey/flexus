"""The force diagram's parts held to the Diagrams mockup (docs/design/mockups/Diagrams.dc.html),
in every look: the diagram key's box, texts, swatches, rule and scale glyph where Chrome puts
them (results_mockup.py, measured in headless Edge, never the app's own numbers), the picture
against Edge's but for the glyphs, each text's ink where Chrome's is, and the colours sampled
per look; the peak labels' chip, stem and dot; the diagram's fill, outline and hatching in the
colours of the look, sampled in the 3D picture; and the key's lines one device pixel at 125 %
and 150 %.

As in test_results_look.py, Qt's glyphs differ from Chrome's, so text is held to the reference
only by where its ink starts and ends, within TEXT_SLACK, never pixel for pixel, and that is
checked on Windows only where the weight of the ink is concerned.
"""

import sys
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPoint

from flexus.app import diagrams
from flexus.gui.qt import diagramcards
from flexus.gui.qt.diagramcards import KEY_WIDTH
from flexus.gui.qt.studycard import draw_text

from .allresults import all_results
from .pictures import extent, ink, near, rgb
from .results_mockup import ORACLE
from .test_results_look import (LEVEL, LOOKS, TEXT_SLACK, centroid, check_centroids, check_ink,
                                crop, level_of, picture, reference, shown,
                                text_mask, where)

MY = diagrams.force_named("My")
#: The mockup's key says its Bending moment My drawn 4.5 kN·m to the metre.
PER_METRE = 4.5


class Stub:
    """What the key is given: the diagram's force and scale, as Diagram has them."""

    force, per_metre, peak, envelope = MY, PER_METRE, 1.0, False


def show_key(window):
    key = window.view.key
    key.show_diagram(Stub())
    window.view.place_overlays()
    return key


def key_pictures(qtbot, dialogs, settings, name):
    """(window, ours, ref, want): the key as the window paints it, cropped to the mockup's
    key, and Edge's picture of it."""
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Diagrams", name)]["key"]
    key = show_key(window)
    qtbot.wait(20)
    vx, vy = where(window, window.view)
    x, y, w, h = want["rect"]
    ours = crop(picture(window), window, vx + key.x(), vy + key.y(), w, h)
    return window, ours, reference("Diagrams", name, "key"), want


# ---- the key --------------------------------------------------------------------------------

@pytest.mark.parametrize("envelope", [False, True])
@pytest.mark.parametrize("name", LOOKS)
def test_the_words_for_a_force_that_is_zero_stay_inside_the_key(qtbot, dialogs, settings, name,
                                                                 envelope, monkeypatch):
    """"Zero everywhere in this case" is wider than the key, so it goes over two lines: all of it
    is drawn, and nothing in the key's padding."""
    class Zero(Stub):
        peak = 0.0
    Zero.envelope = envelope

    window, look = shown(qtbot, dialogs, settings, name)
    key = show_key(window)
    key.show_diagram(Zero())
    drawn = []
    monkeypatch.setattr(diagramcards, "draw_text", lambda painter, look, text, *rest: (
        drawn.append(text), draw_text(painter, look, text, *rest)))
    first, _, line = key.tops()[2:5]
    pixels = rgb(key.grab().toImage()).astype(int)
    lines = drawn[drawn.index("kN·m") + 1:]  # under the title and the unit
    assert " ".join(lines) == (diagrams.ZERO_IN_ALL if envelope else diagrams.ZERO_TEXT)
    assert envelope or len(lines) == 2
    words = np.abs(pixels - pixels[line, KEY_WIDTH // 2]).max(axis=2) > 40
    across = np.flatnonzero(words[first:line, 2:-2].any(axis=0)) + 2
    assert 9 <= across.min() <= 13 and across.max() < KEY_WIDTH - 10


@pytest.mark.parametrize("name", LOOKS)
def test_the_key_stands_where_the_mockup_has_it_at_its_size(qtbot, dialogs, settings, name):
    """156 px wide and 165 high, 12 px from the view's right edge and foot, as the mockup has
    it, its accessible name the mockup's aria-label."""
    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Diagrams", name)]["key"]
    key = show_key(window)
    x, y, w, h = want["rect"]
    assert (w, h) == (KEY_WIDTH, 165) == (key.width(), key.height())
    viewport = ORACLE[("Diagrams", name)]["viewport"]
    inner = (viewport[2] - 2 * viewport[4], viewport[3] - 2 * viewport[4])
    assert (inner[0] - x - w, inner[1] - y - h) == (12, 12)  # the mockup's right and bottom
    tab = window.view
    assert (tab.width() - key.x() - key.width(), tab.height() - key.y() - key.height()) == (12, 12)
    assert key.accessibleName() == want["label"]
    assert want["radius"] == f"{look.px('r'):g}px" and want["bw"] == "1px 1px 1px 1px"


@pytest.mark.parametrize("name", LOOKS)
def test_the_keys_picture_is_the_mockups_but_for_the_glyphs(qtbot, dialogs, settings, name):
    """Card, border, swatches, rule and scale glyph within a few levels of Edge's picture,
    texts masked; each text's ink where Chrome's is."""
    window, ours, ref, want = key_pictures(qtbot, dialogs, settings, name)
    x, y, _, _ = want["rect"]
    assert ours.shape == ref.shape
    texts = [(t[0], t[1] - x, t[2] - y, t[3], t[4], *t[5:]) for t in want["texts"]]
    keep = text_mask(ours.shape[:2], texts)
    level = level_of(ours, ref, keep)
    print(f"key {name}: {level:.2f}")
    assert level <= LEVEL
    check_ink(ours, ref, texts, (0, 0), f"key {name}")


@pytest.mark.parametrize("name", LOOKS)
def test_the_keys_texts_are_centred_where_chromes_are(qtbot, dialogs, settings, name):
    """Along and across the line: a baseline a row off, which the ink's first and last row
    would let through, moves a text's centre."""
    window, ours, ref, want = key_pictures(qtbot, dialogs, settings, name)
    x, y, _, _ = want["rect"]
    texts = [(t[0], t[1] - x, t[2] - y, t[3], t[4], *t[5:]) for t in want["texts"]]
    # The scale's words hold a middle dot, which Qt takes from another font than Chrome does.
    check_centroids(ours, ref, texts, (0, 0), f"key {name}",
                    along=1.5 if sys.platform == "win32" else TEXT_SLACK)


def channels(css):
    """"rgb(15, 118, 110)" as (15, 118, 110)."""
    return tuple(int(v) for v in css[css.index("(") + 1:css.index(")")].split(",")[:3])


@pytest.mark.parametrize("name", LOOKS)
def test_the_keys_colours_are_sampled_where_the_mockup_draws_them(qtbot, dialogs, settings, name):
    """The card, its border and its rule; each swatch's fill (the sign's colour 34 % over the
    card), its outline and its hatching; the scale glyph's stroke: the look's own colours,
    where Edge's picture has them."""
    window, ours, ref, want = key_pictures(qtbot, dialogs, settings, name)
    x, y, w, h = want["rect"]
    theme = window.look.theme
    # What the mockup colours its swatches: each sign's colour from the look's table.
    for (box, fill, stroke), token in zip(want["swatches"], ("diagPos", "diagNeg"), strict=True):
        colour = theme.color(token)
        assert channels(fill) == channels(stroke) == (colour.r, colour.g, colour.b), token
        left, top, sh = (box[0] - x, box[1] - y, box[3])
        card = np.array(ours[int(top) - 3, int(left) + 10], dtype=float)
        solid = np.array([colour.r, colour.g, colour.b], dtype=float)
        # Between two hatches, inside the outline: the sign's colour 34 % over the card.
        inside = (int(top + sh / 2), int(left + 6.5))
        expected = 0.66 * card + 0.34 * solid
        assert near(tuple(ours[inside]), tuple(np.round(expected).astype(int)), 5), (token,
                                                                                   ours[inside])
        assert near(tuple(ours[inside]), tuple(ref[inside]), 5), (token, "against Edge's")
        # The outline: 1.5 px in the colour itself, on the box's edge.
        edge = (int(top + sh / 2), int(left + 0.5))
        assert near(tuple(ours[edge]), tuple(ref[edge]), 12), (token, "outline")
        assert apart_from(ours[edge], card) > 40, token
        # The hatching, 1 px at 55 %: darker than the fill, as Edge's is, at its first line.
        for line in (4.5, 8.0, 11.5, 15.0, 18.5):  # the five hatches, 1 px each
            hatch = (int(top + sh / 2), int(left + line))
            assert near(tuple(ours[hatch]), tuple(ref[hatch]), 10), (token, line, "hatching")
            assert apart_from(ours[hatch], ours[inside]) > 8, (token, line, "is a line")
    for at in ((4, 4), (h - 5, w - 5)):
        assert near(tuple(ours[at]), tuple(ref[at]), 4), at
    assert near(tuple(ours[h // 2, 0]), tuple(ref[h // 2, 0]), 4)  # the border
    rule = want["rule"]
    row = int(rule[1] - y)
    assert channels(want["rule_color"]) == channels_of(theme.color("border"))
    assert near(tuple(ours[row, int(rule[0] - x) + 20]), tuple(ref[row, int(rule[0] - x) + 20]),
                3)
    assert near(tuple(ours[row - 1, int(rule[0] - x) + 20]),
                tuple(ref[row - 1, int(rule[0] - x) + 20]), 3)  # and the rows either side
    assert near(tuple(ours[row + 1, int(rule[0] - x) + 20]),
                tuple(ref[row + 1, int(rule[0] - x) + 20]), 3)


def channels_of(colour):
    return colour.r, colour.g, colour.b


def apart_from(found, colour):
    return float(np.abs(np.asarray(found, dtype=float) - np.asarray(colour, dtype=float)).max())


@pytest.mark.parametrize("name", LOOKS)
def test_the_scale_glyph_and_the_swatches_ink_is_where_the_mockups_is(
        qtbot, dialogs, settings, name):
    window, ours, ref, want = key_pictures(qtbot, dialogs, settings, name)
    x, y, _, _ = want["rect"]
    for svg in want["svgs"]:
        left, top, sw, sh = (int(svg[0] - x), int(svg[1] - y), int(svg[2]), int(svg[3]))
        box = (left - 1, top - 1, left + sw + 1, top + sh + 1)
        in_ours, in_ref = extent(ink(ours, box, threshold=24)), extent(ink(ref, box, threshold=24))
        assert in_ours and in_ref, svg
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= 1, (svg, in_ours, in_ref)
        (ox, oy), (rx, ry) = (centroid(ours, box), centroid(ref, box))
        assert abs(ox - rx) <= 0.35 and abs(oy - ry) <= 0.35, (svg, ox - rx, oy - ry)


# ---- the peak labels ------------------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_a_peak_label_is_the_mockups_chip_stem_and_dot(qtbot, dialogs, settings, name):
    """Its chip 22 px high, as wide as its three texts, its stem 26 px, its dot 10 px with a
    1.5 px ring, the chip's radius the look's small one and the colours the look's, each text
    where Chrome sets it in the chip."""
    window, look = shown(qtbot, dialogs, settings, name)
    labels = ORACLE[("Diagrams", name)]["peaks"]
    assert len(labels) == 4
    tab = window.view
    label = tab.peaks[0]
    theme = window.look.theme
    for want in labels:
        member, value, unit = (t[0] for t in want["texts"])
        label.show_peak(member, float(value.replace("−", "-")), unit)
        width, height = label.chip_size()
        chip = want["chip"]
        assert height == chip[3] == 22
        assert abs(width - chip[2]) <= 1.0 + (0 if sys.platform == "win32" else TEXT_SLACK), (
            member, width, chip)
        assert want["radius"] == f"{look.px('rSm'):g}px"
        assert channels(want["chip_border"]) == channels_of(theme.color("ovBorder"))
        sign = "diagPos" if value.startswith("+") else "diagNeg"
        assert channels(want["dot_color"]) == channels_of(theme.color(sign))
        assert channels(want["stem_color"]) == channels_of(theme.color("faint"))
        assert channels(want["dot_border"]) == channels_of(theme.color("panel"))
        stem, dot = want["stem"], want["dot"]
        assert max(stem[2], stem[3]) == diagrams.STEM and min(stem[2], stem[3]) == 1
        assert dot[2] == dot[3] == 10
        # Where each text stands in the chip: from the chip's left, the padding and the border
        # (9 px), then each text and the 6 px gap after it.
        left = chip[0] + 9
        for text, tx, _ty, tw, *_ in want["texts"]:
            assert abs((tx - left) - 0) <= 1.0 + (0 if sys.platform == "win32" else TEXT_SLACK), (
                text, tx - left)
            left += tw + 6


@pytest.mark.parametrize("name", LOOKS)
def test_a_peak_labels_picture_draws_its_texts_in_the_chip_where_the_mockup_does(
        qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name)
    tab = window.view
    label = tab.peaks[0]
    want = ORACLE[("Diagrams", name)]["peaks"][2]  # B7 +4.02, below its point
    member, value, unit = (t[0] for t in want["texts"])
    label.show_peak("B7", 4.02, unit)
    label.set_backdrop(*tab._backdrop(), 100)
    width, height = label.chip_size()
    ax, ay = 300.0, 200.0
    chip = (ax - width / 2, ay + diagrams.STEM, width, height)
    label.put((ax, ay), "down", chip)
    label.show()
    qtbot.wait(20)
    pixels = rgb(label.grab().toImage()).astype(int)
    box = label.geometry()
    cx, cy = int(chip[0] - box.x()), int(chip[1] - box.y())
    # The chip's texts: ink on their line, at the mockup's offsets within the chip.
    for text, tx, ty, tw, th, *_ in want["texts"][1:]:
        left = int(round(tx - want["chip"][0])) + cx
        top = int(round(ty - want["chip"][1])) + cy
        flags = ink(pixels, (left - 1, top, left + int(tw) + 2, top + int(th)), threshold=40)
        found = extent(flags)
        assert found, text
        assert found[0][0] <= 3 + TEXT_SLACK and found[1][0] >= 1 and found[1][1] <= th + 1, (
            text, found)
    # The dot and the stem are where the label's own point is: the ring in the panel's colour.
    dot = window.look.theme.color("diagPos")
    assert near(tuple(pixels[int(label._anchor.y()), int(label._anchor.x())]),
                (dot.r, dot.g, dot.b), 3)
    assert near(tuple(pixels[cy - 10, int(label._anchor.x())]),
                channels_of(window.look.theme.color("faint")), 3)  # the stem


# ---- the selected member's tag --------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_selected_members_tag_is_the_mockups_chip_and_stem(qtbot, dialogs, settings, name):
    """Its chip 20 px high with 8 px of padding, 11.5 px text in weight 600, the look's small
    radius, the accent behind and the colour on it for the text; its stem 1 by 26 px in the
    accent, centred under the chip, as the mockup's B7 · Bottom chord has them."""
    from flexus.gui.qt import diagramcards as cards

    window, look = shown(qtbot, dialogs, settings, name)
    want = ORACLE[("Diagrams", name)]["selection"]
    theme = window.look.theme
    tag = window.view.tag
    tag.show_member("B7", "Bottom chord")
    assert tag.text == want["text"][0]
    width, height = tag.tag_size()
    assert height == want["chip"][3] == cards.CHIP_LINE + 2 * cards.TAG_PAD_Y == 20
    assert abs(width - want["chip"][2]) <= 1.0 + (0 if sys.platform == "win32" else TEXT_SLACK)
    assert want["radius"] == f"{look.px('rSm'):g}px" and want["chip_border"] == "0px 0px 0px 0px"
    assert channels(want["chip_bg"]) == channels(want["stem_color"]) == channels_of(
        theme.color("accent"))
    assert channels(want["text_color"]) == channels_of(theme.color("onAccent"))
    text, tx, ty, _tw, _th, size, weight, _family = want["text"]
    assert (cards.CHIP_SIZE, cards.TAG_WEIGHT) == (float(size[:-2]), weight)  # the app's own
    assert tx - want["chip"][0] == cards.TAG_PAD == 8
    assert ty - want["chip"][1] in (cards.TAG_PAD_Y + 1, cards.TAG_PAD_Y)  # inside its line
    stem, chip = want["stem"], want["chip"]
    assert (stem[2], stem[3]) == (1, diagrams.STEM)
    assert stem[1] == chip[1] + chip[3]  # the stem starts where the chip ends
    assert abs(chip[0] + chip[2] / 2 - want["anchor"][0]) < 0.01  # the chip is centred on it
    assert abs(stem[0] + 0.5 - want["anchor"][0]) < 0.01


@pytest.mark.parametrize("name", LOOKS)
def test_the_selected_members_tags_picture_is_the_mockups_chip_stem_and_text(
        qtbot, dialogs, settings, name):
    window, look = shown(qtbot, dialogs, settings, name)
    tab = window.view
    tag = tab.tag
    want = ORACLE[("Diagrams", name)]["selection"]
    tag.show_member("B7", "Bottom chord")
    width, height = tag.tag_size()
    ax, ay = 300.0, 200.0
    chip = (ax - width / 2, ay - diagrams.STEM - height, width, height)
    tag.put((ax, ay), "up", chip)
    tag.show()
    qtbot.wait(20)
    pixels = rgb(tag.grab().toImage()).astype(int)
    box = tag.geometry()
    accent = channels_of(window.look.theme.color("accent"))
    cx, cy = int(chip[0] - box.x()), int(chip[1] - box.y())
    assert near(tuple(pixels[cy + 10, cx + 3]), accent, 0) and near(
        tuple(pixels[cy + 1, cx + int(width) - 3]), accent, 0)  # the chip's fill, left and right
    # The stem is the one column the mask leaves below the chip, in the accent, at the middle.
    stem_x = int(np.floor(ax - box.x() - 0.5 + 0.5))  # halves up, as Chrome does
    mask = tag.mask()
    for y in (cy + 24, cy + 30, cy + 44):
        assert near(tuple(pixels[y, stem_x]), accent, 0), y
        assert mask.contains(QPoint(stem_x, y))
        for x in (stem_x - 1, stem_x + 1):
            assert not mask.contains(QPoint(x, y)), (y, x)
    assert mask.contains(QPoint(cx + 4, cy + 10)) and not mask.contains(QPoint(cx, cy))  # corner
    # The text: onAccent ink on the chip, where the mockup's is within it.
    text, tx, ty, tw, th, *_ = want["text"]
    left, top = int(round(tx - want["chip"][0])) + cx, int(round(ty - want["chip"][1])) + cy
    found = extent(ink(pixels, (left - 1, top, left + int(tw) + 2, top + int(th)), threshold=40))
    assert found
    assert found[0][0] <= 3 + TEXT_SLACK and found[1][0] >= 1 and found[1][1] <= th + 1, found


# ---- the diagram in the 3D picture ------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_diagrams_fill_is_the_looks_colour_34_percent_over_the_background(
        picture_window, name):
    """Sampled in the 3D picture the view draws: the pixels of the sagging band are the look's
    positive colour at 34 % over the background behind it, those of the hogging band its
    negative colour, as the mockup's are (the key's swatches say so: fill-opacity 0.34)."""
    from .test_results3d import solved

    window = solved(picture_window)
    window.look_actions[name].trigger()
    tab = window.view
    tab.choose("Bending moment My")
    theme = window.look.theme
    picture = rgb(tab.viewport.image).astype(float)
    height, width, _ = picture.shape
    background = picture[:int(0.8 * height), 2:3]          # what is behind, row by row
    for token in ("diagPos", "diagNeg"):
        colour = theme.color(token)
        solid = np.array([colour.r, colour.g, colour.b], dtype=float)
        expected = 0.66 * background + 0.34 * solid
        found = (np.abs(picture[:int(0.8 * height), 5:] - expected).max(axis=2) <= 4).sum()
        assert found > 400, (name, token, found)
        # Not a stronger one: the same colour at full strength is only the outline's line.
        full = (np.abs(picture[:int(0.8 * height), 5:] - solid).max(axis=2) <= 4).sum()
        assert 0 < full < found, (name, token, full, found)
    assert window.view.viewport.renderer.colors["diag_pos"] == theme.color("diagPos").hex
    assert window.view.viewport.renderer.colors["diag_neg"] == theme.color("diagNeg").hex


@pytest.mark.parametrize("name", LOOKS)
def test_the_diagrams_hatching_is_the_same_colour_at_more_strength_than_its_fill(
        picture_window, name):
    """Between the fill (34 %) and the outline (opaque): the hatching at 55 % over the fill
    is the colour 0.66*fill + 0.55*colour-ish, so pixels exist that are darker or lighter
    than the fill towards the colour but not as far as the outline."""
    from .test_results3d import solved

    window = solved(picture_window)
    window.look_actions[name].trigger()
    window.view.choose("Bending moment My")
    theme = window.look.theme
    picture = rgb(window.view.viewport.image).astype(float)
    height = picture.shape[0]
    top = picture[:int(0.8 * height)]
    colour = theme.color("diagPos")
    solid = np.array([colour.r, colour.g, colour.b], dtype=float)
    background = top[:, 2:3]
    fill = 0.66 * background + 0.34 * solid
    hatched = 0.45 * fill + 0.55 * solid  # the hatching, 55 % over the fill
    count = (np.abs(top[:, 5:] - hatched).max(axis=2) <= 12).sum()
    assert count > 40, (name, count)


@pytest.mark.parametrize("name", LOOKS)
def test_the_diagrams_hatching_is_55_percent_opaque_not_a_few_percent_either_way(
        picture_window, name, monkeypatch):
    """The hatching drawn alone over the background: each pixel it covers whole is the sign's
    colour 55 % of the way from the background to it, as the key's swatch (and the mockup)
    has it; 50 % or 60 % lie further from that than the tolerance, which the 12 levels the
    test above holds it to could not tell. Its lines are drawn 4 px wide here, so that pixels
    they cover whole are many."""
    import dataclasses

    import pyvista as pv

    from flexus.app import viz
    from flexus.gui.qt import render3d
    from flexus.gui.qt.render3d import SceneRenderer

    from .test_results3d import solved

    monkeypatch.setattr(render3d, "DIAGRAM_HATCH", 4.0)
    window = solved(picture_window)
    window.look_actions[name].trigger()
    colors = dict(window.view.colors)
    project, results = window.session.project, all_results(window)
    scene = viz.model_scene(project)
    diagram = diagrams.build(diagrams.stack(results.mesh, results.static), MY)
    bare = dataclasses.replace(diagram, fill=diagram.fill[:0], outline=diagram.outline[:0])
    plotter = pv.Plotter(off_screen=True, window_size=(600, 400))
    try:
        renderer = SceneRenderer(plotter)
        renderer.set_colors(**colors)
        renderer.colour_bar = False
        renderer.show_diagram(scene, bare)
        plotter.render()
        picture = plotter.screenshot(None, return_img=True).astype(float)
    finally:
        plotter.close()
    behind = picture[:, 2:3]  # the background, row by row
    colour = window.look.theme.color("diagNeg")  # one that its neighbours' hatching doesn't meet
    solid = np.array([colour.r, colour.g, colour.b], dtype=float)
    along = solid - behind
    share = ((picture - behind) * along).sum(axis=2) / np.maximum((along * along).sum(axis=2), 1)
    # Pixels that are on the line between the background and the colour.
    off = np.abs((picture - behind) - share[..., None] * along).max(axis=2)
    whole = share[(off < 6) & (share > 0.45)]  # not the fainter pixels it covers only partly
    assert len(whole) >= 50, (name, len(whole))
    assert abs(np.median(whole) - 0.55) <= 0.005, (name, np.median(whole))


# ---- the key's border and rule at other display scales ------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_keys_border_and_rule_and_the_labels_stems_are_one_device_pixel_at_125_and_150_percent(
        scale, name):
    """Its border, whichever edge and wherever the scale puts it, and the rule under its
    swatches, and the stem of a peak label and of the selected member's tag, each one device
    pixel thick, with no fainter second line beside them
    (tests/gui_qt/scaled_key.py, in a process of its own, as a scale can't be changed once the
    app is up)."""
    import json
    import os
    import subprocess

    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([sys.executable, "-m", "tests.gui_qt.scaled_key"], cwd=root,
                          env={**os.environ, "QT_SCALE_FACTOR": scale, "FLEXUS_LOOK": name,
                               "PYTHONPATH": os.pathsep.join(
                                   [str(root / "src"), str(root), os.environ.get(
                                       "PYTHONPATH", "")])},
                          capture_output=True, text=True, check=True, timeout=120)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["scale"] == float(scale)
    assert len(seen["parts"]) == 15 + 6  # the key's, and three peak labels' and three tags'
    for part, (runs, stray) in seen["parts"].items():
        assert runs == [1], (part, runs)
        assert stray == 0, (part, stray)


# ---- the Forces button of the ribbon ------------------------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
def test_the_forces_button_is_the_mockups_size_and_height_and_its_menu_has_its_six(
        qtbot, dialogs, settings, name):
    """As wide and high, at the same height in the ribbon, as the mockup's Forces ▾, chosen
    (on the soft accent, its name heavier) while a force is shown; its menu offers the mockup's
    six, in its groups."""
    from .test_results_look import LEVEL, result_buttons, snapped

    window, look = shown(qtbot, dialogs, settings, name)
    window.run_all()
    window.view.choose("Bending moment My")
    qtbot.wait(20)
    want = {text: rest for text, *rest in ORACLE[("Diagrams", name)]["ribbon"]["buttons"]}
    (_x, y, w, h), fill, weight, _icon = want["Forces"]
    button = result_buttons(window)["Forces"]
    ribbon_x, ribbon_y = where(window, window.ribbon)
    bx, by = where(window, button)
    # As wide as the mockup's, to a px: its name, 2 px, the 12 px chevron and the padding.
    assert abs(button.width() - w) <= 1 and button.height() == h, (button.width(), w)
    assert abs(by - ribbon_y - snapped(y)) <= 1
    assert button.isChecked() and button.menu() is window.view.forces_menu
    # Chosen, in the weight the mockup sets it in: the app's own, not the oracle's.
    assert button.name_font().weight() == weight == 600
    assert [text for text, *_ in ORACLE[("Diagrams", name)]["ribbon"]["buttons"]
            if text in window.view.force_actions] == [
                action.text() for action in window.view.forces_menu.actions()
                if not action.isSeparator()]
    # Its picture is the mockup's: the box within a few levels of Edge's, the name's and the
    # chevron's ink where Edge's is, as the Results ribbon's buttons are held.
    pixels = picture(window)
    theirs = reference("Diagrams", name, "ribbon")[snapped(y):snapped(y) + h,
                                                  snapped(_x):snapped(_x) + button.width()]
    ours_box = crop(pixels, window, bx, by, button.width(), h)
    assert ours_box.shape == theirs.shape
    keep = np.ones(ours_box.shape[:2], bool)
    keep[2:-2, 6:-6] = False  # the icon, the name and the chevron, held apart
    assert level_of(ours_box, theirs, keep) <= LEVEL
    line = (0, 26, ours_box.shape[1], h - 1)
    in_ours, in_ref = extent(ink(ours_box, line)), extent(ink(theirs, line))
    assert in_ours and in_ref
    for axis in (0, 1):
        for side in (0, 1):
            assert abs(in_ours[axis][side] - in_ref[axis][side]) <= TEXT_SLACK, (in_ours, in_ref)
    # Chosen in the menu it is on the soft accent, as the mockup's pressed button is; with the
    # model shown again it is not.
    ours = tuple(pixels[by - round(look.px("titleH")) + 2, bx + 3])
    assert near(ours, window.look.color("accentSoft").getRgb()[:3], 3)
    window.view.choose("Model")
    qtbot.wait(20)
    assert not button.isChecked()


# ---- the study card over a force diagram -----------------------------------------------------

#: What the Diagrams mockup's card says, as its page was measured: the first line's pieces, the
#: six forces of the Result quantity, and the Scale's options.
CARD_PIECES = [("Static — SLS-1", "head"), ("·", "dot"), ("Self-weight + crowd 5 kN/m²", "step")]
CARD_SCALES = ["1 m = 4.5 kN·m", "1 m = 2 kN·m", "1 m = 10 kN·m", "Auto"]


def diagram_card(qtbot, dialogs, settings, name):
    """The window in look ``name`` with the card saying the Diagrams mockup's words, and its
    picture, Edge's and the oracle's."""
    from flexus.app import views as rules

    window, look = shown(qtbot, dialogs, settings, name)
    window.run_all()
    tab = window.view
    tab.card.show_card(CARD_PIECES, [(force, force, "forces") for force in rules.FORCES],
                       "Bending moment My", (CARD_SCALES[0], CARD_SCALES), "Scale")
    tab.place_overlays()
    qtbot.wait(20)
    assert tab.card.isVisible()
    want = ORACLE[("Diagrams", name)]["study"]
    vx, vy = where(window, tab)
    card = tab.card
    ours = crop(picture(window), window, vx + card.x(), vy + card.y(), card.width(), card.height())
    return window, look, ours, reference("Diagrams", name, "study"), want


def card_relative(want, rect):
    """``rect``, an oracle rectangle of the view, in the card's own px as Chrome's device
    pixels put it."""
    from .test_results_look import snapped

    cx, cy = snapped(want["rect"][0]), snapped(want["rect"][1])
    x, y, w, h = rect
    return (snapped(x) - cx, snapped(y) - cy, snapped(x + w) - snapped(x),
            snapped(y + h) - snapped(y))


@pytest.mark.parametrize("name", LOOKS)
def test_the_diagram_card_stands_where_the_mockup_has_it_and_its_selects_are_as_wide(
        qtbot, dialogs, settings, name):
    """Its box, the quantity's select (as wide as "Bending moment Mz", with the Forces icon) and
    the Scale's, after its label, each where the Diagrams mockup puts it, to the px."""
    window, look, ours, ref, want = diagram_card(qtbot, dialogs, settings, name)
    card = window.view.card
    assert (card.x(), card.y()) == (12, 12)
    assert (card.width(), card.height()) == card_relative(want, want["rect"])[2:]
    [(_, quantity, *_), (_, scale, *_)] = want["selects"]
    assert card.quantity.geometry().getRect() == card_relative(want, quantity)
    assert card.scale.geometry().getRect() == card_relative(want, scale)
    assert card.quantity.icon == "forces" and card.scale_label == "Scale"
    assert want["radius"] == f"{look.px('r'):g}px" and want["bw"] == "1px 1px 1px 1px"
    texts = [(t[0], t[1] - want["rect"][0]) for t in want["texts"]]
    boxes = card.piece_boxes()
    assert [text for text, _ in boxes] == [text for text, _ in texts]
    for (text, x), (_, wanted) in zip(boxes, texts, strict=True):
        assert abs(x - wanted) <= 0.5, (name, text, x, wanted)


@pytest.mark.parametrize("name", LOOKS)
def test_the_diagram_cards_picture_is_the_mockups_but_for_the_glyphs(
        qtbot, dialogs, settings, name):
    """The card, its border and the selects' boxes within a few levels of Edge's, the texts and
    icons masked; every text's ink, and each select's text, icon and chevron, where Chrome's is."""
    from .test_results_look import snapped

    window, look, ours, ref, want = diagram_card(qtbot, dialogs, settings, name)
    assert ours.shape == ref.shape
    cx, cy = snapped(want["rect"][0]), snapped(want["rect"][1])
    texts = [(t[0], t[1] - cx, t[2] - cy, t[3], t[4], *t[5:8]) for t in want["texts"]]
    keep = text_mask(ours.shape[:2], texts)
    for _, rect, *_ in want["selects"]:
        x, y, w, h = card_relative(want, rect)
        keep[y + 3:y + h - 3, x + 3:x + w - 3] = False
    level = level_of(ours, ref, keep)
    print(f"diagram card {name}: {level:.2f}")
    assert level <= LEVEL
    check_ink(ours, ref, texts, (0, 0), f"diagram card {name}", extra=int(look.dark))
    slack = TEXT_SLACK + (name == "drafting")
    for index, (_, rect, *_) in enumerate(want["selects"]):
        x, y, w, h = card_relative(want, rect)
        box = (x + (30 if index == 0 else 9), y + 3, x + w - (28 if index == 0 else 26), y + h - 3)
        in_ours, in_ref = extent(ink(ours, box)), extent(ink(ref, box))
        assert in_ours and in_ref, (name, index)
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= slack, (
                    name, index, in_ours, in_ref)
    for index, ((ix, iy, iw, ih), _color) in enumerate(want["icons"]):  # the Forces icon, chevrons
        box = (snapped(ix) - cx - 1, snapped(iy) - cy - 1, snapped(ix + iw) - cx + 1,
               snapped(iy + ih) - cy + 1)
        in_ours, in_ref = extent(ink(ours, box, threshold=16)), extent(ink(ref, box, threshold=16))
        assert in_ours and in_ref, (name, index)
        for axis in (0, 1):
            for side in (0, 1):
                assert abs(in_ours[axis][side] - in_ref[axis][side]) <= int(index > 0), (
                    name, index, in_ours, in_ref)
