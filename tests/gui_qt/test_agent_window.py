"""An agent's tools (flexus.app.agent) on the window's session: what they change shows in the
window at once, its Undo takes it back, and they wait while an analysis runs. And an agent
connected to the window through the agent link, as ``flexus mcp --window`` connects: a client
in a thread, on a pipe of the test's own."""

import os
import threading
import time
from uuid import uuid4

import pytest
from made_files import write_photo
from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QDialog
from test_checks import beam

from flexus.app import checks, templates
from flexus.app.agent import Toolbox
from flexus.app.agent import link as wire
from flexus.app.jobs import JobEvent
from flexus.app.studies import DONE, NOT_RUN
from flexus.core.model.design import Design
from flexus.gui.qt import agentask, agentlink, agents_page, windowtools
from flexus.gui.qt.agentlink import AgentAccess, AgentLink
from flexus.gui.qt.jobs import ProgressDialog
from flexus.gui.qt.settings import SettingsDialog
from flexus.gui.qt.window import BUSY
from flexus.mcp.window import WindowLink

from .runners import ManualRunner


def toolbox(window):
    return Toolbox(window.session, busy=lambda: BUSY if window.jobs.running else "")


def test_rows_added_show_at_once_and_undo_takes_them_back(window):
    window.new_example("Cantilever beam")
    geometry = window.browser_panel.counts()["Geometry"]
    result = toolbox(window).call("add_rows", {"table": "nodes", "rows": [{"x": 4}, {"x": 5}]})
    assert result["keys"] == [3, 4]
    assert geometry.endswith("2 nodes")
    assert window.browser_panel.counts()["Geometry"].endswith("4 nodes")
    assert window.undo_action.isEnabled() and "Add 2 nodes" in window.undo_action.toolTip()
    window.undo()
    assert window.browser_panel.counts()["Geometry"] == geometry


def test_results_of_a_run_show_in_the_window(window):
    window.new_example("Cantilever beam")
    result = toolbox(window).call("run_studies", {"studies": [window.current_study]})
    assert result["studies"][0]["state"] == "Finished"
    assert window.session.results_of(window.current_study) is not None
    assert window.export_action.isEnabled()
    listed = window.studies.studies(window.session.project, window.session.study_results)
    assert listed[0].state == DONE


class TestToolboxWithAManualRunner:
    @pytest.fixture
    def runner(self):
        return ManualRunner()

    def test_edits_and_runs_wait_while_an_analysis_runs(self, window, runner):
        window.new_example("Cantilever beam")
        project = window.session.project
        window.run_analysis()
        box = toolbox(window)
        for name, arguments in (("add_rows", {"table": "nodes", "rows": [{"x": 9}]}),
                                ("delete_rows", {"table": "nodes", "keys": [2]}),
                                ("run_studies", {})):
            assert box.call(name, arguments) == {"error": BUSY}
        assert window.session.project is project and len(runner.jobs) == 1


# ---- through the agent link --------------------------------------------------------------------

class Call:
    """A call of ``agent``, a WindowLink, made in a thread while the window goes on."""

    def __init__(self, agent, name, arguments=None):
        self.result = None
        self.thread = threading.Thread(target=self._run, args=(agent, name, arguments),
                                       daemon=True)
        self.thread.start()

    def _run(self, agent, name, arguments):
        self.result = agent.call(name, arguments)

    def wait(self, seconds=20.0):
        """Run the window's events until the call is answered."""
        end = time.monotonic() + seconds
        while self.thread.is_alive():
            assert time.monotonic() < end, "no answer from the window"
            QApplication.processEvents()
            time.sleep(0.002)
        return self.result


def call(agent, name, arguments=None):
    return Call(agent, name, arguments).wait()


@pytest.fixture
def link(window):
    """The window's agent link, serving a pipe of the test's own, agents let in unasked."""
    window.new_example("Cantilever beam")
    served = window.agent_link
    assert served.start(os.environ["FLEXUS_AGENT_PIPE"])
    served.access.enabled, served.access.ask = True, False
    yield served
    served.close()


@pytest.fixture
def agents():
    """agents(name) -> a WindowLink to the test's pipe, closed after the test."""
    made = []

    def make(name="Claude Code"):
        made.append(WindowLink(client=name))
        return made[-1]

    yield make
    for agent in made:
        agent.close()


def nodes(window):
    return len(window.session.project.nodes)


def add_node(x=9):
    return "add_rows", {"table": "nodes", "rows": [{"x": x}]}


def test_the_client_without_qt_reaches_a_real_local_server(qtbot):
    name = f"flexus-test-path-{uuid4().hex[:12]}"
    path = wire.client_path(name)
    if os.name != "nt":
        wire.private_dir().mkdir(parents=True, exist_ok=True)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    assert server.listen(name if os.name == "nt" else path), server.errorString()
    try:
        if os.name != "nt":
            assert path == server.fullServerName()
        got = []

        def client():
            agent = WindowLink(path, "Claude Code")
            got.append(agent.call("describe_project"))

        thread = threading.Thread(target=client, daemon=True)
        thread.start()
        qtbot.waitUntil(server.hasPendingConnections, timeout=5000)
        socket = server.nextPendingConnection()
        qtbot.waitUntil(lambda: socket.canReadLine(), timeout=5000)
        assert wire.decode(bytes(socket.readLine().data()))["hello"]["client"] == "Claude Code"
        socket.write(wire.encode({"refused": wire.DENIED}))
        socket.flush()
        qtbot.waitUntil(lambda: not thread.is_alive(), timeout=5000)
        assert got == [{"error": wire.DENIED}]
        socket.abort()
    finally:
        server.close()


unix_only = pytest.mark.skipif(os.name == "nt", reason="Unix sockets")


@unix_only
def test_the_socket_is_in_the_users_own_folder_and_the_client_finds_it(window, agents,
                                                                      monkeypatch):
    monkeypatch.delenv("FLEXUS_AGENT_PIPE")  # the name a user's window serves
    folder = wire.private_dir()
    folder.chmod(0o755)
    window.agent_link.access.enabled, window.agent_link.access.ask = True, False
    assert window.agent_link.start()
    try:
        path = folder / "agent.sock"
        assert str(path) == wire.client_path(wire.serving_name()) and path.exists()
        assert folder.stat().st_mode & 0o777 == 0o700
        assert (folder / "agent.sock.lock").exists()
        assert "error" not in call(agents(), "describe_project")
    finally:
        window.agent_link.close()


@unix_only
def test_a_socket_path_too_long_is_said_and_not_served(window, tmp_path, monkeypatch, caplog):
    monkeypatch.delenv("FLEXUS_AGENT_PIPE")
    monkeypatch.setenv("FLEXUS_STATE_DIR", str(tmp_path / ("x" * 100)))
    assert not window.agent_link.start() and not window.agent_link.serving
    assert "too long" in caplog.text


def test_agents_are_off_on_a_new_install_and_refused(window, agents, dialogs):
    access = window.agent_link.access
    assert (access.enabled, access.ask, access.always) == (False, True, [])
    assert window.agent_link.start(os.environ["FLEXUS_AGENT_PIPE"])
    try:
        assert call(agents(), "describe_project") == {"error": wire.OFF}
        assert not window.agent_link.connected and not window.agent_item.isVisible()
        assert dialogs.asked == []
    finally:
        window.agent_link.close()


def test_a_second_window_does_not_serve_a_name_that_is_served(window, link, qtbot):
    other = AgentLink(window)
    assert not other.start(os.environ["FLEXUS_AGENT_PIPE"]) and not other.serving
    other.close()
    assert link.serving


def test_allow_dont_allow_and_always_allow(window, link, agents, dialogs, settings):
    link.access.ask = True
    title = window.session.project.title
    dialogs.answers.append(("ask_agent", (False, False)))
    refused = agents()
    assert call(refused, "describe_project") == {"error": wire.DENIED}
    assert dialogs.asked[-1] == ("ask_agent", "Claude Code", title) and not link.connected
    dialogs.answers.append(("ask_agent", (True, False)))  # asked again at the next call
    assert call(refused, "describe_project")["name"] == title
    assert link.connected and link.access.always == []
    link.disconnect()
    assert "error" in call(refused, "describe_project")  # told it was disconnected
    dialogs.answers.append(("ask_agent", (True, True)))
    assert "error" not in call(refused, "describe_project")
    assert link.access.always == ["Claude Code"]
    assert AgentAccess(settings).always == ["Claude Code"]  # kept
    asked = len(dialogs.asked)
    refused.close()
    wait_until(lambda: not link.connected)
    assert "error" not in call(agents(), "describe_project") and len(dialogs.asked) == asked


def wait_until(until, seconds=5.0):
    end = time.monotonic() + seconds
    while not until():
        assert time.monotonic() < end
        QApplication.processEvents()
        time.sleep(0.002)


def test_the_dialog_closes_and_says_no_and_the_window_stays_usable(window, link, agents,
                                                                  monkeypatch):
    link.access.ask = True
    monkeypatch.setattr(window.dialogs, "ask_agent",
                        lambda client, project: agentask.ask(window, client, project),
                        raising=False)
    seen = []

    def shown():
        return next((w for w in QApplication.topLevelWidgets()
                     if isinstance(w, agentask.AskDialog) and w.isVisible()), None)

    def answer(how):
        dialog = shown()
        if dialog is None:
            QTimer.singleShot(5, lambda: answer(how))
            return
        seen.append((dialog.isModal(), dialog.deny_button.isDefault()))
        how(dialog)

    for how in (lambda d: d.reject(), lambda d: d.deny_button.click()):
        QTimer.singleShot(5, lambda how=how: answer(how))
        assert call(agents(), "describe_project") == {"error": wire.DENIED}

    def allow_always(dialog):
        window.command_bar.tabs[1].click()  # the window answers meanwhile
        dialog.always_box.click()
        dialog.allow_button.click()

    QTimer.singleShot(5, lambda: answer(allow_always))
    assert "error" not in call(agents(), "describe_project")
    assert seen == [(False, True)] * 3
    assert link.access.always == ["Claude Code"] and window.command_bar.current() == 1


def test_a_client_that_hangs_up_while_asked_about_closes_the_dialog(window, link, agents,
                                                                  monkeypatch):
    link.access.ask = True
    monkeypatch.setattr(window.dialogs, "ask_agent",
                        lambda client, project: agentask.ask(window, client, project),
                        raising=False)
    socket = None

    from PySide6.QtNetwork import QLocalSocket

    socket = QLocalSocket()
    socket.connectToServer(link._server.fullServerName())  # a path in a private folder on Unix
    socket.write(wire.encode({"hello": {"client": "Claude Code"}}))

    def open_dialogs():
        return [w for w in QApplication.topLevelWidgets()
                if isinstance(w, agentask.AskDialog) and w.isVisible()]

    hung = []

    def hang_up():
        if open_dialogs():
            hung.append(True)
            socket.abort()
        else:
            QTimer.singleShot(5, hang_up)

    QTimer.singleShot(5, hang_up)
    wait_until(lambda: hung and not open_dialogs() and link._holder is None)
    assert not link.connected


def real_ask(window, monkeypatch):
    """Have the window ask with its own dialog, not the test's stand-in."""
    monkeypatch.setattr(window.dialogs, "ask_agent",
                        lambda client, project: agentask.ask(window, client, project),
                        raising=False)


def asks():
    return [w for w in QApplication.topLevelWidgets()
            if isinstance(w, agentask.AskDialog) and w.isVisible()]


def when_asked(action):
    """Do ``action(dialog)`` once the question is up, from the event loop: the window asks in
    a loop of its own, so nothing after a processEvents() runs until it is closed."""
    end = time.monotonic() + 5

    def check():
        if asks():
            action(asks()[0])
        elif time.monotonic() < end:
            QTimer.singleShot(5, check)

    QTimer.singleShot(5, check)


class TestAskedOverARunsProgressWindow:
    @pytest.fixture
    def runner(self):
        return ManualRunner()

    def test_the_question_outlives_the_progress_window(self, window, link, agents, runner,
                                                       monkeypatch):
        link.access.ask = True
        real_ask(window, monkeypatch)
        monkeypatch.setattr(agentlink, "ASK_SECONDS", 10)  # so that a failure can't hang
        window.run_analysis()
        window.jobs.show_progress()
        progress = QApplication.activeModalWidget()
        assert isinstance(progress, ProgressDialog)
        seen = []

        def end_the_run(dialog):
            seen.append((dialog.parent() is window, dialog.isModal()))
            finish(window, runner)  # the run ends, and its progress window is deleted
            QTimer.singleShot(50, lambda: answer(dialog))

        def answer(dialog):
            seen.append(asks() == [dialog] and not progress_shown())
            if asks():
                dialog.allow_button.click()

        def progress_shown():
            return any(isinstance(w, ProgressDialog) and w.isVisible()
                       for w in QApplication.topLevelWidgets())

        when_asked(end_the_run)
        try:
            result = Call(agents(), "describe_project").wait(15)
            assert seen == [(True, True), True]
            assert "error" not in result and link.connected
        finally:
            link.close()  # ends the call, if the question was lost


def test_a_handshake_that_fails_refuses_and_leaves_the_link_free(window, link, agents, dialogs,
                                                                 caplog):
    link.access.ask = True

    def broken(_client, _project):
        raise RuntimeError("broken")

    dialogs.answers.append(("ask_agent", broken))
    assert call(agents(), "describe_project") == {"error": agentlink.NOT_LET_IN}
    assert link._holder is None and not link.connected and "broken" in caplog.text
    dialogs.answers.append(("ask_agent", (True, False)))
    assert "error" not in call(agents(), "describe_project") and link.connected


def test_a_question_nobody_answers_closes_and_refuses(window, link, agents, monkeypatch):
    assert agentlink.ASK_SECONDS == 120
    link.access.ask = True
    real_ask(window, monkeypatch)
    monkeypatch.setattr(agentlink, "ASK_SECONDS", 0.2)
    agent = agents()
    assert Call(agent, "describe_project").wait(5) == {"error": wire.UNANSWERED}
    wait_until(lambda: not asks())
    assert link._holder is None and not link.connected
    monkeypatch.setattr(agentlink, "ASK_SECONDS", 120)
    when_asked(lambda dialog: dialog.allow_button.click())  # asked again
    assert "error" not in Call(agent, "describe_project").wait(5) and link.connected


def test_one_agent_at_a_time(window, link, agents):
    first, second = agents("Claude Code"), agents("Claude Desktop")
    assert "error" not in call(first, "describe_project")
    assert call(second, "describe_project") == {"error": wire.ANOTHER}
    assert link.client == "Claude Code" and "error" not in call(first, "describe_project")
    first.close()
    wait_until(lambda: not link.connected)
    assert "error" not in call(second, "describe_project") and link.client == "Claude Desktop"


@pytest.mark.parametrize("where", ["absolute", "relative"])
def test_an_unsaved_project_is_saved_and_exported(window, link, agents, tmp_path, monkeypatch,
                                                  where):
    documents = tmp_path / "documents"  # never the user's own
    documents.mkdir()

    class Paths:
        StandardLocation = agentlink.QStandardPaths.StandardLocation

        @staticmethod
        def writableLocation(_location):  # noqa: N802 (Qt's name)
            return str(documents)

    monkeypatch.setattr(agentlink, "QStandardPaths", Paths)
    assert window.session.path is None
    agent = agents()
    call(agent, "run_studies", {"studies": [window.current_study]})
    folder = tmp_path if where == "absolute" else documents
    given = (lambda name: str(tmp_path / name)) if where == "absolute" else (lambda name: name)
    exported = call(agent, "export_csv", {"path": given("results.csv")})
    assert exported.get("exported") == str(folder / "results.csv"), exported
    assert (folder / "results.csv").is_file()
    saved = call(agent, "save_project", {"path": given("frame.json")})
    assert saved == {"saved": str(folder / "frame.json")}
    assert (folder / "frame.json").is_file() and window.session.path == folder / "frame.json"


def test_a_change_shows_at_once_with_the_clients_label_and_undo_takes_it_back(window, link,
                                                                            agents):
    agent = agents()
    before = nodes(window)
    result = call(agent, *add_node())
    assert result["added"] == 1 and nodes(window) == before + 1
    assert window.browser_panel.counts()["Geometry"].endswith(f"{before + 1} nodes")
    assert window.undo_action.toolTip() == "Undo Claude Code: add a node (Ctrl+Z)"
    assert "Claude Code: add a node." in window.event_log.text()
    assert "Claude Code connected." in window.event_log.text()
    assert link.changes == 1 and window.agent_item.text() == "Claude Code connected"
    assert window.agent_menu.said == f"Connected at {link.since} · 1 change"
    window.undo()
    assert nodes(window) == before
    assert call(agent, "redo")["redone"] == "Claude Code: add a node"
    assert link.changes == 2 and "Claude Code: redid add a node." in window.event_log.text()


def test_an_import_through_the_link_is_one_undo_step_named_for_the_agent(window, link, agents,
                                                                         tmp_path):
    (tmp_path / "n.csv").write_text("Node,X\n7,4\n8,5\n", encoding="utf-8")
    agent = agents()
    before = nodes(window), window.session.undo_steps
    asked = {"path": str(tmp_path / "n.csv"), "parts": [{"table": "nodes"}]}
    token = call(agent, "import_tables", asked)["preview"]
    assert (nodes(window), window.session.undo_steps) == before
    result = call(agent, "import_tables", {**asked, "apply": True, "preview": token})
    assert result["applied"] and window.session.undo_steps == before[1] + 1
    assert window.session.undo_label == "Claude Code: import 2 nodes from n.csv"
    window.undo()
    assert nodes(window) == before[0]


def test_a_picture_comes_through_the_link_whole(window, link, agents, tmp_path):
    pytest.importorskip("PIL")
    write_photo(tmp_path / "p.png", (1200, 900), exif=False)
    result = call(agents(), "read_file", {"path": str(tmp_path / "p.png")})
    assert result["images"][0]["media_type"] == "image/png"


def test_nothing_of_a_calls_arguments_goes_to_the_app_log(window, link, agents, caplog):
    caplog.set_level("INFO", logger="flexus.agent")
    agent = agents()
    call(agent, "add_rows", {"table": "nodes", "rows": [{"x": 87654.25}]})
    call(agent, "no_such_tool_secret")
    assert "Claude Code: add_rows done" in caplog.text
    assert "87654" not in caplog.text and "secret" not in caplog.text


class TestWithAManualRunner:
    @pytest.fixture
    def runner(self):
        return ManualRunner()

    def test_edits_and_runs_wait_while_the_persons_analysis_runs(self, window, link, agents,
                                                                 runner):
        agent = agents()
        window.run_analysis()
        assert call(agent, *add_node()) == {"error": BUSY}
        assert call(agent, "run_studies") == {"error": BUSY}
        assert "error" not in call(agent, "describe_project")

    def test_a_run_goes_through_the_windows_queue(self, window, link, agents, runner):
        sid = window.current_study
        during = []

        def look_and_finish():
            during.append((window.jobs.running, window.studies.state_of(sid),
                           window.stop_action.isEnabled()))
            finish(window, runner)

        when(link, lambda: runner.jobs, look_and_finish)
        result = call(agents(), "run_studies", {"studies": [sid]})
        assert during == [(True, "running", True)]
        [study] = result["studies"]
        assert study["state"] == "Finished" and study["summary"]
        listed = window.studies.studies(window.session.project, window.session.study_results)
        assert listed[0].state == DONE
        assert window.session.results_of(sid) is not None
        assert "Claude Code: ran 1 study." in window.event_log.text()
        assert window.job_list.records[-1].state == "Finished"

    def test_a_call_that_arrives_during_a_run_is_answered_after_it(self, window, link, agents,
                                                                   runner):
        during = []

        def another_call():
            link._queue.append({"id": 99, "call": "describe_project", "arguments": {}})
            link._pump()  # as the next message's arrival would
            during.append(len(link._queue))
            finish(window, runner)

        when(link, lambda: runner.jobs, another_call)
        result = call(agents(), "run_studies", {"studies": [window.current_study]})
        assert result["studies"][0]["state"] == "Finished" and during == [1]
        wait_until(lambda: not link._queue)

    def test_the_link_and_another_caller_of_the_tools_take_turns(self, window, link, agents,
                                                                 runner):
        other = window.window_tools.caller("Claude", log_name="Assistant")
        before, got = nodes(window), []
        agent, during = agents(), []

        def another_call():
            other.submit(*add_node(), got.append)
            QApplication.processEvents()
            during.append((list(got), nodes(window)))
            finish(window, runner)

        when(link, lambda: runner.jobs, another_call)
        result = call(agent, "run_studies", {"studies": [window.current_study]})
        assert result["studies"][0]["state"] == "Finished"
        assert during == [([], before)]  # not while the link's call ran
        wait_until(lambda: got)
        assert nodes(window) == before + 1
        assert got[0].labels == ("Claude: add a node",) and got[0].after != got[0].before
        log = window.event_log.text()
        assert log.index("Claude Code: ran 1 study.") < log.index("Claude: add a node.")
        # And the other way about: the link's call waits for the other caller's run.
        waiting, ran = [], []

        def the_links():
            waiting.append(Call(agent, "describe_project"))
            wait_until(lambda: link._working)  # it has arrived, and waits
            during.append((waiting[0].result, list(ran)))
            finish(window, runner)

        jobs = len(runner.jobs)
        when(link, lambda: len(runner.jobs) > jobs, the_links)
        other.submit("run_studies", {"studies": [window.current_study]}, ran.append)
        wait_until(lambda: waiting and ran)
        assert "error" not in waiting[0].wait()
        assert during[-1] == (None, [])
        assert ran[0].result["studies"][0]["state"] == "Finished"

    def test_stop_ends_the_run_and_says_so(self, window, link, agents, runner):
        def stop():
            window.stop_analysis()
            runner.jobs[0][0].ended.append(JobEvent("cancelled"))
            window.jobs.poll()

        when(link, lambda: runner.jobs, stop)
        result = call(agents(), "run_studies", {"studies": "all"})
        states = [study["state"] for study in result["studies"]]
        assert states and set(states) == {"Not run"}
        assert window.studies.state_of(window.current_study) == NOT_RUN

    def test_the_members_are_checked_as_a_job_of_the_windows(self, window, link, agents,
                                                             runner):
        window.session.load(beam())
        during = []

        def look_and_finish():
            record = window.job_list.records[-1]
            during.append((window.jobs.running, record.name, record.state,
                           window.stop_action.isEnabled(),
                           window.properties_panel.edit.isEnabled()))
            finish(window, runner)

        when(link, lambda: runner.jobs, look_and_finish)
        agent = agents()
        result = call(agent, "check_members")
        assert during == [(True, "Member checks", "Running", True, False)]
        assert result["summary"][4] == "Member 1 passes."
        assert window.job_list.records[-1].state == "Finished"
        lines = window.event_log.text()
        found = [lines.index(line) for line in (
            "Started Member checks.", "Member checks finished in", "Member 1 passes.",
            "Claude Code: checked the members.")]
        assert found == sorted(found)
        # What there is needs no other job, and an analysis that runs doesn't hold it up.
        assert call(agent, "check_members") == result and len(runner.jobs) == 1
        window.run_analysis()
        assert "calculation" in call(agent, "check_members", {"member": 1})
        finish(window, runner)

    def test_member_checks_that_are_stopped_or_fail_say_so(self, window, link, agents, runner,
                                                           dialogs, caplog):
        window.session.load(beam())
        agent = agents()

        def stop():
            window.stop_analysis()
            assert window.job_list.records[-1].stopping
            runner.jobs[-1][0].ended.append(JobEvent("cancelled"))
            window.jobs.poll()

        def fail():
            runner.jobs[-1][0].ended.append(JobEvent("failed", error=RuntimeError("no luck"),
                                                     details="the lines of the traceback"))
            window.jobs.poll()

        for jobs, end, told, state in (
                (0, stop, windowtools.CHECKS_STOPPED, "Stopped"),
                (1, fail, "Something went wrong as the members were checked: no luck", "Failed")):
            when(link, lambda jobs=jobs: len(runner.jobs) > jobs, end)
            assert call(agent, "check_members") == {"error": told}
            assert window.job_list.records[-1].state == state
            assert checks.kept(window.session.project) is None
        assert "the lines of the traceback" in caplog.text
        assert "RuntimeError: no luck" in window.event_log.text()
        assert not any(asked[0] == "error" for asked in dialogs.asked)

    def test_member_checks_of_a_project_that_changed_are_dropped(self, window, link, agents,
                                                                 runner):
        window.session.load(beam())

        def change_and_finish():
            window.session.edit("Add a node", lambda project: project.add_node(9, (0, 0, 5)))
            finish(window, runner)

        when(link, lambda: runner.jobs, change_and_finish)
        assert call(agents(), "check_members") == {"error": windowtools.CHECKS_STALE}
        assert checks.kept(window.session.project) is None
        assert "so they were dropped" in window.event_log.text()

    def test_member_checks_that_cannot_be_start_no_job(self, window, link, agents, runner,
                                                       monkeypatch, dialogs):
        project = beam()
        project.set_design(Design())
        window.session.load(project)
        agent = agents()
        assert call(agent, "check_members")["error"].startswith("Choose a design code first")
        monkeypatch.setattr(window, "_commit_field", lambda: False)
        assert call(agent, "check_members") == {"error": windowtools.TYPING}
        assert not runner.jobs and not window.job_list.records
        assert not any(asked[0] == "error" for asked in dialogs.asked)

    def test_disconnect_ends_the_wait_and_leaves_the_run(self, window, link, agents, runner):
        when(link, lambda: runner.jobs, link.disconnect)
        running = call(agents(), "run_studies", {"studies": [window.current_study]})
        assert running == {"error": wire.DISCONNECTED}
        assert window.jobs.running and not link.connected
        finish(window, runner)
        assert window.session.results_of(window.current_study) is not None


def when(link, condition, action):
    """Do ``action()`` once ``condition()`` holds, from the event loop, as a run the agent
    asked for waits in one of its own. If it never does, the agent is let go, so that no test
    waits for ever."""
    end = time.monotonic() + 10

    def check():
        if condition():
            action()
        elif time.monotonic() > end:
            link.disconnect()
        else:
            QTimer.singleShot(2, check)

    QTimer.singleShot(0, check)


def finish(window, runner):
    """End the job the window waits on, done, with what it was given to solve."""
    handle, fn, args = runner.jobs[-1]
    handle.ended.append(JobEvent("done", result=fn(*args)))
    window.jobs.poll()


def test_a_message_with_no_number_for_an_id_is_refused(window, link, qtbot):
    """Its id isn't echoed: one as long as a message may be would make the reply too long."""
    from PySide6.QtNetwork import QLocalSocket

    socket = QLocalSocket()
    socket.connectToServer(link._server.fullServerName())  # a path in a private folder on Unix
    data = b""

    def heard():
        nonlocal data
        data += bytes(socket.readAll().data())
        return b"\n" in data

    def reply():
        nonlocal data
        wait_until(heard, 20)
        line, _, data = data.partition(b"\n")
        return wire.decode(line)

    before = nodes(window)
    with qtbot.capture_exceptions() as caught:
        socket.write(wire.encode({"hello": {"client": "Claude Code"}}))
        assert reply()["ok"]
        for bad in ("x" * (wire.MAX_MESSAGE - 100), "7", True, None, 1.5):
            socket.write(wire.encode({"id": bad, "call": add_node()[0],
                                      "arguments": add_node()[1]}))
            answer = reply()
            assert answer["id"] is None and "id" in answer["result"]["error"]
    socket.abort()
    assert caught == [] and nodes(window) == before


def test_the_members_are_checked_from_a_copy(window, link, agents):
    """The runner copies the project, and what comes back, as a thread's does: the numbers of a
    member can still be told, of the project that is open."""
    window.session.load(beam())
    agent = agents()
    lines = call(agent, "check_members", {"member": 1})["calculation"]
    assert lines[0] == "Member 1: Size, Steel, class 1." and lines[-1].startswith("Utilisation")
    assert checks.kept(window.session.project).ids == [1]
    assert "failed" not in window.event_log.text()


def test_a_refused_run_is_told_to_the_agent_with_no_box(window, link, agents, dialogs):
    window.session.load(templates.blank())
    result = call(agents(), "run_studies", {"studies": "all"})
    assert result["studies"][0]["state"] == "Didn't run" and result["studies"][0]["note"]
    assert not any(asked[0] == "error" for asked in dialogs.asked)


def test_disconnect_from_the_menu(window, link, agents):
    agent = agents()
    call(agent, "describe_project")
    assert window.agent_item.isVisible()
    window.agent_item.clicked.emit()
    assert window.agent_menu.isVisible() and window.agent_item.active
    window.agent_menu._pick(0)
    assert not link.connected and not window.agent_item.isVisible()
    assert not window.agent_item.active
    assert "Claude Code disconnected." in window.event_log.text()
    assert call(agent, *add_node()) == {"error": wire.DISCONNECTED}
    assert "error" not in call(agent, "describe_project") and link.connected  # asks anew


def test_the_menus_settings_row_opens_settings_at_ai_agents(window, link, agents, dialogs):
    call(agents(), "describe_project")
    dialogs.answers.append(("settings", False))
    window.agent_menu._pick(1)
    assert dialogs.sections == ["AI agents"]


def test_closing_the_window_lets_the_agent_go(window, link, agents, dialogs):
    agent = agents()
    call(agent, "describe_project")
    window.close()
    assert call(agent, "describe_project") == {"error": wire.DISCONNECTED}
    assert call(agent, "describe_project") == {"error": wire.NOT_OPEN}


def settings_dialog(window, qtbot):
    window.agent_link.access.begin()
    dialog = SettingsDialog(window.appearance, window, None, "AI agents", window.agent_link)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def test_the_settings_page_keeps_with_ok_and_puts_back_with_cancel(window, settings, qtbot):
    access = window.agent_link.access
    dialog = settings_dialog(window, qtbot)
    page = dialog.page
    assert not page.enable.isChecked() and page.ask.isChecked() and not page.ask.isEnabled()
    assert not page.disconnect.isVisible()
    page.enable.click()
    assert page.ask.isEnabled()
    page.ask.click()
    dialog.reject()
    assert (access.enabled, access.ask) == (False, True)
    dialog = settings_dialog(window, qtbot)
    dialog.page.enable.click()
    dialog.page.ask.click()
    dialog.accept()
    assert (access.enabled, access.ask) == (True, False)
    kept = AgentAccess(settings)
    assert (kept.enabled, kept.ask) == (True, False)
    access.allow_always("Claude Code")
    dialog = settings_dialog(window, qtbot)
    dialog.reset_button.click()
    assert not dialog.page.enable.isChecked()
    dialog.accept()
    kept = AgentAccess(settings)
    assert (kept.enabled, kept.ask, kept.always) == (False, True, [])
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_the_page_shows_the_agent_and_disconnects_and_turning_it_off_does(window, link,
                                                                         agents, qtbot):
    agent = agents()
    call(agent, *add_node())
    dialog = settings_dialog(window, qtbot)
    assert dialog.page.disconnect.isVisible()
    assert "Claude Code, since" in dialog.page.accessibleDescription()
    assert "1 change" in dialog.page.accessibleDescription()
    dialog.page.disconnect.click()
    assert not link.connected and not dialog.page.disconnect.isVisible()
    assert agents_page.NONE in dialog.page.accessibleDescription()
    dialog.reject()
    call(agent, "describe_project")  # told it was disconnected
    assert "error" not in call(agent, "describe_project")
    dialog = settings_dialog(window, qtbot)
    dialog.page.enable.click()
    assert link.connected  # not before OK
    dialog.accept()
    assert not link.connected
    assert call(agent, "describe_project") == {"error": wire.DISCONNECTED}
    assert call(agent, "describe_project") == {"error": wire.OFF}


def test_the_guide_link_opens_the_setup(window, qtbot, monkeypatch):
    opened = []
    monkeypatch.setattr(agents_page, "open_url", opened.append)
    dialog = settings_dialog(window, qtbot)
    dialog.page.link.click()
    assert opened == ["https://github.com/Rflorey/flexus/blob/main/docs/agent-mcp.md"]
    dialog.reject()


@pytest.mark.anyio
async def test_the_mcp_server_in_window_mode_changes_the_window(window, link):
    pytest.importorskip("mcp")
    import anyio
    from mcp import Client
    from mcp.types import Implementation

    from flexus.app.session import ProjectSession
    from flexus.mcp.server import WINDOW_INSTRUCTIONS, build_server

    agent = WindowLink()
    listing = Toolbox(ProjectSession(templates.blank()))

    def named(raw):
        agent.client = wire.client_name(raw)

    server = build_server(listing, agent.call, on_client=named,
                          instructions=WINDOW_INSTRUCTIONS)
    before = nodes(window)
    got = []

    async def pump(done):
        while not done.is_set():
            QApplication.processEvents()
            await anyio.sleep(0.002)

    info = Implementation(name="claude-ai", version="1")
    async with anyio.create_task_group() as group:
        done = anyio.Event()
        group.start_soon(pump, done)
        async with Client(server, client_info=info, raise_exceptions=True) as client:
            assert client.instructions == WINDOW_INSTRUCTIONS
            got.append(await client.call_tool(*add_node()))
        done.set()
    agent.close()
    assert not got[0].is_error and nodes(window) == before + 1
    assert window.undo_action.toolTip().startswith("Undo Claude Desktop: add a node")
