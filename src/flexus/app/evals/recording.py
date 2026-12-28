"""What a run of a task did, kept as a recording, and played again.

A recording holds the task's id and version, the model, Flexus's version, the date, each
tool call's name and arguments, whether each returned an error, the preview tokens that
imports gave, the grade, the cost, the time and how the run ended. It holds no message of
Claude's or of the user's: for a task that asks a question, only the number found in the
replies. write() scrubs the task folder's path to "{folder}" and refuses, writing nothing,
a recording that still holds anything that looks like a key, an ID, an email address, the
home folder's path or the user name.
"""

from __future__ import annotations

import datetime
import getpass
import json
import os
import re
import tempfile
from pathlib import Path

from ... import __version__
from ...io.files import write_atomically
from .. import redact, templates
from ..agent import Toolbox
from ..session import ProjectSession
from .checks import Check, Grade, grade
from .tasks import ANSWER, TASKS

__all__ = ["FORMAT", "OUTSIDE", "OUTSIDE_ERROR", "Leak", "OutOfDate", "RecordingError",
           "call_tool", "entry", "leaks", "make", "play", "read", "replay", "scrub", "write"]

FORMAT, VERSION = "flexus-agent-recording", 1
#: The tools that take a path, which must stay in the task's folder.
PATH_TOOLS = frozenset({"open_project", "save_project", "export_csv", "list_folder",
                        "read_file", "import_tables", "import_dxf"})
OUTSIDE, FOLDER = "{outside}", "{folder}"
OUTSIDE_ERROR = "In this check, use only the files in the task's folder."
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


class RecordingError(ValueError):
    """A file that isn't a recording Flexus can play, with a sentence saying why."""


class OutOfDate(RecordingError):
    """A recording of another version of its task."""


class Leak(ValueError):
    """A recording that holds something it mustn't; ``kind`` says what, never what it is."""

    def __init__(self, kind):
        super().__init__(f"the recording holds {kind}")
        self.kind = kind


# ---- calls --------------------------------------------------------------------------------
def _inside(folder, path):
    """Whether ``path``, from ``folder``, resolves to the folder or something in it."""
    try:
        base = os.path.normcase(Path(folder).resolve())
        found = os.path.normcase((Path(folder) / path).resolve())
        return os.path.commonpath([base, found]) == base
    except (OSError, ValueError, RuntimeError):  # a NUL, another drive, a loop of links
        return False


def call_tool(box, folder, name, arguments):
    """(Toolbox.call's result, whether the call asked for a path outside ``folder``): such a
    call is answered with OUTSIDE_ERROR and never run."""
    path = arguments.get("path")
    if name in PATH_TOOLS and isinstance(path, str) and (path == OUTSIDE
                                                         or not _inside(folder, path)):
        return {"error": OUTSIDE_ERROR}, True
    return box.call(name, arguments), False


def _path_pattern(path):
    """A pattern of ``path`` written with either slash, or JSON's two backslashes."""
    parts = [re.escape(part) for part in re.split(r"[\\/]+", str(path))]
    return r"[\\/]+".join(parts) + r"(?![A-Za-z0-9_-])"


def _each(value, change):
    """``value`` with ``change`` made to every text in it, keys too."""
    if isinstance(value, str):
        return change(value)
    if isinstance(value, dict):
        return {change(str(k)): _each(v, change) for k, v in value.items()}
    if isinstance(value, list):
        return [_each(v, change) for v in value]
    return value


def scrub(value, folder):
    """``value`` with the task ``folder``'s path, in any case and either slash, as
    "{folder}"."""
    paths = sorted({str(Path(folder).absolute()), str(Path(folder).resolve())},
                   key=len, reverse=True)
    pattern = re.compile("|".join(map(_path_pattern, paths)), re.IGNORECASE)
    return _each(value, lambda text: pattern.sub(FOLDER, text))


def entry(name, arguments, result, folder, outside=False):
    """A call as a recording holds it."""
    kept = scrub(dict(arguments), folder)
    path = kept.get("path")
    if outside:
        kept["path"] = OUTSIDE
    elif name in PATH_TOOLS and isinstance(path, str):
        kept["path"] = path.replace("\\", "/")  # so that it plays on any system
    found = {"tool": name, "arguments": kept, "error": "error" in result}
    if "preview" in result:
        found["preview"] = result["preview"]
    return found


# ---- writing and reading ------------------------------------------------------------------
def leaks(text):
    """The kind of thing in ``text`` that no recording may hold, or None."""
    if redact.mask(text) != text:
        return "a key or ID"
    if _EMAIL.search(text):
        return "an email address"
    home = str(Path.home())
    if len(home) > 3 and re.search(_path_pattern(home), text, re.IGNORECASE):
        return "the home folder's path"
    try:
        user = getpass.getuser()
    except (OSError, KeyError, ImportError):
        user = ""
    if len(user) >= 3 and re.search(
            rf"(?<![A-Za-z0-9]){re.escape(user)}(?![A-Za-z0-9])", text, re.IGNORECASE):
        return "the user name"
    return None


def make(task, *, model, source, calls, grade_=None, answer=None, cost_cents=0, seconds=0,
         nudged=False, budget=False, timed_out=False):
    """The recording of a run."""
    return {"format": FORMAT, "version": VERSION, "task": task.id, "task_version": task.version,
            "model": model, "flexus": __version__,
            "date": datetime.date.today().isoformat(), "source": source, "calls": list(calls),
            "grade": None if grade_ is None else {"passed": grade_.passed,
                                                  "checks": grade_.rows()},
            "answer": answer, "cost_cents": cost_cents, "seconds": round(seconds),
            "nudged": nudged, "budget": budget, "timed_out": timed_out}


def write(path, recording):
    """Write ``recording`` to ``path``, unless leaks() finds something: raises Leak, and
    writes nothing."""
    text = json.dumps(recording, indent=1, ensure_ascii=False) + "\n"
    kind = leaks(text)
    if kind:
        raise Leak(kind)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    write_atomically(path, text.encode("utf-8", "replace"))


def read(path):
    """The recording in the file ``path``. Raises OSError or RecordingError."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (ValueError, RecursionError):
        raise RecordingError("This isn't a recording: it isn't JSON.") from None
    _check_recording(data)
    return data


def _check_recording(data):
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise RecordingError("This isn't a recording of a Flexus agent check.")
    if data.get("version") != VERSION:
        raise RecordingError("This recording is of a format this Flexus doesn't read.")
    calls = data.get("calls")
    if not isinstance(calls, list) or not all(
            isinstance(c, dict) and isinstance(c.get("tool"), str)
            and isinstance(c.get("arguments"), dict) and isinstance(c.get("error"), bool)
            for c in calls):
        raise RecordingError("The recording's calls can't be read.")


def _task_of(recording):
    _check_recording(recording)
    task = TASKS.get(recording.get("task"))
    if task is None:
        raise RecordingError("The recording is of a task this Flexus doesn't have.")
    if recording.get("task_version") != task.version:
        raise OutOfDate(f"The recording of {task.id} is out of date: record it again, or "
                        "update it.")
    return task


# ---- playing again ------------------------------------------------------------------------
def play(recording, folder):
    """Make the calls of ``recording`` on a new project, in ``folder``, where the task's
    files are written. Returns (the ProjectSession, the calls whose error flag differs, as
    sentences)."""
    task = _task_of(recording)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if task.files is not None:
        task.files(folder)
    session = ProjectSession(templates.blank())
    box = Toolbox(session, workdir=folder)
    tokens, mismatches = {}, []
    for number, call in enumerate(recording["calls"], 1):
        arguments = _each(call["arguments"], lambda t: t.replace(FOLDER, str(folder)))
        if arguments.get("preview") in tokens:
            arguments["preview"] = tokens[arguments["preview"]]
        result, _ = call_tool(box, folder, call["tool"], arguments)
        if "preview" in call and "preview" in result:
            tokens[call["preview"]] = result["preview"]
        if ("error" in result) != call["error"]:
            now = "gave an error" if "error" in result else "gave no error"
            said = f": {result['error']}" if "error" in result else ""
            mismatches.append(f"Call {number} ({call['tool']}) {now}, unlike the "
                              f"recording{said}")
    return session, mismatches


def replay(recording):
    """(the Grade of playing ``recording`` again, what differs from it, as sentences). The
    answer check, which reads Claude's replies, is taken from the recording. Raises
    RecordingError (OutOfDate if its task has changed)."""
    task = _task_of(recording)
    with tempfile.TemporaryDirectory(prefix="flexus-eval-") as folder:
        session, mismatches = play(recording, folder)
        found = grade(task, session, folder=folder)
    recorded = {row.get("name"): row
                for row in (recording.get("grade") or {}).get("checks", ())}
    checks = []
    for check in found.checks:
        row = recorded.get(check.name)
        if check.name == ANSWER and row is not None:
            check = Check(ANSWER, row.get("passed"),
                          f"{row.get('detail', '')} (from the recording)", True,
                          recording.get("answer"))
        elif (row is not None and not check.optional and row.get("passed") != check.passed):
            mismatches.append(f"Check {check.name!r} {_word(check.passed)} now and "
                              f"{_word(row.get('passed'))} in the recording.")
        checks.append(check)
    return Grade(tuple(checks)), mismatches


def _word(passed):
    return {True: "passed", False: "failed", None: "wasn't checked"}.get(passed, "is unknown")
