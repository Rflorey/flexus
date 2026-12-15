"""The flexus command, and python -m flexus: see flexus.cli for what it does.

This is the one module that both the command and the desktop app sit under: it gives the
command the function that starts the app, so the command imports no window code.
"""

import sys

from . import cli


def start_gui(argv):
    """Open the desktop app with ``argv``, or say what it needs, without a window, if it
    can't start. Returns the exit status."""
    try:
        import matplotlib  # noqa: F401  (the window needs it: check before opening one)
    except ImportError:
        from .gui import install_command

        print("flexus: the desktop app needs matplotlib, which isn't installed. Install it "
              f"with:\n    {install_command('matplotlib')}", file=sys.stderr)
        return 1
    from .gui import main as start

    return start(argv)


def main(argv=None):
    """Run the flexus command with ``argv``, the command line by default."""
    return cli.main(argv, gui=start_gui)


if __name__ == "__main__":
    sys.exit(main())
