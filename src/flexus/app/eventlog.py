"""What the bottom panel's Log and Jobs tabs keep, for any front end: a timestamped entry for each
thing that happened to the project and its analyses, and a record of each background run, with
how it is going. Nothing here imports Qt.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

__all__ = ["Entry", "EventLog", "JobList", "JobRecord", "clock_text", "elapsed_text"]

#: The states of a run, as the Jobs tab's chip says them.
QUEUED, RUNNING, FINISHED, FAILED, STOPPED = STATES = (
    "Queued", "Running", "Finished", "Failed", "Stopped")
ENDED = (FINISHED, FAILED, STOPPED)


def clock_text(when):
    """When something happened, as the log writes it: "14:03:27", local time."""
    return time.strftime("%H:%M:%S", time.localtime(when))


def elapsed_text(seconds):
    """How long a run has gone on: "0.4 s", "4.2 s", "42 s", "1 min 5 s"."""
    if seconds < 9.95:
        return f"{seconds:.1f} s"
    if seconds < 59.5:
        return f"{seconds:.0f} s"
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s"


@dataclass(frozen=True)
class Entry:
    """One line of the log: ``when`` (seconds since the epoch), its ``kind`` ("project",
    "run") and its ``text``, which may run to several lines."""

    when: float
    kind: str
    text: str

    def line(self):
        return f"{clock_text(self.when)}  {self.text}"


class EventLog:
    """The entries so far, oldest first."""

    def __init__(self, wall=time.time):
        self.entries = []
        self._wall = wall

    def add(self, kind, text):
        entry = Entry(self._wall(), kind, text)
        self.entries.append(entry)
        return entry

    def text(self):
        return "\n".join(entry.line() for entry in self.entries)


@dataclass
class JobRecord:
    """A background run: its ``name`` (the studies it solves), its ``state`` (STATES), the
    ``fraction`` of the way through and ``message`` of what it is doing, as its handle says,
    and when it ``started`` and ``ended`` (monotonic seconds; ``ended`` is None while it
    runs)."""

    name: str
    state: str = QUEUED
    fraction: float | None = None
    message: str = ""
    started: float = 0.0
    ended: float | None = None
    stopping: bool = field(default=False)

    @property
    def running(self):
        return self.state not in ENDED

    def elapsed(self, now):
        return (self.ended if self.ended is not None else now) - self.started


class JobList:
    """Every run of this session, oldest first."""

    def __init__(self, clock=time.monotonic):
        self.records = []
        self._clock = clock

    def start(self, name):
        record = JobRecord(name, RUNNING, None, "", self._clock())
        self.records.append(record)
        return record

    def end(self, record, state):
        record.state, record.ended, record.stopping = state, self._clock(), False
        if state == FINISHED:
            record.fraction = 1.0

    def now(self):
        return self._clock()
