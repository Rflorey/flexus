"""Runners of the window's analyses for its tests: jobs that make progress, and end, only when
the test says so, as the Tk tests' runner does."""


class ManualHandle:
    """A job that makes progress, and ends, when the test says so."""

    def __init__(self):
        self.progress = (None, "")
        self.ended = []
        self.cancelled = False
        self.finished = False

    def poll(self):
        events, self.ended = self.ended, []
        self.finished = self.finished or bool(events)
        return events

    def cancel(self):
        self.cancelled = True


class ManualRunner:
    """Takes jobs, and leaves the test to end them."""

    def __init__(self):
        self.jobs = []

    def submit(self, fn, /, *args, **kwargs):
        handle = ManualHandle()
        self.jobs.append((handle, fn, args))
        return handle
