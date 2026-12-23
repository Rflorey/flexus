"""The three studies of a default project, run in step, as the one analysis used to run them
(before U7): a StudyRuns whose events happen to studies 1, 2 and 3 together, and which is
given one Results for all three. Tests of what each state says use it, so that they need not
say it three times; the tests of studies that run on their own say so."""

from flexus.app.studies import StudyRuns

IDS = (1, 2, 3)


class Together(StudyRuns):
    def _each(self, name, *args):
        """The event for each study, the clock and the wall read once between them."""
        cache = {}

        def once(key, real):
            def read():
                if key not in cache:
                    cache[key] = real()
                return cache[key]
            return read

        out = []
        for sid in IDS:
            run = self.of(sid)
            run.clock, run.wall = once("clock", self.clock), once("wall", self.wall)
            out.append(getattr(run, name)(*args))
        return out

    @property
    def error(self):
        return self.of(1).error

    @property
    def stopping_now(self):
        return self.of(1).stopping_now

    @property
    def ran(self):
        return self.of(1).ran

    @property
    def took(self):
        return self.of(1).took

    @property
    def state(self):
        return self.of(1).state

    def started(self):
        self._each("started")

    def stopping(self):
        self._each("stopping")

    def stopped(self):
        self._each("stopped")

    def finished(self, results):
        self._each("finished", results)

    def failed(self, error):
        self._each("failed", error)

    def progressed(self, message):
        return any(self._each("progressed", message))

    def edited(self, ids=None):
        super().edited(ids)

    def studies(self, project, results=None):
        project.ensure_studies()  # templates make projects as the session starts them
        return super().studies(project, None if results is None else dict.fromkeys(IDS, results))


#: The ids of a default project's studies, by kind.
ID_OF = {"static": 1, "modal": 2, "buckling": 3}


def with_ids(selection):
    """``selection`` with the study a test names by its kind named by its id, as Properties
    takes it: ("study", "modal") is ("study", 2), and a result row's key ("mode", "modal", 2)
    is ("mode", 2, 2)."""
    if selection is None:
        return None
    kind, key = selection
    if kind == "study" and key in ID_OF:
        return (kind, ID_OF[key])
    if kind == "result" and isinstance(key, tuple) and key[1] in ID_OF:
        return (kind, (key[0], ID_OF[key[1]], *key[2:]))
    return selection


def build(selection, project, results, studies, current="static", modes=None):
    """flexus.app.inspector.build, as the tests wrote it before a project kept studies:
    ``results`` is the one Results of the three studies of a default project (or None), and
    ``current`` the kind of the current one."""
    from flexus.app import inspector

    pair = None if results is None else dict.fromkeys(ID_OF.values(), results)
    return inspector.build(with_ids(selection), project, pair, studies, ID_OF[current], modes)
