"""U8's editing parts as drawn at a display scale of 125 % or 150 %, for test_editing_look.py,
which runs this module in its own process with QT_SCALE_FACTOR and FLEXUS_LOOK set (a scale
can't be changed once the application is up): the rules between the groups of the Geometry,
Model and Loads tabs, the focus ring and the error ring of a number box, a select and a tick
box, a tick box's border, a Properties rule, and the New form's Add and Cancel. Prints, as JSON,
for each, the lengths of the runs of the colour looked for across it, and how many of the
pixels looked at are in none of the colours beside it (a faint second line)."""

import json
import os

from PySide6.QtCore import QPoint, Qt

from flexus.gui.qt import boot
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import RibbonRule
from flexus.gui.qt.window import TABS, MainWindow
from tests.gui_qt.null_viewport import NullViewport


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
    name = os.environ.get("FLEXUS_LOOK", "daylight")
    appearance = Appearance(None)
    appearance.choose(name)
    window = MainWindow(settings=boot.settings(), viewports=NullViewport, appearance=appearance)
    window.setMinimumSize(0, 0)
    window.resize(1440, 860)
    window.show()
    app.processEvents()
    window.reset_layout()
    window.activateWindow()
    window.new_example("Portal frame (2D)")
    for _ in range(3):
        app.processEvents()
    look = window.look
    scale = window.grab().toImage().devicePixelRatio()
    out = {"scale": scale, "parts": {}}

    def image():
        return window.grab().toImage()

    def origin(widget):
        at = widget.mapTo(window, QPoint(0, 0))
        return round(at.x() * scale), round(at.y() * scale)

    def colours_along(picture, x, y, dx, dy, count):
        return [rgb(picture.pixelColor(x + dx * i, y + dy * i)) for i in range(count)]

    def near(a, b, tolerance=8):
        return all(abs(p - q) <= tolerance for p, q in zip(a, b, strict=True))

    def record(key, colours, wanted, beside):
        """The runs of ``wanted`` along ``colours``, and the pixels in neither it nor the
        colours ``beside`` it."""
        stray = sum(not any(near(c, k) for k in (wanted, *beside)) for c in colours)
        out["parts"][key] = [runs_of(colours, wanted), stray]

    border = rgb(look.color("border"))
    # The rules between the groups of the new tabs, 20 px in from the ribbon's top.
    for tab in ("Geometry", "Model", "Loads"):
        window.command_bar.tabs[TABS.index(tab)].click()
        app.processEvents()
        picture = image()
        page = window.ribbon.pages.widget(TABS.index(tab))
        for index, rule in enumerate(page.findChildren(RibbonRule)):
            x0, y0 = origin(rule)
            x = x0 + round(4 * scale)
            row = colours_along(picture, x - 3, y0 + round(20 * scale), 1, 0, 7)
            record(f"{tab}-rule{index}", row, border, (row[0], row[-1]))
    window.command_bar.tabs[0].click()
    # A member's Properties: a section's rule, then a focused number box, a refused select.
    window.select(("member", 2))
    app.processEvents()
    panel = window.properties_panel
    rule = panel.section("definition").rule
    x0, y0 = origin(rule)
    picture = image()
    column = colours_along(picture, x0 + round(40 * scale), y0 - 3, 0, 1, 7)
    record("panel-rule", column, border, (column[0], column[-1]))

    def ring_down(widget, wanted, key):
        """The colours down the middle of ``widget``'s top edge, 3 device px outside it to 6
        inside, where the ring is."""
        picture = image()
        x0, y0 = origin(widget)
        w = round(widget.width() * scale)
        column = colours_along(picture, x0 + w // 2, y0 - 3, 0, 1, 10)
        record(key, column, wanted, (column[0], rgb(look.color("field"))))

    box = panel.field("members.roll")
    box.setFocus(Qt.FocusReason.TabFocusReason)
    app.processEvents()
    ring_down(box, rgb(look.color("accent")), "focus-ring")
    panel.show_error("members.roll", "The roll angle must be a number, not 'abc'.")
    app.processEvents()
    ring_down(panel.field("members.roll"), rgb(look.color("warning")), "error-ring")
    panel.clear_error()
    panel.show_error("members.section", "no")
    app.processEvents()
    ring_down(panel.field("members.section"), rgb(look.color("warning")), "select-error-ring")
    panel.clear_error()
    # A support's tick boxes: the border of an unticked one, one device pixel round it.
    window.select(("node", 1))
    app.processEvents()
    ticks = [panel.field(f"supports.{dof}") for dof in ("ux", "uy", "uz", "rx", "ry", "rz")]
    ticks[0].toggle()
    app.processEvents()
    ticks = [panel.field(f"supports.{dof}") for dof in ("ux", "uy", "uz", "rx", "ry", "rz")]
    tick = ticks[0]
    assert not tick.checked
    picture = image()
    x0, y0 = origin(tick)
    middle = y0 + round(tick.height() * scale / 2)
    row = colours_along(picture, x0 - 3, middle, 1, 0, round(14 * scale) + 6)
    record("tick-border", row, border, (row[0], rgb(look.color("field"))))
    # The ring a tick box has with the keyboard, 2 px outside its box: down its middle.
    tick.setFocus(Qt.FocusReason.TabFocusReason)
    app.processEvents()
    picture = image()
    x0, y0 = origin(tick)
    column = colours_along(picture, x0 + round(7 * scale), y0, 0, 1, round(tick.height() * scale))
    record("tick-ring", column, rgb(look.color("accent")),
           (column[0], rgb(look.color("field")), border))
    # ... and across it, left and right, which the widget's own edge used to clip.
    row = colours_along(picture, x0 - 3, y0 + round(tick.height() * scale / 2), 1, 0,
                        round(14 * scale) + 6)
    record("tick-ring-row", row, rgb(look.color("accent")),
           (row[0], rgb(look.color("field")), border))
    # The New form's Add: its accent down a column 10 px in, past its corners, one run as high
    # as the button, and its width, with Cancel 8 px after it.
    window.add_part("support")
    app.processEvents()
    add, cancel = panel.section("definition").rows[-1].cells
    picture = image()
    x0, y0 = origin(add)
    accent = rgb(look.color("accent"))
    column = colours_along(picture, x0 + round(10 * scale), y0 - 3, 0, 1,
                           round(add.height() * scale) + 6)
    record("add-button", column, accent, (column[0],))
    out["add"] = [round(add.width() * scale), add.width(), cancel.x() - add.x() - add.width(),
                  round(add.height() * scale)]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
