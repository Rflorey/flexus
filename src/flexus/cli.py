"""The flexus command: solve a project, check it or its members, open it in the desktop app,
or serve it to Claude over MCP.

    flexus run FILE [--analysis static,modal,buckling] [--csv OUT] [--strict]
    flexus check FILE
    flexus design FILE [--code CODE] [--member N,...] [--csv OUT]
    flexus gui [--qt | --tk] [FILE]
    flexus mcp [FILE] [--workdir DIR]
    flexus mcp --window
    flexus evals list
    flexus evals run [TASK ...] [--model MODEL] [--budget DOLLARS] [--minutes N] [--out DIR]
                     [--yes] [--show-replies]
    flexus evals grade FILE --task TASK
    flexus evals replay RECORDING ...
    flexus --version

run prints the summary of the results, as the desktop app's Results tab shows it, and with
--csv also writes every result table to a CSV file for Excel. --strict makes it stop, with
exit status 2, if a modal or buckling analysis that was asked for doesn't apply to the
model, rather than noting that it was skipped. check runs the checks a project must pass
before it is solved, without solving it. design checks the members to the project's design
code, or to CODE, and prints how much is asked of them, as a part of what they carry
(docs/design-checks.md). --member adds the numbers behind the checks of the members it names,
and --csv writes the checks of every member to a CSV file for Excel. Values are in the units that
the project is shown in. gui opens the new desktop app, built with Qt, or with --tk the classic
one, which stays for this release; without either, the FLEXUS_GUI environment variable chooses,
set to qt or tk. Results go to standard output, and problems to standard error, starting with
"flexus: ", but for what stops the desktop app from starting, which the app says in its own words.
If whatever reads the output stops early, as head does, the rest of it is dropped quietly, and the
CSV file is still written.

mcp serves the tools of flexus.app.agent on FILE, or on a blank project, over standard input
and output to an MCP client such as Claude Desktop or Claude Code, until the client closes the
connection (docs/agent-mcp.md). Relative paths the client gives start at DIR, by default FILE's
folder, else the current one. It needs the MCP SDK, which the mcp extra installs, and says so
if it isn't there.
With --window it serves the project open in the Flexus window instead, so takes no FILE or DIR.

evals are checks of the agent (flexus.app.evals, docs/agent-evals.md): tasks a user might
type, graded by Flexus itself. run gives them to Claude on your own account, after asking;
grade grades a saved project; replay plays recorded runs again. They exit with status 1 if a
task fails a check.

The exit status says how it went:

    0    It worked. What the results say, such as a load factor below 1 or a member that
         fails a check, is a result.
    1    The desktop app couldn't start, or something went wrong inside Flexus.
    2    A problem with what was asked: the command line or FLEXUS_GUI, a file that can't
         be read or written or isn't a usable project, a model that fails its checks, or an
         analysis that can't run as asked.
    130  Stopped with Ctrl+C or Ctrl+Break. A large model's sparse solve finishes before it
         stops, and Ctrl+C in the first moment, while Python loads its libraries, ends it
         with Python's own message.

python -m flexus and the flexus program run main through flexus.__main__, which first
makes the output safe for any text (set_up_streams) and passes main the functions that
start the desktop app and load the MCP server, so this module never imports either.
"""

from __future__ import annotations

import argparse
import errno
import os
import re
import sys
import traceback
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from . import __version__
from .app import checks, checktext, reports, templates
from .app.agent import Toolbox
from .app.session import ProjectSession
from .core import units
from .core.model.project import Project, ProjectError

__all__ = ["main", "set_up_streams"]

ANALYSES = ("static", "modal", "buckling")
NEEDS_SDK = ('flexus mcp needs the MCP SDK: uv sync --extra mcp, or pip install -e '
             '".[mcp]"')
# The packages that only the mcp extra brings, which the MCP server imports.
_SDK = ("mcp", "mcp_types", "anyio")
ISSUES = "https://github.com/Rflorey/flexus/issues"
# Printed as escapes: control characters but tabs, which could take over a terminal, and
# halves of surrogate pairs, which no file or terminal can hold.
_UNPRINTABLE = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f\ud800-\udfff]")


class _Refused(Exception):
    """A problem with what was asked, worded for the person who asked: exit status 2."""


def main(argv=None, *, gui=None, mcp=None):
    """Run the flexus command with ``argv``, the command line by default, and return its
    exit status. ``gui`` starts the desktop app, given the rest of the command line, and
    ``mcp`` loads and returns the function that serves a Toolbox over MCP."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:  # --help, --version or a usage error, already printed
        _flush()
        return exc.code
    try:
        if args.command == "gui":
            if gui is None:
                raise _Refused("this program can't start the desktop app; run flexus-gui")
            app = [f"--{args.app}"] if args.app else []
            return gui(app + ([args.file] if args.file else []))
        if args.command == "mcp":
            return _mcp(args, mcp)
        if args.command == "evals":
            return _evals(args)
        return args.handler(args)
    except (ProjectError, _Refused) as exc:
        return _fail(str(exc), 2)
    except KeyboardInterrupt:
        return _fail("stopped", 130)
    except Exception:
        _flush()
        traceback.print_exc()
        return _fail(f"something went wrong inside Flexus. Please report it at {ISSUES}, "
                     "with the message above.", 1)


def set_up_streams():
    """Make standard output and error safe for any text, for the process that runs the
    command. Results hold characters such as the minus sign, which Python before 3.15
    writes to a file or a pipe on Windows in the Windows code page, and can't: those get
    UTF-8. A console, the null device included, keeps its own encoding, with any character
    it can't show written as an escape. PYTHONIOENCODING, if set, wins, and streams a
    caller has put in place are left alone. flexus.__main__ calls this, so a script that
    calls main keeps its output as it was."""
    if os.environ.get("PYTHONIOENCODING"):
        return
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None or stream is not getattr(sys, f"__{name}__"):
            continue
        try:
            if stream.isatty():
                stream.reconfigure(errors="backslashreplace")
            else:
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, OSError, ValueError):
            pass


def _parser():
    parser = argparse.ArgumentParser(
        prog="flexus", allow_abbrev=False,
        description="Solve a Flexus project, check it or its members, open it in the "
                    "desktop app, or serve it to Claude over MCP.")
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

    design = commands.add_parser(
        "design", allow_abbrev=False, help="check a project's steel members to a design code",
        description="Check a project's steel members to a design code, in every combination of "
                    "its loads for strength, and print how much is asked of them, as a part of "
                    "what they carry. A qualified engineer has to look at the results.")
    design.add_argument("file", metavar="FILE", help="the project file")
    design.add_argument("--code", choices=tuple(checks.CHECKS),
                        help="the design code, in place of the project's own")
    design.add_argument("--member", action="append", type=_members, metavar="N",
                        help="also print the numbers behind the checks of member N, or of "
                             "several, separated by commas")
    design.add_argument("--csv", metavar="OUT",
                        help="also write the checks of every member to OUT, a CSV file for Excel")
    design.set_defaults(handler=_design)

    gui = commands.add_parser(
        "gui", allow_abbrev=False, help="open the desktop app",
        description="Open the desktop app: the new one, built with Qt, or with --tk the "
                    "classic one, which stays for this release. Without either flag, the "
                    "FLEXUS_GUI environment variable chooses, set to qt or tk.")
    app = gui.add_mutually_exclusive_group()
    app.add_argument("--qt", dest="app", action="store_const", const="qt",
                     help="open the new desktop app, which opens by default")
    app.add_argument("--tk", dest="app", action="store_const", const="tk",
                     help="open the classic desktop app, for this release only")
    gui.add_argument("file", metavar="FILE", nargs="?", help="a project file to open")

    mcp = commands.add_parser(
        "mcp", allow_abbrev=False, help="serve Flexus's tools to Claude over MCP",
        description="Serve Flexus's tools over MCP's stdio transport, for Claude Desktop, "
                    "Claude Code or another MCP client to start and talk to. It needs the "
                    "mcp extra.")
    mcp.add_argument("file", metavar="FILE", nargs="?",
                     help="a project file to open (a blank project if not given)")
    mcp.add_argument("--workdir", metavar="DIR",
                     help="where relative paths start (FILE's folder if not given, else the "
                          "current one)")
    mcp.add_argument("--window", action="store_true",
                     help="work on the project open in the Flexus window, which must be open "
                          "and let agents in (Settings, AI agents); no FILE or --workdir")

    evals = commands.add_parser(
        "evals", allow_abbrev=False, help="checks of the agent: tasks graded by Flexus",
        description="Checks of the agent: tasks a user might type, each graded by solving "
                    "the model it leaves. See docs/agent-evals.md.")
    what = evals.add_subparsers(dest="evals", required=True, metavar="COMMAND")
    what.add_parser("list", allow_abbrev=False, help="list the tasks")
    live = what.add_parser(
        "run", allow_abbrev=False, help="run tasks with Claude, on your account",
        description="Run tasks with Claude on your own Claude Console account, which costs "
                    "money. It asks before it sends anything.")
    live.add_argument("tasks", metavar="TASK", nargs="*", help="the tasks (all if none)")
    live.add_argument("--model", help="the model (the Assistant's default if not given)")
    live.add_argument("--budget", type=_dollars, default=None, metavar="DOLLARS",
                      help="each task's budget, $0.50 to $100 ($2 if not given)")
    live.add_argument("--minutes", type=_minutes, default=15.0, metavar="N",
                      help="each task's time limit (15 if not given)")
    live.add_argument("--out", metavar="DIR", help="where the recordings and files go")
    live.add_argument("--yes", action="store_true", help="don't ask before sending")
    live.add_argument("--show-replies", action="store_true", help="print Claude's messages")
    graded = what.add_parser("grade", allow_abbrev=False,
                             help="grade a saved project against a task")
    graded.add_argument("file", metavar="FILE", help="the project file")
    graded.add_argument("--task", required=True, help="the task it is an answer to")
    again = what.add_parser("replay", allow_abbrev=False, help="play recorded runs again")
    again.add_argument("files", metavar="RECORDING", nargs="+", help="recording files")
    return parser


def _dollars(text):
    try:
        cents = round(float(text) * 100)
    except (ValueError, OverflowError):
        cents = 0
    if not 50 <= cents <= 10_000:
        raise argparse.ArgumentTypeError("give a budget in dollars from 0.50 to 100")
    return cents


def _minutes(text):
    try:
        minutes = float(text)
    except ValueError:
        minutes = 0.0
    if not 0 < minutes <= 24 * 60:
        raise argparse.ArgumentTypeError("give a number of minutes above 0")
    return minutes


def _evals(args):
    from .app.evals import command

    try:
        if args.evals == "list":
            return command.list_tasks(_print)
        if args.evals == "grade":
            return command.grade_project(_print, _open(args.file), args.task)
        if args.evals == "replay":
            return command.replay_files(_print, args.files)
        from .app.assistant.settings import BUDGET_DEFAULT, MODELS

        return command.run(
            _print, input, names=args.tasks, model=args.model or next(iter(MODELS)),
            budget_cents=BUDGET_DEFAULT if args.budget is None else args.budget,
            minutes=args.minutes, out=args.out, yes=args.yes,
            show_replies=args.show_replies)
    except command.CannotRun as exc:
        raise _Refused(str(exc)) from None


def _analyses(text):
    names = {name.strip() for name in text.split(",") if name.strip()}
    if not names or names - set(ANALYSES):
        raise argparse.ArgumentTypeError(f"choose from {', '.join(ANALYSES)}, separated by "
                                         "commas")
    return names


@contextmanager
def _in_its_units(project):
    """Give values in the units that ``project`` is shown in, and then in those from before."""
    before = units.current()
    units.use(project.units)
    try:
        yield
    finally:
        units.use(before)


def _run(args):
    session = _open(args.file)
    if args.csv is not None:
        _check_out(args.csv, args.file)
    wanted = set().union(*args.analysis) if args.analysis else set(ANALYSES)
    with _in_its_units(session.project):
        results = reports.analyze(session.project, static="static" in wanted,
                                  modal="modal" in wanted, buckling="buckling" in wanted,
                                  strict=args.strict)
        session.set_results(results)
        _print(reports.summary(results, session.project))
        if args.csv is not None:
            with _writing(args.csv):
                reports.write_csv(results, session.project, args.csv)
    return 0


@contextmanager
def _writing(out):
    """Say in words why the CSV file ``out`` can't be written."""
    try:
        yield
    except OSError as exc:
        raise _Refused(f"couldn't write {out}: {_reason(exc)}") from None
    except UnicodeEncodeError as exc:  # such as half of a surrogate pair in a title
        raise _Refused(f"couldn't write {out}: the project holds text that can't be "
                       f"written to a file ({exc.reason})") from None


def _check(args):
    project = _open(args.file).project
    with _in_its_units(project):
        mesh = reports.check(project)
    # The nodes the summary of a run counts: a node no member reaches is left out, with a note.
    _print([f"{project.title}: {_count(len(mesh.nodes), 'node')}, "
            f"{_count(len(project.members), 'member')}, "
            f"{_count(mesh.element_count, 'beam element')}. No problems found.",
            *mesh.warnings])
    return 0


def _members(text):
    try:
        mids = [int(number) for number in text.split(",") if number.strip()]
    except ValueError:
        mids = []
    if not mids:
        raise argparse.ArgumentTypeError("give the numbers of members, separated by commas")
    return mids


def _design(args):
    project = _open(args.file).project
    if args.csv is not None:
        _check_out(args.csv, args.file)
    if args.code is not None:
        project.set_design(replace(project.design, code=args.code))
    elif not project.design.code:
        raise _Refused("the project has no design code: give one, such as "
                       f"--code {next(iter(checks.CHECKS))}")
    asked = dict.fromkeys(mid for mids in args.member or () for mid in mids)
    for mid in asked:
        if mid not in project.members:
            raise _Refused(f"--member {mid}: there is no such member")
    with _in_its_units(project):
        checked = checks.check(project)
        lines = checktext.summary(checked, project)
        _print(lines)
        for mid in asked:
            if mid in checked.left_out:
                _print(["", checktext.left_out_text(project, mid, checked.left_out[mid])])
            else:
                _print(["", *checktext.calculation(checked, project, mid)])
        if args.csv is not None:
            with _writing(args.csv):
                reports.write_report(args.csv, "member checks", project, lines,
                                     [checktext.table(checked, project)])
    return 0


def _mcp(args, load):
    if load is None:
        raise _Refused("this program can't serve MCP; run python -m flexus mcp")
    try:
        serve = load()
    except ImportError as exc:
        if (exc.name or "").partition(".")[0] not in _SDK:
            raise
        _flush()
        if sys.stderr is not None:
            print(NEEDS_SDK, file=sys.stderr)
        return 2
    if args.window:
        if args.file is not None or args.workdir is not None:
            raise _Refused("--window works on the project open in Flexus: give no FILE or "
                           "--workdir")
        serve(Toolbox(ProjectSession(templates.blank())), window=True)  # only lists the tools
        return 0
    if args.workdir is not None and not (args.workdir and Path(args.workdir).is_dir()):
        raise _Refused(f"--workdir {args.workdir} isn't a folder")
    session = ProjectSession(templates.blank()) if args.file is None else _open(args.file)
    workdir = args.workdir
    if workdir is None and args.file is not None:
        workdir = Path(args.file).absolute().parent
    serve(Toolbox(session, workdir=workdir))
    return 0


def _open(path):
    if not path:
        raise _Refused("give the project file to read")
    if Path(path).is_dir():
        raise _Refused(f"couldn't read {path}: it is a folder, not a project file")
    session = ProjectSession(Project())
    try:
        session.open(path)
    except OSError as exc:
        raise _Refused(f"couldn't read {path}: {_reason(exc)}") from None
    return session


def _check_out(out, file):
    """Refuse, before solving, a CSV file name that can't be written: none, standard
    output, the project file itself, a folder, or a file in a folder that doesn't exist."""
    if out == "-":
        raise _Refused("--csv needs a file name: it doesn't write to standard output")
    if not out:
        raise _Refused("--csv needs a file name")
    try:
        same = os.path.samefile(out, file)
    except OSError:  # out doesn't exist yet, so it isn't the project file
        same = False
    if same:
        raise _Refused(f"--csv {out} would overwrite the project file")
    target = Path(out)
    try:
        folder = target.is_dir()
        missing = not target.resolve().parent.is_dir()
    except (OSError, RuntimeError) as exc:  # a loop of links, or a name the system refuses
        raise _Refused(f"--csv {out} can't be used: {exc}") from None
    if folder:
        raise _Refused(f"--csv {out} is a folder: give a file name")
    if missing:
        raise _Refused(f"--csv {out} is in a folder that doesn't exist")


def _count(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _reason(exc):
    return exc.strerror or str(exc)


def _gone(exc):
    """Whether an error writing standard output means its reader has stopped reading: a
    broken pipe, or on Windows a pipe whose reader has gone (EINVAL)."""
    return isinstance(exc, BrokenPipeError) or exc.errno == errno.EINVAL


def _print(lines):
    """Write lines to standard output. If its reader has gone, drop them quietly."""
    if sys.stdout is None:  # pythonw, or output closed with >&-
        return
    try:
        for line in lines:
            print(_UNPRINTABLE.sub(_escape, line))
        sys.stdout.flush()
    except OSError as exc:
        if not _gone(exc):
            raise _Refused(f"couldn't write the output: {_reason(exc)}") from None
        _drop_output()


def _escape(match):
    return match.group().encode("unicode_escape").decode("ascii")


def _fail(message, status):
    _flush()
    if sys.stderr is not None:
        print(f"flexus: {message}", file=sys.stderr)
    return status


def _flush():
    """Flush standard output, so that it comes out before a message on standard error."""
    try:
        sys.stdout.flush()
    except (AttributeError, ValueError):  # no output, or it was closed
        pass
    except OSError:
        _drop_output()


def _drop_output():
    """Point standard output at nothing, so that Python's own flush at exit can't fail."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (AttributeError, OSError, ValueError):
        pass
