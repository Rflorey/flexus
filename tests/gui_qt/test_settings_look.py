"""Settings ▸ Appearance held to its mockup (docs/design/mockups/Settings.dc.html), in every
look: each part where Chrome lays the mockup out and paints it (settings_mockup.py, measured
in headless Edge), each word on its baseline, and the colours of every surface, card, ring,
radio, the switch and the lists, off and on, worked out here from the looks' CSS as a
browser composites it, Midnight's glows and see-through panels too; then at Windows' 125 %
and 150 %, where Chrome draws every rule and border on whole device pixels.

The dialog is drawn as the mockup shows it: the look picked, Match Windows off, the rest a
new install's, at 958 by 598 px, the mockup under its header, over the main window. Qt's
text is wider than Chrome's offscreen, and Drafting's 12.5 px text is drawn at 13 px, so a
place that a text's width decides may be 3 px off; text is never compared pixel by pixel
with Chrome's, only with the same words drawn by Qt in the font and colour the spec gives
them, where the mockup puts them.
"""

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QImage, QPainter

from flexus.gui import themes
from flexus.gui.qt.appearance_page import page_layout
from flexus.gui.qt.look import Look
from flexus.gui.themes import Color

from .hints import DARK, LIGHT, Hints
from .pictures import NEAR, apart, at, background_at, channels, near, pixel
from .settings_mockup import ADVANCES, BASELINES, BOXES, LIST_VALUES

#: The Midnight glows' box, in the dialog's client px: the mockup's, inside its border and
#: with its header, which Windows' title bar replaces (§3.10).
GLOWS = (0, -40, 958, 638)
#: Off Windows, fonts are drawn by another engine: a place a text's height decides may be a
#: px off there.
TEXT_SLACK = 0 if sys.platform == "win32" else 1


@pytest.fixture(params=themes.NAMES)
def drawn(request, opened):
    """The dialog in each look in turn as the mockup draws it, and a picture of it."""
    window, dialog = opened(choose=request.param)
    return dialog, Look(request.param), dialog.grab().toImage()


def dialog_bg(look, x, y):
    """The dialog's own background at its pixel (x, y): Midnight's glows laid out across the
    mockup's box, header and all."""
    gx, gy, gw, gh = GLOWS
    return background_at(look, "dlgBg", x + 0.5 - gx, y + 0.5 - gy, gw, gh)


def over(look, key, x, y, alpha=1.0, under=None):
    """The colour ``key`` (a token, or a Color) at ``alpha`` laid over the dialog's background
    at (x, y), or over ``under``, as a browser lays it."""
    color = look.theme.color(key) if isinstance(key, str) else key
    base = dialog_bg(look, x, y) if under is None else under
    return Color(color.r, color.g, color.b, color.a * alpha).over(base)


def painted(look, part):
    return BOXES[look.name][part][1]


def inside(dialog, widget):
    """Where ``widget``, which stands its MARGIN px out round what it draws, draws its box, in
    ``dialog``: (x, y, width, height)."""
    x, y, w, h = at(dialog, widget)
    margin = widget.MARGIN
    return x + margin, y + margin, w - 2 * margin, h - 2 * margin


def ink_rows(image, box, background, ink):
    """The rows of ``box`` (x, y, width, height) where a pixel is inked at least halfway from
    ``background`` towards ``ink``: where text is."""
    x, y, width, height = (round(v) for v in box)
    reach = apart(background, ink)
    pixels = np.array([[pixel(image, i, j) for i in range(x, x + width)]
                       for j in range(y, y + height)], dtype=int)
    far = np.abs(pixels - np.array(channels(background))).max(axis=-1) >= reach / 2
    return [y + row for row in np.nonzero(far.any(axis=1))[0]]


def strongest(image, box, background):
    """The pixel of ``box`` that differs most from ``background``: the strongest ink."""
    x, y, width, height = (round(v) for v in box)
    return max((pixel(image, i, j) for i in range(x, x + width) for j in range(y, y + height)),
               key=lambda found: apart(found, background))


def inked_like(image, box, background, ink, alpha=1.0):
    """Whether the strongest ink in ``box`` is ``ink`` at ``alpha`` over ``background``, as a
    glyph's core is, give or take a quarter of the way: antialiasing differs."""
    want = Color(*channels(ink), alpha).over(Color(*channels(background)))
    return apart(strongest(image, box, background), want) <= max(NEAR, apart(want,
                                                                           background) // 4)


# ---- where each part is -----------------------------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_the_layout_reproduces_the_mockups_boxes(qapp, name):
    """F0, L3: given Chrome's widths for the four texts whose widths place something,
    page_layout lays the page out as Chrome does, to 0.02 px."""
    look = Look(name)
    parts = page_layout(look, lambda text, size, weight: ADVANCES[name][text])
    boxes, baselines = BOXES[name], BASELINES[name]

    def same(found, exact):
        assert found == pytest.approx(tuple(exact), abs=0.02)

    for part in ("switch", "light", "dark", "rule", "scale", "background"):
        box = parts[part]
        same((box.x(), box.y(), box.width(), box.height()), boxes[part][0])
    for card in themes.NAMES:
        for suffix in ("", ".thumb", ".radio"):
            box = parts[f"card.{card}{suffix}"]
            same((box.x(), box.y(), box.width(), box.height()), boxes[f"card.{card}{suffix}"][0])
        for text in ("name", "desc"):
            point = parts[f"card.{card}.{text}"]
            same((point.x(), point.y()), baselines[f"card.{card}.{text}"][:2])
    for text in ("heading", "intro", "theme", "note", "match", "match.note", "light.label",
                 "dark.label", "view", "scale.caption", "background.caption"):
        point = parts[text]
        same((point.x(), point.y()), baselines[text][:2])
    assert parts["note"].x() == pytest.approx(boxes["note"][0][0], abs=0.02)


def test_the_parts_are_where_the_mockup_puts_them(drawn):
    """F1, L3, L5–L10, L12: the nav's item, each card (its rings beside), the switch, the
    lists and the foot's buttons stand where Chrome paints them; the rule is drawn there."""
    dialog, look, image = drawn
    page = dialog.page
    slack = 3  # where a text's width decides
    assert at(dialog, dialog.nav.items[0]) == painted(look, "item")
    assert at(dialog, dialog.footer) == painted(look, "footer")
    for name, card in page.cards.cards.items():
        x, y, w, h = at(dialog, card)
        margin = card.MARGIN
        assert (x + margin, y + margin, w - 2 * margin, h - 2 * margin) == painted(
            look, f"card.{name}")
    assert inside(dialog, page.match) == painted(look, "switch")
    for name in ("scale", "background"):
        assert inside(dialog, getattr(page, name)) == painted(look, name)
    for name in ("light", "dark"):
        found, wanted = inside(dialog, getattr(page, name)), painted(look, name)
        assert abs(found[0] - wanted[0]) <= slack and found[1:] == wanted[1:], name
    for button, part in ((dialog.ok_button, "ok"), (dialog.cancel_button, "cancel")):
        assert at(dialog, button) == painted(look, part)
    reset, wanted = at(dialog, dialog.reset_button), painted(look, "reset")
    assert reset[:2] == wanted[:2] and reset[3] == wanted[3]
    assert abs(reset[2] - wanted[2]) <= slack + 2  # Drafting's text 4 % wider (§3.13)
    _, rule, _, _ = painted(look, "rule")
    for x in (236, 500, 929):
        assert near(pixel(image, x, rule), look.color("border"), 0), x
        for row in (rule - 1, rule + 1):
            assert near(pixel(image, x, row), dialog_bg(look, x, row)), (x, row)
    assert near(pixel(image, 235, rule), dialog_bg(look, 235, rule))
    assert near(pixel(image, 930, rule), dialog_bg(look, 930, rule))


def test_the_footers_buttons_are_centred_under_its_rule(opened):
    """F1, L12: 14, 16, 15 or 13 px under the foot's top, as Chrome centres them in the 55 px
    under its rule; the study's dialog's foot too."""
    from flexus.gui.qt.chrome import restyle_all
    from flexus.gui.qt.study import StudySettingsDialog, values_of

    for name, gap in zip(themes.NAMES, (14, 16, 15, 13), strict=True):
        window, dialog = opened(choose=name)
        for button in (dialog.reset_button, dialog.ok_button, dialog.cancel_button):
            assert at(dialog.footer, button)[1] == gap, (name, button.text())
        study = StudySettingsDialog(values_of(window.session.project.settings), window)
        restyle_all(study, window.look)
        study.show()
        study.footer.layout().activate()
        for button in (study.ok, study.cancel):
            assert at(study.footer, button)[1::2] == (gap, round(Look(name).px("ctrlH")))
        study.close()
        dialog.reject()


def test_the_words_sit_on_the_mockups_baselines(drawn):
    """F1, L4: those of the page's words that reach no lower than their baseline (so it can
    be seen where the baseline is), on Chrome's baseline at 100 %."""
    dialog, look, image = drawn
    lines = BASELINES[look.name]
    muted, faded = look.color("muted"), Color(*channels(look.color("muted")), 0.55)
    words = [("theme", 70, muted, None), ("note", 116, muted, None),
             ("view", 70, muted, None), ("scale.caption", 120, look.color("text"), None),
             ("dark.label", 26, faded, None),
             ("reset", 100, look.color("accentText"), None),
             ("ok", 20, look.color("onAccent"), look.color("accent")),
             ("cancel", 40, look.color("text"), None)]
    for key, width, ink, under in words:
        x, _, base = lines[key]
        box = (x - 2, base - 16, width + 4, 22)
        background = under or pixel(image, box[0], base + 4)
        if key == "cancel":
            background = pixel(image, box[0], base - 14)
        # A faded ink, as Light and Dark's while Match Windows is off, laid over what is
        # behind it at its alpha (review: dropped, the rows needed 91 % of a pixel inked).
        if isinstance(ink, Color):
            ink = Color(*channels(ink), ink.a).over(Color(*channels(background)))
        rows = ink_rows(image, box, background, ink)
        assert rows, key
        assert abs(rows[-1] + 1 - base) <= TEXT_SLACK, (key, rows[-1] + 1, base)
    # The note, right-aligned to the content's edge, x 930, whatever its width.
    _, _, base = lines["note"]
    background = pixel(image, 800, base + 4)
    inked = [x for x in range(760, 940)
             if apart(strongest(image, (x, base - 12, 1, 15), background), background) > 40]
    assert 927 <= inked[-1] <= 930 and inked[0] >= lines["note"][0] - 3 - 6, inked[::20]
    value_x, _, value_base = LIST_VALUES[look.name]["background"]
    box = (value_x - 2, value_base - 16, 100, 22)  # "Theme default", in the text colour
    rows = ink_rows(image, box, pixel(image, value_x - 4, value_base - 2), look.color("text"))
    assert abs(rows[-1] + 1 - value_base) <= TEXT_SLACK


# ---- the colours ------------------------------------------------------------------------------

def test_the_surfaces_are_the_looks_colours(drawn):
    """F2, L2, L5, L11, L12: the dialog's background (Midnight's glows), the nav and the
    foot over it, the nav's current item, the foot's rule and the page's, OK, Cancel and the
    words of Reset."""
    dialog, look, image = drawn
    for x, y in ((230, 8), (600, 300), (945, 535)):
        assert near(pixel(image, x, y), dialog_bg(look, x, y)), (x, y)
    for x, y, key in ((100, 270, "navBg"), (160, 590, "footBg")):
        assert near(pixel(image, x, y), over(look, key, x, y)), key
    assert near(pixel(image, 207, 270), look.color("border"), 0)  # the nav's rule
    assert near(pixel(image, 206, 270), over(look, "navBg", 206, 270))
    assert near(pixel(image, 208, 270), dialog_bg(look, 208, 270))
    x, y, w, h = painted(look, "item")
    assert near(pixel(image, x + 3, y + h // 2), look.color("accentSoft"))
    assert near(pixel(image, 400, 542), look.color("border"), 0)  # the foot's rule
    assert near(pixel(image, 400, 541), dialog_bg(look, 400, 541))
    assert near(pixel(image, 400, 543), over(look, "footBg", 400, 543))
    x, y, w, h = painted(look, "ok")
    assert near(pixel(image, x + 6, y + h // 2), look.color("accent"))
    x, y, w, h = painted(look, "cancel")
    under = over(look, "footBg", x + 6, y + h // 2)
    assert near(pixel(image, x + 6, y + h // 2), over(look, "field", 0, 0, under=under))
    assert near(pixel(image, x, y + h // 2), look.color("border"), 0)
    assert near(pixel(image, x + w - 1, y + h // 2), look.color("border"), 0)
    x, y, w, h = painted(look, "reset")
    background = over(look, "footBg", x, y)
    assert near(pixel(image, x + 2, y + 2), background)  # no fill
    assert inked_like(image, (x + 8, y, w - 16, h), background, look.color("accentText"))


def cover_mean(name, box):
    """The mean colour of the look ``name``'s picture as it covers a box of ``box``'s size,
    as CSS's object-fit: cover crops it: worked out here with PIL, from the picture's file,
    not through themes.preview_file, which the card uses too (review)."""
    with Image.open(Path(themes.__file__).parent / "previews" / f"{name}.png") as source:
        picture = np.asarray(source.convert("RGB"), dtype=float)
    height, width, _ = picture.shape
    scale = max(box[2] / width, box[3] / height)
    left = (width - box[2] / scale) / 2
    top = (height - box[3] / scale) / 2
    crop = picture[round(top):round(height - top), round(left):round(width - left)]
    return crop.reshape(-1, 3).mean(axis=0)


def mini_colour(theme, key, x, y, width, height, under=None):
    """The colour the token ``key`` of ``theme``'s miniature paints at (x, y) of a thumbnail
    ``width`` by ``height``, over its background, or over ``under``."""
    preview = theme.preview
    if under is None:
        under = (Color.parse(preview["bg"]) if preview["bg"].startswith("#")
                 else _midnight_bg(x, y, width, height))
    return Color.parse(preview[key]).over(under)


def curve_at(look, card, column):
    """Where the miniature's plot line crosses its strip's ``column``-th px, from its left,
    by the mockup: its box, 11 px high, centred in the strip less its padding, which Chrome
    sets on whole px, and the line on its 100 by 20 grid stretched to it. A row, in px."""
    (x0, y0, w, h), _ = BOXES[look.name][f"card.{card}.thumb"]
    gap = themes.theme(card).preview["gap"]
    left = x0 + 2 * gap + 28 + 4
    top = math.floor(y0 + h - gap - 16 + 2.5 + 0.5)
    width = w - 4 * gap - 58 - 8
    along = (math.floor(left + 0.5) + column + 0.5 - math.floor(left + 0.5)) / width * 100
    points = ((2, 18), (28, 13), (52, 8), (74, 5), (98, 3.5))
    for (xa, ya), (xb, yb) in zip(points, points[1:], strict=False):
        if xa <= along <= xb:
            return top + (ya + (yb - ya) * (along - xa) / (xb - xa)) / 20 * 11
    raise ValueError(column)


def line_centre(image, look, card, column, panel):
    """Where the plot line's ink is, down the strip's ``column``-th px: the rows' middle,
    each row counted by how much of the line's colour it has over the strip's."""
    (x0, y0, w, h), _ = BOXES[look.name][f"card.{card}.thumb"]
    gap = themes.theme(card).preview["gap"]
    x = math.floor(x0 + 2 * gap + 28 + 4 + 0.5) + column
    top = math.floor(y0 + h - gap - 16 + 0.5)
    accent = Color.parse(themes.theme(card).preview["accent"])
    span = apart(accent, panel)
    rows = range(top, top + 16)
    weights = [min(1.0, apart(pixel(image, x, row), panel) / span) for row in rows]
    return sum((row + 0.5) * weight for row, weight in zip(rows, weights, strict=True)) / sum(
        weights)


def test_each_card_shows_its_own_look(drawn):
    """F3, L6: each card's window in its own look's colours: its title strip and mark, its
    ribbon, its panels and their lines and selected row, its plot's line, and its picture,
    the design's render of its 3D view, cropped as CSS crops it."""
    dialog, look, image = drawn
    for card in themes.NAMES:
        theme = themes.theme(card)
        gap = theme.preview["gap"]
        (x0, y0, w, h), _ = BOXES[look.name][f"card.{card}.thumb"]
        # The ribbon, the browser's foot, the properties' foot: the panels' colour.
        for x, y in ((w / 2, 12.5), (gap + 14, h - gap - 3), (w - gap - 15, h - gap - 3)):
            found = pixel(image, math.floor(x0 + x), math.floor(y0 + y))
            assert near(found, mini_colour(theme, "panel", x, y, w, h)), (card, x, y)
        panel = mini_colour(theme, "panel", gap + 14, h - gap - 3, w, h)
        # The browser's first line, 2 px high from 4 px in, and its selected row.
        line, row = 17 + gap + 4, 17 + gap + 4 + 2 + 3 + 2 + 3
        for (x, y), key in (((gap + 7, line + 1.5), "line"), ((gap + 13, row + 2.5), "sel")):
            found = pixel(image, math.floor(x0 + x), math.floor(y0 + y))
            assert near(found, mini_colour(theme, key, x, y, w, h, panel)), (card, key)
        accent = Color.parse(theme.preview["accent"])
        assert near(pixel(image, math.floor(x0 + 6), math.floor(y0 + 4)), accent, 4), card
        title = Color.parse(theme.preview["title"])
        if title.a:
            assert near(pixel(image, math.floor(x0 + 40), math.floor(y0 + 4)), title), card
        # The plot's line, in its accent, on the strip under the picture.
        left, centre = gap + 28 + gap, w - 4 * gap - 58
        strip = (x0 + left + 4, y0 + h - gap - 16 + 2, centre - 8, 12)
        assert inked_like(image, strip, channels(panel), accent), card
        assert abs(line_centre(image, look, card, 12, panel) - curve_at(look, card, 12)) <= 0.3
        # The picture, cropped to cover its box, over the plot strip.
        box = (left + 1, 17 + gap + 1, centre - 2, h - 17 - 3 * gap - 16 - 2)
        drawn_mean = np.array([[pixel(image, x0 + box[0] + i, y0 + box[1] + j)
                                for i in range(round(box[2]))] for j in range(round(box[3]))],
                              dtype=float).reshape(-1, 3).mean(axis=0)
        assert np.abs(drawn_mean - cover_mean(card, box)).max() <= 12, card


def _midnight_bg(x, y, width, height):
    """Midnight's miniature's background at (x, y) of a thumbnail ``width`` by ``height``: its
    glow laid across it, over its colour."""
    preview = themes.theme("midnight").preview
    from flexus.gui.themes import css

    bg = css.background(preview["bg"])
    [glow] = bg.layers
    reach = math.hypot((x + 0.5 - glow.cx * width) / glow.rx, (y + 0.5 - glow.cy * height)
                       / glow.ry)
    first, last = glow.stops
    t = min(max((reach - first.at) / (last.at - first.at), 0.0), 1.0)
    alpha = first.color.a + (last.color.a - first.color.a) * t
    return Color(first.color.r, first.color.g, first.color.b, alpha).over(bg.color)


def test_a_cards_window_is_the_same_in_every_dialogs_look(opened):
    """F3, R3.2d: only its corners and its rings are the dialog's: the Graphite card's window
    is the same in Daylight's, Graphite's and Midnight's dialog, laid out alike."""
    pictures = []
    for name in ("daylight", "graphite", "midnight"):
        window, dialog = opened(choose=name)
        x, y, w, h = BOXES[name]["card.graphite.thumb"][1]
        image = dialog.grab().toImage()
        pictures.append(np.array([[pixel(image, i, j) for i in range(x, x + w)]
                                  for j in range(y, y + h)]))
        dialog.reject()
    corner = 11  # the dialogs' corners differ: Midnight's are 10 px round
    for picture in pictures[1:]:
        same = np.abs(picture.astype(int) - pictures[0]).max(axis=-1) == 0
        same[:corner, :corner] = same[:corner, -corner:] = True
        same[-corner:, :corner] = same[-corner:, -corner:] = True
        assert same.all()


def test_the_checked_card_is_ringed_and_dotted_in_the_accent(drawn):
    """F4, L6: the look shown's card in a 2 px ring of the accent, the others in 1 px of the
    border, just outside the window; its radio 4 px of the accent round a hole, the others 1
    px of the faint colour, at 100 %."""
    dialog, look, image = drawn
    for card in themes.NAMES:
        x, y, w, h = painted(look, f"card.{card}.thumb")
        middle = y + h // 2
        if card == look.name:
            for px in (x - 1, x - 2, x + w, x + w + 1):
                assert near(pixel(image, px, middle), look.color("accent"), 0), (card, px)
            for py in (y - 1, y - 2, y + h, y + h + 1):
                assert near(pixel(image, x + w // 2, py), look.color("accent"), 0), (card, py)
            outside = (x - 3, middle)
        else:
            assert near(pixel(image, x - 1, middle), look.color("border"), 0), card
            assert near(pixel(image, x + w // 2, y + h), look.color("border"), 0), card
            outside = (x - 2, middle)
        assert near(pixel(image, *outside), dialog_bg(look, *outside)), card
        # Its window's corners cut round as the dialog's look rounds them: what shows there
        # is the ring, or the dialog, not the window's own colour (Drafting's are square).
        corner = pixel(image, x, y)
        own = mini_colour(themes.theme(card), "title" if card != "midnight" else "panel", 0,
                          0, w, h)
        under = min(apart(corner, ring) for ring in (look.color("accent"),
                                                    look.color("border"),
                                                    dialog_bg(look, x, y)))
        if look.px("thumbR"):
            assert under < apart(corner, own), (card, corner)
        else:
            assert near(corner, own, 12) or card == "midnight", (card, corner)
        # The radio's middle row: its ring's outer pixel smoothed, as the circle's edge
        # crosses it; then the ring's own; then the hole, of the dialog's background.
        rx, ry, rw, rh = painted(look, f"card.{card}.radio")
        row = ry + rh // 2
        ring = 4 if card == look.name else 1
        edge = look.color("accent" if card == look.name else "faint")
        assert near(pixel(image, rx, row), edge, 12), card
        for column in range(rx + 1, rx + ring):
            assert near(pixel(image, column, row), edge, 0), (card, column)
        for column in range(rx + ring + 1, rx + rw - ring - 1):  # the hole, its edges aside
            assert near(pixel(image, column, row), dialog_bg(look, column, row)), (card, column)
        # The hole's edge, all but a sliver of it clear: a ring of 4.5 or 1.5 px, not taken
        # down to whole pixels, would cover half of it.
        for column in (rx + ring, rx + rw - ring - 1):
            hole = dialog_bg(look, column, row)
            assert apart(pixel(image, column, row), hole) <= apart(edge, hole) // 4, (card, column)
        assert near(pixel(image, rx + rw - 1, row), edge, 12), card


def matching(opened, name):
    """The dialog in the look ``name`` with Match Windows on, Windows in its mode, and a
    picture of it."""
    scheme = themes.theme(name).scheme
    window, dialog = opened(Hints(DARK if scheme == "dark" else LIGHT), match=True,
                            **{scheme: name})
    assert window.look == Look(name)
    return dialog, dialog.grab().toImage()


def test_the_switch_off_and_on(drawn, opened):
    """F5, L7: off, its 1 px border and its knob at the left in the muted colour, on a clear
    track; on, border and track in the accent, the knob at the right in the colour on it."""
    dialog, look, image = drawn
    x, y, w, h = painted(look, "switch")
    muted = look.color("muted")
    for edge in ((x + w // 2, y), (x + w // 2, y + h - 1)):  # its border, top and foot
        assert near(pixel(image, *edge), muted, 0), edge
    assert near(pixel(image, x + w // 2, y + 1), dialog_bg(look, x + w // 2, y + 1))
    assert near(pixel(image, x + 10, y + 10), muted, 0)  # the knob, 4 px in, 12 across
    assert near(pixel(image, x + 3, y + 10), dialog_bg(look, x + 3, y + 10))  # beside it
    assert near(pixel(image, x + 26, y + 10), dialog_bg(look, x + 26, y + 10))  # the track
    dialog.reject()
    dialog, image = matching(opened, look.name)
    accent = look.color("accent")
    for inside in ((x + w // 2, y), (x + w // 2, y + 2), (x + 10, y + 10), (x + 18, y + 10)):
        assert near(pixel(image, *inside), accent, 0), inside  # border and track
    assert near(pixel(image, x + 26, y + 10), look.color("onAccent"), 0)  # the knob, at right


def test_the_mode_lists_fade_as_the_mockups_do(drawn, opened):
    """F6, L7, L10: while Match Windows is off, Light and Dark's words and the lists' chevrons
    at 55 %, the lists, border, field and value as one, at 38.5 %; on, as the others."""
    dialog, look, image = drawn
    for name in ("light", "dark"):
        box = dialog.page.light if name == "light" else dialog.page.dark
        x, y, w, h = at(dialog, box)
        x, y, w, h = x + 1, y + 1, w - 2, h - 2  # inside its margin
        bg = dialog_bg(look, x + w // 2, y + h // 2)
        field = over(look, "field", 0, 0, 0.385, bg)
        assert near(pixel(image, x + w // 2, y), over(look, "border", 0, 0, 0.385, bg)), name
        assert near(pixel(image, x + w // 2 + 20, y + h // 2), field), name
        assert inked_like(image, (x + 11, y + 4, 40, h - 8), channels(field),
                          Color(*channels(look.color("text")), 0.385).over(bg)), name
        chevron = (x + w - 23, y + (h - 14) // 2, 14, 14)
        assert inked_like(image, chevron, channels(field), look.color("muted"), 0.55), name
    label_x, _, base = BASELINES[look.name]["light.label"]
    bg = dialog_bg(look, label_x, base)
    assert inked_like(image, (label_x, base - 12, 30, 15), bg, look.color("muted"), 0.55)
    dialog.reject()
    dialog, image = matching(opened, look.name)
    x, y, w, h = at(dialog, dialog.page.light)
    x, y, w, h = x + 1, y + 1, w - 2, h - 2
    assert near(pixel(image, x + w // 2, y), look.color("border"), 0)
    assert near(pixel(image, x + w // 2 + 20, y + h // 2), over(look, "field", x + w // 2,
                                                                y + h // 2))
    assert inked_like(image, (label_x, base - 12, 30, 15), bg, look.color("muted"))


def test_the_section_labels_follow_the_looks_case(drawn):
    """F7, L4: "THEME" and "3D VIEW" in capitals, but in Drafting, in small capitals: no
    letter or digit as high as a capital of its font, as Chrome makes all small capitals of
    a font that has none (review: the "3" was drawn at full size)."""
    dialog, look, image = drawn
    font = look.label_font(600)
    capital = QFont(font)
    capital.setCapitalization(QFont.Capitalization.MixedCase)
    cap_height = _ink_height(capital, "T")
    small = look.token("lblCaps") == "all-small-caps"
    for key, width in (("theme", 70), ("view", 70)):
        x, _, base = BASELINES[look.name][key]
        background = pixel(image, x - 2, base + 3)
        rows = ink_rows(image, (x, base - 16, width, 19), background, look.color("muted"))
        high = rows[-1] - rows[0] + 1
        if small:
            assert high <= 0.85 * cap_height, (key, high, cap_height)
        else:
            assert high >= cap_height - 1, (key, high, cap_height)



def _ink_height(font, text):
    image = QImage(80, 60, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    painter.setFont(font)
    painter.setPen(Qt.GlobalColor.black)
    painter.drawText(QPointF(10, 40), text)
    painter.end()
    rows = [y for y in range(60) if any(image.pixelColor(x, y).red() < 128 for x in range(80))]
    return rows[-1] - rows[0] + 1


def same_words(here, wanted, behind, slack):
    """Whether words drawn here (rows of RGB pixels) are the words ``wanted``, drawn in the
    font, colour and place they should have, over ``behind``. On Windows, pixel for pixel
    within ``slack``, as its hinted glyphs land on whole px. Elsewhere glyphs land between
    px (Linux CI's lighter hinting) and the screen antialiases them otherwise than an image
    does (on ubuntu-latest a word inks 15 to 26 % more than its reference, and its strongest
    ink can be 27 levels off), so only: their ink's box to a px each side, and their
    strongest ink as near as 40, which a wrong size or place, or a colour far off, still
    breaks. A weight is held only on Windows, whose four CI jobs run
    the exact check. Returns (whether, what differs)."""
    if sys.platform == "win32":
        worst = int(np.abs(here - wanted).max())
        return worst <= slack, worst
    behind = np.array(channels(behind))
    boxes, strongest = [], []
    for found in (here, wanted):
        far = np.abs(found - behind).max(axis=-1)
        inked = far > 40
        rows, columns = np.flatnonzero(inked.any(axis=1)), np.flatnonzero(inked.any(axis=0))
        if not len(rows):
            return False, "no ink"
        boxes.append(np.array([columns[0], rows[0], columns[-1], rows[-1]]))
        y, x = np.unravel_index(far.argmax(), far.shape)
        strongest.append(found[y, x])
    shift = int(np.abs(boxes[0] - boxes[1]).max())
    tone = int(np.abs(strongest[0] - strongest[1]).max())
    return shift <= 1 and tone <= 40, (shift, tone)


def test_the_titles_font(drawn):
    """F8, L4: "Appearance" in the look's heading font, 20 px at 600, Midnight's Space
    Grotesk at 600 on its weight axis, which has no named 600: drawn as that font draws it."""
    dialog, look, image = drawn
    font = look.font(20, 600, "head")
    assert font.families()[0] == look.theme.families("head")[0]
    if look.name == "midnight":
        assert font.families()[0] == "Space Grotesk"
        assert font.variableAxisValue(QFont.Tag("wght")) == 600
    x, _, base = BASELINES[look.name]["heading"]
    reference = QImage(200, 40, QImage.Format.Format_ARGB32)
    behind = pixel(image, x - 4, base - 30)
    reference.fill(image.pixelColor(x - 4, base - 30))
    painter = QPainter(reference)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(font)
    painter.setPen(look.color("text"))
    painter.drawText(QPointF(4, 30), "Appearance")
    painter.end()
    drawn_here = np.array([[pixel(image, x - 4 + i, base - 30 + j) for i in range(200)]
                           for j in range(40)])
    wanted = np.array([[pixel(reference, i, j) for i in range(200)] for j in range(40)])
    slack = 2 + (apart(behind, look.color("text")) // 8 if look.name == "midnight" else 0)
    same, differs = same_words(drawn_here, wanted, behind, slack)
    assert same, differs


#: The words the dialog paints, besides the heading, as §3.5 sets them: where the mockup
#: puts them (BASELINES, or LIST_VALUES for a list's value), what they say, and their size,
#: weight and colour.
WORDS = (("nav", "Appearance", "fs", 600, "text"),
         ("intro", "Choose how Flexus looks. Changes show straight away, and Cancel puts the "
                   "old look back.", "fs", 400, "muted"),
         ("match", "Match Windows light and dark mode", "fs", 600, "text"),
         ("match.note", "When this is on, Flexus changes look whenever Windows switches "
                        "between light and dark.", "fsSm", 400, "muted"),
         ("card.graphite.name", "Graphite", "fs", 600, "text"),
         ("card.graphite.desc", "Dark, neutral", "fsSm", 400, "muted"),
         ("reset", "Reset to defaults", "fs", 500, "accentText"),
         ("scale", "Theme default · {}", "fs", 400, "text"),
         ("background", "Theme default", "fs", 400, "text"))


def test_each_word_is_in_its_font_its_colour_and_its_place(drawn):
    """F1, F8, L4: every word painted, held to the same words drawn here in §3.5's font and
    colour where the mockup puts them, as test_the_titles_font holds the heading: the nav's,
    the intro, Match Windows and its note, a card's name and description, Reset's and the
    3D view's lists' values (review: their fonts, colours and places had no test). Chrome
    lays them out in 64ths of a px, which the mockup's three places round."""
    dialog, look, image = drawn
    for key, text, size, weight, color in WORDS:
        if key in ("scale", "background"):
            spot = LIST_VALUES[look.name][key]
            text = text.format(look.theme.dialog["cmapName"])
        else:
            spot = BASELINES[look.name][key]
        x, base = (round(v * 64) / 64 for v in spot[:2])
        font, ink = look.font(size, weight), look.color(color)
        left, top = math.floor(x) - 4, math.floor(base) - 14
        width, high = math.ceil(QFontMetricsF(font).horizontalAdvance(text)) + 8, 19
        behind = image.pixelColor(left, top)
        reference = QImage(width, high, QImage.Format.Format_ARGB32)
        reference.fill(behind)
        painter = QPainter(reference)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(font)
        painter.setPen(ink)
        painter.drawText(QPointF(x - left, base - top), text)
        painter.end()
        here = np.array([[pixel(image, left + i, top + j) for i in range(width)]
                         for j in range(high)])
        wanted = np.array([[pixel(reference, i, j) for i in range(width)] for j in range(high)])
        slack = 2 + (apart(behind, ink) // 8 if look.name == "midnight" else 0)
        same, differs = same_words(here, wanted, pixel(image, left, top), slack)
        assert same, (key, differs)


def stroke_widths(image, ink, background):
    """How wide each run of inked pixels is, along each row of ``image``, counting a pixel
    by how far it is from ``background`` towards ``ink``: a stroke's width, in pixels, where
    the row crosses it square."""
    ink, background = np.array(channels(ink)), np.array(channels(background))
    span = np.abs(ink - background).max()
    pixels = np.array([[channels(image.pixelColor(x, y)) for x in range(image.width())]
                       for y in range(image.height())], dtype=float)
    share = np.clip(np.abs(pixels - background).max(axis=-1) / span, 0, 1)
    runs = []
    for row in share:
        inked = row > 0.05
        edges = np.flatnonzero(np.diff(np.r_[0, inked.astype(int), 0]))
        for start, end in zip(edges[::2], edges[1::2], strict=True):
            runs.append(row[start:end].sum())
    return runs


def test_icons_are_stroked_as_the_mockup_scales_them(opened):
    """F9, L5, L10: the Settings mockup's icons scale their stroke with them: the nav's, 18
    px, 1.35 px wide, the lists' chevrons, 14 px, 1.05 px; at four times the size, 5.4 and
    4.2 device px."""
    window, dialog = opened(choose="daylight")
    look = window.look
    item, box = dialog.nav.items[0], dialog.page.scale
    chevron = box.box.translated(box.box.width() - 23, (box.box.height() - 14) / 2)
    # The nav's icon's circle at its right, where its sides stand upright, clear of its
    # filled half; and the chevron, whole.
    for widget, area, ink, under, wanted in (
            (item, QRectF(10 + 13, (item.height() - 18) / 2 + 6, 5, 6), "accentText",
             "accentSoft", 5.4),
            (box, QRectF(chevron.left(), chevron.top(), 14, 14), "muted", "field", 4.2)):
        image = QImage(round(area.width() * 4), round(area.height() * 4),
                       QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(4)
        image.fill(look.color(under))
        widget.render(image, QPoint(0, 0), area.toAlignedRect())
        widths = stroke_widths(image, look.color(ink), look.color(under))
        if widget is box:  # its lines run at 45°: across one, a row cuts √2 times its width
            widths = [w / math.sqrt(2) for w in widths]
        widths = [w for w in widths if w > 2]  # not where a row grazes a curve or an end
        middle = sorted(widths)[len(widths) // 2]
        assert abs(middle - wanted) <= 0.6, (type(widget).__name__, middle)


# ---- at 125 % and 150 % ------------------------------------------------------------------------

#: Run in a child, offscreen, at the scale QT_SCALE_FACTOR gives: the dialog in each look as
#: its mockup draws it, a picture of it, and where Chrome lays out what has a rule or a
#: border, in its client px.
SCALED = r"""
import json, sys
from PySide6.QtCore import QRect
from flexus.gui.qt import boot
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.settings import SettingsDialog
from flexus.gui.qt.window import MainWindow

app = boot.application()
facts = {}


class Quiet:
    def __getattr__(self, name):
        raise RuntimeError(name)


def box(rect):
    return [rect.x(), rect.y(), rect.width(), rect.height()]


for name in ("daylight", "drafting", "graphite", "midnight"):
    appearance = Appearance(None)
    appearance.choose(name)
    window = MainWindow(dialogs=Quiet(), settings=None, appearance=appearance)
    window.show()
    dialog = SettingsDialog(appearance, window)
    restyle_all(dialog, window.look)
    dialog.show()
    opened_high = dialog.height()  # fitted to the screen as it opened
    dialog.fit(QRect(0, 0, 4000, 4000))  # the offscreen screen is too short at 150 %
    for _ in range(10):
        app.processEvents()
    image = dialog.grab().toImage()
    path = sys.argv[1] + f"/{name}.png"
    image.save(path)
    parts = dialog.page.parts
    cancel = dialog.cancel_button
    facts[name] = {"size": [image.width(), image.height()], "ratio": image.devicePixelRatio(),
                   "opened": opened_high,
                   "room": app.primaryScreen().availableGeometry().height(),
                   "path": path, "rule": box(parts["rule"]), "scale": box(parts["scale"]),
                   "background": box(parts["background"]), "light": box(parts["light"]),
                   "switch": box(parts["switch"]), "radio": box(parts[f"card.{name}.radio"]),
                   "cancel": [*cancel.mapTo(dialog, cancel.rect().topLeft()).toTuple(),
                              cancel.width(), cancel.height()],
                   "buttons": [[*b.mapTo(dialog, b.rect().topLeft()).toTuple(), b.width(),
                                b.height()] for b in (dialog.reset_button, dialog.ok_button,
                                                      cancel)]}
    dialog.reject()
    window.close()
print(json.dumps(facts))
"""


def device(v, ratio):
    """The device pixel Chrome puts an edge laid out at ``v`` px on: halves up."""
    return math.floor(v * ratio + 0.5)


def crisp(samples, color, near_row):
    """Whether, of ``samples`` across a rule or border, one alone is ``color``, at or within a
    pixel of ``near_row`` (their index), and those beside it have nothing of it: each is the
    colour beyond it, what lies on that side, not a blend of the border into it (review: a
    border smeared over two device rows, a quarter into the next, passed as long as that
    row wasn't the border's colour)."""
    hits = [i for i, found in enumerate(samples) if apart(found, color) <= NEAR]
    if len(hits) != 1 or abs(hits[0] - near_row) > 1:
        return False
    hit = hits[0]
    return (all(apart(samples[i], color) > 2 * NEAR for i in (hit - 1, hit + 1))
            and apart(samples[hit - 1], samples[hit - 2]) <= NEAR
            and apart(samples[hit + 1], samples[hit + 2]) <= NEAR)


def across(image, x, y, along_x=False, reach=3):
    """The pixels of ``image`` across a rule at (x, y), ``reach`` each side: down, or with
    ``along_x``, along the row."""
    return [pixel(image, x + i, y) if along_x else pixel(image, x, y + i)
            for i in range(-reach, reach + 1)]


@pytest.mark.parametrize("scale, size", [("1.25", (1198, 748)), ("1.5", (1437, 897))])
def test_the_dialog_at_125_and_150_percent(tmp_path, scale, size):
    """T-125, L13: at Windows' 125 % and 150 %, every rule and border is one device pixel of
    its colour, as Chrome draws one, none smeared over two, where Chrome draws it or a device
    pixel from it: the nav's, the foot's and the page's rules, the lists' and Cancel's edges,
    the switch's top; the checked radio's ring whole device pixels; the words of the lists
    and of the foot's buttons inside them. In a child, offscreen: nothing shows."""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=scale,
               FLEXUS_VIEWPORT="none")
    out = subprocess.run([sys.executable, "-c", SCALED, str(tmp_path)], capture_output=True,
                         encoding="utf-8", errors="replace", env=env, cwd=tmp_path,
                         timeout=300)
    assert out.returncode == 0, out.stderr
    ratio = float(scale)
    for name, found in json.loads(out.stdout.splitlines()[-1]).items():
        look = Look(name)
        assert tuple(found["size"]) == size and found["ratio"] == ratio, name
        # As it opened, as high as the screen has room for (533 px at 150 %), or 598: give
        # or take the platform's rounding of a window to whole device pixels.
        room = min(598, found["room"])
        assert room - 3 <= found["opened"] <= room, (name, found["opened"], found["room"])
        image = QImage(found["path"])
        border, reach = look.color("border"), 3
        rules = {"the page's rule": (round(500 * ratio), device(found["rule"][1], ratio)),
                 "the foot's rule": (round(400 * ratio), device(542, ratio))}
        for key in ("scale", "background", "cancel"):
            x, y, w, h = found[key]
            rules[f"{key}'s top"] = (round((x + w / 2) * ratio), device(y, ratio))
            rules[f"{key}'s foot"] = (round((x + w / 2) * ratio), device(y + h, ratio) - 1)
        for where, (x, y) in rules.items():
            assert crisp(across(image, x, y), border, reach), (name, where, across(image, x, y))
        sides = {"the nav's rule": (device(207, ratio), round(300 * ratio))}
        for key in ("scale", "background", "cancel"):
            x, y, w, h = found[key]
            sides[f"{key}'s left"] = (device(x, ratio), round((y + h / 2) * ratio))
        for where, (x, y) in sides.items():
            samples = across(image, x, y, along_x=True)
            assert crisp(samples, border, reach), (name, where, samples)
        x, y, w, _ = found["switch"]
        samples = across(image, round((x + w / 2) * ratio), device(y, ratio))
        assert crisp(samples, look.color("muted"), reach), (name, "the switch", samples)
        # The checked radio's ring, 4.5 px, whole device pixels: 5 at 125 % and 6 at 150 %.
        x, y, w, h = found["radio"]
        row = round((y + h / 2) * ratio)
        left = device(x, ratio)
        ring = [apart(pixel(image, left + i, row), look.color("accent")) <= 2 * NEAR
                for i in range(1, 9)]
        wanted = math.floor(4.5 * ratio + 1e-6) - 1  # its first pixel smoothed, as a curve's
        assert ring[:wanted] == [True] * wanted and not ring[wanted + 1], (name, ring)
        # Nothing of a word outside its box: the lists' values, the foot's buttons' words
        # (OK's are in the colour on the accent, which shows only on it).
        reset, _, cancel = found["buttons"]
        for key, (x, y, _, h) in (("light", found["light"]), ("scale", found["scale"]),
                                  ("background", found["background"]), ("reset", reset),
                                  ("cancel", cancel)):
            ink = look.color("accentText" if key == "reset" else "text")
            for py in (math.floor(y * ratio) - 2, math.ceil((y + h) * ratio) + 1):
                for px in range(round((x + 12) * ratio), round((x + 40) * ratio)):
                    assert apart(pixel(image, px, py), ink) > 40, (name, key, px, py)
