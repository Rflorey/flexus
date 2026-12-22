"""Running the window's analyses as background jobs (flexus.app.jobs), with progress and
Cancel.

A JobController submits each job to the window's runner and checks on it every 50 ms, as
the Tk window does, so the window stays responsive while it runs. A job that runs longer
than 0.4 s gets a ProgressDialog, so one that ends at once doesn't flash one. Cancel asks
the job to stop at its next safe point, and the job runs until it gets there; only its end
closes the dialog. The job's end comes as a signal, with the tag it was started with, such
as the revision of the project it solves, so the window can tell whether the results
still match the project.

The dialog keeps the person out of the window while the job runs. Qt lets the newest box
of a window block the others, so the dialog waits to open while another box is open, such
as a question the window asks: opened over that box, it would block it until the job
ended. And once the job is stopping, the dialog lets go of the window, which can then be
used, and closed, while the job stops.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QLayout, QProgressBar,
                               QPushButton, QVBoxLayout)

#: How often the window checks on a job, in milliseconds, and how long a job runs before
#: its progress window opens: the Tk window's times.
POLL_MS = 50
PROGRESS_DELAY_MS = 400
#: The kinds of JobEvent that end a job. A runner may send others, which leave it running.
ENDS = ("done", "failed", "cancelled")
#: What the progress window says while an analysis stops, as the Tk window does.
STOPPING = "Stopping at the next point where the analysis can…"


class ProgressDialog(QDialog):
    """The progress window: what the analysis is doing, a bar, and Cancel. While the
    analysis runs, it keeps the person out of the window behind it, as the Tk window's
    does.

    Cancel, Escape and the title bar's close button ask the analysis to stop, through
    ``cancelRequested``, and Cancel then turns into Stopping…. The window stays until the
    analysis has stopped, as only its end closes it (end()), but it lets go of the window
    behind it (show_stopping)."""

    cancelRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Running the analysis")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.label = QLabel("Starting…")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setMinimumWidth(self.fontMetrics().averageCharWidth() * 56)
        note = QLabel("Cancel stops the analysis at the next point where it can. Solving the "
                      "equations of a large model can't be stopped part-way.")
        note.setWordWrap(True)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancelRequested)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.label)
        layout.addWidget(self.bar)
        layout.addWidget(note)
        layout.addLayout(buttons)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)  # as Tk's: no resizing
        self.stopping = False
        self._ended = False
        self.show_progress(None, "")

    def show_progress(self, fraction, message):
        """Show the job's latest progress, as its handle gives it: ``fraction`` of the way
        through, or None while it can't say, which moves the bar to and fro; and
        ``message``, what it is doing, unless it is stopping, which the window keeps
        saying."""
        if fraction is None:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(round(1000 * min(max(fraction, 0.0), 1.0)))
        if not self.stopping:
            self.label.setText(message or "Starting…")

    def show_stopping(self):
        """Say that the analysis is stopping, and that it can't be cancelled again, and let
        go of the window behind, so that it can be used, and closed, while the analysis
        stops, as the Tk window can. Qt ignores the close button of a window that a box
        blocks: kept out, the person couldn't close the window until the analysis stopped,
        which a large model's solve can't do part-way."""
        self.stopping = True
        self.label.setText(STOPPING)
        self.cancel_button.setText("Stopping…")
        self.cancel_button.setEnabled(False)
        if self.windowModality() == Qt.WindowModality.NonModal:
            return
        shown = self.isVisible()
        where = self.pos()
        if shown:
            self.hide()  # Qt takes in a window's new modality only as it is shown
        self.setWindowModality(Qt.WindowModality.NonModal)
        if shown:
            self.move(where)  # where it was, not centred over the window again
            self.show()

    def end(self):
        """Close the window, as the job has ended."""
        self._ended = True
        self.done(0)

    def reject(self):
        # Escape, and the title bar's close button, which QDialog turns into reject: they ask
        # the job to stop, and the window stays until it has.
        if self._ended:
            super().reject()
        else:
            self.cancelRequested.emit()


class JobController(QObject):
    """Runs the jobs of the window ``parent`` on ``runner``, one at a time.

    The end of each job comes as a signal with the ``tag`` it was started with: ``done``
    with the job's result, ``failed`` with the JobEvent, whose ``error`` and ``details``
    say why, or ``cancelled``. ``stateChanged`` says that a job started, was asked to stop
    or ended, for the window to update what it allows. ``progressShown`` gives the progress
    window as it opens, for the window to lend it keys. ``progressed`` gives the job's
    progress, (fraction or None, message), each time it changes.

    If the window is deleted, the job it was running is cancelled, as it can no longer
    show the outcome."""

    done = Signal(object, object)
    failed = Signal(object, object)
    cancelled = Signal(object)
    stateChanged = Signal()
    progressShown = Signal(object)
    progressed = Signal(object, str)

    def __init__(self, runner, parent):
        super().__init__(parent)
        self.runner = runner
        self.handle = None  # the job's, while one runs
        self.tag = None
        self.stopping = False
        self.dialog = None
        self._cancel_with_window = None
        self._progress = None
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.poll)
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(PROGRESS_DELAY_MS)
        self._delay.timeout.connect(self.show_progress)

    @property
    def running(self):
        """Whether a job is running, even one asked to stop."""
        return self.handle is not None

    def start(self, fn, *args, tag=None):
        """Run ``fn(*args)`` as a job, which must follow flexus.app.jobs's rules. A runner
        that runs it at once, as InlineJobRunner does, has its end signalled before this
        returns. If submitting it raises, as for arguments that can't be copied, nothing
        has started."""
        if self.running:
            raise RuntimeError("A job is running already: the window runs one at a time.")
        # A busy pointer while the runner copies the arguments, which takes a moment for a
        # large model, or runs the job, for one that runs it at once. Not while a job that
        # has ended already says how, which may open a box.
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            handle = self.runner.submit(fn, *args)
        finally:
            QApplication.restoreOverrideCursor()
        self.handle, self.tag, self.stopping = handle, tag, False
        self._progress = None  # the progress last said
        # Not through self, which is gone by the time its destroyed signal comes.
        self._cancel_with_window = self.destroyed.connect(handle.cancel)
        self.stateChanged.emit()
        if not self.poll():
            self._timer.start()
            self._delay.start()

    def cancel(self):
        """Ask the job to stop at its next safe point. It runs until it gets there."""
        if self.handle is None or self.stopping:
            return
        self.stopping = True
        self.handle.cancel()
        if self.dialog is not None:
            self.dialog.show_stopping()
        self.stateChanged.emit()

    def poll(self):
        """Check on the job, as the window does every 50 ms while it runs: if it has ended,
        say how, and otherwise show its progress. Events that don't end a job are left
        alone. Returns whether no job is running now."""
        handle = self.handle
        if handle is None:
            return True
        ends = [event for event in handle.poll() if event.kind in ENDS]
        if ends:
            self._end(ends[-1])
            return True
        progress = handle.progress
        if progress != self._progress:
            self._progress = progress
            fraction, message = progress
            self.progressed.emit(fraction, str(message or ""))
        if self.dialog is not None:
            self.dialog.show_progress(*progress)
        return False

    def show_progress(self):
        """Open the progress window, as for a job that has run for a while, or bring it to
        the front if it is open. While another box is open, the progress window waits for
        it, and opens a moment after it closes: opened over it, the progress window would
        block it, and the answer the window may be waiting for, until the job ended."""
        if self.handle is None:
            return
        if self.dialog is None:
            if QApplication.activeModalWidget() is not None:
                self._delay.start()  # try again in a moment
                return
            self.dialog = ProgressDialog(self.parent())
            self.dialog.cancelRequested.connect(self.cancel)
            self.progressShown.emit(self.dialog)
            if self.stopping:
                self.dialog.show_stopping()
            self.dialog.show_progress(*self.handle.progress)
            self.dialog.show()
        self.raise_progress()

    def raise_progress(self):
        """Bring the progress window to the front, if it is open, as when the person asks
        for something that has to wait until the job ends."""
        if self.dialog is not None:
            self.dialog.raise_()
            self.dialog.activateWindow()

    def hide_progress(self):
        """Close the progress window, if it is open, and leave the job running, as when the
        window closes while its job stops."""
        self._delay.stop()
        if self.dialog is not None:
            self.dialog.end()
            self.dialog.deleteLater()
            self.dialog = None

    def _end(self, event):
        self._timer.stop()
        self.hide_progress()
        QObject.disconnect(self._cancel_with_window)
        tag = self.tag
        self.handle = self.tag = self._cancel_with_window = None
        self.stopping = False
        self.stateChanged.emit()
        if event.kind == "done":
            self.done.emit(event.result, tag)
        elif event.kind == "cancelled":
            self.cancelled.emit(tag)
        else:
            self.failed.emit(event, tag)
