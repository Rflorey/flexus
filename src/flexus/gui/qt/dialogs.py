"""Every message box and file dialog that the new desktop app's window opens.

The window never opens a modal box itself: it asks its Dialogs, and acts on the answer. So
its tests give it a stand-in that records each question and answers from a script
(FakeDialogs, in tests/gui_qt/conftest.py), and none waits on a box that nobody can click.
"""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox

#: The files the project dialogs offer, as the Tk window's do.
PROJECT_FILES = "Flexus project (*.json);;All files (*)"
#: The files the dialog for exporting results offers, as the Tk window's does.
CSV_FILES = "CSV for Excel (*.csv)"
#: The files the dialog for exporting a plot offers: a picture, or its numbers.
PLOT_FILES = "PNG picture (*.png);;SVG picture (*.svg);;CSV for Excel (*.csv)"
#: The files the dialog for saving a picture of the 3D view offers.
PNG_FILES = "PNG picture (*.png)"
#: The files the dialog for saving an animation of the 3D view offers.
GIF_FILES = "GIF animation (*.gif)"


class Dialogs:
    """The boxes and file dialogs of the window ``parent``, which they open over. Those made
    here are deleted once answered: as the window's children, they would otherwise stay with
    it, hidden, for as long as it is open."""

    def __init__(self, parent):
        self.parent = parent

    def _over(self):
        """What a box asked for from Settings opens over: that dialog, else the window."""
        return QApplication.activeModalWidget() or self.parent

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

    def confirm(self, title, text):
        """Ask ``text``, a question to answer Yes or No, and return whether the answer is
        Yes."""
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(self.parent, title, text, buttons.Yes | buttons.No,
                                      buttons.Yes)
        return answer == buttons.Yes  # Escape, or closing the box, gives No

    def info(self, title, text):
        """Tell the person something they need to know, such as what to do first."""
        QMessageBox.information(self.parent, title, text)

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

    def scale(self, current):
        """Ask how many times larger than they are a shape's movements are drawn: a number,
        or Auto. ``current`` is what it says now. Returns what the person typed, or None
        if they cancel."""
        text, accepted = QInputDialog.getText(
            self.parent, "Deformation scale",
            "Times the real size, or Auto, which draws the largest movement at 12% of the "
            "model's size:", text=current)
        return text if accepted else None

    def study_settings(self, values, kind="static"):
        """Ask for a study's settings, showing ``values``, a dict by flexus.gui.qt.study's
        NAMES, of a study of ``kind``. Returns those the person chose with OK, or None if
        they cancel."""
        from . import study

        return study.edit(values, kind, self.parent)

    def generate(self, project):
        """Ask which of the combinations that a design code makes of the load cases of
        ``project`` to add (flexus.gui.qt.generate). Returns the generating.Answer, or None if
        the person cancels."""
        from . import generate

        return generate.edit(project, self.parent)

    def ask_agent(self, client, project):
        """Ask whether the agent ``client`` may work on ``project``, in a box that leaves the
        window usable. Returns (allow, always), ``always`` for never asking about it
        again."""
        from . import agentask

        return agentask.ask(self.parent, client, project)

    def api_key(self, control):
        """Ask for an API key, which ``control`` (an AssistantControl) checks and keeps.
        Returns whether it was saved."""
        from .assistantask import KeyDialog

        dialog = KeyDialog(control, self._over())
        saved = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        return saved

    def no_ant(self, why, size=None):
        """Say ``why`` there is no ant to run, and offer to install it, a download of ``size``
        bytes, None where Flexus can't: "install", "key" if the person would rather use an
        API key, or None."""
        from .assistantask import missing_ant

        return missing_ant(self._over(), why, size)

    def attach_files(self):
        """Ask for files to attach to a message. Returns their paths, none if cancelled."""
        paths, _ = QFileDialog.getOpenFileNames(self.parent, "Attach files")
        return list(paths)

    def attach_folder(self):
        """Ask for a folder to attach to a message. Returns its path, or None."""
        return QFileDialog.getExistingDirectory(self.parent, "Attach a folder") or None

    def settings(self, appearance, units=None, section=None, agents=None, assistant=None):
        """Open Settings, showing ``appearance`` (an Appearance) and changing it as the person
        does, ``units`` (a UnitsChoice), ``agents`` (an AgentLink) and ``assistant`` (an
        AssistantControl), if given, at the section named ``section``.
        Returns whether they kept the changes with OK."""
        from . import settings

        return settings.edit(appearance, self.parent, units, section, agents, assistant)

    def section(self, old=None, definition=None, commit=None):
        """Open the Section dialog, to add a section, or to update the one named ``old``,
        whose SectionDef is ``definition``. ``commit(name, definition)`` makes the edit and
        returns why it was refused, or None. Returns whether it was made."""
        from . import sectiondialog

        return sectiondialog.edit(self.parent, old, definition, commit)

    def animation(self, options, info):
        """Ask how to save an animation of the view that ``info`` (an AnimationInfo) tells
        of, starting from ``options`` (flexus.app.animation.Options). Returns the options the
        person chose with Save…, or None if they cancel."""
        from . import animation

        return animation.edit(options, info, self.parent)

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
