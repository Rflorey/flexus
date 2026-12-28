"""What ``flexus evals`` does: list the tasks, run them with Claude, grade a saved project,
and play recordings again. flexus.cli gives the arguments and ``say(lines)``, which prints.

Each command returns the exit status: 0 every task passed, 1 one failed, and it raises
CannotRun, a sentence, for status 2. The live parts are imported only by run, so that the
others need no assistant extra.
"""

from __future__ import annotations

import datetime
import tempfile
from pathlib import Path

from . import recording
from .checks import grade
from .tasks import TASKS

__all__ = ["CannotRun", "grade_project", "list_tasks", "replay_files", "run"]

SIGN_IN = ("Sign in in Flexus (Assistant tab), or run `ant auth login`, or set "
           "ANTHROPIC_API_KEY.")
NO_FILES = ("This task's files need the files extra: uv sync --extra gui, or pip install -e "
            "\".[files]\"")


class CannotRun(Exception):
    """Why a command couldn't run, worded for the person who asked."""


def list_tasks(say):
    say([f"{task.id}  {task.title}  (version {task.version})" for task in TASKS.values()])
    return 0


def _chosen(names):
    for name in names:
        if name not in TASKS:
            raise CannotRun(f"There is no task called {name!r}. The tasks are "
                            f"{', '.join(TASKS)}.")
    return [TASKS[name] for name in dict.fromkeys(names)] or list(TASKS.values())


def _check_files(tasks):
    """Refuse, before anything is sent, tasks whose files can't be written."""
    for task in tasks:
        if task.files is not None:
            with tempfile.TemporaryDirectory() as folder:
                try:
                    task.files(folder)
                except ImportError:
                    raise CannotRun(NO_FILES) from None


def _money(cents):
    return f"${cents / 100:.2f}"


def _graded(found):
    passed, made = found.counts
    return f"{'PASS' if found.passed else 'FAIL'}: {passed}/{made} checks"


def _failures(found):
    """A line for each check that failed, or that had to be made and wasn't."""
    return [f"  {'failed' if c.passed is False else 'not checked'}: {c.name}: {c.detail}"
            for c in found.checks if c.passed is False or (c.passed is None and not c.optional)]


def _out_folder(out, tasks):
    from .store import evals_dir

    if out is None:
        out = evals_dir() / "runs" / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(out).absolute()
    taken = [t.id for t in tasks
             if (out / t.id).exists() or (out / f"{t.id}.json").exists()]
    if taken or out.is_file():
        raise CannotRun(f"{out} already holds a run. Give --out a new or empty folder.")
    return out


def run(say, ask, *, names, model, budget_cents, minutes, out, yes, show_replies):
    """Run the tasks ``names`` (all if none) with Claude. ``ask(question)`` returns what the
    user typed."""
    from ..assistant.errors import AssistantError
    from ..assistant.settings import model_name
    from . import live, store

    tasks = _chosen(names)
    _check_files(tasks)
    out = _out_folder(out, tasks)
    settings = store.settings()
    try:
        account = live.default_account(settings)
        if account.credential() is None:
            raise CannotRun(SIGN_IN)
    except AssistantError as exc:
        raise CannotRun(str(exc)) from None
    count = f"{len(tasks)} task{'' if len(tasks) == 1 else 's'}"
    say([f"This runs {count} with {model_name(model)} on your Claude Console account: up to "
         f"{_money(budget_cents)} each, {_money(budget_cents * len(tasks))} in all. Each "
         "conversation is deleted from Anthropic when its task ends."])
    if not yes:
        try:
            answer = ask("Go on? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            raise CannotRun("Nothing was sent.")
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CannotRun(f"couldn't make {out}: {exc.strerror or exc}") from None

    provisioner = live.provisioner(settings)

    def progress(kind, text):
        if kind == "call":
            say([f"  {text}"])
        elif show_replies:
            say([f"  Claude: {line}" for line in text.splitlines()])

    passed, cost, fatal = 0, 0, None
    for task in tasks:
        say(["", f"{task.id}: {task.title}"])
        try:
            done = live.run_task(
                task, account=account, settings=settings, provisioner=provisioner,
                model=model, budget_cents=budget_cents, minutes=minutes, folder=out / task.id,
                on_progress=progress)
        except OSError as exc:
            raise CannotRun(f"couldn't run {task.id}: {exc.strerror or exc}") from None
        passed += done.grade.passed
        cost += done.cost_cents
        _report(say, done, out / f"{task.id}.json")
        if done.failure and done.failure[0] in live.FATAL:
            fatal = done.failure[1]
            break
    say(["", f"{passed} of {count} passed. Total cost {_money(cost)}. The recordings are in "
             f"{out}"])
    if fatal:
        raise CannotRun(fatal)
    return 0 if passed == len(tasks) else 1


def _report(say, done, path):
    from . import live

    flags = [text for flag, text in ((done.nudged, "nudged"), (done.budget, "budget reached"),
                                     (done.timed_out, "timed out")) if flag]
    lines = [f"{_graded(done.grade)}, {_money(done.cost_cents)}, {done.seconds / 60:.1f} min, "
             f"{done.calls} call{'' if done.calls == 1 else 's'}"
             + (f" ({', '.join(flags)})" if flags else "")]
    lines += _failures(done.grade)
    if done.failure:
        lines.append(f"  {done.failure[1]}")
    if done.delete_error:
        lines.append("  The conversation may not have been deleted from Anthropic: "
                     f"{done.delete_error} {live.DELETE_HINT}")
    try:
        recording.write(path, done.recording)
    except recording.Leak as exc:
        lines.append(f"  The recording wasn't written: it holds {exc.kind}.")
    except OSError as exc:
        lines.append(f"  The recording couldn't be written: {exc.strerror or exc}")
    say(lines)


def grade_project(say, session, name):
    """Grade the project of ``session``, read from a file, against the task ``name``."""
    [task] = _chosen([name])
    found = grade(task, session, from_file=True)
    skipped = [f"  not checked: {c.name}: {c.detail}" for c in found.checks
               if c.passed is None and c.optional]
    say([f"{task.id}: {_graded(found)}", *_failures(found), *skipped])
    return 0 if found.passed else 1


def replay_files(say, paths):
    """Play each recording again and print its grade and what differs from it."""
    status, problems = 0, []
    for path in paths:
        try:
            made = recording.read(path)
            found, mismatches = recording.replay(made)
        except OSError as exc:
            problems.append(f"couldn't read {path}: {exc.strerror or exc}")
            continue
        except recording.RecordingError as exc:
            problems.append(f"{path}: {exc}")
            continue
        except ImportError:
            problems.append(f"{path}: {NO_FILES}")
            continue
        say([f"{path}: {made['task']}: {_graded(found)}", *_failures(found),
             *(f"  differs: {m}" for m in mismatches)])
        if mismatches or not found.passed:
            status = 1
    if problems:
        raise CannotRun("\n".join(problems))
    return status
