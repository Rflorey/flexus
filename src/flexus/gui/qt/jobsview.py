"""The bottom panel's Jobs tab: each background run of the analysis, newest first: what it
solves, a chip for its state in the Properties panel's style, a bar and words for its progress,
how long it has run, and Stop for one that is running."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from ...app.eventlog import FAILED, FINISHED, QUEUED, RUNNING, STOPPED, elapsed_text
from .chrome import DialogButton, Themed, text_width
from .look import paint_box

#: What the tab says before any run.
NONE = "No analysis has run yet. Press Run (F5)."
#: A row's height, a progress bar's width and height, and the room for the elapsed time.
ROW, BAR, BAR_H, ELAPSED = 40, 160, 4, 56
#: How often the elapsed times and the bars of running jobs are redrawn, in ms.
TICK = 250
CHIP = 20


class StateChip(Themed, QWidget):
    """A chip for a run's state, as Properties' Status chip is: 20 px high, the soft accent,
    a dot and the words, small and heavy. The dot is the accent for a run that goes or went
    well, the warning colour for one that failed or was stopped, and faint while it waits."""

    DOTS = {QUEUED: "faint", RUNNING: "accent", FINISHED: "accent", FAILED: "warning",
            STOPPED: "warning"}

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = None
        self.set_state(state)

    def set_state(self, state):
        self.state = state
        self.setAccessibleName(state)
        self.setFixedSize(round(6 + 6 + 4 + text_width(self.look.font("fsSm", 600), "Finished")
                                + 6 + 0.49), CHIP)
        self.update()

    def restyle(self):
        self.set_state(self.state)

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        paint_box(painter, rect, look, fill=look.color("accentSoft"), corners=look.px("rChip"))
        painter.setBrush(look.color(self.DOTS[self.state]))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(6, rect.center().y() - 3, 6, 6))
        painter.setFont(look.font("fsSm", 600))
        painter.setPen(look.color("text"))
        painter.drawText(rect.adjusted(16, 0, -6, 0),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.state)


class Bar(Themed, QWidget):
    """A run's progress: a track and, in the accent, the share done, or while that is unknown a
    piece that moves to and fro."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fraction = None
        self.running = False
        self.step = 0
        self.setFixedSize(BAR, 16)

    def set_progress(self, fraction, running):
        self.fraction, self.running = fraction, running
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        look = self.look
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(0, (self.height() - BAR_H) / 2, self.width(), BAR_H)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(look.color("track"))
        painter.drawRoundedRect(track, BAR_H / 2, BAR_H / 2)
        painter.setBrush(look.color("accent"))
        if self.fraction is not None:
            width = track.width() * min(max(self.fraction, 0.0), 1.0)
            painter.drawRoundedRect(QRectF(track.left(), track.top(), width, BAR_H),
                                    BAR_H / 2, BAR_H / 2)
        elif self.running:
            piece = track.width() / 4
            span = track.width() - piece
            at = abs((self.step * 4) % (2 * span) - span) if span else 0
            painter.drawRoundedRect(QRectF(track.left() + at, track.top(), piece, BAR_H),
                                    BAR_H / 2, BAR_H / 2)


class JobRow(Themed, QWidget):
    """One run: its name, state chip, progress and elapsed time, and Stop."""

    def __init__(self, record, jobs, stop, parent=None):
        super().__init__(parent)
        self.record, self.jobs = record, jobs
        self.name = QLabel(record.name)
        self.chip = StateChip(record.state)
        self.bar = Bar()
        self.message = QLabel()
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.elapsed = QLabel()
        self.elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.elapsed.setMinimumWidth(ELAPSED)
        self.stop = DialogButton("Stop", "secondary")
        self.stop.setToolTip("Stop the analysis at the next point where it can")
        self.stop.setAccessibleName("Stop the analysis")
        self.stop.clicked.connect(stop)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(12)
        for widget, stretch in ((self.name, 0), (self.chip, 0), (self.bar, 0),
                                (self.message, 1), (self.elapsed, 0), (self.stop, 0)):
            row.addWidget(widget, stretch, Qt.AlignmentFlag.AlignVCenter)
        self.setMinimumHeight(ROW)
        self.refresh()

    def refresh(self):
        """Show the record as it now stands."""
        record = self.record
        self.chip.set_state(record.state)
        self.bar.set_progress(record.fraction, record.running)
        self.bar.step += 1
        text = "Stopping…" if record.stopping else record.message
        if not record.running:
            text = ""
        self.message.setText(text)
        self.elapsed.setText(elapsed_text(record.elapsed(self.jobs.now())))
        self.stop.setVisible(record.running)
        self.stop.setEnabled(record.running and not record.stopping)
        self.name.setAccessibleName(f"{record.name}, {record.state}")

    def restyle(self):
        look = self.look
        self.name.setFont(look.font("fs", 500))
        self.message.setFont(look.font("fsSm", 400))
        self.elapsed.setFont(look.font("fsSm", 400, "mono"))
        for label, tone in ((self.name, "text"), (self.message, "muted"), (self.elapsed, "muted")):
            pal = label.palette()
            pal.setColor(label.foregroundRole(), look.color(tone))
            label.setPalette(pal)
        for part in (self.chip, self.bar, self.stop):
            part.set_look(look)
        self.name.setMinimumWidth(round(text_width(look.font("fs", 500), "Static, Modal, Buckling")
                                        + 4))


class JobsView(Themed, QScrollArea):
    """The runs, newest first. ``stopRequested`` says Stop was pressed."""

    stopRequested = Signal()

    def __init__(self, jobs, parent=None):
        super().__init__(parent)
        self.jobs = jobs  # a flexus.app.eventlog.JobList
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setAccessibleName("Jobs")
        self.body = QWidget()
        self.column = QVBoxLayout(self.body)
        self.column.setContentsMargins(16, 6, 16, 6)
        self.column.setSpacing(0)
        self.empty = QLabel(NONE)
        self.column.addWidget(self.empty)
        self.column.addStretch(1)
        self.setWidget(self.body)
        self.body.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.rows = []
        self._timer = QTimer(self)
        self._timer.setInterval(TICK)
        self._timer.timeout.connect(self.refresh)

    def add(self, record):
        """Show a new run at the top."""
        row = JobRow(record, self.jobs, self.stopRequested.emit)
        row.set_look(self.look)
        self.column.insertWidget(0, row)
        self.rows.insert(0, row)
        self.empty.hide()
        self.refresh()

    def refresh(self):
        """Show the runs as they now stand, and keep doing so every 250 ms while one runs."""
        for row in self.rows:
            row.refresh()
        running = any(row.record.running for row in self.rows)
        if running and not self._timer.isActive():
            self._timer.start()
        elif not running:
            self._timer.stop()

    def restyle(self):
        look = self.look
        self.empty.setFont(look.font("fs", 400))
        pal = self.empty.palette()
        pal.setColor(self.empty.foregroundRole(), look.color("muted"))
        self.empty.setPalette(pal)
        for row in self.rows:
            row.set_look(look)

    def sizeHint(self):  # noqa: N802
        return QSize(300, 100)
