"""The link to the Flexus window (flexus.app.agent.link) and its client end
(flexus.mcp.window), against a fake window in a thread. No Qt."""

import json
import os
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

from flexus.app.agent import link
from flexus.mcp import window as window_module
from flexus.mcp.window import WindowLink

SRC = Path(__file__).resolve().parents[1] / "src"

# ---- the protocol ------------------------------------------------------------------------------


def test_a_message_goes_round_as_a_line():
    message = {"id": 1, "call": "describe_project", "arguments": {"a": "é ▸ \n two"}}
    line = link.encode(message)
    assert line.endswith(b"\n") and line.count(b"\n") == 1
    assert link.decode(line) == message == link.decode(line[:-1])
    assert link.decode(link.encode({"a": "\ud800"})) == {"a": "?"}  # half a surrogate pair


@pytest.mark.parametrize("line", [b"", b"{", b"[1]", b'"text"', b"\xff{}", b"[" * 100_000],
                         ids=["empty", "cut", "list", "string", "not-utf8", "deep"])
def test_a_malformed_line_is_refused(line):
    with pytest.raises(link.ProtocolError):
        link.decode(line)


def test_messages_are_capped(monkeypatch):
    monkeypatch.setattr(link, "MAX_MESSAGE", 100)
    with pytest.raises(link.ProtocolError):
        link.encode({"a": "x" * 100})
    with pytest.raises(link.ProtocolError):
        link.decode(json.dumps({"a": "x" * 100}).encode())


def test_the_pipes_name_is_a_random_token_kept_in_the_users_own_folder(tmp_path, monkeypatch):
    """Both ends read the name from a file in this user's own folder, the first to look
    writing it: another user can't read it, so can't work the name out and take it first."""
    monkeypatch.setenv("FLEXUS_STATE_DIR", str(tmp_path / "state"))
    name = link.pipe_name()
    served = name if sys.platform == "win32" else link.SOCKET_NAME
    token = name.removeprefix("flexus-agent-")
    assert len(token) == 32 and int(token, 16) >= 0
    assert (tmp_path / "state" / link.TOKEN_FILE).read_text(encoding="ascii") == token
    assert link.pipe_name() == name  # the same for the window and the client
    assert link.pipe_name(tmp_path / "another") != name  # random, not worked out
    monkeypatch.setenv("FLEXUS_AGENT_PIPE", "another")
    assert link.serving_name() == "another"
    monkeypatch.delenv("FLEXUS_AGENT_PIPE")
    assert link.serving_name() == served


@pytest.mark.skipif(sys.platform == "win32", reason="Unix sockets")
def test_the_socket_is_in_the_users_own_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("FLEXUS_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("FLEXUS_AGENT_PIPE", raising=False)
    assert link.client_path(link.serving_name()) == str(tmp_path / "state" / "agent.sock")


def test_a_damaged_token_is_written_again(tmp_path):
    (tmp_path / link.TOKEN_FILE).write_text("not a token", encoding="ascii")
    name = link.pipe_name(tmp_path)
    assert name == link.pipe_name(tmp_path) and len(name.removeprefix("flexus-agent-")) == 32


def test_the_users_own_folder(monkeypatch, tmp_path):
    monkeypatch.delenv("FLEXUS_STATE_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    want = (tmp_path / "local" / "Flexus" if sys.platform == "win32"
            else tmp_path / "state" / "flexus")
    assert link.private_dir() == want


@pytest.mark.parametrize("raw, called", [
    ("claude-ai", "Claude Desktop"), ("claude-code", "Claude Code"), ("Zed", "Zed"),
    (None, "An agent"), ("  ", "An agent"), ("a\nb\x00c", "a b c"), ("x" * 90, "x" * 40),
])
def test_what_a_client_is_called(raw, called):
    assert link.client_name(raw) == called


# ---- the client against a fake window ----------------------------------------------------------

#: A greeting or an answer that never comes.
SILENT = object()


class Window:
    """A fake Flexus window: a server in a thread, on a named pipe on Windows and a Unix
    socket elsewhere. For each connection it answers the hello with ``greet``, then each call
    with what ``answer(message)`` gives: a message, or None to hang up."""

    def __init__(self, path, greet=None, answer=None):
        self.path = path
        self.greet = {"ok": True, "project": "P"} if greet is None else greet
        self.answer = answer or (lambda m: {"id": m["id"], "result": {"did": m["call"]}})
        self.heard = []
        self._ready = threading.Event()
        self._stop = False
        self.thread = threading.Thread(target=self._pipe if sys.platform == "win32"
                                       else self._unix, daemon=True)
        self.thread.start()
        assert self._ready.wait(5)

    def serve(self, read, write):
        buffer = b""
        while True:
            while b"\n" not in buffer:
                more = read()
                if not more:
                    return
                buffer += more
            line, _, buffer = buffer.partition(b"\n")
            message = link.decode(line)
            self.heard.append(message)
            reply = self.greet if "hello" in message else self.answer(message)
            if reply is None:
                return
            if callable(reply):
                reply = reply()  # an answer that takes its time
            if reply is SILENT:
                continue  # until the client goes
            write(link.encode(reply))
            if "refused" in reply or "bye" in reply:
                return

    def _unix(self):
        server = socket.socket(socket.AF_UNIX)
        server.bind(self.path)
        server.listen()
        self._ready.set()
        while not self._stop:
            connection, _ = server.accept()
            with connection:
                if not self._stop:
                    self.serve(lambda c=connection: c.recv(65536), connection.sendall)
        server.close()
        os.unlink(self.path)

    def _pipe(self):
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateNamedPipeW.restype = wintypes.HANDLE
        kernel.CreateNamedPipeW.argtypes = [wintypes.LPCWSTR] + [wintypes.DWORD] * 6 + [
            ctypes.c_void_p]
        for name in ("ConnectNamedPipe", "DisconnectNamedPipe", "CloseHandle",
                     "FlushFileBuffers", "ReadFile", "WriteFile"):
            getattr(kernel, name).argtypes = None
        def instance():
            return wintypes.HANDLE(kernel.CreateNamedPipeW(
                self.path, 3, 0, 255, 65536, 65536, 0, None))  # duplex, byte mode

        # As a real server does, the next instance waits before the last one ends, so a
        # client that connects again at once finds the pipe there.
        handle = instance()
        self._ready.set()
        while not self._stop:
            kernel.ConnectNamedPipe(handle, None)
            following = instance()

            def read(handle=handle):
                buffer = ctypes.create_string_buffer(65536)
                got = wintypes.DWORD()
                if not kernel.ReadFile(handle, buffer, 65536, ctypes.byref(got), None):
                    return b""
                return buffer.raw[:got.value]

            def write(data, handle=handle):
                put = wintypes.DWORD()
                kernel.WriteFile(handle, data, len(data), ctypes.byref(put), None)

            if not self._stop:
                self.serve(read, write)
                kernel.FlushFileBuffers(handle)
            kernel.DisconnectNamedPipe(handle)
            kernel.CloseHandle(handle)
            handle = following
        kernel.CloseHandle(handle)

    def close(self):
        self._stop = True
        client = WindowLink(self.path)
        client.call("stop")  # wakes its wait for a connection
        client.close()
        self.thread.join(5)


@pytest.fixture
def path(tmp_path_factory):
    name = f"flexus-test-{uuid.uuid4().hex[:16]}"
    if sys.platform == "win32":
        return link.client_path(name)
    import tempfile

    return os.path.join(tempfile.gettempdir(), name)  # short enough for a socket's path


@pytest.fixture
def serve(path):
    made = []

    def make(**kwargs):
        made.append(Window(path, **kwargs))
        return made[-1]

    yield make
    for window in made:
        window.close()


def test_without_a_window_every_call_says_flexus_is_not_open(path):
    agent = WindowLink(path)
    assert agent.call("describe_project") == {"error": link.NOT_OPEN}
    assert agent.call("describe_project") == {"error": link.NOT_OPEN}


def test_it_connects_at_the_first_call_with_the_clients_name(path, serve):
    window = serve()
    agent = WindowLink(path, "Claude Code")
    assert window.heard == []
    assert agent.call("describe_project") == {"did": "describe_project"}
    assert agent.call("list_rows", {"table": "nodes"}) == {"did": "list_rows"}
    agent.close()
    hello, first, second = window.heard[:3]
    assert hello["hello"]["client"] == "Claude Code" and hello["hello"]["flexus"]
    assert (first["id"], first["arguments"]) == (1, {})
    assert (second["id"], second["arguments"]) == (2, {"table": "nodes"})


def test_a_refusal_is_returned_and_the_next_call_asks_again(path, serve):
    window = serve(greet={"refused": link.DENIED})
    agent = WindowLink(path)
    assert agent.call("describe_project") == {"error": link.DENIED}
    window.greet = {"ok": True, "project": "P"}
    assert agent.call("describe_project") == {"did": "describe_project"}
    agent.close()


@pytest.mark.parametrize("answer, said", [
    (lambda m: None, link.DISCONNECTED),  # it hangs up
    (lambda m: {"bye": "Goodbye."}, "Goodbye."),
])
def test_once_let_go_it_says_so_and_then_connects_again(path, serve, answer, said):
    window = serve()
    agent = WindowLink(path)
    agent.call("describe_project")
    good = window.answer
    window.answer = answer
    assert agent.call("describe_project") == {"error": said}
    window.answer = good
    assert agent.call("describe_project") == {"did": "describe_project"}
    agent.close()
    assert sum("hello" in message for message in window.heard) == 2


def test_an_answer_that_is_no_result_and_a_call_too_long_are_errors(path, serve, monkeypatch):
    window = serve(answer=lambda m: {"id": 0, "result": {}})
    agent = WindowLink(path)
    assert "something else" in agent.call("describe_project")["error"]
    window.answer = lambda m: {"id": m["id"], "result": {}}
    agent.call("describe_project")
    monkeypatch.setattr(link, "MAX_MESSAGE", 200)
    assert "too long" in agent.call("add_rows", {"rows": "x" * 300})["error"]
    agent.close()


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows' named pipes")


def another_user(monkeypatch):
    monkeypatch.setattr(window_module, "_equal_sids", lambda advapi, first, second: False)


def no_server_pid(monkeypatch):
    def fail(kernel, pipe):
        raise OSError("no")

    monkeypatch.setattr(window_module, "_server_pid", fail)


def no_such_process(monkeypatch):  # OpenProcess itself fails
    monkeypatch.setattr(window_module, "_server_pid", lambda kernel, pipe: 0)


@windows_only
@pytest.mark.parametrize("broken", [another_user, no_server_pid, no_such_process])
def test_a_pipe_not_known_to_be_this_users_is_sent_nothing(path, serve, monkeypatch, broken):
    window = serve()
    agent = WindowLink(path)
    with monkeypatch.context() as patched:
        broken(patched)
        assert agent.call("describe_project") == {"error": link.OTHER_USER}
    assert window.heard == []  # not even the hello
    assert agent.call("describe_project") == {"did": "describe_project"}  # this user's
    agent.close()


def test_closing_ends_a_call_that_waits(path, serve):
    answer = threading.Event()

    def late():
        answer.wait(30)
        return {"ok": True, "project": "P"}

    window = serve(greet=late)
    agent = WindowLink(path)
    got = []
    thread = threading.Thread(target=lambda: got.append(agent.call("describe_project")),
                              daemon=True)
    thread.start()
    wait_for(lambda: window.heard)
    agent.close()
    thread.join(5)
    assert not thread.is_alive() and got == [{"error": link.DISCONNECTED}]
    assert agent.call("describe_project") == {"error": link.DISCONNECTED}
    answer.set()  # once answered, the pipe is let go of


def wait_for(until, seconds=20.0):
    end = time.monotonic() + seconds
    while not until():
        assert time.monotonic() < end
        time.sleep(0.005)


def test_the_command_exits_while_the_window_has_not_answered(path, serve):
    """A call waits for the window, as while it asks about the agent: the client closing
    standard input must still end the server."""
    pytest.importorskip("mcp")
    window = serve(greet=SILENT)
    name = path.rsplit("\\", 1)[-1] if sys.platform == "win32" else path
    env = {**os.environ, "PYTHONPATH": str(SRC), "PYTHONDONTWRITEBYTECODE": "1",
           "FLEXUS_AGENT_PIPE": name}
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                    "clientInfo": {"name": "test", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "describe_project", "arguments": {}}},
    ]
    server = subprocess.Popen([sys.executable, "-m", "flexus", "mcp", "--window"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=env, encoding="utf-8")
    try:
        server.stdin.write("".join(json.dumps(message) + "\n" for message in messages))
        server.stdin.flush()
        wait_for(lambda: window.heard)  # the call waits for the window's greeting
        _out, log = server.communicate(timeout=10)  # closes standard input
    finally:
        if server.poll() is None:
            server.kill()
            server.communicate()
    assert server.returncode == 0, log
    assert "Traceback" not in log and "Fatal" not in log, log


def test_the_window_mode_of_the_command_takes_no_file(capsys):
    from flexus import cli

    served = []
    load = lambda: lambda box, **how: served.append(how)  # noqa: E731
    assert cli.main(["mcp", "--window"], mcp=load) == 0 and served == [{"window": True}]
    for argv in (["mcp", "--window", "p.json"], ["mcp", "--window", "--workdir", "."]):
        assert cli.main(argv, mcp=load) == 2
        assert "--window" in capsys.readouterr().err
