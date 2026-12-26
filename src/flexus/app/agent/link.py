"""What ``flexus mcp --window`` and the Flexus window say to each other, over a pipe (on
Windows) or a Unix socket that only this user may open. Both sides use this; it imports no Qt.

Each message is one line of JSON, UTF-8, at most MAX_MESSAGE bytes:

- client: {"hello": {"client": name, "flexus": version}}
- window: {"ok": true, "project": title}, or {"refused": sentence}
- client: {"id": n, "call": tool, "arguments": {...}}
- window: {"id": n, "result": what Toolbox.call returned}
- window, as it lets the agent go: {"bye": sentence}

The sentences are ones a language model can read.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys

__all__ = ["ANOTHER", "DENIED", "DISCONNECTED", "MAX_MESSAGE", "NOT_OPEN", "OFF",
           "ProtocolError", "client_name", "client_path", "decode", "encode", "pipe_name",
           "serving_name"]

#: The most bytes a message may take, its line's end too.
MAX_MESSAGE = 4_000_000

NOT_OPEN = ("Flexus isn't open. Open Flexus, turn on Settings ▸ AI agents, and try again.")
OFF = ("Flexus doesn't let agents work on its project. Turn on Settings ▸ AI agents ▸ Let "
       "agents work on the open project.")
DENIED = "The user didn't allow it."
ANOTHER = "Another agent is connected to Flexus, which works with one at a time."
DISCONNECTED = ("Flexus disconnected this agent: the user chose Disconnect, turned the setting "
                "off or closed Flexus. Call again only if the user wants you to reconnect.")

#: The names of the clients whose own name for themselves isn't what people call them.
_CLIENTS = {"claude-ai": "Claude Desktop", "claude-code": "Claude Code"}


class ProtocolError(ValueError):
    """A message that isn't one: too long, or not a JSON object in UTF-8."""


def encode(message):
    """``message``, a dict, as its line of bytes. Half of a surrogate pair, which a project
    file can hold, becomes "?"."""
    line = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
    data = line.encode("utf-8", "replace") + b"\n"
    if len(data) > MAX_MESSAGE:
        raise ProtocolError("The message is too long to send.")
    return data


def decode(line):
    """The message, a dict, of ``line``, bytes."""
    if len(line) > MAX_MESSAGE:
        raise ProtocolError("The message is too long.")
    try:
        message = json.loads(line.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ProtocolError("The message isn't a line of JSON in UTF-8.") from None
    if not isinstance(message, dict):
        raise ProtocolError("The message isn't a JSON object.")
    return message


def client_name(raw):
    """What to call the client that names itself ``raw``: at most 40 characters on one line,
    or "An agent" if it gives no name."""
    if not isinstance(raw, str):
        return "An agent"
    name = " ".join("".join(c if c.isprintable() else " " for c in raw).split())
    return _CLIENTS.get(name, name)[:40].rstrip() or "An agent"


def _login():
    """The user's login name, as the system has it, not as the environment says it."""
    if sys.platform == "win32":
        import ctypes

        size = ctypes.c_ulong(257)
        buffer = ctypes.create_unicode_buffer(size.value)
        if ctypes.windll.advapi32.GetUserNameW(buffer, ctypes.byref(size)):
            return buffer.value
        return ""
    import pwd

    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return str(os.getuid())


def pipe_name():
    """The name of this user's pipe: a hash of the login name, so it holds no personal
    detail."""
    digest = hashlib.sha256(_login().encode("utf-8", "replace")).hexdigest()
    return "flexus-agent-" + digest[:16]


def serving_name():
    """The name the window serves and the client looks for: pipe_name(), unless the
    FLEXUS_AGENT_PIPE environment variable gives another, as the tests do."""
    return os.environ.get("FLEXUS_AGENT_PIPE") or pipe_name()


def client_path(name):
    """What a client without Qt opens to reach the QLocalServer listening on ``name``: on
    Windows the named pipe; elsewhere the socket, which Qt puts in the temporary folder
    (QDir::tempPath)."""
    if sys.platform == "win32":
        return "\\\\.\\pipe\\" + name
    folder = os.environ.get("TMPDIR")
    if not folder and sys.platform == "darwin":
        folder = os.confstr("CS_DARWIN_USER_TEMP_DIR")
    return os.path.join(folder or "/tmp", name)
