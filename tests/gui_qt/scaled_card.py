"""The study card's border, a select's border and the view cube's edges as drawn at a display
scale of 125 % or 150 %, for test_study_card_look.py, which runs this module in its own
process with QT_SCALE_FACTOR set (a scale can't be changed once the application is up). Each
border is looked at across, along a row through its middle and a column; prints, as JSON,
the lengths of the runs of its colour (one device pixel each), and how many pixels on the
lines are in none of the colours expected (a faint second line).

A cube's edge is a drawn line, not a box's border, so it is smoothed where the scale puts it
between device pixels: its row is held to at most two pixels that are neither its face nor
what lies behind, and the strongest of them at least half its colour.
"""

import json
import os

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.app import views as rules
from flexus.gui.qt.views import SCALES as QT_SCALES
from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.studycard import StudyCard
from flexus.gui.qt.viewcube import ViewCube


def rgb(colour):
    return (colour.red(), colour.green(), colour.blue())


def runs_of(colours, wanted):
    """The lengths of the runs of ``wanted`` in ``colours``."""
    return [length for _, length in spans_of(colours, wanted)]


def spans_of(colours, wanted):
    """(start, length) of each run of ``wanted`` in ``colours``."""
    out, count = [], 0
    for index, colour in enumerate(colours + [None]):
        if colour == wanted:
            count += 1
        elif count:
            out.append((index - count, count))
            count = 0
    return out


def strays(colours, border):
    """How many of the 3 pixels each side of each run of ``border`` in ``colours`` are
    neither what lies a few pixels before it nor what lies a few pixels after (within 6
    levels, as a gradient moves along the line): a faint second line beside the border."""
    count = 0
    for start, length in spans_of(colours, border):
        before, after = colours[max(start - 3, 0)], colours[min(start + length + 2,
                                                                 len(colours) - 1)]
        around = colours[max(start - 3, 0):start] + colours[start + length:start + length + 3]
        for colour in around:
            if all(max(abs(a - b) for a, b in zip(colour, plateau, strict=True)) > 6
                   for plateau in (before, after)):
                count += 1
    return count


def main():
    app = boot.application()
    look = looks.Look(os.environ.get("FLEXUS_LOOK", "daylight"))
    looks.apply(app, look)  # which loads the fonts the card is measured in
    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(520, 200)
    card = StudyCard(holder)
    cube = ViewCube(holder)
    restyle_all(holder, look)
    scales = [("Auto" if t == "Auto" else f"×{t}") for t in QT_SCALES]
    card.show_card([("Static — All loads", "head")],
                   [(rules.DEFLECTED, "Displacement", "disp"), (rules.STRESS, "Stress", "stress")],
                   rules.DEFLECTED, ("×50", scales))
    card.set_backdrop(QColor("#ffffff"), QColor("#ffffff"), 200, 20)
    cube.set_backdrop(QColor("#ffffff"), QColor("#ffffff"), 200, 20)
    card.move(21, 21)  # not at a whole device pixel at 125 %
    cube.move(421, 23)
    holder.show()
    card.show()
    cube.show()
    app.processEvents()
    image = holder.grab().toImage()
    scale = image.devicePixelRatio()

    def line(widget, horizontal, origin=(0, 0), inset=None):
        """The colours along ``widget``, 3 px each side of it: through its middle, or at
        ``inset`` px in from its top or left where the middle crosses other boxes."""
        box = widget.geometry()
        x0, y0 = round((box.x() + origin[0]) * scale), round((box.y() + origin[1]) * scale)
        w, h = round(box.width() * scale), round(box.height() * scale)
        if horizontal:
            at = y0 + (h // 2 if inset is None else round(inset * scale))
            return [rgb(image.pixelColor(x, at)) for x in range(x0 - 3, x0 + w + 3)]
        at = x0 + (w // 2 if inset is None else round(inset * scale))
        return [rgb(image.pixelColor(at, y)) for y in range(y0 - 3, y0 + h + 3)]

    def ends(colours):
        """The first and last 9 px of ``colours``, a line across a select: 3 px outside it and 6
        in, clear of its icon, text and chevron, whose soft edges can have the border's colour."""
        count = round(9 * scale)
        return colours[:count] + colours[-count:]

    out = {"scale": scale, "parts": {}}
    # The card is looked at where no select stands on its line: a row through its first
    # line of text, a column through its left padding.
    parts = {"card": (card, (0, 0), "ovBorder", (16, 12)),
             "quantity": (card.quantity, (card.x(), card.y()), "border", (None, None)),
             "scale": (card.scale, (card.x(), card.y()), "border", (None, None))}
    for key, (widget, origin, token, (row, column)) in parts.items():
        border = rgb(look.color(token))
        across = line(widget, True, origin, row)
        down = line(widget, False, origin, column)
        if widget is not card:
            across, down = ends(across), ends(down)
        out["parts"][key] = [runs_of(across, border), runs_of(down, border),
                             strays(across, border) + strays(down, border)]
    # The cube's right-hand edge, x = 63.9, at y = 30 (above the label): behind it, the front
    # face to its left.
    row = [rgb(image.pixelColor(x, round((cube.y() + 30) * scale)))
           for x in range(round((cube.x() + 60) * scale), round((cube.x() + 68) * scale))]
    edge, face, behind = rgb(look.color("cubeEdge")), rgb(look.color("cubeF")), (255, 255, 255)
    soft = [c for c in row if c not in (face, behind)]
    strongest = max((1 - max(abs(a - b) for a, b in zip(c, edge, strict=True)) / 255
                     for c in soft), default=0)
    out["cube"] = {"soft": len(soft), "strongest": strongest}
    print(json.dumps(out))


if __name__ == "__main__":
    main()
