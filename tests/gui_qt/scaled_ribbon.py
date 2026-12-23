"""The ribbon's border and the rules between its groups as drawn at a display scale of 125 % or
150 %, for test_results_look.py, which runs this module in its own process with QT_SCALE_FACTOR
and FLEXUS_LOOK set (a scale can't be changed once the application is up): each one device pixel
thick wherever the scale puts it, with no faint second line beside it. Prints, as JSON, the
lengths of the runs of the border's colour across each, and how many pixels on the lines looked
at are in none of the colours the picture holds."""

import json
import os

from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import QWidget

from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.chrome import ICON, CommandBar, Ribbon, restyle_all


def rgb(colour):
    return (colour.red(), colour.green(), colour.blue())


def runs_of(colours, wanted):
    out, count = [], 0
    for colour in colours:
        if colour == wanted:
            count += 1
        elif count:
            out.append(count)
            count = 0
    return out + ([count] if count else [])


def main():
    app = boot.application()
    look = looks.Look(os.environ.get("FLEXUS_LOOK", "daylight"))
    looks.apply(app, look)
    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(520, 120)
    run, stop = QAction("Run", holder), QAction("Stop", holder)
    run.setProperty(ICON, "play")
    stop.setProperty(ICON, "stop")
    bar = CommandBar(run, stop, holder)
    ribbon = Ribbon(bar, holder)
    page = ribbon.add_page("Results")
    for title in ("One", "Two", "Three"):
        actions = [QAction(f"{title} a", holder), QAction(f"{title} b", holder)]
        for action in actions:
            action.setProperty(ICON, "disp")
        page.add_group(title, actions)
    ribbon.setGeometry(11, 7, 497, 70)  # not on whole device pixels at 125 %
    restyle_all(holder, look)
    holder.show()
    app.processEvents()
    image = holder.grab().toImage()
    scale = image.devicePixelRatio()
    border = rgb(look.color("border"))
    box = ribbon.geometry()
    x0, y0 = round(box.x() * scale), round(box.y() * scale)
    w, h = round(box.width() * scale), round(box.height() * scale)

    def column(x, y_from, y_to):
        return [rgb(image.pixelColor(x, y)) for y in range(y_from, y_to)]

    def row(y, x_from, x_to):
        return [rgb(image.pixelColor(x, y)) for x in range(x_from, x_to)]

    out = {"scale": scale, "parts": {}}

    def near(a, b, tolerance=8):
        return all(abs(p - q) <= tolerance for p, q in zip(a, b, strict=True))

    # Three device pixels each side of each edge, in the middle of it, clear of the buttons.
    lines = {"top": column(x0 + w // 2, y0 - 3, y0 + 4), "bottom": column(
        x0 + w // 2, y0 + h - 4, y0 + h + 3), "left": row(y0 + h // 2, x0 - 3, x0 + 4),
        "right": row(y0 + h // 2, x0 + w - 4, x0 + w + 3)}
    # The rules between the groups, 20 px in from the ribbon's top, where no button is.
    from flexus.gui.qt.chrome import RibbonRule
    for index, rule in enumerate(page.findChildren(RibbonRule)):
        at = rule.mapTo(holder, rule.rect().topLeft())
        x = round((at.x() + 4) * scale)
        lines[f"rule{index}"] = row(round((at.y() + 20) * scale), x - 3, x + 4)
    for key, colours in lines.items():
        # What is beside the line is its two sides' colours, whatever they are (a fill may be
        # a gradient): anything else is a second, fainter line.
        known = [colours[0], colours[-1], border]
        stray = sum(not any(near(c, k) for k in known) for c in colours)
        out["parts"][key] = [runs_of(colours, border), stray]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
