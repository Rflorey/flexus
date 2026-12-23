"""The bottom panel's lines as drawn at a display scale of 125 % or 150 %, for test_bottom_look.py,
which runs this module in its own process with QT_SCALE_FACTOR set (a scale can't be changed once
the application is up): the Plot's grid, axes and ticks, one device pixel thick each wherever the
scale puts them, and the tab strip's underline, whole device pixels of the accent with nothing
between it and the strip. Prints, as JSON, the scale, the lengths of the runs of the grid's colour
across a row and down a column of the figure, how many pixels there are of no colour the figure
holds across the grid's lines (a faint second line), and the rows the underline covers.

Then the real card, the window's bottom card with its tab strip (and the badge on Problems), title
line with its chips, figure with the playhead, and the status bar's warning item, as it is drawn
at the scale: what each of its one-pixel lines is made of (the strip's rule, the chips' borders,
the playhead, the badge's edge), in runs of device pixels and the pixels beside them, and whether
any text is wider than what holds it, in "card"."""

import json

import numpy as np
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from flexus.app import diagrams, plots
from flexus.app.jobs import InlineJobRunner
from flexus.app.problems import WARNING, Problem
from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.panels import PanelTabBar
from flexus.gui.qt.plot import MplBackend
from flexus.gui.qt.window import MainWindow

from .null_viewport import NullViewport
from .pictures import rgb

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


def column_runs(shot, column, rows, colour, within=6):
    """The lengths of the runs, down ``column`` of ``shot`` over ``rows``, of pixels in
    ``colour``."""
    return runs_of(np.abs(shot[rows[0]:rows[1], column].astype(int) - colour).max(axis=1)
                   < within)


def row_runs(shot, row, columns, colour, within=6):
    return runs_of(np.abs(shot[row, columns[0]:columns[1]].astype(int) - colour).max(axis=1)
                   < within)


def tint(colour):
    return np.array([colour.red(), colour.green(), colour.blue()])


def the_card(app, look, ratio):
    """The window at the mockups' size, its bottom card with the plot of B7 and one warning,
    and what each of its one-pixel lines comes to in device pixels."""
    from tests.gui_qt.test_bottom_look import SHORT, mockup_plot

    appearance = Appearance(None)
    appearance.choose(look.name)
    window = MainWindow(settings=boot.settings(), viewports=NullViewport, runner=InlineJobRunner(),
                        appearance=appearance)
    window.setMinimumSize(0, 0)
    window.resize(1440, 900 - round(look.px("titleH")))
    window.show()
    for _ in range(5):
        app.processEvents()
    window.reset_layout()
    panel = window.results_panel
    panel.show_problems([Problem(WARNING, SHORT, None)])
    panel.plot.show_plot(mockup_plot())
    canvas = panel.plot.canvas
    canvas.meet = True
    canvas.pinned = 1.23  # the playhead off the grid's lines, where it falls between pixels
    window.problem_item.setText(SHORT)
    window.problem_item.show()
    for _ in range(8):
        app.processEvents()
    bottom = window.bottom
    shot = rgb(bottom.grab().toImage())
    status = rgb(window.status_bar.grab().toImage())

    def device(widget, x, y):
        point = widget.mapTo(bottom, widget.rect().topLeft())
        return round((point.x() + x) * ratio), round((point.y() + y) * ratio)

    border, accent = tint(look.color("border")), tint(look.color("accent"))
    found = {}
    # The rule under the strip: down a column clear of the tabs, as many device pixels of the
    # border colour as its one logical px comes to, and nothing between it and the card.
    bar = panel.tabs.tabBar()
    strip_bottom = round((bar.mapTo(bottom, bar.rect().bottomLeft()).y() + 1) * ratio)
    column = round((bottom.width() - 120) * ratio)
    found["rule"] = column_runs(shot, column, (strip_bottom - 4, strip_bottom + 4), border)
    # Each chip's border, down and across its middle: the first and the last device pixel.
    chips = []
    header = panel.plot.header
    for rect in header.chip_rects():
        x0, y0 = device(header, rect.left(), rect.top())
        x1, y1 = device(header, rect.right(), rect.bottom())
        # Down a column 12 px in, clear of the corners and of the glyph's stroke (which is
        # at the chip's middle): the top and the bottom border; across a row 3 px in from the
        # top, beyond the corners' curve: the left and the right.
        down = column_runs(shot, x0 + round(12 * ratio), (y0 - 3, y1 + 3), border)
        near_top = y0 + round(6 * ratio)
        across = (row_runs(shot, near_top, (x0 - 3, x0 + 4), border)
                  + row_runs(shot, near_top, (x1 - 3, x1 + 4), border))
        chips.append({"down": down, "across": across})
    found["chips"] = chips
    # The playhead, in the rows between the two panels: one column of the accent, and the
    # column beside it either side the card's or the grid's own, never tinted by the accent.
    lay = canvas.layout()
    top_y, bottom_y = lay.panels[0][1] + 2, lay.panels[1][0] - 2
    _, row0 = device(canvas, 0, top_y)
    _, row1 = device(canvas, 0, bottom_y)
    left, _ = device(canvas, lay.px(1.23), 0)
    band = shot[row0:row1, left - 4:left + 5].astype(int)
    lit = np.abs(band - accent).max(axis=2) < 6
    columns = sorted({int(c) for c in np.nonzero(lit)[1]})
    spill = sum(int(np.abs(band[r, c] - band[r, 0]).max() > 6 and not lit[r, c])
                for r in range(band.shape[0]) for c in range(band.shape[1])
                if lit[r].any() and c not in columns)
    found["playhead"] = {"columns": columns, "rows": int(lit.any(axis=1).sum()), "spill": spill}
    # The badge: along a row through it, its first and last device pixel are the warning colour
    # whole, and the pixel before and after it the strip's (no half-covered pixel at an edge).
    tab = bar.tabRect(1)
    middle = bar.mapTo(bottom, tab.center())
    row = round(middle.y() * ratio)
    span = (round(bar.mapTo(bottom, tab.topLeft()).x() * ratio),
            round(bar.mapTo(bottom, tab.topRight()).x() * ratio) + 4)
    warning = tint(look.color("warning"))
    hit = np.nonzero(np.abs(shot[row, span[0]:span[1]].astype(int) - warning).max(axis=1) < 6)[0]
    strip = shot[row, span[0] - 2]
    ends = []
    for first, outer in ((hit.min(), hit.min() - 1), (hit.max(), hit.max() + 1)):
        ends.append([int(np.abs(shot[row, span[0] + first].astype(int) - warning).max()),
                     int(np.abs(shot[row, span[0] + outer].astype(int) - strip).max())])
    found["badge"] = ends
    # No text is wider than what holds it.
    wide = []
    for i in range(bar.count()):
        need = bar.fontMetrics().horizontalAdvance(bar.tabText(i))
        if need > bar.tabRect(i).width():
            wide.append((bar.tabText(i), need, bar.tabRect(i).width()))
    header = panel.plot.header
    for chip, rect in zip(header.chips(), header.chip_rects(), strict=True):
        words = sum(header._piece_width(t, sub) for item in chip[1] for t, _, sub in item)
        if 1 + 8 + 18 + 6 * len(chip[1]) + words + 8 + 1 > rect.width() + 0.01:
            wide.append(("chip", words, rect.width()))
    item = window.problem_item
    if item.label.fontMetrics().horizontalAdvance(item.label.text()) > item.label.width():
        wide.append(("status", item.label.fontMetrics().horizontalAdvance(item.label.text()),
                     item.label.width()))
    found["wide"] = wide
    found["status"] = {"width": round(item.width() * ratio), "ink_right": int(
        (np.abs(status.astype(int) - status[2, 2]).max(axis=2) > 40)[
            :, round(item.mapTo(window.status_bar, item.rect().topLeft()).x() * ratio):
            round((item.mapTo(window.status_bar, item.rect().topLeft()).x() + item.width())
                  * ratio)].any(axis=0).nonzero()[0].max())}
    found["accent"] = [int(c) for c in accent]
    window.hide()
    window.deleteLater()
    return found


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
                      "bar": [bar.height(), shot.height()],
                      "card": the_card(app, look, ratio)}))


if __name__ == "__main__":
    main()
