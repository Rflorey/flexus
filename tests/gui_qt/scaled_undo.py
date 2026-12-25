"""The command bar's rule and the study card's buttons as drawn at a display scale of 125 %, for
test_undo_look.py, which runs this module in its own process with QT_SCALE_FACTOR set (a scale
can't be changed once the application is up). The rule is looked at along a row, the buttons'
border along a row through the Run button's middle; prints, as JSON, the lengths of the runs of
the colour of each (one device pixel each) and the heights, in device px, of Undo and the card's
Run."""

import json
import os

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.gui.qt import boot
from flexus.gui.qt import look as looks
from flexus.gui.qt.chrome import ICON, CommandBar, restyle_all
from flexus.gui.qt.studycard import StudyCard

from .scaled_card import rgb, runs_of


def main():
    app = boot.application()
    look = looks.Look(os.environ.get("FLEXUS_LOOK", "daylight"))
    looks.apply(app, look)
    from PySide6.QtGui import QAction

    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(900, 200)
    undo, redo = QAction("Undo", holder), QAction("Redo", holder)
    undo.setProperty(ICON, "undo")
    redo.setProperty(ICON, "redo")
    stop = QAction("Stop", holder)
    stop.setProperty(ICON, "stop")
    bar = CommandBar(QAction("Run", holder), stop, holder, undo, redo)
    bar.move(21, 11)
    card = StudyCard(holder)
    card.move(21, 101)
    restyle_all(holder, look)
    card.show_card([("Static — All loads", "head")], [("deflected", "Displacement", "disp")],
                   "deflected", None, stale=(1, "Undo (Ctrl+Z)"))
    card.set_backdrop(QColor("#ffffff"), QColor("#ffffff"), 200, 20)
    holder.show()
    bar.show()
    card.show()
    app.processEvents()
    image = holder.grab().toImage()
    scale = image.devicePixelRatio()
    out = {"scale": scale}
    rule = bar.history_rule
    origin = rule.mapTo(holder, rule.rect().topLeft())
    y = round((origin.y() + 9) * scale)
    row = [rgb(image.pixelColor(x, y)) for x in range(round(origin.x() * scale) - 3,
                                                       round((origin.x() + 1) * scale) + 3)]
    out["rule"] = runs_of(row, rgb(look.color("border")))
    button = card.run_button
    top = button.mapTo(holder, button.rect().topLeft())
    y = round((top.y() + button.height() / 2) * scale)
    row = [rgb(image.pixelColor(x, y)) for x in range(round(top.x() * scale) - 3,
                                                       round(top.x() * scale) + 6)]
    out["button"] = runs_of(row, rgb(look.color("border")))
    out["heights"] = [round(bar.undo_button.height() * scale), round(button.height() * scale)]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
