"""The project session, seen from Qt: its events as signals, and the window's edits."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ...core import units

#: What the status bar adds to the message of an edit that made the project's results out of
#: date (the Tk window, which keeps no stale results, says "cleared").
OUTDATED = "The results are out of date."


class SessionBridge(QObject):
    """Relays the events of a ProjectSession (flexus.app.session.Event) as Qt signals, so
    the window and its parts connect to them as to any signal, and Qt disconnects a part
    that is deleted. They read the session itself: a signal says only what happened.

    The window's parts make their edits with edit(), which says what each did in the
    status bar, through ``message``. So do undo() and redo(), which say what they took back
    or made again."""

    #: Another project, or the same file opened again: show it afresh.
    loaded = Signal()
    #: The project was edited; the Event says whether that dropped its results.
    edited = Signal(object)
    #: The project was written to its file, which save_as may have changed, renaming it.
    saved = Signal()
    #: The results were kept, or dropped, as by loading another project.
    resultsChanged = Signal()
    #: Another load case is the current one.
    caseChosen = Signal()
    #: What to show in the status bar about an edit made with edit().
    message = Signal(str)
    #: The units the project is shown in changed, as another project has other ones, or an
    #: edit changed them: ``units.use`` has them already, and each value shown is to be shown
    #: again.
    unitsChanged = Signal()

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        self._edit = None  # the latest edit's Event, which edit() reads back
        self._units = None  # the units last put in use
        self._stop = session.subscribe(self._relay)
        # A session can outlive its window: a deleted bridge would raise as it emitted.
        self.destroyed.connect(self._stop)

    def close(self):
        """Stop relaying the session's events."""
        self._stop()

    def edit(self, label, change, message, drops=None, model=True, cleared=True):
        """Make an edit through the session (ProjectSession.edit, which ``label`` and
        ``change`` are for), and say ``message`` in the status bar, adding that the results
        are out of date if the edit made some so. Returns what ``change`` returns. If it
        raises, as for an edit the project refuses, that goes on to the caller, and nothing
        changes or is said. ``drops`` is the session's: whose results the edit makes out of
        date, every study's by default; ``model`` says whether the edit changes the model; and
        ``cleared`` whether to add that results are out of date, if some are."""
        self._edit = None
        result = self.session.edit(label, change, drops, model)
        dropped = self._edit is not None and self._edit.dropped_results
        self.message.emit(f"{message} {OUTDATED}" if dropped and cleared else message)
        return result

    def undo(self, steps=1):
        """Take back the last ``steps`` edits (ProjectSession.undo), in one go, and say so in
        the status bar. Returns the Event."""
        return self._step(self.session.undo(steps), "Undid")

    def redo(self, steps=1):
        """Make the last ``steps`` edits that were undone again, and say so."""
        return self._step(self.session.redo(steps), "Redid")

    def _step(self, event, word):
        what = event.label if event.steps == 1 and event.label else (
            f"{event.steps} edits" if event.steps > 1 else "the edit")
        text = f"{word} {what}."
        self.message.emit(f"{text} {OUTDATED}" if event.dropped_results else text)
        return event

    def sync_units(self):
        """Put the project's units in use (flexus.core.units.use), so that every value read or
        shown from now on is in them, and say whether they are not the ones that were. The
        bridge does it before it tells of any event, so no one reads a value in the old
        ones."""
        shown = self.session.project.units
        if shown == self._units:
            return False
        self._units = shown
        units.use(shown)
        return True

    def _relay(self, event):
        changed = self.sync_units() and event.kind in ("loaded", "edited")
        if changed:
            self.unitsChanged.emit()
        if event.kind == "loaded":
            self.loaded.emit()
            self.resultsChanged.emit()
        elif event.kind == "edited":
            self._edit = event
            self.edited.emit(event)
            if event.dropped_results or event.restored_studies:
                self.resultsChanged.emit()
        elif event.kind == "saved":
            self.saved.emit()
        elif event.kind == "results":
            self.resultsChanged.emit()
        elif event.kind == "case":
            self.caseChosen.emit()
