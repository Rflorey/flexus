"""Draw U9's pictures, in all four looks, with the window offscreen: the footbridge on the Model
tab with the Members table open, member 7 selected and member 12's End refused as "99", the
Nodes table open beside it, above the Tables mockup as Edge draws it.

Usage: QT_QPA_PLATFORM=offscreen FLEXUS_VIEWPORT=image python u9_pictures.py OUTDIR MOCKDIR
(MOCKDIR holds Tables-<look>.png, the mockup drawn by docs/design/tools/render_mockups.py or
tables_measure.py's screenshots, at 1x or 2x; never run by the tests; the pictures stay out of
git).
"""
# ruff: noqa: E402
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from flexus.gui.qt import boot
from flexus.gui.qt.appearance import Appearance
from flexus.gui.qt.look import Look
from flexus.gui.qt.window import MainWindow

LOOKS = ("daylight", "drafting", "graphite", "midnight")
WIDTH, HEIGHT = 1440, 900
#: The mockup shows the table scrolled to its member 5, with member 7 selected and member 12's
#: End typed as 99.
FIRST, SELECTED, EDITED = 5, 7, 12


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
    return window


def arrange(window):
    """The mockup's state: the Model tab, Members and Nodes open with Members shown, member 7
    selected, the table scrolled to member 5, and member 12's End typed as 99 and refused."""
    next(t for t in window.command_bar.tabs if t.text() == "Model").click()
    # Geometry open, as the mockup's Browser has it, its Members row the table's source.
    tree = window.browser_panel.tree
    tree.expand(window.browser_panel.model.index_of(("part", "Geometry")))
    window.open_table("nodes")
    page = window.open_table("members")
    settle()
    window.select(("member", SELECTED))
    window.browser_panel.show_table_source("members")
    settle()
    bar = page.view.verticalScrollBar()
    bar.setValue((FIRST - 1) * round(window.look.px("tbRowH")))
    settle()
    model = page.model
    index = model.index(model.row_of(EDITED), next(
        i for i, c in enumerate(page.spec.columns) if c.key == "end"))
    page.view.selectionModel().setCurrentIndex(
        index, page.view.selectionModel().SelectionFlag.NoUpdate)
    page.view.edit(index)  # (a click would select member 12)
    settle()
    box = page.view.delegate.editor
    box.line.selectAll()
    QTest.keyClicks(box.line, "99")
    QTest.keyClick(box.line, Qt.Key.Key_Return)
    settle()
    return page


def stack(mine, theirs):
    width = max(mine.width, theirs.width)
    out = Image.new("RGB", (width, mine.height + theirs.height + 12), (128, 128, 128))
    out.paste(mine, (0, 0))
    out.paste(theirs, (0, mine.height + 12))
    return out


def reference(mock, name):
    picture = Image.open(Path(mock) / f"Tables-{name}.png").convert("RGB")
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
        mine = grab(window)
        stack(mine, reference(mock, name)).save(out / f"{name}-tables.png")
        print(name, "done", flush=True)
        window.session.load(window.session.project.__class__())  # leave nothing unsaved
        window.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
