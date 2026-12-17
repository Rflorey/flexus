"""The look the app is drawn in (flexus.gui.qt.look), held to the mockups and to CSS.

Shadows are drawn as CSS blurs them, at any display scale, Midnight's glow round Run among
them; cards' borders, the 3D view's gradient and Drafting's small-capital labels as the
mockups draw them; fonts at the mockups' px on any platform, and Midnight's titles at 600;
the look's palette and style sheet in use, the boxes' arrows and the ticked check box drawn,
and a font or colour given to a panel reaching what it holds.

What each should be is worked out here from the looks' CSS, not with the app's own
painting: a shadow as the box's coverage of each pixel, blurred by SciPy; a gradient from
its stops; a colour laid over another as a browser lays it.
"""

import json
import math
import os
import subprocess
import sys
import textwrap

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontInfo, QImage, QPainter, QPalette
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QLabel, QPushButton,
                               QSpinBox, QStyle, QStyleOptionButton, QVBoxLayout, QWidget)
from scipy import ndimage

from flexus.gui import themes
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import PanelHeader, RibbonGroup, restyle_all
from flexus.gui.qt.look import Look, Style, apply, fill_background, own_style, paint_shadows
from flexus.gui.qt.study import StudySettingsDialog
from flexus.gui.qt.window import BROWSER_WIDTH, MainWindow
from flexus.gui.themes import Color, css

from .null_viewport import NullViewport

WIDTH, HEIGHT = 1440, 900  # the mockups' window
#: How far a colour drawn may be from the CSS's, in each channel: the gradients' rounding.
NEAR = 3
#: The display scales a shadow is drawn at: Windows' 100 % to 200 %.
RATIOS = (1.0, 1.25, 1.5, 1.75, 2.0)
#: How many times finer than a pixel a box's round corners are worked out.
FINE = 16


# ---- helpers ---------------------------------------------------------------------------------

def pixel(image, x, y):
    found = image.pixelColor(x, y)
    return found.red(), found.green(), found.blue()


def near(found, color, within=NEAR):
    return all(abs(a - b) <= within
               for a, b in zip(found, (color.r, color.g, color.b), strict=True))


def as_color(qcolor):
    return Color(qcolor.red(), qcolor.green(), qcolor.blue(), qcolor.alphaF())


def at(window, widget):
    """``widget``'s place in the window: (x, y, width, height)."""
    corner = widget.mapTo(window, QPoint(0, 0))
    return corner.x(), corner.y(), widget.width(), widget.height()


def alpha_of(image):
    """A premultiplied ARGB32 QImage's alpha, 0 to 1, as rows of an array."""
    bits = np.frombuffer(image.constBits(), np.uint32, image.sizeInBytes() // 4)
    rows = bits.reshape(image.height(), image.bytesPerLine() // 4)[:, :image.width()]
    return (rows >> 24).astype(float) / 255


def covered(box, radius, ratio, origin, size):
    """How much of each device pixel of a grid ``size`` (columns, rows) from ``origin`` a
    box (x, y, width, height, in px) with round corners of ``radius`` px covers, 0 to 1:
    exactly along its sides, and round its corners from points FINE times finer."""
    x, y, w, h = (v * ratio for v in box)
    r = min(radius * ratio, w / 2, h / 2)
    columns, rows = size
    lefts, tops = origin[0] + np.arange(columns), origin[1] + np.arange(rows)
    found = np.outer(np.clip(np.minimum(tops + 1, y + h) - np.maximum(tops, y), 0, 1),
                     np.clip(np.minimum(lefts + 1, x + w) - np.maximum(lefts, x), 0, 1))
    if r <= 0:
        return found
    corners = (((x, y), (x + r, y + r)), ((x + w, y), (x + w - r, y + r)),
               ((x + w, y + h), (x + w - r, y + h - r)), ((x, y + h), (x + r, y + h - r)))

    def inside(px, py):
        ok = (px >= x) & (px <= x + w) & (py >= y) & (py <= y + h)
        for (kx, ky), (cx, cy) in corners:
            square = ((min(kx, cx) <= px) & (px <= max(kx, cx))
                      & (min(ky, cy) <= py) & (py <= max(ky, cy)))
            ok &= ~square | ((px - cx) ** 2 + (py - cy) ** 2 <= r * r)
        return ok

    for (kx, ky), (cx, cy) in corners:
        c0 = max(math.floor(min(kx, cx)) - origin[0], 0)
        c1 = min(math.ceil(max(kx, cx)) - origin[0], columns)
        r0 = max(math.floor(min(ky, cy)) - origin[1], 0)
        r1 = min(math.ceil(max(ky, cy)) - origin[1], rows)
        if c1 <= c0 or r1 <= r0:
            continue
        px = origin[0] + c0 + (np.arange((c1 - c0) * FINE) + 0.5) / FINE
        py = origin[1] + r0 + (np.arange((r1 - r0) * FINE) + 0.5) / FINE
        fine = inside(px[np.newaxis, :], py[:, np.newaxis])
        found[r0:r1, c0:c1] = fine.reshape(r1 - r0, FINE, c1 - c0, FINE).mean(axis=(1, 3))
    return found


def css_shadow(box, radius, shadow, ratio, origin, size):
    """The alpha CSS gives ``shadow`` of a box with corners of ``radius``, on the device
    pixels of a grid: the box offset and grown by the spread, its corners too, blurred by a
    Gaussian of half the blur radius. The box, painted over it, hides what is under it."""
    x, y, w, h = box
    s = shadow.spread
    grown = (x + shadow.x - s, y + shadow.y - s, w + 2 * s, h + 2 * s)
    mask = covered(grown, radius + s if radius > 0 else 0.0, ratio, origin, size)
    sigma = shadow.blur / 2 * ratio
    blurred = ndimage.gaussian_filter(mask, sigma, mode="constant") if sigma else mask
    return blurred * shadow.color.a


def around(box, shadows, ratio):
    """A grid of device pixels wide enough round ``box`` for its ``shadows``: (origin,
    size)."""
    x, y, w, h = box
    reach = 2 * max(s.blur + s.spread + max(abs(s.x), abs(s.y)) for s in shadows) + 4
    origin = (math.floor((x - reach) * ratio), math.floor((y - reach) * ratio))
    return origin, (math.ceil((x + w + reach) * ratio) - origin[0],
                    math.ceil((y + h + reach) * ratio) - origin[1])


def css_shadows_at(box, radius, shadows, points):
    """The ``shadows`` of a box, at each of ``points`` (x, y) of the window at 100 %: for
    each, a list of (colour, alpha), from the bottom one up, to lay over what is below."""
    origin, size = around(box, shadows, 1.0)
    grids = [(s.color, css_shadow(box, radius, s, 1.0, origin, size)) for s in reversed(shadows)]
    return [[(color, grid[y - origin[1], x - origin[0]]) for color, grid in grids]
            for x, y in points]


def app_shadow(box, radius, shadows, ratio, origin, size, shift=(0.0, 0.0)):
    """The alpha the app paints ``shadows`` of the box with, on the same grid, as a widget
    on a screen of that pixel ratio paints them, its painter moved by ``shift`` px."""
    image = QImage(*size, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(0)
    painter = QPainter(image)
    painter.translate(QPointF(-origin[0] / ratio + shift[0], -origin[1] / ratio + shift[1]))
    paint_shadows(painter, QRectF(*box), (radius,) * 4, shadows, ratio)
    painter.end()
    return alpha_of(image)


def css_at(look, x, y, width, height, layers=()):
    """The colour CSS paints at pixel (x, y) of a window ``width`` by ``height``: the look's
    rootBg, its glows over its colour, and ``layers``, (Color, alpha) from the bottom up."""
    bg = css.background(look.token("rootBg"))
    color = bg.color
    for layer in reversed(bg.layers):
        reach = math.hypot((x + 0.5 - layer.cx * width) / layer.rx,
                           (y + 0.5 - layer.cy * height) / layer.ry)
        first, last = layer.stops
        t = min(max((reach - first.at) / (last.at - first.at), 0.0), 1.0)
        color = Color(first.color.r, first.color.g, first.color.b,
                      first.color.a + (last.color.a - first.color.a) * t).over(color)
    for layer, alpha in layers:
        color = Color(layer.r, layer.g, layer.b, alpha).over(color)
    return color


def window_in(qtbot, dialogs, settings, name):
    """The window in the look ``name``, at the mockups' size, laid out as it starts, and a
    picture of it."""
    look = Look(name)
    appearance = Appearance(None)
    appearance.choose(name)
    window = MainWindow(dialogs=dialogs, settings=settings, viewports=NullViewport,
                        appearance=appearance)
    qtbot.addWidget(window)
    window.setMinimumSize(0, 0)
    window.resize(WIDTH, HEIGHT - round(look.px("titleH")))
    with qtbot.waitExposed(window):
        window.show()
    window.reset_layout()
    qtbot.waitUntil(lambda: window.browser.width() == BROWSER_WIDTH, timeout=1000)
    return window, look, window.grab().toImage()


def marks(image, left, right, top, bottom, within=40):
    """Where ``image`` differs from the colour at (left, top), by more than ``within`` in a
    channel, between columns ``left`` and ``right`` and rows ``top`` and ``bottom``: (rows,
    columns) of each such pixel, and that colour."""
    ground = pixel(image, left, top)
    found = [(y, x) for y in range(top, bottom) for x in range(left, right)
             if max(abs(a - b) for a, b in zip(pixel(image, x, y), ground, strict=True))
             > within]
    return np.array(found).reshape(-1, 2).T, ground


# ---- shadows ---------------------------------------------------------------------------------

#: The shadows the window draws, on boxes as large as those that cast them, where they fall
#: between pixels at the display scales: Run in Daylight and Midnight, whose glow is too
#: wide to cut in nine; a card; and an overlay, Midnight's, in a later step.
SHADOWED = [("daylight", "runShadow", (41, 37, 70, 30)),
            ("daylight", "cardShadow", (41, 37, 160, 120)),
            ("midnight", "runShadow", (41, 37, 70, 32)),
            ("midnight", "ovShadow", (41, 37, 90, 40))]


@pytest.mark.parametrize("ratio", RATIOS)
@pytest.mark.parametrize(("name", "token", "box"), SHADOWED,
                         ids=[f"{n}-{t}" for n, t, _ in SHADOWED])
def test_shadows_are_drawn_as_css_blurs_them_at_every_scale(qapp, name, token, box, ratio):
    """Along the box's straight sides, within 2/255 of CSS's at every pixel, the first row
    and column outside the box too; round the corners, as Qt draws curves, within 10/255;
    and as much of it in all, as a picture's 8 bits of alpha hold it."""
    look = Look(name)
    shadows = look.shadows(token)
    radius = look.px("r")
    origin, size = around(box, shadows, ratio)
    wanted = np.zeros((size[1], size[0]))
    for shadow in reversed(shadows):  # the bottom one first, as CSS lays them
        alpha = css_shadow(box, radius, shadow, ratio, origin, size)
        wanted = alpha + wanted * (1 - alpha)
    # What shows round the box, painted over them.
    outside = 1 - covered(box, radius, ratio, origin, size)
    wanted *= outside
    drawn = app_shadow(box, radius, shadows, ratio, origin, size) * outside
    error = np.abs(drawn - wanted) * 255
    # The rows and columns that pass no corner: there, a shadow is the same all along.
    x, y, w, h = box
    xs = (origin[0] + np.arange(size[0]) + 0.5) / ratio
    ys = (origin[1] + np.arange(size[1]) + 0.5) / ratio
    straight = (((xs > x + radius + 2) & (xs < x + w - radius - 2))[np.newaxis, :]
                | ((ys > y + radius + 2) & (ys < y + h - radius - 2))[:, np.newaxis])
    assert error[straight].max() <= 2, f"{error[straight].max():.1f}/255 off along a side"
    assert error.max() <= 10, f"{error.max():.1f}/255 off at a corner"
    assert drawn.sum() == pytest.approx((np.round(wanted * 255) / 255).sum(), rel=0.02)


def test_a_painter_moved_between_pixels_moves_the_shadow_as_far(qapp):
    """As a widget drawn into another's picture is: the shadow's edges stay where CSS puts
    them, between pixels."""
    look = Look("daylight")
    shadows = look.shadows("runShadow")
    box, radius, ratio = (20, 20, 70, 30), look.px("r"), 1.25
    moved = (20.4, 20.4, 70, 30)  # half a pixel at 125 %
    origin, size = around(box, shadows, ratio)
    drawn = app_shadow(box, radius, shadows, ratio, origin, size, shift=(0.4, 0.4))
    wanted = css_shadow(moved, radius, shadows[0], ratio, origin, size)
    outside = 1 - covered(moved, radius, ratio, origin, size)
    assert np.abs((drawn - wanted) * outside).max() * 255 <= 3


@pytest.mark.parametrize("name", ["daylight", "midnight"])
def test_runs_shadow_is_drawn_round_it_in_the_window(qtbot, dialogs, settings, name):
    """Daylight's blue shadow just under Run; Midnight's cyan ring round it and its glow
    under it and beside it, as fea-midnight.webp shows them."""
    window, look, image = window_in(qtbot, dialogs, settings, name)
    x, y, w, h = box = at(window, window.command_bar.run_button)
    ribbon = at(window, window.ribbon)[1]
    below = [(x + w // 2, row) for row in range(y + h, min(y + h + 3, ribbon))]
    beside = [(x + w, y + h // 2), (x - 3, y + h // 2)]
    spots = below + beside
    found = css_shadows_at(box, look.px("r"), look.shadows("runShadow"), spots)
    for (px_x, px_y), layers in zip(spots, found, strict=True):
        wanted = css_at(look, px_x, px_y, image.width(), image.height(), layers)
        assert near(pixel(image, px_x, px_y), wanted), (px_x, px_y, wanted)
    # Where it shows: just under Run in both; in Midnight, its glow further down, its ring
    # and glow beside it, and its glow to its left.
    for spot in below[:1] + (below[2:] + beside if name == "midnight" else []):
        bare = css_at(look, *spot, image.width(), image.height())
        assert not near(pixel(image, *spot), bare, 6), spot


@pytest.mark.parametrize("name", ["daylight", "midnight"])
def test_run_while_off_shows_no_shadow_through_it_and_fades_its_own(qtbot, dialogs, settings,
                                                                     name):
    """While an analysis runs, Run is off and fades (chrome.FADED), as CSS fades an element
    with opacity: inside, the accent at that opacity over the window, none of its shadow
    showing through it (review: Daylight's was (109,149,238) for CSS's (148,177,240)); round
    it, its shadow fades as much."""
    from flexus.gui.qt.chrome import FADED

    window, look, lit = window_in(qtbot, dialogs, settings, name)
    run = window.command_bar.run_button
    x, y, w, h = box = at(window, run)
    window.run_action.setEnabled(False)
    qtbot.waitUntil(lambda: not run.isEnabled(), timeout=1000)
    image = window.grab().toImage()
    size = image.width(), image.height()
    inside = (x + w - 4, y + h // 2)  # right of its word, clear of the icon and the word
    wanted = css_at(look, *inside, *size, [(as_color(look.color("accent")), FADED)])
    assert near(pixel(image, *inside), wanted, 4), (inside, pixel(image, *inside), wanted)
    below = (x + w // 2, y + h)
    bare = css_at(look, *below, *size)
    if name == "daylight":  # one shadow, so fading it is fading each layer
        [layers] = css_shadows_at(box, look.px("r"), look.shadows("runShadow"), [below])
        faded = css_at(look, *below, *size, [(color, alpha * FADED) for color, alpha in layers])
        assert near(pixel(image, *below), faded), (below, faded)
    shade = sum(abs(a - b) for a, b in zip(pixel(image, *below), (bare.r, bare.g, bare.b),
                                           strict=True))
    full = sum(abs(a - b) for a, b in zip(pixel(lit, *below), (bare.r, bare.g, bare.b),
                                          strict=True))
    assert 0 < shade < full  # faded, not gone


def test_a_cards_shadow_falls_below_it(qtbot, dialogs, settings):
    """Daylight's cardShadow, 0 1px 2px: a shade just below the Browser, less beside it,
    as CSS draws it."""
    window, look, image = window_in(qtbot, dialogs, settings, "daylight")
    x, y, w, h = box = at(window, window.browser)
    below, beside = (x + w // 2, y + h), (x + w, y + h // 2)
    spots = [below, (x + w // 2, y + h + 1), beside]
    found = css_shadows_at(box, look.px("cardR"), look.shadows("cardShadow"), spots)
    for (px_x, px_y), layers in zip(spots, found, strict=True):
        wanted = css_at(look, px_x, px_y, image.width(), image.height(), layers)
        assert near(pixel(image, px_x, px_y), wanted, 2), (px_x, px_y, wanted)
    assert sum(pixel(image, *below)) < sum(pixel(image, *beside)) - 6


# ---- borders and gradients -------------------------------------------------------------------

@pytest.mark.parametrize("name", ["daylight", "midnight"])
def test_a_cards_border_is_its_outermost_pixels(qtbot, dialogs, settings, name):
    """CSS draws a border inside the box: its 1 px are the card's outermost row and column,
    wholly the border's colour."""
    window, look, image = window_in(qtbot, dialogs, settings, name)
    assert look.px("cardBw") == 1
    border = look.theme.color("border")
    x, y, w, h = at(window, window.browser)
    for px_x, px_y in ((x, y + h // 2), (x + w - 1, y + h // 2), (x + w // 2, y),
                       (x + w // 2, y + h - 1)):
        assert near(pixel(image, px_x, px_y), border), (px_x, px_y)


@pytest.mark.parametrize("name", ["daylight", "graphite", "midnight"])
def test_the_3d_views_gradient_runs_from_its_top_down(qtbot, dialogs, settings, name):
    """vpBg, a linear gradient at 180deg: its first stop at the card's top, its last at the
    bottom, as CSS lays it across the card."""
    window, look, image = window_in(qtbot, dialogs, settings, name)
    [line] = css.background(look.token("vpBg")).layers
    assert line.angle == 180
    first, last = line.stops
    x, y, w, h = at(window, window.viewport_card)
    bar_bottom = at(window, window.view.bar)[1] + window.view.bar.height()
    for px_y in (bar_bottom + 4, y + h // 2, y + h - 5):
        t = (px_y + 0.5 - y) / h
        wanted = Color(*(round(a + (b - a) * t) for a, b in zip(
            (first.color.r, first.color.g, first.color.b),
            (last.color.r, last.color.g, last.color.b), strict=True)))
        assert near(pixel(image, x + w - 24, px_y), wanted), (px_y, wanted)


def test_gradients_run_at_the_angle_css_gives(qapp):
    """CSS's angles: 180deg from the top down, 90deg from left to right, 0deg from the
    bottom up."""
    for angle, start, end in ((180, (50, 0), (50, 99)), (90, (0, 50), (99, 50)),
                              (0, (50, 99), (50, 0))):
        image = QImage(100, 100, QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        fill_background(painter, QRectF(0, 0, 100, 100), css.background(
            f"linear-gradient({angle}deg, #FF0000 0%, #0000FF 100%)"))
        painter.end()
        assert near(pixel(image, *start), Color(255, 0, 0), 6), angle
        assert near(pixel(image, *end), Color(0, 0, 255), 6), angle


# ---- fonts -----------------------------------------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_fonts_are_the_mockups_px(qapp, name):
    """13 px is 13 px: the mockups' sizes in CSS px are Qt's device-independent pixels, and
    Drafting's 12.5 is drawn at 13."""
    look = Look(name)
    for size in ("fs", "fsSm", "lblSize", 16):
        assert QFontInfo(look.font(size)).pixelSize() == math.floor(look.px(size) + 0.5), size
    apply(qapp, look)
    assert QFontInfo(qapp.font()).pixelSize() == math.floor(look.px("fs") + 0.5)


def test_fonts_are_the_mockups_px_where_qts_inch_is_72_px(tmp_path):
    """As on macOS, or where QT_FONT_DPI says so: still 13 px for 13 px, not 10."""
    code = textwrap.dedent("""
        import json
        from PySide6.QtGui import QFontInfo, QGuiApplication
        app = QGuiApplication([])
        from flexus.gui import themes
        from flexus.gui.qt.look import Look
        sizes = {name: [QFontInfo(Look(name).font(size)).pixelSize()
                        for size in ("fs", "fsSm", 16)] for name in themes.NAMES}
        print(json.dumps([app.primaryScreen().logicalDotsPerInchY(), sizes]))
    """)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_FONT_DPI="72")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, encoding="utf-8",
                         errors="replace", env=env, cwd=tmp_path, timeout=120)
    assert out.returncode == 0, out.stderr
    dpi, sizes = json.loads(out.stdout.splitlines()[-1])
    assert dpi == 72
    for name in themes.NAMES:
        look = Look(name)
        assert sizes[name] == [math.floor(look.px(s) + 0.5) for s in ("fs", "fsSm", 16)], name


def drawn(font, text, width=240, height=48):
    """``text`` drawn black on white in ``font``: a QImage."""
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    painter.setFont(font)
    painter.setPen(Qt.GlobalColor.black)
    painter.drawText(QRectF(6, 0, width - 12, height), Qt.AlignmentFlag.AlignVCenter, text)
    painter.end()
    rows = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes())
    return 255 - rows.reshape(height, image.bytesPerLine())[:, :width * 4:4].astype(int)


def test_midnights_titles_are_space_grotesk_at_600(qapp):
    """Its variable font has named weights of 500 and 700 but none of 600, which the
    mockups' titles ask for: drawn on its weight axis, between the two, not as either."""
    look = Look("midnight")
    title = look.font(16, 600, "head")
    assert title.families()[0] == "Space Grotesk"
    assert title.variableAxisValue(QFont.Tag("wght")) == 600
    medium, semibold, bold = (int(drawn(look.font(16, weight, "head"), "Member B7").sum())
                              for weight in (500, 600, 700))
    gap = bold - medium
    assert medium + gap / 4 < semibold < bold - gap / 4, (medium, semibold, bold)


def ink_rows(font, text):
    """How many rows of pixels ``text`` drawn in ``font`` inks."""
    rows = np.nonzero((drawn(font, text, 200, 60) > 96).any(axis=1))[0]
    return rows[-1] - rows[0] + 1


def test_drafting_writes_its_section_labels_in_small_capitals(qtbot, dialogs, settings):
    """lblCaps all-small-caps: every letter a small capital, lower than a capital. The other
    looks write them in capitals."""
    window, look, _ = window_in(qtbot, dialogs, settings, "drafting")
    labels = [header.label for header in window.findChildren(PanelHeader)]
    labels += [group.label for group in window.ribbon.findChildren(RibbonGroup)]
    assert len(labels) > 4
    for label in labels:
        assert label.text() == label.text().lower() != label.text().upper(), label.text()
        assert label.font().capitalization() == QFont.Capitalization.SmallCaps, label.text()
    # Drawn, a word in small capitals is lower than one capital of the same font.
    font = labels[0].font()
    capitals = QFont(font)
    capitals.setCapitalization(QFont.Capitalization.MixedCase)
    assert ink_rows(font, "model") < 0.85 * ink_rows(capitals, "M")
    for name in ("daylight", "graphite", "midnight"):
        other = Look(name)
        assert other.label_text("Properties") == "PROPERTIES"
        assert other.label_font().capitalization() == QFont.Capitalization.MixedCase


# ---- the app's palette, style sheet and style --------------------------------------------------

@pytest.mark.parametrize("name", themes.NAMES)
def test_the_palette_is_the_looks(qapp, name):
    look = Look(name)
    qapp.setPalette(QPalette())  # Qt's own, to start from
    apply(qapp, look)
    palette = qapp.palette()
    roles = QPalette.ColorRole
    for role, key in ((roles.WindowText, "text"), (roles.Text, "text"),
                      (roles.ButtonText, "text"), (roles.Base, "panel"),
                      (roles.Highlight, "accent"), (roles.HighlightedText, "onAccent"),
                      (roles.PlaceholderText, "faint")):
        assert palette.color(role) == look.color(key), (role, key)
    assert palette.color(QPalette.ColorGroup.Disabled, roles.WindowText) == look.color("faint")


def test_text_the_sheet_leaves_alone_is_drawn_in_the_looks_colour(qtbot, dialogs, settings):
    """The 3D view's Show, Mode and Exaggeration take their colour from the palette: in
    Graphite, its light text on the dark card, not Qt's own dark text."""
    window, look, _ = window_in(qtbot, dialogs, settings, "graphite")
    [show] = [label for label in window.view.bar.findChildren(QLabel)
              if label.text().strip() == "Show"]
    qtbot.waitUntil(show.isEnabled, timeout=1000)  # once the view is up: faint till then
    image = window.grab().toImage()
    x, y, w, h = at(window, show)
    lightest = max((pixel(image, px_x, px_y) for px_y in range(y, y + h)
                    for px_x in range(x, x + w)), key=sum)
    assert near(lightest, as_color(look.color("text")), 8), lightest


def test_every_looks_style_sheet_reads(qapp, qtlog):
    """Qt drops a whole style sheet it can't read, saying so only in a warning: then every
    box and button would be Qt's own."""
    for name in themes.NAMES:
        look = Look(name)
        apply(qapp, look)
        button = QPushButton("OK")
        button.setDefault(True)
        button.resize(80, 30)
        button.ensurePolished()
        image = button.grab().toImage()
        # The sheet's default button: the look's accent.
        assert near(pixel(image, 6, 15), as_color(look.color("accent"))), name
    unread = [record.message for record in qtlog.records if "Could not parse" in record.message]
    assert not unread


def arrow_marks(image):
    """The ink of a box's arrow: what differs from the box's field, in the part of the box
    its arrow sits in, clear of the border and its corners."""
    w, h = image.width(), image.height()
    (rows, columns), field = marks(image, w - 26, w - 6, 3, h - 3)
    return rows, columns, field


@pytest.mark.parametrize("name", themes.NAMES)
def test_drop_down_and_number_boxes_have_their_arrows(qtbot, name):
    """The mockups' chevD, 14 px, muted, 9 px in from a drop-down's right edge and halfway
    down; faint where the box is off. A number box has chevU over chevD, in the same place
    (the mockups have none: designed here)."""
    look = Look(name)
    apply(QApplication.instance(), look)
    host = QWidget()
    qtbot.addWidget(host)
    column = QVBoxLayout(host)
    combo, off, number = QComboBox(), QComboBox(), QSpinBox()
    for box in (combo, off):
        box.addItems(["Model", "Deformed shape"])
        box.setFixedWidth(160)
        column.addWidget(box)
    off.setEnabled(False)
    number.setRange(1, 99)
    number.setValue(4)
    number.setFixedWidth(120)
    column.addWidget(number)
    with qtbot.waitExposed(host):
        host.show()
    for box, color in ((combo, "muted"), (off, "faint")):
        image = box.grab().toImage()
        rows, columns, field = arrow_marks(image)
        assert len(rows), (name, color)
        assert abs((columns.min() + columns.max() + 1) / 2 - (image.width() - 16)) <= 1
        assert abs((rows.min() + rows.max() + 1) / 2 - image.height() / 2) <= 1.5
        darkest = max((pixel(image, c, r) for r, c in zip(rows, columns, strict=True)),
                      key=lambda p: sum(abs(a - b) for a, b in zip(p, field, strict=True)))
        assert near(darkest, as_color(look.color(color)), 24), (name, color, darkest)
    image = number.grab().toImage()
    rows, columns, _ = arrow_marks(image)
    middle = image.height() / 2
    assert rows.min() < middle - 2 and rows.max() > middle + 2  # one arrow over the other
    assert abs((columns.min() + columns.max() + 1) / 2 - (image.width() - 16)) <= 1


def test_the_arrows_are_found_whatever_the_temp_folder_is_called(qtbot, tmp_path,
                                                                 monkeypatch):
    """The arrows' folder is a temp folder, under the person's profile on Windows, whose name
    may hold an apostrophe or an accented letter. Qt can't read those in a style sheet's
    url(), and drops every rule from there on, so the sheet names the folder through a
    search path instead (review: a profile such as José's or O'Brien's lost the styling)."""
    import tempfile

    from flexus.gui.qt import look as looks

    folder = tmp_path / "Zoë O'Brien (José)"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    monkeypatch.setattr(looks, "_ARROWS", None)
    daylight = Look("daylight")
    try:
        sheet = looks.style_sheet(daylight)
        assert "Brien" not in sheet and "Jos" not in sheet
        apply(QApplication.instance(), daylight)
        host = QWidget()
        qtbot.addWidget(host)
        column = QVBoxLayout(host)
        combo, default = QComboBox(), QPushButton("OK")
        combo.addItems(["Model", "Deformed shape"])
        combo.setFixedWidth(160)
        default.setDefault(True)
        default.setFixedSize(80, 30)
        column.addWidget(combo)
        column.addWidget(default)
        with qtbot.waitExposed(host):
            host.show()
        rows, _, _ = arrow_marks(combo.grab().toImage())
        assert len(rows)  # the arrow, from the folder the search path names
        # A rule well after the arrows': the sheet was read to its end.
        assert near(pixel(default.grab().toImage(), 6, 15), as_color(daylight.color("accent")))
    finally:
        monkeypatch.undo()
        looks.style_sheet(daylight)  # the search path back to the app's own folder


@pytest.mark.parametrize("name", themes.NAMES)
def test_a_ticked_check_box_is_filled_with_the_accent(qtbot, name):
    """The study dialog's Planar frame, ticked: a box of the accent with the tick in
    onAccent. The looks are applied one after another, so each is drawn by the style the
    first made, kept."""
    look = Look(name)
    apply(QApplication.instance(), look)
    dialog = StudySettingsDialog({"planar": True, "self_weight": False,
                                  "elements_per_member": 4, "modes": 6})
    qtbot.addWidget(dialog)
    restyle_all(dialog, look)
    with qtbot.waitExposed(dialog):
        dialog.show()
    box = dialog.planar
    option = QStyleOptionButton()
    box.initStyleOption(option)
    mark = box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box)
    image = box.grab().toImage()
    # Inside the box, clear of the tick, which runs from its left middle to its top right.
    assert near(pixel(image, mark.left() + 4, mark.top() + 4),
                as_color(look.color("accent"))), name


def test_a_change_of_look_keeps_the_apps_style(qapp):
    """Under a style sheet, Qt wraps the app's style: the Style is found in it and kept,
    taking each new look, rather than a new one made and every widget polished twice."""
    apply(qapp, Look("daylight"))
    style = own_style(qapp)
    assert isinstance(style, Style)
    for name in ("midnight", "graphite", "drafting", "daylight", "midnight"):
        apply(qapp, Look(name))
        assert own_style(qapp) is style and style.look == Look(name)


def test_a_font_or_colour_given_to_a_panel_reaches_what_it_holds(qtbot):
    """With a style sheet in use, Qt passes neither on unless told to: then a label in a
    panel given a colour, or a font of its own, would keep the app's."""
    apply(QApplication.instance(), Look("graphite"))
    panel = QWidget()
    qtbot.addWidget(panel)
    column = QVBoxLayout(panel)
    label, check = QLabel("Elements per member"), QCheckBox("Planar")
    column.addWidget(label)
    column.addWidget(check)
    with qtbot.waitExposed(panel):
        panel.show()
    panel.setFont(Look("drafting").font(20, 600))
    palette = panel.palette()
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#FF0000"))
    panel.setPalette(palette)
    for widget in (label, check):
        assert QFontInfo(widget.font()).pixelSize() == 20
        assert widget.font().families()[0] == "IBM Plex Sans"
    image = label.grab().toImage()
    reds = sum(1 for y in range(image.height()) for x in range(image.width())
               if pixel(image, x, y)[0] > 200 and pixel(image, x, y)[1] < 60)
    assert reds > 50


@pytest.mark.parametrize("ratio", [1.0, 1.25])
def test_an_opaque_borders_edge_is_painted_once(qapp, ratio):
    """paint_bordered: under an opaque border the fill stops halfway under it, as Chrome keeps
    a background from bleeding past its border, so the box's smoothed edge is the border's
    alone, as one fill of the box draws it (review: the switch's ends, on, were too full
    where both painted them, up to 0.25 off)."""
    from flexus.gui.qt.look import paint_bordered, rounded

    color, box = QColor("#2563eb"), QRectF(4, 4, 36, 20)
    alphas = []
    for paint in (lambda painter: paint_bordered(painter, box, 10, color, color),
                  lambda painter: painter.fillPath(rounded(box, (10.0,) * 4), color)):
        image = QImage(round(44 * ratio), round(28 * ratio),
                       QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(ratio)
        image.fill(0)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint(painter)
        painter.end()
        alphas.append(alpha_of(image))
    assert np.abs(alphas[0] - alphas[1]).max() <= 0.08


def test_the_keyboard_ring_is_crisp_wherever_its_button_stands(qapp):
    """At 125 % a button can stand between device pixels: its ring is drawn on them, as a
    border is, 2 whole device rows along each side, not smeared over three (review)."""
    from flexus.gui.qt.chrome import paint_ring

    image = QImage(100, 50, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(1.25)
    image.fill(0)
    painter = QPainter(image)
    paint_ring(painter, QRectF(10.2, 7.6, 60, 24), (6.0,) * 4, QColor("#2563eb"))
    painter.end()
    alpha = alpha_of(image)
    middle = alpha[:, 40]  # down through the middle of the top and bottom sides
    inked = middle[middle > 0.02]
    assert len(inked) == 4 and (inked > 0.98).all(), middle[middle > 0.02]

