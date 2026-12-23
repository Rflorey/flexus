"""The mockups' icons, drawn by Qt at any size, in any colour.

An icon is SVG path data on a 20 by 20 grid (flexus.gui.themes.icons). The mockups stroke it
1.5 px wide at whatever size they draw it, with round caps and joins, so paint() does the same:
its line is 1.5 px wide at 14, 16, 18 or 20 px. Play and Stop are filled as well, and the 3D
view's camera buttons, viewFront, viewTop and viewSide, are the cube with the face looked at
filled in, as the screens' toolbar draws them. EXTRA has icons for commands the mockups don't
show, drawn on the same grid in the same manner; the pull request that adds one lists it, for
the design to take in.
"""

from __future__ import annotations

import functools

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..themes import theme
from ..themes.icons import ICONS, MARK, SETTINGS_SECTIONS, VIEWS

#: Icons for what the mockups have no icon for, on their 20 by 20 grid.
EXTRA = {
    # A page with a folded corner and a plus: New.
    "new": "M5.5 2.5h6L15 6v11.5H5.5zM11.5 2.5V6H15M10.25 9v5.5M7.5 11.75h5.5",
    # The Settings dialog's folder: Open.
    "open": dict((s[0], s[1]) for s in SETTINGS_SECTIONS)["Files"],
    # A disk: Save, and with a pencil, Save as.
    "save": "M4 3.5h9.5l2.5 2.5v10.5H4zM7 3.5v4h6v-4M7 16.5v-5h6v5",
    "saveAs": "M4 3.5h9.5l2.5 2.5v4.5M4 3.5v13h5M7 3.5v4h6v-4M11.5 17l.5-2.5 4.5-4.5 2 2-4.5 4.5z",
    # A book: the examples.
    "examples": ("M4 4.5c2.5-1 4.5-1 6 .5c1.5-1.5 3.5-1.5 6-.5v11c-2.5-1-4.5-1-6 .5"
                 "c-1.5-1.5-3.5-1.5-6-.5zM10 5v11"),
    # A circled question mark and a circled i: Help and About.
    "help": ("M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13zM7.9 8.1a2.1 2.1 0 1 1 3 1.9"
             "c-.6.3-.9.8-.9 1.4v.4M10 13.9v.1"),
    "about": "M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13zM10 9v4.5M10 6.6v.1",
    # The window, with the browser, properties or bottom panel marked: View's panels.
    "panelLeft": "M3.5 4.5h13v11h-13zM8 4.5v11",
    "panelRight": "M3.5 4.5h13v11h-13zM12 4.5v11",
    "panelBottom": "M3.5 4.5h13v11h-13zM3.5 11.5h13",
    "resetLayout": "M3.5 4.5h13v11h-13zM8 4.5v11M8 10.5h8.5",
    # The Settings dialog's Appearance: a circle half filled in.
    "appearance": dict((s[0], s[1]) for s in SETTINGS_SECTIONS)["Appearance"],
    # The chevron the other way: the tab bar's scroll button, where its tabs don't fit.
    "chevL": "M12 5.5L7.5 10l4.5 4.5",
    # A cross and a circled cross: a tab's close button, and a problem that stops a run.
    "close": "M5.5 5.5l9 9M14.5 5.5l-9 9",
    "error": "M10 3.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13zM7.6 7.6l4.8 4.8M12.4 7.6l-4.8 4.8",
    # A joint with a plus: add a node. A bin: delete.
    "node": "M8 8.5a3 3 0 1 0 0 6a3 3 0 1 0 0-6zM15 3.5v5M12.5 6h5",
    "trash": "M4.5 6h11M8 6V4h4v2M6 6l.7 10h6.6L14 6M8.5 9v4.5M11.5 9v4.5",
    # A list: the analysis settings of a study.
    "settings": ICONS["sliders"],
    # A gear: Settings, the app's own (Home ▸ Settings), unlike a study's.
    "preferences": ("M8.74 4.54L9.11 2.45L10.89 2.45L11.26 4.54L12.96 5.25L14.71 4.03"
                    "L15.97 5.29L14.75 7.04L15.46 8.74L17.55 9.11L17.55 10.89L15.46 11.26"
                    "L14.75 12.96L15.97 14.71L14.71 15.97L12.96 14.75L11.26 15.46L10.89 17.55"
                    "L9.11 17.55L8.74 15.46L7.04 14.75L5.29 15.97L4.03 14.71L5.25 12.96"
                    "L4.54 11.26L2.45 10.89L2.45 9.11L4.54 8.74L5.25 7.04L4.03 5.29L5.29 4.03"
                    "L7.04 5.25zM10 7.6a2.4 2.4 0 1 0 0 4.8a2.4 2.4 0 1 0 0-4.8z"),
}
#: The parts of icons that are filled in as well as stroked.
FILLS = {"appearance": dict((s[0], s[2]) for s in SETTINGS_SECTIONS)["Appearance"]}
#: The icons drawn filled, as the mockups draw Run's and Stop's.
SOLID = {"play", "stop"}
#: The 3D view's camera buttons, as the screens draw them: (the icon, its face filled in
#: first, how opaque), by the name the app gives each.
CAMERA = {"viewFront": VIEWS["Front"], "viewTop": VIEWS["Top"], "viewSide": VIEWS["Right"]}
#: The width the mockups stroke every icon at, in px, whatever its size.
STROKE = 1.5


def path(name):
    """The path data of the icon ``name``, from the mockups or EXTRA: for a camera button,
    its icon's, which it fills a face of."""
    if name in CAMERA:
        return ICONS[CAMERA[name][0]]
    if name in ICONS:
        return ICONS[name]
    return EXTRA[name]


def svg(name, color, size, stroke=STROKE):
    """The icon ``name`` as an SVG document ``size`` px square, in ``color`` (a QColor or
    what makes one), its lines ``stroke`` px wide, drawn as the mockups draw it."""
    color = QColor(color)
    hexa = color.name(QColor.NameFormat.HexRgb)
    width = stroke * 20 / size  # on the 20-unit grid, so that it is ``stroke`` px drawn
    parts = []
    if name in CAMERA:
        _, face, opacity = CAMERA[name]
        parts.append(f'<path d="{ICONS[face]}" fill="{hexa}" fill-opacity="{opacity}" '
                     f'stroke="none"/>')
    parts.append(f'<path d="{path(name)}" fill="{hexa if name in SOLID else "none"}" '
                 f'stroke="{hexa}" stroke-width="{width:.4f}" stroke-linecap="round" '
                 f'stroke-linejoin="round"/>')
    if name in FILLS:
        parts.append(f'<path d="{FILLS[name]}" fill="{hexa}" stroke="none"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
            f'viewBox="0 0 20 20" opacity="{color.alphaF()}">{"".join(parts)}</svg>')


@functools.lru_cache(maxsize=512)
def _renderer(name, rgba, size, stroke):
    return QSvgRenderer(QByteArray(svg(name, QColor.fromRgba(rgba), size, stroke).encode()))


def paint(painter, rect, name, color, stroke=STROKE):
    """Draw the icon ``name`` in ``rect`` (a square, in the painter's px), in ``color``, its
    lines ``stroke`` px wide. "look:graphite" draws a look's swatch instead (swatch)."""
    if name.startswith("look:"):
        swatch(painter, QRectF(rect), name.split(":", 1)[1], color)
        return
    size = max(1, round(min(rect.width(), rect.height())))
    _renderer(name, QColor(color).rgba(), size, stroke).render(painter, QRectF(rect))


def swatch(painter, rect, name, outline):
    """The look ``name`` in small, as View ▸ Theme shows it: a window of its background with
    a card of its panel colour, ruled in its accent, and an ``outline`` round it."""
    look = theme(name)
    side = min(rect.width(), rect.height())
    box = QRectF(rect.left() + (rect.width() - side) / 2 + 2,
                 rect.top() + (rect.height() - side) / 2 + 3, side - 4, side - 6)
    radius = min(look.window["r"], 4) * side / 20
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor(outline))
    painter.setBrush(QColor(look.backdrops("rootBg")[-1].hex))
    painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    card = QRectF(box.left() + side * 0.18, box.top() + side * 0.18, box.width() - side * 0.36,
                  box.height() - side * 0.32)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(look.color("panel").hex))
    painter.drawRoundedRect(card, radius / 2, radius / 2)
    painter.setBrush(QColor(look.color("accent").hex))
    painter.drawRoundedRect(QRectF(card.left() + side * 0.08, card.top() + side * 0.1,
                                   card.width() * 0.55, side * 0.12), 1, 1)
    painter.restore()


def pixmap(name, color, size, ratio=1.0):
    """The icon ``name`` drawn ``size`` px square for a screen of pixel ratio ``ratio``."""
    out = QPixmap(QSize(round(size * ratio), round(size * ratio)))
    out.fill(Qt.GlobalColor.transparent)
    out.setDevicePixelRatio(ratio)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint(painter, QRectF(0, 0, size, size), name, color)
    painter.end()
    return out


def icon(name, normal, on=None, disabled=None, size=20, ratio=1.0):
    """A QIcon of ``name``: in ``normal``, in ``on`` when its action is checked, and in
    ``disabled`` when it is off, for what draws QIcons, such as menus."""
    made = QIcon()
    states = ((QIcon.Mode.Normal, QIcon.State.Off, normal),
              (QIcon.Mode.Normal, QIcon.State.On, on or normal),
              (QIcon.Mode.Disabled, QIcon.State.Off, disabled or normal),
              (QIcon.Mode.Disabled, QIcon.State.On, disabled or normal))
    for mode, state, color in states:
        made.addPixmap(pixmap(name, color, size, ratio), mode, state)
    return made


def paint_mark(painter, rect, accent, on_accent, radius):
    """The Flexus mark in ``rect``: a square of ``accent``, its corners ``radius`` px round on
    the 20-unit grid, with the F of the mark and its dot in ``on_accent``."""
    side = min(rect.width(), rect.height())
    scale = side / 20
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(rect.left() + (rect.width() - side) / 2,
                      rect.top() + (rect.height() - side) / 2)
    painter.scale(scale, scale)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(accent))
    painter.drawRoundedRect(QRectF(0, 0, 20, 20), radius, radius)
    hexa = QColor(on_accent).name()
    x, y, r = MARK["dot"]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">'
           f'<path d="{MARK["path"]}" fill="none" stroke="{hexa}" '
           f'stroke-width="{MARK["stroke"]}" stroke-linecap="round" stroke-linejoin="round"/>'
           f'<circle cx="{x}" cy="{y}" r="{r}" fill="{hexa}"/></svg>')
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, 20, 20))
    painter.restore()


def mark_icon(accent, on_accent, radius):
    """The Flexus mark as a QIcon, at the sizes Windows asks for: the window's icon."""
    made = QIcon()
    for n in (16, 20, 24, 32, 48, 64, 256):
        out = QPixmap(n, n)
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        paint_mark(painter, QRectF(0, 0, n, n), accent, on_accent, radius)
        painter.end()
        made.addPixmap(out)
    return made
