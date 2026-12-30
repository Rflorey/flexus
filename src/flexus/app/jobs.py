"""Running analyses in the background, with progress and cancel, for any user interface.

A front end submits a job, a function and its arguments, to a runner, and gets a handle
back. It polls the handle for how the job ended, reads its latest progress, and can
cancel it. ThreadJobRunner runs each job on a worker thread, so a window stays responsive;
InlineJobRunner runs it at once, for tests and scripts.

Rules for jobs, so that a runner that uses another process can follow:

- A job is a module-level function in flexus.app or below, so it can't touch a window.
- It takes everything it needs as arguments, by value: submit copies them with a pickle
  round trip, so the job never shares the project the person is editing. It returns its
  result by value too.
- A handle holds no callbacks into the front end, which pulls what it needs with poll.
- Cancelling is cooperative: the job stops at its next flexus.core.jobs.check(). A sparse
  factorisation or a dense eigensolve can't be stopped part-way, so a cancel waits for it.
- A front end runs one job at a time.

A failed job's error isn't copied, and some can't be (SciPy's ArpackNoConvergence, for
one): a runner that uses another process will have to send errors as text.

A script that starts thread jobs should let them end, or cancel them and wait, before it
exits: a thread still inside a solver can fail as Python shuts down.
"""

from __future__ import annotations

import functools
import pickle
import threading
import traceback
import weakref
from dataclasses import dataclass

from ..core import jobs
from ..core.jobs import JobCancelled

__all__ = ["InlineJobRunner", "JobEvent", "JobHandle", "ThreadJobRunner"]


@dataclass(frozen=True)
class JobEvent:
    """How a job ended: ``kind`` is "done", "failed" or "cancelled".

    A done job has its ``result``. A failed one has the ``error`` it raised, without its
    traceback (which would keep the job's model alive), and ``details``, the traceback as
    text.
    """

    kind: str
    result: object = None
    error: BaseException | None = None
    details: str = ""


class _Progress(jobs.Progress):
    """A job's latest progress, and whether it was asked to stop."""

    def __init__(self):
        self.latest = (None, "")
        self.stop = threading.Event()

    def update(self, fraction=None, message=""):
        self.latest = (fraction, message)

    def check(self):
        if self.stop.is_set():
            raise JobCancelled


class JobHandle:
    """A submitted job: poll it for how it ended, read its progress, or cancel it."""

    def __init__(self):
        self._progress = _Progress()
        self._end = None
        self._told = False
        self._thread = None

    @property
    def progress(self):
        """The job's latest (fraction, message). The fraction is None while unknown."""
        return self._progress.latest

    @property
    def finished(self):
        """Whether poll has returned how the job ended."""
        return self._told

    def cancel(self):
        """Ask the job to stop at its next safe point. Asking again does nothing."""
        self._progress.stop.set()

    def poll(self):
        """The job's events since the last poll: for now at most one, the JobEvent saying
        how it ended, which poll returns once."""
        end = self._end
        if end is None and self._thread is not None and not self._thread.is_alive():
            # The job keeps how it ended just before its thread stops, which may have been
            # since the read above: read it again before deciding that it said nothing.
            end = self._end
            if end is None:
                end = self._end = _failed(RuntimeError("The job stopped without saying how."))
        if end is None or self._told:
            return []
        self._told = True
        return [end]

    def _run(self, fn, args, kwargs, by_value=False, passes=()):
        """Run the job and keep how it ended. Raises only the ``passes`` exceptions."""
        end = None
        try:
            with jobs.running(self._progress):
                result = fn(*args, **kwargs)
            if self._progress.stop.is_set():  # it finished before it saw the cancel
                end = JobEvent("cancelled")
            else:
                end = JobEvent("done", _copied(result) if by_value else result)
        except JobCancelled:
            end = JobEvent("cancelled")
        except BaseException as exc:  # a bug in the job, or SystemExit inside it
            if isinstance(exc, passes):
                raise
            end = _failed(exc)
        finally:
            self._end = end or _failed(RuntimeError("The job stopped without saying how."))


class ThreadJobRunner:
    """Runs each job on a worker thread of its own."""

    def __init__(self):
        self._threads = weakref.WeakSet()  # the threads of this runner's jobs

    def busy(self):
        """Whether a job this runner started is still running, even one that has been
        cancelled or that poll has already said has ended."""
        return any(thread.is_alive() for thread in list(self._threads))

    def submit(self, fn, /, *args, **kwargs):
        """Start ``fn(*args, **kwargs)`` on a worker thread, with copies of the arguments,
        and return its JobHandle. Raises TypeError if they can't be copied by value."""
        fn, args, kwargs = _copied((fn, args, kwargs), "submit")
        handle = JobHandle()
        handle._thread = threading.Thread(target=handle._run, args=(fn, args, kwargs),
                                          name=f"flexus job {_name(fn)}", daemon=True)
        self._threads.add(handle._thread)
        handle._thread.start()
        return handle


class InlineJobRunner:
    """Runs each job at once, on the calling thread, and returns its handle finished. The
    arguments and the result are copied by value, as for a job in another process. Ctrl+C
    and SystemExit inside a job go on to the caller, as they would from a direct call."""

    def submit(self, fn, /, *args, **kwargs):
        """Run ``fn(*args, **kwargs)`` now, with copies of the arguments, and return its
        JobHandle. Raises TypeError if they can't be copied by value."""
        fn, args, kwargs = _copied((fn, args, kwargs), "submit")
        handle = JobHandle()
        handle._run(fn, args, kwargs, by_value=True, passes=(KeyboardInterrupt, SystemExit))
        return handle


def _copied(value, what="the job's result"):
    try:
        return pickle.loads(pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL))
    except Exception as exc:
        raise TypeError(f"{what} needs a module-level function and values that pickle, so "
                        f"they can be copied: {exc}") from None


def _name(fn):
    """What to call a job's thread: its function's name, or the type's for a callable
    object."""
    if isinstance(fn, functools.partial):
        fn = fn.func
    return getattr(fn, "__name__", None) or type(fn).__name__


def _failed(exc):
    details = "".join(traceback.format_exception(exc))
    seen, todo = set(), [exc]
    while todo:  # drop the frames of every linked exception: they hold the job's model
        link = todo.pop()
        if link is None or id(link) in seen:
            continue
        seen.add(id(link))
        link.__traceback__ = None
        todo += [link.__cause__, link.__context__]
        if isinstance(link, BaseExceptionGroup):
            todo += link.exceptions
    return JobEvent("failed", error=exc, details=details)
