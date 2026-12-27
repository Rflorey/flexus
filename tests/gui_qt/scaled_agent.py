"""The agent's menu and a checkbox of Settings ▸ AI agents as drawn at a display scale of
125 %, for test_agent_look.py, which runs this module in its own process with QT_SCALE_FACTOR
set. Prints, as JSON, the width in device px of each border along a row through its middle, and
the menu's width in device px."""

import json
import os

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.gui.qt import boot
from flexus.gui.qt import look as looks
from flexus.gui.qt.agentmenu import AgentMenu
from flexus.gui.qt.agentwidgets import MARGIN, CheckRow

from .scaled_u11 import border_width, row_of


def main():
    app = boot.application()
    look = looks.Look(os.environ.get("FLEXUS_LOOK", "daylight"))
    looks.apply(app, look)
    menu = AgentMenu()
    menu.set_look(look)
    menu.resize(menu.sizeHint())
    image, row = row_of(menu, 0.3)
    result = {"menu_border": border_width(row, look.color("border")),
              "menu_width": round(menu.width() * 1.25)}
    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(300, 60)
    box = CheckRow("Let agents work on the open project", holder)
    box.set_look(look)
    box.place(QRectF(8, 8, 260, 18), QRectF(8, 10, 14, 14), QPointF(30, 21))
    image, row = row_of(box, (MARGIN + 9) / box.height())
    result["box_border"] = border_width(row[round(MARGIN * 1.25):], look.color("faint"))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
