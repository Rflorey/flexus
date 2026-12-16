"""Every message box and file dialog that the new desktop app's window opens.

The window never opens a modal box itself: it asks its Dialogs, and acts on the answer. So
its tests give it a stand-in that records each question and answers from a script
(FakeDialogs, in tests/gui_qt/conftest.py), and none waits on a box that nobody can click.
"""

from __future__ import annotations

from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

#: The files the project dialogs offer, as the Tk window's do.
PROJECT_FILES = "Flexus project (*.json);;All files (*)"


class Dialogs:
    """The boxes and file dialogs of the window ``parent``, which they open over. Those made
    here are deleted once answered: as the window's children, they would otherwise stay with
    it, hidden, for as long as it is open."""

    def __init__(self, parent):
        self.parent = parent

    def ask_save(self):
        """Ask whether to save the project's unsaved changes before they are lost: "save",
        "discard", or "cancel" to go back to the project as it is."""
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(self.parent, "Unsaved changes",
                                      "Save the changes to this project first?",
                                      buttons.Save | buttons.Discard | buttons.Cancel,
                                      buttons.Save)
        # Escape, or closing the box, gives Cancel.
        return {buttons.Save: "save", buttons.Discard: "discard"}.get(answer, "cancel")

    def error(self, title, text, details=""):
        """Say that something went wrong, with ``details``, such as a traceback, under Show
        Details."""
        box = QMessageBox(QMessageBox.Icon.Critical, title, text, QMessageBox.StandardButton.Ok,
                          self.parent)
        if details:
            box.setDetailedText(details)
        box.exec()
        box.deleteLater()

    def about(self, title, text):
        """The About box, with the app's icon."""
        QMessageBox.about(self.parent, title, text)

    def open_path(self, title, folder=""):
        """Ask for a project file to open, starting in ``folder``. Returns its path, or None
        if the person cancels."""
        path, _ = QFileDialog.getOpenFileName(self.parent, title, folder, PROJECT_FILES)
        return path or None

    def save_path(self, title, suggested, files=PROJECT_FILES, suffix="json"):
        """Ask where to save, suggesting the file ``suggested``. Returns the path chosen,
        ending in ``suffix`` if the person typed a name with none, as Tk's dialogs make it;
        or None if they cancel."""
        dialog = QFileDialog(self.parent, title, str(suggested), files)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix(suffix)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        path = dialog.selectedFiles()[0] if accepted else None
        dialog.deleteLater()
        return path
