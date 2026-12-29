"""The look the Qt app is drawn in: one of flexus.gui.themes's four, made into Qt's fonts,
colours, palette and style sheet, and the painting that a style sheet can't do.

Look wraps a theme with what the window's own widgets ask for: a token in px, a QColor, a
font by size and weight in the look's families, and the section labels' small capitals or
capitals. apply() makes a look the app's: Fusion as the style, which draws the same on every
platform and takes a style sheet faithfully, the look's palette and font, and the style
sheet for the widgets Qt draws itself, such as tables, boxes and menus. The window's chrome
(flexus.gui.qt.chrome) draws itself, with the functions here: fill_background paints a CSS
background, Midnight's glows too; paint_box a card or button, its corners rounded as CSS
rounds them; paint_shadows the soft shadows CSS puts under some of them. For what is laid
out to the half pixel, as the Settings dialog is, snapped, rule and paint_bordered put a
box's edges, a rule and a border on the device's own pixels, as Chrome does at any scale,
and Look.reach and Look.baseline put text on a line as Chrome does. color_title_bar gives a
window's title bar, which Windows draws, the look's colours: caption_color a dialog's.

Sizes are CSS px, which Qt calls device-independent pixels: a 13 px font is 13 px on a
screen at 100 % and 16.25 at 125 %, on any platform, whatever its logical inch. On Windows,
Qt draws fonts at whole pixels, so Drafting's 12.5 px text is drawn at 13.
"""

from __future__ import annotations

import ctypes
import functools
import html
import math
import re
import sys
import tempfile
from pathlib import Path

import numpy as np
from PySide6 import QtGui
from PySide6.QtCore import QByteArray, QDir, QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QGuiApplication, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPalette, QRadialGradient,
                           QRegion, QTransform)
from PySide6.QtWidgets import QProxyStyle, QStyle, QWidget

from .. import themes
from ..themes import css
from . import icons

#: How far apart a label's letters are spaced, as a share of its size: the mockups' 0.06em.
LABEL_SPACING = 0.06
#: How large Chrome makes a small capital in a font that has none: 0.7 of the text's size.
SMALL_CAPS = 0.7
#: The size of a symbol or a unit that keeps its case among small capitals, as a share of the
#: label's, as the mockups' (unitFs); and what marks one in a label: "{φ}", or a subscript, "_{y}".
UNIT_SIZE, MARKED = 0.84, re.compile(r"(_?)\{([^}]*)\}")
#: The height of a line of text, as a share of its size, where the mockups set none: their
#: line-height of 1.35.
LINE_HEIGHT = 1.35
#: Chrome lays boxes out in 64ths of a px.
LAYOUT_UNIT = 64
#: How finely a shadow's edges are placed on the device's pixels: to a 64th of one.
_PLACES = 64
#: The look apply() last made the app's, if any.
_CURRENT = None
#: Where the style sheet's arrows are kept, as SVG files, while the app runs: made when
#: first needed, and removed as the app ends.
_ARROWS = None
#: The name the style sheet gives that folder (a QDir search path), so no folder's own name
#: is written in the sheet: Qt can't read a url() with an apostrophe or an accented letter
#: in it, as a temp folder under a profile such as O'Brien's or José's has, and then drops
#: every rule from there on.
ARROWS_PREFIX = "flexusarrows"


@functools.cache
def load_fonts():
    """Give Qt the bundled fonts, once: the families it found in them."""
    found = []
    for entry in themes.fonts():
        data = themes.font_file(entry["file"]).read_bytes()
        found += QFontDatabase.applicationFontFamilies(
            QFontDatabase.addApplicationFontFromData(QByteArray(data)))
    return tuple(dict.fromkeys(found))


@functools.cache
def _variable_weights():
    """The bundled families whose font is variable, as Midnight's Space Grotesk: the
    lightest and heaviest weights its weight axis gives, by family."""
    return {entry["family"]: (entry["weights"][0], entry["weights"][-1])
            for entry in themes.fonts() if len(entry["weights"]) > 1}


@functools.cache
def _named_weight(family, weight):
    """The weight of the heaviest of ``family``'s named instances, such as Medium, that is no
    heavier than ``weight``: one Qt has as a style of its own."""
    load_fonts()
    named = [QFontDatabase.weight(family, style) for style in QFontDatabase.styles(family)]
    return max((w for w in named if 0 < w <= weight), default=weight)


def logical_dpi():
    """How many px Qt counts to the inch when it turns a font's points into px: 96 on Windows
    at any scale, 72 on macOS, or what QT_FONT_DPI says."""
    screen = QGuiApplication.primaryScreen()
    return screen.logicalDotsPerInchY() if screen is not None else 96.0


def unhinted(font):
    """``font`` with its glyphs' advances left as the font gives them, not rounded to whole
    px, which is how Chrome sets text: for text painted to the mockups, where Qt's rounding
    would put a word several px short or long. Returns the font."""
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def qcolor(color):
    """A themes.Color as a QColor."""
    return QColor(color.r, color.g, color.b, round(color.a * 255))


def layout_units(v):
    """``v`` px as Chrome lays it out: down to a 64th of a px."""
    return math.floor(v * LAYOUT_UNIT + 1e-6) / LAYOUT_UNIT


def half_up(v):
    """``v`` to the whole px, halves up, as Chrome paints a box's edge at 100 %."""
    return math.floor(v + 0.5)


class Look:
    """One of the four looks, for Qt: ``Look("graphite")``."""

    def __init__(self, name):
        self.theme = themes.theme(name)
        self.name = name

    def __repr__(self):
        return f"Look({self.name!r})"

    def __eq__(self, other):
        return isinstance(other, Look) and other.name == self.name

    def __hash__(self):
        return hash(self.name)

    @property
    def label(self):
        return self.theme.label

    @property
    def dark(self):
        return self.theme.dark

    def token(self, key):
        return self.theme.token(key)

    def px(self, key):
        """A token that is a length, in px; or a number of px, as it is."""
        if isinstance(key, (int, float)):
            return float(key)
        return css.length(self.token(key))

    def color(self, key):
        """A token that is one colour, as a QColor."""
        return qcolor(self.theme.color(key))

    def background(self, key):
        """A background token, read: css.Background."""
        return css.background(self.token(key))

    def solid(self, key):
        """The one colour a background token shows most: its colour, or for a gradient its
        last stop, as a QColor. For what must be one colour, such as the title bar."""
        bg = self.background(key)
        if bg.color is not None:
            return qcolor(bg.color)
        return qcolor(bg.layers[-1].stops[-1].color)

    def radii(self, key):
        return css.radii(self.token(key))

    def shadows(self, key):
        return css.shadows(self.token(key))

    def font(self, size="fs", weight=400, role="ui"):
        """A font of the look's ``role`` families ("ui", "mono" or "head"), ``size`` px or the
        token so named, and ``weight`` (400 regular to 700 bold), at that weight exactly where
        the family's font is variable."""
        families = list(self.theme.families(role))
        font = QFont()
        font.setFamilies(families)
        font.setPointSizeF(self.px(size) * 72 / logical_dpi())  # 72 points to the inch
        font.setWeight(QFont.Weight(weight))
        span = _variable_weights().get(families[0])
        if span is not None and span[0] <= weight <= span[1]:
            # Its weight axis set to the weight, as Midnight's titles' 600, which no named
            # instance has. The font itself asks for the named one below, Medium, as asking
            # for more makes Windows embolden it as well.
            font.setWeight(QFont.Weight(_named_weight(families[0], weight)))
            font.setVariableAxis(QFont.Tag("wght"), weight)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        return font

    def label_font(self, weight=600, size="lblSize"):
        """The font of a section label, "PROPERTIES" or "Result": the labels' size, letters
        spaced 0.06em apart, and for Drafting, small capitals (label_text gives them)."""
        font = self.font(size, weight)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, LABEL_SPACING * self.px(size))
        if css.label_case(self.theme) == "small-caps":
            font.setCapitalization(QFont.Capitalization.SmallCaps)
        return font

    def painted_label(self, text, weight=600, size="lblSize"):
        """``text`` as a section label painted on a baseline, and its font: as label_font and
        label_text give them, but for Drafting in capitals at SMALL_CAPS of the size, as
        Chrome draws all small capitals in a font that has none, digits and spaces too, which
        Qt's small capitals keep at full size (the "3" of "3D VIEW")."""
        if css.label_case(self.theme) != "small-caps":
            return self.label_font(weight, size), self.label_text(text)
        font = self.font(SMALL_CAPS * self.px(size), weight)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, LABEL_SPACING * self.px(size))
        return font, text.upper()

    def label_runs(self, text, weight=600, size="lblSize"):
        """``text`` as a section label or a table's heading is painted on one baseline: in pieces,
        (text, font, drop) each, one after another. Its words are as painted_label has them. A
        symbol in braces, as in "Factors {φ}", keeps its case, without the space between letters;
        and what it is with a mark before it, "{f}_{y}", is its subscript, at 0.75 of its size and
        ``drop`` px lower, a fifth of that and 1 px, as the browsers set them."""
        small = css.label_case(self.theme) == "small-caps"
        px = self.px(size) * (UNIT_SIZE if small else 1.0)
        runs, at = [], 0
        for mark in (*MARKED.finditer(text), None):
            words = text[at:mark.start() if mark else None]
            if words:
                font, words = self.painted_label(words, weight, size)
                runs.append((words, font, 0.0))
            if mark:
                below = bool(mark[1])
                runs.append((mark[2], self.font(px * (0.75 if below else 1.0), weight),
                             px / 5 + 1 if below else 0.0))
                at = mark.end()
        return runs

    def label_text(self, text):
        """``text`` as the look writes a section label: in capitals, or for Drafting, in
        lower case, which its small-capitals font draws as all small capitals."""
        return text.upper() if css.label_case(self.theme) == "upper" else text.lower()

    def line(self, size="fs"):
        """The height of a line of text of ``size`` (px, or the token), as the mockups set
        it, 1.35 times the size, laid out as Chrome lays it out."""
        return layout_units(LINE_HEIGHT * self.px(size))

    def reach(self, size="fs", role="ui"):
        """How far the look's ``role`` font, at ``size``, reaches above its baseline and
        below it, in whole px, as Chrome rounds them: Inter 13 px (13, 3), whatever px Qt
        draws it at."""
        above, below, units = themes.reach(self.theme.families(role)[0])
        px = self.px(size)
        return half_up(px * above / units), half_up(px * below / units)

    def baseline(self, top, line, size="fs", role="ui"):
        """Where Chrome puts the baseline of text of ``size`` in a line ``line`` px high from
        ``top``: the font's whole-px height centred in the line, the half left over taken
        down to the px above."""
        above, below = self.reach(size, role)
        return top + math.floor((line - above - below) / 2) + above


# ---- painting ------------------------------------------------------------------------------

def rounded(rect, corners):
    """A QPainterPath of ``rect`` with its corners (top-left, top-right, bottom-right,
    bottom-left) rounded as CSS rounds them, too large ones scaled down to fit."""
    tl, tr, br, bl = css.clamp(corners, rect.width(), rect.height())
    path = QPainterPath()
    if not any((tl, tr, br, bl)):
        path.addRect(rect)
        return path
    x, y, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    path.moveTo(x + tl, y)
    path.lineTo(r - tr, y)
    path.arcTo(r - 2 * tr, y, 2 * tr, 2 * tr, 90, -90) if tr else path.lineTo(r, y)
    path.lineTo(r, b - br)
    path.arcTo(r - 2 * br, b - 2 * br, 2 * br, 2 * br, 0, -90) if br else path.lineTo(r, b)
    path.lineTo(x + bl, b)
    path.arcTo(x, b - 2 * bl, 2 * bl, 2 * bl, 270, -90) if bl else path.lineTo(x, b)
    path.lineTo(x, y + tl)
    path.arcTo(x, y, 2 * tl, 2 * tl, 180, -90) if tl else path.lineTo(x, y)
    path.closeSubpath()
    return path


def _gradient_brush(layer, box):
    if isinstance(layer, css.Linear):
        # CSS's gradient line: through the centre at the angle, 0deg pointing up, as long as
        # the box's corners need.
        theta = math.radians(layer.angle)
        dx, dy = math.sin(theta), -math.cos(theta)
        half = (abs(box.width() * dx) + abs(box.height() * dy)) / 2
        centre = box.center()
        gradient = QLinearGradient(centre - QPointF(dx, dy) * half, centre + QPointF(dx, dy) * half)
        brush_transform = None
    else:
        # An ellipse: a circle of radius rx, squashed to ry down, centred where it says.
        gradient = QRadialGradient(QPointF(0, 0), layer.rx)
        brush_transform = QTransform().translate(box.left() + layer.cx * box.width(),
                                                 box.top() + layer.cy * box.height())
        brush_transform.scale(1, layer.ry / layer.rx)
    for stop in layer.stops:
        gradient.setColorAt(min(max(stop.at, 0.0), 1.0), qcolor(stop.color))
    brush = QBrush(gradient)
    if brush_transform is not None:
        brush.setTransform(brush_transform)
    return brush


def fill_background(painter, shape, background, box=None):
    """Fill ``shape``, a QRectF or QPainterPath, with ``background`` (css.Background): its
    colour, then its layers from the bottom up, a gradient laid out across ``box`` (the
    shape's bounding box by default), as CSS lays it out across the element."""
    path = shape if isinstance(shape, QPainterPath) else _path(shape)
    box = path.boundingRect() if box is None else box
    if background.color is not None and background.color.a > 0:
        painter.fillPath(path, qcolor(background.color))
    for layer in reversed(background.layers):
        painter.fillPath(path, _gradient_brush(layer, box))


def _path(rect):
    path = QPainterPath()
    path.addRect(rect)
    return path


def paint_box(painter, rect, look, *, fill=None, border=None, widths=None, corners=0.0):
    """Paint a box: ``fill``, a background token or a css.Background or a QColor; a border of
    the colour token ``border``, ``widths`` px wide (a number, or (top, right, bottom, left)
    as css.widths gives); and ``corners``, a radius or a radii token or (tl, tr, br, bl)."""
    if isinstance(corners, str):
        corners = look.radii(corners)
    elif isinstance(corners, (int, float)):
        corners = (float(corners),) * 4
    corners = css.clamp(corners, rect.width(), rect.height())
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    outline = rounded(rect, corners)
    if isinstance(fill, str):
        fill_background(painter, outline, look.background(fill), rect)
    elif isinstance(fill, css.Background):
        fill_background(painter, outline, fill, rect)
    elif isinstance(fill, QColor):
        painter.fillPath(outline, fill)
    if border is not None and widths:
        sides = (float(widths),) * 4 if isinstance(widths, (int, float)) else tuple(widths)
        color = look.color(border) if isinstance(border, str) else border
        if color.alpha() and any(sides):
            if len(set(sides)) == 1:
                w = sides[0]
                inner = rect.adjusted(w / 2, w / 2, -w / 2, -w / 2)
                painter.strokePath(rounded(inner, tuple(max(c - w / 2, 0) for c in corners)),
                                   _pen(color, w))
            else:  # widths that differ, as Drafting's ribbon's rules above and below
                top, right, bottom, left = sides
                painter.setClipPath(outline)
                for part in (QRectF(rect.left(), rect.top(), rect.width(), top),
                             QRectF(rect.right() - right, rect.top(), right, rect.height()),
                             QRectF(rect.left(), rect.bottom() - bottom, rect.width(), bottom),
                             QRectF(rect.left(), rect.top(), left, rect.height())):
                    if part.width() > 0 and part.height() > 0:
                        painter.fillRect(part, color)
    painter.restore()
    return corners


def _edge(v, scale, offset):
    """The device pixel Chrome puts an edge at ``v`` px on: halves up."""
    return math.floor(v * scale + offset + 0.5)


def snapped(painter, rect):
    """``rect`` with its edges on the device pixels Chrome puts a box's edges on, at the
    painter's scale and place: each rounded to the nearest, halves up."""
    t = painter.deviceTransform()
    left, right = (_edge(v, t.m11(), t.dx()) for v in (rect.left(), rect.right()))
    top, bottom = (_edge(v, t.m22(), t.dy()) for v in (rect.top(), rect.bottom()))
    return QRectF((left - t.dx()) / t.m11(), (top - t.dy()) / t.m22(),
                  (right - left) / t.m11(), (bottom - top) / t.m22())


def rule(painter, rect, color):
    """A rule, or one side of a border, as Chrome draws one at any scale: across, whole
    device pixels, at least one, as it takes a border's width down to them; along, its ends
    where a box's edges would be. Drawn on the device's pixels, so never smeared over two
    rows."""
    t = painter.deviceTransform()
    left, top = _edge(rect.left(), t.m11(), t.dx()), _edge(rect.top(), t.m22(), t.dy())
    if rect.height() <= rect.width():
        right = _edge(rect.right(), t.m11(), t.dx())
        bottom = top + max(1, math.floor(rect.height() * t.m22() + 1e-6))
    else:
        bottom = _edge(rect.bottom(), t.m22(), t.dy())
        right = left + max(1, math.floor(rect.width() * t.m11() + 1e-6))
    painter.save()
    painter.setWorldTransform(t.inverted()[0] * painter.worldTransform())
    painter.fillRect(QRectF(left, top, right - left, bottom - top), color)
    painter.restore()


def device_width(painter, width):
    """A border ``width`` px wide as Chrome draws it at the painter's scale: whole device
    pixels, at least one, in px."""
    scale = painter.deviceTransform().m11()
    return max(1, math.floor(width * scale + 1e-6)) / scale


def paint_bordered(painter, rect, radius, fill, border, width=1.0):
    """A box with a border inside it, as Chrome paints one at any scale: its edges snapped
    to the device's pixels, filled with ``fill`` (a QColor, or None), and its border
    ``width`` px wide (device_width) in ``border``, the corners ``radius`` px round outside
    and less the border inside, smoothed. Returns the box inside the border."""
    outer = snapped(painter, rect)
    inset = device_width(painter, width)
    inner = outer.adjusted(inset, inset, -inset, -inset)
    corners = css.clamp((float(radius),) * 4, outer.width(), outer.height())
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if fill is not None:
        # Under an opaque border, the fill stops halfway under it, as Chrome keeps a
        # background from bleeding past its border: the box's smoothed edge is then the
        # border's alone, not painted twice (the switch's ends were too full).
        half = inset / 2 if border.alpha() == 255 else 0.0
        painter.fillPath(rounded(outer.adjusted(half, half, -half, -half),
                                 tuple(max(c - half, 0.0) for c in corners)), fill)
    ring = rounded(outer, corners)
    ring.addPath(rounded(inner, tuple(max(c - inset, 0.0) for c in corners)))
    ring.setFillRule(Qt.FillRule.OddEvenFill)
    painter.fillPath(ring, border)
    painter.restore()
    return inner


def paint_layer(painter, rect, opacity, paint, mask=None):
    """Paint with ``paint(layer)``, a function given a painter, over ``rect`` (in the
    painter's px), as one layer laid over what is under it at ``opacity``, as CSS fades an
    element with opacity: where what it paints overlaps, the colour shown is theirs together,
    faded, not each faded over the other. With ``mask``, a QPainterPath, only what is inside
    it shows, its edges smoothed, as CSS's overflow: hidden cuts an element to its rounded
    corners (a QPainter's clip isn't smoothed). The layer's pixels are the device's, so what
    it snaps to them falls where the painter's own would."""
    t = painter.deviceTransform()
    left = math.floor(min(t.map(rect.topLeft()).x(), t.map(rect.bottomRight()).x()))
    top = math.floor(min(t.map(rect.topLeft()).y(), t.map(rect.bottomRight()).y()))
    right = math.ceil(max(t.map(rect.topLeft()).x(), t.map(rect.bottomRight()).x()))
    bottom = math.ceil(max(t.map(rect.topLeft()).y(), t.map(rect.bottomRight()).y()))
    if right <= left or bottom <= top:
        return
    image = QImage(right - left, bottom - top, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    # As many px to the inch as the screen, so the look's fonts are as large in it.
    per_metre = round(logical_dpi() / 0.0254)
    image.setDotsPerMeterX(per_metre)
    image.setDotsPerMeterY(per_metre)
    layer = QPainter(image)
    layer.setRenderHints(painter.renderHints())
    layer.setWorldTransform(t * QTransform.fromTranslate(-left, -top))
    paint(layer)
    if mask is not None:  # what lies outside it taken away, its edge smoothly
        outside = QPainterPath()
        outside.addRect(rect.united(mask.boundingRect()).adjusted(-2, -2, 2, 2))
        outside.addPath(mask)
        outside.setFillRule(Qt.FillRule.OddEvenFill)
        layer.setRenderHint(QPainter.RenderHint.Antialiasing)
        layer.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        layer.fillPath(outside, QColor(0, 0, 0))
    layer.end()
    painter.save()
    painter.setWorldTransform(t.inverted()[0] * painter.worldTransform())
    painter.setOpacity(painter.opacity() * opacity)
    painter.drawImage(QPointF(left, top), image)
    painter.restore()


def _pen(color, width):
    from PySide6.QtGui import QPen

    pen = QPen(color, width)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    return pen


def paint_shadows(painter, rect, corners, shadows, ratio=None):
    """Paint ``shadows`` (css.shadows) of a box at ``rect`` with ``corners``, as CSS's
    box-shadow does: offset, grown by the spread, and blurred, a Gaussian of half the blur
    radius; the box, painted over them, hides what falls under it. Each is worked out on the
    device's own pixels, at the painter's scale, which ``ratio`` (the screen's pixel ratio)
    needn't repeat, with the box's edges where they fall between them. A box too small to
    cut, such as Run, is shadowed whole; a larger one from a tile cut in nine, whose middle
    row and column stretch, so a card dragged to any size costs nothing to shadow. Inset
    shadows aren't drawn here."""
    corners = css.clamp(corners, rect.width(), rect.height())
    for shadow in reversed(shadows):
        if shadow.inset or shadow.color.a == 0:
            continue
        grown = rect.translated(shadow.x, shadow.y).adjusted(
            -shadow.spread, -shadow.spread, shadow.spread, shadow.spread)
        _paint_shadow(painter, grown, corners, shadow)


def _paint_shadow(painter, grown, corners, shadow):
    """One shadow, of the box grown to ``grown`` with the box's ``corners``, by a painter
    that scales and moves what it draws, as a widget's does, but doesn't turn it."""
    to_device = painter.deviceTransform()
    scale = to_device.m11()
    radii = tuple(c + shadow.spread if c > 0 else 0.0 for c in corners)
    tl, tr, br, bl = radii
    pad = math.ceil(1.5 * shadow.blur)  # how far the blur reaches beyond the shape: 3 sigma
    outer = grown.adjusted(-pad, -pad, pad, pad)
    # Its corners on the device; and how far in from each side the shadow's own corners
    # reach, past which a row or column of it is the same all along.
    near, far = to_device.map(outer.topLeft()), to_device.map(outer.bottomRight())
    first_x, along_x, pieces_x = _axis(near.x(), far.x(), max(tl, bl) + 2 * pad,
                                       max(tr, br) + 2 * pad, scale)
    first_y, along_y, pieces_y = _axis(near.y(), far.y(), max(tl, tr) + 2 * pad,
                                       max(bl, br) + 2 * pad, scale)
    tile = _tile(tuple(round(r, 3) for r in radii), shadow, round(scale, 3), along_x, along_y)
    painter.save()
    # Drawn on the device's pixels, one to one, and only the middle row and column stretched:
    # each the same all along, so stretched as they are, with no smoothing.
    painter.setWorldTransform(to_device.inverted()[0] * painter.worldTransform())
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    for source_x, width, x, stretched_width in pieces_x:
        for source_y, height, y, stretched_height in pieces_y:
            if stretched_width > 0 and stretched_height > 0:
                painter.drawImage(QRectF(first_x + x, first_y + y, stretched_width,
                                         stretched_height),
                                  tile, QRectF(source_x, source_y, width, height))
    painter.restore()


def _axis(start, end, near, far, scale):
    """A shadow along one axis, on the device's pixels, from ``start`` to ``end`` there, its
    corners reaching ``near`` and ``far`` px in from them: the first pixel it touches; where
    it lies in its tile, as (how far into the tile's first pixel it starts, how far short of
    the tile's last pixel's end it stops, the tile's length); and the pieces to draw, as
    (where in the tile, how long, where from the first pixel, how long drawn)."""
    start, end = round(start * _PLACES) / _PLACES, round(end * _PLACES) / _PLACES
    first, last = math.floor(start), math.ceil(end)
    lead, trail = start - first, last - end
    head, tail = math.ceil(lead + near * scale), math.ceil(trail + far * scale)
    length = last - first
    if length < head + 1 + tail:  # too short to cut: drawn whole
        return first, (lead, trail, length), ((0, length, 0, length),)
    return first, (lead, trail, head + 1 + tail), (
        (0, head, 0, head), (head, 1, head, length - head - tail),
        (head + 1, tail, length - tail, tail))


@functools.lru_cache(maxsize=256)
def _tile(radii, shadow, scale, along_x, along_y):
    """The shadow of a box with corners ``radii``, drawn whole on the device's pixels at
    ``scale``, in a tile laid out along each axis as _axis gives it: the box only as long as
    the tile is, where it is cut in nine."""
    (left, right, width), (top, bottom, height) = along_x, along_y
    pad = math.ceil(1.5 * shadow.blur) * scale
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QRectF(left + pad, top + pad, width - left - right - 2 * pad,
                   height - top - bottom - 2 * pad)
    p.fillPath(rounded(shape, tuple(r * scale for r in radii)), QColor(0, 0, 0))
    p.end()
    alpha = _alpha(image)
    sigma = shadow.blur / 2 * scale
    if sigma > 0:
        alpha = _blur(alpha, sigma)
    color = shadow.color
    tile = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    a = np.clip(alpha * color.a, 0, 1)
    argb = ((np.round(a * 255).astype(np.uint32) << 24)
            | (np.round(a * color.r).astype(np.uint32) << 16)
            | (np.round(a * color.g).astype(np.uint32) << 8)
            | np.round(a * color.b).astype(np.uint32))
    _set_pixels(tile, argb)
    return tile


def _alpha(image):
    bits = image.constBits()
    data = np.frombuffer(bits, dtype=np.uint32, count=image.bytesPerLine() * image.height() // 4)
    data = data.reshape(image.height(), image.bytesPerLine() // 4)[:, :image.width()]
    return (data >> 24).astype(np.float64) / 255


def _set_pixels(image, argb):
    data = np.frombuffer(image.bits(), dtype=np.uint32,
                         count=image.bytesPerLine() * image.height() // 4)
    data = data.reshape(image.height(), image.bytesPerLine() // 4)
    data[:, :image.width()] = argb


def _blur(alpha, sigma):
    """A Gaussian blur of an array, one axis then the other."""
    reach = max(1, math.ceil(3 * sigma))
    x = np.arange(-reach, reach + 1)
    kernel = np.exp(-x * x / (2 * sigma * sigma))
    kernel /= kernel.sum()
    padded = np.pad(alpha, reach)
    rows = np.apply_along_axis(np.convolve, 1, padded, kernel, mode="same")
    both = np.apply_along_axis(np.convolve, 0, rows, kernel, mode="same")
    return both[reach:-reach, reach:-reach]


# ---- the title bar ---------------------------------------------------------------------------

#: DwmSetWindowAttribute's attributes for the title bar: dark caption buttons (Windows 10
#: 20H1 on), and the border's, caption's and title's colours (Windows 11 on).
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_BORDER_COLOR, DWMWA_CAPTION_COLOR, DWMWA_TEXT_COLOR = (
    20, 34, 35, 36)


def colorref(color):
    """A QColor as Windows' COLORREF, 0x00BBGGRR."""
    return color.red() | color.green() << 8 | color.blue() << 16


def caption_color(look):
    """The one colour of a dialog's title bar in ``look``: the Settings mockup's title colour
    laid over the dialog's own, as Midnight's see-through one is, since Windows takes an
    opaque one."""
    under = look.background("dlgBg").color or themes.Color(255, 255, 255)
    return qcolor(look.theme.color("titleBg").over(under))


def color_title_bar(window, caption, text, border, dark):
    """Give ``window``'s title bar, which Windows draws, the colours ``caption`` behind it,
    ``text`` for its title, and ``border`` round the window, and dark buttons for a ``dark``
    look. Returns whether Windows took them: only Windows 11 colours a title bar, and only on
    Qt's own Windows platform; elsewhere nothing changes."""
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return False
    hwnd = ctypes.c_void_p(int(window.winId()))
    dwm = ctypes.windll.dwmapi

    def put(attribute, value):
        value = ctypes.c_uint(value)
        return dwm.DwmSetWindowAttribute(hwnd, ctypes.c_uint(attribute), ctypes.byref(value),
                                         ctypes.sizeof(value)) == 0

    put(DWMWA_USE_IMMERSIVE_DARK_MODE, int(dark))
    took = [put(DWMWA_CAPTION_COLOR, colorref(caption)), put(DWMWA_TEXT_COLOR, colorref(text)),
            put(DWMWA_BORDER_COLOR, colorref(border))]
    return all(took)


# ---- the app's style ------------------------------------------------------------------------

class Style(QProxyStyle):
    """Fusion, with the mockups' chevrons for the arrows of menus and lists, and their check
    box, in the look's colours: what the style sheet leaves to the style. (The sheet draws
    the boxes' arrows itself: arrow_image.)"""

    def __init__(self, look):
        super().__init__("Fusion")
        self.look = look
        self.tips = TipBox(self)

    def polish(self, target):
        """Qt's, and a tool tip's label given the TipBox to watch as Qt makes it: Qt polishes
        each new label before it shows, and the TipBox then watches that label alone, as a
        filter on the whole app would see every event the app has (``target`` is a widget, a
        palette or the app, as Qt polishes each)."""
        polished = super().polish(target)
        if isinstance(target, QWidget) and target.metaObject().className() == "QTipLabel":
            target.installEventFilter(self.tips)
        return polished

    def drawPrimitive(self, element, option, painter, widget=None):  # noqa: N802 (Qt's name)
        look = self.look
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        arrows = {QStyle.PrimitiveElement.PE_IndicatorArrowDown: "chevD",
                  QStyle.PrimitiveElement.PE_IndicatorArrowUp: "chevU",
                  QStyle.PrimitiveElement.PE_IndicatorArrowRight: "chevR"}
        if element in arrows:
            color = look.color("muted" if enabled else "faint")
            size = min(option.rect.width(), option.rect.height(), 14)
            rect = QRectF(option.rect).adjusted(0, 0, 0, 0)
            box = QRectF(0, 0, size, size)
            box.moveCenter(rect.center())
            icons.paint(painter, box, arrows[element], color)
            return
        if element == QStyle.PrimitiveElement.PE_IndicatorCheckBox:
            on = bool(option.state & QStyle.StateFlag.State_On)
            box = QRectF(option.rect).adjusted(1, 1, -1, -1)
            side = min(box.width(), box.height())
            box = QRectF(box.left(), box.center().y() - side / 2, side, side)
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            radius = look.px("rSm")
            if on:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(look.color("accent" if enabled else "faint"))
                painter.drawRoundedRect(box, radius, radius)
                icons.paint(painter, box.adjusted(1, 1, -1, -1), "check", look.color("onAccent"),
                            stroke=2.0)
            else:
                painter.setPen(_pen(look.color("faint"), 1.5))
                painter.setBrush(look.color("field") if enabled else Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(box.adjusted(0.75, 0.75, -0.75, -0.75), radius, radius)
            painter.restore()
            return
        super().drawPrimitive(element, option, painter, widget)


def palette(look):
    """The look as Qt's palette, for whatever draws with the palette rather than the style
    sheet: Fusion's own parts, and text in widgets that the sheet leaves alone."""
    pal = QPalette()
    roles = QPalette.ColorRole
    for role, key in ((roles.Window, None), (roles.WindowText, "text"), (roles.Base, "panel"),
                      (roles.AlternateBase, "panelAlt"), (roles.Text, "text"),
                      (roles.Button, "panelAlt"), (roles.ButtonText, "text"),
                      (roles.Highlight, "accent"), (roles.HighlightedText, "onAccent"),
                      (roles.ToolTipBase, "panel"), (roles.ToolTipText, "text"),
                      (roles.PlaceholderText, "faint"), (roles.Link, "accent"),
                      (roles.LinkVisited, "accent"), (roles.BrightText, "onAccent"),
                      (roles.Light, "panel"), (roles.Midlight, "border"), (roles.Mid, "border"),
                      (roles.Dark, "border"), (roles.Shadow, "border")):
        color = look.solid("rootBg") if key is None else look.color(key)
        pal.setColor(role, color)
    for role in (roles.WindowText, roles.Text, roles.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, look.color("faint"))
    return pal


#: How large a box's arrow is drawn, in px, and how wide the part of the box it sits in:
#: the mockups' drop-downs put a 14 px chevron 9 px in from their right edge.
ARROW, ARROW_BUTTON = 14, 30


def arrow_image(name, color):
    """The icon ``name`` drawn ARROW px square in ``color``, as an SVG file a style sheet
    can name, "flexusarrows:<file>": a style sheet takes an image only from a file. The files
    are kept in a folder of the app's own while it runs, which ARROWS_PREFIX names."""
    global _ARROWS
    if _ARROWS is None:
        _ARROWS = tempfile.TemporaryDirectory(prefix="flexus-", ignore_cleanup_errors=True)
    if QDir.searchPaths(ARROWS_PREFIX) != [_ARROWS.name]:
        QDir.setSearchPaths(ARROWS_PREFIX, [_ARROWS.name])
    file = f"{name}-{color.name(QColor.NameFormat.HexArgb)[1:]}.svg"
    path = Path(_ARROWS.name) / file
    if not path.exists():
        path.write_text(icons.svg(name, color, ARROW), encoding="utf-8")
    return f"{ARROWS_PREFIX}:{file}"


def style_sheet(look):
    """The style sheet for the widgets Qt draws: menus, tool tips, boxes, lists, tables,
    scroll bars and dialogs, in the look's colours, corners and sizes. The window's chrome
    paints itself, so isn't here."""
    c = {k: look.color(k).name(QColor.NameFormat.HexArgb) for k in (
        "text", "muted", "faint", "accent", "onAccent", "accentSoft", "border", "panel",
        "panelAlt", "track")}
    c["field"] = look.color("field").name(QColor.NameFormat.HexArgb)
    c["card"] = look.solid("cardBg").name(QColor.NameFormat.HexArgb)
    c["dialog"] = look.solid("dlgBg").name(QColor.NameFormat.HexArgb)
    r, r_btn, r_sm, sel_r = (int(look.px(k)) for k in ("r", "rBtn", "rSm", "selR"))
    ctrl, row, tab = (int(look.px(k)) for k in ("ctrlH", "rowH", "ptabH"))
    # The boxes' arrows, the mockups' chevrons: muted, and faint where they do nothing.
    down, up = (arrow_image(name, look.color("muted")) for name in ("chevD", "chevU"))
    down_off, up_off = (arrow_image(name, look.color("faint")) for name in ("chevD", "chevU"))
    left, right = (arrow_image(name, look.color("muted")) for name in ("chevL", "chevR"))
    return f"""
QToolTip {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: {r_sm}px; padding: 4px 8px; }}
QMenu {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: {r}px; padding: 4px; }}
QMenu::item {{ padding: 6px 28px 6px 10px; border-radius: {sel_r}px; }}
QMenu::item:selected {{ background: {c['accentSoft']}; color: {c['text']}; }}
QMenu::item:disabled {{ color: {c['faint']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 6px; }}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ background: {c['field']}; color: {c['text']};
    border: 1px solid {c['border']}; border-radius: {r_btn}px; min-height: {ctrl - 2}px;
    padding: 0 8px; selection-background-color: {c['accentSoft']};
    selection-color: {c['text']}; }}
QComboBox {{ padding: 0 26px 0 10px; }}
QComboBox:disabled, QSpinBox:disabled, QLineEdit:disabled {{ color: {c['faint']}; }}
QComboBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {c['accent']}; }}
QComboBox::drop-down {{ border: none; width: {ARROW_BUTTON}px; }}
QComboBox::down-arrow {{ image: url("{down}"); width: {ARROW}px; height: {ARROW}px; }}
QComboBox::down-arrow:disabled {{ image: url("{down_off}"); }}
QComboBox QAbstractItemView {{ background: {c['panel']}; color: {c['text']};
    border: 1px solid {c['border']}; selection-background-color: {c['accentSoft']};
    selection-color: {c['text']}; outline: 0; padding: 2px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ border: none;
    width: {ARROW_BUTTON}px; }}
QAbstractSpinBox::up-arrow {{ image: url("{up}"); width: {ARROW}px; height: {ARROW}px; }}
QAbstractSpinBox::down-arrow {{ image: url("{down}"); width: {ARROW}px; height: {ARROW}px; }}
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::up-arrow:off {{
    image: url("{up_off}"); }}
QAbstractSpinBox::down-arrow:disabled, QAbstractSpinBox::down-arrow:off {{
    image: url("{down_off}"); }}
QCheckBox {{ color: {c['text']}; spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QLabel {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: {c['track']}; border-radius: 3px; margin: 2px; }}
QScrollBar::handle:vertical {{ min-height: 24px; }}
QScrollBar::handle:horizontal {{ min-width: 24px; }}
QScrollBar::handle:hover {{ background: {c['faint']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QAbstractScrollArea::corner {{ background: transparent; border: none; }}
QAbstractScrollArea {{ background: transparent; border: none; }}
QTableView {{ background: transparent; color: {c['text']}; border: none;
    gridline-color: {c['border']}; selection-background-color: {c['accentSoft']};
    selection-color: {c['text']}; alternate-background-color: {c['panelAlt']}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: {c['panelAlt']}; color: {c['muted']}; border: none;
    border-bottom: 1px solid {c['border']}; border-right: 1px solid {c['border']};
    padding: 0 8px; min-height: {row}px; }}
QTableCornerButton::section {{ background: {c['panelAlt']}; border: none; }}
QTextBrowser {{ background: transparent; color: {c['text']}; border: none; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {c['muted']}; border: none; padding: 0 10px;
    min-height: {tab - 1}px; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
QTabBar::tab:hover:!selected {{ color: {c['text']}; }}
QTabBar QToolButton {{ background: transparent; border: none; }}
QTabBar QToolButton::left-arrow {{ image: url("{left}"); width: {ARROW}px; height: {ARROW}px; }}
QTabBar QToolButton::right-arrow {{ image: url("{right}"); width: {ARROW}px; height: {ARROW}px; }}
QTabWidget::pane {{ border: none; }}
QSplitter::handle {{ background: transparent; }}
QPushButton {{ background: {c['field']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: {r_btn}px; min-height: {ctrl - 2}px; min-width: 64px; padding: 0 16px; }}
QPushButton:hover {{ background: {c['panelAlt']}; }}
QPushButton:default {{ background: {c['accent']}; color: {c['onAccent']}; border: none; }}
QPushButton:disabled {{ color: {c['faint']}; }}
QDialog, QMessageBox {{ background: {c['dialog']}; }}
QToolBar {{ background: transparent; border: none; spacing: 6px; }}
QToolBar QToolButton {{ background: transparent; color: {c['text']}; border: none;
    border-radius: {r_btn}px; padding: 4px 8px; }}
QToolBar QToolButton:hover {{ background: {c['panelAlt']}; }}
QToolBar QToolButton:checked {{ background: {c['accentSoft']}; }}
QToolBar QToolButton:disabled {{ color: {c['faint']}; }}
"""


#: A tip that ends in its key, "Undo Change member 7 (Ctrl+Z)", as the commands' tips do.
_TIP_KEY = re.compile(r"^(.+\S) (\((?:(?:Ctrl|Alt|Shift)\+[^()\s]+|F\d+|Del|Esc)\))$")


class TipBox(QObject):
    """Draws every tool tip as the mockups' tip box: the style sheet's QToolTip rule gives it its
    colour, border and padding, but Qt keeps a margin of its own round the tip's text and an
    indent of 1 px that no style sheet takes off, an extra pixel of width when it reuses a tip, and
    draws the text with hinted advances that run 2% wide. So when a tip shows or is reused for
    another text, this takes those off, and sets the key a tip ends in, "(Ctrl+Z)", in the muted
    colour, as the mockups do. Its box is then as wide as the mockup's to within a pixel, and
    26 px high for one line."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fitting = False

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        if (event.type() in (QEvent.Type.Show, QEvent.Type.Resize) and not self._fitting
                and watched.metaObject().className() == "QTipLabel"):
            self.fit(watched)
        return False

    def fit(self, tip):
        text = tip.text()
        found = None if QtGui.Qt.mightBeRichText(text) else _TIP_KEY.match(text)
        if not found and tip.margin() == 0 and tip.indent() == 0:
            return  # as it should be
        self._fitting = True
        try:
            if found:
                muted = current().color("muted").name()
                tip.setText(f'<nobr>{html.escape(found[1])} <span style="color:{muted}">'
                            f'{html.escape(found[2])}</span></nobr>')
            tip.setMargin(0)
            tip.setIndent(0)
            tip.setFont(unhinted(QFont(tip.font())))
            tip.adjustSize()
        finally:
            self._fitting = False


def apply(app, look):
    """Make ``look`` the app's: its fonts loaded, Fusion styled with it, its palette, its
    font for text that asks for none, and its style sheet. The font is given to each window
    open too. With a style sheet in use, Qt passes a font or palette given to a widget on to
    what the widget holds only when AA_UseStyleSheetPropagationInWidgetStyles says to, so it
    does: a panel given the muted colour has its labels drawn in it, as without a sheet."""
    global _CURRENT
    _CURRENT = look
    app.setAttribute(Qt.ApplicationAttribute.AA_UseStyleSheetPropagationInWidgetStyles, True)
    load_fonts()
    style = own_style(app)
    if style is None:
        app.setStyle(Style(look))
    else:  # kept: the style sheet, set below, has every widget drawn again in the new look
        style.look = look
    app.setPalette(palette(look))
    font = look.font("fs", 400)
    app.setFont(font)
    app.setStyleSheet(style_sheet(look))
    for window in app.topLevelWidgets():
        window.setFont(font)


def own_style(app):
    """The Style apply() gave ``app``, while the app still has it, or None. Once the app
    has a style sheet, Qt wraps its style in a style of its own, which the Style then
    belongs to."""
    style = app.style()
    if isinstance(style, Style):
        return style
    return next((child for child in style.children() if isinstance(child, Style)), None)


def current():
    """The look the app is in: the one apply() last made its, or before that, the look a new
    install starts in."""
    return _CURRENT if _CURRENT is not None else Look(themes.LIGHT)


def rounded_region(rect, radius):
    """``rect``, a QRect, as a QRegion with its corners rounded to ``radius`` px, a radius
    too large for it made to fit, as CSS does: the pixels whose middles lie inside the
    rounded rectangle. A region has no part pixels, so each corner's edge is a staircase."""
    radius = min(radius, rect.width() / 2, rect.height() / 2)
    region = QRegion(rect)
    for row in range(max(math.ceil(radius - 0.5), 0)):
        # How far the middles of the row's pixels are from the centre of the corner's
        # circle, up or down, and so how many of them at each end of the row lie outside it.
        rise = radius - row - 0.5
        outside = math.ceil(radius - math.sqrt(radius * radius - rise * rise) - 0.5)
        if outside > 0:
            for y in (rect.top() + row, rect.bottom() - row):
                region -= QRegion(rect.left(), y, outside, 1)
                region -= QRegion(rect.right() - outside + 1, y, outside, 1)
    return region
