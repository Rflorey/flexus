"""The Studies ribbon's five buttons as drawn at a display scale of 125 % or 150 %, for
test_studies_look.py, which runs this module in its own process with QT_SCALE_FACTOR and
FLEXUS_LOOK set (a scale can't be changed once the application is up). Builds the page as the
window does (New study with its menu and tight chevron, Duplicate, Settings, Run with its
accent icon, Run all) and prints, as JSON, for each button in device pixels: its size, the
extent of the ink of its icon within the icon's own box, whether its name and chevron are
apart (the blank columns between the name's ink and the chevron's, 0 if they touch), and
whether any ink falls outside the button."""

import json
import os

import numpy as np
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import QMenu, QWidget

from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.chrome import ICON, CommandBar, Ribbon, restyle_all


def ink_of(image, x0, y0, x1, y1, behind, threshold=48):
    """The (columns, rows) flags of the pixels of the box far from ``behind``."""
    part = np.zeros((y1 - y0, x1 - x0), bool)
    for y in range(y0, y1):
        for x in range(x0, x1):
            c = image.pixelColor(x, y)
            part[y - y0, x - x0] = max(abs(c.red() - behind[0]), abs(c.green() - behind[1]),
                                       abs(c.blue() - behind[2])) > threshold
    return part


def main():
    app = boot.application()
    look = looks.Look(os.environ.get("FLEXUS_LOOK", "daylight"))
    looks.apply(app, look)
    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(560, 120)

    def action(text, icon, **props):
        a = QAction(text, holder)
        a.setIconText(text)
        a.setProperty(ICON, icon)
        for key, value in props.items():
            a.setProperty(key, value)
        return a

    run, stop = action("Run", "play"), action("Stop", "stop")
    bar = CommandBar(run, stop, holder)
    bar.hide()  # only the ribbon is looked at
    ribbon = Ribbon(bar, holder)
    page = ribbon.add_page("Studies")
    menu = QMenu("New study", holder)
    for kind in ("Static", "Modal", "Buckling"):
        menu.addAction(kind)
    new = menu.menuAction()
    new.setText("New study")
    new.setIconText("New study")
    new.setProperty(ICON, "newStudy")
    new.setProperty("chevronTight", True)
    group = page.add_group("Study")
    group.add(new, menu)
    group.add(action("Duplicate", "duplicate"))
    group.add(action("Settings", "settings"))
    run_page = action("Run", "play", ribbonAccent=True)
    page.add_group("Run", [run_page, action("Run all", "runAll")])
    ribbon.setGeometry(11, 7, 520, 90)  # not on whole device pixels at 125 %
    restyle_all(holder, look)
    holder.show()
    app.processEvents()
    image = holder.grab().toImage()
    scale = image.devicePixelRatio()

    out = {"scale": scale, "buttons": {}}
    for button in group.buttons + page.groups[1].buttons:
        at = button.mapTo(holder, button.rect().topLeft())
        x0, y0 = round(at.x() * scale), round(at.y() * scale)
        w, h = round(button.width() * scale), round(button.height() * scale)
        corner = image.pixelColor(x0 + 1, y0 + h - 2)  # nothing is drawn there
        behind = (corner.red(), corner.green(), corner.blue())
        pic = ink_of(image, x0, y0, x0 + w, y0 + h, behind)
        # ink just outside the button, in the 2 px around it, which belongs to its neighbours
        # and the ribbon, must not be the button's: look at the button's own box only.
        top = round((button.height() / 2 - (20 + 2 + 14) / 2) * scale)
        side = round(20 * scale)
        icon_x = round((button.width() / 2 - 10) * scale)
        icon_pic = pic[top:top + side + 4, :]
        columns = np.flatnonzero(icon_pic.any(axis=0))
        rows = np.flatnonzero(icon_pic.any(axis=1))
        entry = {"w": w, "h": h, "box": [icon_x, top, side],
                 "icon": [int(columns[0]), int(rows[0]) + top, int(columns[-1]),
                          int(rows[-1]) + top] if len(columns) else None}
        if button.menu() is not None:
            line = pic[top + round(22 * scale):top + round(36 * scale), :]
            cols = np.flatnonzero(line.any(axis=0))
            # The chevron is the last unbroken run of ink columns; the blank columns before
            # it are what keeps it from the name's last letter.
            start = len(cols) - 1
            while start > 0 and cols[start] - cols[start - 1] == 1:
                start -= 1
            entry["apart"] = int(cols[start] - cols[start - 1] - 1) if start else 99
            last = int(cols[-1])
            entry["chevron_inside"] = bool(last < w)
        out["buttons"][button.defaultAction().iconText()] = entry
    print(json.dumps(out))


if __name__ == "__main__":
    main()
