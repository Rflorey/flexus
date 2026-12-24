"""The help windows: Help ▸ Quick start, and Units and axes, with the texts of
flexus.app.help. write() sets such a text out with its headings in bold, as the Results
tab's summary is too."""

from __future__ import annotations

from PySide6.QtGui import QFont, QTextBlockFormat, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout

from ...app.help import QT_CONVENTIONS, QT_QUICK_START, is_heading

#: The help, by the title of its window and of its item in the Help menu.
TOPICS = {"Quick start": QT_QUICK_START, "Units and axes": QT_CONVENTIONS}


class HelpWindow(QDialog):
    """A help text in a window of its own, beside the main one, as the Tk window shows it:
    680 by 520, its headings in bold, with Close, and Escape to close. It doesn't hold up
    the main window, so the text can be read while working."""

    def __init__(self, title, text, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.text = QTextBrowser()  # read-only; its text can be selected and copied
        write(self.text, text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)  # as Escape does: it hides the window
        layout = QVBoxLayout(self)
        layout.addWidget(self.text)
        layout.addWidget(buttons)
        self.resize(680, 520)


def write(browser, text, heading=is_heading):
    """Put ``text`` in ``browser`` a line to a paragraph, the lines that ``heading(line)``
    picks out in bold, with space above them: by default, help.is_heading."""
    browser.clear()
    cursor = QTextCursor(browser.document())
    body, bold = QTextCharFormat(), QTextCharFormat()
    bold.setFontWeight(QFont.Weight.Bold)
    for i, line in enumerate(text.splitlines()):
        stands_out = heading(line)
        spacing = QTextBlockFormat()
        spacing.setTopMargin(8 if stands_out else 0)
        spacing.setBottomMargin(3)
        if i:
            cursor.insertBlock(spacing)
        else:
            cursor.setBlockFormat(spacing)
        cursor.insertText(line, bold if stands_out else body)
    # The text went in at the browser's own cursor, which it carried to the end, where the
    # browser would scroll to show it.
    browser.moveCursor(QTextCursor.MoveOperation.Start)
