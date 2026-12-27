"""The client's end of the link to the Flexus window (flexus.app.agent.link): what
``flexus mcp --window`` calls the tools through. It imports no Qt.

It connects at the first call, so that the window asks about the agent only once it wants
something, and again at the next call after the window has let it go.
"""

from __future__ import annotations

import ctypes
import socket
import sys
import threading
import time

from .. import __version__
from ..app.agent import link

if sys.platform == "win32":
    import msvcrt
    from ctypes import wintypes

__all__ = ["WindowLink"]

#: How long to try again while the window's pipe is busy taking another connection, in s.
_BUSY_FOR = 2.0


class _OtherUser(Exception):
    """The pipe's server isn't known to run as this user."""


def _windows():
    """kernel32 and advapi32, with the signatures of what is used of them."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    handle, dword, out = wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)
    for dll, name, result, arguments in (
            (kernel, "GetNamedPipeServerProcessId", wintypes.BOOL, [handle, out]),
            (kernel, "OpenProcess", handle, [dword, wintypes.BOOL, dword]),
            (kernel, "GetCurrentProcess", handle, []),
            (kernel, "CloseHandle", wintypes.BOOL, [handle]),
            (advapi, "OpenProcessToken", wintypes.BOOL,
             [handle, dword, ctypes.POINTER(handle)]),
            (advapi, "GetTokenInformation", wintypes.BOOL,
             [handle, ctypes.c_int, ctypes.c_void_p, dword, out]),
            (advapi, "EqualSid", wintypes.BOOL, [ctypes.c_void_p, ctypes.c_void_p])):
        function = getattr(dll, name)
        function.restype, function.argtypes = result, arguments
    return kernel, advapi


def _check(done):
    if not done:
        raise ctypes.WinError(ctypes.get_last_error())


def _server_pid(kernel, pipe):
    """The process serving the other end of the pipe's handle ``pipe``."""
    pid = wintypes.DWORD()
    _check(kernel.GetNamedPipeServerProcessId(pipe, ctypes.byref(pid)))
    return pid.value


def _user_of(kernel, advapi, process):
    """The TOKEN_USER of the process handle ``process``, as the buffer that holds it: it
    starts with the pointer to the user's SID, which points into the buffer."""
    token = wintypes.HANDLE()
    _check(advapi.OpenProcessToken(process, 0x0008, ctypes.byref(token)))  # TOKEN_QUERY
    try:
        size = wintypes.DWORD()
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser
        _check(size.value)
        user = ctypes.create_string_buffer(size.value)
        _check(advapi.GetTokenInformation(token, 1, user, size, ctypes.byref(size)))
        return user
    finally:
        kernel.CloseHandle(token)


def _equal_sids(advapi, first, second):
    """Whether two TOKEN_USER buffers name the same user."""
    return bool(advapi.EqualSid(ctypes.c_void_p.from_buffer(first),
                                ctypes.c_void_p.from_buffer(second)))


def _served_by_this_user(file):
    """Whether the process serving the pipe open as ``file`` runs as this user. Raises
    OSError if Windows won't say."""
    kernel, advapi = _windows()
    pid = _server_pid(kernel, msvcrt.get_osfhandle(file.fileno()))
    server = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    _check(server)
    try:
        theirs = _user_of(kernel, advapi, server)
    finally:
        kernel.CloseHandle(server)
    # GetCurrentProcess's handle stands for this process, and isn't closed.
    return _equal_sids(advapi, theirs, _user_of(kernel, advapi, kernel.GetCurrentProcess()))


class _Pipe:
    """A Windows named pipe, opened as a file, whose server must run as this user: another
    user's program could take the pipe's name, and be sent the agent's calls."""

    def __init__(self, path):
        deadline = time.monotonic() + _BUSY_FOR
        while True:
            try:
                self._file = open(path, "r+b", buffering=0)  # noqa: SIM115 (kept open)
                break
            except FileNotFoundError:
                raise
            except OSError:  # every instance busy for the moment
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.05)
        ours = False
        try:
            ours = _served_by_this_user(self._file)
        except Exception as exc:  # whatever it is, nothing may be sent
            raise _OtherUser from exc
        finally:
            if not ours:
                self._file.close()
        if not ours:
            raise _OtherUser

    def write(self, data):
        view = memoryview(data)
        while view:
            view = view[self._file.write(view):]

    def read(self):
        return self._file.read(65536)

    def close(self):
        self._file.close()


class _Socket:
    """A Unix socket, in a folder that only this user can look into (link.private_dir)."""

    def __init__(self, path):
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self._socket.connect(path)
        except OSError:
            self._socket.close()
            raise

    def write(self, data):
        self._socket.sendall(data)

    def read(self):
        return self._socket.recv(65536)

    def close(self):
        self._socket.close()


class WindowLink:
    """``call(name, arguments)`` as a Toolbox's, answered by the Flexus window that serves
    ``path`` (this user's by default). ``client`` is what the window is told the agent is
    called.

    A call waits as long as the window takes, as while it asks about the agent, so the pipe
    is written and read in a daemon thread, which doesn't keep the process from ending, and
    close() ends the call's wait at once."""

    def __init__(self, path=None, client="An agent"):
        self.path = path  # this user's pipe, found as it first connects
        self.client = client
        self._stream = None
        self._buffer = b""
        self._id = 0
        self._lock = threading.Lock()  # one call at a time
        self._state = threading.Lock()  # guards _closed and _waiting
        self._closed = False
        self._waiting = None  # the event that the call under way waits for

    def call(self, name, arguments=None):
        with self._lock:
            answered, outcome = threading.Event(), []
            with self._state:
                if self._closed:
                    return {"error": link.DISCONNECTED}
                self._waiting = answered
            threading.Thread(target=self._work, args=(name, arguments, answered, outcome),
                             name="flexus-window-link", daemon=True).start()
            answered.wait()
            if not outcome:  # close() ended the wait
                return {"error": link.DISCONNECTED}
            result, error = outcome[0]
            if error is not None:
                raise error
            return result

    def close(self):
        """Disconnect for good: a call waiting returns at once that it was disconnected, as
        do later ones."""
        with self._state:
            self._closed = True
            if self._waiting is None:
                self._drop()
            else:  # its thread has the stream, and drops it once the window answers
                self._waiting.set()

    def _work(self, name, arguments, answered, outcome):
        try:
            outcome.append((self._call(name, arguments), None))
        except BaseException as exc:  # for the caller's thread to raise
            outcome.append((None, exc))
        finally:
            with self._state:
                self._waiting = None
                if self._closed:
                    self._drop()
            answered.set()

    def _call(self, name, arguments):
        if self._stream is None:
            refused = self._connect()
            if refused:
                return {"error": refused}
        self._id += 1
        try:
            request = link.encode({"id": self._id, "call": name,
                                   "arguments": {} if arguments is None else arguments})
        except link.ProtocolError as exc:
            return {"error": str(exc)}
        reply = self._exchange(request)
        if reply is None or "bye" in reply:
            self._drop()
            return {"error": str((reply or {}).get("bye") or link.DISCONNECTED)}
        result = reply.get("result")
        if reply.get("id") != self._id or not isinstance(result, dict):
            self._drop()
            return {"error": "Flexus answered with something else than a result."}
        return result

    def _connect(self):
        """Connect and say hello. Returns "" once the window has let the agent in, else why
        it didn't."""
        try:
            if self.path is None:
                self.path = link.client_path(link.serving_name())
            self._stream = (_Pipe if sys.platform == "win32" else _Socket)(self.path)
        except _OtherUser:
            return link.OTHER_USER
        except OSError:
            return link.NOT_OPEN
        reply = self._exchange(link.encode({"hello": {"client": self.client,
                                                      "flexus": __version__}}))
        if reply is not None and reply.get("ok") is True:
            return ""
        self._drop()
        if reply is None:
            return link.DISCONNECTED
        return str(reply.get("refused") or reply.get("bye") or link.DISCONNECTED)

    def _exchange(self, data):
        """Send ``data``, and return the window's next message, or None if it has gone."""
        try:
            self._stream.write(data)
        except OSError:
            pass  # it may have said why before it went: read that
        try:
            while b"\n" not in self._buffer:
                if len(self._buffer) > link.MAX_MESSAGE:
                    return None
                more = self._stream.read()
                if not more:
                    return None
                self._buffer += more
            line, _, self._buffer = self._buffer.partition(b"\n")
            return link.decode(line)
        except (OSError, link.ProtocolError):
            return None

    def _drop(self):
        if self._stream is not None:
            try:
                self._stream.close()
            except OSError:
                pass
            self._stream = None
        self._buffer = b""
