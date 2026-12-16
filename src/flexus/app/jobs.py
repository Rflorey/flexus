"""Running analyses in the background, with progress and cancel, for any user interface.

A front end submits a job, a function and its arguments, to a runner, and gets a handle
back. It polls the handle for how the job ended, reads its latest progress, and can
cancel it. ThreadJobRunner runs each job on a worker thread, so a window stays responsive;
InlineJobRunner runs it at once, for tests and scripts.

Rules for jobs, so that a runner that uses another process can follow without changes:

- A job is a module-level function in flexus.app or below, so it can't touch a window.
- It gets its arguments by value: submit copies them with a pickle round trip, so the job
  never shares the project the person is editing. It returns its result by value too.
- A handle holds no callbacks into the front end, which pulls what it needs with poll.
- Cancelling is cooperative: the job stops at its next flexus.core.jobs.check(). A sparse
  factorisation or eigensolve can't be stopped part-way, so a cancel waits for it.
- A front end runs one job at a time.
"""

from __future__ import annotations

import pickle
import threading
import traceback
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
            end = self._end = _failed(RuntimeError("The job stopped without saying how."))
        if end is None or self._told:
            return []
        self._told = True
        return [end]

    def _run(self, fn, args, kwargs, by_value=False):
        """Run the job and keep how it ended. Never raises."""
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
            end = _failed(exc)
        finally:
            self._end = end or _failed(RuntimeError("The job stopped without saying how."))


class ThreadJobRunner:
    """Runs each job on a worker thread of its own."""

    def submit(self, fn, /, *args, **kwargs):
        """Start ``fn(*args, **kwargs)`` on a worker thread, with copies of the arguments,
        and return its JobHandle. Raises TypeError if they can't be copied by value."""
        fn, args, kwargs = _copied((fn, args, kwargs), "submit")
        handle = JobHandle()
        handle._thread = threading.Thread(target=handle._run, args=(fn, args, kwargs),
                                          name=f"flexus job {fn.__name__}", daemon=True)
        handle._thread.start()
        return handle


class InlineJobRunner:
    """Runs each job at once, on the calling thread, and returns its handle finished. The
    arguments and the result are copied by value, as for a job in another process."""

    def submit(self, fn, /, *args, **kwargs):
        """Run ``fn(*args, **kwargs)`` now, with copies of the arguments, and return its
        JobHandle. Raises TypeError if they can't be copied by value."""
        fn, args, kwargs = _copied((fn, args, kwargs), "submit")
        handle = JobHandle()
        handle._run(fn, args, kwargs, by_value=True)
        return handle


def _copied(value, what="the job's result"):
    try:
        return pickle.loads(pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL))
    except Exception as exc:
        raise TypeError(f"{what} needs a module-level function and values that pickle, so "
                        f"they can be copied: {exc}") from None


def _failed(exc):
    details = "".join(traceback.format_exception(exc))
    seen, link = set(), exc
    while link is not None and id(link) not in seen:  # drop the frames: they hold the
        seen.add(id(link))                              # job's model and matrices
        link.__traceback__ = None
        link = link.__cause__ or link.__context__
    return JobEvent("failed", error=exc, details=details)
