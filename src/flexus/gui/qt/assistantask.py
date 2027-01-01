"""The Assistant's dialogs: "Use an API key", as the AssistantStart mockup draws it under
Windows' own title bar, and the box that offers to install Anthropic's ant program.

The key is typed masked, after "sk-ant-", checked and kept by the control in a thread of its
own, and dropped from the box once saved or cancelled. It is never logged or shown.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QMargins, QRectF, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPalette
from PySide6.QtWidgets import QDialog, QLineEdit, QMessageBox
from shiboken6 import isValid

from ...app.assistant.ownant import RELEASES
from .assistanttext import paint, plain, wrap
from .chrome import DialogButton, DialogFooter, KeyboardUse, Themed, restyle_all
from .look import current, fill_background, paint_bordered
from .studycard import advance, draw_text

__all__ = ["KeyDialog", "missing_ant"]

TITLE = "Use an API key"
PASTE = "Paste a key from the Claude Console, under API keys."
KEPT = ("Flexus keeps it in Windows Credential Manager. It never goes into your project, "
        "settings or logs.")
PREFIX = "sk-ant-"
SAVE, CANCEL, CHECKING = "Save key", "Cancel", "Checking the key…"
#: What the box about ant goes on with: what Flexus can do, or else the person.
INSTALL = ("Flexus can install Anthropic's ant for you. It downloads {:.0f} MB from their page on "
           "GitHub, checks that the file is the one they published, and keeps it in Flexus's own "
           "folder. Then your browser opens for you to sign in.")
GET_IT = "Get it from github.com/anthropics/anthropic-cli/releases, or use an API key."
#: The dialog's width (the mockup's 440 less its border), its body's padding, and the gap
#: between the body's parts.
WIDTH, SIDE, PAD, GAP = 438, 24, 20, 14
#: Where Midnight's glows are laid out, from the client area's top.
HEADER = 40


class KeyDialog(Themed, QDialog):
    """Asks for an API key over ``parent``, and has ``control`` check and keep it. Accepted
    once it is saved."""

    def __init__(self, control, parent=None):
        super().__init__(parent)
        self.control = control
        self.parts = {}
        self.note, self.task = "", None
        self._closed = False  # a check that ends after this is nobody's
        self.setWindowTitle(TITLE)
        self.setObjectName("apikey")
        self.setWindowFlag(Qt.WindowType.MSWindowsFixedSizeDialogHint)
        self.setAccessibleDescription(f"{PASTE} {KEPT}")
        self.keyboard = KeyboardUse(self)
        self.field = QLineEdit(self)
        self.field.setEchoMode(QLineEdit.EchoMode.Password)
        self.field.setFrame(False)
        self.field.setStyleSheet("QLineEdit { background: transparent; border: none; "
                                 "padding: 0; min-height: 0; }")
        self.field.setAccessibleName("API key, after sk-ant-")
        self.footer = DialogFooter(self)
        self.save_button = self.footer.add_right(DialogButton(SAVE, "primary"))
        self.cancel_button = self.footer.add_right(DialogButton(CANCEL, "secondary"))
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(lambda _checked=False: self.save())
        self.cancel_button.clicked.connect(self.reject)
        self.field.textChanged.connect(self._typed)
        self.setTabOrder(self.field, self.save_button)
        self.setTabOrder(self.save_button, self.cancel_button)
        restyle_all(self, current())
        self._typed("")

    def _typed(self, text):
        # A whole key pasted: its start stands before the box already.
        if text.strip().startswith(PREFIX):
            self.field.setText(text.strip()[len(PREFIX):])
            return
        self.save_button.setEnabled(bool(text.strip()) and self.task is None)

    def save(self):
        rest = self.field.text().strip()
        if not rest or self.task is not None:
            return
        self.note = CHECKING
        self.task = self.control.save_key(PREFIX + rest, self._saved)
        self.save_button.setEnabled(False)
        self.field.setEnabled(False)
        self.restyle()

    def _saved(self, error):
        # The answer may come once the dialog is closed, or even deleted.
        if not isValid(self) or self._closed:
            return
        self.task = None
        if error is None:
            self.accept()
            return
        self.note = str(error)
        self.field.setEnabled(True)
        self.field.setFocus()
        self.save_button.setEnabled(bool(self.field.text().strip()))
        self.restyle()

    def done(self, result):
        self._closed = True
        if self.task is not None:
            self.task.cancel()
            self.task = None
        self.field.clear()
        super().done(result)

    def restyle(self):
        if not hasattr(self, "footer"):
            return
        look = self.look
        width = WIDTH - 2 * SIDE
        ctrl = look.px("ctrlH")
        paste = wrap(look, plain(PASTE), width)
        kept = wrap(look, plain(KEPT), width, "fsSm")
        note = wrap(look, plain(self.note), width, "fsSm") if self.note else []
        y = PAD
        parts = {"paste": (paste, y)}
        y += 18 * len(paste) + GAP
        parts["field"] = QRectF(SIDE, y, width, ctrl)
        y += ctrl + GAP
        parts["kept"] = (kept, y)
        y += 16 * len(kept)
        if note:
            y += 8
            parts["note"] = (note, y)
            y += 16 * len(note)
        y += PAD
        parts["footer"] = y
        self.parts = parts
        height = math.ceil(y + DialogFooter.HEIGHT)
        self.setFixedSize(WIDTH, height)
        font = look.font("fs", 400, "mono")
        self.field.setFont(font)
        pal = self.field.palette()
        pal.setColor(QPalette.ColorRole.Text, look.color("text"))
        self.field.setPalette(pal)
        box = parts["field"]
        left = box.left() + 11 + advance(look, PREFIX, look.px("fs"), 400, "mono")
        self.field.setGeometry(round(left), round(box.top() + 1), round(box.right() - 11 - left),
                               round(box.height() - 2))
        self.footer.setGeometry(0, height - DialogFooter.HEIGHT, WIDTH, DialogFooter.HEIGHT)
        self.update()

    def place_over(self, window):
        """Stand in the middle of ``window`` across, and of its 3D view down."""
        handle = self.windowHandle()
        frame = handle.frameMargins() if handle is not None else QMargins()
        across = window.mapToGlobal(window.rect().center()).x()
        view = getattr(window, "viewport_card", window)
        down = view.mapToGlobal(view.rect().center()).y()
        self.move(across - (self.width() + frame.left() + frame.right()) // 2,
                  down - (self.height() + frame.top() + frame.bottom()) // 2)

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        if self.parent() is not None:
            self.place_over(self.parent())
        self.keyboard.start()
        self.field.setFocus(Qt.FocusReason.OtherFocusReason)

    def paintEvent(self, _event):  # noqa: N802
        if not self.parts:
            return
        look, parts = self.look, self.parts
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        client = QRectF(self.rect())
        fill_background(painter, client, look.background("dlgBg"),
                        client.adjusted(0, -HEADER, 0, 0))

        def lines(key, high, size, color):
            if key not in parts:
                return
            found, top = parts[key]
            for number, runs in enumerate(found):
                paint(painter, look, runs, SIDE,
                      look.baseline(top + number * high, high, size), size, color=color)

        lines("paste", 18, "fs", "text")
        lines("kept", 16, "fsSm", "muted")
        lines("note", 16, "fsSm", "muted" if self.note == CHECKING else "warning")
        box = parts["field"]
        paint_bordered(painter, box, look.px("rBtn"), look.color("field"), look.color(
            "accent" if self.field.hasFocus() else "border"))
        size = look.px("fs")
        line = look.line("fs")
        base = look.baseline(box.top() + (box.height() - line) / 2, line, "fs", "mono")
        draw_text(painter, look, PREFIX, box.left() + 11, base, size, 400, "mono", "muted")


def missing_ant(parent, why, size=None):
    """Say ``why`` there is no ant to run, and offer to install Anthropic's, a download of
    ``size`` bytes. Without one, where Flexus can't, Get ant opens its releases page. Returns
    "install", "key" for Use an API key, or None."""
    box = QMessageBox(QMessageBox.Icon.Information, "Sign in with Claude Console",
                      f"{why}\n\n{INSTALL.format(size / 1e6) if size else GET_IT}",
                      QMessageBox.StandardButton.NoButton, parent)
    get = box.addButton("Install and sign in" if size else "Get ant",
                        QMessageBox.ButtonRole.ActionRole)
    key = box.addButton("Use an API key…", QMessageBox.ButtonRole.ActionRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(get)
    box.exec()
    chosen = box.clickedButton()
    box.deleteLater()
    if chosen is get:
        if size:
            return "install"
        QDesktopServices.openUrl(QUrl(RELEASES))
    return "key" if chosen is key else None
