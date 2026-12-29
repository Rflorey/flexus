"""The 3D view tab: the 3D view of the project and its results, with the cards over it that the
mockups draw, and the commands the ribbon and the bottom panel give it.

What the view shows is chosen on the Results ribbon: the quantity (Displacement, Stress, one of
the six member forces of the Forces menu, drawn as a diagram on every member
(flexus.app.diagrams) with its key and the labels of its largest peaks in place of the colour
legend (flexus.gui.qt.diagramcards), or the mode or buckling shape), whether a shape is drawn
deformed, with the undeformed model faint behind it, how much its movements are exaggerated
(Scale: Auto, or a number), and the labels. Over the view stand the study card (which study
and step the view shows, with the Result quantity and Deformation menus, kept in step with the
ribbon's commands: the tab's own state is the one source of both; flexus.gui.qt.studycard),
or over the model, where a project has several load cases or any combination, the card that says
which loads it is shown with, which the window keeps (flexus.gui.qt.loadscard), or over the
design data, how long the members are when they buckle, a card that says what its colours and
lines mean, and a chip on each half wave (flexus.gui.qt.designcards); the view cube
(the Front, Left and Top faces look at the model from there; flexus.gui.qt.viewcube), the colour
legend of a result and the viewport's tools (the views, Zoom to fit, Show or hide items, Capture
viewport image), in flexus.gui.qt.overlays; the stepper in the bottom panel
(flexus.gui.qt.stepper) steps through the modes, and Play animates the shape on the view. The
tools' Lines | Solid, and Ctrl+L, draw the members as the solids their sections make
(flexus.app.solids): the model, the shapes, and the Stress as the normal stress at each point of
the solids' surface, on the deflected shape; a model too large for that is drawn as lines, and
the window's status bar says so, as it says that a typed-in section is drawn as a square.
flexus.app.views has the rules: which views there are, what a mode is called, what an
exaggeration typed in counts as, and each result's title. After a run, a view of the model turns
to the deflected shape, as in the Tk app. Each result is worked out once for the results it is
of, by revision, view, mode and lines or solids, so going back to one is quick; and the
project's scene is worked out once, not each time something else is chosen: with other loads,
only its arrows are made again.

The tab decides how the project is first seen: as in the Tk app, a planar frame from the
front and anything else in 3D, and, which is new, labelled only if it is small enough
(viz.LABEL_LIMIT). A project drawn again after a change keeps the view as it was turned, the
labels and the selection, as the Tk app's does after an edit, but turns to the front when it
becomes a planar frame, and back to 3D when it stops being one. The viewport
(flexus.gui.qt.viewport) draws it. The viewport is made only once the window has shown,
since loading VTK and PyVista and making an OpenGL context take seconds, and until then the
tab says it is loading. Whatever goes wrong in drawing, the tab says so in place of the
view, and the rest of the window carries on.
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import replace

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence, QRegion
from PySide6.QtWidgets import QLabel, QMenu, QStackedWidget, QVBoxLayout, QWidget

import numpy as np

from ...app import designview, diagrams, solids
from ...app.stale import grey as greyed
from ...app import dimensions as dims
from ...app import views as rules
from ...core import units
from ...core.design.lengths import AXES
from ...core.model.project import StudyLoads
from ...app import viz
from .. import palette
from . import look
from .look import rounded_region
from .chrome import ICON
from .designcards import DesignCard, LengthChip
from .diagramcards import DiagramKey, PeakLabel, SelectionTag
from .dimensionviews import DimensionChip, ScaleBar
from .loadscard import LoadsCard
from .overlays import EDGE, LEGEND_TOP, LINES, SOLID, SOLID_TIP, TOOLS_BOTTOM, Legend, Tools
from .studycard import (CARD_LEFT, CARD_ROOM, CARD_TOP, DIAGRAM_SCALE_LABEL, SCALE_LABEL,
                        StudyCard)
from .viewcube import RIGHT as CUBE_RIGHT
from .viewcube import SIZE as CUBE_SIZE
from .viewcube import TOP as CUBE_TOP
from .viewcube import ViewCube

LOADING = "Loading the 3D view…"
#: In place of the view while the project has no nodes, as in the Tk app.
EMPTY = "Add nodes and members to see the model here."
#: What each view button shows, with its key.
VIEW_TIPS = {"3D": "See the model from above and to one side (key 1)",
             "Front": "Look along Y, at the X–Z plane (key 2)",
             "Top": "Look down Z, at the X–Y plane (key 3)",
             "Side": "Look along X, at the Y–Z plane (key 4)"}
#: How each quantity of the Results ribbon is named, and with which icon: the result of the
#: 3D view it shows, as flexus.app.views names them.
QUANTITIES = {rules.DEFLECTED: ("Displacement", "disp"), rules.STRESS: ("Stress", "stress"),
              rules.MODES: ("Mode shape", "sModal"),
              rules.BUCKLING: ("Buckling shape", "sBuckling")}
#: What the Stress is called where it is drawn on the members' solids, as the normal stress at
#: each point of their surface, as the SolidStress mockup's study card calls it.
NORMAL_STRESS = "Normal stress"
#: What each result is of, which the study card names first: the study, as the Browser does.
STUDY_NAMES = {rules.DEFLECTED: "Static", rules.STRESS: "Static", rules.MODES: "Modal",
               rules.BUCKLING: "Buckling", **dict.fromkeys(rules.FORCES, "Static")}
#: The icon of the member forces, on the ribbon's Forces button and in the card's Result quantity.
FORCES_ICON = "forces"
#: What the Forces menu lists, in groups as the Diagrams mockup's has them.
FORCE_GROUPS = (("N", "Vy", "Vz"), ("T",), ("My", "Mz"))
#: The icons of the cameras of the View tab, by view.
CAMERAS = {"3D": "cube", "Front": "viewFront", "Top": "viewTop", "Side": "viewSide"}
#: What the ribbon and the tools call each camera, where it isn't its own name: the mockups
#: say Right of the one that looks along X.
CAMERA_NAMES = {"Side": "Right"}
#: What the Deformation and Scale menus offer, as the mockups' do: Auto, then the factors, then
#: a number of one's own (OTHER_SCALE). A number typed in works as well.
SCALES = (rules.AUTO, "1", "10", "50", "100")
#: What Show or hide items lists, in order: the key of each and its name.
ITEMS = (("supports", "Supports"), ("loads", "Loads"), ("labels", "Labels"),
         ("undeformed", "Undeformed model"))
#: What the Scale menu offers besides Auto and the factors: a number of one's own.
OTHER_SCALE = "Other…"
#: How many results the tab keeps once worked out, the latest shown: going back to one is
#: quick, but a mode of a large model holds megabytes, 32 bytes for each point drawn, and
#: there may be 30 modes and as many buckling shapes to step through.
KEPT = 8
#: What Animation's tip says while it is on.
ANIMATION_TIP = ("Save the mode shape the view shows as an animated GIF, to play in a browser, "
                 "Word or PowerPoint")
#: A dimension drawn shorter than this many px on the screen, as one along the line of sight,
#: is left out, line and value.
MIN_DIMENSION_PX = 10
#: Half waves whose crest is within this many px of the height of its foot on the screen bow
#: neither up nor down there: their chips stand above it and below it in turn.
LEVEL_PX = 1.0
#: How long a mode shape takes to go through its cycle while it plays, in seconds, and how
#: long the timer waits between looks at the clock, in ms, about 30 times a second. The
#: frame drawn comes from the clock, so a slow frame is passed over, not drawn late.
PERIOD, FRAME_MS = 2.4, 33
LOG = logging.getLogger("flexus.gui")


class ViewTab(QWidget):
    """The 3D view tab: the 3D view, or a message in its place, with the legend and the
    tools over it.

    ``viewports`` makes the 3D view, given the tab as its parent: by default
    viewport.make_viewport, the best the display allows. Tests give it one of their own.

    The commands the ribbon shows are the tab's actions: ``quantity_actions`` (one for each
    result, as a choice of at most one), ``deformed_action``, ``ghost_action``,
    ``labels_action``, ``scale_action`` (with ``scale_menu``), ``capture_action`` and
    ``camera_actions``. The window puts them on the ribbon; the tab keeps them on, off, ticked
    and shown as what is drawn says.

    The window shows the tab in a card, so the view is shown only inside the tab's corners,
    rounded as the look rounds a card's inside its border (see _clip_view).
    """

    #: A click in the view: ("node", id) or ("member", id), or None off the model.
    picked = Signal(object)
    #: Delete was pressed in the view: the window deletes what is selected.
    deleteRequested = Signal()
    #: Capture viewport image was pressed: the window asks where, then calls save_image.
    saveRequested = Signal()
    #: Animation was pressed: the window asks what to save, then draws the frames.
    animationRequested = Signal()
    #: What the view shows changed, or its mode: the view and the mode, from 0, whatever
    #: chose it, the ribbon, the stepper, the window or a new project.
    shownChanged = Signal(str, int)
    #: The mode shape started or stopped playing.
    playingChanged = Signal(bool)
    #: The person asked for a scale of their own (Scale ▸ Other…): the window asks which.
    scaleRequested = Signal()
    #: The camera was zoomed or fitted: how large the model is drawn, in percent.
    zoomChanged = Signal(int)
    #: Run (F5) on the study card, over results that are out of date, was pressed.
    runRequested = Signal()
    #: Undo on that card was pressed: how many edits to take back, in one go.
    undoRequested = Signal(int)
    #: A combination of the envelope shown was chosen on that card, by its place from 0, or
    #: None, the envelope itself: the window keeps which is shown, and gives its results.
    combinationChosen = Signal(object)
    #: Loads to show the model with were chosen on the card over it, a StudyLoads: the window
    #: keeps which are shown, and has the tab show them (show_loads).
    loadsChosen = Signal(object)
    #: The members are drawn as solids (True) or as lines (False), as the person chose.
    solidChanged = Signal(bool)
    #: What the window's status bar should say of the drawing, once: that a typed-in section
    #: is drawn as a square, or that a model is too large to draw as solids.
    noted = Signal(str)

    def __init__(self, viewports=None, parent=None):
        super().__init__(parent)
        self._viewports = viewports
        #: The 3D view, once it is made; see viewport.Viewport.
        self.viewport = None
        #: Why the 3D view couldn't be made, if it couldn't.
        self.failure = None
        self.project = None
        #: The results of the project as it is, or None; the revision of the project they
        #: are of; and the viz.ResultGeometry they are drawn on, once worked out.
        self.results = self.revision = self.geometry = None
        #: None while the results are the project's; for results that an edit made out of date,
        #: which are drawn greyed, (how many undos reach the state they were solved for, 0 if
        #: none does; the Undo button's tip).
        self.stale = None
        self._tinted = None  # the colours given the viewport for results out of date, if any
        #: The loads the results are of (flexus.app.views.Loads), which the study card names.
        self.loads = rules.Loads()
        #: Those the model is shown with (flexus.app.views.ModelLoads), which the card over it
        #: names, or None where the project has no others to choose.
        self.model_loads = None
        #: What is shown: flexus.app.views.MODEL or a result.
        self.show = rules.MODEL
        #: The mode chosen in Mode shapes and in Buckling shapes, from 0.
        self.modes = dict.fromkeys((rules.MODES, rules.BUCKLING), 0)
        #: The view chosen last: "3D", "Front", "Top" or "Side".
        self.view = "3D"
        #: Whether the nodes, members and loads are labelled.
        self.labels = False
        #: Whether the members are drawn as the solids their sections make (Lines | Solid).
        self.solid = False
        #: The solids.Shapes worked out, of the project's members and of the results':
        #: whether of the project -> (the results or None, member ids, Shapes).
        self._shapes = {}
        self._solid_scene = None  # (scene, the scene with its members' solids)
        self._noted = ""         # what noted said last, so it is said once
        #: Whether a shape is drawn deformed, and with its undeformed model faint behind it,
        #: and which of "supports" and "loads" are hidden.
        self.deformed = self.ghost = True
        self.hidden = set()
        #: What the Scale says: Auto or a number as typed, as flexus.app.views.exaggeration
        #: counts it.
        self.scale_text = rules.AUTO
        #: What the diagram scale says: Auto, or a number of display units to the metre.
        self.diagram_scale = diagrams.AUTO
        #: The frame of the mode shape playing, or the last, from 0.
        self.phase = 0
        #: What it last said it shows, (view, mode), by shownChanged.
        self._told = (rules.MODEL, 0)
        #: What is selected: ("node" | "member" | "members", key), or None; and whether the design
        #: data shows the buckling lengths of the members it marks (highlight).
        self.selection = None
        self.shows_lengths = True
        self._scene = None       # the project's viz.Scene, once worked out
        self._scene_loads = None  # and the loads it has, a StudyLoads
        self._planar = None      # whether it is a planar frame, as last drawn
        self._sequences = {}     # (revision, show, mode) -> viz.FrameSequence, the latest last
        self._exaggerated = None  # (sequence, scale) as last drawn, for a shape
        self._stacked = None     # (results, diagrams.Stack): every member's forces, once
        self._made = {}          # (revision, view, scale) -> diagrams.Diagram, the latest last
        self._diagram = None     # the diagrams.Diagram as last drawn, for a force
        self._peaks_at = None    # where the peak labels stand, to leave them be if unchanged
        self._chip_sized = None  # (peaks, look, sizes) of the chips last measured
        self._member_peaks = None  # (diagram, member, peaks) of the member selected last
        self._tagged = None      # where the selected member's tag stands, to leave it be
        self._design = None      # the designview.DesignView as last drawn, for the design data
        self._chips_at = None    # where the chips on its half waves stand, to leave them be
        self._sent = None        # the display the viewport was last given
        #: Whether View ▸ Show draws the overall dimensions, and the scale bar; the dimensions
        #: last given the viewport; and where the chips and the bar stand, to leave them be.
        self.show_dimensions, self.show_scale_bar = False, True
        self._dimensions_sent = None
        self._hidden_sent = frozenset()  # the axes of the dimensions the viewport leaves out
        self._extras_at = None
        self._starting = False
        self._failed = False  # the last drawing failed, and its message shows
        #: The look's colours for the view (render3d.DEFAULT_COLORS's names), once given.
        self.colors = {}
        #: The colour of the messages on the tab's card, a QColor, once given.
        self.message_color = None
        #: The radius of the tab's corners, which the view is clipped to: a card's inside
        #: its border, in the look shown when the colours were last given; square till then.
        self.corner_radius = 0.0
        #: The clock that playing goes by, and how far into its cycle playing started.
        self.clock = time.monotonic
        self._playing = False
        self._started = 0.0
        self._timer = QTimer(self, interval=FRAME_MS)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self.card = None  # the study card, once the commands it shows are made
        self._build_actions()
        self.message = QLabel(LOADING)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.pages = QStackedWidget(self)
        self.pages.addWidget(self.message)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.pages, 1)
        self.legend = Legend(self)
        self.key = DiagramKey(self)
        self._diagram_menu = QMenu(self)  # made once, refilled each time it opens
        self.key.scaleRequested.connect(self._show_scale)
        self.peaks = [PeakLabel(self) for _ in range(diagrams.LABELS)]
        self._measure = PeakLabel(self)  # to say how wide a chip is, never shown
        self.tag = SelectionTag(self)    # the selected member's number, over its middle
        self.length_chips = [LengthChip(self) for _ in AXES]  # on the half waves of a member
        self.chips = [DimensionChip(self) for _ in "xyz"]
        self.scale_bar = ScaleBar(self)
        # Made in the order the keyboard goes through them, as the mockups' document has
        # them: the card, of which only one is up, the cube, then the tools.
        self.design_card = DesignCard(self)
        self.loads_card = LoadsCard(self)
        self.loads_card.loadsChosen.connect(self.loadsChosen)
        self.card = StudyCard(self)
        self.card.quantityChosen.connect(self.choose)
        self.card.scaleRequested.connect(self._show_scale)
        self.card.combinationChosen.connect(self.combinationChosen)
        self.card.runRequested.connect(self.runRequested)
        self.card.undoRequested.connect(self.undoRequested)
        self.cube = ViewCube(self)
        self.cube.viewChosen.connect(self.set_view)
        self.cube.hide()
        self.tools = Tools(self)
        self.tools.viewChosen.connect(self._tool_chosen)
        self.tools.membersChosen.connect(lambda choice: self.set_solid(choice == SOLID))
        self.tools.itemsRequested.connect(self._show_items)
        self.tools.captureRequested.connect(self.saveRequested)
        self.tools.hide()
        self._offer()
        self._sync_actions()

    # ---- the commands --------------------------------------------------------------------
    def _action(self, text, tip, icon=None, checkable=False, checked=False):
        action = QAction(text, self)
        action.setIconText(text)
        action.setToolTip(tip)
        action.setCheckable(checkable)
        action.setChecked(checked)
        if icon is not None:
            action.setProperty(ICON, icon)
        return action

    def _build_actions(self):
        """Make the commands the ribbon and the cards give the view."""
        self.quantity_group = QActionGroup(self)
        self.quantity_group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        self.quantity_actions = {}
        tips = {rules.DEFLECTED: "Colour the members by how far they move, drawn deformed",
                rules.STRESS: "Colour the members by the stress in them",
                rules.MODES: "Show a natural mode shape, with its frequency",
                rules.BUCKLING: "Show a buckling shape, with its load factor"}
        for show, (name, icon) in QUANTITIES.items():
            action = self._action(name, f"{tips[show]}. Choose it again to see the model.",
                                  icon, checkable=True)
            action.triggered.connect(lambda checked, show=show: self._quantity_chosen(show,
                                                                                      checked))
            self.quantity_group.addAction(action)
            self.quantity_actions[show] = action
        self.forces_menu = QMenu("Forces", self)
        self.force_group = QActionGroup(self)
        self.force_group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        self.force_actions = {}
        by_key = {force.key: force for force in diagrams.FORCES}
        for number, group in enumerate(FORCE_GROUPS):
            if number:
                self.forces_menu.addSeparator()
            for key in group:
                force = by_key[key]
                action = self.forces_menu.addAction(force.name)
                action.setCheckable(True)
                self.force_group.addAction(action)
                self.force_actions[force.name] = action
                action.triggered.connect(lambda checked, name=force.name:
                                         self.choose(name if checked else rules.MODEL))
        self._set_force_tips()
        self.forces_action = self.forces_menu.menuAction()
        self.forces_action.setCheckable(True)
        self.forces_action.setIconText("Forces")
        self.forces_action.setProperty(ICON, FORCES_ICON)
        self.forces_action.setToolTip("Draw a member force, such as the bending moment, along "
                                      "every member")
        self.quantity_group.addAction(self.forces_action)
        self.deformed_action = self._action(
            "Deformed", "Draw a shape moved, as the Scale says, and not where the members stand",
            "deformed", checkable=True, checked=True)
        self.deformed_action.toggled.connect(self.set_deformed)
        self.ghost_action = self._action(
            "Undeformed ghost", "Draw the members where they stand, faint, behind a shape",
            "ghost", checkable=True, checked=True)
        self.ghost_action.toggled.connect(self.set_ghost)
        self.labels_action = self._action(
            "Labels", "Label the nodes and members with their numbers, and the loads with "
            "their values", "labels", checkable=True)
        self.labels_action.toggled.connect(self.set_labels)
        self.dimensions_action = self._action(
            "Dimensions", "Draw the model's length, width and height on it, in the units shown",
            "dims", checkable=True)
        self.dimensions_action.toggled.connect(self.set_dimensions)
        self.scale_bar_action = self._action(
            "Scale bar", "Show a bar of a round length in the corner of the view, which is "
            "that long wherever it is drawn", "scaleBar", checkable=True, checked=True)
        self.scale_bar_action.toggled.connect(self.set_scale_bar)
        self.scale_menu = QMenu("Scale", self)
        # Not exclusive: the tab ticks the one entry the Scale says (_sync_scale_menu), which
        # an exclusive group, blind to what is ticked with its signals blocked, would not undo.
        self.scale_group = QActionGroup(self)
        self.scale_group.setExclusionPolicy(QActionGroup.ExclusionPolicy.None_)
        self.scale_actions = {}
        for text in (*SCALES, OTHER_SCALE):
            shown = text if text in (rules.AUTO, OTHER_SCALE) else f"×{text}"
            action = self.scale_menu.addAction(shown)
            action.setCheckable(True)
            action.setData(text)
            self.scale_group.addAction(action)
            self.scale_actions[text] = action
            action.triggered.connect(lambda _checked=False, text=text: self._scale_chosen(text))
        self.scale_action = self.scale_menu.menuAction()
        self.scale_action.setText("Scale")
        self.scale_action.setIconText("Scale")
        self.scale_action.setProperty(ICON, "ruler")
        self.scale_action.setToolTip(
            "How many times larger than they are a shape's movements are drawn: Auto draws "
            "the largest at 12% of the model's size")
        self.capture_action = self._action(
            "Image", "Save a picture of the view as a PNG file, with smoother lines than it "
            "is drawn with here", "image")
        self.capture_action.setIconText("Image")
        self.capture_action.setStatusTip("Capture viewport image")
        self.capture_action.triggered.connect(lambda _checked=False: self.saveRequested.emit())
        self.animation_action = self._action("Animation", ANIMATION_TIP, "animation")
        self.animation_action.triggered.connect(
            lambda _checked=False: self.animationRequested.emit())
        self.camera_actions = {}
        for name, icon in CAMERAS.items():
            action = self._action(CAMERA_NAMES.get(name, name),
                                  f"{VIEW_TIPS[name]}. F fits the model to the window again, "
                                  "seen from the same direction.", icon)
            action.triggered.connect(lambda _checked=False, name=name: self.set_view(name))
            self.camera_actions[name] = action
        # Lines | Solid: the tools' control, and Ctrl+L, which the window gives its keys to.
        self.solid_action = self._action(SOLID, SOLID_TIP, checkable=True)
        self.solid_action.setShortcut(QKeySequence("Ctrl+L"))
        self.solid_action.toggled.connect(self.set_solid)
        self.items_menu = QMenu("Show or hide items", self)
        self.item_actions = {}
        for key, name in ITEMS:
            action = self.items_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(key != "labels")  # all shown, but the labels, till asked for
            action.toggled.connect(lambda on, key=key: self._item_toggled(key, on))
            self.item_actions[key] = action
        self._sync_scale_menu()

    def _set_force_tips(self):
        """Say, in each force's tip, the unit it is drawn in now."""
        for force in diagrams.FORCES:
            self.force_actions[force.name].setToolTip(
                f"Draw {force.name} on every member, in {force.unit}")

    def set_dimensions(self, on):
        """Draw the model's overall dimensions, or stop: View ▸ Show ▸ Dimensions."""
        self.show_dimensions = bool(on)
        _set_checked(self.dimensions_action, self.show_dimensions)
        self._send_dimensions(True)
        self._extras_at = None
        self._place_extras()

    def set_scale_bar(self, on):
        """Show the scale bar, or hide it: View ▸ Show ▸ Scale bar."""
        self.show_scale_bar = bool(on)
        _set_checked(self.scale_bar_action, self.show_scale_bar)
        self._extras_at = None
        self._place_extras()

    def units_changed(self):
        """The units in use (flexus.core.units) changed: show every value in them. What was
        worked out in the old ones goes, and a diagram scale, which is a number of the old
        force unit to the metre, goes back to Auto. Nothing is drawn again but what says a
        value, as the model and the colours of a result are the same."""
        self._sequences, self._made, self._chip_sized = {}, {}, None
        self.diagram_scale = diagrams.AUTO
        self._set_force_tips()
        self._extras_at = None
        if self.viewport is None or self.project is None:
            self._sync_card()
            return
        if self.show in rules.FORCES or self.show == rules.DESIGN:
            self._draw()
            return
        if self.show != rules.MODEL and self._exaggerated is not None:
            self._exaggerated = (self._sequence(), self._exaggerated[1])
            self.viewport.set_sequence(self._exaggerated[0])
        if self.show == rules.MODEL and self.labels:  # which say the loads' values
            self._change(lambda: self.viewport.set_labels(True))
        self._sync_actions()
        self._sync_overlays()

    def set_study(self, views):
        """Offer the quantities of ``views``, the results of the study that is current, on
        the ribbon, and leave the others off it: "hidden until it works" applies to a result
        whose study isn't the one shown."""
        for show, action in self.quantity_actions.items():
            action.setVisible(show in views)
        self.forces_action.setVisible(any(show in views for show in rules.FORCES))
        self._sync_card()

    def _sync_actions(self):
        """Turn the commands on or off, and tick them, by what is drawn: a quantity is on
        where the results have it, ticked while it is the view; a shape alone is deformed,
        and has its original position, and a scale; a drawing alone is labelled, captured and
        has its items hidden."""
        available = rules.available(self.results)
        shape = self._is_shape()
        # Usable where there is a view to turn, even after a drawing that failed, which the
        # next change tries again; a picture is only there to save where one was drawn.
        usable = self.viewport is not None and self.viewport.kind != "none"
        drawn = usable and not self._failed
        for show, action in self.quantity_actions.items():
            action.setEnabled(show in available)
            _set_checked(action, show == self.show)
        self.forces_action.setEnabled(any(show in available for show in rules.FORCES))
        _set_checked(self.forces_action, self.show in rules.FORCES)
        for show, action in self.force_actions.items():
            action.setEnabled(show in available)
            _set_checked(action, show == self.show)
        self.deformed_action.setEnabled(shape)
        # The ghost is what stands behind a shape drawn deformed: with that off, it draws nothing.
        self.ghost_action.setEnabled(shape and self.deformed)
        self.scale_action.setEnabled(shape)
        _set_checked(self.deformed_action, self.deformed)
        _set_checked(self.ghost_action, self.ghost)
        _set_checked(self.labels_action, self.labels)
        self.labels_action.setEnabled(usable)
        self.capture_action.setEnabled(drawn and bool(self._scene is not None
                                                      and self._scene.node_ids))
        why = self.animation_off_reason()
        self.animation_action.setEnabled(why == "")
        self.animation_action.setToolTip(why or ANIMATION_TIP)
        for action in self.camera_actions.values():
            action.setEnabled(usable)
        self.tools.setEnabled(usable)
        for key, action in self.item_actions.items():
            if key in ("supports", "loads"):
                _set_checked(action, key not in self.hidden)
            elif key == "labels":
                _set_checked(action, self.labels)
            else:
                _set_checked(action, self.ghost)
        self.item_actions["undeformed"].setEnabled(shape and self.deformed)
        # A force diagram draws no loads, nor do the buckling lengths, so there is nothing for
        # the item to show or hide.
        self.item_actions["loads"].setEnabled(self.show not in (*rules.FORCES, rules.DESIGN))
        self._sync_card()

    def _sync_scale_menu(self):
        """Tick what the Scale says: its entry, or Other where it is a number of its own."""
        text = self.scale_text if self.scale_text in self.scale_actions else OTHER_SCALE
        for key, action in self.scale_actions.items():
            _set_checked(action, key == text)
        self._sync_card()

    def _sync_card(self):
        """Have the study card say what the tab shows: the study and the step on its first
        line, the quantities of the study current, the one shown, for a shape the scale, and of an
        envelope the combination shown. It is all read from the tab's own state, which the
        ribbon's commands share, so the two are never apart."""
        if self.card is None:
            return
        show = rules.BUCKLING if self._has_none() else self.show
        if show not in STUDY_NAMES:
            self.card.hide_card()
            return
        available = rules.available(self.results)
        quantities = []
        for key in (rules.DEFLECTED, rules.STRESS, *rules.FORCES, rules.MODES, rules.BUCKLING):
            if key in rules.FORCES:
                offered = self.forces_action.isVisible() and key in available
                entry = (key, key, FORCES_ICON)
            else:
                action = self.quantity_actions[key]
                offered = action.isVisible() and action.isEnabled()
                entry = (key, *QUANTITIES[key])
                if key == rules.STRESS and self._normal_stress():
                    entry = (key, NORMAL_STRESS, QUANTITIES[key][1])
            if key == self.show or offered:
                quantities.append(entry)
        scale, label, scale_on = None, SCALE_LABEL, True
        if (show in rules.FORCES and self._diagram is not None
                and self._diagram.force.name == show):
            label = DIAGRAM_SCALE_LABEL
            force = self._diagram.force
            texts = [diagrams.AUTO] + [diagrams.per_metre_text(force, value) for value
                                       in self._diagram_scales()]
            scale = (diagrams.per_metre_text(force, self._diagram.per_metre), texts)
            scale_on = self._diagram.peak > 0  # nothing is drawn, so no scale changes anything
        elif self._is_shape():
            texts = [text if text == rules.AUTO else f"×{text}" for text in SCALES]
            typed = self.scale_text.strip()
            shown = rules.AUTO if typed.lower() in ("", rules.AUTO.lower()) else f"×{typed}"
            scale = (shown, texts)
        self.card.show_card(self._card_pieces(show), quantities, show, scale, label, scale_on,
                            self.stale, self.loads.combinations, self.loads.place)

    def _has_none(self):
        """Whether the combination shown of an envelope has no result to draw, as one with no
        member in compression has no buckling shape: the study card stays, over the model, to say
        why and to choose another."""
        return (self.show != rules.DESIGN and self.loads.place is not None
                and rules.available(self.results) == [rules.MODEL])

    def _card_pieces(self, show):
        """What the study card's first line says while the tab shows ``show``: the study and
        the loads it applies, the mode ("12.35 Hz", or "factor 4.21"), and under an envelope the
        combination that the shape drawn is of, "ULS-2 governs"."""
        study, name = STUDY_NAMES[show], self.loads.name
        pieces = [(f"{study} — {name}", "head")]
        if show in self.modes:
            if name == rules.LOAD_CASE:
                pieces = [(study, "head")]
            _, count, index, detail = rules.stepping(self.results, show, self.modes[show])
            pieces += [("·", "dot"), (f"Mode {index + 1} of {count}", "step"), ("·", "dot"),
                       (detail, "mono")] if count else [
                           ("·", "dot"), (rules.lacking(self.results), "step")]
        governs = rules.governing(self.results, show,
                                  show == rules.STRESS and self._normal_stress())
        if governs is not None:
            pieces += [("·", "dot"), (governs[1], "step")]
        return pieces

    def _show_scale(self):
        """Open the Scale menu, which the ribbon has too, below the card's Deformation; for a
        force diagram, the menu of its scales, below the card's Scale or the key's."""
        if self.show in rules.FORCES:
            if not self._diagram.peak > 0:
                return  # a force that is 0 everywhere has no scale to change
            menu = self.diagram_menu()
            if self.sender() is self.key:
                at = self.key.mapToGlobal(self.key.scale_rect().bottomLeft())
                menu.popup(at - QPoint(0, menu.sizeHint().height() + self.key.scale_rect()
                                       .height() + 4))
            else:
                button = self.card.scale
                menu.popup(button.mapToGlobal(button.rect().bottomLeft()))
            return
        button = self.card.scale
        self.scale_menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def _diagram_scales(self):
        """The scales the key and the card offer for the diagram shown: the round numbers
        around the one Auto draws with, display units to the metre."""
        stacked = self._diagram_stack()
        auto = diagrams.auto_per_metre(self._diagram.peak, stacked.size)
        return diagrams.presets(auto)

    def diagram_menu(self):
        """The menu of the diagram's scales: Auto, then "1 m = 4.5 kN·m" and the like, the one
        in use ticked. It is filled afresh each time, as what it offers goes by the diagram."""
        menu = self._diagram_menu
        menu.clear()
        force = self._diagram.force
        auto = self.diagram_scale == diagrams.AUTO
        entries = [(diagrams.AUTO, diagrams.AUTO, auto)]
        for value in self._diagram_scales():
            on = not auto and abs(float(self.diagram_scale) - value) <= 1e-9 * value
            entries.append((diagrams.per_metre_text(force, value), f"{value:g}", on))
        for text, scale, on in entries:
            action = menu.addAction(text)
            action.setCheckable(True)
            action.setChecked(on)
            action.triggered.connect(lambda _checked=False, scale=scale:
                                     self.set_diagram_scale(scale))
        return menu

    def _quantity_chosen(self, show, checked):
        """A quantity was chosen on the ribbon, or chosen again to be turned off, which
        shows the model."""
        self.choose(show if checked else rules.MODEL)

    def _scale_chosen(self, text):
        if text == OTHER_SCALE:
            self._sync_scale_menu()  # stays as it was until the person gives a number
            self.scaleRequested.emit()
        else:
            self.set_scale_text(text)

    def _item_toggled(self, key, on):
        """An entry of Show or hide items was ticked or unticked."""
        if key == "labels":
            self.set_labels(on)
        elif key == "undeformed":
            self.set_ghost(on)
        elif on:
            self.hidden.discard(key)
            self._send_display(True)
        else:
            self.hidden.add(key)
            self._send_display(True)

    def _show_items(self):
        """Open Show or hide items above the tools' button."""
        button = self.tools.items
        height = self.items_menu.sizeHint().height()
        self.items_menu.popup(button.mapToGlobal(QPoint(0, -height - 4)))

    def _tool_chosen(self, key):
        """A view button of the tools: "fit", "iso" (the 3D view) or a view's name."""
        if key == "fit":
            self.fit()
        else:
            self.set_view("3D" if key == "iso" else key)

    # ---- the tab itself ------------------------------------------------------------------
    def showEvent(self, event):  # noqa: N802 (Qt's name)
        super().showEvent(event)
        if self.viewport is None and self.failure is None and not self._starting:
            self._starting = True
            if self.window().testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
                QTimer.singleShot(0, self._start)  # it never paints
            else:
                # Once the window shows that the view is loading: it would stay blank
                # meanwhile if the view were made before its first paint, which comes later.
                self.message.installEventFilter(self)

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.message and event.type() == QEvent.Type.Paint:
            self.message.removeEventFilter(self)
            QTimer.singleShot(0, self._start)
        elif (event.type() == QEvent.Type.Resize and self.viewport is not None
              and watched is self.viewport.widget):
            self._clip_view()  # its corners have moved
        return False

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.place_overlays()

    def _start(self):
        """Make the 3D view and draw the project in it, unless the window closed first."""
        self._starting = False
        if self.viewport is not None or self.failure is not None or not self.isVisible():
            return
        make = self._viewports
        try:
            if make is None:
                from .viewport import make_viewport as make  # loads VTK and PyVista
            viewport = make(self)
        except Exception as exc:  # whatever it is, the rest of the window works without
            LOG.exception("The 3D view couldn't start")
            self.failure = str(exc)
            self._say(f"The 3D view couldn't start: {exc}")
            return
        LOG.info("The 3D view is %s", viewport.kind)
        self.viewport = viewport
        if self.colors:
            viewport.set_colors(**self.colors)
        if self.message_color is not None and hasattr(viewport, "color_text"):
            viewport.color_text(self.message_color)
        self.pages.addWidget(viewport.widget)
        viewport.widget.installEventFilter(self)  # to clip it again as it is resized
        self._clip_view()
        viewport.picked.connect(self._picked)
        if hasattr(viewport, "deleteRequested"):
            viewport.deleteRequested.connect(self.deleteRequested)
        viewport.viewChanged.connect(self._view_changed)
        if hasattr(viewport, "rendered"):
            viewport.rendered.connect(self._place_peaks)  # the camera may have moved
        if hasattr(viewport, "zoomChanged"):
            viewport.zoomChanged.connect(self.zoomChanged)
        viewport.keep_clear(self._boxes)
        if viewport.kind == "interactive":
            # VTK draws the interactive view in a window of its own, which only a window of
            # the card's own stands over.
            for card in (self.legend, self.key, self.tools, self.card, self.loads_card,
                         self.design_card, self.cube, *self.peaks, self.tag, *self.length_chips,
                         *self.chips, self.scale_bar):
                card.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self._sent = None
        self._sync_actions()
        self._draw(self.view, fresh=True)

    def set_colors(self, **colors):
        """Draw in a look's colours, by render3d.DEFAULT_COLORS's names, now and in the view
        made later, and draw again with them if any differ from those it has, unless the last
        drawing failed: the next one will use them. So a look and its colour scale changed
        together draw once. The view's corners are rounded then too, as the look now shown
        (look.current()) rounds a card's inside its border: the window gives a look's colours
        once it has made the look the app's. The cards over the view take the colour scale
        and the background too."""
        changed = {name: value for name, value in colors.items()
                   if name not in self.colors or self.colors[name] != value}
        self.colors.update(colors)
        current = look.current()
        self.corner_radius = max(current.px("cardR") - current.px("cardBw"), 0.0)
        if "scale" in self.colors:
            self.legend.set_scale(self.colors["scale"])
        if self.viewport is not None:
            if changed:
                self.viewport.set_colors(**changed)
                self._tinted = None  # the greyed colours were made from the old look's
                self._send_tint()
            self._clip_view()
            if changed and self.project is not None and not self._failed:
                self._draw()
        self.place_overlays()

    def color_messages(self, color):
        """Write the messages that stand on the tab's card in ``color``, a QColor: that the
        view loads, or couldn't be drawn, or can't be shown here, which a NoViewport says.
        The view's own colours, its background chosen among them, don't reach the card."""
        self.message_color = color
        pal = self.message.palette()
        pal.setColor(self.message.foregroundRole(), color)
        self.message.setPalette(pal)
        if self.viewport is not None and hasattr(self.viewport, "color_text"):
            self.viewport.color_text(color)

    def _clip_view(self):
        """Show the 3D view only inside the tab's corners, rounded to ``corner_radius``: the
        window shows the tab in a card, whose rounded border the view's square corners would
        cover, and the mockups' card clips what it holds (CSS's overflow: hidden). A mask,
        rather than the card's corners painted over the view: the interactive view is drawn
        with OpenGL, which Qt shows over all that the view's parents paint, except outside
        a mask."""
        widget = self.viewport.widget
        at = widget.mapTo(self, QPoint(0, 0))
        tab = QRect(-at.x(), -at.y(), self.width(), self.height())  # in the view's pixels
        shown = rounded_region(tab, self.corner_radius).intersected(widget.rect())
        if shown == QRegion(widget.rect()):
            widget.clearMask()  # nothing to clip, as in a look with square cards
        else:
            widget.setMask(shown)

    # ---- the cards over the view ---------------------------------------------------------
    def place_overlays(self):
        """Put the study card, or the one that stands in its place, 12 px in from the view's top
        left, the view cube 8 px down and 22 in from its right, the legend 96 px down and 12 px in
        from its right, and the tools 12 px up from its foot, centred, as the mockups do, over the
        view, and tell them what lies under them: the view's background, which they are painted
        over."""
        top = QColor(self.colors.get("top") or self.colors.get("background") or "#ffffff")
        bottom = QColor(self.colors.get("background") or "#ffffff")
        for card, (left, down) in self._spots().items():
            card.move(left, down)
            card.set_backdrop(top, bottom, self.height(), down)
            if card.isVisible():
                card.raise_()
        self._place_peaks()

    def _spots(self):
        """Give each card its size over the tab as it is now, and tell where it stands: card ->
        the px of its top left."""
        width, height = self.width(), self.height()
        legend, key, tools = self.legend, self.key, self.tools
        legend.adjustSize()
        key.resize(key.sizeHint())
        tools.adjustSize()
        for card in (self.card, self.loads_card, self.design_card):
            card.fit(width - CARD_ROOM)
        return {legend: (width - legend.width() - EDGE, LEGEND_TOP),
                key: (width - key.width() - EDGE, height - key.height() - EDGE),
                # The mockups centre them with left: 50% and a translation of half their width,
                # and Chrome puts a box that lands on half a px on the px after it.
                tools: (math.floor((width - tools.width()) / 2 + 0.5),
                        height - tools.height() - TOOLS_BOTTOM),
                **dict.fromkeys((self.card, self.loads_card, self.design_card),
                                (CARD_LEFT, CARD_TOP)),
                self.cube: (width - CUBE_RIGHT - CUBE_SIZE, CUBE_TOP)}

    def _boxes(self):
        """Where the cards stand over the view while it shows what it does now, or is about to
        (_fill_cards), in the 3D view's px from its top left: [(left, top, right, bottom)]. The
        view asks for them at each fit, to keep the model clear of them."""
        cards = [self.tools, self.cube]
        if self.show == rules.DESIGN:
            cards.append(self.design_card)
        elif self.loads_offered is not None:
            cards.append(self.loads_card)
        elif self.show != rules.MODEL or self._has_none():
            cards.append(self.card)
        if self.show in rules.FORCES:
            cards.append(self.key)
        elif self.show not in (rules.MODEL, rules.DESIGN) and self.legend.heading:
            cards.append(self.legend)
        spots, view = self._spots(), self.viewport.widget.mapTo(self, QPoint(0, 0))
        boxes = []
        for card in cards:
            left, top = spots[card][0] - view.x(), spots[card][1] - view.y()
            boxes.append((left, top, left + card.width(), top + card.height()))
        return boxes

    def _fill_cards(self):
        """Have the cards say what is about to be drawn, which gives them their sizes, for the
        view to be fitted clear of them. They show once it is drawn (_sync_overlays)."""
        if self._design is not None:
            self.design_card.say(self._design, self._member_colour())
        elif self.loads_offered is not None:
            self.loads_card.say(self.loads_offered)
        self._sync_card()

    def _member_colour(self):
        """The QColor that the model's members are drawn in: as lines, or as solids."""
        if self._solids_for(2, self._scene.members.ids) is None:
            return QColor(palette.MEMBER)
        return QColor(self.colors.get("solid", palette.MEMBER))

    def _sync_overlays(self):
        """Show the legend over a result that has colours to explain, the loads' card over a
        model with several to choose from, the design data's own over that, and the tools over a
        view that is drawn; none of them over a message."""
        drawn = (self.pages.currentWidget() is not self.message and self.viewport is not None
                 and self.viewport.kind != "none")
        if drawn and self.loads_offered is not None:
            self.loads_card.show_loads(self.loads_offered)
        else:
            self.loads_card.hide()
        self.design_card.setVisible(drawn and self._design is not None)
        if drawn:
            self.tools.show()
            self.cube.show()
            if self.show == rules.MODEL or (self._exaggerated is None and self._diagram is None):
                self.legend.hide_legend()
                self.key.hide_key()
                if self._has_none():
                    self.card.show_now()
                else:
                    self.card.hide_card()
            elif self.show in rules.FORCES:
                self.legend.hide_legend()
                self.key.show_diagram(self._diagram)
                self.card.show_now()
            else:
                self.legend.show_sequence(self._exaggerated[0])
                self.key.hide_key()
                self.card.show_now()
        else:
            self.tools.hide()
            self.cube.hide()
            self.legend.hide_legend()
            self.key.hide_key()
            self.card.hide_card()
        self.place_overlays()

    # ---- what is shown ------------------------------------------------------------------
    def show_project(self, project, loads=None):
        """Show ``project``, just opened or started, which has no results yet: its model,
        with ``loads`` as show_loads takes them, from the front if it is a planar frame, as the Tk
        app does, else in 3D, labelled if it is small enough, and with nothing selected."""
        self.project, self._scene, self.model_loads = project, None, loads
        self._shapes, self._solid_scene = {}, None
        self._noted = ""  # a new project's notes are new
        self._planar = project.settings.planar
        self.show = rules.MODEL
        self._drop_results()
        self.modes = dict.fromkeys(self.modes, 0)
        self.view = "Front" if self._planar else "3D"
        self.selection = None
        self._offer()
        self._draw(self.view, fresh=True)

    def refresh(self, project, shown=None, loads=None):
        """Draw ``project`` again after a change to it, as the Tk app does after an edit:
        its model with ``loads``, as show_loads takes them, from where the view looks now,
        labelled as the Labels command says, and with the selection kept, where the project still
        has it. But a project that has just become a
        planar frame is seen from the front, and one that has stopped being one in 3D, as
        Planar frame in the Tk app's toolbar turns its view. What it was is what the tab
        last drew, as a project changed in place (ProjectSession.mark_changed) is the same
        object. An edit leaves a project with no results (ProjectSession.edit), so a view of
        a result gives way to the model, unless ``shown`` gives the results that stay, as
        (results, geometry, revision, stale, loads) as show_results takes them: those that an
        edit made out of date, shown greyed. The design data stays: it is the project's own."""
        turned = self._planar is not None and project.settings.planar != self._planar
        self.project, self._scene, self.model_loads = project, None, loads
        self._shapes, self._solid_scene = {}, None
        self._planar = project.settings.planar
        if shown is None:
            self._drop_results()
        else:
            self._keep_results(*shown)
        self._offer()
        if turned:
            self.view = "Front" if self._planar else "3D"
            self._draw(self.view)
        else:
            self._draw()

    @property
    def loads_offered(self):
        """The loads that the model can be shown with (flexus.app.views.ModelLoads), while the tab
        shows it: what the card over it chooses from, and the stepper steps through. None over a
        result, whose study has a card and steps of its own, and where there are no others."""
        return self.model_loads if self.show == rules.MODEL and not self._has_none() else None

    def show_loads(self, loads):
        """Show the model with ``loads`` (flexus.app.views.ModelLoads), or with None those of every
        load case, from where the view looks now. Its arrows alone are drawn again, and while the
        tab shows a result, not until it shows the model."""
        self.model_loads = loads
        if self.show == rules.MODEL and self.viewport is not None:
            self._change(self._draw_loads)
        self._sync_overlays()

    def _draw_loads(self):
        """Draw the loads that the model is shown with now, if it is drawn with others."""
        drawn = self._scene
        if drawn is not None and self._loaded_scene() is not drawn:
            self._fill_cards()
            self.viewport.show_loads(self._drawn_scene(self._scene))

    def _loaded_scene(self):
        """The project's scene with the loads that the model is shown with. It is worked out once,
        and where it has other loads, those alone again."""
        loads = StudyLoads() if self.model_loads is None else self.model_loads.shown
        if self._scene is None:
            self._scene = viz.model_scene(self.project, loads)
        elif loads != self._scene_loads:
            self._scene = viz.with_loads(self._scene, self.project, loads)
        self._scene_loads = loads
        return self._scene

    def show_results(self, results, geometry=None, revision=None, stale=None, loads=None):
        """Show ``results``, of the project as it is at ``revision``, or with None, that it
        has none: the ribbon offers the quantities they have, and a view of a result shows
        theirs, or the model if they have none. ``geometry`` is the viz.ResultGeometry to
        draw them on, or None to work it out when it is first needed. A mode that plays
        stops: it was the old results'. With ``stale``, they are of the project as it was before
        an edit, which made them out of date: they are drawn greyed, and the study card offers
        to run the study again, or to undo n edits (none if 0) to get them back, ``stale`` being
        (n, the Undo button's tip). ``loads`` (flexus.app.views.Loads) are the loads they are
        of, by name, all of the project's by default: an envelope has its combinations, which the
        card offers, and says which of them the results are of, if not of all."""
        loads = loads or rules.Loads()
        if (results is self.results and (geometry is None or geometry is self.geometry)
                and stale == self.stale and loads == self.loads):
            return
        self.pause()
        before = self.show
        self._keep_results(results, geometry, revision, stale, loads)
        self._offer()
        if before not in (rules.MODEL, rules.DESIGN):
            self._draw()
        else:  # the model drawn doesn't change with the results
            self._sync_overlays()

    def _keep_results(self, results, geometry, revision, stale, loads):
        """Take ``results`` as the ones to show, without drawing them. What was worked out of
        the same results stays, even if they have become out of date or are the project's again."""
        if results is not self.results or revision != self.revision:
            self._sequences = {}
            self._stacked, self._made, self._diagram = None, {}, None
        elif geometry is not None and geometry is not self.geometry:
            self._sequences = {}
        self.results, self.revision, self.geometry = results, revision, geometry
        self.stale = stale if results is not None else None
        self.loads = loads
        if self.show not in (*rules.available(results), rules.DESIGN):
            self.show = rules.MODEL
        self._clamp_modes()

    def choose(self, show, mode=None):
        """Show ``show``, one of the views that flexus.app.views.available offers: the model
        or a result, and for Mode shapes or Buckling shapes, the mode numbered ``mode`` from
        0, if given, in one drawing. Or show the design data (flexus.app.views.DESIGN), which
        any project has. A mode that plays goes on playing in another mode, and stops in anything
        that has no modes."""
        if show not in (*rules.available(self.results), rules.DESIGN):
            raise ValueError(f"there is no {show!r} to show: the views are "
                             f"{', '.join(rules.available(self.results))}")
        changed = show != self.show
        if changed and show in rules.FORCES:
            self.diagram_scale = diagrams.AUTO  # each force has its own sizes: Auto sizes it
        if mode is not None and show in self.modes and mode != self.modes[show]:
            self.modes[show] = mode
            changed = True
        if changed:
            if show not in self.modes:
                self.pause()
            self.show = show
            self._offer()
            self._draw()

    def _drop_results(self):
        """Forget the results, as the project has none: a view of one shows the model."""
        self.pause()
        self.results = self.revision = self.geometry = self.stale = None
        self.loads = rules.Loads()
        self._sequences = {}
        self._stacked, self._made, self._diagram = None, {}, None
        if self.show != rules.DESIGN:
            self.show = rules.MODEL

    def _clamp_modes(self):
        """Keep each remembered mode within the modes there are, the last one if there are
        fewer than before, after another analysis: as flexus.app.views.stepping does, so the
        tab and the panels agree."""
        for show, mode in self.modes.items():
            count = len(rules.mode_labels(self.results, show))
            if count:  # with none, the mode stays, for the next analysis that has them
                self.modes[show] = min(max(mode, 0), count - 1)

    def _offer(self):
        """Make the commands as what is shown says, and tell what the tab shows if that
        changed."""
        self._clamp_modes()
        mode = self.modes.get(self.show, 0)
        self._sync_actions()
        if (self.show, mode) != self._told:
            self._told = (self.show, mode)
            self.shownChanged.emit(self.show, mode)

    def _draw(self, view=None, fresh=False):
        """Draw what is shown: the project's model, or a result. From view ``view``, or with
        None, from where the view looks now. ``fresh`` says that the project is new to the
        tab, so it is labelled if it is small enough; otherwise the labels are as they were.
        Shows the view again after a drawing that failed, if this one works."""
        viewport, project = self.viewport, self.project
        if viewport is None or project is None:
            return
        if viewport.kind == "none":
            self.pages.setCurrentWidget(viewport.widget)
            self._sync_overlays()
            return
        self._exaggerated = self._diagram = self._design = None
        try:
            # A result is drawn on the scene without its loads, so it may have those of before.
            scene = (self._loaded_scene() if self._scene is None or self.show == rules.MODEL
                     else self._scene)
            if fresh:
                self.labels = scene.label_count <= viz.LABEL_LIMIT
            self._send_tint()
            self._send_display()
            self._send_dimensions()
            if self.show == rules.MODEL:
                self._fill_cards()
                viewport.show_model(self._drawn_scene(scene), view, self.labels)
            elif self.show in rules.FORCES:
                self._diagram = self._make_diagram()
                self._fill_cards()
                viewport.show_diagram(scene, self._diagram, view, self.labels)
            elif self.show == rules.DESIGN:
                self._design = designview.build(project, self._selected_members())
                self._fill_cards()
                viewport.show_design(self._drawn_scene(scene), self._design, view, self.labels,
                                     self.selection)
            else:
                sequence = self._sequence()
                scale = self._scale(sequence)
                self.legend.say(sequence)
                self._fill_cards()
                viewport.show_result(scene, sequence, scale, view, self.labels)
                self._exaggerated = (sequence, scale)
            if self.selection is not None and self._design is None:  # which has it already
                viewport.highlight(*self.selection)
        except Exception as exc:  # a drawing problem mustn't take the window down
            self._drawing_failed(exc)
            return
        self._failed = False
        if scene.node_ids:
            self.pages.setCurrentWidget(viewport.widget)
        else:
            self._say(EMPTY)
        self.phase = 0
        self._sync_actions()
        self._sync_overlays()

    def _send_tint(self):
        """Give the viewport the colours of the results shown: the look's own, or while they are
        out of date the greyed ones, the diagrams' (the look's diagPosStale and diagNegStale) and
        the colour scale's, greyed on the view's ground (flexus.app.stale). The legend and the
        diagram key and its peak labels are greyed too."""
        stale = self.stale is not None
        self.key.set_stale(stale)
        for label in (*self.peaks, self._measure):
            label.set_stale(stale)
        scale = self.colors.get("scale")
        ground = self._ground() if stale else None
        if scale is not None:
            self.legend.set_scale((*scale, ground) if stale else scale)
        if self.viewport is None:
            return
        if stale:
            current = look.current()
            names = {"diag_pos": current.color("diagPosStale").name(),
                     "diag_neg": current.color("diagNegStale").name()}
            if scale is not None:
                names["scale"] = (*scale, ground)
        else:
            names = {name: self.colors[name] for name in ("diag_pos", "diag_neg", "scale")
                     if name in self.colors}
        # The members' plain lines and the supports are the model, drawn under a result, and
        # grey with it, as the mockup draws them; the model itself isn't out of date.
        fade = stale and self.show not in (rules.MODEL, rules.DESIGN)
        names.update(member=greyed(palette.MEMBER, ground) if fade else palette.MEMBER,
                     support=greyed(palette.SUPPORT, ground) if fade else palette.SUPPORT)
        if names != self._tinted:
            self._tinted = names
            self.viewport.set_colors(**names)

    def _ground(self):
        """The colour the view's background is, "#rrggbb": the middle of its two ends where it
        shades from one to the other."""
        ends = [QColor(c) for c in (self.colors.get("top"), self.colors.get("background"))
                if c is not None]
        if not ends:
            return "#FFFFFF"
        mean = [sum(c.getRgbF()[i] for c in ends) / len(ends) for i in range(3)]
        return QColor.fromRgbF(*mean).name().upper()

    def _send_display(self, force=False):
        """Give the viewport how a shape is drawn, if it hasn't it already: deformed or
        not, with its ghost or not, and what is hidden. With ``force``, say so now, and
        draw again if something is drawn, as a person's change to it is."""
        display = (self.deformed, self.ghost, tuple(sorted(self.hidden)))
        if self.viewport is not None and display != self._sent:
            self._sent = display
            if force:
                self._change(lambda: self.viewport.set_display(*display))
            else:
                self.viewport.set_display(*display)
        self._sync_actions()

    def _dimensions(self):
        """The project's overall dimensions, if they are shown, else None."""
        if not self.show_dimensions or self.project is None:
            return None
        found = dims.build(self.project)
        return found or None

    def _send_dimensions(self, force=False):
        """Give the viewport the dimensions to draw, if they differ from those it has; with
        ``force``, draw them now."""
        if self.viewport is None:
            return
        found = self._dimensions()
        key = None if found is None else (found.dimensions[0].axis, len(found.dimensions),
                                          tuple(round(float(d.value), 9) for d in found.dimensions),
                                          id(self.project), units.unit("length"))
        if force or key != self._dimensions_sent:
            self._dimensions_sent = key
            self.viewport.set_dimensions(found)

    def _place_extras(self):
        """Put the dimension chips on their lines and the scale bar at the foot, where the
        camera has them now: one scale everywhere, as the projection is parallel."""
        viewport = self.viewport
        usable = (viewport is not None and viewport.kind != "none"
                  and self.pages.currentWidget() is not self.message
                  and self.project is not None)
        found = self._dimensions() if usable else None
        shown = [] if not found else list(found.dimensions)
        hidden = frozenset()
        if shown:
            ends, _ = viewport.project(np.array([[d.a, d.b] for d in shown]).reshape(-1, 3))
            drawn = np.linalg.norm(ends[1::2] - ends[0::2], axis=1)
            hidden = frozenset(d.axis for d, px in zip(shown, drawn, strict=True)
                               if px < MIN_DIMENSION_PX)
            shown = [d for d in shown if d.axis not in hidden]
        if viewport is not None and hidden != self._hidden_sent:
            self._hidden_sent = hidden
            viewport.set_hidden_dimensions(hidden)
        scale = viewport.px_per_metre() if usable and self.show_scale_bar else 0.0
        origin = viewport.widget.mapTo(self, QPoint(0, 0)) if usable else QPoint()
        if shown:
            xy, _ = viewport.project(np.array([d.at for d in shown]))
        where = (tuple(d.text for d in shown), round(scale, 3), self.width(), self.height(),
                 self.colors.get("top"), self.colors.get("background"),
                 tuple(round(float(v), 1) for v in xy.ravel()) if shown else (), origin.x(),
                 origin.y(), self.chips[0].look)
        if where == self._extras_at:
            return
        self._extras_at = where
        top, bottom, height = self._backdrop()
        for k, chip in enumerate(self.chips):
            if k >= len(shown):
                chip.hide()
                continue
            chip.show_text(shown[k].text)
            box = chip.put((float(xy[k][0]) + origin.x(), float(xy[k][1]) + origin.y()),
                           shown[k].side)
            chip.set_backdrop(top, bottom, height, box[1])
            chip.show()
            chip.raise_()
        bar = self.scale_bar
        if scale > 0:
            length, width = dims.bar_length(scale)
            bar.show_bar(width, dims.bar_text(length))
            box = bar.put(self.height())
            bar.set_backdrop(top, bottom, height, box[1])
            bar.show()
            bar.raise_()
        else:
            bar.hide()

    def _sequence(self):
        """The frames of the result that is shown, of the mode chosen, worked out the first
        time they are asked for, and kept for the results they are of, with the KEPT shown
        most lately."""
        mode = self.modes.get(self.show, 0)
        if self.geometry is None:  # results that came without it
            self.geometry = viz.result_geometry(self.results.mesh,
                                                planar=self.project.settings.planar)
        shapes = None
        if self.solid:  # as many stations along each member as the lines have points
            lines = self.geometry.lines
            shapes = self._solids_for(len(lines.segments) // max(len(lines.ids), 1) + 1,
                                      lines.ids, self.results)
        key = (self.revision, self.show, mode) + (() if shapes is None else (SOLID,))
        sequence = self._sequences.pop(key, None)
        if sequence is None and shapes is None:
            sequence = rules.sequence(self.results, self.geometry, self.show, mode)
        elif sequence is None:
            sequence = rules.sequence(self.results, self.geometry, self.show, mode, shapes)
        self._sequences[key] = sequence  # last, as the one shown most lately
        while len(self._sequences) > KEPT:
            del self._sequences[next(iter(self._sequences))]  # the one shown longest ago
        return sequence

    def _diagram_stack(self):
        """The diagrams of every member of the results, stacked, which is done once for a set
        of results, whichever force is shown."""
        if self._stacked is None or self._stacked[0] is not self.results:
            results = self.results
            static = results.static if results.envelope is None else results.envelope
            self._stacked = (results, diagrams.stack(results.mesh, static,
                                                     [loads.name for loads in results.loads]))
        return self._stacked[1]

    def _make_diagram(self):
        """The diagram of the force shown, at the scale the tab says, worked out the first
        time for the results, force and scale, and kept, with the KEPT shown most lately. The
        scale text goes back to Auto if it isn't a number above 0."""
        force = diagrams.forces_by_view()[self.show]
        per_metre = _per_metre(self.diagram_scale)
        if per_metre is None:
            self.diagram_scale = diagrams.AUTO
        key = (self.revision, self.show, self.diagram_scale)
        diagram = self._made.pop(key, None)
        if diagram is None:
            diagram = diagrams.build(self._diagram_stack(), force, per_metre,
                                     rules.loads_note(self.results, self.show))
        self._made[key] = diagram
        while len(self._made) > diagrams.KEPT:
            del self._made[next(iter(self._made))]
        return diagram

    def set_diagram_scale(self, text):
        """Draw the force diagrams with the scale ``text``: Auto, or a number of display units
        (kN or kN·m) to the metre, as the key's and the card's menus give it. Anything else
        counts as Auto."""
        self.diagram_scale = diagrams.AUTO if _per_metre(text) is None else str(text).strip()
        if self.show in rules.FORCES and self.viewport is not None:
            self._change(None)  # draw it all again, which has the key and card say the scale
        else:
            self._sync_card()

    def _labelled(self):
        """The peaks to label of the diagram shown: the largest of all the members', or under an
        envelope, with one member selected, that member's largest and smallest, which are
        worked out once."""
        diagram, member = self._diagram, self._selected_member()
        if diagram is None:
            return []
        if member is None or not diagram.envelope:
            return diagram.peaks
        held = self._member_peaks
        if held is None or held[:2] != (diagram, member):
            held = self._member_peaks = (diagram, member, diagrams.member_extremes(
                self._diagram_stack(), diagram.force, diagram.per_metre, member))
        return held[2]

    def _place_peaks(self):
        """Label the largest peaks of the diagram shown (_labelled), each at its tip on the
        screen, none over another or over a card: the labels follow the camera, so this is done
        again whenever the view is drawn."""
        diagram, viewport = self._diagram, self.viewport
        self._place_extras()
        tag = self._place_tag()
        self._place_chips(tag)
        peaks = self._labelled()
        if (not peaks or viewport is None or self.show not in rules.FORCES
                or self.key.isHidden()):
            self._peaks_at = None
            self._tell_peaks([])
            for label in self.peaks:
                label.hide()
            return
        origin = viewport.widget.mapTo(self, QPoint(0, 0))
        tips = np.array([peak.point for peak in peaks])
        along = np.array([peak.outward for peak in peaks])
        at, _ = viewport.project(tips)
        away, _ = viewport.project(tips + along)
        away = away - at  # which way each diagram points on the screen
        at = at + (origin.x(), origin.y())
        unit = diagram.force.unit
        named = peaks is diagram.peaks  # else they are the member's that is selected and tagged
        sizes = self._chip_sizes(peaks, unit, named)
        avoid = [(c.x(), c.y(), c.width(), c.height())
                 for c in (self.card, self.key, self.cube, self.tools) if not c.isHidden()]
        lines = None
        if tag is not None:  # the selected member's, and its stem
            (left, top, width, height), (ax, ay) = tag
            over, under = min(top, ay), max(top + height, ay)
            if named:
                avoid.append((left, over, width, under - over))
            else:  # the labels are that member's own: their dots may stand on the tag's stem
                avoid.append((left, top, width, height))
                lines = [(ax, over, 0, under - over)]
        placed = diagrams.place(at, away, sizes, (self.width(), self.height()), avoid,
                                limit=len(self.peaks), lines=lines)
        shown = [(peak, point, choice) for peak, point, choice in zip(peaks, at, placed,
                                                                      strict=True)
                 if choice is not None]
        where = (self.colors.get("top"), self.colors.get("background"), self.height(), tag,
                 named, *((peak.member, peak.value, peak.by, side,
                           tuple(round(v, 1) for v in chip),
                           round(float(point[0]), 1), round(float(point[1]), 1))
                          for peak, point, (side, chip) in shown))
        if where == self._peaks_at:
            return  # nothing moved: placing them again would only repaint the view
        self._peaks_at = where
        self._tell_peaks([peak for peak, _, _ in shown])
        for label, (peak, point, (side, chip)) in zip(self.peaks, shown, strict=False):
            label.set_backdrop(*self._backdrop(), chip[1])
            label.show_peak(peak.member, peak.value, unit, peak.by, named)
            label.put((float(point[0]), float(point[1])), side, chip)
            label.show()
            label.raise_()
        for label in self.peaks[len(shown):]:
            label.hide()

    def _selected_member(self):
        """The id of the member selected, if one and no other is, and the project has it."""
        if self.selection is None or self.project is None:
            return None
        kind, key = self.selection
        if kind == "members":
            key = key[0] if len(key) == 1 else None
        elif kind != "member":
            return None
        return key if key in self.project.members else None

    def _selected_members(self):
        """The ids of the members whose buckling lengths the design data shows: those marked that
        the project has, in the order they were given, unless they aren't to be shown."""
        if self.selection is None or self.project is None or not self.shows_lengths:
            return ()
        kind, key = self.selection
        ids = key if kind == "members" else (key,) if kind == "member" else ()
        return tuple(mid for mid in ids if mid in self.project.members)

    def _place_chips(self, tag):
        """Put the chips on the half waves of the design data, each at its wave's crest: away from
        where the members stand, or on the other side where a card, another chip or the member's
        ``tag`` (_place_tag) is in the way. Like the peak labels, they follow the camera."""
        waves = [] if self._design is None or self.design_card.isHidden() else self._design.chips
        placed = []
        if waves:
            viewport, origin = self.viewport, self.viewport.widget.mapTo(self, QPoint(0, 0))
            xy, _ = viewport.project(np.array([[w.base[w.at], w.curve[w.at]] for w in waves])
                                     .reshape(-1, 3))
            feet, crests = (xy[k::2] + (origin.x(), origin.y()) for k in (0, 1))
            taken = [(c.x(), c.y(), c.width(), c.height())
                     for c in (self.design_card, self.cube, self.tools)]
            if tag is not None:
                (left, top, width, height), (_, ay) = tag
                taken.append((left, min(top, ay), width, max(top + height, ay) - min(top, ay)))
            for k, (wave, chip) in enumerate(zip(waves, self.length_chips, strict=False)):
                chip.show_length(wave.chip, wave.tone)
                rise = feet[k][1] - crests[k][1]
                up = rise > 0 if abs(rise) > LEVEL_PX else k == 0
                found = self._chip_place(crests[k], chip.tag_size(), up, taken)
                placed.append((chip, crests[k], found))
                if found is not None:
                    side, (left, top, width, height) = found
                    ay = float(crests[k][1])
                    taken.append((left, min(top, ay), width, max(top + height, ay) - min(top, ay)))
        where = (self.colors.get("top"), self.colors.get("background"), self.height(),
                 self.tag.look, *((chip.text, chip.colours, found and found[0],
                                   *(round(float(v), 1) for v in (*point, *(found or ((), ()))[1])))
                                  for chip, point, found in placed))
        if where == self._chips_at and placed:
            return
        self._chips_at = where
        for chip in self.length_chips[len(placed):]:
            chip.hide()
        for chip, point, found in placed:
            if found is None:
                chip.hide()
                continue
            chip.put((float(point[0]), float(point[1])), *found)
            chip.set_backdrop(*self._backdrop(), chip.y())
            chip.show()
            chip.raise_()

    def _chip_place(self, point, size, up, taken):
        """Where a chip of ``size`` stands whose stem comes from ``point`` in the tab: its side
        ("up" or "down") and its box (x, y, w, h). It is ``up`` or not, unless only the other side
        is in the tab and clear of the boxes ``taken``; None where the point is out of sight."""
        x, y = (float(v) for v in point)
        width, height = size
        if not (0 <= x <= self.width() and 0 <= y <= self.height()):
            return None
        left = min(max(x - width / 2, 0.0), max(self.width() - width, 0.0))
        inside = []
        for side in ("up", "down") if up else ("down", "up"):
            top = y - diagrams.STEM - height if side == "up" else y + diagrams.STEM
            box = (left, top, width, height)
            if not (0 <= top and top + height <= self.height()):
                continue
            if not any(left < a + w and a < left + width and top < b + h and b < top + height
                       for a, b, w, h in taken):
                return side, box
            inside.append((side, box))
        return inside[0] if inside else None

    def _place_tag(self):
        """Tag the member selected, over its middle as the mockups do: its number and what the
        member is, on a stem 26 px up (down where there is no room above). Returns the box its
        chip takes, (x, y, w, h), and the point (x, y) its stem runs to, or None where there is
        no tag, for the peak labels to avoid. There is none where the chip on a half wave says
        which member it is."""
        tag, viewport, member = self.tag, self.viewport, self._selected_member()
        if (member is None or viewport is None or viewport.kind == "none"
                or self.pages.currentWidget() is self.message
                or (self._design is not None and self._design.named)):
            self._tagged = None
            tag.hide()
            return None
        project = self.project
        m = project.members[member]
        middle = (np.asarray(project.nodes[m.start], dtype=float)
                  + np.asarray(project.nodes[m.end], dtype=float)) / 2
        xy, _ = viewport.project(middle.reshape(1, 3))
        origin = viewport.widget.mapTo(self, QPoint(0, 0))
        ax, ay = float(xy[0][0]) + origin.x(), float(xy[0][1]) + origin.y()
        # The model has no description of a member yet ("Bottom chord"): the tag says its number.
        tag.show_member(member, getattr(m, "description", "") or "")
        width, height = tag.tag_size()
        side, top = ("up", ay - diagrams.STEM - height) if ay - diagrams.STEM - height >= 0 else (
            "down", ay + diagrams.STEM)
        left = min(max(ax - width / 2, 0.0), max(self.width() - width, 0.0))
        where = (member, tag.text, side, tag.look, self.colors.get("top"),
                 self.colors.get("background"), self.height(),
                 *(round(v, 1) for v in (ax, ay, left, top)))
        if where != self._tagged or tag.isHidden():
            self._tagged = where
            tag.put((ax, ay), side, (left, top, width, height))
            tag.set_backdrop(*self._backdrop(), tag.y())
            tag.show()
            tag.raise_()
        return (left, top, width, height), (ax, ay)

    def _chip_sizes(self, peaks, unit, named):
        """The size of each candidate's chip, measured once for a diagram's ``peaks`` in a look:
        measuring is the dearest part of placing the labels, which is done at every frame."""
        look = self._measure.look
        held = self._chip_sized
        if held is None or held[0] is not peaks or held[1] != look:
            sizes = []
            for peak in peaks:
                self._measure.show_peak(peak.member, peak.value, unit, peak.by, named)
                sizes.append(self._measure.chip_size())
            self._chip_sized = held = (peaks, look, sizes)
        return held[2]

    def _tell_peaks(self, peaks):
        """Tell the 3D view which peaks are labelled, in order, for a picture saved of it."""
        if self.viewport is not None:
            self.viewport.set_peaks(peaks)

    def _backdrop(self):
        """What lies under the cards over the view: its colours at its top and foot, and its
        height."""
        top = QColor(self.colors.get("top") or self.colors.get("background") or "#ffffff")
        bottom = QColor(self.colors.get("background") or "#ffffff")
        return top, bottom, self.height()

    def _scale(self, sequence):
        """How many times their size the movements of ``sequence`` are drawn: as the Scale
        says, by flexus.app.views.exaggeration's rules, which also say what it should say.
        Auto is viz.auto_scale's."""
        scale, text = rules.exaggeration(self.scale_text,
                                         viz.auto_scale(sequence.peak, self.geometry.size))
        if text != self.scale_text:
            self.scale_text = text
            self._sync_scale_menu()
        return scale

    def set_scale_text(self, text):
        """Draw a shape's movements as the Scale ``text`` says: Auto, or a number, as the
        Scale menu and Other… give it, with or without the × (or x) the menu shows. Anything
        else counts as Auto (flexus.app.views)."""
        text = text.strip()
        if text[:1] in ("×", "x", "X"):
            text = text[1:].strip()
        self.scale_text = text
        self._exaggerate()
        self._sync_scale_menu()

    def _exaggerate(self):
        """Draw the shape shown with the scale that is now said."""
        if self.viewport is None or not self._is_shape():
            return
        if self._failed or self._exaggerated is None:
            self._change(None)  # draw it all again
            return
        sequence, drawn = self._exaggerated
        scale = self._scale(sequence)
        if scale != drawn:
            self._exaggerated = (sequence, scale)
            self._change(lambda: self.viewport.set_scale(scale))

    def animation_off_reason(self):
        """Why Animation is off, in words for its tip, or "" where it is on: the view must
        show a mode shape that plays (play's conditions), drawn deformed, in a 3D view that
        draws. Only a mode shape animates so far: a study with steps animates its own way when
        there is one."""
        if self.show not in self.modes:
            return ("Animation needs a mode shape: show a modal or buckling mode in the 3D "
                    "view first.")
        if self.viewport is None or self._failed or self.viewport.kind == "none":
            return "Animation needs the 3D view, which isn't drawing."
        if not self.deformed:
            return "Animation needs the shape drawn deformed: turn Deformed on."
        if self.frames() < 2:
            return "This mode shape doesn't move, so there is nothing to animate."
        return ""

    def animation_shape(self):
        """What the Save animation dialog says of the shape shown: "Modal · Mode 1 · 2.41 Hz",
        as the study card says it."""
        _, _count, index, detail = rules.stepping(self.results, self.show,
                                                  self.modes.get(self.show, 0))
        return f"{self._card_pieces(self.show)[0][0]} · Mode {index + 1} · {detail}"

    def picture_name(self):
        """What a picture of the view is called, after what it shows: "model", "deflected
        shape", "stress", "mode 2" or "buckling mode 2", and the loads, where they aren't all of
        them: "model Wind", "deflected shape ULS-3"; or "design data", "buckling lengths member
        30"."""
        if self._design is not None:
            return self._design.title.lower().replace(" ·", "")
        name = self.show.lower()
        if self.show == rules.MODEL:
            loads = self.model_loads
            return name if loads is None or loads.shown.what == "all" else f"{name} {loads.name}"
        if self.show in self.modes:
            kind = "mode" if self.show == rules.MODES else "buckling mode"
            name = f"{kind} {self.modes[self.show] + 1}"
        elif self.show == rules.STRESS and self._normal_stress():
            name = NORMAL_STRESS.lower()
        if self.loads.name == rules.LOAD_CASE:
            return name
        return f"{name} {self.loads.shown}"

    def save_image(self, path):
        """Save a picture of the view as it shows, as a PNG file at ``path``."""
        if self.viewport is None:
            raise RuntimeError("the 3D view hasn't started yet")
        self.viewport.save_image(path)

    # ---- members as solids ---------------------------------------------------------------
    def set_solid(self, on):
        """Draw the members as the solids their sections make, or as lines: Lines | Solid, and
        Ctrl+L. What is shown is drawn again, from where the view looks; the window keeps the
        choice (solidChanged)."""
        on = bool(on)
        _set_checked(self.solid_action, on)
        self.tools.members_as.set_value(SOLID if on else LINES)
        self.tools.adjustSize()
        self.place_overlays()
        if on == self.solid:
            return
        self.solid = on
        self._noted = ""  # said again each time Solid is chosen
        self.solidChanged.emit(on)
        if self.viewport is not None and self.project is not None:
            self._change(None)

    def _member_shapes(self, ids, results):
        """The solids.Shapes of the members ``ids``, worked out once: of the project as it is,
        or of ``results``, with the sections they were solved with, which an edit since may
        have changed in the project."""
        key, of_project = tuple(ids), results is None
        held = self._shapes.get(of_project)
        if held is None or held[0] is not results or held[1] != key:
            found = (solids.shapes(self.project, ids) if of_project
                     else solids.solved_shapes(results, ids))
            held = self._shapes[of_project] = (results, key, found)
        return held[2]

    def _solids_for(self, stations, ids, results=None):
        """The Shapes of the members ``ids``, the project's or those of ``results``, to draw
        them as solids with ``stations`` along each, or None where they are drawn as lines:
        Lines is chosen, or they would make too many triangles (solids.LIMIT), which the window
        is told, once, as it is of a typed-in section drawn as a square."""
        if not self.solid or self.project is None:
            return None
        shapes = self._member_shapes(ids, results)
        if solids.triangle_count(shapes, stations) > solids.LIMIT:
            self._note(solids.limit_note(len(shapes.ids)))
            return None
        self._note(solids.square_note(shapes.squares))
        return shapes

    def _drawn_scene(self, scene):
        """``scene`` as the model is drawn: with its members' solids in Solid mode, where they
        aren't too many, else as it is."""
        shapes = self._solids_for(2, scene.members.ids)
        if shapes is None:
            return scene
        held = self._solid_scene
        if held is None or held[0] is not scene or held[1].solids is not shapes:
            held = self._solid_scene = (scene, replace(scene, solids=shapes))
        return held[1]

    def _note(self, text):
        """Have the window say ``text``, unless it is what it said last."""
        if text and text != self._noted:
            self.noted.emit(text)
        self._noted = text

    def _is_shape(self):
        """Whether what is shown is a shape whose movements are drawn, and scaled: the
        deflected shape, a mode or buckling shape, or the normal stress on the solids, which is
        drawn on the deflected shape."""
        if self.show in rules.SHAPES:
            return True
        shown = self._exaggerated
        return (self.show == rules.STRESS and shown is not None
                and shown[0].kind == "normal_stress")

    def _normal_stress(self):
        """Whether the Stress is the normal stress on the solids: as it is drawn, while it is,
        else while Solid is chosen."""
        if self.show == rules.STRESS and self._exaggerated is not None:
            return self._exaggerated[0].kind == "normal_stress"
        return self.solid

    # ---- how it is seen -----------------------------------------------------------------
    def set_view(self, name):
        """Look at the model from view ``name``: "3D", "Front", "Top" or "Side"."""
        self.view = name
        if self.viewport is not None:
            self._change(lambda: self.viewport.set_view(name), name)

    def fit(self):
        """Fit the model to the window again, seen from where it is seen now (Zoom to fit)."""
        if self.viewport is not None:
            self._change(self.viewport.fit)

    def set_labels(self, on):
        """Label the nodes, members and loads, or not."""
        self.labels = bool(on)
        self._sync_actions()
        if self.viewport is not None:
            self._change(lambda: self.viewport.set_labels(self.labels))

    def set_deformed(self, on):
        """Draw a shape deformed, or where the members stand."""
        self.deformed = bool(on)
        if not self.deformed:
            self.pause()  # nothing moves where the shape isn't drawn deformed
        self._send_display(True)

    def set_ghost(self, on):
        """Draw the members where they stand, faint, behind a shape that is deformed, or
        not."""
        self.ghost = bool(on)
        self._send_display(True)

    def highlight(self, kind, key, lengths=True):
        """Mark what is selected, as the tables will: ("node", id), ("member", id) or
        ("members", ids), or nothing when ``kind`` is None. The design data is drawn again if it
        is another's: it shows the buckling lengths of the members marked, or without ``lengths``,
        as for those of a section that is selected, the overview still."""
        before = self._selected_members()
        self.selection, self.shows_lengths = None if kind is None else (kind, key), lengths
        if self.viewport is None:
            return
        if self.show == rules.DESIGN and self._selected_members() != before:
            self._change(None)
        else:
            self._change(lambda: self.viewport.highlight(kind, key))

    def _picked(self, hit):
        if hit is None:
            self.highlight(None, None)
        else:
            self.highlight(*hit)
        self.picked.emit(hit)

    def _view_changed(self, name):
        self.view = name

    def _change(self, change, view=None):
        """Make ``change`` to the drawing, or if that fails, say why. After a drawing that
        failed, or with None for ``change``, draw it all again instead, from ``view`` if the
        change chooses one, as the Tk app tries again at each change: if it works now, the
        view shows again."""
        if self._failed or change is None:
            self._draw(view)
            return
        try:
            change()
        except Exception as exc:  # a drawing problem mustn't take the window down
            self._drawing_failed(exc)

    def _drawing_failed(self, error):
        """Say why the view couldn't be drawn, in its place, as the Tk app does, and log
        the traceback of ``error``, which is being handled."""
        LOG.exception("The 3D view couldn't be drawn")
        self._failed = True
        self.pause()
        self._say(f"This view couldn't be drawn:\n{error}")

    def _say(self, text):
        self.message.setText(text)
        self.pages.setCurrentWidget(self.message)
        self._sync_actions()
        self._sync_overlays()

    # ---- playing a mode ----------------------------------------------------------------
    @property
    def playing(self):
        """Whether a mode shape is playing."""
        return self._playing

    def frames(self):
        """How many frames the shape drawn has, which is 1 for a result that holds still."""
        return 1 if self._exaggerated is None else len(self._exaggerated[0])

    def play(self):
        """Play the mode shape shown: its cycle again and again, back and forth, as the
        clock goes, from where it was paused. Nothing plays where the view shows no mode,
        or the 3D view isn't there to draw it. Returns whether it plays."""
        if (self._playing or self.show not in self.modes or self.frames() < 2
                or self.viewport is None or self._failed or not self.deformed):
            return self._playing
        self._started = self.clock() - self.phase / self.frames() * PERIOD
        self._playing = True
        self._timer.start()
        self.playingChanged.emit(True)
        return True

    def pause(self):
        """Stop playing, leaving the shape where it is."""
        if self._playing:
            self._playing = False
            self._timer.stop()
            self.playingChanged.emit(False)

    def _tick(self):
        """Draw the frame the clock says, unless it is the one drawn already. The frame
        comes from how long the shape has played, not from counting ticks, so a frame that
        takes long to draw makes the next one skip ahead, and no draws wait behind it."""
        if not self._playing or self.viewport is None or not self.isVisible():
            return  # nothing is drawn for a view that isn't seen
        count = self.frames()
        frame = int((self.clock() - self._started) / PERIOD * count) % count
        if frame == self.phase:
            return
        self.phase = frame
        try:
            self.viewport.set_phase(frame)
        except Exception as exc:  # a drawing problem mustn't take the window down
            self._drawing_failed(exc)

    def close_viewport(self):
        """Let the 3D view go of its OpenGL, as the window closes."""
        self.pause()
        viewport, self.viewport = self.viewport, None
        if viewport is not None:
            viewport.close()


def _per_metre(text):
    """The number of display units to the metre that the diagram scale ``text`` says, or None
    for Auto and for anything that isn't a number above 0."""
    try:
        value = float(str(text).strip())
    except ValueError:
        return None
    return value if math.isfinite(value) and value > 0 else None


def _set_checked(action, on):
    """Tick or untick ``action`` without it saying so, as the tab does as what is drawn
    changes, not the person."""
    if action.isChecked() != on:
        action.blockSignals(True)
        action.setChecked(on)
        action.blockSignals(False)
