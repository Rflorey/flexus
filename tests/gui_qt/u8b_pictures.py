"""Draw U8b's pictures, in all four looks, with the window offscreen: the Units page over the
Units mockup as Edge draws it, the footbridge with Dimensions and Scale bar on and the units menu
open beside the Dimensions mockup, and the footbridge's Properties and legend in US · kip, ft.

Usage: QT_QPA_PLATFORM=offscreen FLEXUS_VIEWPORT=image python u8b_pictures.py OUTDIR MOCKDIR
(MOCKDIR holds units-<look>.png and dimensions-<look>.png, from docs/design/tools/
render_mockups.py at --scale 1; never run by the tests; the pictures stay out of git).
"""
# ruff: noqa: E402
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from flexus.app import templates
from flexus.app import views as rules
from flexus.gui.qt import boot
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.look import Look
from flexus.gui.qt.settings import SettingsDialog
from flexus.gui.qt.window import MainWindow

LOOKS = ("daylight", "drafting", "graphite", "midnight")
WIDTH, HEIGHT = 1440, 900


def pixels(image):
    image = image.convertToFormat(image.Format.Format_RGB888)
    data = np.frombuffer(image.constBits(), np.uint8, image.sizeInBytes())
    rows = data.reshape(image.height(), image.bytesPerLine())[:, :3 * image.width()]
    return rows.reshape(image.height(), image.width(), 3).copy()


def grab(widget):
    return Image.fromarray(pixels(widget.grab().toImage()))


def make(name):
    appearance = Appearance(None)
    appearance.choose(name)
    window = MainWindow(settings=boot.settings(), appearance=appearance)
    window.setMinimumSize(0, 0)
    window.resize(WIDTH, HEIGHT - round(Look(name).px("titleH")))
    window.show()
    for _ in range(40):
        QApplication.processEvents()
    window.reset_layout()
    window.activateWindow()
    window.session.load(templates.footbridge())
    for _ in range(40):
        QApplication.processEvents()
    return window


def stack(mine, theirs, vertical=True):
    if vertical:
        width = max(mine.width, theirs.width)
        out = Image.new("RGB", (width, mine.height + theirs.height + 12), (128, 128, 128))
        out.paste(mine, (0, 0))
        out.paste(theirs, (0, mine.height + 12))
    else:
        out = Image.new("RGB", (mine.width + theirs.width + 12, max(mine.height, theirs.height)),
                        (128, 128, 128))
        out.paste(mine, (0, 0))
        out.paste(theirs, (mine.width + 12, 0))
    return out


def settle(count=40):
    for _ in range(count):
        QApplication.processEvents()


def main(out, mock):
    app = QApplication.instance() or QApplication([])  # noqa: F841 (kept alive)
    out.mkdir(parents=True, exist_ok=True)
    for name in LOOKS:
        window = make(name)
        # the units page
        dialog = SettingsDialog(window.appearance, window, window.units_choice, "Units")
        window.units_choice.begin()
        restyle_all(dialog, Look(name))
        dialog.show()
        settle()
        theirs = Image.open(Path(mock) / f"units-{name}.png").convert("RGB")
        mine = grab(dialog)
        stack(mine, theirs.crop((1, 41, theirs.width - 1, theirs.height - 1))).save(
            out / f"{name}-units.png")
        dialog.close()
        # the footbridge, dimensions, scale bar and the menu
        window.run_analysis()
        for _ in range(600):
            QApplication.processEvents()
            time.sleep(0.05)
            if window.session.study_results:
                break
        settle(80)
        window.view.choose(rules.DEFLECTED)
        window.view.set_dimensions(True)
        window.view.set_scale_bar(True)
        settle(80)
        window.units.clicked.emit()
        settle()
        mine = grab(window)
        menu = grab(window.units_menu)
        mine.paste(menu, (window.units_menu.mapTo(window, QPoint(0, 0)).x()
                          if False else window.units.mapTo(window, QPoint(-4, 0)).x(),
                          window.units.mapTo(window, QPoint(0, 0)).y() - 6 - menu.height))
        theirs = Image.open(Path(mock) / f"dimensions-{name}.png").convert("RGB")
        stack(mine, theirs).save(out / f"{name}-dimensions.png")
        window.units_menu.hide()
        # US units
        window.set_units("US · kip, ft")
        window.select(("member", 7))
        settle(80)
        window.view.choose(rules.STRESS)
        settle(80)
        stack(grab(window), grab(window.properties), vertical=False).save(
            out / f"{name}-us.png")
        window.session.load(window.session.project.__class__())  # leave nothing unsaved
        window.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
