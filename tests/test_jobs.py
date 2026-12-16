"""Background jobs: flexus.core.jobs (progress and cancel) and flexus.app.jobs (runners)."""

import threading

import numpy as np
import pytest

from flexus.app import reports, templates
from flexus.app.jobs import InlineJobRunner, JobEvent, ThreadJobRunner
from flexus.core import jobs
from flexus.core.jobs import JobCancelled, Progress


def wait(handle, timeout=30.0):
    """Poll a handle until the job ends, and return how it ended."""
    done = threading.Event()
    for _ in range(int(timeout / 0.01)):
        events = handle.poll()
        if events:
            return events[-1]
        done.wait(0.01)
    raise AssertionError("the job didn't end")


# Jobs are module-level functions, so that submit can copy them by value.
def add(a, b):
    return a + b


def append_and_return(items):
    items.append("changed in the job")
    return items


def fail():
    raise ValueError("bad input")


gate = {}


def report_then_wait(key):
    jobs.update(0.5, "half way")
    gate[key].wait(30)
    return "finished"


def loop_until_cancelled():
    while True:
        jobs.check()
        threading.Event().wait(0.001)


def test_check_and_update_do_nothing_outside_a_job():
    jobs.check()
    jobs.update(0.5, "nobody is watching")


def test_running_sets_the_job_for_its_block_only():
    class Cancelled(Progress):
        def check(self):
            raise JobCancelled

    with jobs.running(Cancelled()):
        with pytest.raises(JobCancelled):
            jobs.check()
        with jobs.running(Progress()):
            jobs.check()  # the inner job isn't cancelled
        with pytest.raises(JobCancelled):
            jobs.check()
    jobs.check()


def test_a_cancel_is_not_an_ordinary_error():
    assert issubclass(JobCancelled, BaseException) and not issubclass(JobCancelled, Exception)


@pytest.mark.parametrize("runner", [InlineJobRunner(), ThreadJobRunner()], ids=["inline", "thread"])
def test_a_job_ends_once_with_its_result(runner):
    handle = runner.submit(add, 2, b=3)
    event = wait(handle)
    assert event == JobEvent("done", 5) and handle.finished
    assert handle.poll() == []


@pytest.mark.parametrize("runner", [InlineJobRunner(), ThreadJobRunner()], ids=["inline", "thread"])
def test_a_job_gets_copies_of_its_arguments(runner):
    items = ["mine"]
    event = wait(runner.submit(append_and_return, items))
    assert event.result == ["mine", "changed in the job"] and items == ["mine"]


@pytest.mark.parametrize("runner", [InlineJobRunner(), ThreadJobRunner()], ids=["inline", "thread"])
def test_a_failed_job_says_why_without_holding_its_frames(runner):
    event = wait(runner.submit(fail))
    assert event.kind == "failed" and isinstance(event.error, ValueError)
    assert str(event.error) == "bad input" and event.error.__traceback__ is None
    assert "Traceback" in event.details and "in fail" in event.details


@pytest.mark.parametrize("runner", [InlineJobRunner(), ThreadJobRunner()], ids=["inline", "thread"])
def test_jobs_must_be_copied_by_value(runner):
    with pytest.raises(TypeError, match="module-level function"):
        runner.submit(lambda: 1)
    with pytest.raises(TypeError, match="module-level function"):
        runner.submit(add, threading.Lock(), 1)


def test_a_thread_job_reports_progress_and_stops_when_cancelled():
    gate["progress"] = threading.Event()
    handle = ThreadJobRunner().submit(report_then_wait, "progress")
    for _ in range(3000):
        if handle.progress == (0.5, "half way"):
            break
        threading.Event().wait(0.01)
    assert handle.progress == (0.5, "half way") and handle.poll() == []
    handle.cancel()
    gate["progress"].set()  # it returns without reaching a check: still cancelled
    assert wait(handle).kind == "cancelled"

    handle = ThreadJobRunner().submit(loop_until_cancelled)
    handle.cancel()
    handle.cancel()  # asking twice is the same as once
    assert wait(handle) == JobEvent("cancelled")


class CancelAt(Progress):
    """A job's progress that cancels at its n-th check, noting the stage each check is in."""

    def __init__(self, n=None):
        self.n, self.checks, self.stage, self.stages = n, 0, "", []

    def update(self, fraction=None, message=""):
        self.stage = message

    def check(self):
        self.checks += 1
        self.stages.append(self.stage)
        if self.checks == self.n:
            raise JobCancelled


@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_an_analysis_can_be_cancelled_at_any_of_its_checks(name):
    project = templates.EXAMPLES[name]()
    counting = CancelAt()
    with jobs.running(counting):
        reports.analyze(project)
    # Every stage has checks: a cancel never waits for a whole stage of Python work.
    stages = set(counting.stages)
    assert {"Checking the model", "Static analysis: member forces and stresses"} <= stages
    total = counting.checks
    step = max(1, total // 20)
    for n in sorted({1, 2, total, *range(1, total, step)}):
        with jobs.running(CancelAt(n)), pytest.raises(JobCancelled):
            reports.analyze(project)


def numbers(results):
    """Every number of an analysis's results, for comparing them bit for bit."""
    out = [results.static.reaction_total, results.static.applied]
    out += [v for d in results.static.displacements.values() for v in d]
    out += [v for d in results.static.diagrams.values() for a in d.values() for v in a]
    if results.modal is not None:
        out += [results.modal.frequencies, *[s for m in results.modal.shapes for s in m.values()]]
    if results.buckling is not None:
        out += [results.buckling.factors,
                *[s for m in results.buckling.shapes for s in m.values()]]
    return np.concatenate([np.ravel(np.asarray(v, dtype=float)) for v in out])


@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_runners_give_the_results_a_direct_call_gives(name):
    project = templates.EXAMPLES[name]()
    direct = numbers(reports.analyze(project))
    for runner in (InlineJobRunner(), ThreadJobRunner()):
        event = wait(runner.submit(reports.analyze, project))
        assert event.kind == "done"
        assert np.array_equal(numbers(event.result), direct)
