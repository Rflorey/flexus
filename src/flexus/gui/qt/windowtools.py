"""The window's tool server, which the agent link (flexus.gui.qt.agentlink) and the Assistant
share: it runs a Toolbox's calls on the window's project, on the window's thread, one at a
time, whoever makes them. A call that arrives while another runs, as during a run's event
loop, waits for it.

Each caller has a name, which labels its edits for Undo and its lines in the Log ("Claude
Code: add 12 members"), and a Toolbox of its own. The logs name the caller and the tools,
never arguments or results.
"""

from __future__ import annotations

import logging
from collections import deque
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, QStandardPaths, QTimer
from PySide6.QtWidgets import QApplication

from ...app import checks
from ...app import studies as runs
from ...app.agent import RunOutcome, Toolbox
from ...app.agent.common import ToolError
from ...app.agent.running import removed_outcome
from ...app.assistant.chat import ToolOutcome
from ...core.model.project import ProjectError

__all__ = ["Caller", "WindowTools", "documents"]

LOG = logging.getLogger("flexus.agent")

#: How often a run a caller asked for is checked for its end, in ms.
CHECK_MS = 20
BUSY_DIALOG = ("Flexus is waiting for the user to answer a dialog. Try again once they have "
               "closed it.")
TYPING = ("The user is typing a value that Flexus can't accept yet. Try again once they have "
          "corrected it.")
BUG = ("Something went wrong inside Flexus, and the call may not have finished. Check the "
       "project with describe_project before going on.")
STOPPED_NOTE = "The user stopped the analysis."
#: What an agent is told of member checks that came to nothing.
CHECKS_STOPPED = "The user stopped the member checks."
CHECKS_STALE = "The project changed while its members were checked. Check them again."
NOT_STARTED = "Not started: the run was stopped, or an earlier study failed or was refused."
NO_CALL = "The message calls no tool."


def documents():
    """The user's Documents folder, where a never-saved project's relative paths start."""
    return Path(QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DocumentsLocation))


class Caller:
    """One user of the window's tools, ``name``. ``changes(n)``, if given, hears how many
    changes each of its calls made. drop() when it has gone."""

    def __init__(self, tools, name, log_name, changes, folder):
        self.tools, self.name, self.log_name = tools, name, log_name
        self.changes, self.folder = changes, folder
        self.dropped = False
        self.box = Toolbox(tools.window.session, run=lambda ids: tools._run(self, ids),
                           check=lambda: tools._check(self), busy=tools._busy,
                           label=self._label)

    def _label(self, label):
        return f"{self.name}: {label[:1].lower()}{label[1:]}"

    def submit(self, name, arguments, done, *, later=True):
        """Run the tool ``name`` once the calls before it are done, then ``done(outcome)``, a
        ToolOutcome. With ``later`` false, at once if no call runs."""
        self.tools._submit((self, name, arguments, done), later)

    def cancel(self):
        """Drop the calls not yet started: their ``done`` isn't called."""
        self.tools._forget(self)

    def drop(self):
        """The caller has gone: drop its calls, and stop waiting for a run it asked for."""
        self.dropped = True
        self.tools._gone(self)


class WindowTools(QObject):
    """The tool server of ``window``, a MainWindow."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._queue = deque()  # (caller, name, arguments, done)
        self._working = False
        self._loop = self._running_for = None  # a run's event loop, and whose it is
        #: Whether a run a caller asked for is in the window's queue.
        self.running_studies = False

    def caller(self, name, *, log_name=None, changes=None, folder=documents):
        """A new Caller named ``name``; the logs call it ``log_name``, by default its name.
        ``folder()`` is where relative paths start for a never-saved project."""
        return Caller(self, name, log_name or name, changes, folder)

    def _submit(self, job, later):
        self._queue.append(job)
        if later:
            QTimer.singleShot(0, self._pump)
        else:
            self._pump()

    def _forget(self, caller):
        self._queue = deque(job for job in self._queue if job[0] is not caller)

    def _gone(self, caller):
        self._forget(caller)
        if self._loop is not None and self._running_for is caller:
            self._loop.quit()

    def _pump(self):
        if self._working:
            return
        self._working = True
        try:
            while self._queue:
                caller, name, arguments, done = self._queue.popleft()
                done(self._serve(caller, name, arguments))
        finally:
            self._working = False
        if self._queue:
            QTimer.singleShot(0, self._pump)

    def _serve(self, caller, name, arguments):
        """What the call makes of the project, as a ToolOutcome, written in the Log."""
        window = self.window
        box, session = caller.box, window.session
        before = session.revision
        if not isinstance(name, str):
            return ToolOutcome({"error": NO_CALL}, before, before)
        tool = next((tool for tool in box.tools if tool.name == name), None)
        kind = tool.kind if tool is not None else None
        if kind in ("edit", "run", "file") and not window._commit_field():
            return ToolOutcome({"error": TYPING}, before, before)  # what is typed counts first
        before = session.revision
        path = session.path
        box.workdir = path.parent if path is not None else caller.folder()
        events = []
        stop = session.subscribe(events.append) if kind in ("edit", "file") else None
        try:
            result = box.call(name, arguments)
        except Exception:
            LOG.exception("%s: %s failed inside Flexus", caller.log_name,
                          name if tool else "a call")
            result = {"error": BUG}
        finally:
            if stop is not None:
                stop()
        if tool is not None:
            LOG.info("%s: %s %s", caller.log_name, name,
                     "refused" if "error" in result else "done")
        self._record(caller, name, events, result)
        labels = tuple(e.label for e in events if e.kind == "edited")
        return ToolOutcome(result, before, session.revision, labels)

    def _record(self, caller, name, events, result):
        """A line of the Log for each change and run, and the count of changes."""
        client, window = caller.name, self.window
        made = 0
        for event in events:
            if event.kind == "edited":
                if event.step == "edit":
                    line = f"{event.label}."
                else:
                    what = event.label.removeprefix(f"{client}: ") or "a change"
                    line = f"{client}: {'undid' if event.step == 'undo' else 'redid'} {what}."
            elif event.kind == "loaded":
                what = "started a new project" if name == "new_project" else "opened a project"
                line = f"{client}: {what}."
            elif event.kind == "saved":
                window.log("project", f"{client}: saved the project.")
                continue
            else:
                continue
            made += 1
            window.log("project", line)
        if name == "export_csv" and "error" not in result:
            window.log("project", f"{client}: exported results.")
        ran = [study for study in result.get("studies", ())
               if study["state"] != runs.STATE_NAMES[runs.NOT_RUN]] if name == "run_studies" else []
        if ran:
            window.log("run", f"{client}: ran {len(ran)} "
                              f"{'study' if len(ran) == 1 else 'studies'}.")
        if made and caller.changes is not None and not caller.dropped:
            caller.changes(made)

    def _busy(self):
        if self.window.jobs.running:
            from .window import BUSY

            return BUSY
        if QApplication.activeModalWidget() is not None:
            return BUSY_DIALOG
        return ""

    def _run(self, caller, ids):
        """Solve the studies ``ids`` through the window's job queue, waiting until it is done
        or the caller has gone, and say how each ended."""
        window = self.window
        ended = self._follow(caller, lambda: window._run(list(ids)), window._study_of)
        return {sid: self._outcome(sid, ended.get(sid)) for sid in ids}

    def _check(self, caller):
        """The checks of the members of the project as it is (flexus.app.checks.check), as a job
        of the window's, waiting until it is done or the caller has gone."""
        window = self.window
        if not window._commit_field():  # what is typed counts first
            raise ToolError(TYPING)
        project = window.session.project
        ended = self._follow(caller, window.check_members,
                             lambda tag: tag if tag == window.CHECKS else None)
        how, value = ended.get(window.CHECKS, ("cancelled", None))
        if how == "cancelled":
            raise ToolError(CHECKS_STOPPED)
        if how == "failed":
            if isinstance(value, ProjectError):
                raise value
            raise ToolError(f"Something went wrong as the members were checked: {value}")
        if window.session.project is not project:
            raise ToolError(CHECKS_STALE)
        window.log("run", f"{caller.name}: checked the members.")
        return checks.kept(project)

    def _follow(self, caller, start, named):
        """Have ``start()`` put jobs in the window's queue, and wait until they are done or the
        caller has gone. Returns how each ended by its name, ``named(tag)``, None for a job
        that is none of them: ("done", its result), ("failed", its error) or ("cancelled",
        None)."""
        window = self.window
        if window.jobs.running:
            raise ToolError(self._busy())
        ended = {}

        def keep(tag, how, value=None):
            name = named(tag)
            if name is not None:
                ended[name] = how, value

        def done(result, tag):
            keep(tag, "done", result)

        def failed(event, tag):
            keep(tag, "failed", event.error)

        def cancelled(tag):
            keep(tag, "cancelled")

        jobs = window.jobs
        slots = ((jobs.done, done), (jobs.failed, failed), (jobs.cancelled, cancelled))
        for signal, slot in slots:  # after the window's own, so it has kept the results
            signal.connect(slot)
        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(CHECK_MS)

        def check():
            if not window.jobs.running and not window._queue:
                loop.quit()

        timer.timeout.connect(check)
        self.running_studies = True
        try:
            start()
            if (window.jobs.running or window._queue) and not caller.dropped:
                self._loop, self._running_for = loop, caller
                timer.start()
                loop.exec()
        finally:
            timer.stop()
            self._loop = self._running_for = None
            self.running_studies = False
            for signal, slot in slots:
                signal.disconnect(slot)
        return ended

    def _outcome(self, sid, ended):
        window = self.window
        session = window.session
        if sid not in session.project.studies:
            return removed_outcome()
        if ended is None:
            return RunOutcome(runs.NOT_RUN, note=NOT_STARTED)
        how, value = ended
        took = window.studies.of(sid).took
        if how == "cancelled":
            return RunOutcome(runs.NOT_RUN, note=STOPPED_NOTE)
        if how == "failed":
            if isinstance(value, ProjectError):
                return RunOutcome(runs.DIDNT_RUN, note=str(value))
            return RunOutcome(runs.FAILED, took,
                              note=f"Something went wrong in the solver: {value}")
        definition = session.project.studies[sid]
        study = window.studies.of(sid).study(sid, definition, session.results_of(sid))
        if study.state == runs.STALE:
            return RunOutcome(runs.STALE, took, note="The project changed while it ran.")
        return RunOutcome(study.state, took, tuple(value.summary), study.note)
