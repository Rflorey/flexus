"""The project session, seen from Qt: its events as signals."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class SessionBridge(QObject):
    """Relays the events of a ProjectSession (flexus.app.session.Event) as Qt signals, so
    the window and its parts connect to them as to any signal, and Qt disconnects a part
    that is deleted. They read the session itself: a signal says only what happened."""

    #: Another project, or the same file opened again: show it afresh.
    loaded = Signal()
    #: The project was edited; the Event says whether that dropped its results.
    edited = Signal(object)
    #: The project was written to its file, which save_as may have changed, renaming it.
    saved = Signal()
    #: The results were kept, or dropped, as by loading another project.
    resultsChanged = Signal()

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self._stop = session.subscribe(self._relay)
        # A session can outlive its window: a deleted bridge would raise as it emitted.
        self.destroyed.connect(self._stop)

    def close(self):
        """Stop relaying the session's events."""
        self._stop()

    def _relay(self, event):
        if event.kind == "loaded":
            self.loaded.emit()
            self.resultsChanged.emit()
        elif event.kind == "edited":
            self.edited.emit(event)
            if event.dropped_results:
                self.resultsChanged.emit()
        elif event.kind == "saved":
            self.saved.emit()
        elif event.kind == "results":
            self.resultsChanged.emit()
