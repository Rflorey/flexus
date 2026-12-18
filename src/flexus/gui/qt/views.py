"""The 3D view tab: the 3D view of the project and its results, with a bar over it and one
under it, as the Tk app's 3D view tab has them.

The bar over the view chooses what it shows (Show): the model, or once the project is
solved, its deflected shape, the stress in its members, or a mode or buckling shape, which
the Mode box picks. Exaggeration says how much a shape's movements are drawn larger than
they are: Auto, or a number typed in. Labels labels the model. The bar under the view has
the 3D, Front, Top and Side views, and Save image, which saves a picture of the view, as the
Tk app's toolbar saves its figure. flexus.app.views has the rules for these: which views
there are, what the Mode box says, what an exaggeration typed in counts as, and each
result's title. After a run, a view of the model turns to the deflected shape, as in the
Tk app. Each result is worked out once for the results it is of, by revision, view and
mode, so going back to one is quick.

The tab decides how the project is first seen: as in the Tk app, a planar frame from the
front and anything else in 3D, and, which is new, labelled only if it is small enough
(viz.LABEL_LIMIT). A project drawn again after a change keeps the view as it was turned, the
Labels box and the selection, as the Tk app's does after an edit, but turns to the front
when it becomes a planar frame, and back to 3D when it stops being one. The viewport
(flexus.gui.qt.viewport) draws it. The viewport is made only once the window has shown,
since loading VTK and PyVista and making an OpenGL context take seconds, and until then the
tab says it is loading. Whatever goes wrong in drawing, the tab says so in place of the
view, and the rest of the window carries on.
"""

from __future__ import annotations

import logging
import math

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QRegion
from PySide6.QtWidgets import (QCheckBox, QComboBox, QLabel, QSizePolicy, QStackedWidget,
                               QToolBar, QVBoxLayout, QWidget)

from ...app import views as rules
from ...app import viz
from . import look

LOADING = "Loading the 3D view…"
#: In place of the view while the project has no nodes, as in the Tk app.
EMPTY = "Add nodes and members to see the model here."
#: What each view button shows, with its key.
VIEW_TIPS = {"3D": "See the model from above and to one side (key 1)",
             "Front": "Look along Y, at the X–Z plane (key 2)",
             "Top": "Look down Z, at the X–Y plane (key 3)",
             "Side": "Look along X, at the Y–Z plane (key 4)"}
#: What the bar's boxes are kept wide enough for, so the bar doesn't jump about as they
#: change. Qt counts the width in X's, which are wider than most letters and digits, so in
#: the looks' fonts 12 of them hold the longest view's name, "Buckling shapes", and the
#: usual mode labels, such as "12: 123.5 Hz" and "3: factor 12.35"; a longer one is cut
#: short in the box, and shown whole in its list. At these widths the whole bar, Labels
#: included, fits the 3D view's card at the mockups' window size in every look with room
#: to spare, so Qt never has to choose what to put behind its », which it did differently
#: from one start to the next.
SHOW_WIDTH, MODE_WIDTH, EXAGGERATION_WIDTH = (12, 12, 7)
#: How many results the tab keeps once worked out, the latest shown: going back to one is
#: quick, but a mode of a large model holds megabytes, 32 bytes for each point drawn, and
#: there may be 30 modes and as many buckling shapes to step through.
KEPT = 8
LOG = logging.getLogger("flexus.gui")


def rounded_region(rect, radius):
    """``rect``, a QRect, as a QRegion with its corners rounded to ``radius`` px, a radius
    too large for it made to fit, as CSS does: the pixels whose middles lie inside the
    rounded rectangle. A region has no part pixels, so each corner's edge is a staircase."""
    radius = min(radius, rect.width() / 2, rect.height() / 2)
    region = QRegion(rect)
    for row in range(max(math.ceil(radius - 0.5), 0)):
        # How far the middles of the row's pixels are from the centre of the corner's
        # circle, up or down, and so how many of them at each end of the row lie outside it.
        rise = radius - row - 0.5
        outside = math.ceil(radius - math.sqrt(radius * radius - rise * rise) - 0.5)
        if outside > 0:
            for y in (rect.top() + row, rect.bottom() - row):
                region -= QRegion(rect.left(), y, outside, 1)
                region -= QRegion(rect.right() - outside + 1, y, outside, 1)
    return region


class ViewBar(QToolBar):
    """The bar over the 3D view: Show, Mode, Exaggeration and Labels. It says what the
    person chooses, and offers the choices the tab gives it (offer)."""

    #: The person chose a view in the Show box: its name, as flexus.app.views has it.
    showChosen = Signal(str)
    #: The person chose a mode in the Mode box: its number, from 0.
    modeChosen = Signal(int)
    #: The person picked an exaggeration, or typed one and pressed Return or left the box.
    exaggerationChanged = Signal()
    labelsToggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.show_box = self._box("Show", SHOW_WIDTH, "What the view shows: the model, or once "
                                  "the project is solved, one of its results")
        self.show_box.activated.connect(
            lambda index: self.showChosen.emit(self.show_box.itemText(index)))
        self.mode_box = self._box("Mode", MODE_WIDTH, "Which mode shape or buckling shape the "
                                  "view shows, with its frequency or load factor")
        self.mode_box.activated.connect(self.modeChosen)
        self.exaggeration = self._box("Exaggeration", EXAGGERATION_WIDTH,
                                      "How many times larger than they are a shape's movements "
                                      "are drawn: Auto draws the largest at 12% of the model's "
                                      "size. Type in a number, then press Return.")
        self.exaggeration.setEditable(True)
        # What is typed is the exaggeration, not a new item for the list.
        self.exaggeration.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.exaggeration.addItems(rules.EXAGGERATIONS)
        self.exaggeration.activated.connect(lambda _index: self.exaggerationChanged.emit())
        self.exaggeration.lineEdit().editingFinished.connect(self.exaggerationChanged)
        self.addSeparator()
        self.labels = QCheckBox("Labels")
        self.labels.setToolTip("Label the nodes and members with their numbers, and the loads "
                               "with their values")
        self.labels.toggled.connect(self.labelsToggled)
        self.addWidget(self.labels)

    def _box(self, title, width, tip):
        """A drop-down box with ``title`` before it, ``width`` characters wide."""
        label = QLabel(f" {title} ")
        box = QComboBox()
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        box.setIconSize(QSize(0, 0))  # its items have none, so it keeps no room for one
        box.setMinimumContentsLength(width)
        for widget in (label, box):
            widget.setToolTip(tip)
            self.addWidget(widget)
        return box

    def offer(self, views, show, modes, mode):
        """Offer ``views`` in the Show box, with ``show`` chosen, and ``modes``, labels for
        the Mode box, with the one numbered ``mode`` from 0 chosen, or none, which leaves
        the box empty and disabled. Exaggeration counts only for a shape, and Labels only
        for the model, so each is enabled only then."""
        for box, items, chosen in ((self.show_box, views, views.index(show)),
                                   (self.mode_box, modes, mode if modes else -1)):
            box.blockSignals(True)  # the tab chooses here, not the person
            if [box.itemText(i) for i in range(box.count())] != items:
                box.clear()
                box.addItems(items)
            box.setCurrentIndex(chosen)
            box.blockSignals(False)
        self.mode_box.setEnabled(bool(modes))
        self.exaggeration.setEnabled(show in rules.SHAPES)
        self.labels.setEnabled(show == rules.MODEL)

    def exaggeration_text(self):
        """What the Exaggeration box says, typed or picked."""
        return self.exaggeration.currentText()

    def show_exaggeration(self, text):
        """Make the Exaggeration box say ``text``, as when what was typed counts as Auto."""
        if self.exaggeration.currentText() != text:
            self.exaggeration.blockSignals(True)
            self.exaggeration.setEditText(text)
            self.exaggeration.blockSignals(False)

    def show_labels(self, on):
        """Tick Labels or not, as a new drawing starts, without asking for labels again."""
        self.labels.blockSignals(True)
        self.labels.setChecked(on)
        self.labels.blockSignals(False)


class PresetBar(QToolBar):
    """The bar under the 3D view: Save image on the left, and on the right, buttons for the
    four views, which the keys 1 to 4 also choose, as under the Tk app's."""

    viewChosen = Signal(str)
    saveRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.save_action = self.addAction("Save image…")
        self.save_action.setToolTip("Save the view as a PNG picture, with smoother lines than "
                                    "it is drawn with here")
        self.save_action.triggered.connect(lambda _checked=False: self.saveRequested.emit())
        room = QWidget()  # takes the room between, so the views stand on the right
        room.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.addWidget(room)
        self.addWidget(QLabel("View "))
        self.view_actions = {}
        for name in viz.VIEWS:
            action = self.addAction(name)
            action.setToolTip(f"{VIEW_TIPS[name]}. F fits the model to the window again, "
                              "seen from the same direction.")
            action.triggered.connect(lambda _checked=False, name=name: self.viewChosen.emit(name))
            self.view_actions[name] = action


class ViewTab(QWidget):
    """The 3D view tab: the 3D view, or a message in its place, between its two bars.

    ``viewports`` makes the 3D view, given the tab as its parent: by default
    viewport.make_viewport, the best the display allows. Tests give it one of their own.

    The window shows the tab in a card, so the view is shown only inside the tab's corners,
    rounded as the look rounds a card's inside its border (see _clip_view).
    """

    #: A click in the view: ("node", id) or ("member", id), or None off the model.
    picked = Signal(object)
    #: Save image was pressed: the window asks where, then calls save_image.
    saveRequested = Signal()
    #: What the view shows changed, or its mode: the Show box's view and the mode, from 0,
    #: whatever chose it, the bar, the window or a new project.
    shownChanged = Signal(str, int)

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
        #: What the Show box says: flexus.app.views.MODEL or a result.
        self.show = rules.MODEL
        #: The mode chosen in Mode shapes and in Buckling shapes, from 0.
        self.modes = dict.fromkeys((rules.MODES, rules.BUCKLING), 0)
        #: The view chosen last: "3D", "Front", "Top" or "Side".
        self.view = "3D"
        #: What it last said it shows, (view, mode), by shownChanged.
        self._told = (rules.MODEL, 0)
        #: What is selected: ("node" | "member" | "members", key), or None.
        self.selection = None
        self._scene = None       # the project's viz.Scene, once worked out
        self._planar = None      # whether it is a planar frame, as last drawn
        self._sequences = {}     # (revision, show, mode) -> viz.FrameSequence, the latest last
        self._exaggerated = None  # (sequence, scale) as last drawn, for a shape
        self._starting = False
        self._failed = False  # the last drawing failed, and its message shows
        #: The look's colours for the view (render3d.DEFAULT_COLORS's names), once given.
        self.colors = {}
        #: The colour of the messages on the tab's card, a QColor, once given.
        self.message_color = None
        #: The radius of the tab's corners, which the view is clipped to: a card's inside
        #: its border, in the look shown when the colours were last given; square till then.
        self.corner_radius = 0.0
        self.bar = ViewBar(self)
        self.bar.showChosen.connect(self.choose)
        self.bar.modeChosen.connect(self.choose_mode)
        self.bar.exaggerationChanged.connect(self._exaggerate)
        self.bar.labelsToggled.connect(self.set_labels)
        self.presets = PresetBar(self)
        self.presets.viewChosen.connect(self.set_view)
        self.presets.saveRequested.connect(self.saveRequested)
        self.presets.save_action.setEnabled(False)  # until there is a drawing to save
        for bar in (self.bar, self.presets):
            bar.setEnabled(False)
        self.message = QLabel(LOADING)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.pages = QStackedWidget(self)
        self.pages.addWidget(self.message)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.bar)
        layout.addWidget(self.pages, 1)
        layout.addWidget(self.presets)
        self._offer()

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
        viewport.viewChanged.connect(self._view_changed)
        for bar in (self.bar, self.presets):
            bar.setEnabled(viewport.kind != "none")
        self._draw(self.view, fresh=True)

    def set_colors(self, **colors):
        """Draw in a look's colours, by render3d.DEFAULT_COLORS's names, now and in the view
        made later, and draw again with them if any differ from those it has, unless the last
        drawing failed: the next one will use them. So a look and its colour scale changed
        together draw once. The view's corners are rounded then too, as the look now shown
        (look.current()) rounds a card's inside its border: the window gives a look's colours
        once it has made the look the app's."""
        changed = {name: value for name, value in colors.items()
                   if name not in self.colors or self.colors[name] != value}
        self.colors.update(colors)
        current = look.current()
        self.corner_radius = max(current.px("cardR") - current.px("cardBw"), 0.0)
        if self.viewport is not None:
            if changed:
                self.viewport.set_colors(**changed)
            self._clip_view()
            if changed and self.project is not None and not self._failed:
                self._draw()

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

    # ---- what is shown ------------------------------------------------------------------
    def show_project(self, project):
        """Show ``project``, just opened or started, which has no results yet: its model,
        from the front if it is a planar frame, as the Tk app does, else in 3D, labelled if
        it is small enough, and with nothing selected."""
        self.project, self._scene = project, None
        self._planar = project.settings.planar
        self._drop_results()
        self.modes = dict.fromkeys(self.modes, 0)
        self.view = "Front" if self._planar else "3D"
        self.selection = None
        self._offer()
        self._draw(self.view, fresh=True)

    def refresh(self, project):
        """Draw ``project`` again after a change to it, as the Tk app does after an edit:
        from where the view looks now, labelled as the Labels box says, and with the
        selection kept, where the project still has it. But a project that has just become a
        planar frame is seen from the front, and one that has stopped being one in 3D, as
        Planar frame in the Tk app's toolbar turns its view. What it was is what the tab
        last drew, as a project changed in place (ProjectSession.mark_changed) is the same
        object. An edit leaves a project with no results (ProjectSession.edit), so a view of
        a result gives way to the model."""
        turned = self._planar is not None and project.settings.planar != self._planar
        self.project, self._scene = project, None
        self._planar = project.settings.planar
        self._drop_results()
        self._offer()
        if turned:
            self.view = "Front" if self._planar else "3D"
            self._draw(self.view)
        else:
            self._draw()

    def show_results(self, results, geometry=None, revision=None):
        """Show ``results``, of the project as it is at ``revision``, or with None, that it
        has none: the Show box offers the views they have, and a view of a result shows
        theirs, or the model if they have none. ``geometry`` is the viz.ResultGeometry to
        draw them on, or None to work it out when it is first needed."""
        if results is self.results and (geometry is None or geometry is self.geometry):
            return
        before = self.show
        self.results, self.revision, self.geometry = results, revision, geometry
        self._sequences = {}
        if self.show not in rules.available(results):
            self.show = rules.MODEL
        self._offer()
        if before != rules.MODEL:  # the model drawn doesn't change with the results
            self._draw()

    def solved(self):
        """Say that the project has just been solved: as in the Tk app, a view of the model
        turns to the deflected shape."""
        if self.show == rules.MODEL and rules.DEFLECTED in rules.available(self.results):
            self.choose(rules.DEFLECTED)

    def choose(self, show, mode=None):
        """Show ``show``, one of the views that flexus.app.views.available offers: the model
        or a result, and for Mode shapes or Buckling shapes, the mode numbered ``mode`` from
        0, if given, in one drawing."""
        if show not in rules.available(self.results):
            raise ValueError(f"there is no {show!r} to show: the views are "
                             f"{', '.join(rules.available(self.results))}")
        changed = show != self.show
        if mode is not None and show in self.modes and mode != self.modes[show]:
            self.modes[show] = mode
            changed = True
        if changed:
            self.show = show
            self._offer()
            self._draw()

    def choose_mode(self, mode):
        """Show the mode numbered ``mode`` from 0 in Mode shapes or Buckling shapes, which
        it remembers for each of them."""
        if self.show in self.modes and mode != self.modes[self.show]:
            self.modes[self.show] = mode
            self._offer()
            self._draw()

    def _drop_results(self):
        """Forget the results, as the project has none: the view shows the model."""
        self.results = self.revision = self.geometry = None
        self._sequences = {}
        self.show = rules.MODEL

    def _offer(self):
        """Have the bar offer the views there are, and the modes of the one shown."""
        modes = rules.mode_labels(self.results, self.show)
        mode = self.modes.get(self.show, 0)
        if mode >= len(modes):  # fewer than before, after another analysis
            mode = 0
            if self.show in self.modes:
                self.modes[self.show] = 0
        self.bar.offer(rules.available(self.results), self.show, modes, mode)
        if (self.show, mode) != self._told:
            self._told = (self.show, mode)
            self.shownChanged.emit(self.show, mode)

    def _draw(self, view=None, fresh=False):
        """Draw what the Show box says: the project's model, or a result. From view
        ``view``, or with None, from where the view looks now. ``fresh`` says that the
        project is new to the tab, so it is labelled if it is small enough; otherwise the
        Labels box says. Shows the view again after a drawing that failed, if this one
        works."""
        viewport, project = self.viewport, self.project
        if viewport is None or project is None:
            return
        if viewport.kind == "none":
            self.pages.setCurrentWidget(viewport.widget)
            return
        self._exaggerated = None
        try:
            if self._scene is None:
                self._scene = viz.model_scene(project)
            scene = self._scene
            if fresh:
                self.bar.show_labels(scene.label_count <= viz.LABEL_LIMIT)
            if self.show == rules.MODEL:
                viewport.show_model(scene, view, self.bar.labels.isChecked())
            else:
                sequence = self._sequence()
                scale = self._scale(sequence)
                viewport.show_result(scene, sequence, scale, view)
                self._exaggerated = (sequence, scale)
            if self.selection is not None:
                viewport.highlight(*self.selection)
        except Exception as exc:  # a drawing problem mustn't take the window down
            self._drawing_failed(exc)
            return
        self._failed = False
        if scene.node_ids:
            self.pages.setCurrentWidget(viewport.widget)
        else:
            self._say(EMPTY)
        self.presets.save_action.setEnabled(bool(scene.node_ids))

    def _sequence(self):
        """The frames of the result the Show box says, of the mode chosen, worked out the
        first time they are asked for, and kept for the results they are of, with the KEPT
        shown most lately."""
        mode = self.modes.get(self.show, 0)
        key = (self.revision, self.show, mode)
        sequence = self._sequences.pop(key, None)
        if sequence is None:
            if self.geometry is None:  # results that came without it
                self.geometry = viz.result_geometry(self.results.mesh,
                                                    planar=self.project.settings.planar)
            sequence = rules.sequence(self.results, self.geometry, self.show, mode)
        self._sequences[key] = sequence  # last, as the one shown most lately
        while len(self._sequences) > KEPT:
            del self._sequences[next(iter(self._sequences))]  # the one shown longest ago
        return sequence

    def _scale(self, sequence):
        """How many times their size the movements of ``sequence`` are drawn: as the
        Exaggeration box says, by flexus.app.views.exaggeration's rules, which also say what
        it should say. Auto is viz.auto_scale's."""
        scale, text = rules.exaggeration(self.bar.exaggeration_text(),
                                         viz.auto_scale(sequence.peak, self.geometry.size))
        self.bar.show_exaggeration(text)
        return scale

    def _exaggerate(self):
        """Draw the shape shown with the exaggeration that the box now says."""
        if self.viewport is None or self.show not in rules.SHAPES:
            return
        if self._failed or self._exaggerated is None:
            self._change(None)  # draw it all again
            return
        sequence, drawn = self._exaggerated
        scale = self._scale(sequence)
        if scale != drawn:
            self._exaggerated = (sequence, scale)
            self._change(lambda: self.viewport.set_scale(scale))

    def picture_name(self):
        """What a picture of the view is called, after what it shows: "model", "deflected
        shape", "stress", "mode 2" or "buckling mode 2"."""
        if self.show in self.modes:
            kind = "mode" if self.show == rules.MODES else "buckling mode"
            return f"{kind} {self.modes[self.show] + 1}"
        return self.show.lower()

    def save_image(self, path):
        """Save a picture of the view as it shows, as a PNG file at ``path``."""
        if self.viewport is None:
            raise RuntimeError("the 3D view hasn't started yet")
        self.viewport.save_image(path)

    # ---- how it is seen -----------------------------------------------------------------
    def set_view(self, name):
        """Look at the model from view ``name``: "3D", "Front", "Top" or "Side"."""
        self.view = name
        if self.viewport is not None:
            self._change(lambda: self.viewport.set_view(name), name)

    def set_labels(self, on):
        """Label the nodes, members and loads, or not, as the Labels box then shows."""
        self.bar.show_labels(on)
        if self.viewport is not None:
            self._change(lambda: self.viewport.set_labels(on))

    def highlight(self, kind, key):
        """Mark what is selected, as the tables will: ("node", id), ("member", id) or
        ("members", ids), or nothing when ``kind`` is None."""
        self.selection = None if kind is None else (kind, key)
        if self.viewport is not None:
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
        self.presets.save_action.setEnabled(False)
        self._say(f"This view couldn't be drawn:\n{error}")

    def _say(self, text):
        self.message.setText(text)
        self.pages.setCurrentWidget(self.message)

    def close_viewport(self):
        """Let the 3D view go of its OpenGL, as the window closes."""
        viewport, self.viewport = self.viewport, None
        if viewport is not None:
            viewport.close()
