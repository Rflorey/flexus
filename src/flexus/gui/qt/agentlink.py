"""The window's end of the link an agent works through (flexus.app.agent.link): the settings
that let agents in (AgentAccess), and the server that ``flexus mcp --window`` connects to
(AgentLink), which runs the agent's calls on the window's project.

The calls run on the window's thread, one at a time, through a flexus.app.agent.Toolbox of the
window's session: each change is one Undo step, recorded as the client's ("Claude Code: add 12
members"), and runs go through the window's job queue, the link waiting for them in an event
loop of its own. Nothing about the agent is stored but the names the person chose to always
allow, and the logs name the client and the tools, never arguments or results.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from collections import deque
from pathlib import Path

from PySide6.QtCore import (QDir, QEventLoop, QLockFile, QObject, QStandardPaths, QTimer,
                            Signal)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from ...app import studies as runs
from ...app.agent import RunOutcome, Toolbox
from ...app.agent import link as wire
from ...app.agent.common import ToolError
from ...core.model.project import ProjectError

__all__ = ["AgentAccess", "AgentLink"]

LOG = logging.getLogger("flexus.agent")

#: The settings' keys.
ENABLED, ASK, ALWAYS = "agents/enabled", "agents/ask", "agents/always"
#: How long an agent asked about waits for an answer before it is refused, in s.
ASK_SECONDS = 120
#: How often a run the agent asked for is checked for its end, in ms.
CHECK_MS = 20
BUSY_DIALOG = ("Flexus is waiting for the user to answer a dialog. Try again once they have "
               "closed it.")
TYPING = ("The user is typing a value that Flexus can't accept yet. Try again once they have "
          "corrected it.")
BUG = ("Something went wrong inside Flexus, and the call may not have finished. Check the "
       "project with describe_project before going on.")
NOT_LET_IN = ("Something went wrong inside Flexus while it was letting the agent in. Try "
              "again.")
NO_NUMBER = "The message's id isn't a whole number, so the call wasn't made."
STOPPED_NOTE = "The user stopped the analysis."
NOT_STARTED = "Not started: the run was stopped, or an earlier study failed or was refused."


def _flag(value, default):
    if value is None:
        return default
    if isinstance(value, str):
        return value.lower() == "true"
    return bool(value)


class AgentAccess(QObject):
    """Whether agents may work on the open project (``enabled``), whether to ask each time one
    connects (``ask``), and the names of those the person chose to always allow (``always``),
    kept in ``settings``, a QSettings, if there is one. A new install lets none in.

    Settings ▸ AI agents works on a ``draft``, a dict by those names: begin() takes it,
    accept() keeps it, and cancel() drops it."""

    changed = Signal()

    def __init__(self, settings=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.enabled, self.ask, self.always = False, True, []
        if settings is not None:
            self.enabled = _flag(settings.value(ENABLED), False)
            self.ask = _flag(settings.value(ASK), True)
            kept = settings.value(ALWAYS)
            kept = [kept] if isinstance(kept, str) else list(kept or ())
            self.always = [str(name) for name in kept if name]
        self.draft = self._values()

    def _values(self):
        return {"enabled": self.enabled, "ask": self.ask, "always": list(self.always)}

    def begin(self):
        self.draft = self._values()

    def reset(self):
        """A new install's choice, in the draft."""
        self.draft = {"enabled": False, "ask": True, "always": []}

    def cancel(self):
        self.draft = self._values()

    def accept(self):
        if self.draft != self._values():
            self.enabled, self.ask = self.draft["enabled"], self.draft["ask"]
            self.always = list(self.draft["always"])
            self._write()
            self.changed.emit()

    def allow_always(self, client):
        """Keep ``client`` among those never asked about."""
        for names in (self.always, self.draft["always"]):
            if client not in names:
                names.append(client)
        self._write()

    def _write(self):
        if self.settings is None:
            return
        self.settings.setValue(ENABLED, self.enabled)
        self.settings.setValue(ASK, self.ask)
        if self.always:
            self.settings.setValue(ALWAYS, list(self.always))
        else:
            self.settings.remove(ALWAYS)
        self.settings.sync()


class AgentLink(QObject):
    """The agent link of ``window``, a MainWindow. start() serves it; one agent at a time
    holds it, from its hello until it hangs up or disconnect() lets it go. While one is
    connected, ``client`` is its name, ``since`` when it connected ("14:02") and ``changes``
    how many changes it has made; ``changed`` says when any of them changes, and ``over``
    that the agent asking or connected has gone."""

    changed = Signal()
    over = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.access = AgentAccess(window.settings, self)
        self.access.changed.connect(self._access_changed)
        self.client, self.since, self.changes = "", "", 0
        #: Whether a run the agent asked for is in the window's queue.
        self.running_studies = False
        self._server = self._lock = None
        self._buffers = {}  # by socket: what it sent that has no line's end yet
        self._holder = None  # the socket of the agent asking or connected
        self._box = None  # its Toolbox, once it is let in
        self._queue = deque()  # the holder's calls not yet answered
        self._working = False
        self._loop = None  # the event loop that waits for a run

    # ---- serving ----------------------------------------------------------------------------
    @property
    def serving(self):
        return self._server is not None

    @property
    def connected(self):
        """Whether an agent is connected."""
        return self._box is not None

    def start(self, name=None):
        """Serve the pipe ``name``, this user's by default, to this user's processes alone.
        Returns False, and serves nothing, if another Flexus window serves it."""
        if self.serving:
            return True
        try:
            name = name or wire.serving_name()
        except OSError as exc:
            LOG.warning("The agent link can't be served: %s", exc)
            return False
        if sys.platform == "win32":
            address, lock_path = name, os.path.join(QDir.tempPath(), name + ".lock")
        else:  # a socket and its lock in this user's own folder, which others can't look into
            address = _private_socket(name)
            if address is None:
                return False
            lock_path = address + ".lock"
        # A lock, since on Windows a second server can listen on the same pipe's name.
        lock = QLockFile(lock_path)
        lock.setStaleLockTime(0)  # stale only once its process has gone
        if not lock.tryLock(0):
            return False
        if sys.platform != "win32":
            QLocalServer.removeServer(address)  # what a crash left
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(address):
            LOG.warning("The agent link can't be served: %s", server.errorString())
            lock.unlock()
            return False
        server.newConnection.connect(self._accept)
        self._server, self._lock = server, lock
        return True

    def close(self):
        """Let the agent go, and serve no more: the window is closing."""
        self.disconnect()
        if self._server is not None:
            self._server.close()
            for socket in list(self._buffers):
                socket.abort()
            self._lock.unlock()
            self._server = self._lock = None

    def disconnect(self):
        """Let the agent asking or connected go, saying why."""
        socket = self._holder
        if socket is None:
            return
        self._send(socket, {"bye": wire.DISCONNECTED})
        self._release()
        socket.waitForBytesWritten(200)
        socket.disconnectFromServer()

    def _access_changed(self):
        if not self.access.enabled:
            self.disconnect()

    def _accept(self):
        while self._server is not None and self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            self._buffers[socket] = b""
            # Bound methods, not lambdas: Qt drops them with the link, which goes before the
            # server's sockets do.
            socket.readyRead.connect(self._ready)
            socket.disconnected.connect(self._hung_up)
            self._read(socket)

    def _ready(self):
        self._read(self.sender())

    def _hung_up(self):
        self._gone(self.sender())

    def _gone(self, socket):
        self._buffers.pop(socket, None)
        if socket is self._holder:
            self._release()
        socket.deleteLater()

    def _release(self):
        """Forget the holder: no agent is asking or connected."""
        was = self.client if self.connected else ""
        self._holder, self._box = None, None
        self._queue.clear()
        self.client, self.since, self.changes = "", "", 0
        self.over.emit()
        if self._loop is not None:
            self._loop.quit()
        if was:
            LOG.info("%s: disconnected", was)
            self.window.log("project", f"{was} disconnected.")
            self.changed.emit()

    # ---- messages ----------------------------------------------------------------------------
    def _read(self, socket):
        if socket not in self._buffers:
            return
        data = self._buffers[socket] + bytes(socket.readAll().data())
        *lines, rest = data.split(b"\n")
        self._buffers[socket] = rest
        for line in lines:
            if socket not in self._buffers:
                return
            self._message(socket, line)
        if len(rest) >= wire.MAX_MESSAGE:
            self._refuse(socket, "The message is too long.")

    def _message(self, socket, line):
        try:
            message = wire.decode(line)
        except wire.ProtocolError as exc:
            self._refuse(socket, str(exc))
            return
        if socket is self._holder and self._box is not None:
            self._queue.append(message)
            QTimer.singleShot(0, self._pump)
            return
        hello = message.get("hello")
        if socket is self._holder or not isinstance(hello, dict):
            self._refuse(socket, "Say hello first.")
        elif not self.access.enabled:
            self._refuse(socket, wire.OFF)
        elif self._holder is not None:
            self._refuse(socket, wire.ANOTHER)
        else:
            self._holder = socket
            client = wire.client_name(hello.get("client"))
            QTimer.singleShot(0, lambda: self._greet(socket, client))

    def _send(self, socket, message):
        try:
            data = wire.encode(message)
        except wire.ProtocolError as exc:
            data = wire.encode({"id": message.get("id"), "result": {"error": str(exc)}})
        if socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
            socket.write(data)
            socket.flush()

    def _refuse(self, socket, sentence):
        self._send(socket, {"refused": sentence})
        if socket is self._holder:
            self._release()
        self._buffers.pop(socket, None)
        socket.disconnectFromServer()

    def _greet(self, socket, client):
        """Let the agent ``client`` in, or refuse it: whatever goes wrong, it is told and
        the link is free for the next one."""
        if socket is not self._holder:
            return
        try:
            self._let_in(socket, client)
        except Exception:
            LOG.exception("%s: couldn't be let in", client)
            if socket is self._holder:
                self._refuse(socket, NOT_LET_IN)

    def _let_in(self, socket, client):
        """Let the agent ``client`` in, asking first if the person wants to be asked."""
        project = self.window.session.project.title
        if self.access.ask and client not in self.access.always:
            allow, always = self._ask(socket, client, project)
            if socket is not self._holder:  # it hung up, or was let go, while asked about
                return
            if not allow:
                self._refuse(socket, wire.DENIED)
                return
            if always:
                self.access.allow_always(client)
        if not self.access.enabled:
            self._refuse(socket, wire.OFF)
            return
        self.client, self.since, self.changes = client, time.strftime("%H:%M"), 0
        self._box = Toolbox(self.window.session, run=self._run, busy=self._busy,
                            label=self._label)
        LOG.info("%s: connected", client)
        self.window.log("project", f"{client} connected.")
        self._send(socket, {"ok": True, "project": self.window.session.project.title})
        self.changed.emit()

    def _ask(self, socket, client, project):
        """Ask about the agent on ``socket``, refusing it if nobody answers in ASK_SECONDS,
        which closes the question. Returns (allow, always)."""
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._unanswered(socket))
        timer.start(round(ASK_SECONDS * 1000))
        try:
            return self.window.dialogs.ask_agent(client, project)
        finally:
            timer.stop()

    def _unanswered(self, socket):
        if socket is self._holder and self._box is None:
            LOG.info("An agent that was asked about wasn't answered")
            self._refuse(socket, wire.UNANSWERED)

    # ---- the calls ---------------------------------------------------------------------------
    def _pump(self):
        """Answer the calls waiting, one at a time: one that arrives while another runs, as
        during a run's event loop, waits for it."""
        if self._working:
            return
        self._working = True
        try:
            while self._queue:
                socket, message = self._holder, self._queue.popleft()
                number = message.get("id")
                # Only a whole number is echoed: JSON's are at most 4300 digits, while a
                # string could fill the reply past what may be sent.
                if type(number) is not int:
                    self._send(socket, {"id": None, "result": {"error": NO_NUMBER}})
                    continue
                result = self._serve(message)
                if socket is self._holder:
                    self._send(socket, {"id": number, "result": result})
        finally:
            self._working = False
        if self._queue:
            QTimer.singleShot(0, self._pump)

    def _serve(self, message):
        """What the call ``message`` makes of the project, and write it in the Log."""
        box, client, window = self._box, self.client, self.window
        name, arguments = message.get("call"), message.get("arguments")
        if not isinstance(name, str):
            return {"error": "The message calls no tool."}
        tool = next((tool for tool in box.tools if tool.name == name), None)
        kind = tool.kind if tool is not None else None
        if kind in ("edit", "run", "file") and not window._commit_field():
            return {"error": TYPING}  # what is typed counts before anything else acts
        path = window.session.path
        box.workdir = path.parent if path is not None else _documents()
        events = []
        stop = window.session.subscribe(events.append) if kind in ("edit", "file") else None
        try:
            result = box.call(name, arguments)
        except Exception:
            LOG.exception("%s: %s failed inside Flexus", client, name if tool else "a call")
            result = {"error": BUG}
        finally:
            if stop is not None:
                stop()
        if tool is not None:
            LOG.info("%s: %s %s", client, name, "refused" if "error" in result else "done")
        self._record(client, name, events, result)
        return result

    def _record(self, client, name, events, result):
        """A line of the Log for each change and run, and the count of changes."""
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
                self.window.log("project", f"{client}: saved the project.")
                continue
            else:
                continue
            made += 1
            self.window.log("project", line)
        if name == "export_csv" and "error" not in result:
            self.window.log("project", f"{client}: exported results.")
        ran = [study for study in result.get("studies", ())
               if study["state"] != runs.STATE_NAMES[runs.NOT_RUN]] if name == "run_studies" else []
        if ran:
            self.window.log("run", f"{client}: ran {len(ran)} "
                                   f"{'study' if len(ran) == 1 else 'studies'}.")
        if made and client == self.client and self.connected:
            self.changes += made
            self.changed.emit()

    def _label(self, label):
        return f"{self.client}: {label[:1].lower()}{label[1:]}"

    def _busy(self):
        if self.window.jobs.running:
            from .window import BUSY

            return BUSY
        if QApplication.activeModalWidget() is not None:
            return BUSY_DIALOG
        return ""

    def _run(self, ids):
        """Solve the studies ``ids`` through the window's job queue, waiting until it is done
        or the agent has gone, and say how each ended."""
        window = self.window
        if window.jobs.running:
            raise ToolError(self._busy())
        ended = {}

        def done(solved, tag):
            sid = window._study_of(tag)
            if sid is not None:
                ended[sid] = ("done", solved)

        def failed(event, tag):
            sid = window._study_of(tag)
            if sid is not None:
                ended[sid] = ("failed", event.error)

        def cancelled(tag):
            sid = window._study_of(tag)
            if sid is not None:
                ended[sid] = ("cancelled", None)

        jobs = window.jobs
        slots = ((jobs.done, done), (jobs.failed, failed), (jobs.cancelled, cancelled))
        for signal, slot in slots:  # after the window's own, so it has kept the results
            signal.connect(slot)
        holder, loop = self._holder, QEventLoop()
        timer = QTimer()
        timer.setInterval(CHECK_MS)

        def check():
            if not window.jobs.running and not window._queue:
                loop.quit()

        timer.timeout.connect(check)
        self.running_studies = True
        try:
            window._run(list(ids))
            if (window.jobs.running or window._queue) and holder is self._holder:
                self._loop = loop
                timer.start()
                loop.exec()
        finally:
            timer.stop()
            self._loop = None
            self.running_studies = False
            for signal, slot in slots:
                signal.disconnect(slot)
        return {sid: self._outcome(sid, ended.get(sid)) for sid in ids}

    def _outcome(self, sid, ended):
        window = self.window
        session = window.session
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


def _private_socket(name):
    """The whole path to serve the socket ``name`` on, its folder made this user's alone, or
    None, said in the log, if it can't be served there."""
    address = wire.client_path(name)
    if len(os.fsencode(address)) >= wire.SOCKET_PATH_LIMIT:
        LOG.warning("The agent link can't be served: the path of its socket, %s, is too "
                    "long.", address)
        return None
    try:
        folder = wire.private_dir()
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        folder.chmod(0o700)  # if it was there already
    except OSError as exc:
        LOG.warning("The agent link can't be served: %s", exc)
        return None
    return address


def _documents():
    """The user's Documents folder, where a never-saved project's relative paths start."""
    return Path(QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DocumentsLocation))
