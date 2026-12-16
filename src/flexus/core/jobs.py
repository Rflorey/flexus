"""How a long computation reports how far it has got, and learns that it should stop.

Engine code calls check() at safe points, such as once per element in its Python loops,
and a front end's analysis code calls update() between stages. Outside a job both do
nothing, so the engines run as before from scripts and tests. A job runner
(flexus.app.jobs) runs each job inside running(progress) with a Progress of its own: then
check() raises JobCancelled once the job is cancelled, and update() tells whoever is
watching.

Cancelling is cooperative. A job stops at its next check(), so a sparse factorisation or
an eigensolve, which runs in compiled code, can't be stopped part-way. Whether a thread
started inside a job sees the job depends on the Python build: on the default ones each
thread starts with an empty context, and on free-threaded builds (or with
-X thread_inherit_context=1) it inherits the job's. Do only work that needn't be cancelled
in such a thread.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar


class JobCancelled(BaseException):
    """Raised by check() in a job that has been cancelled.

    It derives from BaseException, as asyncio's CancelledError does, so that code which
    handles errors with ``except Exception`` doesn't swallow a cancel and carry on.
    """


class Progress:
    """Where a job reports to, and learns whether it was cancelled. This one ignores
    reports and is never cancelled: job runners subclass it."""

    def update(self, fraction=None, message=""):
        """Report how far the job has got: ``fraction`` from 0 to 1, or None if that isn't
        known, and what it is doing now."""

    def check(self):
        """Raise JobCancelled if the job has been cancelled."""


_current = ContextVar("flexus_job", default=None)  # the Progress of the job running here


@contextmanager
def running(progress):
    """Report to ``progress``, and stop when it is cancelled, for the code run in this
    block on this thread."""
    token = _current.set(progress)
    try:
        yield progress
    finally:
        _current.reset(token)


def check():
    """Raise JobCancelled if the job running on this thread has been cancelled."""
    progress = _current.get()
    if progress is not None:
        progress.check()


def update(fraction=None, message=""):
    """Report progress to the job running on this thread, if there is one."""
    progress = _current.get()
    if progress is not None:
        progress.update(fraction, message)
