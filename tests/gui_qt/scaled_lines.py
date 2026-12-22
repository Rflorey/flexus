"""Rules and borders as drawn at a display scale of 125 % or 150 %, for test_properties_look.py,
which runs this module in its own process with QT_SCALE_FACTOR set (a scale can't be changed
once the application is up): the Properties panel's rules and boxes and a card's border, one
device pixel thick each, wherever the scale puts them. Prints, as JSON, the lengths of the
runs of the border's colour across each, and how many pixels on the lines looked at are in
none of the colours the picture holds (a faint second line)."""

import json

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.chrome import Card, restyle_all
from flexus.gui.qt.properties import EditButton, FieldBox, Rule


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


def parts_of(holder, look):
    """The widgets to look at, by name, each where the scale falls differently."""
    parts = {}
    for index in range(8):  # rules, 1 px high, at every fraction of a px
        parts[f"rule{index}"] = Rule(holder)
        parts[f"rule{index}"].setGeometry(0, 3 + 13 * index + index % 3, 40, 1)
    for index in range(4):
        parts[f"box{index}"] = FieldBox(holder, "", look.font("fs"), "text", look)
        parts[f"box{index}"].setGeometry(60, 5 + 31 * index + index, 70, 26)
    parts["button"] = EditButton(holder)
    parts["button"].setGeometry(140, 7, 52, 24)
    for index in range(2):
        parts[f"card{index}"] = Card(f"card{index}", parent=holder)
        parts[f"card{index}"].setGeometry(150 + 70 * index, 50 + 7 * index, 60, 80 + 3 * index)
    return parts


def main():
    app = boot.application()
    look = looks.current()
    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(300, 300)
    parts = parts_of(holder, look)
    restyle_all(holder, look)
    holder.show()
    app.processEvents()
    image = holder.grab().toImage()
    scale = image.devicePixelRatio()
    border, white = rgb(look.color("border")), (255, 255, 255)

    def line(widget, horizontal):
        """The colours along the middle of ``widget``, 3 px each side of it."""
        box = widget.geometry()
        x0, y0 = round(box.x() * scale), round(box.y() * scale)
        w, h = round(box.width() * scale), round(box.height() * scale)
        if horizontal:
            return [rgb(image.pixelColor(x, y0 + h // 2)) for x in range(x0 - 3, x0 + w + 3)]
        return [rgb(image.pixelColor(x0 + w // 2, y)) for y in range(y0 - 3, y0 + h + 3)]

    out = {"scale": scale, "parts": {}}
    for key, widget in parts.items():
        across, down = line(widget, True), line(widget, False)
        if key.startswith("rule"):  # thick across it, 1 px along it, nothing faint beside it
            across = []
        known = {border, white, down[len(down) // 2]}  # and what is inside it
        stray = 0 if key == "button" else sum(c not in known for c in across + down)
        out["parts"][key] = [runs_of(across, border), runs_of(down, border), stray]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
