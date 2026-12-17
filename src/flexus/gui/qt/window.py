"""The new desktop app's main window.

So far it starts, opens and saves projects (File ▸ New, New from example, Open, Save and
Save as), shows them in 3D, solves them and shows their results, and shows the help (Help ▸
Quick start, Units and axes, and About). As in the Tk window, New, New from example, Open
and closing the window ask first about changes that aren't saved. The toolbar has Run
analysis and the analysis settings, each change of which is an edit. An analysis runs in
the background, with a progress window and Cancel once it takes a while, and the Results
tab shows its summary and tables, which File ▸ Export results to CSV writes out. The 3D
view of the project, and of its results once it is solved, is in the first tab
(flexus.gui.qt.views), which turns to the deflected shape after a run, as the Tk window's
does, and saves pictures of the view. The Model panel and the Member diagrams tab hold their
places until they are built. The status bar has messages on the left, and the units and
axes on the right, as in the Tk window.

While an analysis runs, the window allows what the Tk window allows: Save, Export and
Stop analysis, which Run analysis turns into, but not New, New from example, Open, Save as
or the settings. Its progress window, once open, keeps the person out of the window until
Cancel asks the analysis to stop. Closing the window during an analysis asks first
whether to stop it, but not once it is stopping. The analysis runs on until it stops, and
meanwhile the window can be used, and closed, and Save as works again, so that a project
never saved can be saved on the way out. An analysis's results count only for the project
as it was when it started: if it changed meanwhile, they are dropped.

The window shows a ProjectSession, and its title, toolbar, Model panel, 3D view and Results
tab follow the session's events, through a SessionBridge. It runs its analyses on the job
runner it is given (flexus.app.jobs), makes its 3D view with the function it is given
(flexus.gui.qt.viewport), asks its questions through a Dialogs, and keeps its size, place
and layout, and the folder last used, in the QSettings it is given. The tests give it
stand-ins for these.
"""

from __future__ import annotations

import contextlib
import logging
import re
from pathlib import Path

from PySide6.QtCore import QByteArray, QRect, QSize, QStandardPaths, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QFormLayout, QLabel, QMainWindow,
                               QStyle, QTabWidget, QWidget)

from ... import __version__
from ...app import analysis, reports, templates
from ...app.help import about_text
from ...app.jobs import ThreadJobRunner
from ...app.session import ProjectSession
from ...core.model.project import ProjectError
from .. import palette
from .bridge import SessionBridge
from .dialogs import CSV_FILES, PNG_FILES, Dialogs
from .jobs import JobController
from .results import ResultsPanel
from .settings_bar import SettingsBar
from .texts import TOPICS, HelpWindow
from .views import ViewTab

LOG = logging.getLogger(__name__)
#: What the right end of the status bar always says, as in the Tk window.
UNITS = "m · kN · kN·m · MPa   |   Z is up"
#: What the status bar says at the start, after New and after an example. The Tk window's
#: words, but for the Nodes tab, which the new app doesn't have yet.
START = "Open a project, or a ready-made model from File ▸ New from example."
NEW = "New project."
EXAMPLE = "Loaded the “{}” example. Press Run analysis (F5) to solve it."
#: What the status bar says of an analysis, as in the Tk window: as it starts, when it is
#: asked to stop, and when something else is asked for that must wait until it ends.
RUNNING = "Running the analysis…"
STOPPING = "Stopping the analysis…"
BUSY = "An analysis is running. Wait for it to finish, or cancel it."
#: ...and how it ended, but for the analyses it finished, which it names.
STOPPED = "The analysis was stopped."
CHANGED = ("The project changed while the analysis ran, so its results were dropped. Press "
           "Run analysis (F5) to solve it again.")
REFUSED = "The analysis didn't run. The message says what to fix."
FAILED = "The analysis failed."
#: What closing the window asks while an analysis runs, as the Tk window does.
STOP_AND_CLOSE = "An analysis is running. Stop it and close Flexus?"
#: The tabs that hold the places of what is still to come, and what each says until then.
#: They come after the 3D view and Results tabs.
PLACEHOLDERS = (("Member diagrams", "The forces along each member come here in a later "
                                    "version."),)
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


def png_name(path):
    """Where Save image saves a PNG picture asked for at ``path``: there, if its name ends in
    .png, in any case; else with .png added, since the file dialog adds it only to a name
    with no dot, and "Bridge v1.5" has one."""
    return path if Path(path).suffix.lower() == ".png" else f"{path}.png"


@contextlib.contextmanager
def waiting():
    """The wait cursor over the app while the block runs, then the cursor as it was,
    whatever happens in the block."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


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
    start; with None, nothing is kept. ``runner`` runs its analyses, as flexus.app.jobs's
    runners do: by default a ThreadJobRunner, which runs each on a worker thread.

    ``viewports`` makes its 3D view, given the 3D view tab as its parent: by default
    viewport.make_viewport, the best the display allows. Tests give it one of their own.
    """

    def __init__(self, session=None, dialogs=None, settings=None, runner=None,
                 viewports=None):
        super().__init__()
        self.session = ProjectSession(templates.blank()) if session is None else session
        self.dialogs = Dialogs(self) if dialogs is None else dialogs
        self.settings = settings
        self.runner = ThreadJobRunner() if runner is None else runner
        self.jobs = JobController(self.runner, self)
        self._solved = None  # the report of the session's results, once there is one
        self.help_windows = {}  # by title, each made when first asked for
        self._build_body(viewports)
        self._build_menus()
        self._build_toolbar()
        self._build_status_bar()
        self.bridge = SessionBridge(self.session, self)
        self.bridge.loaded.connect(self._show_project)
        self.bridge.edited.connect(self._show_project)
        self.bridge.saved.connect(self._update_title)  # save_as renames the project
        self.bridge.resultsChanged.connect(self._show_results)
        self.bridge.message.connect(self.status)
        self.jobs.stateChanged.connect(self._job_state_changed)
        self.jobs.done.connect(self._analysis_done)
        self.jobs.failed.connect(self._analysis_failed)
        self.jobs.cancelled.connect(self._analysis_stopped)
        self._show_project()
        self._show_results()
        self._update_actions()
        self._restore_layout()
        self.status(START)

    def _build_body(self, viewports):
        self.tabs = QTabWidget()
        self.view = ViewTab(viewports)
        self.view.saveRequested.connect(self.save_image)
        self.tabs.addTab(self.view, "3D view")
        self.results_panel = ResultsPanel()
        self.tabs.addTab(self.results_panel, "Results")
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
        self.export_action = self._action(file, "Export &results to CSV…", self.export_results)
        self.export_action.setIconText("Export to CSV…")  # the Results tab's button, as Tk's
        self.results_panel.export_button.setDefaultAction(self.export_action)
        file.addSeparator()
        self.exit_action = self._action(file, "E&xit", self.close, keys.Quit)  # none on Windows
        # Run analysis turns into Stop analysis while one runs, in the menu and the toolbar.
        run = self.menuBar().addMenu("&Analysis")
        self.run_action = self._action(run, "&Run analysis", self.run_analysis,
                                       [QKeySequence(Qt.Key.Key_F5)])
        self.run_action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        self.stop_action = self._action(run, "&Stop analysis", self.stop_analysis)
        self.stop_action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaStop))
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
        """Add an item to ``menu`` that runs ``slot()``, with ``keys``, a standard key or a
        list of QKeySequences, as its shortcuts."""
        action = menu.addAction(text)
        if keys is not None:
            action.setShortcuts(keys)
        if slot is not None:
            # Not connected to slot itself: triggered passes "checked", which open would
            # take for the path of the file to open.
            action.triggered.connect(lambda _checked=False: slot())
        return action

    def _build_toolbar(self):
        self.settings_bar = SettingsBar((self.run_action, self.stop_action), self)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.settings_bar)
        self.settings_bar.changed.connect(self._settings_changed)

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

    def _show_project(self, edit=None):
        """Show the session's project: afresh once it is loaded, or after ``edit``, the
        Event of an edit to it, with the 3D view as the person left it, as the Tk window
        does after an edit."""
        project = self.session.project
        self.model_panel.show_project(project)
        self.settings_bar.show_settings(project.settings)
        if edit is None:
            self.view.show_project(project)
        else:
            self.view.refresh(project)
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
        if not self._busy() and self._confirm_discard():
            self.session.load(templates.blank())
            self.status(NEW)

    def new_example(self, name):
        """Start on the example ``name``, one of templates.EXAMPLES."""
        if not self._busy() and self._confirm_discard():
            self.session.load(templates.EXAMPLES[name]())
            self.status(EXAMPLE.format(name))

    def open(self, path=None):
        """Open the project file at ``path``, or with None, the one the person picks. Either
        way, ask first about unsaved changes. Returns whether a project was opened."""
        if self._busy() or not self._confirm_discard():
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
        Returns whether it was saved. Not while an analysis runs, unless it is stopping, so
        that closing the window can save a project that has no file yet."""
        if self._busy(stopping_ok=True):
            return False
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
        window's size, place and layout for the next start. During an analysis, it asks
        first whether to stop it, and stops it, as the Tk window does, but doesn't ask
        again while it is stopping. The analysis then runs until it stops, whether or not
        the window closes. The 3D view lets go of its OpenGL as the window closes."""
        event.ignore()  # until the person agrees: an error on the way leaves the window open
        if self.jobs.running and not self.jobs.stopping:
            if not self.dialogs.confirm("Analysis running", STOP_AND_CLOSE):
                return
            self.stop_analysis()
        if not self._confirm_discard():
            return
        if self.settings is not None:
            self.settings.setValue("window/geometry", self.saveGeometry())
            self.settings.setValue("window/state", self.saveState(LAYOUT))
            self.settings.sync()
        self.jobs.hide_progress()  # the analysis stops with nothing to show
        # VTK lets go of its OpenGL context while the window it draws in is still there,
        # and only once the window is sure to close.
        self.view.close_viewport()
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

    # ---- analysis ----------------------------------------------------------------------
    def run_analysis(self):
        """Solve the project in the background (Analysis ▸ Run analysis, F5), with the
        settings the toolbar shows, a number typed there but not entered among them. The
        window goes on while it runs, and shows its results when it ends. One at a time:
        while one runs, Run analysis turns into Stop analysis, so F5 does nothing, and a
        call from code only brings its progress window to the front."""
        if self.jobs.running:
            self.jobs.raise_progress()
            return
        self.settings_bar.commit()
        self.status(RUNNING)
        # The runner copies the project, so editing it later can't touch the analysis.
        self.jobs.start(analysis.solve, self.session.project, tag=self.session.revision)

    def stop_analysis(self):
        """Ask the analysis that is running to stop (Analysis ▸ Stop analysis), as Cancel
        in its progress window does. It runs until it reaches a point where it can."""
        self.jobs.cancel()

    def _busy(self, stopping_ok=False):
        """Whether an analysis is running, and if so, say that it is, for what has to wait
        until it ends. With ``stopping_ok``, one that was asked to stop doesn't count."""
        if not self.jobs.running or (stopping_ok and self.jobs.stopping):
            return False
        self.status(BUSY)
        self.jobs.raise_progress()
        return True

    def _job_state_changed(self):
        if self.jobs.stopping:
            self.status(STOPPING)
        self._update_actions()

    def _update_actions(self):
        """Allow what can be done now, by the Tk window's rules while an analysis runs:
        Save and Export, but not New, New from example, Open or the settings, and Save as
        only once the analysis is stopping. Run analysis turns into Stop analysis."""
        running, stopping = self.jobs.running, self.jobs.stopping
        for action in (self.new_action, self.examples.menuAction(), self.open_action):
            action.setEnabled(not running)
        self.save_as_action.setEnabled(not running or stopping)
        self.run_action.setVisible(not running)  # a hidden item's key does nothing
        self.stop_action.setVisible(running)
        self.stop_action.setEnabled(running and not stopping)
        self.settings_bar.settings.setEnabled(not running)

    def _settings_changed(self, values):
        """Make the settings the toolbar shows, ``values``, the project's, in one edit. Not
        while an analysis runs, which solves with the settings it started with."""
        settings = self.session.project.settings
        if all(getattr(settings, name) == value for name, value in values.items()):
            return
        if self._busy():
            self.settings_bar.show_settings(settings)
            return

        def change(project):
            for name, value in values.items():
                setattr(project.settings, name, value)

        self.bridge.edit("Change the analysis settings", change, "Analysis settings changed.")

    def _analysis_done(self, solved, revision):
        """Keep the results of an analysis of the project at ``revision``, if the project is
        still as it was then, and show them."""
        self._solved = solved  # first: _show_results shows it, as the session keeps them
        if not self.session.accept_results(solved.results, revision):
            self._solved = None
            self.status(CHANGED)
            return
        self.view.solved()  # a view of the model turns to the deflected shape
        results = solved.results
        done = [name for name, part in (("static", results.static),
                                        ("natural frequencies", results.modal),
                                        ("buckling", results.buckling)) if part is not None]
        notes = len(results.notes)
        self.status(f"Analysis finished: {', '.join(done)}."
                    + (f" See Results ▸ Summary for {notes} note{'s' if notes > 1 else ''}."
                       if notes else ""))

    def _analysis_failed(self, event, _revision):
        """Say why an analysis failed: the message of a problem with the project, which says
        what to fix, or what went wrong inside the solver, which the log keeps too."""
        error = event.error
        if isinstance(error, ProjectError):
            self.status(REFUSED)
            self.dialogs.error("Can't run the analysis", str(error))
            return
        LOG.error("The analysis failed:\n%s", event.details.rstrip())
        self.status(FAILED)
        self.dialogs.error("Unexpected error", "Something went wrong inside the solver:\n\n"
                           f"{type(error).__name__}: {error}", event.details)

    def _analysis_stopped(self, _revision):
        self.status(STOPPED)

    # ---- results -----------------------------------------------------------------------
    def _show_results(self):
        """Show the session's results in the Results tab, with the report of them that the
        analysis worked out, or, for results that came another way, one worked out now, and
        in the 3D view, on the lines the analysis laid out for them, or that the view lays
        out when it first draws them."""
        results = self.session.results
        if results is None:
            self._solved = None
        elif self._solved is None or self._solved.results is not results:
            project = self.session.project
            self._solved = analysis.Solved(results, reports.tables(results, project),
                                           reports.summary(results, project))
        self.results_panel.show_report(self._solved)
        self.export_action.setEnabled(results is not None)
        self.view.show_results(results, None if self._solved is None else self._solved.geometry,
                               self.session.revision)

    def export_results(self):
        """Write the results, with their summary, to a CSV file for Excel that the person
        picks, as the Tk window does (File ▸ Export results to CSV). Returns whether they
        were written."""
        results = self.session.results
        if results is None:
            self.dialogs.info("Export results", "Run the analysis first, then export its "
                              "results.")
            return False
        stem = file_stem(self.session.project.title)
        path = self.dialogs.save_path("Export results",
                                      Path(self._folder()) / f"{stem} results.csv", CSV_FILES,
                                      "csv")
        if not path:
            return False
        try:
            reports.write_csv(results, self.session.project, path)
        except OSError as exc:
            self.dialogs.error("Couldn't export", str(exc))
            return False
        self.status(f"Results saved to {path}")
        return True

    def save_image(self):
        """Save a picture of the 3D view, as it shows, to a PNG file that the person picks
        (Save image, under the view), with smoother lines than the view is drawn with, as
        the Tk window's toolbar saves its figure. A name that doesn't end in .png gets it
        (png_name). Returns whether it was saved."""
        if not self.view.presets.save_action.isEnabled():
            return False  # nothing drawn to save, as for a new project
        stem = file_stem(self.session.project.title)
        path = self.dialogs.save_path(
            "Save image", Path(self._folder()) / f"{stem} {self.view.picture_name()}.png",
            PNG_FILES, "png")
        if not path:
            return False
        path = png_name(path)
        try:
            with waiting():  # a large model takes a while to draw again
                self.view.save_image(path)
        except Exception as exc:  # a file or drawing problem mustn't take the window down
            LOG.exception("The picture couldn't be saved")
            self.dialogs.error("Couldn't save the picture",
                               f"The picture couldn't be saved:\n\n{exc}")
            return False
        self.status(f"Picture saved to {path}")
        return True
