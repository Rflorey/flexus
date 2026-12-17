"""The 3D view tab: the view bar over the 3D view of the project.

The tab decides what is drawn and how it is first seen: as in the Tk app's 3D view tab, a
planar frame from the front and anything else in 3D, and, which is new, labelled only if it
is small enough (viz.LABEL_LIMIT). A project drawn again after a change keeps the view as
it was turned, the Labels box and the selection, as the Tk app's does after an edit. The
viewport (flexus.gui.qt.viewport) draws it. The viewport is made only once the window has
shown, since loading VTK and PyVista and making an OpenGL context take seconds, and until
then the tab says it is loading. Whatever goes wrong in drawing, the tab says so in place of
the view, and the rest of the window carries on.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QLabel, QStackedWidget, QToolBar, QVBoxLayout,
                               QWidget)

from ...app import viz
from .. import palette

LOADING = "Loading the 3D view…"
#: In place of the view while the project has no nodes, as in the Tk app.
EMPTY = "Add nodes and members to see the model here."
#: What each view button shows, with its key.
VIEW_TIPS = {"3D": "See the model from above and to one side (key 1)",
             "Front": "Look along Y, at the X–Z plane (key 2)",
             "Top": "Look down Z, at the X–Y plane (key 3)",
             "Side": "Look along X, at the Y–Z plane (key 4)"}
LOG = logging.getLogger("flexus.gui")


class ViewBar(QToolBar):
    """Buttons for the four views, and a Labels tick box, over the 3D view."""

    viewChosen = Signal(str)
    labelsToggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.addWidget(QLabel("View "))
        self.view_actions = {}
        for name in viz.VIEWS:
            action = self.addAction(name)
            action.setToolTip(f"{VIEW_TIPS[name]}. F fits the model to the window again, "
                              "seen from the same direction.")
            action.triggered.connect(lambda _checked=False, name=name: self.viewChosen.emit(name))
            self.view_actions[name] = action
        self.addSeparator()
        self.labels = QCheckBox("Labels")
        self.labels.setToolTip("Label the nodes and members with their numbers, and the loads "
                               "with their values")
        self.labels.toggled.connect(self.labelsToggled)
        self.addWidget(self.labels)

    def show_labels(self, on):
        """Tick Labels or not, as a new drawing starts, without asking for labels again."""
        self.labels.blockSignals(True)
        self.labels.setChecked(on)
        self.labels.blockSignals(False)


class ViewTab(QWidget):
    """The 3D view tab: the view bar over the 3D view, or over a message in its place.

    ``viewports`` makes the 3D view, given the tab as its parent: by default
    viewport.make_viewport, the best the display allows. Tests give it one of their own.
    """

    #: A click in the view: ("node", id) or ("member", id), or None off the model.
    picked = Signal(object)

    def __init__(self, viewports=None, parent=None):
        super().__init__(parent)
        self._viewports = viewports
        #: The 3D view, once it is made; see viewport.Viewport.
        self.viewport = None
        #: Why the 3D view couldn't be made, if it couldn't.
        self.failure = None
        self.project = None
        #: The view chosen last: "3D", "Front", "Top" or "Side".
        self.view = "3D"
        #: What is selected: ("node" | "member" | "members", key), or None.
        self.selection = None
        self._starting = False
        self._failed = False  # the last drawing failed, and its message shows
        self.bar = ViewBar(self)
        self.bar.setEnabled(False)
        self.bar.viewChosen.connect(self.set_view)
        self.bar.labelsToggled.connect(self.set_labels)
        self.message = QLabel(LOADING)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setStyleSheet(f"color: {palette.HINT}")
        self.pages = QStackedWidget(self)
        self.pages.addWidget(self.message)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.bar)
        layout.addWidget(self.pages, 1)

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
        self.pages.addWidget(viewport.widget)
        viewport.picked.connect(self._picked)
        viewport.viewChanged.connect(self._view_changed)
        self.bar.setEnabled(viewport.kind != "none")
        self._draw(self.view, fresh=True)

    def show_project(self, project):
        """Show ``project``, just opened or started: from the front if it is a planar frame,
        as the Tk app does, else in 3D, labelled if it is small enough, and with nothing
        selected."""
        self.project = project
        self.view = "Front" if project.settings.planar else "3D"
        self.selection = None
        self._draw(self.view, fresh=True)

    def refresh(self, project):
        """Draw ``project`` again after a change to it, as the Tk app does after an edit:
        from where the view looks now, labelled as the Labels box says, and with the
        selection kept, where the project still has it."""
        self.project = project
        self._draw()

    def _draw(self, view=None, fresh=False):
        """Draw the project from view ``view``, or with None, from where the view looks
        now. ``fresh`` says that the project is new to the tab, so it is labelled if it is
        small enough; otherwise the Labels box says. Shows the view again after a drawing
        that failed, if this one works."""
        viewport, project = self.viewport, self.project
        if viewport is None or project is None:
            return
        if viewport.kind == "none":
            self.pages.setCurrentWidget(viewport.widget)
            return
        try:
            scene = viz.model_scene(project)
            if fresh:
                labels = scene.label_count <= viz.LABEL_LIMIT
            else:
                labels = self.bar.labels.isChecked()
            self.bar.show_labels(labels)
            viewport.show_model(scene, view, labels)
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
        failed, draw the whole project again instead, from ``view`` if the change chooses
        one, as the Tk app tries again at each change: if it works now, the view shows
        again."""
        if self._failed:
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
        self._say(f"This view couldn't be drawn:\n{error}")

    def _say(self, text):
        self.message.setText(text)
        self.pages.setCurrentWidget(self.message)

    def close_viewport(self):
        """Let the 3D view go of its OpenGL, as the window closes."""
        viewport, self.viewport = self.viewport, None
        if viewport is not None:
            viewport.close()
