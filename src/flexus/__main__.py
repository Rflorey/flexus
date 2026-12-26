"""The flexus command, and python -m flexus: see flexus.cli for what it does.

This is the one module that both the command and the desktop app sit under: it gives the
command the function that starts the app, so the command imports no window code, and the
one that loads the MCP server, which sits beside the command too. It is
also where the process starts, so it sets up the output and Ctrl+Break for the command.
"""

import signal
import sys

from . import cli

__all__ = ["main"]


def _start_gui(argv):
    """Open the desktop app with ``argv``, and return the exit status. flexus.gui.main
    chooses the app, with --qt or --tk in ``argv`` or FLEXUS_GUI, and checks what it needs:
    if it can't start, _say_on_stderr says why, and no window opens."""
    from .gui import main as start

    return start(argv, explain=_say_on_stderr)


def _say_on_stderr(text):
    """Say what stops the desktop app from starting, on stderr, as the command's other
    problems are said."""
    print(text, file=sys.stderr)


def _load_mcp():
    """The function that serves a Toolbox over MCP. Only this loads the MCP SDK."""
    from .mcp.server import serve

    return serve


def main(argv=None):
    """Run the flexus command with ``argv``, the command line by default."""
    cli.set_up_streams()
    if hasattr(signal, "SIGBREAK"):  # Windows: Ctrl+Break stops the command as Ctrl+C does
        try:
            signal.signal(signal.SIGBREAK, signal.default_int_handler)
        except ValueError:  # not the main thread: leave it as it is
            pass
    return cli.main(argv, gui=_start_gui, mcp=_load_mcp)


if __name__ == "__main__":
    sys.exit(main())
