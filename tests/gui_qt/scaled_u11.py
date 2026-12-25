"""The search's popup, the table menu, the search field's ring and a dialog tick as drawn at a
display scale of 125 %, for test_u11_look.py, which runs this module in its own process with
QT_SCALE_FACTOR set (a scale can't be changed once the application is up). Prints, as JSON, the
width in device px of each border along a row through its middle, and the widgets' sizes in
device px."""

import json
import os

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.app import search as finding
from flexus.gui.qt import boot
from flexus.gui.qt import look as looks
from flexus.gui.qt.animation import Tick
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.menus import TableMenu
from flexus.gui.qt.search import SearchBox, SearchPopup


def row_of(widget, y_fraction=0.5):
    """The widget's picture and the row of device pixels through its middle."""
    image = widget.grab().toImage()
    y = round(image.height() * y_fraction)
    return image, [image.pixelColor(x, y) for x in range(image.width())]


def border_width(colours, border):
    """How many pixels from the left edge are the border's colour."""
    count = 0
    for colour in colours:
        if abs(colour.red() - border.red()) + abs(colour.green() - border.green()) + abs(
                colour.blue() - border.blue()) > 12:
            break
        count += 1
    return count


def main():
    app = boot.application()
    look = looks.Look(os.environ.get("FLEXUS_LOOK", "daylight"))
    looks.apply(app, look)
    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(900, 700)
    result = {}
    popup = SearchPopup(holder)
    popup.set_look(look)
    popup.show_results(finding.Results("x"), 0)
    popup.show()
    image, row = row_of(popup, 0.5)
    result["popup_border"] = border_width(row, look.color("border"))
    result["popup"] = [round(popup.width() * 1.25), popup.height()]
    menu = TableMenu()
    menu.set_look(look)
    menu.resize(menu.sizeHint())
    image, row = row_of(menu, 0.5)
    result["menu_border"] = border_width(row, look.color("border"))
    result["menu"] = [round(menu.width() * 1.25), menu.height()]
    box = SearchBox(None, holder)
    box.set_look(look)
    box.activate()
    image = box.grab().toImage()
    y = image.height() // 2
    ring = 0
    for x in range(image.width()):
        colour = image.pixelColor(x, y)
        if abs(colour.red() - look.color("accent").red()) + abs(
                colour.green() - look.color("accent").green()) < 12:
            break
        if colour != image.pixelColor(0, 0):
            ring += 1
    result["field_ring"] = ring
    box.close_search()
    tick = Tick("Study card", holder)
    tick.set_look(look)
    tick.resize(tick.sizeHint())
    image, row = row_of(tick, 0.5)
    result["tick_edge"] = border_width(row, look.color("faint"))
    restyle_all(holder, look)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
