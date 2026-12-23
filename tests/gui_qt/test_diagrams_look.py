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

from flexus.app import diagrams
from flexus.gui.qt.diagramcards import KEY_WIDTH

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

    force, per_metre = MY, PER_METRE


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


# ---- the key's border and rule at other display scales ------------------------------------------

@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_keys_border_and_rule_are_one_device_pixel_at_125_and_150_percent(scale, name):
    """Its border, whichever edge and wherever the scale puts it, and the rule under its
    swatches, each one device pixel thick, with no fainter second line beside the rule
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
    assert len(seen["parts"]) == 15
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
    from .test_results_look import result_buttons, snapped

    window, look = shown(qtbot, dialogs, settings, name)
    window.run_analysis()
    window.view.choose("Bending moment My")
    qtbot.wait(20)
    want = {text: rest for text, *rest in ORACLE[("Diagrams", name)]["ribbon"]["buttons"]}
    (_x, y, w, h), fill, weight, _icon = want["Forces"]
    button = result_buttons(window)["Forces"]
    ribbon_x, ribbon_y = where(window, window.ribbon)
    bx, by = where(window, button)
    assert abs(button.width() - round(w)) <= 2 and button.height() == h
    assert abs(by - ribbon_y - snapped(y)) <= 1
    assert button.isChecked() and weight == 600 and button.menu() is window.view.forces_menu
    assert [text for text, *_ in ORACLE[("Diagrams", name)]["ribbon"]["buttons"]
            if text in window.view.force_actions] == [
                action.text() for action in window.view.forces_menu.actions()
                if not action.isSeparator()]
    # Chosen in the menu it is on the soft accent, as the mockup's pressed button is; with the
    # model shown again it is not.
    pixels = picture(window)
    ours = tuple(pixels[by - round(look.px("titleH")) + 2, bx + 3])
    assert near(ours, window.look.color("accentSoft").getRgb()[:3], 3)
    window.view.choose("Model")
    qtbot.wait(20)
    assert not button.isChecked()
