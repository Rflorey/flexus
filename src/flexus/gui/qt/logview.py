"""The bottom panel's Log tab: what happened to the project and its analyses, a line each with
the time, newest at the foot, as plain text that can be selected and copied. An entry that has
more to say, as a finished analysis has its summary, sets it out under its first line, its
headings in bold, as the Tk window's Results tab does."""

from __future__ import annotations

from PySide6.QtGui import QTextBlockFormat, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QTextBrowser

from ...app.eventlog import clock_text
from .chrome import Themed

#: What the log says before anything has happened.
EMPTY = "Nothing has happened yet."
#: How far in, in px, the lines under an entry's first stand: under its words, not its time.
INDENT = 68


class LogView(Themed, QTextBrowser):
    """The log of flexus.app.eventlog's EventLog, shown. ``show_entries`` shows all of them;
    ``append`` adds one at the foot, scrolling to it if the log was already at its foot."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setOpenLinks(False)
        self.setAccessibleName("Log")
        self.setFrameShape(QTextBrowser.Shape.NoFrame)
        self.entries = []

    def show_entries(self, entries):
        self.entries = list(entries)
        self._render()

    def append(self, entry):
        bar = self.verticalScrollBar()
        at_foot = bar.value() >= bar.maximum() - 2
        self.entries.append(entry)
        if len(self.entries) == 1:
            self._render()
        else:
            self._write(QTextCursor(self.document()), entry, first=False)
        if at_foot:
            bar.setValue(bar.maximum())

    def restyle(self):
        self.document().setDocumentMargin(8)
        self._render()

    def _formats(self):
        look = self.look
        body, stamp, bold, muted = (QTextCharFormat() for _ in range(4))
        body.setFont(look.font("fs", 400))
        body.setForeground(look.color("text"))
        stamp.setFont(look.font("fsSm", 400, "mono"))
        stamp.setForeground(look.color("muted"))
        bold.setFont(look.font("fs", 600))
        bold.setForeground(look.color("text"))
        muted.setFont(look.font("fs", 400))
        muted.setForeground(look.color("muted"))
        return body, stamp, bold, muted

    def _write(self, cursor, entry, first):
        body, stamp, bold, _ = self._formats()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        spacing = QTextBlockFormat()
        spacing.setBottomMargin(2)
        spacing.setLeftMargin(0)
        if first:
            cursor.setBlockFormat(spacing)
        else:
            cursor.insertBlock(spacing)
        head, *rest = entry.text.splitlines() or [""]
        cursor.insertText(clock_text(entry.when), stamp)
        cursor.insertText("   ", body)
        cursor.insertText(head, body)
        for line in rest:
            under = QTextBlockFormat()
            under.setLeftMargin(INDENT)
            under.setBottomMargin(0)
            stands_out = line.isupper()
            under.setTopMargin(6 if stands_out else 0)
            cursor.insertBlock(under)
            cursor.insertText(line, bold if stands_out else body)

    def _render(self):
        self.clear()
        cursor = QTextCursor(self.document())
        if not self.entries:
            _, _, _, muted = self._formats()
            cursor.insertText(EMPTY, muted)
            return
        for i, entry in enumerate(self.entries):
            self._write(cursor, entry, first=i == 0)
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def plain(self):
        """The log as text, as the person would copy it."""
        return self.toPlainText()


