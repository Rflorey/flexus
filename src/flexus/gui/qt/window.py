"""The new desktop app's main window, built to the mockups (docs/design/mockups).

Under the title bar, which Windows draws in the look's colours, the command bar has the tabs
Home, Geometry, Model, Loads, Studies, Results and View, with Run and Stop at its right; under
it, the ribbon has the chosen tab's commands. Below them, the Browser lists the model tree, the
studies and the current study's results on the left (flexus.gui.qt.browser), the 3D view and the
bottom panel of results share the middle, and Properties is on the right, each on a card, the
gutters between them dragged to resize them. The status bar is at the foot.
The tabs that edit a model, Geometry, Model and Loads, add its parts and delete them; the title
bar's search (Ctrl+K, flexus.gui.qt.search) finds every command and the model's parts, and
runs or selects what is chosen. Properties edits what is selected, field by field, and shows a
New form for the part a ribbon button adds (flexus.app.editing); while an analysis runs nothing
can be edited.

What the window does is as before. It opens and saves projects (Home: New, Examples, Open,
Save and Save as), asking first about unsaved changes, as the Tk window does; it shows them
in 3D and runs their analyses in the background, Run turning off and Stop on while one
runs, with a progress window and Cancel once it takes a while; it shows the results in the
bottom panel and in 3D, exports them to CSV and saves pictures of the view (Results). While
an analysis runs, the window allows what the Tk window allows: Save, Export and Stop, but
not New, the examples, Open, Save as or the study's settings. Closing it then asks first
whether to stop the analysis. An analysis's results count only for the project as it was
when it started: if it changed meanwhile, they are dropped.

The look is the Appearance's (flexus.gui.qt.appearance): one of the four, or Windows' mode
matched, which View ▸ Theme chooses, and Home ▸ Settings (Ctrl+,) with the 3D view's colour
scale for results and its background as well. It reaches every window the app opens, the
title bars that Windows draws too (TitleBars). The window shows a ProjectSession, through a
SessionBridge, runs its analyses on the job runner it is given (flexus.app.jobs), makes its 3D
view with the function it is given (flexus.gui.qt.viewport), asks its questions through a
Dialogs, and keeps its size, place and layout, the folder last used and the look in the
QSettings it is given. The tests give it stand-ins for these.

The window has one selection, or none: a node, member, section, material, load, load case,
combination or Self-weight (flexus.app.browser), picked in the Browser, a table or the 3D
view, which the 3D view marks, Properties lists (flexus.gui.qt.properties), the status bar
counts and the Browser draws selected (select); Properties also takes a study, a result row
or several things at once, which select makes of what it is given, though the Browser picks
none of them. A project keeps its studies (flexus.core.model.project.StudyDef), which the
window adds, duplicates, renames, deletes and runs, one of them current (choose_study), each
with its own results, which the session keeps, and a state that follows its analysis as it
runs (flexus.app.studies.StudyRuns); the Browser lists the current one's results, which show
in the 3D view or the bottom panel (show_result), and the 3D view's bar and the Browser
agree on what it shows. Run solves the current study and Run all every study, one after
another, each a job of its own.

Which loads the model is shown with is one state too: those of all the load cases, of the
current one, or of a combination (show_loads). The card over the model, its arrows, the
stepper and the tables of loads all read it, and a load case or combination selected is the
one shown.

The project's design code is something to select too (show_design_code), and the 3D view then
shows its design data: which members have a buckling length to look at, and how long those that
are selected are when they buckle (show_lengths). The stepper steps through the first of these.
"""

from __future__ import annotations

import contextlib
import itertools
import logging
import re
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QByteArray, QEvent, QObject, QRect, QSize, QStandardPaths, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (QApplication, QLabel, QMainWindow, QMenu, QProgressDialog,
                               QStackedWidget, QWidget)

from ... import __version__
from ...app import (analysis, checks, checktext, design, designview, editing, envelopes,
                    generating, inspector, plots, problems, reports, sectioncalc, studylengths,
                    templates)
from ...app import animation as motion
from ...app import tables as input_tables
from ...app import browser as listing
from ...app import studies as runs
from ...app.studies import seconds
from ...app import views as rules
from ...app import eventlog
from ...app.eventlog import EventLog, JobList, elapsed_text
from ...app.help import about_text
from ...app.jobs import ThreadJobRunner
from ...app.session import ProjectSession
from ...core import units
from ...core.design.lengths import AXES
from ...core.model.common import listed
from ...core.model.project import ProjectError, StudyLoads
from .. import themes
from . import icons, study
from . import gifwriter
from .agentlink import AgentLink
from .assistant import AssistantControl
from .assistantpanel import AssistantPanel, RightHeader
from .agentmenu import AgentMenu
from ...app import search as search_data
from .search import SearchBox
from .animation import AnimationInfo
from .appearance import Appearance
from .bridge import SessionBridge
from .browser import BrowserPanel
from .chrome import (ICON, Card, CommandBar, Ribbon, Root, Splitter, StatusBar,
                     StatusItem, icon_of, restyle_all)
from .designtable import DesignPage
from .dialogs import CSV_FILES, GIF_FILES, PLOT_FILES, PNG_FILES, Dialogs
from .jobs import JobController
from .look import apply as apply_look, caption_color, color_title_bar, current
from .properties import PropertiesPanel
from .results import EXPORT_PLOT, EXPORT_TABLE, ResultsPanel
from .stepper import Stepper, Turning
from .tables import BLOCKED, FORM_OF, TablePage
from .texts import TOPICS, HelpWindow
from .unitschoice import UnitsChoice
from .unitsmenu import UnitsMenu
from .views import ViewTab
from .windowtools import WindowTools

LOG = logging.getLogger(__name__)
#: What the status bar says of the units, as the mockups do, with the rest in its tip.
UNITS = "m · kN · s"
UNITS_TIP = ("Lengths in metres, forces in kilonewtons and time in seconds; moments in kN·m "
             "and stresses in MPa. Z is up.")
#: What each length unit is called, for the units item's name and tip.
LENGTH_NAMES = {"m": "metres", "mm": "millimetres", "cm": "centimetres", "ft": "feet",
                "in": "inches"}
FORCE_NAMES = {"kN": "kilonewtons", "N": "newtons", "MN": "meganewtons", "kip": "kips",
               "lbf": "pounds-force"}
#: What the View tab's Show switches are kept under, in the settings, and the viewport tools'
#: Lines | Solid (Ctrl+L), whether the members are drawn as solids.
SHOW_KEYS = {"dimensions": "view/dimensions", "scale_bar": "view/scale_bar",
             "solid": "view/solid"}
#: What the status bar says at the start, after New and after an example.
START = "Open a project, or a ready-made model from Home ▸ Examples."
NEW = "New project."
EXAMPLE = "Loaded the “{}” example. Press Run (F5) to solve it."
#: What the status bar says of an analysis: as it starts, when it is asked to stop, and when
#: something else is asked for that must wait until it ends.
RUNNING = "Running the analysis…"
STOPPING = "Stopping the analysis…"
BUSY = "An analysis is running. Wait for it to finish, or stop it."
#: ...and how it ended, but for the analyses it finished, which it names.
STOPPED = "The analysis was stopped."
CHANGED = ("The project changed while the analysis ran, so its results were dropped. Press "
           "Run (F5) to solve it again.")
REFUSED = "The analysis didn't run. The message says what to fix."
FAILED = "The analysis failed."
#: What closing the window asks while an analysis runs, as the Tk window does.
STOP_AND_CLOSE = "An analysis is running. Stop it and close Flexus?"
#: What the status bar says when the study commands are refused, and of a Run all.
NO_LAST_DELETE = "A project keeps at least one study."
RAN_ALL = "Ran {} studies."
#: What the status bar says of member checks, but for how they came out.
CHECKING = "Checking the members…"
CHECKS_ENDED = {eventlog.STOPPED: "The member checks were stopped.",
                eventlog.FAILED: "The members weren't checked. The Log says why."}
CHECKS_CHANGED = ("The project changed while its members were checked, so the checks were "
                  "dropped.")
#: What an editing command says while an analysis runs, as its tip, and in the status bar.
WAIT = "Wait for the analysis to finish."
NOTHING_TO_UNDO, NOTHING_TO_REDO = "Nothing to undo", "Nothing to redo"
#: What the search says of a command that is off, whose tip says nothing else.
NOT_NOW = "Not available now."
NOTHING_TO_DELETE = "Select a node, member, section or material to delete it."
NOTHING_TYPED = "Nothing was typed for the members selected."
#: The table of the members' buckling lengths, which adds no rows: every member has its own.
MEMBER_DESIGN = "member_design"
#: The tables of the model, by name, in the order Model ▸ Tables lists them.
SPEC_OF = {spec.name: spec for spec in (*input_tables.SPECS, *input_tables.LOAD_SPECS,
                                        *input_tables.DESIGN_SPECS)
           if spec.name != input_tables.DESIGN_KEY}  # which Properties lists
#: What a row of these tables is, selected (a kind of flexus.app.browser's selections). A row
#: of another table is the node or member it is of, or a load.
NAMED_ROWS = {"sections": "section", "materials": "material", "load_cases": "load_case",
              "combinations": "combination"}
#: The most of a problem's words the status bar says; its tip has them all.
PROBLEM_WORDS = 80
#: The commands that add a part: its New form's kind, name, icon and tip.
ADDS = (("node", "&Node", "node", "Add a node, a joint of the frame"),
        ("member", "&Member", "member", "Add a member between two nodes"),
        ("section", "&Section", "section", "Add a cross-section for members"),
        ("material", "Mate&rial", "material", "Add a material for members"),
        ("support", "S&upport", "support", "Hold a node in place"),
        ("load_case", "New load case", "newCase", "Add a load case"),
        ("node_load", "&Point load", "load", "Load a node with forces and moments"),
        ("member_load", "Member &load", "crowd", "Spread a load along a member"),
        ("combination", "New combination", "newCombo", "Add a load combination"))
#: What Self-weight's tip says first.
WEIGHT_TIP = "Include the weight of the members in the analysis, as a load acting downwards"
#: The command bar's tabs, in order.
TABS = ("Home", "Geometry", "Model", "Loads", "Design", "Studies", "Results", "View")
#: The selection of the project's design code, which Properties then lists.
DESIGN_CODE = ("design", None)
#: The panels the View tab shows and hides, by their cards' names, with their titles.
PANELS = (("browser", "Browser", "panelLeft"), ("properties", "Properties", "panelRight"),
          ("bottom", "Bottom panel", "panelBottom"))
#: The version of the layout that the window keeps: one kept by a window whose layout
#: differs is dropped rather than restored. Raise it when the layout changes.
LAYOUT = 2
#: The mockups' widths of the Browser and Properties, in px.
BROWSER_WIDTH, PROPERTIES_WIDTH = 272, 300
#: How wide the right card is on its Assistant tab, as the Assistant mockups have it.
ASSISTANT_WIDTH = 360
#: The study each of the 3D view's results is of, and the result each study shows first.
STUDY_OF = {rules.DEFLECTED: runs.STATIC, rules.STRESS: runs.STATIC, rules.MODES: runs.MODAL,
            rules.BUCKLING: runs.BUCKLING, **dict.fromkeys(rules.FORCES, runs.STATIC)}
FIRST_RESULT = {runs.STATIC: rules.DEFLECTED, runs.MODAL: rules.MODES,
                runs.BUCKLING: rules.BUCKLING}
#: The results of the 3D view that each study's quantities are, which the Results ribbon
#: offers while the study is current.
STUDY_VIEWS = {runs.STATIC: (rules.DEFLECTED, rules.STRESS, *rules.FORCES),
               runs.MODAL: (rules.MODES,),
               runs.BUCKLING: (rules.BUCKLING,)}
#: D12: choosing a study shows its first result in the 3D view, if it has results, so the
#: 3D view's result is always the current study's.
CHOOSING_SHOWS = True
#: The most of the middle's height the bottom panel starts with: its height in the mockups,
#: 270 px of 724, until the window is smaller than theirs.
BOTTOM_SHARE = 0.4
#: The least of the main row's width the middle, the 3D view's, starts with: in a window
#: narrower than the Tk window's least, 980 px, the Browser and Properties start narrower.
MIDDLE_SHARE = 0.35


def file_stem(title):
    """The name to suggest for the file of a project called ``title``, as the Tk window
    does: the characters a file name can't have on Windows replaced by "-", or "frame"
    if that leaves nothing."""
    return re.sub(r'[\\/:*?"<>|]+', "-", title).strip() or "frame"


def plot_name(path):
    """Where Export plot saves a plot asked for at ``path``: there, if its name ends in .png,
    .svg or .csv, in any case; else with .png added."""
    return path if Path(path).suffix.lower() in (".png", ".svg", ".csv") else f"{path}.png"


def png_name(path):
    """Where Save image saves a PNG picture asked for at ``path``: there, if its name ends in
    .png, in any case; else with .png added, since the file dialog adds it only to a name
    with no dot, and "Bridge v1.5" has one."""
    return path if Path(path).suffix.lower() == ".png" else f"{path}.png"


def gif_name(path):
    """Where Save animation saves a GIF asked for at ``path``: there, if its name ends in
    .gif, in any case; else with .gif added (see png_name)."""
    return path if Path(path).suffix.lower() == ".gif" else f"{path}.gif"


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


def side_widths(room):
    """The widths the Browser and Properties start with in a main row ``room`` px wide, the
    gutters taken off: the mockups', unless that leaves the middle less than MIDDLE_SHARE
    of it, when they share what it leaves in the same proportion."""
    sides = BROWSER_WIDTH + PROPERTIES_WIDTH
    most = (1 - MIDDLE_SHARE) * room
    if sides <= most:
        return BROWSER_WIDTH, PROPERTIES_WIDTH
    browser = round(most * BROWSER_WIDTH / sides)
    return browser, round(most) - browser


def titled(widget):
    """Whether ``widget`` is a window with a title bar, which Windows draws: a main window or
    a dialog, not a menu, a tool tip or another popup."""
    return (isinstance(widget, QWidget) and widget.isWindow()
            and widget.windowType() in (Qt.WindowType.Window, Qt.WindowType.Dialog)
            and not widget.windowFlags() & Qt.WindowType.FramelessWindowHint)


class TitleBars(QObject):
    """Gives the title bars of the windows it watches, which Windows draws, the colours of the
    app's look (look.color_title_bar): a main window's its background, as the mockups have
    it, and a dialog's, a box's or a help window's the title colour of the Settings mockup's
    dialog, over the dialog's own where it is see-through (look.caption_color). The windows
    that a window watched opens are watched too, as they are made ready to show.

    A window takes the colours as it shows, and again each time the app's palette changes
    while it is open, as it does with the look and with Windows' mode. Qt has just put back
    its own rule for the title bar's buttons then: dark only while Windows' mode and the
    palette both are, which would give a dark look light buttons in light mode."""

    def watch(self, window):
        window.installEventFilter(self)

    def colors(self, window):
        """The colours of ``window``'s title bar in the app's look: the caption's, the
        title's, the border's, and whether its buttons are dark."""
        look = current()
        caption = look.solid("rootBg") if isinstance(window, QMainWindow) else caption_color(look)
        return caption, look.color("text"), look.color("border"), look.dark

    def color(self, window):
        """Give ``window``'s title bar its colours. Returns whether Windows took them."""
        return color_title_bar(window, *self.colors(window))

    def eventFilter(self, watched, event):  # noqa: N802 (Qt's name)
        kind = event.type()
        if kind == QEvent.Type.ChildPolished:
            if titled(event.child()):
                self.watch(event.child())  # a dialog or box, which shows next
        elif kind == QEvent.Type.Show or (kind == QEvent.Type.ApplicationPaletteChange
                                          and watched.isVisible()):
            self.color(watched)
        return False


class MainWindow(QMainWindow):
    """The main window, showing ``session``, a new project's by default. It asks its
    questions through ``dialogs``, Dialogs(self) by default. ``settings``, a QSettings,
    keeps the window's size, place and layout, the folder last used and the look, for the
    next start; with None, nothing is kept. ``runner`` runs its analyses, as
    flexus.app.jobs's runners do: by default a ThreadJobRunner, which runs each on a worker
    thread.

    ``viewports`` makes its 3D view, given the 3D view's tab as its parent: by default
    viewport.make_viewport, the best the display allows. ``appearance`` says which look to
    show: by default an Appearance kept in ``settings``. Tests give it their own of each.
    """

    #: What the checks of the members are called in Jobs and the Log, and the tag of their job.
    CHECKS = "Member checks"

    def __init__(self, session=None, dialogs=None, settings=None, runner=None,
                 viewports=None, appearance=None):
        super().__init__()
        self.title_bars = TitleBars(self)
        self.title_bars.watch(self)  # and so every dialog and box the window opens
        self.session = ProjectSession(templates.blank()) if session is None else session
        self.dialogs = Dialogs(self) if dialogs is None else dialogs
        self.settings = settings
        self.runner = ThreadJobRunner() if runner is None else runner
        self.jobs = JobController(self.runner, self)
        self.appearance = Appearance(settings, parent=self) if appearance is None else appearance
        self.units_choice = UnitsChoice(settings, parent=self)
        self.units_choice.project = lambda: (self.session.project.title,
                                             self.session.project.units)
        self.units_choice.use_project = self.set_units
        self._units_shown = None  # the units the window last showed its project in
        self._units_before = None  # and the ones before, whose numbers a New form may hold
        self.look = None
        self._solved = {}  # the report of each study's results, by study id, once there is one
        self._one = None  # the report of the combination of an envelope shown last
        self._tokens = {}  # by study id: what names the results the 3D view is given
        self._token_counter = itertools.count(1)
        self._took = {}  # by study id: what the status bar says of how long its run took
        self._started = None  # when the analysis running started, by time.monotonic
        self._queue = []  # the ids of the studies Run all has still to run
        self._total = 0  # how many studies the run in hand began with
        self._running = None  # the id of the study whose analysis runs
        self._checking = None  # the project whose members are being checked
        self.event_log = EventLog()  # the Log tab's entries
        self.job_list = JobList()  # the Jobs tab's runs
        self._job = None  # the Jobs record of the analysis that runs
        self._run_error = ""  # why the last analysis didn't run, until the project changes
        self.help_windows = {}  # by title, each made when first asked for
        #: What is selected: a Selection (flexus.app.browser), or None.
        self.selection = None
        #: The problems listed in the Problems tab, flexus.app.problems's.
        self.problems = []
        #: The id of the current study, and each study's state as it runs.
        self.current_study = next(iter(self.session.project.studies))
        self._modes = {}  # the mode of its shapes each study last showed
        #: By study id, the id of the combination of its envelope that is shown, for those that
        #: don't show the envelope itself: read by _place alone, and set by show_combination.
        self._combinations = {}
        self._turned = None  # what plays (_played): other loads or results stop it
        self._playing_on = False  # the selection is being made by what plays (_play_next)
        self._choosing = False  # choose_study is changing the 3D view (see _view_shown)
        self.studies = runs.StudyRuns()
        #: The New form Properties shows (flexus.app.editing.NewForm), what was selected when it
        #: opened, as picking something else leaves it, and the one whose fields the panel has.
        self.new_form = None
        self._form_for = None
        self._form_shown = None
        #: The open tables of the model (flexus.gui.qt.tables.TablePage), by name, and the one
        #: the person is selecting rows in, whose rows the window doesn't select again.
        self.table_pages = {}
        self._table_origin = None
        #: The loads that the model is shown with, a StudyLoads: read by all that shows them
        #: (_show_model_loads), and set by show_loads and by what is selected.
        self.shown_loads = StudyLoads()
        #: The rows that made the selection, if they were selected in a table: (its name, their
        #: keys). Several loads' rows aren't all that the nodes they are at stand for.
        self._table_rows = None
        #: A section's shape being changed in Properties: (the selection, the shape), until
        #: its sizes are typed and the change is made as one edit.
        self.pending_shape = None
        #: What the Save animation dialog was last given, which it starts from each time.
        self.animation_options = motion.Options()
        #: The progress window while an animation is drawn, or None.
        self.animation_progress = None
        self._build_actions()
        self.window_tools = WindowTools(self)
        self.assistant = AssistantControl(self)
        self._build_body(viewports)
        self._build_chrome()
        if session is None:  # a new project starts in the units chosen for new ones
            self.session.project.units = self.units_choice.new
        self.bridge = SessionBridge(self.session, self)
        self.bridge.sync_units()
        self._restore_show()
        self.bridge.loaded.connect(self._show_project)
        self.bridge.edited.connect(self._show_project)
        self.bridge.saved.connect(self._update_title)  # save_as renames the project
        self.bridge.caseChosen.connect(self._case_chosen)
        self.bridge.resultsChanged.connect(self._show_results)
        self.bridge.message.connect(self.status)
        self.jobs.stateChanged.connect(self._job_state_changed)
        self.jobs.progressed.connect(self._job_progressed)
        # The progress window has the keyboard while it is open, so it takes Stop's key too.
        self.jobs.progressShown.connect(lambda dialog: dialog.addAction(self.stop_action))
        self.jobs.done.connect(self._analysis_done)
        self.jobs.failed.connect(self._analysis_failed)
        self.jobs.cancelled.connect(self._analysis_stopped)
        self.appearance.lookChanged.connect(self.apply_look)
        self.appearance.viewChanged.connect(self._show_view_colors)
        self.appearance.choiceChanged.connect(self._show_choice)
        self.apply_look(self.appearance.look)
        self._show_choice()
        self._show_project()
        self._show_results()
        self._update_actions()
        #: The link an agent works on the project through; boot.run() starts it serving.
        self.agent_link = AgentLink(self)
        self.agent_link.changed.connect(self._show_agent)
        self._restore_layout()
        self.status(START)

    # ---- commands ----------------------------------------------------------------------
    def _command(self, text, slot=None, icon=None, keys=None, tip=None, checkable=False):
        """A command of the window: an action named ``text``, which runs ``slot()``, with the
        icon called ``icon`` (flexus.gui.qt.icons) and ``keys``, a standard key or a list of
        QKeySequences, as its shortcuts, which work wherever the window has the keyboard."""
        action = QAction(text, self)
        if icon is not None:
            action.setProperty(ICON, icon)
        if keys is not None:
            action.setShortcuts(keys)
        if tip is not None:
            action.setToolTip(tip)
        action.setCheckable(checkable)
        if slot is not None:
            # Not connected to slot itself: triggered passes "checked", which open would
            # take for the path of the file to open.
            action.triggered.connect(lambda _checked=False: slot())
        self.addAction(action)  # so its keys work whichever ribbon page shows
        return action

    def _build_actions(self):
        keys = QKeySequence.StandardKey  # on Windows and Linux, the Tk window's keys
        command = self._command
        self.new_action = command("&New", self.new, "new", keys.New, "Start a new project")
        self.examples = QMenu("Examples", self)
        self.examples.setToolTipsVisible(True)
        for name in templates.EXAMPLES:
            example = self.examples.addAction(name)
            example.setToolTip(templates.ABOUT[name])
            example.triggered.connect(lambda _checked=False, name=name: self.new_example(name))
        self.examples_action = self.examples.menuAction()
        self.examples_action.setText("E&xamples")
        self.examples_action.setProperty(ICON, "examples")
        self.examples_action.setToolTip("Start from a ready-made model")
        self.open_action = command("&Open…", self.open, "open", keys.Open,
                                   "Open a project file")
        self.save_action = command("&Save", self.save, "save", keys.Save, "Save the project")
        self.save_as_action = command("Save &as…", self.save_as, "saveAs", keys.SaveAs,
                                      "Save the project to another file")
        self.export_action = command("Export results to CSV…", self.export_results, "csv",
                                     [QKeySequence("Ctrl+E")], "Write the results, with their "
                                     "summary, to a CSV file for Excel (Ctrl+E)")
        self.export_action.setIconText("CSV")
        self.exit_action = command("E&xit", self.close, keys=keys.Quit)  # none on Windows
        self.run_action = command("&Run analysis", self.run_analysis, "play",
                                  [QKeySequence(Qt.Key.Key_F5)], "Run the analysis (F5)")
        self.run_action.setIconText("Run")
        self.run_action.setProperty("ribbonAccent", True)  # its icon in the accent, on the ribbon
        # Shift+F5 beside Run's F5, as debuggers stop what F5 starts.
        self.run_all_action = command("Run &all", self.run_all, "runAll",
                                      [QKeySequence("Shift+F5")],
                                      "Run every study, one after another (Shift+F5)")
        self.run_all_action.setIconText("Run all")
        self.stop_action = command("&Stop analysis", self.stop_analysis, "stop",
                                   [QKeySequence("Shift+F5")],
                                   "Stop the analysis that is running (Shift+F5)")
        self.stop_action.setIconText("Stop")
        # Undo and Redo: Ctrl+Y and Ctrl+Shift+Z both redo. They are the window's shortcuts, so a
        # text field or a table's cell editor that has the keyboard undoes its own text first.
        self.undo_action = command("&Undo", self.undo, "undo", [QKeySequence("Ctrl+Z")],
                                   NOTHING_TO_UNDO)
        self.undo_action.setIconText("Undo")
        self.redo_action = command("&Redo", self.redo, "redo",
                                   [QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")],
                                   NOTHING_TO_REDO)
        self.redo_action.setIconText("Redo")
        self.new_study_menu = QMenu("New study", self)
        for kind in runs.KINDS:
            self.new_study_menu.addAction(runs.TYPES[kind]).triggered.connect(
                lambda _checked=False, kind=kind: self.new_study(kind))
        self.new_study_action = self.new_study_menu.menuAction()
        self.new_study_action.setText("New study")
        self.new_study_action.setProperty(ICON, "newStudy")
        self.new_study_action.setProperty("chevronTight", True)  # as the Dynamics mockup has it
        self.new_study_action.setToolTip("Add a study to the project: Static, Modal or Buckling")
        self.duplicate_study_action = command(
            "&Duplicate study", self.duplicate_study, "duplicate",
            tip="Copy the current study, its settings but not its results")
        self.duplicate_study_action.setIconText("Duplicate")
        # Alt+Enter, Windows' key for an item's properties: the study's, which Properties
        # lists. Return is the main Enter key, Enter the number pad's.
        self.study_settings_action = command(
            "Study &settings…", self.edit_study_settings, "settings",
            [QKeySequence("Alt+Return"), QKeySequence("Alt+Enter")],
            "Change what the current study solves, and how finely (Alt+Enter)")
        self.study_settings_action.setIconText("Settings")
        # The app's own settings: Ctrl+, as many apps have it, which Qt gives no key on
        # Windows. On Home, as Office keeps its Options under File (D1, with the group in
        # _build_chrome).
        self.search_action = command("Search commands and model", self.open_search, "search",
                                     [QKeySequence("Ctrl+K")],
                                     "Search the commands and the model (Ctrl+K)")
        self.settings_action = command("Se&ttings…", self.open_settings, "preferences",
                                       [QKeySequence("Ctrl+,")],
                                       "Change how Flexus looks (Ctrl+,)")
        self.settings_action.setIconText("Settings")
        # The Assistant, which the search finds (Ctrl+K); the right card's tab shows it too.
        self.assistant_action = command("Show Assistant", self.show_assistant, "spark",
                                        tip="Show the Assistant panel")
        self.new_conversation_action = command(
            "New conversation", self.new_conversation, "plus",
            tip="Start a new conversation with the Assistant")
        self.quick_start_action = command("&Quick start", lambda: self.show_help("Quick start"),
                                          keys=keys.HelpContents)
        self.units_and_axes_action = command("&Units and axes",
                                             lambda: self.show_help("Units and axes"))
        self.about_action = command("&About Flexus", self.show_about)
        self.help_menu = QMenu("Help", self)
        for action in (self.quick_start_action, self.units_and_axes_action):
            self.help_menu.addAction(action)
        self.help_menu.addSeparator()
        self.help_menu.addAction(self.about_action)
        self.help_action = self.help_menu.menuAction()
        self.help_action.setText("&Help")
        self.help_action.setProperty(ICON, "help")
        # Geometry, Model and Loads: add the parts of the model, and delete them. Each add shows
        # its New form in Properties.
        self.add_actions = {}
        for kind, text, icon, tip in ADDS:
            action = command(text, lambda kind=kind: self.add_part(kind), icon, tip=tip)
            self.add_actions[kind] = action
        self.add_actions["load_case"].setIconText("New case")
        self.generate_action = command(f"{generating.TITLE}…", self.generate_combinations,
                                       "generate", tip=generating.TIP)
        self.generate_action.setIconText("Generate")
        self.combinations_action = command("Combinations table",
                                           lambda: self.open_table("combinations"), "table",
                                           tip="Open the Combinations table")
        self.combinations_action.setIconText("Table")
        # Design: the code that members are checked to, and what the checks need to know of them.
        self.design_action = command("Design code", self.show_design_code, "code",
                                     tip="Choose the design code and its factors")
        self.lengths_action = command("Buckling lengths", None, "lengths", checkable=True,
                                      tip="Show the buckling lengths on the model")
        self.lengths_action.triggered.connect(self.show_lengths)
        self.member_design_action = command(
            "Member design table", lambda: self.open_table(MEMBER_DESIGN), "table",
            tip="Open the Member design table")
        self.member_design_action.setIconText("Table")
        self.grades_action = command(
            "Steel grades", lambda: self.open_table("materials"), "material",
            tip="Open the Materials table, with each material's grade and strength")
        # Model ▸ Tables: a menu of the tables of the model, each of which opens on a tab of the
        # bottom panel.
        self.tables_menu = QMenu("Tables", self)
        for name, spec in SPEC_OF.items():
            self.tables_menu.addAction(spec.title).triggered.connect(
                lambda _checked=False, name=name: self.open_table(name))
        self.tables_action = self.tables_menu.menuAction()
        self.tables_action.setText("Tables")
        self.tables_action.setIconText("Tables")
        self.tables_action.setProperty(ICON, "table")
        self.tables_action.setToolTip("Open a table of the model: "
                                      f"{listed((s.title for s in SPEC_OF.values()), 'or')}")
        self.delete_action = command("&Delete", self.delete_selected, "trash",
                                     tip="Delete what is selected (Del)")
        self.self_weight_action = command("&Self-weight", None, "weight", checkable=True,
                                          tip=WEIGHT_TIP)
        self.self_weight_action.triggered.connect(self.set_self_weight)
        #: The commands that change the model, off while an analysis runs, and Loads ▸ Table with
        #: them.
        self.editing_actions = (*self.add_actions.values(), self.delete_action,
                                self.self_weight_action, self.generate_action,
                                self.combinations_action)
        for action in self.editing_actions:
            action.setProperty("idleTip", action.toolTip())  # what it says while it can be used
        # View: the panels, the layout and the looks.
        self.panel_actions = {}
        for name, title, icon in PANELS:
            action = command(title, None, icon, checkable=True,
                             tip=f"Show or hide the {title.lower()}")
            action.setChecked(True)
            action.toggled.connect(lambda on, name=name: self.show_panel(name, on))
            self.panel_actions[name] = action
        self.reset_layout_action = command("&Reset layout", self.reset_layout, "resetLayout",
                                           tip="Put the panels back as they start")
        self.reset_layout_action.setIconText("Reset")
        self.look_group = QActionGroup(self)
        self.look_actions = {}
        for look in themes.themes():
            action = command(look.label, None, f"look:{look.name}", checkable=True,
                             tip=f"{look.label}: {look.description.lower()}")
            action.triggered.connect(lambda _checked=False, name=look.name:
                                     self.appearance.choose(name))
            self.look_group.addAction(action)
            self.look_actions[look.name] = action
        self.match_action = command("Match Windows", None, "appearance", checkable=True,
                                    tip="Change look whenever Windows switches between light "
                                        "and dark")
        self.match_action.triggered.connect(lambda on: self.appearance.set_match(on))

    # ---- the window's parts -------------------------------------------------------------
    def _build_body(self, viewports):
        self.browser = Card("browser", padding=(4, "selInset"))
        self.browser_panel = BrowserPanel()
        self.browser_panel.selected.connect(self._browser_selected)
        self.browser_panel.deleteRequested.connect(self._browser_delete)
        self.browser_panel.tableRequested.connect(self.open_table)
        self.browser_panel.sectionRequested.connect(self.open_section)
        self.browser_panel.studyChosen.connect(self.choose_study)
        self.browser_panel.studyRenamed.connect(self.rename_study)
        self.browser_panel.studyCommand.connect(self._study_command)
        self.browser_panel.study_menu = self.study_menu
        self.browser_panel.row_menu = self.row_menu
        self.browser_panel.show_add_study(self.new_study_action, self.new_study_menu)
        self.browser_panel.resultChosen.connect(self.show_result)
        self.browser.body.addWidget(self.browser_panel, 1)
        self.browser.installEventFilter(self.browser_panel)  # a press on its padding too
        self.view = ViewTab(viewports)
        self.view.saveRequested.connect(self.save_image)
        self.view.animationRequested.connect(self.save_animation)
        self.view.picked.connect(self._picked)
        self.view.noted.connect(self.status)
        self.addAction(self.view.solid_action)  # Ctrl+L, wherever the window has the keyboard
        self.view.deleteRequested.connect(self.delete_selected)
        self.view.runRequested.connect(lambda: self.run_action.trigger())
        self.view.undoRequested.connect(self.undo)
        self.view.shownChanged.connect(self._view_shown)
        self.view.scaleRequested.connect(self.ask_scale)
        self.view.playingChanged.connect(self._playing_changed)
        self.view.combinationChosen.connect(self.show_combination)
        self.view.loadsChosen.connect(self.show_loads)
        self.viewport_card = Card("viewport", fill="vpBg")
        self.viewport_card.body.addWidget(self.view)
        self.results_panel = ResultsPanel(self.job_list)
        self.results_panel.problems.linked.connect(self.select_problem)
        self.results_panel.tableClosed.connect(self._table_closed)
        self.results_panel.tabs.currentChanged.connect(lambda _index: self._tables_shown())
        self.results_panel.jobs_view.stopRequested.connect(self.stop_analysis)
        self.results_panel.plot.modeRequested.connect(self._show_mode)
        self.results_panel.export_button.clicked.connect(lambda: self._export_shown())
        self.results_panel.tableExportRequested.connect(lambda: self.export_table())
        self.results_panel.tabs.currentChanged.connect(lambda _index: self._sync_export_button())
        self.stepper = Stepper()
        self.stepper.stepped.connect(self._step_to)
        self.stepper.playToggled.connect(self._play_toggled)
        #: Plays through the load cases, combinations or members that the stepper steps through.
        self.turning = Turning(self._play_next, self)
        self.turning.changed.connect(self._playing_changed)
        self.bottom = Card("bottom", strip=True, lead="tlH")
        self.bottom.body.addWidget(self.stepper)
        self.bottom.body.addWidget(self.results_panel, 1)
        self.properties = Card("properties", strip=True)
        self.right_header = RightHeader()
        self.properties_panel = PropertiesPanel()
        self.properties_panel.editRequested.connect(self.edit_study_settings)
        self.properties_panel.sectionRequested.connect(self.open_section)
        self.properties_panel.studyRequested.connect(
            lambda cid: self.new_study("static", StudyLoads("combination", cid)))
        self.properties_panel.combinationRequested.connect(self.show_combination)
        self.properties_panel.actionRequested.connect(self._do)
        self.properties_panel.fieldCommitted.connect(self._field_committed)
        self.properties_panel.addRequested.connect(self.confirm_new)
        self.properties_panel.cancelRequested.connect(self.cancel_new)
        self.properties_panel.reverted.connect(self._field_reverted)
        QApplication.instance().focusChanged.connect(self._focus_changed)
        self.assistant_panel = AssistantPanel(self.assistant, self.right_header)
        self.right_pages = QStackedWidget()
        for page in (self.properties_panel, self.assistant_panel):
            page.setAutoFillBackground(False)
            self.right_pages.addWidget(page)
        self.right_pages.setAutoFillBackground(False)
        self._right_widths = {"properties": PROPERTIES_WIDTH, "assistant": ASSISTANT_WIDTH}
        self._right_tab = "properties"
        self.right_header.tabs.currentChanged.connect(
            lambda index: self.show_right("assistant" if index else "properties"))
        self.properties.body.addWidget(self.right_header)
        self.properties.body.addWidget(self.right_pages, 1)
        self.middle = Splitter(Qt.Orientation.Vertical)
        self.middle.addWidget(self.viewport_card)
        self.middle.addWidget(self.bottom)
        self.middle.setStretchFactor(0, 1)
        self.main = Splitter(Qt.Orientation.Horizontal)
        self.main.addWidget(self.browser)
        self.main.addWidget(self.middle)
        self.main.addWidget(self.properties)
        self.main.setStretchFactor(1, 1)
        self.cards = {"browser": self.browser, "properties": self.properties,
                      "bottom": self.bottom}

    def _build_chrome(self):
        self.search = SearchBox(self._search_data)
        self.search.commandChosen.connect(self._search_command)
        self.search.partChosen.connect(self._search_part)
        self.search.moreChosen.connect(self._search_more)
        self.command_bar = CommandBar(self.run_action, self.stop_action,
                                      undo_action=self.undo_action, redo_action=self.redo_action,
                                      search=self.search)
        self.ribbon = Ribbon(self.command_bar)
        home = self.ribbon.add_page("Home")
        files = home.add_group("File", [self.new_action])
        files.add(self.examples_action, self.examples)
        for action in (self.open_action, self.save_action, self.save_as_action):
            files.add(action)
        home.add_group("Settings", [self.settings_action])  # D1: between File and Help
        home.add_group("Help").add(self.help_action, self.help_menu)
        geometry = self.ribbon.add_page("Geometry")
        geometry.add_group("Add", [self.add_actions["node"], self.add_actions["member"]])
        geometry.add_group("Edit", [self.delete_action])
        model = self.ribbon.add_page("Model")
        model.add_group("Properties", [self.add_actions["section"], self.add_actions["material"]])
        model.add_group("Supports", [self.add_actions["support"]])
        model.add_group("Tables").add(self.tables_action, self.tables_menu)
        loads = self.ribbon.add_page("Loads")
        loads.add_group("Load cases", [self.add_actions["load_case"]])
        loads.add_group("Loads", [self.add_actions["node_load"], self.add_actions["member_load"]])
        loads.add_group("Gravity", [self.self_weight_action])
        loads.add_group("Combinations", [self.add_actions["combination"], self.generate_action,
                                         self.combinations_action])
        checks = self.ribbon.add_page("Design")
        checks.add_group("Code", [self.design_action])
        checks.add_group("Members", [self.lengths_action, self.member_design_action])
        checks.add_group("Materials", [self.grades_action])
        studies = self.ribbon.add_page("Studies")
        group = studies.add_group("Study")
        group.add(self.new_study_action, self.new_study_menu)
        group.add(self.duplicate_study_action)
        group.add(self.study_settings_action)
        studies.add_group("Run", [self.run_action, self.run_all_action])
        results = self.ribbon.add_page("Results")
        # The mockups' Results ribbon, but for what the engine has no data or code for
        # (Utilisation, Reactions, Contours, Probe, Report), which is left out until it works.
        quantities = self.view.quantity_actions
        result = results.add_group("Result", [quantities[rules.DEFLECTED],
                                              quantities[rules.STRESS]])
        result.add(self.view.forces_action, self.view.forces_menu)  # the Forces ▾ of Diagrams
        for show in (rules.MODES, rules.BUCKLING):
            result.add(quantities[show])
        display = results.add_group("Display", [self.view.deformed_action,
                                                self.view.ghost_action, self.view.labels_action])
        display.add(self.view.scale_action, self.view.scale_menu)
        results.add_group("Export", [self.view.capture_action, self.view.animation_action,
                                     self.export_action])
        view = self.ribbon.add_page("View")
        # The cameras turn the 3D view, so they are on only while there is one: not while it
        # loads, nor if it can't start (the tab sees to it).
        view.add_group("Camera", list(self.view.camera_actions.values()))
        view.add_group("Show", [self.view.dimensions_action, self.view.scale_bar_action])
        view.add_group("Panels", [*self.panel_actions.values(), self.reset_layout_action])
        view.add_group("Theme", [*self.look_actions.values(), self.match_action])
        self.command_bar.set_current(0)
        self.status_bar = StatusBar()
        self.units = self.status_bar.add(StatusItem("ruler", UNITS))
        self.units.setToolTip(UNITS_TIP)
        self.units_menu = UnitsMenu(self)
        self.units.clicked.connect(self.open_units_menu)
        self.units_menu.chosen.connect(self.set_units)
        self.units_menu.settingsRequested.connect(lambda: self.open_settings("Units"))
        self.units_menu.closed.connect(lambda: self.units.set_active(False))
        self.selected = self.status_bar.add(StatusItem("cursor"))
        self.table_item = self.status_bar.add(StatusItem("table"))
        self.solved_item = self.status_bar.add(StatusItem("solved"))
        # The agent connected, as the AgentOn mockup has it, and its menu.
        self.agent_item = self.status_bar.add(StatusItem("agent", tone="accent", ink="text"))
        self.agent_menu = AgentMenu(self)
        self.agent_item.clicked.connect(self.open_agent_menu)
        self.agent_menu.disconnectRequested.connect(lambda: self.agent_link.disconnect())
        self.agent_menu.settingsRequested.connect(lambda: self.open_settings("AI agents"))
        self.agent_menu.closed.connect(lambda: self.agent_item.set_active(False))
        self.agent_item.hide()
        # The first problem, as the Main mockup's warning is: its icon in the warning colour,
        # and pressing it opens Problems.
        self.problem_item = self.status_bar.add(StatusItem("warn", tone="warning", link=True))
        self.problem_item.clicked.connect(self.show_problems)
        # A label, not a QStatusBar message: Qt replaces those with the status tip of any
        # menu item the pointer crosses, so "Saved …" would vanish.
        self.message = self.status_bar.add(QLabel())
        self.zoom = self.status_bar.add(StatusItem("zoom", "100%", mono=True), right=True)
        self.zoom.setToolTip("How large the model is drawn. Click to fit it to the window.")
        self.zoom.setAccessibleName("Zoom 100%")
        self.zoom.clicked.connect(self.view.fit)
        self.view.zoomChanged.connect(self._zoom_changed)
        self.selected.hide()
        self.table_item.hide()
        self.solved_item.hide()
        self.problem_item.hide()
        self.root = Root(self.command_bar, self.ribbon, self.main, self.status_bar)
        for card in (self.browser, self.viewport_card, self.bottom, self.properties):
            self.root.cast_shadow(card, card.corners, "cardShadow")
        self.setCentralWidget(self.root)
        # R8.2: after the ribbon, the Browser's buttons, its filter's field while it shows,
        # and its list, one stop, then on as before.
        panel = self.browser_panel
        after = self.ribbon.collapse.nextInFocusChain()
        chain = [self.ribbon.collapse, panel.filter_button, panel.collapse_button, panel.field,
                 panel.tree]
        for first, second in itertools.pairwise(chain):
            QWidget.setTabOrder(first, second)
        if after not in chain:
            QWidget.setTabOrder(panel.tree, after)

    # ---- command search ------------------------------------------------------------------
    def open_search(self):
        """Turn the title bar's search button into the field, with the keyboard (Ctrl+K)."""
        self.search.activate()

    def _search_data(self):
        """What the search looks through, as it opens: (its commands, the Browser's model rows,
        its study rows)."""
        project = self.session.project
        studies = self.studies.studies(project, self.session.study_results)
        return (self._search_commands(), listing.model_rows(project),
                listing.study_rows(studies, self.current_study))

    def _search_commands(self):
        """Every command of the ribbon's pages, and those of the command bar, as
        flexus.app.search.Command records, in the order of the ribbon. A menu's items are
        commands too, where the menu's button is. One that is off says why: Wait for the
        analysis while one runs, else its tip, which is what the button's tip says while it
        is off."""
        found, seen = [], set()

        def plain(text):
            return text.replace("&&", "\0").replace("&", "").replace("\0", "&")

        def add(action, where, icon, parent=None):
            if action in seen or not action.isVisible() or action.isSeparator():
                return
            seen.add(action)
            on = action.isEnabled() and (parent is None or parent.isEnabled())
            tip = action.toolTip() or (parent.toolTip() if parent is not None else "")
            why = "" if on else self._why_off(action, parent)
            keys = action.shortcut().toString() if not action.shortcuts() else (
                action.shortcuts()[0].toString())
            found.append(search_data.Command(action, plain(action.text()),
                                             tip if tip != action.text() else "", where, keys,
                                             icon or icon_of(action) or "", on, why, parent))

        pages = self.ribbon.pages
        for number in range(pages.count()):
            page = pages.widget(number)
            tab = self.command_bar.tabs[number].text()
            for group in page.groups:
                for button in group.buttons:
                    action, menu = button.defaultAction(), button.menu()
                    if action is None:
                        continue
                    if menu is not None and menu.actions():
                        label = plain(action.iconText() or action.text())
                        for item in menu.actions():
                            if item.menu() is None:
                                add(item, f"{tab} ▸ {label}", icon_of(action), action)
                    else:
                        add(action, f"{tab} ▸ {group.title}", None)
        for action in (self.stop_action, self.undo_action, self.redo_action):
            add(action, "Command bar", None)
        for action in (self.assistant_action, self.new_conversation_action):
            add(action, "Assistant", None)
        return found

    def _why_off(self, action, parent=None):
        """Why ``action`` (under the button's action ``parent``, if a menu's item) is off:
        Wait for the analysis while one runs, else the tip of what is off, which is what the
        button's tip says while it is off."""
        if self.jobs.running:
            return WAIT
        tip = action.toolTip() or (parent.toolTip() if parent is not None else "")
        if parent is not None and not parent.isEnabled():
            tip = parent.toolTip() or tip
        return tip or NOT_NOW

    def _search_command(self, command):
        """A command (flexus.app.search.Command, whose key is its QAction, and parent the
        action of the menu button it is under) was chosen in the search: run it, as its
        button does, if it is on now (not as it was when the search opened; a menu's item is
        off when its button is), else say why not."""
        action, parent = command.key, command.parent
        if action.isEnabled() and (parent is None or parent.isEnabled()):
            action.trigger()
        else:
            self.status(self._why_off(action, parent))

    def _search_part(self, row):
        """A part of the model was chosen in the search: as a click on its row in the Browser
        chooses it (the 3D view marks it, Properties shows it), and the row is revealed."""
        if not self.cards["browser"].isVisible():
            self.show_panel("browser", True)
        self.browser_panel.choose(row)
        self.browser_panel.reveal_row(row.key)

    def _search_more(self, query):
        """"N more in the Browser" was chosen: the query goes in the Browser's filter."""
        if not self.cards["browser"].isVisible():
            self.show_panel("browser", True)
        panel = self.browser_panel
        panel.open_filter()
        panel.field.setText(query)
        panel.field.apply_now()

    # ---- the look ------------------------------------------------------------------------
    def apply_look(self, look):
        """Draw the window in ``look``, a flexus.gui.qt.look.Look: the app's style, every
        part of the window and of the dialogs it has open, the 3D view's colours, those of
        the colour scale and background chosen, and the icon. The title bars follow the app's
        palette (TitleBars)."""
        self.look = look
        apply_look(QApplication.instance(), look)
        restyle_all(self, look)  # a dialog open, such as the study's or Settings, too
        pal = self.message.palette()
        pal.setColor(self.message.foregroundRole(), look.color("muted"))
        self.message.setPalette(pal)
        self.view.color_messages(look.color("muted"))  # on the 3D view's card
        self.message.setFont(look.font("fsSm", 400))
        self.view.set_colors(**self._view_colors())
        mark = icons.mark_icon(look.color("accent"), look.color("onAccent"), look.px("markR"))
        self.setWindowIcon(mark)
        QApplication.instance().setWindowIcon(mark)

    def _show_view_colors(self):
        """Draw the 3D view in the colour scale and on the background chosen."""
        self.view.set_colors(**self._view_colors())

    def _view_colors(self):
        """The 3D view's colours: the look's, in the scale and on the background chosen, and
        the dimension lines' and their chips'."""
        look = self.look
        return {**themes.view_colors(look.theme, self.appearance.scale,
                                     self.appearance.background),
                "dimension": look.color("dimInk").name(),
                "dimension_chip": look.color("dimChipBg").name()}

    def open_settings(self, section=None):
        """Open Settings (Home ▸ Settings, Ctrl+,), where the look, the 3D view's colours and
        the units are chosen, and whether agents may work on it, at ``section`` (a name, as
        Units) if given. Always on, while an analysis runs too: a look isn't part of the
        project."""
        self.units_choice.begin()
        self.agent_link.access.begin()
        self.assistant.begin()
        try:
            self.dialogs.settings(self.appearance, self.units_choice, section, self.agent_link,
                                  self.assistant)
        finally:
            self.units_choice.draft = self.units_choice.new
            self.agent_link.access.cancel()

    def open_units_menu(self):
        """Open the status bar's menu of the unit systems, above its item."""
        self.units.set_active(True)
        self.units_menu.open_above(self.units, self.session.project.units)

    def open_agent_menu(self):
        """Open the status bar's menu of the agent connected, above its item."""
        self.agent_item.set_active(True)
        self.agent_menu.open_above(self.agent_item)

    def _show_agent(self):
        """The status bar's item of the agent connected, and its menu."""
        link = self.agent_link
        if not link.connected:
            self.agent_menu.hide()
            self.agent_item.hide()
            return
        words = f"{link.client} connected"
        said = (f"Connected at {link.since} · {link.changes} change"
                f"{'' if link.changes == 1 else 's'}")
        self.agent_item.setText(words)
        self.agent_item.setToolTip(f"{words}. {said}. Click to disconnect it.")
        self.agent_item.setAccessibleName(words)
        self.agent_menu.set_agent(link.client, said)
        self.agent_item.show()

    def set_units(self, choice):
        """Show and type the project in ``choice``, a Units or a system's name, as an edit
        that leaves the project unsaved but its results as they are: units change only what
        is shown. Returns whether it was changed (not while an analysis runs, which would
        otherwise find the project changed under it)."""
        if isinstance(choice, str):
            choice = units.Units.from_json(choice)
        if choice == self.session.project.units:
            return True
        if self._blocked():
            return False

        def change(project):
            project.units = choice

        self.bridge.edit("Change the units", change, f"The project now uses {choice.name}.",
                         drops=(), model=False)
        self.log("project", f"Units changed to {choice.name}.")
        return True

    def _sync_units(self):
        """Have the units item say the units in use, and whether the units shown changed."""
        shown = units.current()
        if shown == self._units_shown:
            return False
        self._units_before, self._units_shown = self._units_shown, shown
        self.units.setText(shown.shorthand)
        length = LENGTH_NAMES.get(shown.label("length"), shown.label("length"))
        force = FORCE_NAMES.get(shown.label("force"), shown.label("force"))
        words = f"{length}, {force}, seconds"
        self.units.setToolTip(f"{shown.name}: lengths in {length}, forces in {force} and time "
                              f"in seconds; moments in {shown.label('moment')} and stresses in "
                              f"{shown.label('stress')}. Z is up. Click to change.")
        self.units.setAccessibleName(f"Units: {shown.shorthand} ({words})")
        return True

    def _restore_show(self):
        """Put View ▸ Show as it was kept, and Lines | Solid: Dimensions off, Scale bar on and
        the members as lines, at first."""
        if self.settings is None:
            return
        setters = {"dimensions": self.view.set_dimensions,
                   "scale_bar": self.view.set_scale_bar, "solid": self.view.set_solid}
        for name, key in SHOW_KEYS.items():
            value = self.settings.value(key)
            if isinstance(value, str):
                value = value.lower() == "true"
            if value is not None:
                setters[name](bool(value))
        for name, action in (("dimensions", self.view.dimensions_action),
                             ("scale_bar", self.view.scale_bar_action)):
            action.toggled.connect(lambda on, name=name: self._keep_show(name, on))
        # The tools' control says so too, not through the action: kept as the tab says.
        self.view.solidChanged.connect(lambda on: self._keep_show("solid", on))

    def _keep_show(self, name, on):
        if self.settings is not None:
            self.settings.setValue(SHOW_KEYS[name], bool(on))

    def _show_choice(self):
        """Tick the look shown, and Match Windows if it is on, on the View tab."""
        self.look_actions[self.appearance.name].setChecked(True)
        self.match_action.setChecked(self.appearance.match)

    def _zoom_changed(self, percent):
        """Say how large the model is drawn, in the status bar, as the mockups' Zoom does."""
        self.zoom.setText(f"{percent}%")
        self.zoom.setAccessibleName(f"Zoom {percent}%")

    def ask_scale(self):
        """Ask for a deformation scale of the person's own (Results ▸ Scale ▸ Other…), a
        number, or Auto, and draw the shape with it."""
        text = self.dialogs.scale(self.view.scale_text)
        if text is not None:
            self.view.set_scale_text(text.strip())

    # ---- the status bar ------------------------------------------------------------------
    def status(self, text):
        """Show ``text`` in the status bar, after its items, until the next message."""
        self.message.setText(text)

    def _update_title(self):
        """The file's name, or a new project's title, and "*" while there are unsaved
        changes, as Qt marks them where "[*]" is."""
        path = self.session.path
        name = path.name if path else self.session.project.title
        # Qt shows "[*][*]" as "[*]", so a name with "[*]" in it isn't taken for the mark.
        self.setWindowTitle(f"{name.replace('[*]', '[*][*]')}[*] — Flexus")
        self.setWindowModified(self.session.dirty)

    def _show_project(self, edit=None):
        """Show the session's project: afresh once it is loaded, with its first study current
        and nothing selected, or after ``edit``, the Event of an edit to it, with the 3D view
        as the person left it, as the Tk window does after an edit, and the selection kept if
        what it names is still there. The studies whose results the edit dropped are out of
        date: all of them for an edit of the model."""
        project = self.session.project
        fresh = edit is None
        changed = self._sync_units()
        self.shown_loads = (StudyLoads() if fresh
                            else rules.still_shown(project, self.shown_loads))
        if changed and not fresh and edit.step == "edit":
            self._show_units()
            return
        if fresh:
            self.studies.loaded()
            self._solved, self._took, self._queue, self._modes = {}, {}, [], {}
            self._combinations = {}
            self.current_study = next(iter(project.studies))
        else:
            if edit.step == "edit":
                self.studies.edited(None if edit.all_studies else edit.edited_studies)
            else:  # undo or redo: what the step left without results is out of date, all if the
                # model changed; what it gave results again is as it was when they were solved,
                # and so is what kept its results, as after an edit of the combinations
                self.studies.edited(None if edit.model else edit.dropped_studies)
                for sid in self.session.study_results if edit.model else edit.restored_studies:
                    self.studies.restored(sid)
            self._prune_solved()
            if self.current_study not in project.studies:
                self.current_study = next(iter(project.studies))
        if changed:
            # An undo or redo that changed the units took the project back too: show it as well
            # as the values in the units it had.
            shown = self.view.show
            self._show_units(refresh=True)
            if shown != rules.MODEL and shown in rules.available(self._displayed()):
                self.view.choose(shown)
            return
        if edit is not None and not edit.model:
            # Studies only: the model and the 3D view stay as they are, and the selection too,
            # unless it names a study that is gone (an undo of Add study, a redo of Delete).
            self.select(self.selection, show=False)
            self._show_studies()
            self._show_results()
            self._update_title()
            self._show_problems()
            self._update_actions()
            return
        shown = self.view.show
        self.browser_panel.show_model(listing.model_rows(project), fresh)
        # The tables first: a row renamed in one is selected by its new key, which the
        # window's selection then takes.
        self._refresh_tables(fresh)
        loads = rules.model_loads(project, self.shown_loads)
        if fresh:
            self.view.show_project(project, loads)
            self.select(None, commit=False)
        else:
            self.view.refresh(project, self._view_results(), loads)
            self.select(self.selection, show=False)
        self._show_studies()
        self._show_results()
        if not fresh and shown != rules.MODEL and shown in rules.available(self._displayed()):
            self.view.choose(shown)  # the study kept its results: the view stays on them
        self._update_title()
        self._run_error = ""  # a project that changed, or a new one, isn't the one refused
        self._show_problems()
        self._update_actions()

    def _prune_solved(self):
        """Let go of the reports of results that no study has now, current or out of date, and
        of the studies that are gone."""
        session, project = self.session, self.session.project
        for sid, solved in list(self._solved.items()):
            stale = session.stale_of(sid)
            kept = (session.results_of(sid) is solved.results
                    or (stale is not None and stale[0] is solved.results))
            if sid not in project.studies or not kept:
                self._solved.pop(sid)
                self._took.pop(sid, None)
        for sid in [sid for sid in self.studies.known() if sid not in project.studies]:
            self.studies.forget(sid)

    def _restate_solved(self):
        """Have each study's report made again in the units now in use, but only when its
        tables or summary are next looked at (a table opened), not on every change of units.
        The current study's results are a new thing to the 3D view, as the report was before."""
        project = self.session.project
        again = {}
        for sid, solved in self._solved.items():
            if sid in project.studies:
                report = replace(project, settings=project.study_settings(project.studies[sid]))
                again[sid] = analysis.Restated(solved.results, report, solved.geometry)
        self._solved, self._one = again, None
        if self.current_study in again:
            self._tokens[self.current_study] = next(self._token_counter)

    def _show_units(self, refresh=False):
        """The units shown changed: show every value in them again, the project, its results,
        the 3D view's words and the tables, with the selection kept. With ``refresh``, the
        project is another one as well (an undo or redo took it back), so the 3D view draws it
        again, and the study card and Browser are made again."""
        project = self.session.project
        self._restate_solved()  # their tables and summary were worked out in the old units
        if self.new_form is not None and self._units_before is not None:
            # what is typed in the open New form says the same in the new units
            form = editing.NewForm(self.new_form.kind, {**self.new_form.texts,
                                                        **self.properties_panel.typed()})
            self.new_form = editing.reunit(form, self._units_before, self._units_shown)
        self.browser_panel.show_model(listing.model_rows(project), False)
        for page in self.table_pages.values():
            page.restate_typed(self._units_before, self._units_shown)
        self._refresh_tables(False)
        if refresh:
            self.view.refresh(project, self._view_results(),
                              rules.model_loads(project, self.shown_loads))
        self.view.units_changed()
        self._show_results()
        self.select(self.selection, show=False)
        if refresh:
            self._show_studies()
        self._update_title()
        self._show_problems()
        self._update_actions()

    def _picked(self, hit):
        """What the 3D view picked, ("node", id) or ("member", id), or None off the model:
        the selection, its rows scrolled into view in the Browser where they show. With Ctrl
        held, it joins the nodes or members already selected, or leaves them if it is one."""
        self.browser_panel.chosen = None
        self.select(self._with_ctrl(hit), reveal=True)

    def _browser_selected(self, selection):
        """What the Browser chose (flexus.app.browser's selection), with Ctrl held joining or
        leaving the nodes or members selected."""
        self.select(self._with_ctrl(selection))

    def _with_ctrl(self, picked):
        """``picked``, a node or member, with Ctrl held: the nodes or members selected already
        with it among them, or without it if it was; else ``picked``. One left is the
        selection by itself, none is nothing; several are ("many", (selections...))."""
        if (picked is None or picked[0] not in ("node", "member") or self.selection is None
                or not QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier):
            return picked
        held = (list(self.selection[1]) if self.selection[0] == "many"
                else [self.selection])
        if any(item[0] != picked[0] for item in held):
            return picked
        held = [item for item in held if item != picked] if picked in held else [*held, picked]
        return None if not held else held[0] if len(held) == 1 else ("many", tuple(held))

    def _commit_field(self, again_ok=False):
        """Commit what the keyboard's field in Properties holds, as Return would, before
        anything else acts: whether the command may go on. If the field was refused, its text
        stays, with the reason in place, and the command does not run. For a change of the
        selection, a value that was refused already is let go (``again_ok``): the second
        move on is the person's answer to the reason."""
        for page in self.table_pages.values():
            if not page.commit(again_ok):
                return False
        return self.properties_panel.commit_focused(again_ok)

    def select(self, selection, reveal=False, commit=True, show=True):
        """Make ``selection`` (flexus.app.browser's) the window's, or with None, clear it
        (R3.5): the 3D view marks it, unless it marks it already, as after its own pick or an
        edit's redraw; Properties heads it; the status bar counts it; and the Browser draws
        its rows selected, and with ``reveal`` scrolls the first that shows into view. What
        is no longer in the project is nothing. The model is shown with the loads selected
        (_show_selected_loads), but not with ``show`` false, as when an edit's redraw selects
        again what was selected."""
        project = self.session.project
        if commit and selection != self.selection and not self._commit_field(again_ok=True):
            # What is typed was refused: it stays where it is, and so does the selection.
            self._mark(listing.highlight_of(self.selection, project))
            self.browser_panel.show_selection(self.selection, False)
            return
        project = self.session.project  # the commit may have changed it
        if not listing.exists(selection, project):
            selection = None
        again = selection == self.selection
        if not again:
            self.pending_shape = self._table_rows = None
            if self.view.show == rules.DESIGN and not self._playing_on:
                self.turning.stop()  # which plays through others
        self.selection = selection
        if show and selection is not None:
            self._show_selected_loads()
        self._mark((self._union_mark(selection) if again else None)
                   or listing.highlight_of(selection, project))
        if show and selection == DESIGN_CODE:
            self.view.choose(rules.DESIGN)
        if self.view.show == rules.DESIGN:
            self._show_stepper()
        self._show_properties()
        words = listing.selected_text(selection, project)
        self.selected.setVisible(bool(words))
        self.selected.setText(words)
        self.browser_panel.show_selection(selection, reveal)
        self._show_plot()
        self._sync_tables()

    def _mark(self, mark):
        """Have the 3D view mark ``mark``, ("node", id), ("member", id) or ("members", ids), or
        with None nothing, unless it does already. Over the design data it shows the buckling
        lengths of the members marked where they are what is selected, not a section that they
        have, or a load on one."""
        lengths = self.selection is not None and self.selection[0] in ("member", "many")
        members = mark is not None and mark[0] in ("member", "members")
        if mark != self.view.selection or (members and lengths != self.view.shows_lengths):
            self.view.highlight(*(mark or (None, None)), lengths=lengths)

    # ---- the design code and the members' buckling lengths -------------------------------
    def show_design_code(self):
        """Select the project's design code (Design ▸ Design code), which Properties then lists,
        with what is missing before the members can be checked to it; the 3D view shows which
        members those are."""
        self.show_panel("properties", True)
        self.show_right("properties")
        self.select(DESIGN_CODE, reveal=True)

    def show_lengths(self, on):
        """Show how long the members are when they buckle on the model (Design ▸ Buckling
        lengths): those of the members selected, or with none, which have one to look at. Or with
        ``on`` false, show the model with its loads again. From the design code, it goes to the
        first member to look at, if there is one. A length being typed goes in first: if it is
        refused, it stays, and so does what is shown."""
        if not self._commit_field():
            pass
        elif not on:
            self.view.choose(rules.MODEL)
        else:
            if self.selection == DESIGN_CODE:
                members = designview.steps(self.session.project)
                self.select(("member", members[0]) if members else None, reveal=True)
            self.view.choose(rules.DESIGN)
        self._show_stepper()  # which has the button say what is shown

    def _to_look_at(self):
        """The members that the stepper steps through over the design data, by number, and the
        place among them, from 0, of the one selected, or None."""
        members = designview.steps(self.session.project)
        kind, key = self.selection or (None, None)
        return members, members.index(key) if kind == "member" and key in members else None

    def _do(self, action):
        """Do what a link in Properties stands for (flexus.app.doclines.Action): select what it
        names, generate combinations, take the buckling lengths that a study found for the
        members selected, or type a material's strengths in place of its grade's."""
        if action.do == "select":
            self.select(action.of, reveal=True)
        elif action.do == "generate":
            self.generate_combinations()
        elif not self._blocked():
            project = self.session.project
            try:
                if action.do == "study_lengths":
                    self._take_lengths(self._members_selected(), action.of)
                else:
                    self._edit(editing.strengths_edit(project, self.selection[1], action.do))
            except ValueError as exc:
                self.status(str(exc))

    def _members_selected(self):
        """The members selected, by number."""
        if self.selection is None:
            return ()
        kind, key = self.selection
        return tuple(k for what, k in (key if kind == "many" else [self.selection])
                     if what == "member")

    def _study_lengths_for_rows(self):
        """Give the members whose rows are selected in the Member design table the lengths that the
        buckling study found, or say why there are none."""
        if self._blocked():
            return
        try:
            self._take_lengths(self.table_pages[MEMBER_DESIGN].selected_keys())
        except ValueError as exc:
            self.status(str(exc))

    def _show_study_to_take(self):
        """Have the Member design table offer the buckling study's lengths, if one has some."""
        page = self.table_pages.get(MEMBER_DESIGN)
        if page is not None:
            page.show_study(studylengths.missing(self.session.project,
                                                 self.session.study_results))

    def _take_lengths(self, members, axes=AXES):
        """Give ``members`` the buckling lengths about ``axes`` that the project's buckling study
        found, in one edit. Raises ValueError, which says why, if there is none to take."""
        project = self.session.project
        found, why = studylengths.nearest(project, self.session.study_results)
        if found is None:
            raise ValueError(why)
        self._edit(studylengths.take(found, members, axes))

    # ---- the loads that the model is shown with -----------------------------------------
    def show_loads(self, loads):
        """Show the model with ``loads``, a StudyLoads, everywhere: those of all the load cases,
        of one, which is the current one from then on, or of a combination. The card over the
        model, the stepper and what is selected choose them here. A 3D view of a result turns to
        the model, as a study's row turns it to the study's result, if there are others to
        choose, and one of the design data does whether there are or not."""
        self.turning.stop()
        if self._show_loads(loads) and (rules.several_loads(self.session.project)
                                        or self.view.show == rules.DESIGN):
            self.view.choose(rules.MODEL)

    def _show_loads(self, loads):
        """What show_loads does but for the view, and each step while they play. A load case or
        combination that is selected gives way to the one shown, so that Properties, the Browser
        and the card agree. Returns whether they are shown: not if what is being typed was
        refused, which stays, and so do the loads."""
        if not self._commit_field(again_ok=True):
            self._show_model_loads()
            return False
        self._set_loads(loads)
        if self.selection is not None and self.selection[0] in ("load_case", "combination"):
            shown = (("combination", loads.key) if loads.what == "combination"
                     else ("load_case", self.session.project.current_case))
            if shown != self.selection:
                if self.new_form is not None:
                    self._form_for = shown  # which stays open while other loads are looked at
                self.select(shown, reveal=True, commit=False, show=False)
        return True

    def _show_selected_loads(self):
        """Show the model with the load case or combination that was just selected; or if it is
        shown without the load selected, with that load's load case, which over a result shows
        once the model does."""
        kind, key = self.selection
        if kind in ("load_case", "combination"):
            self.show_loads(StudyLoads("case" if kind == "load_case" else kind, key))
        elif kind in listing.LOAD_KINDS and key[0] not in self.session.project.load_sets(
                self.shown_loads)[0].factors:
            if self.view.loads_offered is not None:
                self.turning.stop()  # which plays through others
            self._set_loads(StudyLoads("case", key[0]))

    def _set_loads(self, loads):
        self.shown_loads = loads
        if loads.what == "case" and loads.key != self.session.project.current_case:
            self.session.choose_case(loads.key)  # which is told, and shows them (_case_chosen)
        else:
            self._show_model_loads()

    def _case_chosen(self):
        """Another load case is the current one, which new loads go into."""
        self.browser_panel.show_current_case(self.session.project)
        self._show_model_loads()

    def _show_model_loads(self):
        """Show which loads the model is shown with: on the card over it and in its arrows, in
        the tables of loads, and on the stepper."""
        project = self.session.project
        self.shown_loads = rules.still_shown(project, self.shown_loads)
        self.view.show_loads(rules.model_loads(project, self.shown_loads))
        self._refresh_tables(loads_only=True)
        self._show_stepper()

    def _show_properties(self):
        """List in Properties what the selection is, what the current study's results say of
        it at the step the 3D view shows, and the current study, its fields editable unless an
        analysis runs; or the New form being filled in, until something else is selected."""
        self._show_study_to_take()
        project = self.session.project
        editable = not self.jobs.running
        if self.new_form is not None and (self._form_for != self.selection or not editable):
            self.new_form = None  # something else was picked, or an analysis began
        if self.new_form is not None:
            self._show_form()
            return
        studies = self.studies.studies(project, self.session.study_results)
        pending = (self.pending_shape[1] if self.pending_shape
                   and self.pending_shape[0] == self.selection else None)
        shown, stale = self._shown()
        out_of_date = {sid: pair[0] for sid in project.studies
                       if self.session.results_of(sid) is None
                       and (pair := self.session.stale_of(sid)) is not None}
        results = {**self.session.study_results, **out_of_date}
        if shown is not None:
            results[self.current_study] = shown  # of an envelope, the combination shown
        doc = inspector.build(self.selection, project, results, studies,
                              self.current_study, self.view.modes, editable, pending, stale,
                              frozenset(out_of_date), self.session.study_results,
                              self.view.show == rules.DESIGN)
        self.properties_panel.show_doc(doc, self.selection)

    def _show_form(self):
        """List the New form in Properties, for the project as it is now: an undo leaves the form
        open, and may change what it asks for. What is typed in it stays."""
        project, panel = self.session.project, self.properties_panel
        form = editing.refit(self.new_form, project)
        doc = inspector.build_new(form, project)
        if self.new_form is self._form_shown and doc != panel.body.doc:
            form = editing.NewForm(form.kind, {**form.texts, **panel.typed()})
            doc = inspector.build_new(form, project)
        self.new_form = self._form_shown = form
        panel.show_doc(doc, self.selection)

    # ---- editing ------------------------------------------------------------------------
    def _blocked(self):
        """Whether editing must wait, for an analysis that runs: say so in the status bar."""
        if self.jobs.running:
            self.status(WAIT)
            return True
        return False

    def _edit(self, edit):
        """Make ``edit`` (flexus.app.tables.Edit) through the bridge, which says its message
        in the status bar, and write it in the Log. Returns what it changed or added (its
        key); a refusal (ValueError) goes on to the caller, and nothing changes."""
        result = self.bridge.edit(edit.label, edit.change, edit.message)
        self.log("project", edit.message)
        return result

    def undo(self, steps=1):
        """Take back the last ``steps`` edits in one go (Ctrl+Z), and show the project as it
        was, with the results solved for it. Does nothing, but says so in the status bar, while
        an analysis runs; or if there is nothing to undo. Returns whether it undid."""
        return self._step_history(self.session.can_undo and steps <= self.session.undo_steps,
                                  self.bridge.undo, steps)

    def redo(self, steps=1):
        """Make the last ``steps`` edits that were undone again (Ctrl+Y, Ctrl+Shift+Z)."""
        return self._step_history(self.session.can_redo and steps <= self.session.redo_steps,
                                  self.bridge.redo, steps)

    def _step_history(self, possible, step, steps):
        if self._blocked() or not possible or steps < 1:
            return False
        step(steps)
        return True

    def _update_history(self):
        """Turn Undo and Redo on or off, and have their tips say what they would do."""
        session = self.session
        for action, label, word, keys in ((self.undo_action, session.undo_label, "Undo",
                                           "Ctrl+Z"),
                                          (self.redo_action, session.redo_label, "Redo",
                                           "Ctrl+Y")):
            ready = (session.can_undo if action is self.undo_action else session.can_redo)
            action.setEnabled(ready)
            if ready:
                action.setToolTip(f"{word} {label} ({keys})" if label else f"{word} ({keys})")
            else:
                action.setToolTip(NOTHING_TO_UNDO if action is self.undo_action
                                  else NOTHING_TO_REDO)

    def _field_committed(self, key, text):
        """A field of Properties was committed with ``text``: edit what is selected, one edit
        for all of them if there are several. A New form's fields only say what they hold. A
        refusal is shown in place, under the field, and changes nothing."""
        panel = self.properties_panel
        if self.new_form is not None:
            self._form_changed(key, text)
            return
        if self._blocked() or self._shape_field(key, text):
            return
        try:
            self._change(key, text)
        except ValueError as exc:
            panel.show_error(key, str(exc))
        else:
            panel.clear_error(key)

    def _change(self, key, text):
        """Give the field ``key`` of what is selected the value ``text``, in one edit, or in none
        if it has it. A section or material given another name stays selected, and so does a
        load moved to another load case. Raises ValueError, which says why, if it is refused,
        with everything as it was."""
        selection, project = self.selection, self.session.project
        edit = editing.commit(project, selection, key, text)
        if edit is None:
            return
        followed = editing.followed(project, selection, key, text)
        rows = self._table_rows
        if followed != selection:  # before the edit, whose redraw shows what is selected
            self.selection, self._table_rows = followed, None
        try:
            self._edit(edit)
        except ValueError:
            self.selection, self._table_rows = selection, rows
            raise
        if followed != selection:
            self.select(followed, commit=False)

    def _shape_field(self, key, text):
        """A field of a selected section while its shape changes: choosing another shape
        shows that shape's sizes, empty, and the shape is changed, as one edit, once the
        required sizes are typed; choosing the shape it has goes back. Whether ``key`` was
        taken as that."""
        selection, panel = self.selection, self.properties_panel
        if selection is None or selection[0] != "section" or not key.startswith("sections."):
            return False
        project = self.session.project
        current = project.sections[selection[1]].shape
        pending = self.pending_shape[1] if self.pending_shape else None
        if self.pending_shape and self.pending_shape[0] != selection:
            pending = None
        if key == "sections.shape":
            panel.clear_error()
            self.pending_shape = None if text == current else (selection, text)
            if self.pending_shape or pending:
                self._show_properties()
            if self.pending_shape:
                first = editing.shape_sizes(text)[0][0]
                panel.field(f"sections.{first}").setFocus(Qt.FocusReason.TabFocusReason)
            return True
        if pending is None or key == "sections.name":
            return False
        sizes = editing.shape_sizes(pending)
        typed = panel.typed()
        texts = {size: typed.get(size, "") for size, *_ in sizes}
        if any(required and not texts[size] for size, _l, _u, required in sizes):
            for size in texts:  # the sizes are not all there yet: what is typed stays
                box = panel.field(f"sections.{size}")
                if box is not None:
                    box.kept = True
            return True
        self.pending_shape = None
        try:
            edit = editing.commit_shape(project, selection, pending, texts)
            if edit is None:
                self._show_properties()
                return True
            self._edit(edit)
        except ValueError as exc:
            self.pending_shape = (selection, pending)
            panel.show_error(key, str(exc))
        return True

    def _field_reverted(self, key):
        """Escape put a field's value back: a shape waiting for its sizes is given up."""
        if self.pending_shape and key.startswith("sections."):
            self.pending_shape = None
            self._show_properties()

    def _focus_changed(self, _old, now):
        """The keyboard left Properties for another part of the window: a shape waiting for
        its sizes is given up, with no edit."""
        panel = self.properties_panel
        if (self.pending_shape and isinstance(now, QWidget) and now is not panel
                and not panel.body.dropping and not panel.isAncestorOf(now)
                and not isinstance(now.window(), QMenu)):
            self.pending_shape = None
            self._show_properties()

    def add_part(self, kind, at=None):
        """Show the New form for a part of ``kind`` (flexus.app.editing.FORM_KINDS) in
        Properties: its fields filled in from what is selected, or from the selection ``at``,
        with Add and Cancel."""
        if self._blocked() or not self._commit_field():
            return
        self.show_right("properties")  # where the New form is
        self.pending_shape = None
        self.new_form = editing.new_form(kind, self.session.project, at or self.selection)
        self._form_for = self.selection
        self._show_properties()
        panel = self.properties_panel
        first = next(iter(panel.body.fields.values()), None)
        if first is not None:
            first.setFocus(Qt.FocusReason.OtherFocusReason)

    def _form_changed(self, key, text):
        """A choice or tick of the New form changed: the fields typed so far kept, the form
        filled in from the choice, as a kind of support holds what it says."""
        typed = self.properties_panel.typed()
        form = editing.NewForm(self.new_form.kind, {**self.new_form.texts, **typed})
        if key.partition(".")[2] not in typed:  # a choice; what a tick says is there already
            form = editing.refill(form, self.session.project, key, text)
        self.new_form = form
        self._show_properties()

    def open_section(self, name=None):
        """Open the Section dialog (flexus.gui.qt.sectiondialog), to add a section, or with
        ``name``, to edit that one: whatever opened it, its Add or Update is one edit of the
        session, refused for the reasons a typed edit is. Returns whether it was made."""
        if self._blocked() or not self._commit_field():
            return False
        definition = None
        if name is not None:
            definition = self.session.project.sections.get(name)
            if definition is None:
                return False
        return self.dialogs.section(name, definition,
                                    lambda new, made: self._commit_section(name, new, made))

    def _commit_section(self, old, name, definition):
        """Add the section ``definition`` as ``name``, or update the one named ``old``; why
        that was refused, or None. A section added is selected, and one renamed stays
        selected."""
        if self._blocked():
            return WAIT
        before = self.selection
        followed = old is not None and before == ("section", old)
        try:
            edit = sectioncalc.edit(self.session.project, old, name, definition)
            if edit is None:
                return None
            if followed:  # the selection follows the new name, before the redraw
                self.selection = ("section", name.strip())
            made = self._edit(edit)
        except ValueError as exc:
            self.selection = before
            return editing.new_message(str(exc))
        if old is None or followed:
            self.select(("section", made), commit=False)
        return None

    def confirm_new(self):
        """Add the part the New form says (its Add, or Return in one of its fields), as one edit,
        and select it. A field that can't be read, or that the project refuses, shows the
        reason under it, or over the form where it is about the part as a whole."""
        form = self.new_form
        if form is None or self._blocked():
            return
        panel = self.properties_panel
        form = editing.NewForm(form.kind, {**form.texts, **panel.typed()})
        self.new_form = form
        project = self.session.project
        try:
            edit = editing.add(project, form)
            self.new_form = None
            key = self._edit(edit)
        except ValueError as exc:
            self.new_form = self._form_shown = form
            message = editing.new_message(str(exc))
            field = editing.locate_error(form, project, str(exc))
            panel.show_error(f"{form.spec.name}.{field}" if field else "", message)
            return
        self.select(editing.selection_of(form.kind, key))

    def cancel_new(self):
        """Leave the New form without adding, with what was selected before selected still."""
        if self.new_form is not None:
            self.new_form = None
            self._show_properties()

    def delete_selected(self, row=None, rows=None):
        """Delete what is selected (Geometry ▸ Delete, or Delete in the 3D view or the
        Browser), after asking, as one edit: with it a node's members, support and load.
        ``row`` is the Browser's row it was chosen in, which narrows it to a support or a
        load. ``rows`` is (a table's name, the keys of its rows) for the rows selected in
        one of the model's tables, which are deleted whatever else is selected. Returns
        whether it was deleted."""
        if self._blocked() or not self._commit_field():
            return False
        if row is None:
            chosen = self.browser_panel.chosen
            row = chosen[0] if chosen is not None and chosen[1] == self.selection else None
        if rows is not None:
            deletion = editing.deletion_of(self.session.project, *rows) if rows[1] else None
        else:
            deletion = editing.deletion(self.session.project, self.selection, row)
        if deletion is None:
            self.status(NOTHING_TO_DELETE)
            return False
        if deletion.refusal:  # members use it: nothing to ask
            self.status(deletion.refusal)
            return False
        if deletion.question and not self.dialogs.confirm(deletion.title, deletion.question):
            return False
        try:
            self._edit(deletion.edit)
        except ValueError as exc:
            self.dialogs.info(deletion.title, str(exc))
            return False
        return True

    def _browser_delete(self, row):
        """Delete was pressed in the Browser on ``row`` of the model, or with the keyboard on no
        row, for what is selected."""
        if row is None:
            self.delete_selected()
            return
        selection = listing.row_selection(row)
        if (self.selection is not None and self.selection[0] == "many"
                and selection in self.selection[1]):
            self.delete_selected()  # the row is one of several selected: they all go
            return
        if selection != self.selection:
            self.select(selection)
            if self.selection != selection:
                return  # what is typed in Properties was refused, and stays
        self.delete_selected(row.key)

    def row_menu(self, row):
        """The commands of the context menu of ``row``, one of the Browser's model rows (D13),
        in order: (label, what it does) for each, or (label, commands) for a menu under it.
        Most rows have none."""
        def new(kind, add=self.add_part):
            return f"{editing.FORM_TITLES[kind]}…", lambda: add(kind)

        def study(what, key):
            return inspector.STUDY_OF_IT, lambda: self.new_study("static", StudyLoads(what, key))

        delete = "Delete", lambda: self._browser_delete(row)
        part, key = row.key[0], row.key[-1]
        if part == "part" and key == "Sections":
            return [new("section", lambda _kind: self.open_section())]
        if part == "section":
            return [("Edit section…", lambda: self.open_section(key))]
        if part == "part" and key == "Loads":
            return [new("load_case"), new("node_load"), new("member_load")]
        if part == "case":
            return [*(new(kind, lambda kind: self._add_load_to(key, kind))
                      for kind in ("node_load", "member_load")), study("case", key), delete]
        load = listing.row_selection(row)
        if load is not None and load[0] in listing.LOAD_KINDS and listing.by_case(
                self.session.project):
            others = [(case.name, lambda name=case.name: self._move_load(load, name))
                      for lid, case in self.session.project.load_cases.items() if lid != key[0]]
            return [*([("Move to", others)] if others else []), delete]
        if part == "combinations" or (part == "part" and key == "Combinations"):
            return [new("combination"), ("Generate…", self.generate_combinations),
                    ("Open the table", lambda: self.open_table("combinations"))]
        if part == "combination":
            return [study("combination", key), delete]
        if part == "part" and key == "Design":
            return [("Open the table", lambda: self.open_table(MEMBER_DESIGN))]
        return []

    def _add_load_to(self, lid, kind):
        """Show the New form of a load of ``kind`` in load case ``lid``, which becomes the
        current one: on the node or member that was selected, as the ribbon's."""
        at = self.selection
        self.select(("load_case", lid))
        if self.selection == ("load_case", lid):  # else what is typed was refused, and stays
            self.add_part(kind, at)

    def _move_load(self, load, name):
        """Move ``load``, one of the Browser's, to the load case called ``name``, and select it
        there. The status bar says why if it can't go there, as where one is already."""
        self.select(load)
        if self.selection != load:
            return  # what is typed in Properties was refused, and stays
        try:
            self._change(f"{editing.KIND_SPEC[load[0]]}.case", name)
        except ValueError as exc:
            self.status(str(exc))

    def set_self_weight(self, on):
        """Include the members' own weight in the analysis, or not (Loads ▸ Self-weight): an
        edit of the model."""
        if self._blocked() or not self._commit_field():
            self._update_actions()
            return
        on = bool(on)
        if on != self.session.project.self_weight:
            self.bridge.edit("Change the self-weight",
                             lambda project: setattr(project, "self_weight", on),
                             "Self-weight included." if on else "Self-weight not included.")
        self._update_actions()

    def _weight_tip(self):
        """What Self-weight's tip says: with several load cases, which of them it is in too."""
        cases = self.session.project.load_cases.values()
        having = [case.name for case in cases if case.self_weight]
        return f"{WEIGHT_TIP}. In {listed(having)}." if having and len(cases) > 1 else WEIGHT_TIP

    def generate_combinations(self):
        """Ask which of the combinations that a design code makes of the load cases to add
        (Loads ▸ Generate), and put them in the place of those generated before, as one edit.
        Returns whether it was made."""
        if self._blocked() or not self._commit_field():
            return False
        project = self.session.project
        answer = self.dialogs.generate(project)
        if answer is None:
            return False
        self._edit(input_tables.Edit(
            generating.LABEL, lambda project: generating.apply(project, answer),
            generating.added_message(len(answer.combinations), project)))
        return True

    # ---- the bottom panel's Plot, Problems and Log ----------------------------------------
    # ---- the tables of the model ----------------------------------------------------------
    def open_table(self, name):
        """Open the table ``name`` ("nodes", "members", ... as flexus.app.tables.SPECS name
        them) on a tab of the bottom panel, or if it is open, show it. A panel lower than the
        mockup's is raised to its height."""
        spec = SPEC_OF[name]
        page = self.table_pages.get(name)
        if page is None:
            kind = DesignPage if name == MEMBER_DESIGN else TablePage
            page = kind(spec, lambda: self.session.project, self._table_edit)
            page.set_editable(not self.jobs.running)
            page.rowsSelected.connect(lambda keys, name=name: self._table_selected(name, keys))
            if name in FORM_OF:
                page.addRequested.connect(
                    self.open_section if name == "sections"
                    else lambda name=name: self.add_part(FORM_OF[name]))
            if name == MEMBER_DESIGN:
                page.studyRequested.connect(self._study_lengths_for_rows)
            page.deleteRequested.connect(lambda name=name: self.delete_table_rows(name))
            page.generateRequested.connect(self.generate_combinations)
            page.refused.connect(self._table_refused)
            page.pasted.connect(lambda keys, name=name: self._table_pasted(name, keys))
            page.editTried.connect(lambda: self.status(WAIT))
            page.countChanged.connect(self._tables_shown)
            page.exportRequested.connect(lambda: self.export_table())
            page.filterChanged.connect(lambda page=page: page.select_keys(
                self._table_keys(page.spec), scroll=False))
            self.table_pages[name] = page
            page.refresh(case=self._case_held())
            page.select_keys(self._table_keys(spec), scroll=True)
            self._show_study_to_take()
        if not self.cards["bottom"].isVisible():
            self.show_panel("bottom", True)  # View hid it
        self.results_panel.open_model_table(page)
        self._raise_bottom()
        self._tables_shown()
        return page

    def _raise_bottom(self):
        """Raise the bottom panel to the height the Tables mockup gives it (its increment
        strip, tabs, and a table of 9 rows with its strip and last line), if it is lower,
        but never above half the window's height."""
        if self.results_panel.tabs.maximised or self.bottom.isHidden():
            return
        look = self.look
        grid = (look.px("tbStripH") + look.px("tbHeadH") + 9 * look.px("tbRowH")
                + look.px("tbFootH"))
        wanted = round(2 * look.px("cardBw") + look.px("tlH") + look.px("ptabH") + grid)
        wanted = min(wanted, self.height() // 2)
        view, bottom = self.middle.sizes()
        if bottom < wanted:
            self.middle.setSizes([view + bottom - wanted, wanted])

    def _table_edit(self, edit):
        """A table made ``edit``: through the window's edit, unless an analysis runs."""
        if self._blocked():
            return BLOCKED
        return self._edit(edit)

    def _table_refused(self, message):
        """A table says why it changed nothing, as a paste does: in the status bar and the
        Log, since it may name a cell that is not on screen."""
        self.status(message)
        self.log("project", message)

    def _table_pasted(self, name, keys):
        """A paste wrote the rows ``keys`` of the table ``name``: they are selected."""
        page = self.table_pages.get(name)
        if page is not None and keys:
            page.select_keys(keys)
            self._table_selected(name, page.selected_keys())

    def _refresh_tables(self, fresh=False, loads_only=False):
        """The model changed, or the units, or the project: every open table catches up. Or with
        ``loads_only``, what loads the model is shown with, which the tables of loads follow."""
        for page in self.table_pages.values():
            if not loads_only or isinstance(page.spec, input_tables.LoadsSpec):
                other = page.refresh(fresh, self._case_held())
                if loads_only and other:
                    page.select_keys(self._table_keys(page.spec))

    def _case_held(self):
        """The id of the load case whose loads alone the tables of loads hold: the current one,
        while the model is shown with it; or None, for every load case's."""
        return self.shown_loads.key if self.shown_loads.what == "case" else None

    def _table_closed(self, title):
        for name, page in list(self.table_pages.items()):
            if page.spec.title == title:
                del self.table_pages[name]
        self._tables_shown()

    def _tables_shown(self):
        """The table on the tab shown, if one is: its Browser row highlighted, and its rows
        counted in the status bar; else neither."""
        title = self.results_panel.current_model_title()
        name = next((n for n, p in self.table_pages.items() if p.spec.title == title), None)
        self.browser_panel.show_table_source(name, self._case_held())
        if name is None:
            self.table_item.hide()
            return
        rows = self.table_pages[name].rows
        self.table_item.setText(f"{title}: {rows} row{'s' if rows != 1 else ''}")
        self.table_item.show()

    def _table_keys(self, spec):
        """The keys of the rows of the table ``spec`` that the selection stands for: those the
        person selected there, if they made it, or else the row of what is selected, or of a
        node or member selected, its loads in every load case."""
        if self._table_rows is not None and self._table_rows[0] == spec.name:
            return self._table_rows[1]
        if self.selection is None:
            return []
        kind, key = self.selection
        items = list(key) if kind == "many" else [self.selection]
        if not isinstance(spec, input_tables.LoadsSpec):
            row = NAMED_ROWS.get(spec.name, spec.selects)
            return [value for what, value in items if what == row]
        part, keys = spec.selects, []
        for what, value in items:
            if what == f"{part}_load":
                keys.append(value)
            elif what == part:
                keys += [(lid, value) for lid in self.session.project.loads_on(part, value)]
        return keys

    def _union_page(self, selection):
        """The table of sections or materials with several rows selected, the first of which
        is the ``selection``, which stands for them all (the 3D view marks their users), or
        None."""
        if selection is None or selection[0] not in ("section", "material"):
            return None
        page = self.table_pages.get("sections" if selection[0] == "section" else "materials")
        keys = page.selected_keys() if page is not None else []
        return page if len(keys) > 1 and keys[0] == selection[1] else None

    def _union_mark(self, selection):
        """What the 3D view marks for ``selection``, if a table has several sections or
        materials selected under it: the members that use any of them. Else None."""
        page = self._union_page(selection)
        if page is None:
            return None
        mark = page.spec.selection(self.session.project, page.selected_keys()).highlight
        return mark if mark[0] is not None else None

    def _sync_tables(self):
        """Select the rows of each open table that the selection stands for, scrolling to
        the first, but not in the table the person is selecting them in."""
        for name, page in self.table_pages.items():
            if name != self._table_origin:
                page.select_keys(self._table_keys(page.spec))

    def _table_selected(self, name, keys):
        """The person selected the rows ``keys`` of the table ``name``: they become the
        selection (a node, a member, a load, and of NAMED_ROWS the first; several nodes or
        members as ``many``, and several loads as those they are on), which the 3D view marks,
        Properties lists and the status bar counts."""
        spec = SPEC_OF[name]
        loads = isinstance(spec, input_tables.LoadsSpec)
        if not keys:
            selection = None
        elif name in NAMED_ROWS:
            selection = (NAMED_ROWS[name], keys[0])
        elif loads and len(keys) == 1:
            selection = (f"{spec.selects}_load", keys[0])
        else:
            numbers = dict.fromkeys(number for _lid, number in keys) if loads else keys
            items = tuple((spec.selects, number) for number in numbers)
            selection = items[0] if len(items) == 1 else ("many", items)
        self._table_origin = name
        try:
            self.select(selection)
        finally:
            self._table_origin = None
        if self.selection == selection:
            self._table_rows = (name, keys)
        if len(keys) > 1 and spec.name in ("sections", "materials"):
            # Every row selected marks the members that use any of them.
            mark = spec.selection(self.session.project, keys).highlight
            if mark[0] is not None:
                self._mark(mark)

    def delete_table_rows(self, name):
        """Delete the rows selected in the table ``name`` (its Delete button, or the Delete
        key), after asking, as one edit."""
        keys = self.table_pages[name].selected_keys()
        why = "Select a row in the table to delete it."
        if name == MEMBER_DESIGN:  # whose rows stay: it is what was typed that goes
            why = NOTHING_TYPED if keys else "Select the members in the table first."
            keys = [key for key in keys if key in self.session.project.member_design]
        if not keys and not self._blocked():
            self.status(why)
            return False
        return self.delete_selected(rows=(name, keys))

    def _show_plot(self):
        """Show what the Plot tab plots now: the selected member's forces for a static study,
        or the modes of a modal or buckling one with the stepper's mode current. The figure is
        drawn only while the tab shows (PlotCanvas), so this is cheap otherwise."""
        plot = plots.plot_for(self.session.project, self._displayed(), listing.base(self.selection),
                              self.view.show, self._kind(), self.view.modes, loads=self._loads())
        panel = self.results_panel
        panel.plot.show_plot(plot, self._shown()[1])
        self._sync_export_button()

    def _results_stem(self, words):
        """The name to suggest for a file of the results shown, which ``words`` say: with the
        combination, if one of an envelope is shown."""
        loads = self._loads()
        if loads.place is not None:
            words = f"{words} {loads.shown}"
        return f"{file_stem(self.session.project.title)} {file_stem(words)}"

    def _on_table(self):
        """The title of the table on the tab shown, a table of the model or of results, or
        None."""
        panel = self.results_panel
        title = panel.tabs.tabText(panel.tabs.currentIndex())
        return title if title in panel.model_pages or title in panel.views else None

    def _sync_export_button(self):
        """The bottom panel's export button: Export table to CSV while a table is the tab
        shown, else Export plot, on while there is a plot."""
        panel = self.results_panel
        button = panel.export_button
        title = self._on_table()
        table = title is not None
        words = EXPORT_TABLE if table else EXPORT_PLOT
        off = self._export_off(title)
        button.setToolTip(off or words)
        button.setAccessibleName(words)
        button.setEnabled(not off and (table or not isinstance(panel.plot.plot, plots.Nothing)))

    def _export_off(self, title):
        """Why the table ``title`` can't be exported now, or "": a table of results can't while
        they are out of date. A table of the model never is."""
        view = self.results_panel.views.get(title)
        return view.export_off if view is not None else ""

    def _export_shown(self):
        """The export button was pressed: export the table shown, or else the plot."""
        return self.export_table() if self._on_table() is not None else self.export_plot()

    def export_table(self):
        """Write the table on the tab shown to a CSV file that the person picks, the rows it
        shows (its filter applied) with their headings and units, in the encoding and number
        format of Results ▸ CSV. Returns whether it was written."""
        title = self._on_table()
        if title is None or self._export_off(title):
            return False
        panel = self.results_panel
        if title in panel.model_pages:
            page = panel.model_pages[title]
            headings, rows = input_tables.export_texts(page.spec, self.session.project,
                                                       page.model.keys)
        else:
            table = panel.views[title].model().table
            headings, rows = table.columns, reports.table_texts(table)
        stem = (f"{file_stem(self.session.project.title)} {title}" if title in panel.model_pages
                else self._results_stem(title))
        path = self.dialogs.save_path("Export table", Path(self._folder()) / f"{stem}.csv",
                                      CSV_FILES, "csv")
        if not path:
            return False
        try:
            reports.write_table_csv(path, headings, rows)
        except OSError as exc:
            self.dialogs.error("Couldn't export", str(exc))
            return False
        count = len(rows)
        self.status(f"Exported {count} row{'s' if count != 1 else ''} of {title} to {path}.")
        return True

    def export_plot(self):
        """Save the plot to a file the person picks: a PNG or SVG picture, or its numbers as CSV,
        by the name's ending. A name with none, or another, is made a PNG's. Returns whether it
        was saved."""
        panel = self.results_panel
        if isinstance(panel.plot.plot, plots.Nothing):
            self.dialogs.info("Export plot", panel.plot.plot.text)
            return False
        path = self.dialogs.save_path(
            "Export plot", Path(self._folder()) / f"{self._results_stem('plot')}.png", PLOT_FILES,
            "png")
        if not path:
            return False
        path = plot_name(path)
        try:
            with waiting():
                panel.save_plot(path)
        except Exception as exc:  # a file or drawing problem mustn't take the window down
            LOG.exception("The plot couldn't be saved")
            self.dialogs.error("Couldn't export the plot",
                               f"The plot couldn't be saved:\n\n{exc}")
            return False
        self.log("project", f"Saved the plot to {path}")
        self.status(f"Plot saved to {path}")
        return True

    # ---- the bottom panel's Problems and Log ---------------------------------------------
    def log(self, kind, text):
        """Add an entry to the Log: the time, and ``text``, which may run to several lines."""
        self.results_panel.log.append(self.event_log.add(kind, text))

    def _notes(self):
        """The notes of every study's results, each once, in the order of the studies, as the
        object problems.collect reads them from, or None if no study has results."""
        results = self.session.study_results
        if not results:
            return None
        notes = []
        for sid in self.session.project.studies:
            notes += [n for n in getattr(results.get(sid), "notes", ()) if n not in notes]
        return SimpleNamespace(notes=notes)

    def _show_problems(self):
        """List the project's problems, on the Problems tab with their count and as the first
        in the status bar: after an edit, a project's loading, and each run."""
        found = problems.collect(self.session.project, self._notes(), self._run_error)
        self.problems = found
        self.results_panel.show_problems(found)
        item = self.problem_item
        real = [p for p in found if p.severity != problems.INFO]  # a note isn't a warning
        item.setVisible(bool(real))
        if real:
            first = real[0]
            text = first.brief
            if len(text) > PROBLEM_WORDS:
                text = text[:PROBLEM_WORDS - 1].rstrip() + "…"
            item.setText(text)
            item.show_icon("error" if first.severity == problems.ERROR else "warn",
                           "text" if first.severity == problems.ERROR else "warning")
            item.setToolTip(first.message)
            item.setAccessibleName(f"Problems: {first.message}")

    def show_problems(self):
        """Open the Problems tab, showing the bottom panel first if View hid it."""
        if not self.cards["bottom"].isVisible():
            self.show_panel("bottom", True)
        self.results_panel.tabs.setCurrentIndex(self.results_panel.titles().index("Problems"))

    def select_problem(self, entity):
        """A problem's link was pressed: select what it names, such as a member or a load case,
        in the Browser, the 3D view and Properties, scrolled into view."""
        self.select(entity, reveal=True)

    # ---- studies -----------------------------------------------------------------------
    def _results(self, sid=None):
        """The results of the study ``sid``, the current one's by default, or None."""
        return self.session.results_of(self.current_study if sid is None else sid)

    def _shown(self, sid=None):
        """What is shown of the study ``sid``'s results, the current study's by default:
        (results, stale). They are those _solved_for gives, or of an envelope, the results of
        the one of its combinations that was chosen (show_combination). Everything that shows
        results reads them here."""
        results, stale = self._solved_for(sid)
        place = self._place(sid)
        return (results if place is None else envelopes.results_of(results, place)), stale

    def _place(self, sid=None):
        """The place, from 0, of the combination shown of the envelope that the study ``sid``
        solved, or None while the envelope itself is, or for other results."""
        chosen = self._combinations.get(self.current_study if sid is None else sid)
        results = self._solved_for(sid)[0]
        if chosen is None or not rules.is_envelope(results):
            return None
        return next((k for k, loads in enumerate(results.loads)
                     if loads.combination == chosen), None)

    def _loads(self, sid=None):
        """The loads that the study ``sid``'s results shown are of (flexus.app.views.Loads)."""
        project = self.session.project
        study = project.studies[self.current_study if sid is None else sid]
        return rules.loads_of(project, study, self._solved_for(sid)[0], self._place(sid))

    def _solved_for(self, sid=None):
        """What the study ``sid`` gave, the current one by default: (results, stale). The
        results of the project as it is, or else those that an edit made out of date, which are
        shown greyed, or None."""
        sid = self.current_study if sid is None else sid
        results = self.session.results_of(sid)
        if results is not None:
            return results, False
        pair = self.session.stale_of(sid)
        return (None, False) if pair is None else (pair[0], True)

    def _stale_card(self, stale):
        """What the study card says of the results shown: None if they are the project's, or
        for results out of date, (how many undos reach the state they were solved for, 0 if none
        does, as it has gone from the history; the Undo button's tip)."""
        if not stale:
            return None
        steps = self.session.steps_back_to_results(self.current_study) or 0
        tip = (f"Undo {self.session.undo_label} (Ctrl+Z)" if steps == 1
               else f"Undo {steps} edits (Ctrl+Z)")
        return steps, tip

    def _displayed(self, sid=None):
        """The results shown of study ``sid``, current or out of date, or None."""
        return self._shown(sid)[0]

    def _kind(self, sid=None):
        """The kind of the study ``sid``, the current one's by default: runs.KINDS'."""
        return self.session.project.studies[self.current_study if sid is None else sid].kind

    def _title(self, sid):
        study = self.session.project.studies[sid]
        return runs.title_of(study.kind, study.name)

    def _show_studies(self):
        """List the project's studies, as they now stand, in the Browser, and the current
        one's results, or what it says while it has none; and as Properties lists them."""
        project, results = self.session.project, self.session.study_results
        studies = self.studies.studies(project, results)
        self._show_properties()
        self.browser_panel.show_studies(listing.study_rows(studies, self.current_study))
        current = next(study for study in studies if study.id == self.current_study)
        shown, stale = self._shown(current.id)
        rows = listing.result_rows(current.id, current.kind, shown, self.view.modes, stale,
                                   self.view.show)
        loads = self._loads()
        self.browser_panel.show_results(current.name if loads.place is None else loads.shown,
                                        rows or (listing.note_row(current, shown),))
        self.view.set_study(STUDY_VIEWS[current.kind])
        self._show_stepper()
        self._show_plot()

    def _show_stepper(self):
        """Have the stepper step through the loads that the model can be shown with, while the 3D
        view shows it and there are several, or the members with a buckling length to look at,
        while it shows the design data (when Buckling lengths is pressed on the ribbon, unless it
        is the design code that is selected), or else through the current study: its one load
        case, its modes, at the one the 3D view shows, or its envelope's combinations."""
        if self.turning.on and self._played() is not self._turned:
            self.turning.stop()  # another view, an edit or other results: what played is gone
        over_design = self.view.show == rules.DESIGN
        self.lengths_action.setChecked(over_design and self.selection != DESIGN_CODE)
        if over_design:
            project = self.session.project
            members, place = self._to_look_at()
            self.stepper.show_members(len(members), designview.step_text(project), place,
                                      "" if place is None else f"Member {members[place]}",
                                      bool(project.members))
            return
        offered, loads = self.view.loads_offered, self._loads()
        if offered is not None:
            self.stepper.show_loads(offered.noun, [name for _, name in offered.steps],
                                    offered.place)
            return
        if loads.combinations:
            self.stepper.show_envelope(loads.combinations, loads.place)
            return
        view = FIRST_RESULT[self._kind()]
        steps = rules.stepping(self._displayed(), view, self.view.modes.get(view, 0), loads)
        self.stepper.show_steps(*steps)

    def _step_to(self, index):
        """The stepper chose step ``index``: a load case or combination to show the model with, a
        member to look at, or all of them, or of the current study's results, an envelope itself
        or its combination, or a mode."""
        offered = self.view.loads_offered
        if self.view.show == rules.DESIGN:
            members, _ = self._to_look_at()
            self.select(("member", members[index - 1]) if index else None, reveal=True)
            self._show_stepper()  # where it was, if what is typed was refused
        elif offered is not None:
            self.show_loads(offered.steps[index][0])
        elif self._loads().combinations:
            self.show_combination(index - 1 if index else None)
        else:
            self._show_mode(index)

    def _show_mode(self, index):
        """Show mode ``index`` of the current study in the 3D view, as the stepper and the plot
        ask for it, and the Browser's result rows do (they agree on what it shows)."""
        view = FIRST_RESULT[self._kind()]
        if view in self.view.modes and view in rules.available(self._displayed()):
            self.view.choose(view, index)

    def show_combination(self, place):
        """Show the combination at ``place``, from 0, of the envelope the current study solved,
        or with None the envelope, everywhere: the 3D view, the tables, the plot, Properties and
        the Browser. The study card, the stepper and Properties' links all choose it here, and
        the study keeps it, by the combination's id, so a run again shows it again."""
        self.turning.stop()
        self._show_combination(place)

    def _show_combination(self, place):
        sid, results = self.current_study, self._solved_for()[0]
        if not rules.is_envelope(results):
            return
        if place != self._place():
            if place is None:
                del self._combinations[sid]
            else:
                self._combinations[sid] = results.loads[place].combination
            self._show_shown()
        # As stepping to a mode does, a view of the model turns to the study's result.
        first = self._first_result(self._kind())
        if self.view.show in (rules.MODEL, rules.DESIGN) and first is not None:
            self.view.choose(first)

    def _played(self):
        """What Play plays through the loads of: the project, while the stepper steps through
        those of its model, or else the results of the current study. Or through the members of:
        the project's buckling lengths."""
        if self.view.show == rules.DESIGN:
            return design.lengths_of(self.session.project)
        if self.view.loads_offered is not None:
            return self.session.project
        return self._solved_for()[0]

    def _play_next(self):
        """Show the load case, combination or member to look at after the one shown, as they play,
        from the first after all of them, the envelope or the last. Returns whether there is
        another after it. The model's and the members stop where the person is typing something,
        which another would cut short."""
        offered = self.view.loads_offered
        if self.view.show == rules.DESIGN:
            return not self._typing() and self._play_next_member()
        if offered is None:
            count, place = len(self._loads().combinations), self._place()
        elif self._typing():
            return False
        else:
            count = len(offered.steps)
            place = None if offered.shown.what == "all" else offered.place
        place = 0 if place is None or place + 1 >= count else place + 1
        if offered is None:
            self._show_combination(place)
        else:
            self._show_loads(offered.steps[place][0])
        return place + 1 < count

    def _play_next_member(self):
        members, place = self._to_look_at()
        if not members:
            return False
        place = 0 if place is None or place + 1 >= len(members) else place + 1
        self._playing_on = True
        try:
            self.select(("member", members[place]), reveal=True)
        finally:
            self._playing_on = False
        return place + 1 < len(members)

    def _typing(self):
        """Whether the person is typing in a field of Properties or a cell, or has a menu open."""
        return (QApplication.activePopupWidget() is not None or self.properties_panel.typing
                or any(page.typing for page in self.table_pages.values()))

    def _play_toggled(self, on):
        """The stepper's Play or Pause: the load cases, combinations or members to look at that it
        steps through show one after another, or the current study's mode shape plays on the 3D
        view, which shows it first if it shows something else; or they stop."""
        view, offered = FIRST_RESULT[self._kind()], self.view.loads_offered
        members = self.view.show == rules.DESIGN
        if not on:
            self.turning.stop()
            self.view.pause()
        elif members or offered is not None or self._loads().combinations:
            if (offered is None and not members) or self._commit_field():
                self._turned = self._played()
                self.turning.start()
        elif view in self.view.modes and view in rules.available(self._displayed()):
            self.view.choose(view)
            self.view.play()

    def _playing_changed(self, playing):
        self.stepper.set_playing(playing)

    def _first_result(self, kind):
        """The 3D view's first result of the study ``kind``, which is the current study's,
        or None if it has none."""
        view = FIRST_RESULT[kind]
        return view if view in rules.available(self._displayed()) else None

    def choose_study(self, sid):
        """Make the study ``sid`` the current one (R4.2): the Browser lists its results, and
        the 3D view shows its first, if it has any (D12): a mode study at the mode it last
        showed. Without results, a view of another study's result turns to the model. The
        selection stays."""
        if sid not in self.session.project.studies:
            return
        self.current_study = sid
        kind = self._kind()
        shown = FIRST_RESULT[kind]
        self._choosing = True  # the view's change is listed once, below, not as well as here
        try:
            self._show_results(studies=False)  # the 3D view now draws this study's results
            if CHOOSING_SHOWS and STUDY_OF.get(self.view.show) != kind:
                first = self._first_result(kind)
                if first is not None:
                    self.view.choose(first)
                elif self.view.show not in (rules.MODEL, rules.DESIGN):
                    self.view.choose(rules.MODEL)
            if self.view.show == shown and sid in self._modes:  # the mode it last showed
                self.view.choose(shown, self._modes[sid])
        finally:
            self._choosing = False
        self._show_studies()
        self._show_problems()
        self._update_actions()

    def show_result(self, key):
        """Show the result a result row stands for (R5.2): a view of the deflected shape, of
        the stress or of a mode in the 3D view, in one drawing; or a table in the bottom
        panel, shown first if View hid it."""
        kind = key[0]
        if key[1] != self.current_study:
            self.choose_study(key[1])
        if kind == "result":
            self.view.choose(rules.DEFLECTED if key[2] == "deflected" else rules.STRESS)
        elif kind == "mode":
            self.view.choose(listing.MODE_VIEWS[self._kind()], key[2] - 1)
        elif kind == "table":
            if not self.cards["bottom"].isVisible():
                self.show_panel("bottom", True)
            self.results_panel.open_table(key[2])

    def _view_shown(self, view, mode):
        """The 3D view shows ``view`` (R5.3): the Browser says the mode it shows. The view
        draws the current study's results, so a result it shows is the current study's."""
        if self._choosing:
            return
        if view == FIRST_RESULT[self._kind()] and view in self.view.modes:
            self._modes[self.current_study] = mode
        self._show_studies()

    # ---- adding, renaming and deleting studies -------------------------------------------
    def new_study(self, kind, loads=None):
        """Add a study of ``kind`` (Studies ▸ New study) of ``loads`` (a StudyLoads), or of those
        that studies.loads_of_new says: it takes the settings' elements per member and modes, a
        name as default_study_name makes it, unique within its kind, goes last, becomes current
        and is selected in the Browser. Returns its id, or None while an analysis runs."""
        if self._busy() or not self._commit_field():
            return None
        loads = loads or runs.loads_of_new(kind, self.session.project)
        sid = self.bridge.edit("Add a study",
                               lambda project: project.add_study(kind, loads=loads),
                               f"Added a {runs.TYPES[kind].lower()} study.", drops=(),
                               model=False)
        self._show_new(sid)
        self.log("project", f"Added the study {self._title(sid)}.")
        return sid

    def duplicate_study(self, sid=None):
        """Copy the study ``sid`` (the current one by default; Studies ▸ Duplicate) with its
        settings but no results, named "<name> (2)" and so on. Returns the new id."""
        if self._busy() or not self._commit_field():
            return None
        sid = self.current_study if sid is None else sid
        source = self.session.project.studies[sid]
        new = self.bridge.edit(
            "Duplicate a study",
            lambda project: project.add_study(source.kind, source=project.studies[sid]),
            f"Copied the study {runs.title_of(source.kind, source.name)}.", drops=(),
            model=False)
        self._show_new(new)
        self.log("project", f"Duplicated {runs.title_of(source.kind, source.name)} as "
                            f"{self._title(new)}.")
        return new

    def _show_new(self, sid):
        """Make the study just added current and select it, scrolled into view."""
        self.choose_study(sid)
        self.select(("study", sid), reveal=True)

    def rename_study(self, sid, name):
        """Name the study ``sid`` ``name``, trimmed, in one edit. A refused name (empty, over
        60 characters, or one that another study of its kind has) is said in the status bar
        and the old name kept. Returns whether it was renamed."""
        if self._busy() or sid not in self.session.project.studies:
            return False
        old = self._title(sid)
        if str(name).strip() == self.session.project.studies[sid].name:
            return False  # as it was: no edit, nothing to save or say
        try:
            self.bridge.edit("Rename a study", lambda project: project.rename_study(sid, name),
                             "Renamed the study.", drops=(), model=False)
        except ProjectError as exc:
            self.status(str(exc))
            return False
        self.log("project", f"Renamed {old} to {self._title(sid)}.")
        return True

    def delete_study_reason(self, sid):
        """Why the study ``sid`` can't be deleted now, or "" if it can."""
        if self.jobs.running:
            return BUSY
        if len(self.session.project.studies) == 1:
            return NO_LAST_DELETE
        return ""

    def delete_study(self, sid=None):
        """Delete the study ``sid`` (the current one by default; Delete), after asking. Its
        results go with it, and the study before it, or the first, becomes current if it
        was the current one. Returns whether it was deleted."""
        if not self._commit_field():
            return False
        sid = self.current_study if sid is None else sid
        reason = self.delete_study_reason(sid)
        if reason:
            self.status(reason)
            if reason == BUSY:
                self.jobs.raise_progress()
            return False
        title = self._title(sid)
        if not self.dialogs.confirm("Delete study", f"Delete the study {title}? Its results "
                                                    "go with it."):
            return False
        was_current = self.current_study == sid
        ids = list(self.session.project.studies)
        place = ids.index(sid)
        successor = ids[place - 1] if place else ids[1]
        self.bridge.edit("Delete a study", lambda project: project.delete_study(sid),
                         f"Deleted the study {title}.", drops=(sid,), model=False,
                         cleared=False)
        self.studies.forget(sid)
        self._solved.pop(sid, None)
        self._took.pop(sid, None)
        self._combinations.pop(sid, None)
        if was_current:
            self.choose_study(successor)
        if self.selection is not None and self.selection[0] in ("study", "result") and (
                self.selection[1] == sid):
            self.select(None)
        self.log("project", f"Deleted the study {title}.")
        return True

    def study_menu(self, sid):
        """The commands of the context menu of the study ``sid``'s row, in order: (name,
        label, enabled, tip). Run, Rename, Duplicate, Delete and Settings…, off while an
        analysis runs, and Delete off for the last study, with its reason as the tip."""
        busy = self.jobs.running
        reason = self.delete_study_reason(sid)
        return [("run", "Run", not busy, ""), ("rename", "Rename", not busy, ""),
                ("duplicate", "Duplicate", not busy, ""),
                ("delete", "Delete", not reason, "A project keeps at least one study."
                 if reason == NO_LAST_DELETE else ""),
                ("settings", "Settings…", not busy, "")]

    def _study_command(self, name, sid):
        """A command of a study row's menu or keys, for the study ``sid``: "run", "duplicate",
        "delete" or "settings" ("rename" is the Browser's own, in the row)."""
        if sid not in self.session.project.studies:
            return
        if name == "delete":
            self.delete_study(sid)
            return
        if self._busy():
            return
        if sid != self.current_study:
            self.choose_study(sid)
            self.select(("study", sid))
        if name == "run":
            self.run_analysis()
        elif name == "duplicate":
            self.duplicate_study(sid)
        elif name == "settings":
            self.edit_study_settings()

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
        if self._busy() or not self._commit_field():
            return
        if self._confirm_discard():
            self.session.load(self._starting(templates.blank()))
            self.log("project", "Started a new project.")
            self.status(NEW)

    def _starting(self, project):
        """``project``, new, in the units chosen for new projects."""
        project.units = self.units_choice.new
        return project

    def new_example(self, name):
        """Start on the example ``name``, one of templates.EXAMPLES."""
        if self._busy() or not self._commit_field():
            return
        if self._confirm_discard():
            project = templates.EXAMPLES[name]()
            if project.units == units.DEFAULT:  # one drawn in other units stays in them
                project = self._starting(project)
            self.session.load(project)
            self.log("project", f"Started the “{name}” example.")
            self.status(EXAMPLE.format(name))

    def open(self, path=None):
        """Open the project file at ``path``, or with None, the one the person picks. Either
        way, ask first about unsaved changes. Returns whether a project was opened."""
        if self._busy() or not self._commit_field() or not self._confirm_discard():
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
        self.log("project", f"Opened {self.session.path}")
        self.status(f"Opened {self.session.path}")
        return True

    def save(self):
        """Save the project to its file, or for a new project, ask where, as Save as does.
        Returns whether it was saved."""
        if not self._commit_field():
            return False
        if self.session.path is None:
            return self.save_as()
        return self._save(self.session.save)

    def save_as(self):
        """Ask where to save the project, and save it there, naming it after the file.
        Returns whether it was saved. Not while an analysis runs, unless it is stopping, so
        that closing the window can save a project that has no file yet."""
        if self._busy(stopping_ok=True) or not self._commit_field():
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
        self.log("project", f"Saved {self.session.path}")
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

    def closeEvent(self, event):  # noqa: N802 (Qt's name)
        """Closing asks about unsaved changes first, as New and Open do, and keeps the
        window's size, place and layout for the next start. During an analysis, it asks
        first whether to stop it, and stops it, as the Tk window does, but doesn't ask
        again while it is stopping. The analysis then runs until it stops, whether or not
        the window closes. The 3D view lets go of its OpenGL as the window closes."""
        event.ignore()  # until the person agrees: an error on the way leaves the window open
        self._commit_field()  # what is typed counts as a change, to be asked about or saved
        if self.jobs.running and not self.jobs.stopping:
            if not self.dialogs.confirm("Analysis running", STOP_AND_CLOSE):
                return
            self.stop_analysis()
        if not self._confirm_discard():
            return
        if self.settings is not None:
            self._keep_layout()
            self.settings.sync()
        self.agent_link.close()
        self.assistant.close()
        self.jobs.hide_progress()  # the analysis stops with nothing to show
        self.turning.stop()
        # VTK lets go of its OpenGL context while the window it draws in is still there,
        # and only once the window is sure to close.
        self.view.close_viewport()
        event.accept()

    # ---- size, place and layout --------------------------------------------------------
    def _keep_layout(self):
        self.show_right("properties")  # its width is the layout's
        settings = self.settings
        settings.setValue("window/geometry", self.saveGeometry())
        settings.setValue("window/layout", LAYOUT)
        settings.setValue("window/main", self.main.saveState())
        settings.setValue("window/middle", self.middle.saveState())
        settings.setValue("window/hidden", ",".join(
            name for name, card in self.cards.items() if card.isHidden()))
        settings.setValue("window/ribbon", "collapsed" if self.ribbon.collapsed else "shown")

    def _restore_layout(self):
        """Give the window the size, place and layout it had when it last closed, or on the
        first start, the Tk window's first size and place, with the panels as reset_layout
        puts them. Either way, it can't be made smaller than the Tk window can
        (tk_geometry)."""
        least, first = tk_geometry(self.screen().availableGeometry())
        self.setMinimumSize(least)
        value = self.settings.value if self.settings is not None else (lambda _key: None)
        geometry = value("window/geometry")
        # What the settings hold may be anything, if someone edited them.
        if not (isinstance(geometry, QByteArray) and self.restoreGeometry(geometry)):
            self.resize(first.size())
            self.move(first.topLeft())  # the frame's corner, as Tk places its window
        self.reset_layout()
        kept = value("window/layout")
        if str(kept) != str(LAYOUT):
            return
        main, middle = value("window/main"), value("window/middle")
        if isinstance(main, QByteArray) and isinstance(middle, QByteArray):
            self.main.restoreState(main)
            self.middle.restoreState(middle)
            # The states keep the gutters of the look the window closed in, which may not be
            # the look it opens in.
            for splitter in (self.main, self.middle):
                splitter.restyle()
        hidden = value("window/hidden")
        if isinstance(hidden, str):
            for name in hidden.split(","):
                if name in self.cards:
                    self.panel_actions[name].setChecked(False)
        if value("window/ribbon") == "collapsed":
            self.ribbon.set_collapsed(True)

    def reset_layout(self):
        """Put the panels back as they start: all shown, the Browser and Properties as wide
        as the mockups have them, the bottom panel as high, but for no more than
        BOTTOM_SHARE of the height, so a small screen keeps room for the 3D view, and the
        ribbon unfolded, and the bottom panel no longer maximised."""
        self.results_panel.tabs.set_maximised(False)
        for action in self.panel_actions.values():
            action.setChecked(True)
        self.ribbon.set_collapsed(False)
        look = self.look
        gutter, pad = round(look.px("gutter")), round(look.px("pad"))
        # From the window's size, which the layout may not have reached yet.
        room = self.width() - 2 * pad - 2 * gutter
        browser, properties = side_widths(room)
        self.main.setSizes([browser, room - browser - properties, properties])
        self.right_header.tabs.setCurrentIndex(0)
        self._right_widths = {"properties": PROPERTIES_WIDTH, "assistant": ASSISTANT_WIDTH}
        chrome = look.px("cmdH") + look.px("ribbonH") + look.px("statusH")
        height = self.height() - chrome - 2 * pad - gutter
        designed = 2 * look.px("cardBw") + look.px("tlH") + look.px("ptabH") + look.px("plotH")
        bottom = round(min(designed, BOTTOM_SHARE * (height + gutter)))
        self.middle.setSizes([round(height - bottom), bottom])

    def show_panel(self, name, on):
        """Show or hide the panel ``name``: "browser", "properties" or "bottom"."""
        self.cards[name].setVisible(on)
        if self.panel_actions[name].isChecked() != on:
            self.panel_actions[name].setChecked(on)

    # ---- the right card ----------------------------------------------------------------
    def show_right(self, name):
        """Show the right card's tab ``name``, "properties" or "assistant", the card too if
        it is hidden. Each tab keeps its own width, so Properties is as the person left it
        and the Assistant has its room."""
        index = 1 if name == "assistant" else 0
        if name != self._right_tab:
            sizes = self.main.sizes()
            shown = len(sizes) == 3 and sizes[2] > 0 and not self.properties.isHidden()
            if shown:
                self._right_widths[self._right_tab] = sizes[2]
            self._right_tab = name
            self.right_pages.setCurrentIndex(index)
            if shown:
                width = self._right_widths[name]
                sizes[1] += sizes[2] - width
                sizes[2] = width
                self.main.setSizes(sizes)
        self.right_header.tabs.setCurrentIndex(index)
        if name != "assistant":
            self.right_header.show_buttons(False)
        else:
            self.assistant_panel.sync()

    def show_assistant(self):
        """Show the Assistant, with the keyboard in its message box (Ctrl+K)."""
        self.show_panel("properties", True)
        self.show_right("assistant")
        self.assistant_panel.focus_message()

    def new_conversation(self):
        self.show_assistant()
        self.assistant.new_conversation()

    # ---- help --------------------------------------------------------------------------
    def show_help(self, title):
        """Show the help window ``title`` (texts.TOPICS), bringing it to the front if it is
        open already, rather than opening another."""
        window = self.help_windows.get(title)
        if window is None:
            window = self.help_windows[title] = HelpWindow(title, TOPICS[title], self)
        window.show()  # in the look's colours, title bar and all (TitleBars)
        window.raise_()
        window.activateWindow()

    def show_about(self):
        self.dialogs.about("About Flexus", about_text(__version__))

    # ---- analysis ----------------------------------------------------------------------
    def run_analysis(self):
        """Solve the current study in the background (Run, F5), with the study's settings.
        The window goes on while it runs, and shows its results when it ends. One at a time:
        while one runs, Run is off, so F5 does nothing, and a call from code only brings its
        progress window to the front."""
        self._run([self.current_study])

    def run_all(self):
        """Solve every study, one after another (Studies ▸ Run all, Shift+F5), each a job of
        its own with its own row in Jobs and entry in the Log. Stop stops the one that runs
        and drops those still waiting; so does one that fails."""
        self._run(list(self.session.project.studies))

    def _run(self, ids):
        if self.jobs.running:
            self.jobs.raise_progress()
            return
        if not self._commit_field():  # what is typed counts: it is what is solved
            return
        self.turning.stop()
        self._queue = list(ids)
        self._total = len(ids)
        self._run_error = ""
        self._start_next()

    def _start_next(self):
        """Start the next study of the queue as a job."""
        sid = self._queue.pop(0)
        project = self.session.project
        self._running = sid
        self.status(RUNNING)
        self._started = time.monotonic()
        title = self._title(sid)
        self._job = self.job_list.start(title)
        self.results_panel.jobs_view.add(self._job)
        self.log("run", f"Started {title}.")
        self._show_problems()
        # The runner copies the project, so editing it later can't touch the analysis.
        self.jobs.start(analysis.solve, project, project.studies[sid],
                        tag=(self.session.revision, sid))

    def stop_analysis(self):
        """Ask the analysis that is running to stop (Stop), as Cancel in its progress window
        does, and drop the studies Run all had still to run. It runs until it reaches a point
        where it can."""
        self.jobs.cancel()

    def edit_study_settings(self):
        """Change the current study's settings (Studies ▸ Settings, or Edit in Properties):
        its loads, elements per member and modes, and the model's planar, in one edit.
        Not while an analysis runs, which solves with the settings it started with."""
        if self._busy() or not self._commit_field():
            return
        values = self.dialogs.study_settings(
            study.values_of(self.session.project, self.current_study), self._kind())
        if values is not None:
            self._settings_changed(values)

    def _busy(self, stopping_ok=False):
        """Whether an analysis is running, and if so, say that it is, for what has to wait
        until it ends. With ``stopping_ok``, one that was asked to stop doesn't count."""
        if not self.jobs.running or (stopping_ok and self.jobs.stopping):
            return False
        self.status(BUSY)
        self.jobs.raise_progress()
        return True

    def _job_state_changed(self):
        sid = self._running
        if self.jobs.running and sid is not None and self.studies.state_of(sid) != runs.RUNNING:
            self.studies.started(sid)
            self._show_studies()
        if self.jobs.stopping:
            self._queue, self._total = [], 0  # whoever asked (Stop, or Cancel in the window)
            if self._job is not None:
                self.status(STOPPING)
                self._job.stopping = True
        if self.jobs.stopping and sid is not None:
            self.studies.stopping(sid)
            self._show_studies()
        self._update_actions()
        self._show_properties()  # its fields are read-only while an analysis runs
        self.results_panel.jobs_view.refresh()

    def _job_progressed(self, fraction, message):
        """The analysis says what it is doing: its study's second line says it, and the Jobs
        tab."""
        if self._job is not None:
            self._job.fraction, self._job.message = fraction, message
            self.results_panel.jobs_view.refresh()
        if self._running is not None and self.studies.progressed(self._running, message):
            self._show_studies()

    def _update_actions(self):
        """Allow what can be done now, by the Tk window's rules while an analysis runs:
        Save and Export, but not New, the examples, Open or anything that changes the
        studies, and Save as only once the analysis is stopping. Run and Run all are off
        while one runs, and Stop on until it is stopping."""
        running, stopping = self.jobs.running, self.jobs.stopping
        self._update_history()
        for action in (self.new_action, self.examples_action, self.open_action,
                       self.study_settings_action, self.new_study_action,
                       self.duplicate_study_action):
            action.setEnabled(not running)
        self.properties_panel.edit.setEnabled(not running)
        self.self_weight_action.setProperty("idleTip", self._weight_tip())
        for action in self.editing_actions:
            action.setEnabled(not running)
            action.setToolTip(WAIT if running else action.property("idleTip"))
        self.self_weight_action.blockSignals(True)
        self.self_weight_action.setChecked(self.session.project.self_weight)
        self.self_weight_action.blockSignals(False)
        self.save_as_action.setEnabled(not running or stopping)
        self.run_action.setEnabled(not running)
        self.run_all_action.setEnabled(not running)
        self.stop_action.setEnabled(running and not stopping)
        self.browser_panel.studies_editable = not running
        for page in self.table_pages.values():
            page.set_editable(not running)

    def _settings_changed(self, values):
        """Make ``values``, settings by study.NAMES, the current study's and the model's, in
        one edit, unless they change nothing. An edit of the study's own settings makes only
        its results out of date; one of the model's makes every study's."""
        sid = self.current_study
        project = self.session.project
        current = study.values_of(project, sid)
        values = {name: value for name, value in values.items() if name in study.NAMES}
        if all(current[name] == value for name, value in values.items()):
            return
        model = any(current[name] != values[name] for name in study.MODEL_NAMES if name in values)

        def change(project):
            for name, value in values.items():
                study.set_value(project, sid, name, value)
            project.studies[sid].check()

        self.bridge.edit("Change the study's settings", change, "Study settings changed.",
                         drops=None if model else (sid,), model=model)

    def _end_job(self, state):
        """The Jobs tab's run ended as ``state``; returns how long it ran, in words."""
        if self._job is None:
            return ""
        self.job_list.end(self._job, state)
        took = elapsed_text(self._job.elapsed(self.job_list.now()))
        self._job = None
        self.results_panel.jobs_view.refresh()
        return took

    def check_members(self):
        """Check the members to the design code, as a job with its own row in Jobs and entry in
        the Log. flexus.app.checks.kept has the checks once they are done, if the project is
        still the one they are of. ProjectError says why there is nothing to check."""
        project = self.session.project
        checks.ready(project)
        self._checking = project
        self.status(CHECKING)
        self._job = self.job_list.start(self.CHECKS)
        self.results_panel.jobs_view.add(self._job)
        self.log("run", f"Started {self.CHECKS}.")
        # The runner copies the project, so editing it later can't touch the checks.
        self.jobs.start(checks.check, project, tag=self.CHECKS)

    def _members_checked(self, checked):
        """Keep the checks of the members, if the project is still the one they are of."""
        took = self._end_job(eventlog.FINISHED)
        project, self._checking = self._checking, None
        if self.session.project is not project:
            self.log("run", f"{self.CHECKS} finished after {took}, but the project changed "
                            "meanwhile, so they were dropped.")
            self.status(CHECKS_CHANGED)
            return
        checks.keep(project, checked)
        verdict = checktext.verdict(checked)
        self.log("run", f"{self.CHECKS} finished in {took}.\n{verdict}")
        self.status(f"Members checked. {verdict}")

    def _checks_ended(self, state, event=None):
        """The checks of the members were stopped, or failed as the JobEvent ``event`` says."""
        self._checking = None
        took = self._end_job(state)
        text = f"{self.CHECKS} {'stopped' if event is None else 'failed'} after {took}"
        if event is None:
            self.log("run", f"{text}.")
        elif isinstance(event.error, ProjectError):
            self.log("run", f"{text}: {event.error}")
        else:
            self.log("run", f"{text}: {type(event.error).__name__}: {event.error}")
            LOG.error("The member checks failed:\n%s", event.details.rstrip())
        self.status(CHECKS_ENDED[state])

    def _analysis_done(self, solved, tag):
        """Keep the results of an analysis of a study of the project at the revision in
        ``tag``, if the project is still as it was then, and show them; else the study is
        out of date, and the studies still to run are dropped. Then the next study runs."""
        if tag == self.CHECKS:
            self._members_checked(solved)
            return
        sid = self._study_of(tag)
        if sid is None:  # a job that Run didn't start: nothing of the project's
            self._end_job(eventlog.FINISHED)
            return
        revision = tag[0]
        self._running = None
        took = self._end_job(eventlog.FINISHED)
        title = self._name_of(sid)
        kept = revision == self.session.revision and sid in self.session.project.studies
        self.studies.finished(sid, solved.results if kept else None)
        if kept:
            self._solved[sid] = solved  # first: _show_results shows it, as the session keeps them
            self._tokens[sid] = next(self._token_counter)
        if not kept or not self.session.accept_study_results(sid, solved.results, revision):
            self._solved.pop(sid, None)
            self._queue = []
            self.log("run", f"{title} finished after {took}, but the project changed "
                            "meanwhile, so its results were dropped.")
            self.status(CHANGED)
            self._show_studies()
            self._show_problems()
            return
        self.log("run", "\n".join([f"{title} finished in {took}.", *solved.summary]))
        self._took[sid] = f"Solved in {seconds(time.monotonic() - self._started)}"
        if sid == self.current_study:
            self._show_solved_time()
            # R5.3: a view of the model turns to the current study's first result.
            if self.view.show == rules.MODEL:
                first = self._first_result(self._kind())
                if first is not None:
                    self.view.choose(first)
        results = solved.results
        done = [name for kind, name in (("static", "static"), ("modal", "natural frequencies"),
                                        ("buckling", "buckling")) if results.has(kind)]
        notes = len(results.notes)
        self.status(f"Analysis finished: {', '.join(done) or title}."
                    + (f" See Problems for {notes} note{'s' if notes > 1 else ''}."
                       if notes else ""))
        if self._queue:
            self._start_next()
        elif self._total > 1:
            every = len(self._notes().notes)  # of every study's results, each once
            self.status(RAN_ALL.format(self._total)
                        + (f" See Problems for {every} note{'s' if every > 1 else ''}."
                           if every else ""))

    def _analysis_failed(self, event, tag):
        """Say why an analysis failed: the message of a problem with the project, which says
        what to fix, or what went wrong inside the solver, which the log keeps too. The
        studies still to run are dropped."""
        if tag == self.CHECKS:
            self._checks_ended(eventlog.FAILED, event)
            return
        sid = self._study_of(tag)
        self._running = None
        self._queue = []
        error = event.error
        took = self._end_job(eventlog.FAILED)
        if sid is not None:
            self.studies.failed(sid, error)
        self._show_studies()
        refused = isinstance(error, ProjectError)
        self._run_error = str(error) if refused else (
            f"The analysis failed inside the solver: {type(error).__name__}: {error}")
        title = self._name_of(sid)
        self.log("run", f"{title} {'was refused' if refused else 'failed'} after {took}: "
                        f"{self._run_error}")
        self._show_problems()
        if refused:
            self.status(REFUSED)
            if not self.window_tools.running_studies:  # the agent is told, and says why
                self.dialogs.error("Can't run the analysis", str(error))
            return
        LOG.error("The analysis failed:\n%s", event.details.rstrip())
        self.status(FAILED)
        if self.window_tools.running_studies:  # in the Log and Problems, and the agent is told
            return
        self.dialogs.error("Unexpected error", "Something went wrong inside the solver:\n\n"
                           f"{type(error).__name__}: {error}", event.details)

    def _analysis_stopped(self, tag):
        if tag == self.CHECKS:
            self._checks_ended(eventlog.STOPPED)
            return
        sid = self._study_of(tag)
        self._running = None
        took = self._end_job(eventlog.STOPPED)
        self.log("run", f"{self._name_of(sid)} was stopped after {took}.")
        if sid is not None:
            self.studies.stopped(sid)
        self._show_studies()
        self.status(STOPPED)

    @staticmethod
    def _study_of(tag):
        """The id of the study a job's ``tag`` names, or None for a job that wasn't started
        by Run."""
        return tag[1] if isinstance(tag, tuple) and len(tag) == 2 else None

    def _name_of(self, sid):
        """What the Log calls study ``sid``, which may be gone, or None."""
        if sid is None:
            return "The analysis"
        return self._title(sid) if sid in self.session.project.studies else f"Study {sid}"

    # ---- results -----------------------------------------------------------------------
    def _show_results(self, studies=True):
        """Show the current study's results in the bottom panel, with the report of them that
        the analysis worked out, or, for results that came another way, one worked out now,
        and in the 3D view, on the lines the analysis laid out for them, or that the view
        lays out when it first draws them."""
        results, stale = self._solved_for()
        self.export_action.setEnabled(results is not None and not stale)
        self._show_problems()
        self._show_solved_time()
        self._show_shown(studies)

    def _show_shown(self, studies=True):
        """Show the results shown now of the current study (_shown) in every panel: all that
        choosing another combination of an envelope changes."""
        results, stale, solved = self._ready()
        self.results_panel.show_report(solved, stale, "" if self._place() is None else (
            runs.skip_note(results, self._kind())))
        self._sync_export_button()
        self.view.show_results(results, None if solved is None else solved.geometry,
                               self._tokens.get(self.current_study), self._stale_card(stale),
                               self._loads())
        if studies:
            self._show_studies()

    def _ready(self):
        """The current study's results to show, (results, stale, the report of them), worked out
        if they came another way than a run, as undo and redo bring them, or are of one
        combination of an envelope, whose tables are made once one is opened."""
        results, stale = self._shown()
        if self._place() is None:
            return self._ready_whole()
        if self._one is None or self._one.results is not results:
            project = self.session.project
            report = replace(project, settings=project.study_settings(
                project.studies[self.current_study]))
            one = analysis.Restated(results, report)
            try:
                if stale:  # the model may have changed under them, so see that they can be made
                    one.tables  # noqa: B018
            except Exception:
                LOG.exception("The out of date results' tables couldn't be made again")
                return results, stale, None
            self._one = one
        return results, stale, self._one

    def _ready_whole(self):
        """What _ready gives of all that the current study solved."""
        sid = self.current_study
        results, stale = self._solved_for()
        if results is None:
            self._solved.pop(sid, None)
        elif sid not in self._solved or self._solved[sid].results is not results:
            project = self.session.project
            settings = project.study_settings(project.studies[sid])
            report = replace(project, settings=settings)
            try:
                self._solved[sid] = analysis.Solved(results, reports.tables(results, report),
                                                    reports.summary(results, report))
            except Exception:  # out of date results of a model that has changed under them
                if not stale:
                    raise
                LOG.exception("The out of date results' tables couldn't be made again")
                self._solved.pop(sid, None)
            self._tokens[sid] = next(self._token_counter)
        return results, stale, self._solved.get(sid)

    def _view_results(self):
        """What the 3D view is given to show: (results, geometry, token, stale, loads) of
        ViewTab.show_results."""
        results, stale, solved = self._ready()
        return (results, None if solved is None else solved.geometry,
                self._tokens.get(self.current_study), self._stale_card(stale), self._loads())

    def _show_solved_time(self):
        """Say in the status bar how long the current study took, if it has results."""
        text = self._took.get(self.current_study) if self._results() is not None else None
        self.solved_item.setVisible(bool(text))
        if text:
            self.solved_item.setText(text)

    def export_results(self):
        """Write the current study's results, with their summary, to a CSV file for Excel
        that the person picks, as the Tk window does (Results ▸ CSV): of an envelope those of
        the combination shown, if one is, as the tables have them. Returns whether they were
        written."""
        if self._results() is None:
            self.dialogs.info("Export results", "Run the analysis first, then export its "
                              "results.")
            return False
        results = self._displayed()
        path = self.dialogs.save_path(
            "Export results", Path(self._folder()) / f"{self._results_stem('results')}.csv",
            CSV_FILES, "csv")
        if not path:
            return False
        project = self.session.project
        report = replace(project, settings=project.study_settings(project.studies[
            self.current_study]))
        try:
            reports.write_csv(results, report, path)
        except OSError as exc:
            self.dialogs.error("Couldn't export", str(exc))
            return False
        self.status(f"Results saved to {path}")
        return True

    def save_animation(self):
        """Save the mode shape the 3D view shows as an animated GIF (Results ▸ Animation):
        the Save animation dialog asks what to save, then the file; the frames are drawn off
        screen, one of each phase of the shape's cycle, which leaves the window's own view
        as it was. Esc or Cancel in the progress window stops it. Returns whether it was
        saved."""
        if self.view.animation_off_reason():
            return False
        viewport = self.view.viewport
        info = AnimationInfo(self.view.animation_shape(), viewport.pixel_size(),
                             self.view.frames())
        options = self.dialogs.animation(self.animation_options, info)
        if options is None:
            return False
        options = self.animation_options = options.clamped()
        width, height = motion.pixel_size(options.size, info.view)
        frames = motion.length(info.cycle, options.cycles)
        if motion.too_large(width, height, frames):
            self.dialogs.error("Couldn't save the animation",
                               motion.too_large_text(width, height, frames))
            return False
        stem = file_stem(self.session.project.title)
        path = self.dialogs.save_path(
            "Save animation",
            Path(self._folder()) / f"{stem} {file_stem(self.view.picture_name())}.gif",
            GIF_FILES, "gif")
        if not path:
            return False
        path = gif_name(path)
        playing = self.view.playing
        self.view.pause()  # the view's own drawing waits while the frames are drawn
        try:
            with waiting():
                self._write_animation(path, viewport, info, options)
        except gifwriter.Cancelled:
            self.status("Animation not saved: stopped.")
            return False
        except Exception as exc:  # a file or drawing problem mustn't take the window down
            LOG.exception("The animation couldn't be saved")
            self.dialogs.error("Couldn't save the animation",
                               f"The animation couldn't be saved:\n\n{exc}")
            return False
        finally:
            if playing:
                self.view.play()
        self.status(f"Animation saved to {path}")
        return True

    def _write_animation(self, path, viewport, info, options):
        """Draw the frames of the animation ``options`` ask for of ``viewport``, and write
        them to the GIF ``path``, with a progress window that stops it."""
        size = motion.pixel_size(options.size, info.view)
        indexes = motion.frame_indexes(info.cycle, options.cycles)
        progress = QProgressDialog("Drawing the frames…", "Cancel", 0, 100, self)
        progress.setWindowTitle("Saving the animation")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(400)  # one that ends at once doesn't flash a window
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        self.animation_progress = progress

        def advance(done, total):
            progress.setValue(min(100 * done // total, 99))
            if done >= total - 1:
                progress.setLabelText("Writing the file…")
            QApplication.processEvents()
            return not progress.wasCanceled()

        source = None
        try:
            source = viewport.frame_source(size, options.legend, options.card)
            gifwriter.write_gif(path, indexes, source.frame, motion.delay_cs(options.rate),
                                options.loop, source.legend_colours, advance)
        finally:
            if source is not None:
                source.close()
            self.animation_progress = None
            progress.close()
            progress.deleteLater()

    def save_image(self):
        """Save a picture of the 3D view, as it shows, to a PNG file that the person picks
        (Results ▸ Image), with smoother lines than the view is drawn with, as the Tk
        window's toolbar saves its figure. A name that doesn't end in .png gets it
        (png_name). Returns whether it was saved."""
        if not self.view.capture_action.isEnabled():
            return False  # nothing drawn to save, as for a new project
        stem = file_stem(self.session.project.title)
        path = self.dialogs.save_path(
            "Save image",
            Path(self._folder()) / f"{stem} {file_stem(self.view.picture_name())}.png",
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
