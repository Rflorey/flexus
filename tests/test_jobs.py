"""Background jobs: flexus.core.jobs (progress and cancel) and flexus.app.jobs (runners)."""

import functools
import gc
import sys
import threading
import weakref
from collections import Counter

import numpy as np
import pytest

from flexus.app import reports, templates
from flexus.app.jobs import InlineJobRunner, JobEvent, JobHandle, ThreadJobRunner
from flexus.core import jobs
from flexus.core.jobs import JobCancelled, Progress


def wait(handle, timeout=30.0):
    """Poll a handle until the job ends, and return how it ended. A thread job's thread has
    stopped too by then, so later tests that look for job threads don't find it."""
    done = threading.Event()
    for _ in range(int(timeout / 0.01)):
        events = handle.poll()
        if events:
            if handle._thread is not None:
                handle._thread.join(timeout)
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


release = threading.Event()  # lets go of the jobs below that wait for it


def wait_for_release():
    release.wait(30)


def wait_for_release_then_check():
    release.wait(30)
    jobs.check()


SHARED = ["the job's", "result"]


def shared_result():
    return SHARED


class Adder:
    """A callable object, as a job."""

    def __init__(self, n):
        self.n = n

    def __call__(self, x):
        return self.n + x


class Big:
    """What a failing job's frame holds, to see whether its failure lets go of it."""


held = []


def fail_from_another_while_handling():
    big = Big()
    held.append(weakref.ref(big))
    try:
        raise RuntimeError("its cause")
    except RuntimeError as exc:
        cause = exc  # raised, so its traceback holds this frame too
    try:
        raise KeyError("first")
    except KeyError:
        raise ValueError("second") from cause  # its context is the KeyError


def fail_in_a_group():
    big = Big()
    held.append(weakref.ref(big))
    errors = []
    try:
        raise ValueError("inside the group")
    except ValueError as exc:
        errors.append(exc)
    raise ExceptionGroup("several", errors)


def interrupt():
    raise KeyboardInterrupt


def leave():
    raise SystemExit(3)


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
    with pytest.raises(ValueError), jobs.running(Cancelled()):
        raise ValueError
    jobs.check()  # a block that raised has ended its job too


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


@pytest.mark.parametrize("job", [fail_from_another_while_handling, fail_in_a_group])
@pytest.mark.parametrize("runner", [InlineJobRunner(), ThreadJobRunner()], ids=["inline", "thread"])
def test_a_failed_job_lets_go_of_every_linked_exception(runner, job):
    event = wait(runner.submit(job))
    assert event.kind == "failed"
    gc.collect()
    assert held[-1]() is None, "a linked exception's traceback still holds the job's frame"


def test_the_end_a_job_keeps_as_its_thread_stops_is_not_lost():
    # poll reads the end, then asks whether the thread is alive: a job that ends in
    # between must still be reported as it ended, not as a thread that died without a word.
    handle = JobHandle()
    done = JobEvent("done", 42)

    class StopsWhenAsked:
        def is_alive(self):
            handle._end = done
            return False

    handle._thread = StopsWhenAsked()
    assert handle.poll() == [done] and handle.poll() == []


def test_a_thread_that_died_without_an_end_is_reported_as_failed():
    handle = JobHandle()
    handle._thread = threading.Thread(target=lambda: None)
    handle._thread.start()
    handle._thread.join()
    [event] = handle.poll()
    assert event.kind == "failed" and "without saying how" in str(event.error)
    assert handle.poll() == []


def test_finished_means_poll_has_said_how_the_job_ended():
    handle = InlineJobRunner().submit(add, 1, 2)
    assert not handle.finished  # it has ended, but no one has been told
    handle.poll()
    assert handle.finished


def test_the_inline_runner_copies_the_result():
    event = wait(InlineJobRunner().submit(shared_result))
    assert event.result == SHARED and event.result is not SHARED


@pytest.mark.parametrize("runner", [InlineJobRunner(), ThreadJobRunner()], ids=["inline", "thread"])
def test_a_job_can_be_a_partial_or_a_callable_object(runner):
    assert wait(runner.submit(functools.partial(add, 1), 2)) == JobEvent("done", 3)
    assert wait(runner.submit(Adder(5), 3)) == JobEvent("done", 8)


@pytest.mark.parametrize("job, error", [(interrupt, KeyboardInterrupt), (leave, SystemExit)])
def test_ctrl_c_and_exit_go_on_from_an_inline_job(job, error):
    with pytest.raises(error):
        InlineJobRunner().submit(job)


@pytest.mark.parametrize("job, error", [(interrupt, KeyboardInterrupt), (leave, SystemExit)])
def test_a_thread_job_reports_ctrl_c_and_exit_as_failures(job, error):
    event = wait(ThreadJobRunner().submit(job))
    assert event.kind == "failed" and isinstance(event.error, error)


def test_thread_jobs_run_on_daemon_threads_named_for_them():
    # A daemon thread doesn't keep a script running, and the name says what it is doing.
    release.clear()
    runner = ThreadJobRunner()
    handle = runner.submit(wait_for_release)
    try:
        found = [t for t in threading.enumerate() if t.name == "flexus job wait_for_release"]
        assert len(found) == 1 and found[0].daemon
        assert runner.busy() and not ThreadJobRunner().busy()
    finally:
        release.set()
    assert wait(handle) == JobEvent("done") and not runner.busy()


def test_a_cancelled_thread_job_leaves_other_threads_alone():
    release.clear()
    handle = ThreadJobRunner().submit(wait_for_release_then_check)
    try:
        handle.cancel()
        jobs.check()  # this thread runs no job, so the cancel isn't for it
        jobs.update(0.5, "elsewhere")
        assert handle.progress == (None, "")
    finally:
        release.set()
    assert wait(handle) == JobEvent("cancelled")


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


@pytest.mark.parametrize("name", list(templates.FIRST_EXAMPLES))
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


class Where(Progress):
    """Notes where each check is made, and each stage an analysis reports."""

    def __init__(self):
        self.places, self.stages = set(), []

    def update(self, fraction=None, message=""):
        self.stages.append(message)

    def check(self):
        caller = sys._getframe(2)  # this method, then core.jobs.check, then the safe point
        self.places.add((f"{caller.f_globals['__name__']}.{caller.f_code.co_name}",
                         caller.f_lineno))


# How many checks each function makes, counting each line once: the Python loops over
# members, elements or nodes that take time on a large model, the steps between the model's
# checks, and the step before each solver, which can't be stopped part-way. (On a 20,000
# member frame no other stretch of Python work goes 0.1 s without a check.) A change here
# should be deliberate.
SAFE_POINTS = {
    "flexus.fea.mesh._build": 1, "flexus.fea.mesh.build_mesh": 2,
    "flexus.fea.mesh.add_loads": 2,
    "flexus.fea.checks.check_pinned_joints": 1, "flexus.fea.checks.check_stable": 1,
    "flexus.fea.assembly.assemble": 1, "flexus.fea.assembly.assemble_blocks": 1,
    "flexus.fea.assembly.load_vector": 1, "flexus.fea.assembly.assemble_geometric": 1,
    "flexus.fea.analyses.static.solve_static": 1, "flexus.fea.analyses.modal.solve_modal": 1,
    "flexus.fea.analyses.buckling.solve_buckling": 1, "flexus.fea.analyses.buckling._modes": 1,
    "flexus.app.reports.solve_static": 1,
}


def test_every_stage_of_an_analysis_can_stop_and_says_what_it_is_doing():
    where = Where()
    with jobs.running(where):
        reports.analyze(templates.space_frame())
    assert Counter(name for name, _ in where.places) == SAFE_POINTS
    assert where.stages == ["Checking the model", "Static analysis: solving",
                            "Static analysis: member forces and stresses",
                            "Natural frequencies: solving", "Buckling: solving"]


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


@pytest.mark.parametrize("name", list(templates.FIRST_EXAMPLES))
def test_runners_give_the_results_a_direct_call_gives(name):
    project = templates.EXAMPLES[name]()
    direct = numbers(reports.analyze(project))
    for runner in (InlineJobRunner(), ThreadJobRunner()):
        event = wait(runner.submit(reports.analyze, project))
        assert event.kind == "done"
        assert np.array_equal(numbers(event.result), direct)
