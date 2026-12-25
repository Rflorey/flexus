"""Draw U11's pictures, in all four looks, with the window offscreen, each above its mockup as
Edge draws it: the command search open with "load" typed on the footbridge, the Animation button
(Results tab, a mode shape shown) with the Save animation dialog over the window, the dialog
alone, and the Members table's menu open on a selected row.

Usage: QT_QPA_PLATFORM=offscreen FLEXUS_VIEWPORT=image python u11_pictures.py OUTDIR MOCKDIR
(MOCKDIR holds <Screen>-<look>.png for Search, Animate, Animation and TableExport, drawn by
docs/design/tools/render_mockups.py, at 1x or 2x; never run by the tests; the pictures stay out
of git). Writes OUTDIR/<look>-search.png, -animate.png, -animation.png and -tableexport.png.
"""
# ruff: noqa: E402
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image
from PySide6.QtCore import QPoint
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from flexus.app import animation as motion
from flexus.app import views as rules
from flexus.gui.qt import boot
from flexus.gui.qt.animation import AnimationDialog, AnimationInfo
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.chrome import restyle_all
from flexus.gui.qt.look import Look, current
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


def settle(count=40):
    for _ in range(count):
        QApplication.processEvents()


def make(name):
    appearance = Appearance(None)
    appearance.choose(name)
    window = MainWindow(settings=boot.settings(), appearance=appearance)
    window.setMinimumSize(0, 0)
    window.resize(WIDTH, HEIGHT - round(Look(name).px("titleH")))
    window.show()
    settle()
    window.reset_layout()
    window.activateWindow()
    window.new_example("Footbridge 36 m")
    settle()
    next(t for t in window.command_bar.tabs if t.text() == "Results").click()
    settle()
    return window


def stack(mine, theirs):
    width = max(mine.width, theirs.width)
    out = Image.new("RGB", (width, mine.height + theirs.height + 12), (128, 128, 128))
    out.paste(mine, (0, 0))
    out.paste(theirs, (0, mine.height + 12))
    return out


def reference(mock, screen, name, width):
    picture = Image.open(Path(mock) / f"{screen}-{name}.png").convert("RGB")
    if picture.width != width:
        picture = picture.resize((width, round(picture.height * width / picture.width)),
                                 Image.LANCZOS)
    return picture


def main(out, mock):
    app = QApplication.instance() or QApplication([])  # noqa: F841 (kept alive)
    out.mkdir(parents=True, exist_ok=True)
    for name in LOOKS:
        window = make(name)
        # the search, with "load" typed
        window.search.activate()
        settle(5)
        QTest.keyClicks(window.search.edit, "load")
        settle()
        stack(grab(window), reference(mock, "Search", name, WIDTH)).save(out / f"{name}-search.png")
        window.search.close_search()
        settle()
        # the Animation button, and the dialog over the window
        modal = next(sid for sid, s in window.session.project.studies.items()
                     if s.kind == "modal")
        window.choose_study(modal)
        window.run_analysis()
        while window.jobs.running:
            settle(5)
        window.view.choose(rules.MODES, 0)
        settle()
        info = AnimationInfo(window.view.animation_shape(), window.view.viewport.pixel_size(),
                             window.view.frames())
        dialog = AnimationDialog(motion.Options(), info, window)
        restyle_all(dialog, current())
        dialog.show()
        settle()
        card = window.viewport_card
        middle = card.mapToGlobal(card.rect().center())
        top = middle.y() - (dialog.height() + 41) // 2
        left = window.mapToGlobal(window.rect().center()).x() - dialog.width() // 2
        dialog.move(left, top + 41)
        settle()
        picture = grab(window)
        at = window.mapFromGlobal(dialog.mapToGlobal(QPoint(0, 0)))
        picture.paste(grab(dialog), (at.x(), at.y()))
        stack(picture, reference(mock, "Animate", name, WIDTH)).save(out / f"{name}-animate.png")
        stack(grab(dialog), reference(mock, "Animation", name, dialog.width() + 2)).save(
            out / f"{name}-animation.png")
        dialog.close()
        # the Members table's menu on a selected row
        page = window.open_table("members")
        settle()
        page.select_keys([7])
        settle()
        view = page.view
        index = view.model().index(page.model.row_of(7), 1)
        spot = view.visualRect(index).center()
        QApplication.sendEvent(view.viewport(), QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, spot, view.viewport().mapToGlobal(spot)))
        settle()
        menu = view.menu
        menu.row = 2
        menu.update()
        settle()
        picture = grab(window)
        at = window.mapFromGlobal(menu.mapToGlobal(QPoint(0, 0)))
        picture.paste(grab(menu), (at.x(), at.y()))
        stack(picture, reference(mock, "TableExport", name, WIDTH)).save(
            out / f"{name}-tableexport.png")
        menu.hide()
        print(name, "done", flush=True)
        window.session.load(window.session.project.__class__())  # leave nothing unsaved
        window.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
