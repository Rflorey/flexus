"""The project being edited, for any user interface: the project, the file it belongs to,
whether it has changes that aren't saved, and the results of its last analysis.

A front end keeps one ProjectSession and changes the project through it, so the rules that
tie these together live here rather than in a window: opening or starting a project leaves
nothing unsaved and no results, and an edit leaves the project unsaved and makes its results
out of date: they no longer match it, so they stop being the project's results, but the session
keeps them as stale results, for a front end to show greyed. The session also keeps the
history of the edits, so that undo() and redo() take the project, and the results solved for
it, back and forward. Dialogs, such as asking where to save, stay with the front end.
A front end subscribes to the session to hear of each change as an Event, so
that it shows the change whichever part of it made it.

edit() makes each edit on a copy of the project, which replaces the project only once the
edit is complete. So an edit of many steps is all or nothing, and the project it replaced
is never changed again: the history keeps it, as it was.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass, replace
from itertools import count
from pathlib import Path

import numpy as np

from ..core.model.project import Design, ProjectError
from ..io import native_json

#: How many edits the history keeps to undo, at most. Each keeps a copy of the project (copy_project
#: copies every member), so a large model keeps fewer: the history holds about HISTORY_ITEMS
#: nodes, members and loads in all, but at least HISTORY_LEAST edits. Measured: 100 edits of the
#: 20,000-member model took 506 MB, about 5 MB each, so it keeps 50, about 250 MB.
HISTORY = 100
HISTORY_LEAST = 10
HISTORY_ITEMS = 2_000_000

#: How much memory, in bytes, the results that only the history holds may take: those of the
#: states you could undo or redo to, not the ones of the project as it is (those are never dropped,
#: whatever they take). Each state keeps the results it was solved with, and they are far bigger
#: than a project: measured, static results take about 8.5 MB per 1,000 members, so the 50 states
#: the history keeps of a 20,000-member model could hold 8.5 GB after 50 rounds of edit and run.
#: Over the budget, the history lets go of the results object the oldest state holds (the past,
#: oldest first, then the future, nearest first, so the latest edit's go last), from every state
#: that holds it; undoing to such a state then shows its studies as not run. A results object's
#: size is the arrays reachable from it (results_size), measured once, when only the history
#: holds it.
RESULTS_BUDGET = 250 * 1024 * 1024
RESULTS_SAMPLE = 16


def history_limit(project):
    """How many edits the history keeps for a project the size of ``project``."""
    loads = sum(case.count for case in project.load_cases.values())
    size = len(project.nodes) + len(project.members) + loads + 1
    return max(HISTORY_LEAST, min(HISTORY, HISTORY_ITEMS // size))


def results_size(results):
    """About how many bytes the numpy arrays reachable from ``results`` take, each array once:
    through dataclass fields, dicts, lists, tuples and sets; anything else counts for nothing.
    A long collection (more than 4 x RESULTS_SAMPLE items, such as one entry per element) is
    measured by RESULTS_SAMPLE of its items, evenly spread, scaled to its length, so that the
    time this takes doesn't grow with the model: it is exact when the items are alike, as they
    are in results (one item many times is counted once)."""
    seen = set()

    def walk(item):
        if id(item) in seen:
            return 0
        seen.add(id(item))
        if isinstance(item, np.ndarray):
            return item.nbytes + (many(item.ravel().tolist()) if item.dtype == object else 0)
        if isinstance(item, dict):
            return many(list(item.values()))
        if isinstance(item, (list, tuple, set, frozenset)):
            return many(list(item))
        if is_dataclass(item) and not isinstance(item, type):
            return sum(walk(getattr(item, f.name, None)) for f in fields(item))
        if hasattr(item, "__dict__") and not isinstance(item, type):
            return sum(walk(value) for value in vars(item).values())
        return 0

    def many(items):
        n = len(items)
        if n <= 4 * RESULTS_SAMPLE:
            return sum(walk(item) for item in items)
        picked = [items[k * n // RESULTS_SAMPLE] for k in range(RESULTS_SAMPLE)]
        if len({id(item) for item in picked}) < len(picked):  # one item many times: each once
            return sum(walk(item) for item in {id(item): item for item in items}.values())
        return sum(walk(item) for item in picked) * n // RESULTS_SAMPLE

    return walk(results)


# A revision names one state of a project. They come from one counter for every session,
# so no two states share one, even in different projects.
_revisions = count(1)


@dataclass(frozen=True)
class Event:
    """A change to a session, for a front end to show. ``kind`` says what changed:

    - "loaded": load or open started on a project, with nothing unsaved and no results;
    - "edited": edit made an edit, or mark_changed recorded one, so the project is unsaved,
      and ``dropped_results`` says whether it had results, which no longer match it (they are
      out of date now: see ProjectSession.stale_of). ``label`` names an edit made with edit,
      and is "" for mark_changed. undo() and redo() also tell of an "edited" event, with
      ``step`` "undo" or "redo" (it is "edit" for the others), ``steps`` how many edits they
      took back or made again, ``label`` that of the first of them, ``model`` whether any
      changed the model, ``restored_studies`` the studies whose results are the project's again,
      and ``dropped_studies`` those that had results the step made out of date (or took away);
    - "saved": save or save_as wrote the project to its file. After save_as, that is a new
      file, and the project is named after it;
    - "results": set_results or accept_results kept the results of an analysis, or
      set_study_results or accept_study_results those of the study ``study``;
    - "case": choose_case made another load case the current one, which is no edit.

    ``dropped_studies`` says whose results an edit dropped: the ids of the studies that had
    some; ``edited_studies`` those the edit made out of date, whether they had results or not.
    """

    kind: str
    dropped_results: bool = False
    label: str = ""
    study: int | None = field(default=None, compare=False)
    dropped_studies: tuple = field(default=(), compare=False)
    all_studies: bool = field(default=False, compare=False)
    edited_studies: tuple = field(default=(), compare=False)
    model: bool = field(default=True, compare=False)
    step: str = field(default="edit", compare=False)
    steps: int = field(default=1, compare=False)
    restored_studies: tuple = field(default=(), compare=False)


@dataclass(frozen=True)
class _State:
    """One state of the session, as the history keeps it: the project, its revision, the
    label of the edit that made it and whether that changed the model, its results, each
    with the revision it was solved at, the whole analysis's (a pair, or None) and each
    study's ({study id: pair}), and the results that are out of date, in the same way."""

    project: object
    revision: int
    label: str
    model: bool
    results: tuple | None
    solved: dict
    stale_results: tuple | None
    stale: dict


def copy_project(project):
    """A copy of ``project`` that shares nothing the project's methods change in place, so
    that editing either one leaves the other as it was.

    Node coordinates and the directions a support holds are tuples, which can't change, nor can
    what is typed of a member's design, so the copy shares them. It copies every member, since
    renaming a node, section or material
    changes the members that use it in place. It copies the sections, materials, load cases,
    loads, combinations and settings too, rather than count on their being replaced whole: they
    are few, or small.
    Any other field, the title or one added to Project later, the copy shares with the
    project rather than drop it: then no edit loses a part of a project, and the tests find
    a shared part that could change.
    """
    copy = replace(project, nodes=dict(project.nodes),
                   sections=_copies(project.sections), materials=_copies(project.materials),
                   members=_copies(project.members), supports=dict(project.supports),
                   load_cases=_copies(project.load_cases),
                   combinations=_copies(project.combinations),
                   member_design=dict(project.member_design),
                   settings=replace(project.settings), studies=_copies(project.studies))
    for section in copy.sections.values():
        section.params = dict(section.params)
    for case in copy.load_cases.values():
        case.node_loads, case.member_loads = _copies(case.node_loads), _copies(case.member_loads)
    for combination in copy.combinations.values():
        combination.factors = dict(combination.factors)
    return copy


def _copies(items):
    """A dict of copies of the dataclass objects in ``items``, with the same keys. Copying an
    object's __dict__ takes a third of the time dataclasses.replace takes, which counts with
    20,000 members."""
    copies = {}
    for key, item in items.items():
        copy = object.__new__(type(item))
        copy.__dict__.update(item.__dict__)
        copies[key] = copy
    return copies


#: What a load case is called and how the combinations take it, beside the loads it holds.
CASE_SETTINGS = ("name", "kind", "category", "psi")


def _undesigned(project):
    """``project`` without what its members are designed to, which no analysis goes by: its
    design code and what is typed of members, the materials' strengths and how the sections are
    made."""
    return replace(project, design=Design(), member_design={},
                   materials={name: replace(material, grade="", strengths=())
                              for name, material in project.materials.items()},
                   sections={name: replace(section, made=None)
                             for name, section in project.sections.items()})


def _design(project):
    """What _undesigned leaves out."""
    return (project.design, project.member_design,
            {name: (material.grade, material.strengths)
             for name, material in project.materials.items()},
            {name: section.made for name, section in project.sections.items()})


def outdated_studies(before, after):
    """The ids of the studies whose results the edit that made the project ``before`` into
    ``after`` puts out of date, or None if it is every study's, as the edit changed the model.
    One that changed only the combinations, or load cases' own settings (CASE_SETTINGS), does
    so for the studies that apply other loads than before, and one that changed only what the
    members are designed to for none."""
    designed = _design(before) != _design(after)
    if designed:
        before, after = _undesigned(before), _undesigned(after)

    def settings(project):
        return {lid: {name: getattr(case, name) for name in CASE_SETTINGS}
                for lid, case in project.load_cases.items()}

    own = settings(before)
    if (not designed and before.combinations == after.combinations and own == settings(after)
            and before.generated_with == after.generated_with):
        return None
    cases = {lid: replace(case, **own.get(lid, {})) for lid, case in after.load_cases.items()}
    if before != replace(after, load_cases=cases, combinations=before.combinations,
                         generated_with=before.generated_with):
        return None

    def applied(project, loads):
        try:
            return project.load_sets(loads)
        except ProjectError:
            return []  # an envelope of combinations that there are none of

    return tuple(sid for sid, study in after.studies.items()
                 if applied(before, study.loads) != applied(after, study.loads))


class ProjectSession:
    """A project, its file and its latest results. Start one with a project, and the path
    it was opened from, if any."""

    def __init__(self, project, path=None):
        self._listeners = []
        self._past, self._future = [], []
        self._sizes = {}
        self.load(project, path)

    def subscribe(self, listener):
        """Call ``listener(event)`` with an Event after each change to the session from now
        on, once the change is complete. Returns a function that stops the calls.

        Listeners are called in the order they subscribed, on the thread that made the
        change. One that raises stops the event there, and the exception reaches the code
        that made the change, which stands."""
        self._listeners.append(listener)

        def unsubscribe():
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    def _emit(self, event):
        for listener in list(self._listeners):  # one may unsubscribe while it is called
            listener(event)

    @property
    def project(self):
        """The project being edited. Each edit replaces it with an edited copy, so read it
        afresh rather than keep it."""
        return self._project

    @property
    def path(self):
        """The file the project belongs to, or None if it hasn't been saved."""
        return self._path

    @property
    def revision(self):
        """A token naming the project's state. load, edit and mark_changed give it a new one,
        and no two states of any project share one; save and save_as keep it, although
        save_as renames the project. Compare it for equality, nothing else."""
        return self._revision

    @property
    def dirty(self):
        """Whether the project has changes that aren't saved."""
        return self._revision != self._saved

    @property
    def results(self):
        """The results of the last analysis of the project as it is, or None."""
        return None if self._results is None else self._results[0]

    def results_of(self, study):
        """The results of the last analysis of the study with id ``study``, as the project
        stands, or None. Results that an edit made out of date aren't these: see stale_of."""
        pair = self._solved.get(study)
        return None if pair is None else pair[0]

    @property
    def study_results(self):
        """The results of every study that has some, {study id: results}, as a copy."""
        return {study: pair[0] for study, pair in self._solved.items()}

    @property
    def stale_results(self):
        """The results of the last analysis of the project that an edit made out of date, as
        (results, the revision they were solved at), or None."""
        return self._stale_results

    def stale_of(self, study):
        """The results of the study ``study`` that an edit made out of date, as (results, the
        revision they were solved at), or None. A study has these or current results
        (results_of), never both: running the study replaces them."""
        return self._stale.get(study)

    @property
    def stale_study_results(self):
        """Every study's out of date results, {study id: (results, revision)}, as a copy."""
        return dict(self._stale)

    # ---- the history ---------------------------------------------------------------------
    @property
    def can_undo(self):
        return bool(self._past)

    @property
    def can_redo(self):
        return bool(self._future)

    @property
    def undo_label(self):
        """The label of the edit that undo() would take back, or None if there is none."""
        return self._label if self._past else None

    @property
    def redo_label(self):
        """The label of the edit that redo() would make again, or None if there is none."""
        return self._future[-1].label if self._future else None

    @property
    def undo_steps(self):
        """How many edits can be undone."""
        return len(self._past)

    @property
    def redo_steps(self):
        """How many edits can be redone."""
        return len(self._future)

    def steps_back_to(self, revision):
        """How many undos reach the state whose revision is ``revision``, or None if it isn't
        one of the states in the past (the state now isn't: it is 0 steps back). It is how a
        front end offers to undo the edits that made some results out of date."""
        for steps, state in enumerate(reversed(self._past), 1):
            if state.revision == revision:
                return steps
        return None

    def can_redo_to(self, revision):
        """Whether redo() can reach the state whose revision is ``revision``: one that was
        undone, with nothing edited since."""
        return any(state.revision == revision for state in self._future)

    def steps_back_to_results(self, study):
        """How many undos bring back the out of date results of the study ``study``, that is,
        reach the nearest state in the past whose results for it are the ones that are its stale
        results now, or None if there is none (or it has no stale results). Unlike
        steps_back_to, it takes no edits back that came between, such as a rename of another
        study, when a later edit made the results out of date."""
        stale = self._stale.get(study)
        if stale is None:
            return None
        for steps, state in enumerate(reversed(self._past), 1):
            pair = state.solved.get(study)
            if pair is not None and pair[0] is stale[0]:
                return steps
        return None

    def _state(self):
        """The state now, for the history. Its dicts are copies, as ours change."""
        return _State(self._project, self._revision, self._label, self._model, self._results,
                      dict(self._solved), self._stale_results, dict(self._stale))

    def _restore(self, state):
        chosen = self._project.current_case
        self._project, self._revision = state.project, state.revision
        if chosen in self._project.load_cases:  # choosing one is no edit, to undo
            self._project.current_case = chosen
        self._label, self._model = state.label, state.model
        self._results, self._stale_results = state.results, state.stale_results
        self._solved, self._stale = dict(state.solved), dict(state.stale)

    def _remember(self, state):
        self._past.append(state)
        del self._past[:-history_limit(state.project)]

    @staticmethod
    def _held(state):
        """The results objects a state holds."""
        for results in (state.results, state.stale_results):
            if results is not None:
                yield results[0]
        for pairs in (state.solved, state.stale):
            for pair in pairs.values():
                yield pair[0]

    def _size(self, results):
        entry = self._sizes.get(id(results))
        if entry is None:  # the entry keeps the object, so its id stays its own
            entry = self._sizes[id(results)] = (results, results_size(results))
        return entry[1]

    def _keep_to_the_budget(self):
        """Let go of results that only the history holds, the oldest first, until they are
        within RESULTS_BUDGET (see there). The project's own are never let go."""
        now = _State(self._project, self._revision, self._label, self._model, self._results,
                     self._solved, self._stale_results, self._stale)
        current = {id(r) for r in self._held(now)}
        # the past, the oldest first, then the future, the nearest first: the results of the
        # latest edit, which redo goes back to, go last
        order = [*self._past, *reversed(self._future)]
        history = {}  # id -> results, the oldest state's first
        for state in order:
            for results in self._held(state):
                if id(results) not in current:
                    history.setdefault(id(results), results)
        self._sizes = {key: entry for key, entry in self._sizes.items()
                       if key in current or key in history}
        total = sum(self._size(results) for results in history.values())
        if total <= RESULTS_BUDGET:
            return
        gone = set()
        for key, results in history.items():  # in the order of the states that hold them
            if total <= RESULTS_BUDGET:
                break
            gone.add(key)
            total -= self._size(results)
        for key in gone:
            self._sizes.pop(key, None)
        self._past = [self._without(state, gone) for state in self._past]
        self._future = [self._without(state, gone) for state in self._future]

    @staticmethod
    def _without(state, gone):
        """``state`` without the results whose ids are in ``gone``."""
        def pair(value):
            return value if value is None or id(value[0]) not in gone else None

        def pairs(values):
            return {key: value for key, value in values.items() if id(value[0]) not in gone}

        if not any(id(r) in gone for r in ProjectSession._held(state)):
            return state
        return replace(state, results=pair(state.results), stale_results=pair(state.stale_results),
                       solved=pairs(state.solved), stale=pairs(state.stale))

    def undo(self, steps=1):
        """Take back the last ``steps`` edits, in one event: the project, its revision (so
        that it is unsaved only if it differs from the file) and the results solved for it
        come back as they were. Raises ValueError if there aren't so many to undo (see
        can_undo and undo_steps). Returns the Event."""
        if not 1 <= steps <= len(self._past):
            raise ValueError(f"There are {len(self._past)} edits to undo, not {steps}.")
        now = self._state()
        went = [now, *(self._past[-i] for i in range(1, steps))]  # the edits undone
        target = self._past[-steps]
        del self._past[-steps:]
        # redo() goes forward through them, the nearest to the target first (the last)
        self._future.extend(went)
        return self._moved("undo", went, target, now)

    def redo(self, steps=1):
        """Make again the last ``steps`` edits that undo took back. See undo."""
        if not 1 <= steps <= len(self._future):
            raise ValueError(f"There are {len(self._future)} edits to redo, not {steps}.")
        now = self._state()
        went = [self._future[-i] for i in range(1, steps + 1)]  # the edits made again
        target = went[-1]
        del self._future[-steps:]
        for state in [now, *went[:-1]]:
            self._remember(state)
        return self._moved("redo", went, target, now)

    def _moved(self, step, went, target, before):
        self._restore(target)
        before_solved = before.solved
        restored = tuple(s for s, pair in target.solved.items()
                         if s not in before_solved or before_solved[s][0] is not pair[0])
        gone = tuple(s for s in before_solved if s not in target.solved)
        dropped = bool(gone) or (before.results is not None and target.results is None)
        event = Event("edited", dropped_results=dropped, label=went[0].label,
                      dropped_studies=gone, edited_studies=gone, model=any(s.model for s in went),
                      step=step, steps=len(went), restored_studies=restored)
        self._keep_to_the_budget()
        self._emit(event)
        return event

    def load(self, project, path=None):
        """Start on another project: one opened from ``path``, or a new one. Nothing is
        unsaved yet, and there are no results."""
        self._project = project
        self._path = Path(path) if path else None
        self._revision = self._saved = next(_revisions)
        self._results = self._stale_results = None
        self._solved, self._stale = {}, {}
        self._label, self._model = "", True
        self._past, self._future = [], []
        self._sizes = {}
        project.ensure_studies()
        self._emit(Event("loaded"))

    def open(self, path):
        """Open the project file at ``path``. If it can't be read (OSError) or isn't a usable
        project (ProjectError), that is raised and nothing changes."""
        self.load(native_json.load(path), path)

    def save(self):
        """Write the project to its file. Raises ValueError if it has no file yet (give it one
        with save_as), and OSError if writing fails."""
        self._write()
        self._emit(Event("saved"))

    def save_as(self, path):
        """Make ``path`` the project's file, name the project after it, and save it there.
        If writing fails (OSError), the project keeps its old file and name."""
        if not path or not Path(path).name:  # Path() and "." are folders, not files
            raise ValueError("save_as needs a file to save to.")
        old = self._path, self._project.title, self._saved
        self._path = Path(path)
        self._project.title = self._path.stem
        try:
            self._write()
        except BaseException:  # even if the file was written: it isn't the project's file
            self._path, self._project.title, self._saved = old
            raise
        # Only now: the project is the file's, whatever a listener does with the event. The
        # name is the project's in every state of the history, so undo keeps it.
        for state in (*self._past, *self._future):
            state.project.title = self._path.stem
        self._emit(Event("saved"))

    def _write(self):
        if self._path is None:
            raise ValueError("The project has no file yet. Save it with save_as.")
        native_json.save(self._project, self._path)
        self._saved = self._revision

    def edit(self, label, change, drops=None, model=True):
        """Make an edit to the project, all or nothing, and return what ``change`` returns.

        ``change(project)`` makes the edit on a copy of the project (copy_project), with as
        many of the project's methods as it needs. If it returns, the copy becomes the
        project, which is then unsaved and has no results, as after mark_changed. If it
        raises, as a project method does with ProjectError for an edit it refuses, the
        exception goes on to the caller and nothing changes. ``label`` names the edit, such
        as "Change the analysis settings", in the "edited" Event.

        ``drops`` says whose results the edit makes out of date: the ids of some studies, whose
        results go while the other studies' stay, as for an edit of one study's own settings.
        By default they are every study's, and the whole analysis's, unless the edit changed only
        the combinations or how they take the load cases, or what the members are designed to
        (outdated_studies).

        ``model`` says whether the edit changes the model (the "edited" Event's ``model``): not
        one that only adds, renames or deletes studies, so a front end needn't draw the model
        again.

        The project the copy replaces is never changed again: the history keeps it, so that
        undo() brings it back. The edit clears what redo() could make again. The results it
        makes out of date become stale results (stale_of), which later edits keep until a run
        of the study replaces them."""
        changed = copy_project(self._project)
        result = change(changed)
        if drops is None:
            drops = outdated_studies(self._project, changed)
        self._remember(self._state())
        self._future = []
        self._project = changed
        self._label, self._model = label, model
        dropped, gone = self._changed(drops)
        self._keep_to_the_budget()
        self._emit(Event("edited", dropped_results=dropped, label=label, dropped_studies=gone,
                         all_studies=drops is None, model=model,
                         edited_studies=tuple(drops or ())))
        return result

    def choose_case(self, lid):
        """Make load case ``lid`` the current one, which a new load goes into
        (Project.current_case). It is no edit: there is nothing to undo or to save, and the
        results stay. Edits, undo and redo keep it the current one while the project has it."""
        self._project.load_case(lid)
        if lid != self._project.current_case:
            self._project.current_case = lid
            self._emit(Event("case"))

    def mark_changed(self):
        """Record an edit made to the project in place: it is now unsaved, and its results
        no longer match it, so they are dropped, with the history, whose projects it changed.
        Returns whether there were results to drop."""
        self._past, self._future = [], []
        self._sizes = {}
        self._label, self._model = "", True
        dropped, gone = self._changed(None)
        self._stale_results, self._stale = None, {}
        self._emit(Event("edited", dropped_results=dropped, dropped_studies=gone,
                         all_studies=True))
        return dropped

    def _changed(self, drops):
        """Make the results out of date that ``drops`` says (every study's, and the whole
        analysis's, if it is None), and give the project a new revision. Returns whether any
        results went, and the ids of the studies whose results did."""
        stale = dict(self._stale)
        if drops is None:
            gone = tuple(self._solved)
            dropped = self._results is not None or bool(gone)
            if self._results is not None:
                self._stale_results, self._results = self._results, None
            stale.update(self._solved)
            self._solved = {}
        else:
            gone = tuple(s for s in drops if s in self._solved)
            dropped = bool(gone)
            solved = dict(self._solved)
            for study in gone:
                stale[study] = solved.pop(study)
            self._solved = solved
        # a deleted study's results are of no use
        self._stale = {s: pair for s, pair in stale.items() if s in self._project.studies}
        self._revision = next(_revisions)
        return dropped, gone

    def set_results(self, results):
        """Keep the results of an analysis of the project as it is now."""
        pair = self._results = (results, self._revision)
        self._stale_results = None
        for index in range(len(self._future) - 1, -1, -1):  # from the nearest
            state = self._future[index]
            if state.results is not None:
                break  # it has its own
            self._future[index] = replace(state, stale_results=pair)
        self._keep_to_the_budget()
        self._emit(Event("results"))

    def accept_results(self, results, revision):
        """Keep the results of an analysis of the project as it was at ``revision``, if it is
        still in that state, as for an analysis that ran while the project could change.
        Returns whether they were kept."""
        if revision != self._revision:
            return False
        self.set_results(results)
        return True

    def set_study_results(self, study, results):
        """Keep the results of an analysis of the study ``study`` of the project as it is now.
        The study's stale results, if it has some, are replaced."""
        pair = self._solved[study] = (results, self._revision)
        self._stale.pop(study, None)
        for index in range(len(self._future) - 1, -1, -1):  # from the nearest
            state = self._future[index]
            if study in state.solved:
                break  # it has its own
            if study in state.project.studies:
                self._future[index] = replace(state, stale={**state.stale, study: pair})
        self._keep_to_the_budget()
        self._emit(Event("results", study=study))

    def accept_study_results(self, study, results, revision):
        """Keep the results of an analysis of the study ``study`` of the project as it was at
        ``revision``, if it is still in that state and has the study. Returns whether they
        were kept."""
        if revision != self._revision or study not in self._project.studies:
            return False
        self.set_study_results(study, results)
        return True
