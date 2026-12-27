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

import json
import os
import secrets
import sys
import time
from pathlib import Path

__all__ = ["ANOTHER", "DENIED", "DISCONNECTED", "MAX_MESSAGE", "NOT_OPEN", "OFF",
           "OTHER_USER", "ProtocolError", "SOCKET_PATH_LIMIT", "UNANSWERED", "client_name", "client_path",
           "decode", "encode", "pipe_name", "private_dir", "serving_name"]

#: The most bytes a message may take, its line's end too.
MAX_MESSAGE = 4_000_000

NOT_OPEN = ("Flexus isn't open. Open Flexus, turn on Settings ▸ AI agents, and try again.")
OFF = ("Flexus doesn't let agents work on its project. Turn on Settings ▸ AI agents ▸ Let "
       "agents work on the open project.")
DENIED = "The user didn't allow it."
UNANSWERED = "Nobody answered in Flexus within 2 minutes, so the agent wasn't let in."
ANOTHER = "Another agent is connected to Flexus, which works with one at a time."
DISCONNECTED = ("Flexus disconnected this agent: the user chose Disconnect, turned the setting "
                "off or closed Flexus. Call again only if the user wants you to reconnect.")

#: What the client says when it can't tell that its own user serves the pipe.
OTHER_USER = ("Another user's program answered on Flexus's agent link, so nothing was sent. "
              "Close Flexus, open it again, and try again.")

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


#: The file, in this user's own folder (private_dir), that holds the pipe's token.
TOKEN_FILE = "agent-link"


def private_dir():
    """This user's own folder for Flexus's state, which other users of this computer can't
    read: %LOCALAPPDATA%\\Flexus on Windows, else $XDG_STATE_HOME/flexus (by default
    ~/.local/state/flexus). FLEXUS_STATE_DIR, if it is set, as in the tests."""
    if os.environ.get("FLEXUS_STATE_DIR"):
        return Path(os.environ["FLEXUS_STATE_DIR"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Flexus"
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "flexus"


def _token(path):
    """The token ``path`` holds, or None if it holds no good one."""
    try:
        text = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return text if len(text) == 32 and all(c in "0123456789abcdef" for c in text) else None


def pipe_name(folder=None):
    """The name of this user's pipe: "flexus-agent-" and a random token, which the window
    and the client read from the file TOKEN_FILE in ``folder``, private_dir() by default, the
    first of them to look writing it. Other users of this computer can't read that folder, so
    they can't work out the name and take it first, which would let them receive an agent's
    calls; and the name holds no personal detail. Raises OSError if the token can be neither
    read nor written."""
    folder = Path(folder or private_dir())
    path = folder / TOKEN_FILE
    for _attempt in range(100):
        token = _token(path)
        if token:
            return "flexus-agent-" + token
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.exists():
            # Another process is writing it, or it is damaged: give the writer a moment,
            # then write a good one in its place.
            time.sleep(0.01)
            if _attempt < 50:
                continue
            spare = folder / f"{TOKEN_FILE}.{os.getpid()}"
            spare.write_text(secrets.token_hex(16), encoding="ascii")
            os.replace(spare, path)
            continue
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue  # the other side's, being written
        with os.fdopen(handle, "w", encoding="ascii") as file:
            file.write(secrets.token_hex(16))
    raise OSError(f"Flexus can't keep the agent link's name in {folder}.")


#: The Unix socket's name, in private_dir().
SOCKET_NAME = "agent.sock"
#: A Unix socket's path must be shorter than this many bytes (the systems' own limits are
#: 104 and 108).
SOCKET_PATH_LIMIT = 100


def serving_name():
    """The name the window serves and the client looks for: on Windows pipe_name(), elsewhere
    SOCKET_NAME, which needs no token, as other users can't look into its folder; unless the
    FLEXUS_AGENT_PIPE environment variable gives another, as the tests do."""
    given = os.environ.get("FLEXUS_AGENT_PIPE")
    if given:
        return given
    return pipe_name() if sys.platform == "win32" else SOCKET_NAME


def client_path(name):
    """Where the window serves ``name`` and a client without Qt opens it: on Windows the
    named pipe; elsewhere the socket of that name in private_dir(), as a whole path, or
    ``name`` itself if it is one already."""
    if sys.platform == "win32":
        return "\\\\.\\pipe\\" + name
    return os.path.abspath(os.path.join(private_dir(), name))
