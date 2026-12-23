"""The bottom panel's lines as drawn at a display scale of 125 % or 150 %, for test_bottom_look.py,
which runs this module in its own process with QT_SCALE_FACTOR set (a scale can't be changed once
the application is up): the Plot's grid, axes and ticks, one device pixel thick each wherever the
scale puts them, and the tab strip's underline, whole device pixels of the accent with nothing
between it and the strip. Prints, as JSON, the scale, the lengths of the runs of the grid's colour
across a row and down a column of the figure, how many pixels there are of no colour the figure
holds across the grid's lines (a faint second line), and the rows the underline covers."""

import json

import numpy as np
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.app import diagrams, plots
from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.panels import PanelTabBar
from flexus.gui.qt.plot import MplBackend

WIDTH, HEIGHT = 802, 150


def mockup():
    x = np.linspace(0.0, 3.0, 41)
    my = 4.0 * np.sin(np.pi * x / 3.0) - 0.5
    vz = 8.0 * np.cos(np.pi * x / 3.0)
    top = plots.Panel(diagrams.force_named("My"), my, 6.0, True, -1)
    strip = plots.Panel(diagrams.force_named("Vz"), vz, 12.0, False, 1)
    return plots.MemberPlot("B7", 3.0, x, top, strip)


def runs_of(flags):
    out, count = [], 0
    for flag in flags:
        if flag:
            count += 1
        elif count:
            out.append(count)
            count = 0
    return out + ([count] if count else [])


def main():
    app = boot.application()
    look = looks.current()
    ratio = app.primaryScreen().devicePixelRatio()
    image = MplBackend().render(mockup(), look, WIDTH, HEIGHT, ratio, None)
    pixels = np.zeros((image.height(), image.width(), 3), dtype=int)
    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            pixels[y, x] = (c.red(), c.green(), c.blue())
    border = look.color("border")
    wanted = np.array([border.red(), border.green(), border.blue()])
    # A row clear of the horizontal lines and the curve (the strip's, between its lines), and a
    # column clear of the vertical ones: the figure's grid is 1 device pixel thick in each.
    # (The figure is transparent: the border colour over nothing, premultiplied, is itself.)
    def is_grid(row_or_col):
        return (np.abs(row_or_col[:, :3] - wanted).max(axis=1) < 6) & (row_or_col[:, 3] > 250)
    rgba = np.zeros((image.height(), image.width(), 4), dtype=int)
    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            rgba[y, x] = (c.red(), c.green(), c.blue(), c.alpha())
    row = int(round((12 + 4) * ratio))  # inside the top panel, over the curve: the verticals
    column = int(round(100 * ratio))  # clear of the vertical lines
    across, down = runs_of(is_grid(rgba[row])), runs_of(is_grid(rgba[:, column]))
    # Pixels along the grid's verticals that are neither the grid colour nor clear nor the curve's.
    line_x = [x for x, flag in enumerate(is_grid(rgba[row])) if flag]
    stray = 0
    for x in line_x:
        for dx in (-2, 2):
            if 0 <= x + dx < rgba.shape[1] and rgba[row, x + dx, 3] > 20:
                stray += 1
    # The tab strip's underline.
    holder = QWidget()
    holder.setAutoFillBackground(True)
    holder.setPalette(QColor("#ffffff"))
    holder.resize(300, 60)
    bar = PanelTabBar(holder)
    for name in ("Plot", "Problems", "Log"):
        bar.addTab(name)
    bar.setCurrentIndex(0)
    bar.set_look(look)
    bar.move(0, 10)
    bar.resize(300, bar.tabSizeHint(0).height())
    holder.show()
    app.processEvents()
    shot = holder.grab().toImage()
    accent = look.color("accent")
    covered = []
    middle = int(round((bar.tabRect(0).center().x()) * ratio))
    for y in range(shot.height()):
        c = shot.pixelColor(middle, y)
        covered.append((c.red(), c.green(), c.blue()))
    accent_rows = [i for i, c in enumerate(covered)
                   if max(abs(c[0] - accent.red()), abs(c[1] - accent.green()),
                          abs(c[2] - accent.blue())) < 6]
    known = {(255, 255, 255), (accent.red(), accent.green(), accent.blue())}
    text_free = [c for i, c in enumerate(covered)
                 if i >= int(round((10 + bar.height() - 4) * ratio))]
    faint = sum(c not in known for c in text_free)
    print(json.dumps({"scale": ratio, "across": across, "down": down, "stray": stray,
                      "accent_rows": accent_rows, "faint": faint,
                      "bar": [bar.height(), shot.height()]}))


if __name__ == "__main__":
    main()
