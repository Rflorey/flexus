"""Painting of a section's Drawing (flexus.app.sectiondrawing) in a look, as the section
boards draw it (docs/design/mockups/Section.dc.html), and of text with subscripts."""

from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF

from ...app.sectioncalc import runs
from .look import rounded

#: The sizes of the drawing's text, in px: a dimension's chip, its subscript and an axis's
#: name; and how far down the subscript stands.
CHIP_TEXT, CHIP_SUB, AXIS_TEXT, SUB_DROP = 11.5, 9, 12, 3
#: A subscript's size in text, as a share of the line's.
SUBSCRIPT = 0.75


def _fonts(look, size, weight, role):
    return look.font(size, weight, role), look.font(look.px(size) * SUBSCRIPT, weight, role)


def text_width(look, label, size="fs", weight=400, role="ui"):
    """How wide ``label``, with its subscripts, is."""
    font, small = _fonts(look, size, weight, role)
    return sum(QFontMetricsF(small if sub else font).horizontalAdvance(text)
               for text, sub in runs(label))


def draw_text(painter, look, x, baseline, label, size="fs", weight=400, color="text",
              role="ui"):
    """``label``, whose subscripts are in braces, on ``baseline`` from x; where it ends."""
    font, small = _fonts(look, size, weight, role)
    painter.setPen(look.color(color))
    drop = look.px(size) / 5 + 1
    for text, sub in runs(label):
        used = small if sub else font
        painter.setFont(used)
        painter.drawText(QPointF(x, baseline + (drop if sub else 0)), text)
        x += QFontMetricsF(used).horizontalAdvance(text)
    return x


def wrapped(look, label, width, size="fsSm", weight=400):
    """``label`` broken into lines no wider than ``width``, at its spaces; a word in braces
    stays with what it is below."""
    words = re.split(r" (?![^{]*\})", label)
    lines = []
    for word in words:
        joined = f"{lines[-1]} {word}" if lines else word
        if lines and text_width(look, joined, size, weight) <= width:
            lines[-1] = joined
        else:
            lines.append(word)
    return lines


def _pen(look, color, width, dash=()):
    pen = QPen(look.color(color), width)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    if dash:  # Qt's pattern is in pen widths, SVG's in px
        pen.setDashPattern([d / width for d in dash])
    return pen


def _polygon(points):
    return QPolygonF([QPointF(x, y) for x, y in points])


def paint_drawing(painter, look, drawing):
    """``drawing`` at the painter's origin, its canvas's top left."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    for ring in drawing.rings:
        path.addPolygon(_polygon(ring))
        path.closeSubpath()
    outline = QPen(look.color("text"), 1.0)
    outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(outline)
    painter.setBrush(look.color("member"))
    painter.drawPath(path)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for line in drawing.lines:
        if line.color == "dimInk":
            continue
        painter.setPen(_pen(look, line.color, line.width, line.dash))
        painter.drawLine(QPointF(*line.start), QPointF(*line.end))
    _heads(painter, look, [h for h in drawing.heads if h.color != "dimInk"])
    _centroid(painter, look, drawing)
    if drawing.shear_centre is not None:
        x, y = drawing.shear_centre
        painter.setPen(QPen(look.color("dimChipBg"), 1.0))
        painter.setBrush(look.color("text"))
        painter.drawPolygon(_polygon([(x, y - 6), (x + 6, y), (x, y + 6), (x - 6, y)]))
        painter.setBrush(Qt.BrushStyle.NoBrush)
    for line in drawing.lines:
        if line.color == "dimInk":
            painter.setPen(_pen(look, line.color, line.width))
            painter.drawLine(QPointF(*line.start), QPointF(*line.end))
    _heads(painter, look, [h for h in drawing.heads if h.color == "dimInk"])
    for chip in drawing.chips:
        _chip(painter, look, chip)
    for label in drawing.labels:
        italic = label.kind == "axis"
        font = look.font(AXIS_TEXT, 600 if italic else 700)
        font.setItalic(italic)
        painter.setFont(font)
        painter.setPen(look.color(label.color))
        width = QFontMetricsF(font).horizontalAdvance(label.text)
        painter.drawText(QPointF(label.x - width / 2, label.y), label.text)
    painter.restore()


def _heads(painter, look, heads):
    painter.setPen(Qt.PenStyle.NoPen)
    for head in heads:
        painter.setBrush(look.color(head.color))
        painter.drawPolygon(_polygon(head.corners))
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _centroid(painter, look, drawing):
    x, y = drawing.centroid
    r = drawing.radius
    painter.setPen(QPen(look.color("text"), 1.2))
    painter.setBrush(look.color("dimChipBg"))
    painter.drawEllipse(QPointF(x, y), r, r)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(_pen(look, "text", 1.2))
    painter.drawLine(QPointF(x - r - 3, y), QPointF(x + r + 3, y))
    painter.drawLine(QPointF(x, y - r - 3), QPointF(x, y + r + 3))


def _chip(painter, look, chip):
    x, y, w, h = chip.rect
    painter.setPen(QPen(look.color("dimInk"), 1.0))
    painter.setBrush(look.color("dimChipBg"))
    radius = look.px("rSm")
    painter.drawPath(rounded(QRectF(x, y, w, h), (radius,) * 4))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    font = look.font(CHIP_TEXT, 600, "mono")
    small = look.font(CHIP_SUB, 600, "mono")
    pieces = ((chip.symbol, font, 0), (chip.sub, small, SUB_DROP), (f" {chip.value}", font, 0))
    total = sum(QFontMetricsF(f).horizontalAdvance(t) for t, f, _ in pieces)
    at = x + (w - total) / 2
    painter.setPen(look.color("text"))
    for text, used, drop in pieces:
        painter.setFont(used)
        painter.drawText(QPointF(at, y + h / 2 + 4 + drop), text)
        at += QFontMetricsF(used).horizontalAdvance(text)
