"""The new desktop app's main window.

So far it starts, opens and saves projects (File ▸ New, New from example, Open, Save and
Save as), and shows the help (Help ▸ Quick start, Units and axes, and About). As in the Tk
window, New, New from example, Open and closing the window ask first about changes that
aren't saved. The Model panel and the 3D view, Results and Member diagrams tabs hold their
places until they are built. The status bar has messages on the left, and the units and axes
on the right, as in the Tk window.

The window shows a ProjectSession, and its title and Model panel follow the session's
events, through a SessionBridge. It asks its questions through a Dialogs, and keeps its
size, place and layout, and the folder last used, in the QSettings it is given. The tests
give it stand-ins for both.
"""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QByteArray, QRect, QSize, QStandardPaths, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QDockWidget, QFormLayout, QLabel, QMainWindow, QTabWidget, QWidget

from ... import __version__
from ...app import templates
from ...app.help import about_text
from ...app.session import ProjectSession
from ...core.model.project import ProjectError
from .. import palette
from .bridge import SessionBridge
from .dialogs import Dialogs
from .texts import TOPICS, HelpWindow

#: What the right end of the status bar always says, as in the Tk window.
UNITS = "m · kN · kN·m · MPa   |   Z is up"
#: What the status bar says at the start, after New and after an example. The Tk window's
#: words, but for the Nodes tab and Run analysis, which the new app doesn't have yet.
START = "Open a project, or a ready-made model from File ▸ New from example."
NEW = "New project."
EXAMPLE = "Loaded the “{}” example."
#: The tabs that hold the places of what is still to come, and what each says until then.
PLACEHOLDERS = (("3D view", "The model, drawn in 3D, comes here in a later version."),
                ("Results", "The results of an analysis come here in a later version."),
                ("Member diagrams", "The forces along each member come here in a later "
                                    "version."))
#: What the Model panel counts until it has the tables: the Tk window's tab for each part
#: of the project, and the Project's dict of them.
PARTS = (("Nodes", "nodes"), ("Members", "members"), ("Sections", "sections"),
         ("Materials", "materials"), ("Supports", "supports"), ("Point loads", "node_loads"),
         ("Member loads", "member_loads"))
#: The version of the panels' layout that the window keeps. A layout kept by a window
#: whose panels differ is dropped rather than restored: raise this when they change.
LAYOUT = 1


def file_stem(title):
    """The name to suggest for the file of a project called ``title``, as the Tk window
    does: the characters a file name can't have on Windows replaced by "-", or "frame"
    if that leaves nothing."""
    return re.sub(r'[\\/:*?"<>|]+', "-", title).strip() or "frame"


def tk_geometry(screen):
    """The Tk window's sizes on a screen whose room for windows is ``screen``, a QRect, as
    (least, first): the least size the window may take, 980 by 620, or 90 % by 85 % of a
    smaller screen; and the QRect it first opens in, 92 % by 88 % of the screen, at most 1560
    by 980, centred, a third of the way down. Qt's sizes are already scaled for the screen's
    DPI."""
    width, height = screen.width(), screen.height()
    least = QSize(min(980, int(0.9 * width)), min(620, int(0.85 * height)))
    w, h = min(int(0.92 * width), 1560), min(int(0.88 * height), 980)
    first = QRect(screen.x() + max(0, (width - w) // 2), screen.y() + max(0, (height - h) // 3),
                  w, h)
    return least, first


class ModelPanel(QWidget):
    """What the project holds, part by part, until the Model panel has tables to edit it."""

    def __init__(self):
        super().__init__()
        layout = QFormLayout(self)
        self.counts = {}
        for title, name in PARTS:
            self.counts[name] = QLabel()
            layout.addRow(title, self.counts[name])
        hint = QLabel("The tables to edit them come in a later version.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {palette.HINT}")
        layout.addRow(hint)

    def show_project(self, project):
        for name, label in self.counts.items():
            label.setText(str(len(getattr(project, name))))


class MainWindow(QMainWindow):
    """The main window, showing ``session``, a new project's by default. It asks its
    questions through ``dialogs``, Dialogs(self) by default. ``settings``, a QSettings,
    keeps the window's size, place and layout, and the folder last used, for the next
    start; with None, nothing is kept."""

    def __init__(self, session=None, dialogs=None, settings=None):
        super().__init__()
        self.session = ProjectSession(templates.blank()) if session is None else session
        self.dialogs = Dialogs(self) if dialogs is None else dialogs
        self.settings = settings
        self.help_windows = {}  # by title, each made when first asked for
        self._build_body()
        self._build_menus()
        self._build_status_bar()
        self.bridge = SessionBridge(self.session, self)
        self.bridge.loaded.connect(self._show_project)
        self.bridge.edited.connect(self._show_project)
        self.bridge.saved.connect(self._update_title)  # save_as renames the project
        self._show_project()
        self._restore_layout()
        self.status(START)

    def _build_body(self):
        self.tabs = QTabWidget()
        for title, text in PLACEHOLDERS:
            label = QLabel(text)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            label.setStyleSheet(f"color: {palette.HINT}")
            self.tabs.addTab(label, title)
        self.setCentralWidget(self.tabs)
        self.model_panel = ModelPanel()
        self.model_dock = QDockWidget("Model", self)
        self.model_dock.setObjectName("model")  # how saveState and restoreState know it
        self.model_dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                                        | Qt.DockWidgetArea.RightDockWidgetArea)
        self.model_dock.setWidget(self.model_panel)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.model_dock)

    def _build_menus(self):
        keys = QKeySequence.StandardKey  # on Windows and Linux, the Tk window's keys
        file = self.menuBar().addMenu("&File")
        self.new_action = self._action(file, "&New", self.new, keys.New)
        self.examples = file.addMenu("New from &example")
        for name in templates.EXAMPLES:
            self.examples.addAction(name).triggered.connect(
                lambda _checked=False, name=name: self.new_example(name))
        self.open_action = self._action(file, "&Open…", self.open, keys.Open)
        file.addSeparator()
        self.save_action = self._action(file, "&Save", self.save, keys.Save)
        self.save_as_action = self._action(file, "Save &as…", self.save_as, keys.SaveAs)
        file.addSeparator()
        # What it exports is the results of an analysis, which the window can't run yet.
        self.export_action = self._action(file, "Export &results to CSV…")
        self.export_action.setEnabled(False)
        file.addSeparator()
        self.exit_action = self._action(file, "E&xit", self.close, keys.Quit)  # none on Windows
        view = self.menuBar().addMenu("&View")
        panel = self.model_dock.toggleViewAction()  # shows or hides the panel, ticked if shown
        panel.setText("&Model")  # the panel's title, which the dock gave it, but with a key
        view.addAction(panel)
        view.addSeparator()
        self.reset_layout_action = self._action(view, "&Reset layout", self.reset_layout)
        info = self.menuBar().addMenu("&Help")
        self.quick_start_action = self._action(info, "&Quick start",
                                               lambda: self.show_help("Quick start"),
                                               keys.HelpContents)
        self.units_and_axes_action = self._action(info, "&Units and axes",
                                                  lambda: self.show_help("Units and axes"))
        info.addSeparator()
        self.about_action = self._action(info, "&About Flexus", self.show_about)

    def _action(self, menu, text, slot=None, keys=None):
        """Add an item to ``menu`` that runs ``slot()``, with ``keys``, a standard key, as
        its shortcut."""
        action = menu.addAction(text)
        if keys is not None:
            action.setShortcuts(keys)
        if slot is not None:
            # Not connected to slot itself: triggered passes "checked", which open would
            # take for the path of the file to open.
            action.triggered.connect(lambda _checked=False: slot())
        return action

    def _build_status_bar(self):
        # Labels, not showMessage: Qt replaces a status bar message with the status tip of
        # any menu item the pointer crosses, so "Saved …" would vanish.
        self.message = QLabel()
        self.units = QLabel(UNITS)
        for label in (self.message, self.units):
            label.setStyleSheet(f"color: {palette.HINT}")
        self.statusBar().addWidget(self.message, 1)
        self.statusBar().addPermanentWidget(self.units)

    def status(self, text):
        """Show ``text`` on the left of the status bar, until the next message."""
        self.message.setText(text)

    def _show_project(self, _event=None):
        self.model_panel.show_project(self.session.project)
        self._update_title()

    def _update_title(self):
        """The file's name, or a new project's title, and "*" while there are unsaved
        changes, as Qt marks them where "[*]" is."""
        path = self.session.path
        name = path.name if path else self.session.project.title
        # Qt shows "[*][*]" as "[*]", so a name with "[*]" in it isn't taken for the mark.
        self.setWindowTitle(f"{name.replace('[*]', '[*][*]')}[*] — Flexus")
        self.setWindowModified(self.session.dirty)

    # ---- files -------------------------------------------------------------------------
    def _confirm_discard(self):
        """Whether the project may be closed: it has no unsaved changes, or the person
        chose to discard them, or to save them and they were saved."""
        if not self.session.dirty:
            return True
        answer = self.dialogs.ask_save()
        if answer == "save":
            return self.save()
        return answer == "discard"

    def new(self):
        if self._confirm_discard():
            self.session.load(templates.blank())
            self.status(NEW)

    def new_example(self, name):
        """Start on the example ``name``, one of templates.EXAMPLES."""
        if self._confirm_discard():
            self.session.load(templates.EXAMPLES[name]())
            self.status(EXAMPLE.format(name))

    def open(self, path=None):
        """Open the project file at ``path``, or with None, the one the person picks. Either
        way, ask first about unsaved changes. Returns whether a project was opened."""
        if not self._confirm_discard():
            return False
        if path is None:
            path = self.dialogs.open_path("Open project", self._folder())
            if not path:
                return False
        try:
            # By its whole path: one relative to the folder the app started in, as typed on
            # its command line, would leave "." as the folder kept for the next start.
            self.session.open(Path(path).absolute())
        except (OSError, ProjectError) as exc:
            self.dialogs.error("Couldn't open the project", str(exc))
            return False
        self._keep_folder()
        self.status(f"Opened {self.session.path}")
        return True

    def save(self):
        """Save the project to its file, or for a new project, ask where, as Save as does.
        Returns whether it was saved."""
        if self.session.path is None:
            return self.save_as()
        return self._save(self.session.save)

    def save_as(self):
        """Ask where to save the project, and save it there, naming it after the file.
        Returns whether it was saved."""
        stem = file_stem(self.session.project.title)
        path = self.dialogs.save_path("Save project as", Path(self._folder()) / f"{stem}.json")
        if not path:
            return False
        return self._save(lambda: self.session.save_as(path))

    def _save(self, save):
        try:
            save()
        except OSError as exc:
            self.dialogs.error("Couldn't save", f"The project couldn't be saved:\n\n{exc}")
            return False
        self._keep_folder()
        self.status(f"Saved {self.session.path}")
        return True

    def _folder(self):
        """Where the file dialogs start: in the project's folder, else in the last one a
        project was opened from or saved to, else in the person's documents."""
        if self.session.path is not None:
            return str(self.session.path.parent)
        folder = self.settings.value("files/folder") if self.settings is not None else None
        if isinstance(folder, str) and Path(folder).is_dir():
            return folder
        return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)

    def _keep_folder(self):
        if self.settings is not None:
            self.settings.setValue("files/folder", str(self.session.path.parent))

    def closeEvent(self, event):
        """Closing asks about unsaved changes first, as New and Open do, and keeps the
        window's size, place and layout for the next start."""
        event.ignore()  # until the person agrees: an error on the way leaves the window open
        if not self._confirm_discard():
            return
        if self.settings is not None:
            self.settings.setValue("window/geometry", self.saveGeometry())
            self.settings.setValue("window/state", self.saveState(LAYOUT))
            self.settings.sync()
        event.accept()

    # ---- size, place and layout --------------------------------------------------------
    def _restore_layout(self):
        """Give the window the size, place and layout it had when it last closed, or on the
        first start, the Tk window's first size and place. Either way, it can't be made
        smaller than the Tk window can (tk_geometry)."""
        least, first = tk_geometry(self.screen().availableGeometry())
        self.setMinimumSize(least)
        geometry = self.settings.value("window/geometry") if self.settings is not None else None
        state = self.settings.value("window/state") if self.settings is not None else None
        # What the settings hold may be anything, if someone edited them.
        if not (isinstance(geometry, QByteArray) and self.restoreGeometry(geometry)):
            self.resize(first.size())
            self.move(first.topLeft())  # the frame's corner, as Tk places its window
        if not (isinstance(state, QByteArray) and self.restoreState(state, LAYOUT)):
            self.reset_layout()

    def reset_layout(self):
        """Put the Model panel back where it starts: shown, docked on the left, and a third
        of the window's width. The Tk window gives its tables the width they ask for, from
        34 % to 48 % of its own: a third is near the least of that, for a panel that has no
        tables yet."""
        self.model_dock.setFloating(False)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.model_dock)
        self.model_dock.show()
        self.resizeDocks([self.model_dock], [self.width() // 3], Qt.Orientation.Horizontal)

    # ---- help --------------------------------------------------------------------------
    def show_help(self, title):
        """Show the help window ``title`` (texts.TOPICS), bringing it to the front if it is
        open already, rather than opening another."""
        window = self.help_windows.get(title)
        if window is None:
            window = self.help_windows[title] = HelpWindow(title, TOPICS[title], self)
        window.show()
        window.raise_()
        window.activateWindow()

    def show_about(self):
        self.dialogs.about("About Flexus", about_text(__version__))
