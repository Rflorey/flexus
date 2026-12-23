"""Draw U8's pictures, in all four looks, with the window offscreen: the Geometry and Model
ribbons each over the Multibody mockup's Model tab as Edge draws it, the Loads ribbon, a
member's Properties with its Section drop-down open and another field refused, and the New
member form.

Usage: QT_QPA_PLATFORM=offscreen python u8_pictures.py OUTDIR   (never run by the tests;
the pictures stay out of git).
"""
# ruff: noqa: E402
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from flexus.gui import themes
from flexus.gui.qt import boot
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.look import Look
from flexus.gui.qt.window import MainWindow, TABS
from tests.gui_qt.null_viewport import NullViewport

WIDTH, HEIGHT = 1440, 900


def make(name):
    appearance = Appearance(None)
    appearance.choose(name)
    window = MainWindow(settings=boot.settings(), viewports=NullViewport, appearance=appearance)
    window.setMinimumSize(0, 0)
    window.resize(WIDTH, HEIGHT - round(Look(name).px("titleH")))
    window.show()
    QApplication.processEvents()
    window.reset_layout()
    window.activateWindow()
    window.new_example("Portal frame (2D)")
    for _ in range(3):
        QApplication.processEvents()
    return window


def pixels(image):
    image = image.convertToFormat(image.Format.Format_RGB888)
    data = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes())
    rows = data.reshape(image.height(), image.bytesPerLine())[:, :3 * image.width()]
    return rows.reshape(image.height(), image.width(), 3).copy()  # the image's memory goes


def ribbon_picture(window):
    box = window.ribbon.geometry()
    top_left = window.ribbon.mapTo(window, QPoint(0, 0))
    image = window.grab().toImage()
    return Image.fromarray(pixels(image)[top_left.y():top_left.y() + box.height(),
                                         top_left.x():top_left.x() + box.width()].copy())


def stacked(mine, name):
    theirs = Image.open(HERE / "model_reference" / f"multibody-{name}-ribbon.png").convert("RGB")
    width = max(mine.width, theirs.width)
    out = Image.new("RGB", (width, mine.height + theirs.height + 12), (128, 128, 128))
    out.paste(mine, (0, 0))
    out.paste(theirs, (0, mine.height + 12))
    return out


def card_picture(window, menu=None, below=None, margin=8):
    """The Properties card as the window shows it, and the open ``menu`` of the select
    ``below``, which Qt placed to fit the offscreen screen, over it where it would open."""
    image = Image.fromarray(pixels(window.grab().toImage()))
    card = window.properties
    corner = card.mapTo(window, QPoint(0, 0))
    box = (corner.x() - margin, corner.y() - margin, corner.x() + card.width() + margin,
           corner.y() + card.height() + margin)
    if menu is not None:
        at = below.mapTo(window, QPoint(0, below.height()))
        image.paste(Image.fromarray(pixels(menu.grab().toImage())), (at.x(), at.y()))
    return image.crop(box)


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    for name in themes.NAMES:
        window = make(name)
        for tab in ("Geometry", "Model", "Loads"):
            window.command_bar.tabs[TABS.index(tab)].click()
            QApplication.processEvents()
            mine = ribbon_picture(window)
            if tab != "Loads":
                mine = stacked(mine, name)
            mine.save(out / f"{name}-{tab.lower()}-ribbon.png")
        window.command_bar.tabs[0].click()
        window.select(("member", 2))
        QApplication.processEvents()
        panel = window.properties_panel
        end = panel.field("members.end")
        end.setFocus(Qt.FocusReason.TabFocusReason)
        end.selectAll()
        QTest.keyClicks(end, "abc")
        QTest.keyClick(end, Qt.Key.Key_Return)
        box = panel.field("members.section")
        box.open_menu()
        for _ in range(3):
            QApplication.processEvents()
        card_picture(window, box.menu, box).save(out / f"{name}-edit.png")
        box.menu.hide()
        window.select(("node", 2))
        window.add_part("member")
        for _ in range(3):
            QApplication.processEvents()
        card_picture(window).save(out / f"{name}-new.png")
        window.cancel_new()
        window.close()
        QApplication.processEvents()


if __name__ == "__main__":
    boot.application()
    main(Path(sys.argv[1]))
