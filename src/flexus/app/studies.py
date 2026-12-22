"""Today's one analysis seen as the studies the mockups list, for any front end.

The mockups' Browser lists a project's studies, each a type and a name ("Static — SLS-1"),
one of them current, each with its state. Until projects keep studies of their own, the one
analysis Run solves is shown as three, Static, Modal and Buckling, which run, stop and fail
together, as that one job does (StudyRuns). Each study's state is worded here: the mark a
study that isn't current shows, what the current one says on its second line, and what the
Browser lists for its results when it has none.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..core.model.project import ProjectError

__all__ = ["BUCKLING", "DIDNT_RUN", "DONE", "FAILED", "ICONS", "KINDS", "MODAL", "NOT_RUN",
           "RUNNING", "SKIPPED", "SKIP_NOTES", "STALE", "STATES", "STATE_NAMES", "STATIC",
           "TYPES", "Study", "StudyRuns", "name_of"]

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
         STALE: "Out of date · the model changed"}
#: What the Browser lists under RESULTS for the current study when it has no results.
NOTES = {NOT_RUN: "Press Run (F5) to see results.", RUNNING: "Running the analysis…",
         DIDNT_RUN: "No results: the analysis didn't run.",
         FAILED: "No results: the analysis failed.", STALE: "Out of date. Press Run (F5) again."}


@dataclass(frozen=True)
class Study:
    """A study as the Browser lists it: its ``kind`` (KINDS), its ``name`` after the dash,
    its ``state`` (STATES), ``line``, the current study's second line, and ``note``, the
    whole message or note behind a skipped or refused one."""

    kind: str
    name: str
    state: str
    line: str
    note: str = ""

    @property
    def title(self):
        """"Static — All loads"."""
        return f"{TYPES[self.kind]} — {self.name}"

    @property
    def results_note(self):
        """What RESULTS lists while the study has no results."""
        if self.state == SKIPPED:
            return f"Skipped: {reason(self.note, self.kind)}"
        return NOTES.get(self.state, NOTES[NOT_RUN])


def name_of(kind, project):
    """D1: a study's name after the dash. Static and Buckling are named by their loads, as
    the mockups' "SLS-1" and "ULS-1", which today are all the project's loads; Modal by how
    many modes it asks for, as the mockups' "12 modes"."""
    if kind == MODAL:
        modes = project.settings.modes
        return f"{modes} mode{'' if modes == 1 else 's'}"
    return "All loads"


def reason(note, kind):
    """Why a study was passed over: its note less the words that name the study."""
    prefix = SKIP_NOTES.get(kind, "")
    return note[len(prefix):] if prefix and note.startswith(prefix) else note


def _finished_line(kind, project, results):
    """D2: what a finished study says it did, as the mockups' "20/20 increments": the
    static study the beam elements it solved, the others how many modes they found of
    those asked for."""
    if kind == STATIC:
        count = results.mesh.element_count
        return f"Finished · {count} element{'' if count == 1 else 's'}"
    if kind == MODAL:
        found, asked = len(results.modal.frequencies), project.settings.modes
    else:
        found, asked = len(results.buckling.factors), project.settings.buckling_modes
    return f"Finished · {found}/{asked} mode{'' if asked == 1 else 's'}"


class StudyRuns:
    """Today's one analysis seen as three studies: their states as it runs (R4.3). The
    window tells it what happens, and studies() says where each study stands."""

    def __init__(self):
        self.loaded()

    def loaded(self):
        """A project was opened or started: nothing has run."""
        self.state, self.error = NOT_RUN, ""
        self.message, self.stopping_now = "", False
        self._before = (NOT_RUN, "")

    def edited(self):
        """The project was edited: what had run is out of date. A study that is running
        stays so, but what it would go back to if stopped is out of date too."""
        if self.state == RUNNING:
            if self._before[0] != NOT_RUN:
                self._before = (STALE, "")
        elif self.state != NOT_RUN:
            self.state, self.error = STALE, ""

    def started(self):
        """Run started the analysis."""
        self._before = (self.state, self.error)
        self.state, self.error, self.message, self.stopping_now = RUNNING, "", "", False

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

    def failed(self, error):
        """The analysis failed: refused by a problem with the project (a ProjectError, which
        says what to fix), or something else went wrong."""
        if isinstance(error, ProjectError):
            self.state, self.error = DIDNT_RUN, str(error)
        else:
            self.state, self.error = FAILED, ""
        self.stopping_now = False

    def stopped(self):
        """The analysis was stopped: each study is as it was before Run."""
        self.state, self.error = self._before
        self.stopping_now = False

    def studies(self, project, results):
        """The three studies of ``project``, whose session holds ``results`` (or None)."""
        return tuple(self._study(kind, project, results) for kind in KINDS)

    def _study(self, kind, project, results):
        name = name_of(kind, project)
        state = self.state
        if state == RUNNING:
            line = LINES["stopping"] if self.stopping_now else (
                f"Running · {self.message}" if self.message else "Running…")
            return Study(kind, name, RUNNING, line)
        if state == DIDNT_RUN:
            return Study(kind, name, DIDNT_RUN, f"Didn't run · {self.error}", self.error)
        if state in (FAILED, STALE):
            return Study(kind, name, state, LINES[state])
        if results is None:  # not run, or results that have gone
            return Study(kind, name, NOT_RUN, LINES[NOT_RUN])
        # Finished, as by Run, or with results that came another way.
        if getattr(results, kind) is None:  # results.static, .modal or .buckling
            note = next((n for n in results.notes if n.startswith(SKIP_NOTES.get(kind, "\0"))),
                        "")
            return Study(kind, name, SKIPPED, f"Skipped · {reason(note, kind)}", note)
        return Study(kind, name, DONE, _finished_line(kind, project, results))
