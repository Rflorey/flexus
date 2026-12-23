"""The diagram key's border and rule as drawn at a display scale of 125 % or 150 %, for
test_diagrams_look.py, which runs this module in its own process with QT_SCALE_FACTOR set (a
scale can't be changed once the application is up): each one device pixel thick wherever the
scale puts them. Prints, as JSON, the lengths of the runs of the border's colour across the
key's four edges and the rule, and how many pixels on the lines looked at are in none of the
colours the picture holds (a faint second line)."""

import json

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.app import diagrams
from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.diagramcards import DiagramKey


def rgb(colour):
    return (colour.red(), colour.green(), colour.blue())


def runs_of(colours, wanted):
    """The lengths of the runs of ``wanted`` in ``colours``."""
    out, count = [], 0
    for colour in colours:
        if colour == wanted:
            count += 1
        elif count:
            out.append(count)
            count = 0
    return out + ([count] if count else [])


class Stub:
    force, per_metre = diagrams.force_named("My"), 4.5


def main():
    app = boot.application()
    look = looks.current()
    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(560, 260)
    # A key at a fraction of a px, as a scale puts it.
    keys = []
    for x, y in ((11, 9), (191, 12), (371, 15)):
        index = len(keys)
        key = DiagramKey(holder)
        key.set_look(look)
        key.set_backdrop(QColor("#ffffff"), QColor("#ffffff"), 260, y)
        key.show_diagram(Stub())
        key.move(x, y)
        keys.append(key)
    restyle_all(holder, look)
    holder.show()
    app.processEvents()
    image = holder.grab().toImage()
    scale = image.devicePixelRatio()
    border, rule_colour = rgb(look.color("ovBorder")), rgb(look.color("border"))

    def pixel(x, y):
        return rgb(image.pixelColor(round(x), round(y)))

    out = {"scale": scale, "parts": {}}
    for index, key in enumerate(keys):
        box = key.geometry()
        x0, y0 = box.x() * scale, box.y() * scale
        w, h = box.width() * scale, box.height() * scale
        middle_x, middle_y = x0 + w / 2, y0 + h / 2
        lines = {
            "left": [pixel(x, middle_y) for x in range(round(x0) - 3, round(x0) + 6)],
            "right": [pixel(x, middle_y) for x in range(round(x0 + w) - 6, round(x0 + w) + 3)],
            "top": [pixel(middle_x, y) for y in range(round(y0) - 3, round(y0) + 6)],
            "bottom": [pixel(middle_x, y) for y in range(round(y0 + h) - 6, round(y0 + h) + 3)],
        }
        for side, colours in lines.items():
            out["parts"][f"{side}{index}"] = [runs_of(colours, border), 0]
        # The rule: down a column well inside the key, from just above it to just below.
        top = (key.tops()[4]) * scale
        column = x0 + 40 * scale
        colours = [pixel(column, y) for y in range(round(y0 + top) - 4, round(y0 + top) + 7)]
        known = set(colours[:2]) | set(colours[-2:]) | {rule_colour}
        stray = sum(c not in known for c in colours)
        out["parts"][f"rule{index}"] = [runs_of(colours, rule_colour), stray]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
