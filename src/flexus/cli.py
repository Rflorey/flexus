"""The flexus command: solve a project, check it, or open it in the desktop app.

    flexus run FILE [--analysis static,modal,buckling] [--csv OUT] [--strict]
    flexus check FILE
    flexus gui [FILE]
    flexus --version

run prints the summary of the results, as the desktop app's Results tab shows it, and with
--csv also writes every result table to a CSV file for Excel. check runs the checks a
project must pass before it is solved, without solving it. Results go to standard output,
and problems to standard error, starting with "flexus: ".

The exit status says how it went:

    0    It worked. Notes in the results, such as a load factor below 1, are results.
    1    The desktop app couldn't start, or something went wrong inside Flexus.
    2    A problem with what was asked: the command line, a file that can't be read or
         written or isn't a usable project, a model that fails its checks, or an analysis
         that can't run as asked.
    130  Stopped with Ctrl+C.

python -m flexus runs the same command. This module doesn't import the desktop app:
flexus.__main__ passes main the function that starts it.
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from pathlib import Path

from . import __version__
from .app import reports
from .app.session import ProjectSession
from .core.model.project import Project, ProjectError

ANALYSES = ("static", "modal", "buckling")
ISSUES = "https://github.com/Rflorey/flexus/issues"


class Refused(Exception):
    """A problem with what was asked, worded for the person who asked: exit status 2."""


def main(argv=None, *, gui=None):
    """Run the flexus command with ``argv``, the command line by default, and return its
    exit status. ``gui`` starts the desktop app, given the rest of the command line."""
    _utf8_when_redirected()
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:  # --help, --version or a usage error, already printed
        return exc.code
    try:
        if args.command == "gui":
            if gui is None:
                raise Refused("this program can't start the desktop app; run flexus-gui")
            return gui([args.file] if args.file else [])
        return args.handler(args)
    except (ProjectError, Refused) as exc:
        return _fail(str(exc), 2)
    except BrokenPipeError:  # whatever read the output, such as head, stopped reading
        _drop_output()
        return 0
    except KeyboardInterrupt:
        return _fail("stopped", 130)
    except Exception:
        _flush()
        traceback.print_exc()
        return _fail(f"something went wrong inside Flexus. Please report it at {ISSUES}, "
                     "with the message above.", 1)


def _parser():
    parser = argparse.ArgumentParser(
        prog="flexus", allow_abbrev=False,
        description="Solve a Flexus project, check it, or open it in the desktop app.")
    parser.add_argument("--version", action="version", version=f"flexus {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    run = commands.add_parser(
        "run", allow_abbrev=False, help="solve a project and print a summary of the results",
        description="Solve a project and print a summary of its results, as the desktop "
                    "app's Results tab shows it.")
    run.add_argument("file", metavar="FILE", help="the project file")
    run.add_argument("--analysis", action="append", type=_analyses, metavar="KINDS",
                     help="the analyses to run: static, modal or buckling, separated by "
                          "commas (all three if not given)")
    run.add_argument("--csv", metavar="OUT",
                     help="also write every result table to OUT, a CSV file for Excel")
    run.add_argument("--strict", action="store_true",
                     help="stop with exit status 2 if a modal or buckling analysis that was "
                          "asked for doesn't apply to this model, rather than noting that "
                          "it was skipped")
    run.set_defaults(handler=_run)

    check = commands.add_parser(
        "check", allow_abbrev=False, help="check a project without solving it",
        description="Run the checks a project must pass before it is solved, without "
                    "solving it, and say what to fix if it fails one.")
    check.add_argument("file", metavar="FILE", help="the project file")
    check.set_defaults(handler=_check)

    gui = commands.add_parser("gui", allow_abbrev=False, help="open the desktop app",
                              description="Open the desktop app.")
    gui.add_argument("file", metavar="FILE", nargs="?", help="a project file to open")
    return parser


def _analyses(text):
    names = {name.strip() for name in text.split(",") if name.strip()}
    if not names or names - set(ANALYSES):
        raise argparse.ArgumentTypeError(f"choose from {', '.join(ANALYSES)}, separated by "
                                         "commas")
    return names


def _run(args):
    if args.csv is not None:
        _check_out(args.csv, args.file)
    session = _open(args.file)
    wanted = set().union(*args.analysis) if args.analysis else set(ANALYSES)
    results = reports.analyze(session.project, static="static" in wanted,
                              modal="modal" in wanted, buckling="buckling" in wanted,
                              strict=args.strict)
    session.set_results(results)
    _print(reports.summary(results, session.project))
    if args.csv is not None:
        try:
            reports.write_csv(results, session.project, args.csv)
        except OSError as exc:
            raise Refused(f"couldn't write {args.csv}: {_reason(exc)}") from None
    return 0


def _check(args):
    session = _open(args.file)
    project = session.project
    mesh = reports.check(project)
    _print([f"{project.title}: {_count(len(project.nodes), 'node')}, "
            f"{_count(len(project.members), 'member')}, "
            f"{_count(mesh.element_count, 'beam element')}. No problems found.",
            *mesh.warnings])
    return 0


def _open(path):
    session = ProjectSession(Project())
    try:
        session.open(path)
    except OSError as exc:
        raise Refused(f"couldn't read {path}: {_reason(exc)}") from None
    return session


def _check_out(out, file):
    """Refuse a CSV file name that would overwrite the project, or isn't a file name."""
    if out == "-":
        raise Refused("--csv needs a file name: it doesn't write to standard output")
    try:
        same = os.path.samefile(out, file)
    except OSError:  # one of them doesn't exist yet
        same = Path(out).resolve() == Path(file).resolve()
    if same:
        raise Refused(f"--csv {out} would overwrite the project file")


def _count(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _reason(exc):
    return exc.strerror or str(exc)


def _print(lines):
    for line in lines:
        print(line)
    sys.stdout.flush()


def _fail(message, status):
    _flush()
    print(f"flexus: {message}", file=sys.stderr)
    return status


def _flush():
    try:
        sys.stdout.flush()
    except (OSError, ValueError):
        pass


def _drop_output():
    """Point standard output at nothing, so Python's own flush at exit doesn't fail again."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        pass


def _utf8_when_redirected():
    """Write UTF-8 when the output goes to a file or a pipe. Results hold characters such as
    the minus sign, which Python before 3.15 writes to a file in the Windows code page and
    can't write there. A console, or a stream a caller has put in place, is left alone."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None or stream is not getattr(sys, f"__{name}__"):
            continue
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, OSError, ValueError):
            pass
