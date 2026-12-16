"""The flexus command, and python -m flexus: see flexus.cli for what it does.

This is the one module that both the command and the desktop app sit under: it gives the
command the function that starts the app, so the command imports no window code. It is
also where the process starts, so it sets up the output and Ctrl+Break for the command.
"""

import signal
import sys

from . import cli

__all__ = ["main"]


def _start_gui(argv):
    """Open the desktop app with ``argv``, or say what it needs, without a window, if it
    can't start. Returns the exit status."""
    try:
        import matplotlib  # noqa: F401  (the window needs it: check before opening one)
    except ImportError as exc:
        if exc.name != "matplotlib":  # it is there, but something it needs is broken
            print(f"flexus: the desktop app couldn't load matplotlib: {exc}", file=sys.stderr)
            return 1
        from .gui import install_command

        print("flexus: the desktop app needs matplotlib, which isn't installed. In the "
              "repository folder, run: uv sync --extra gui\n"
              f"    or, with pip: {install_command('matplotlib')}", file=sys.stderr)
        return 1
    from .gui import main as start

    return start(argv)


def main(argv=None):
    """Run the flexus command with ``argv``, the command line by default."""
    cli.set_up_streams()
    if hasattr(signal, "SIGBREAK"):  # Windows: Ctrl+Break stops the command as Ctrl+C does
        try:
            signal.signal(signal.SIGBREAK, signal.default_int_handler)
        except ValueError:  # not the main thread: leave it as it is
            pass
    return cli.main(argv, gui=_start_gui)


if __name__ == "__main__":
    sys.exit(main())
