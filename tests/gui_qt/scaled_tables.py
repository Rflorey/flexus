"""The tables' rules and borders as drawn at a display scale of 125 %, for test_tables_look.py,
which runs this module in its own process with QT_SCALE_FACTOR set (a scale can't be changed
once the application is up). Each is looked at across, along a row or a column through the
part's middle; prints, as JSON, the lengths of the runs of its colour, which are one device
pixel each, or for the refused cell's ring, the 2 CSS px of it that Chrome fills whole."""

import json
import os

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from flexus.gui.qt import boot, look as looks
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.window import MainWindow

from .null_viewport import NullViewport


def rgb(colour):
    return (colour.red(), colour.green(), colour.blue())


def near(one, other, within=2):
    return max(abs(a - b) for a, b in zip(one, other, strict=True)) <= within


def runs_of(colours, wanted):
    """The lengths of the runs of ``wanted`` (near it) in ``colours``."""
    out, count = [], 0
    for colour in [*colours, None]:
        if colour is not None and near(colour, wanted):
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
    window.new_example("Footbridge 36 m")
    page = window.open_table("members")
    for _ in range(30):
        app.processEvents()
    window.resize(1440, 860)
    for _ in range(10):
        app.processEvents()
    window.open_table("nodes")
    window.results_panel.show_table("Members")
    page.view.verticalScrollBar().setValue(4 * round(look.px("tbRowH")))  # from member 5
    # the refused cell: member 12's End typed as 99
    model = page.model
    end = next(i for i, c in enumerate(page.spec.columns) if c.key == "end")
    index = model.index(model.row_of(12), end)
    page.view.selectionModel().setCurrentIndex(
        index, page.view.selectionModel().SelectionFlag.NoUpdate)
    page.view.edit(index)
    box = page.view.delegate.editor
    box.line.selectAll()
    QTest.keyClicks(box.line, "99")
    QTest.keyClick(box.line, Qt.Key.Key_Return)
    for _ in range(20):
        app.processEvents()
    image = page.grab().toImage()
    scale = image.devicePixelRatio()
    border, faint = rgb(look.color("border")), rgb(look.color("faint"))
    danger = rgb(look.color("danger"))

    def at(value):
        return round(value * scale)

    def row(y, x0, x1, colour):
        return runs_of([rgb(image.pixelColor(i, at(y))) for i in range(at(x0), at(x1))], colour)

    def column(x, y0, y1, colour):
        return runs_of([rgb(image.pixelColor(at(x), j)) for j in range(at(y0), at(y1))], colour)

    view = page.view
    top = view.viewport().mapTo(page, view.viewport().rect().topLeft()).y()
    row_h = round(look.px("tbRowH"))
    head = round(look.px("tbHeadH"))
    # the rules under the first three rows, down a column with no text in it, and the one
    # under the headings
    first = view.visualRect(model.index(4, 0))  # member 5, the first shown
    def column_starts(x, y0, y1, colour):
        """Where each run of ``colour`` down column ``x`` starts, in device px from the top."""
        found, before = [], False
        for j in range(at(y0), at(y1)):
            hit = near(rgb(image.pixelColor(at(x), j)), colour)
            if hit and not before:
                found.append(j)
            before = hit
        return found

    out = {"scale": scale,
           "row_pitch_at": column_starts(first.x() + 3, top, top + 5 * row_h, border),
           "head_rule_at": column_starts(first.x() + 3, top - head, top, border),
           "heights": [look.px("tbStripH"), look.px("tbHeadH"), look.px("tbRowH")],
           "row_rule": column(first.x() + 3, top, top + 3 * row_h, border),
           "head_rule": column(first.x() + 3, top - head, top, border)}
    tick_col = next(i for i, c in enumerate(page.spec.columns) if c.kind == "check")
    tick = view.delegate.box(view.visualRect(model.index(4, tick_col)))
    tick_at = view.viewport().mapTo(page, tick.topLeft().toPoint())
    out["tick"] = row(tick_at.y() + 7, tick_at.x() - 2, tick_at.x() + 16, faint)
    f = page.strip.filter.geometry()
    out["filter"] = row(f.y() + 12, f.x() - 2, f.x() + f.width() + 2, border)
    a = page.strip.add.geometry()
    out["add"] = row(a.y() + 12, a.x() - 2, a.x() + a.width() + 2, border)
    inner = box.input_rect()
    corner = box.mapTo(page, inner.toRect().topLeft())
    middle = corner.y() + inner.height() / 2
    out["input"] = row(middle, corner.x() - 1, corner.x() + inner.width() + 1, danger)
    ring = rgb(look.color("dangerRing"))
    alpha = look.color("dangerRing").alphaF()
    behind = rgb(image.pixelColor(at(corner.x() - 12), at(middle)))
    composite = tuple(round(b * (1 - alpha) + r * alpha) for b, r in zip(behind, ring, strict=True))
    out["ring"] = row(middle, corner.x() - 8, corner.x(), composite)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
