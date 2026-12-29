"""Draw U10's pictures, in all four looks, with the window offscreen: the footbridge's studies
solved on the Results tab, then member 7's section changed to a new CHS 193.7x10, so the results
are out of date and drawn greyed, with the Undo tip shown, above the Undo mockup as Edge draws it.

Usage: QT_QPA_PLATFORM=offscreen FLEXUS_VIEWPORT=image python u10_pictures.py OUTDIR MOCKDIR
(MOCKDIR holds Undo-<look>.png, the mockup drawn by docs/design/tools/render_mockups.py or
undo_measure.py's screenshots, at 1x or 2x; never run by the tests; the pictures stay out of
git).
"""
# ruff: noqa: E402
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QToolTip

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from flexus.app import views as rules
from flexus.app.templates import CHS_168, footbridge
from flexus.core.model.project import SectionDef
from flexus.gui.qt import boot
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.look import Look
from flexus.gui.qt.window import MainWindow

LOOKS = ("daylight", "drafting", "graphite", "midnight")
WIDTH, HEIGHT = 1440, 900
SECTION = "CHS 193.7x10"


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
    window.session.load(footbridge())
    settle()
    return window


def arrange(window):
    """The mockup's state: the Results tab with every study solved, the bending moment
    diagram shown, member 7 selected, then member 7's section changed to a new CHS 193.7x10
    (one edit, which makes every study's results out of date), the Undo tip shown."""
    next(t for t in window.command_bar.tabs if t.text() == "Results").click()
    window.run_all()  # every study, so the others show their loop marks as the mockup's do
    while window.jobs.running:  # the analyses run in the background
        settle(5)
    settle()
    window.select(("member", 7))
    moment = next(view for view in rules.FORCES if view.endswith("My"))
    window.view.choose(moment)
    settle()

    def change(project):
        project.add_section(SECTION, SectionDef(CHS_168.shape, {"d": 0.1937, "t": 0.010}))
        project.members[7].section = SECTION

    window.bridge.edit("Change member 7", change, "Updated member 7.")
    settle()
    button = window.command_bar.undo_button
    QToolTip.showText(button.mapToGlobal(QPoint(10, button.height() + 2)), button.toolTip(),
                      button)
    settle()
    for tip in QApplication.topLevelWidgets():  # the offscreen screen pushes the tip aside:
        if tip.metaObject().className() == "QTipLabel" and tip.isVisible():  # put it under
            at = button.mapToGlobal(QPoint(0, button.height() + 2))  # the button, inside the
            right = window.mapToGlobal(QPoint(window.width() - 4, 0)).x()  # window, as a
            tip.move(min(at.x(), right - tip.width()), at.y())  # screen would
    settle()


def with_tip(window, picture):
    """``picture`` of the window with the tool tip on it, which is a window of its own and so
    isn't in the window's own picture."""
    for tip in QApplication.topLevelWidgets():
        if tip.metaObject().className() == "QTipLabel" and tip.isVisible():
            at = window.mapFromGlobal(tip.pos())
            picture.paste(grab(tip), (at.x(), at.y()))
    return picture


def stack(mine, theirs):
    width = max(mine.width, theirs.width)
    out = Image.new("RGB", (width, mine.height + theirs.height + 12), (128, 128, 128))
    out.paste(mine, (0, 0))
    out.paste(theirs, (0, mine.height + 12))
    return out


def reference(mock, name):
    picture = Image.open(Path(mock) / f"Undo-{name}.png").convert("RGB")
    if picture.width != WIDTH:
        picture = picture.resize((WIDTH, round(picture.height * WIDTH / picture.width)),
                                 Image.LANCZOS)
    return picture


def main(out, mock):
    app = QApplication.instance() or QApplication([])  # noqa: F841 (kept alive)
    out.mkdir(parents=True, exist_ok=True)
    for name in LOOKS:
        window = make(name)
        arrange(window)
        mine = with_tip(window, grab(window))
        stack(mine, reference(mock, name)).save(out / f"{name}-undo.png")
        print(name, "done", flush=True)
        QToolTip.hideText()
        window.session.load(window.session.project.__class__())  # leave nothing unsaved
        window.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
