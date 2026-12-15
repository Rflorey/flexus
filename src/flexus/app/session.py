"""The project being edited, for any user interface: the project, the file it belongs to,
whether it has changes that aren't saved, and the results of its last analysis.

A front end keeps one ProjectSession and changes the project through it, so the rules that
tie these together live here rather than in a window: opening or starting a project leaves
nothing unsaved and no results, and an edit leaves the project unsaved and drops its
results, which no longer match it. Dialogs, such as asking where to save, stay with the
front end.
"""

from __future__ import annotations

from itertools import count
from pathlib import Path

from ..io import native_json

# A revision names one state of a project. They come from one counter for every session,
# so no two states share one, even in different projects.
_revisions = count(1)


class ProjectSession:
    """A project, its file and its latest results. Start one with a project, and the path
    it was opened from, if any."""

    def __init__(self, project, path=None):
        self.load(project, path)

    @property
    def project(self):
        """The project being edited."""
        return self._project

    @property
    def path(self):
        """The file the project belongs to, or None if it hasn't been saved. Setting it
        changes only where save writes."""
        return self._path

    @path.setter
    def path(self, path):
        self._path = Path(path) if path else None

    @property
    def revision(self):
        """A token for the project's state, new after every change. Compare it for equality,
        nothing else."""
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
        self.path = path
        self._revision = self._saved = next(_revisions)
        self._results = None

    def open(self, path):
        """Open the project file at ``path``. If it can't be read (OSError) or isn't a usable
        project (ProjectError), that is raised and nothing changes."""
        self.load(native_json.load(path), path)

    def save(self):
        """Write the project to its file, raising OSError if that fails. A project that has
        never been saved has no file yet: give it one with save_as."""
        if self._path is None:
            raise ValueError("The project has no file yet. Save it with save_as.")
        native_json.save(self._project, self._path)
        self._saved = self._revision

    def save_as(self, path):
        """Make ``path`` the project's file, name the project after it, and save it there."""
        self.path = path
        self._project.title = self._path.stem
        self.save()

    def mark_changed(self):
        """Record an edit to the project: it is now unsaved, and its results no longer match
        it, so they are dropped. Returns whether there were results to drop."""
        dropped = self._results is not None
        self._revision = next(_revisions)
        self._results = None
        return dropped

    def mark_saved(self):
        """Treat the project as saved as it is, as when its changes are to be discarded."""
        self._saved = self._revision

    def set_results(self, results):
        """Keep the results of an analysis of the project as it is now."""
        self._results = results
