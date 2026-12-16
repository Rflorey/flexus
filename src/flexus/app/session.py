"""The project being edited, for any user interface: the project, the file it belongs to,
whether it has changes that aren't saved, and the results of its last analysis.

A front end keeps one ProjectSession and changes the project through it, so the rules that
tie these together live here rather than in a window: opening or starting a project leaves
nothing unsaved and no results, and an edit leaves the project unsaved and drops its
results, which no longer match it. Dialogs, such as asking where to save, stay with the
front end. A front end subscribes to the session to hear of each change as an Event, so
that it shows the change whichever part of it made it.

edit() makes each edit on a copy of the project, which replaces the project only once the
edit is complete. So an edit of many steps is all or nothing, and the project it replaced
is never changed again: whatever keeps it, as undo will, keeps it as it was.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import count
from pathlib import Path

from ..io import native_json

# A revision names one state of a project. They come from one counter for every session,
# so no two states share one, even in different projects.
_revisions = count(1)


@dataclass(frozen=True)
class Event:
    """A change to a session, for a front end to show. ``kind`` says what changed:

    - "loaded": load or open started on a project, with nothing unsaved and no results;
    - "edited": edit made an edit, or mark_changed recorded one, so the project is unsaved,
      and ``dropped_results`` says whether it had results, which no longer match it.
      ``label`` names an edit made with edit, and is "" for mark_changed;
    - "saved": save or save_as wrote the project to its file. After save_as, that is a new
      file, and the project is named after it;
    - "results": set_results or accept_results kept the results of an analysis.
    """

    kind: str
    dropped_results: bool = False
    label: str = ""


def copy_project(project):
    """A copy of ``project`` that shares nothing the project's methods change in place, so
    that editing either one leaves the other as it was.

    Node coordinates and the directions a support holds are tuples, which can't change, so
    the copy shares them. It copies every member, since renaming a node, section or material
    changes the members that use it in place. It copies the sections, materials, loads and
    settings too, rather than count on their being replaced whole: they are few, or small.
    Any other field, the title or one added to Project later, the copy shares with the
    project rather than drop it: then no edit loses a part of a project, and the tests find
    a shared part that could change.
    """
    copy = replace(project, nodes=dict(project.nodes),
                   sections=_copies(project.sections), materials=_copies(project.materials),
                   members=_copies(project.members), supports=dict(project.supports),
                   node_loads=_copies(project.node_loads),
                   member_loads=_copies(project.member_loads),
                   settings=replace(project.settings))
    for section in copy.sections.values():
        section.params = dict(section.params)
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


class ProjectSession:
    """A project, its file and its latest results. Start one with a project, and the path
    it was opened from, if any."""

    def __init__(self, project, path=None):
        self._listeners = []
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
        return self._results

    def load(self, project, path=None):
        """Start on another project: one opened from ``path``, or a new one. Nothing is
        unsaved yet, and there are no results."""
        self._project = project
        self._path = Path(path) if path else None
        self._revision = self._saved = next(_revisions)
        self._results = None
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
        # Only now: the project is the file's, whatever a listener does with the event.
        self._emit(Event("saved"))

    def _write(self):
        if self._path is None:
            raise ValueError("The project has no file yet. Save it with save_as.")
        native_json.save(self._project, self._path)
        self._saved = self._revision

    def edit(self, label, change):
        """Make an edit to the project, all or nothing, and return what ``change`` returns.

        ``change(project)`` makes the edit on a copy of the project (copy_project), with as
        many of the project's methods as it needs. If it returns, the copy becomes the
        project, which is then unsaved and has no results, as after mark_changed. If it
        raises, as a project method does with ProjectError for an edit it refuses, the
        exception goes on to the caller and nothing changes. ``label`` names the edit, such
        as "Change the analysis settings", in the "edited" Event.

        The project the copy replaces is never changed again, so whatever keeps it, as undo
        will, keeps it as it was."""
        changed = copy_project(self._project)
        result = change(changed)
        self._project = changed
        self._changed(label)
        return result

    def mark_changed(self):
        """Record an edit made to the project in place: it is now unsaved, and its results
        no longer match it, so they are dropped. Returns whether there were results to
        drop."""
        return self._changed()

    def _changed(self, label=""):
        dropped = self._results is not None
        self._revision = next(_revisions)
        self._results = None
        self._emit(Event("edited", dropped_results=dropped, label=label))
        return dropped

    def set_results(self, results):
        """Keep the results of an analysis of the project as it is now."""
        self._results = results
        self._emit(Event("results"))

    def accept_results(self, results, revision):
        """Keep the results of an analysis of the project as it was at ``revision``, if it is
        still in that state, as for an analysis that ran while the project could change.
        Returns whether they were kept."""
        if revision != self._revision:
            return False
        self._results = results
        self._emit(Event("results"))
        return True
