"""A project's studies as the mockups' Browser lists them, for any front end.

The Browser lists a project's studies (flexus.core.model.project.StudyDef), each a type and a
name ("Static — SLS-1"), one of them current, each with its state. Each study runs on its own
(StudyRuns keeps where each stands, by its id). Each study's state is worded here: the mark a
study that isn't current shows, what the current one says on its second line, and what the
Browser lists for its results when it has none.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from ..core.model.project import ProjectError, StudyLoads, default_study_name

__all__ = ["BUCKLING", "DIDNT_RUN", "DONE", "FAILED", "ICONS", "KINDS", "MODAL", "NOT_RUN",
           "RUNNING", "SKIPPED", "SKIP_NOTES", "STALE", "STALE_NOTE", "STATES", "STATE_NAMES",
           "STATIC", "TYPES", "Study", "StudyRun", "StudyRuns", "loads_of_new", "name_of",
           "seconds", "title_of"]

#: Today's three studies, in the Browser's order.
STATIC, MODAL, BUCKLING = KINDS = ("static", "modal", "buckling")
#: Each study's type, as its row names it, and its icon (flexus.gui.themes.icons).
TYPES = {STATIC: "Static", MODAL: "Modal", BUCKLING: "Buckling"}
ICONS = {STATIC: "sStatic", MODAL: "sModal", BUCKLING: "sBuckling"}
#: The notes reports.analyze leaves for a study it passed over, by kind.
SKIP_NOTES = {MODAL: "Natural frequencies skipped: ", BUCKLING: "Buckling skipped: "}
#: What a study can be: not run yet, running, finished, passed over with a note, refused by
#: a problem with the project, failed in the solver, or out of date after an edit.
NOT_RUN, RUNNING, DONE, SKIPPED, DIDNT_RUN, FAILED, STALE = STATES = (
    "not_run", "running", "done", "skipped", "didnt_run", "failed", "stale")
#: Each state in words, as a screen reader says it (the mockups' check is "Finished").
STATE_NAMES = {NOT_RUN: "Not run", RUNNING: "Running", DONE: "Finished", SKIPPED: "Skipped",
               DIDNT_RUN: "Didn't run", FAILED: "Failed", STALE: "Out of date"}
#: What the current study says of its state on its second line, before any detail.
LINES = {NOT_RUN: "Not run · press Run (F5)", "stopping": "Stopping…",
         FAILED: "Failed · something went wrong in the solver",
         STALE: "Out of date · press Run (F5)"}
#: What Properties and the Plot say of results that an edit made out of date, which they show
#: greyed.
STALE_NOTE = "From the last run, before your edit"
#: What the Browser lists under RESULTS for the current study when it has no results.
NOTES = {NOT_RUN: "Press Run (F5) to see results.", RUNNING: "Running the analysis…",
         DIDNT_RUN: "No results: the analysis didn't run.",
         FAILED: "No results: the analysis failed.", STALE: "Out of date. Press Run (F5) again."}


def seconds(value):
    """How long an analysis took, as the status bar and Properties say it: "0.4 s", "4.2 s",
    "42 s"."""
    return f"{value:.1f} s" if value < 9.95 else f"{value:.0f} s"


@dataclass(frozen=True)
class Study:
    """A study as the Browser lists it: its ``kind`` (KINDS), its ``name`` after the dash,
    its ``state`` (STATES), ``line``, the current study's second line, and ``note``, the
    whole message or note behind a skipped or refused one. ``ran`` is when its analysis was
    started (seconds since the epoch) and ``took`` how long it ran, in seconds, as Properties
    gives them; None where it has not run, or the run was dropped."""

    kind: str
    name: str
    state: str
    line: str
    note: str = ""
    ran: float | None = None
    took: float | None = None
    id: int | None = None

    @property
    def title(self):
        """"Static — All loads"."""
        return title_of(self.kind, self.name)

    @property
    def results_note(self):
        """What RESULTS lists while the study has no results."""
        if self.state == SKIPPED:
            return f"Skipped: {reason(self.note, self.kind)}"
        return NOTES.get(self.state, NOTES[NOT_RUN])


def title_of(kind, name):
    """A study's title, as the Browser, Properties and the Jobs tab say it: "Static — All
    loads"."""
    return f"{TYPES[kind]} — {name}"


def name_of(kind, project):
    """D1: the name a new study of ``kind`` starts with (a study's name after the dash).
    Static and Buckling are named by their loads, as the mockups' "SLS-1" and "ULS-1";
    Modal by how many modes it asks for, as the mockups' "12 modes"."""
    return default_study_name(kind, project.settings)


def loads_of_new(kind, project):
    """The loads that a new study of ``kind`` starts with, a StudyLoads: the envelope of the
    strength combinations, if there are any and no study of its kind runs it yet; else all the
    load cases together."""
    envelope = StudyLoads("envelope", "strength")
    if (kind == MODAL or not project.envelope_combinations("strength")
            or any(s.kind == kind and s.loads == envelope for s in project.studies.values())):
        return StudyLoads()
    return envelope


def skip_note(results, kind):
    """The note in ``results`` that says why they have none of a ``kind`` of study, or ""."""
    start = SKIP_NOTES.get(kind)
    return next((note for note in results.notes if start and note.startswith(start)), "")


def reason(note, kind):
    """Why a study was passed over: its note less the words that name the study."""
    prefix = SKIP_NOTES.get(kind, "")
    return note[len(prefix):] if prefix and note.startswith(prefix) else note


def _finished_line(kind, definition, results):
    """D2: what a finished study says it did, as the mockups' "20/20 increments": the
    static study the beam elements it solved, the others how many modes they found of
    those asked for, and one of an envelope its combinations."""
    if definition.loads.what == "envelope":
        count = len(results.loads)
        return f"Finished · {count} combination{'' if count == 1 else 's'}"
    if kind == STATIC:
        count = results.mesh.element_count
        return f"Finished · {count} element{'' if count == 1 else 's'}"
    if kind == MODAL:
        found, asked = len(results.modal.frequencies), definition.modes
    else:
        found, asked = len(results.buckling.factors), definition.buckling_modes
    return f"Finished · {found}/{asked} mode{'' if asked == 1 else 's'}"


class StudyRun:
    """Where one study stands as it runs (R4.3): the window tells it what happens, and
    study() says where it stands. ``clock`` and ``wall`` tell the time (as time.monotonic and
    time.time do), so a test can set them."""

    def __init__(self, clock=time.monotonic, wall=time.time):
        self.clock, self.wall = clock, wall
        self.loaded()

    def loaded(self):
        """The study is new, or a project was opened or started: nothing has run."""
        self.state, self.error = NOT_RUN, ""
        self.message, self.stopping_now = "", False
        self.ran = self.took = self._began = None
        self._before = (NOT_RUN, "", None, None)

    def edited(self):
        """The project was edited: what had run is out of date. A study that is running
        stays so, but what it would go back to if stopped is out of date too."""
        if self.state == RUNNING:
            if self._before[0] != NOT_RUN:
                self._before = (STALE, "", *self._before[2:])
        elif self.state != NOT_RUN:
            self.state, self.error = STALE, ""

    def restored(self):
        """The study's results are the project's again, as undo or redo brought back the state
        they were solved for: it is as it was then, finished."""
        if self.state != RUNNING:
            self.state, self.error = DONE, ""

    def started(self):
        """Run started the analysis."""
        self._before = (self.state, self.error, self.ran, self.took)
        self.state, self.error, self.message, self.stopping_now = RUNNING, "", "", False
        self.ran, self.took, self._began = self.wall(), None, self.clock()

    def progressed(self, message):
        """The analysis says what it is doing. Returns whether that changed anything."""
        if self.state != RUNNING or message == self.message:
            return False
        self.message = message
        return True

    def stopping(self):
        """Stop was pressed: the analysis is stopping."""
        if self.state == RUNNING:
            self.stopping_now = True

    def finished(self, results):
        """The analysis ended with ``results``, kept; or with None, dropped, as the project
        changed while it ran."""
        self.state = DONE if results is not None else STALE
        self.error, self.stopping_now = "", False
        self._ended(results is not None)

    def failed(self, error):
        """The analysis failed: refused by a problem with the project (a ProjectError, which
        says what to fix), or something else went wrong."""
        if isinstance(error, ProjectError):
            self.state, self.error = DIDNT_RUN, str(error)
        else:
            self.state, self.error = FAILED, ""
        self.stopping_now = False
        self._ended(self.state == FAILED)

    def _ended(self, kept):
        """The run ended: its start and length stay with a study that finished or failed,
        and go with one that was dropped or refused."""
        if kept and self._began is not None:
            self.took = self.clock() - self._began
        else:
            self.ran = self.took = None
        self._began = None

    def stopped(self):
        """The analysis was stopped: each study is as it was before Run."""
        self.state, self.error, self.ran, self.took = self._before
        self._began = None
        self.stopping_now = False

    def study(self, sid, definition, results):
        """The Study of ``definition``, the project's study ``sid``, whose session holds
        ``results`` (or None)."""
        kind, name = definition.kind, definition.name
        state = self.state
        if state == RUNNING:
            line = LINES["stopping"] if self.stopping_now else (
                f"Running · {self.message}" if self.message else "Running…")
            return Study(kind, name, RUNNING, line, ran=self.ran, id=sid)
        if state == DIDNT_RUN:
            return Study(kind, name, DIDNT_RUN, f"Didn't run · {self.error}", self.error, id=sid)
        if state in (FAILED, STALE):
            return Study(kind, name, state, LINES[state], ran=self.ran, took=self.took, id=sid)
        if results is None:  # not run, or results that have gone
            return Study(kind, name, NOT_RUN, LINES[NOT_RUN], id=sid)
        # Finished, as by Run, or with results that came another way.
        if not results.has(kind):
            note = skip_note(results, kind)
            return Study(kind, name, SKIPPED, f"Skipped · {reason(note, kind)}", note,
                         self.ran, self.took, sid)
        return Study(kind, name, DONE, _finished_line(kind, definition, results),
                     ran=self.ran, took=self.took, id=sid)


class StudyRuns:
    """Where each of a project's studies stands as it runs, by the study's id. The window tells
    it what happens to a study, and studies() says where each stands. ``clock`` and ``wall``
    tell the time (as time.monotonic and time.time do), so a test can set them."""

    def __init__(self, clock=time.monotonic, wall=time.time):
        self.clock, self.wall = clock, wall
        self._runs = {}

    def of(self, sid):
        """The StudyRun of study ``sid``, made as it is first asked for."""
        run = self._runs.get(sid)
        if run is None:
            run = self._runs[sid] = StudyRun(self.clock, self.wall)
        return run

    def state_of(self, sid):
        return self.of(sid).state

    @property
    def running(self):
        """The id of the study that is running, or None."""
        return next((sid for sid, run in self._runs.items() if run.state == RUNNING), None)

    def loaded(self):
        """A project was opened or started: nothing has run."""
        self._runs = {}

    def forget(self, sid):
        """The study ``sid`` was deleted."""
        self._runs.pop(sid, None)

    def edited(self, ids=None):
        """The project was edited: what had run is out of date, for all the studies, or those
        in ``ids``."""
        for sid, run in self._runs.items():
            if ids is None or sid in ids:
                run.edited()

    def restored(self, sid):
        """The results of study ``sid`` are the project's again (undo or redo)."""
        self.of(sid).restored()

    def known(self):
        """The ids of the studies it has a record of."""
        return list(self._runs)

    def started(self, sid):
        self.of(sid).started()

    def progressed(self, sid, message):
        return self.of(sid).progressed(message)

    def stopping(self, sid):
        self.of(sid).stopping()

    def finished(self, sid, results):
        self.of(sid).finished(results)

    def failed(self, sid, error):
        self.of(sid).failed(error)

    def stopped(self, sid):
        self.of(sid).stopped()

    def studies(self, project, results=None):
        """The studies of ``project``, in order, whose session holds ``results``: a dict of
        each study's by its id, or None."""
        results = results or {}
        return tuple(self.of(sid).study(sid, definition, results.get(sid))
                     for sid, definition in project.studies.items())
