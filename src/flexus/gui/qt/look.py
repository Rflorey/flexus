"""The look the Qt app is drawn in: one of flexus.gui.themes's four, made into Qt's fonts,
colours, palette and style sheet, and the painting that a style sheet can't do.

Look wraps a theme with what the window's own widgets ask for: a token in px, a QColor, a
font by size and weight in the look's families, and the section labels' small capitals or
capitals. apply() makes a look the app's: Fusion as the style, which draws the same on every
platform and takes a style sheet faithfully, the look's palette and font, and the style
sheet for the widgets Qt draws itself, such as tables, boxes and menus. The window's chrome
(flexus.gui.qt.chrome) draws itself, with the functions here: fill_background paints a CSS
background, Midnight's glows too; paint_box a card or button, its corners rounded as CSS
rounds them; paint_shadows the soft shadows CSS puts under some of them. color_title_bar
gives a window's title bar, which Windows draws, the look's colours.

Sizes are CSS px, which Qt calls device-independent pixels: a 13 px font is 13 px on a
screen at 100 % and 16.25 at 125 %. Qt draws fonts at whole pixels, so Drafting's 12.5 px
text is drawn at 13.
"""

from __future__ import annotations

import ctypes
import functools
import math
import sys

import numpy as np
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QGuiApplication, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPalette, QRadialGradient,
                           QTransform)
from PySide6.QtWidgets import QProxyStyle, QStyle

from .. import themes
from ..themes import css
from . import icons

#: How far apart a label's letters are spaced, as a share of its size: the mockups' 0.06em.
LABEL_SPACING = 0.06
#: The shadows worked out, by what they are of: a tile for each, kept while the window is.
_TILES = {}
#: The look apply() last made the app's, if any.
_CURRENT = None


@functools.cache
def load_fonts():
    """Give Qt the bundled fonts, once: the families it found in them."""
    found = []
    for entry in themes.fonts():
        data = themes.font_file(entry["file"]).read_bytes()
        found += QFontDatabase.applicationFontFamilies(
            QFontDatabase.addApplicationFontFromData(QByteArray(data)))
    return tuple(dict.fromkeys(found))


def qcolor(color):
    """A themes.Color as a QColor."""
    return QColor(color.r, color.g, color.b, round(color.a * 255))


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
        """A token that is a length, in px."""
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
        token so named, and ``weight`` (400 regular to 700 bold)."""
        px = size if isinstance(size, (int, float)) else self.px(size)
        font = QFont()
        font.setFamilies(list(self.theme.families(role)))
        font.setPointSizeF(px * 0.75)  # 72 points to 96 px: Qt's logical inch
        font.setWeight(QFont.Weight(weight))
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        return font

    def label_font(self, weight=600, size="lblSize"):
        """The font of a section label, "PROPERTIES" or "Result": the labels' size, letters
        spaced 0.06em apart, and for Drafting, small capitals (label_text gives them)."""
        font = self.font(size, weight)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,
                              LABEL_SPACING * font.pointSizeF() / 0.75)
        if css.label_case(self.theme) == "small-caps":
            font.setCapitalization(QFont.Capitalization.SmallCaps)
        return font

    def label_text(self, text):
        """``text`` as the look writes a section label: in capitals, or for Drafting, in
        lower case, which its small-capitals font draws as all small capitals."""
        return text.upper() if css.label_case(self.theme) == "upper" else text.lower()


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


def _pen(color, width):
    from PySide6.QtGui import QPen

    pen = QPen(color, width)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    return pen


def paint_shadows(painter, rect, corners, shadows, ratio=1.0):
    """Paint ``shadows`` (css.shadows) of a box at ``rect`` with ``corners``, outside it, as
    CSS's box-shadow does: offset, grown by the spread, and blurred, a Gaussian of half the
    blur radius. Each is drawn from a small tile cut in nine, whose middle stretches, so a
    card dragged to any size costs nothing to shadow. Inset shadows aren't drawn here."""
    corners = css.clamp(corners, rect.width(), rect.height())
    for shadow in reversed(shadows):
        if shadow.inset or shadow.color.a == 0:
            continue
        tile, pad, (left, top, right, bottom) = _tile(corners, shadow, ratio)
        grown = rect.translated(shadow.x, shadow.y).adjusted(
            -shadow.spread, -shadow.spread, shadow.spread, shadow.spread)
        outer = grown.adjusted(-pad, -pad, pad, pad)
        if outer.width() < left + right + 1 or outer.height() < top + bottom + 1:
            continue  # smaller than its corners: never so for what the app shadows
        _nine_slice(painter, outer, tile, (left, top, right, bottom), ratio)


def _tile(corners, shadow, ratio):
    key = (tuple(round(c, 3) for c in corners), shadow, round(ratio, 3))
    if key in _TILES:
        return _TILES[key]
    s = shadow.spread
    tl, tr, br, bl = (c + s if c > 0 else 0.0 for c in corners)
    pad = math.ceil(1.5 * shadow.blur)  # how far the blur reaches beyond the box: 3 sigma
    left, right = max(tl, bl) + 2 * pad, max(tr, br) + 2 * pad
    top, bottom = max(tl, tr) + 2 * pad, max(bl, br) + 2 * pad
    width, height = left + 1 + right, top + 1 + bottom
    w, h = math.ceil(width * ratio), math.ceil(height * ratio)
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(ratio, ratio)
    p.fillPath(rounded(QRectF(pad, pad, width - 2 * pad, height - 2 * pad), (tl, tr, br, bl)),
               QColor(0, 0, 0))
    p.end()
    alpha = _alpha(image)
    sigma = shadow.blur / 2 * ratio
    if sigma > 0:
        alpha = _blur(alpha, sigma)
    color = shadow.color
    tile = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    a = np.clip(alpha * color.a, 0, 1)
    argb = ((np.round(a * 255).astype(np.uint32) << 24)
            | (np.round(a * color.r).astype(np.uint32) << 16)
            | (np.round(a * color.g).astype(np.uint32) << 8)
            | np.round(a * color.b).astype(np.uint32))
    _set_pixels(tile, argb)
    found = _TILES[key] = (tile, pad, (left, top, right, bottom))
    return found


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


def _nine_slice(painter, outer, tile, margins, ratio):
    left, top, right, bottom = margins
    tw, th = tile.width() / ratio, tile.height() / ratio
    xs_src = (0, left, tw - right, tw)
    ys_src = (0, top, th - bottom, th)
    xs_dst = (outer.left(), outer.left() + left, outer.right() - right, outer.right())
    ys_dst = (outer.top(), outer.top() + top, outer.bottom() - bottom, outer.bottom())
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    for i in range(3):
        for j in range(3):
            target = QRectF(QPointF(xs_dst[i], ys_dst[j]), QPointF(xs_dst[i + 1], ys_dst[j + 1]))
            source = QRectF(QPointF(xs_src[i] * ratio, ys_src[j] * ratio),
                            QPointF(xs_src[i + 1] * ratio, ys_src[j + 1] * ratio))
            if target.width() > 0 and target.height() > 0:
                painter.drawImage(target, tile, source)
    painter.restore()


# ---- the title bar ---------------------------------------------------------------------------

#: DwmSetWindowAttribute's attributes for the title bar: dark caption buttons (Windows 10
#: 20H1 on), and the border's, caption's and title's colours (Windows 11 on).
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_BORDER_COLOR, DWMWA_CAPTION_COLOR, DWMWA_TEXT_COLOR = (
    20, 34, 35, 36)


def colorref(color):
    """A QColor as Windows' COLORREF, 0x00BBGGRR."""
    return color.red() | color.green() << 8 | color.blue() << 16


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
    """Fusion, with the mockups' chevrons for the arrows of boxes and lists, and their check
    box, in the look's colours: what the style sheet leaves to the style."""

    def __init__(self, look):
        super().__init__("Fusion")
        self.look = look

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
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; color: {c['text']};
    border: 1px solid {c['border']}; selection-background-color: {c['accentSoft']};
    selection-color: {c['text']}; outline: 0; padding: 2px; }}
QSpinBox::up-button, QSpinBox::down-button {{ border: none; width: 18px; }}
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


def apply(app, look):
    """Make ``look`` the app's: its fonts loaded, Fusion styled with it, its palette, its
    font for text that asks for none, and its style sheet. The font is given to each window
    open too, and passed down to what they hold: with a style sheet in use, Qt passes a
    font on to a widget's children only when AA_UseStyleSheetPropagationInWidgetStyles says
    to, so a change of look, to Drafting's IBM Plex Sans say, reaches every widget."""
    global _CURRENT
    _CURRENT = look
    app.setAttribute(Qt.ApplicationAttribute.AA_UseStyleSheetPropagationInWidgetStyles, True)
    load_fonts()
    style = app.style()
    if isinstance(style, Style):
        style.look = look
    else:
        app.setStyle(Style(look))
    app.setPalette(palette(look))
    font = look.font("fs", 400)
    app.setFont(font)
    app.setStyleSheet(style_sheet(look))
    for window in app.topLevelWidgets():
        window.setFont(font)


def current():
    """The look the app is in: the one apply() last made its, or before that, the look a new
    install starts in."""
    return _CURRENT if _CURRENT is not None else Look(themes.LIGHT)
