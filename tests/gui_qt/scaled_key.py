"""The diagram key's border and rule, a peak label's stem and the selected member's tag's stem
as drawn at a display scale of 125 % or 150 %, for test_diagrams_look.py, which runs this module
in its own process with QT_SCALE_FACTOR (and FLEXUS_LOOK, the look to draw in) set (a scale can't
be changed once the application is up): each one device pixel thick wherever the scale puts
them. Prints, as JSON, the lengths of the runs of the border's colour across the key's four
edges and the rule, and of a stem's colour across each stem, and how many pixels on the lines
looked at are in none of the colours the picture holds (a faint second line)."""

import json
import os

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.app import diagrams
from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.diagramcards import DiagramKey, PeakLabel, SelectionTag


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
    force, per_metre, peak, envelope = diagrams.force_named("My"), 4.5, 1.0, False


def main():
    app = boot.application()
    look = looks.Look(os.environ["FLEXUS_LOOK"])
    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(560, 460)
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
    out["parts"].update(stems(app, holder, look, scale))
    print(json.dumps(out))


def stems(app, holder, look, scale):
    """The runs of the stem's colour across the middle of each stem of three peak labels and
    three tags, each at a fraction of a px, as a scale puts them: {part: [runs, stray]}."""
    white = QColor("#ffffff")
    made = []
    for index, (x, y) in enumerate(((100.0, 250.0), (300.4, 254.3), (480.7, 257.6))):
        label = PeakLabel(holder)
        label.set_look(look)
        label.set_backdrop(white, white, 460, y)
        label.show_peak("B7", 4.02, "kN·m")
        width, height = label.chip_size()
        label.put((x, y), "up", (x - width / 2, y - diagrams.STEM - height, width, height))
        label.show()
        made.append((f"peak{index}", look.color("faint"), x, y))
        tag = SelectionTag(holder)
        tag.set_look(look)
        tag.set_backdrop(white, white, 460, y + 120)
        tag.show_member("B7", "Bottom chord")
        width, height = tag.tag_size()
        y += 120
        tag.put((x, y), "up", (x - width / 2, y - diagrams.STEM - height, width, height))
        tag.show()
        made.append((f"tag{index}", look.color("accent"), x, y))
    app.processEvents()
    app.processEvents()
    image = holder.grab().toImage()
    out = {}
    for name, colour, x, y in made:
        stem = rgb(colour)
        row = round((y - diagrams.STEM / 2) * scale)  # across the stem's middle
        left = round(x * scale)
        colours = [rgb(image.pixelColor(px, row)) for px in range(left - 6, left + 7)]
        known = {rgb(white), stem}
        out[name] = [runs_of(colours, stem), sum(c not in known for c in colours)]
    return out


if __name__ == "__main__":
    main()
