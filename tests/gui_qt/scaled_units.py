"""The Units page's and the units menu's borders as drawn at a display scale of 125 %,
for test_units_look.py, which runs this module in its own process with QT_SCALE_FACTOR set (a
scale can't be changed once the application is up). Each border is looked at across, along a
row or a column through the part's middle; prints, as JSON, the lengths of the runs of its
colour, which are one device pixel each, or two for the checked card's ring."""

import json
import os

from PySide6.QtCore import QPoint
from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.settings import SettingsDialog
from flexus.gui.qt.unitsmenu import UnitsMenu
from flexus.gui.qt.window import MainWindow

from .null_viewport import NullViewport


def rgb(colour):
    return (colour.red(), colour.green(), colour.blue())


def runs_of(colours, wanted):
    """The lengths of the runs of ``wanted`` in ``colours``."""
    out, count = [], 0
    for colour in [*colours, None]:
        if colour == wanted:
            count += 1
        elif count:
            out.append(count)
            count = 0
    return out


def main():
    app = boot.application()
    name = os.environ.get("FLEXUS_LOOK", "daylight")
    look = looks.Look(name)
    looks.apply(app, look)
    appearance = Appearance(None)
    appearance.choose(name)
    window = MainWindow(settings=boot.settings(), appearance=appearance, viewports=NullViewport)
    window.resize(1200, 800)
    window.show()
    window.units_choice.begin()
    dialog = SettingsDialog(window.appearance, window, window.units_choice, "Units")
    restyle_all(dialog, look)
    dialog.show()
    for _ in range(20):
        app.processEvents()
    image = dialog.grab().toImage()
    scale = image.devicePixelRatio()
    border, accent = rgb(look.color("border")), rgb(look.color("accent"))

    def over(widget, parent):
        p = widget.mapTo(parent, QPoint(0, 0))
        return p.x(), p.y()

    def row(widget, colour):
        """The runs of ``colour`` along a row through the middle of ``widget``'s box."""
        x, y = over(widget, dialog)
        m = widget.MARGIN
        top, height = y + m, widget.height() - 2 * m
        at = round((top + height // 2) * scale)
        xs = range(round((x + 0) * scale), round((x + widget.width()) * scale))
        return runs_of([rgb(image.pixelColor(i, at)) for i in xs], colour)

    def column(widget, colour, inset):
        x, y = over(widget, dialog)
        at = round((x + widget.MARGIN + inset) * scale)
        ys = range(round(y * scale), round((y + widget.height()) * scale))
        return runs_of([rgb(image.pixelColor(at, j)) for j in ys], colour)

    cards = list(dialog.page.cards.values())
    lists = list(dialog.page.lists.values())
    use = dialog.page.use
    out = {"scale": scale, "card0": [row(cards[0], accent), column(cards[0], accent, 40)],
           "card1": [row(cards[1], border), column(cards[1], border, 40)],
           "list": [row(lists[0], border), column(lists[0], border, 20)],
           "use": [row(use, border), column(use, border, 20)]}
    menu = UnitsMenu()
    restyle_all(menu, look)
    menu.current = "SI · kN, m"
    menu.resize(menu.sizeHint())
    menu.show()
    for _ in range(10):
        app.processEvents()
    shot = menu.grab().toImage()
    middle = round(menu.height() / 2 * scale)
    across = [rgb(shot.pixelColor(i, middle)) for i in range(shot.width())]
    down = [rgb(shot.pixelColor(round(menu.width() / 2 * scale), j)) for j in range(shot.height())]
    out["menu"] = [runs_of(across, border), runs_of(down, border)]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
