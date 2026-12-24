"""The units new projects start in, kept in the app's QSettings under units/new from one run to
the next, and what Settings ▸ Units works on while it is open: a draft of them, which OK keeps
and Cancel drops, and the open project's units, which Use for this project changes at once
and Cancel puts back. A project's own units belong to the project (flexus.core.model.project),
and are saved in its file; these are only where a new one begins.
"""

from __future__ import annotations

import json

from PySide6.QtCore import QObject, Signal

from ...core import units

KEY = "units/new"


class UnitsChoice(QObject):
    """The units for new projects, ``new``, kept in ``settings`` (a QSettings, or None to keep
    nothing). While the Settings dialog is open (``begin``), ``draft`` holds what its Units page
    shows, and ``base`` the system a Custom set started from."""

    changed = Signal()

    def __init__(self, settings=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.new = self._read()
        self.draft = self.new
        self.base = units.DEFAULT.name
        self.opened = None  # the project's units as Settings opened: Cancel puts them back
        self.use_project = None  # the window's: makes a Units the project's
        self.project = None  # the window's: () -> (title, Units)
        self.applied = False

    def _read(self):
        value = None if self.settings is None else self.settings.value(KEY)
        try:
            return units.Units.from_json(json.loads(value)) if isinstance(value, str) \
                else units.DEFAULT
        except (ValueError, TypeError):
            return units.DEFAULT  # the settings may hold anything, if someone edited them

    # ---- while Settings is open ------------------------------------------------------------
    def begin(self):
        self.draft = self.new
        self.base = self.new.system or units.DEFAULT.name
        self.opened = None if self.project is None else self.project()[1]
        self.applied = False
        self.changed.emit()

    def pick(self, name):
        """A card was chosen: the draft is that system."""
        self.draft, self.base, = units.SYSTEMS[name], name
        self.changed.emit()

    def set_unit(self, quantity, label):
        """A row's unit was changed: the draft may be Custom now, based on the system it was."""
        before = self.draft
        if before.system:
            self.base = before.system
        self.draft = before.with_unit(quantity, label)
        if self.draft.system:
            self.base = self.draft.system
        self.changed.emit()

    def reset(self):
        self.draft, self.base = units.DEFAULT, units.DEFAULT.name
        self.changed.emit()

    def project_words(self):
        """(the open project's title, its units' name), or None with no window to say."""
        if self.project is None:
            return None
        title, shown = self.project()
        return title, shown.name

    @property
    def project_is_draft(self):
        return self.project is not None and self.project()[1] == self.draft

    def apply_to_project(self):
        """Use for this project: the open project takes the draft, as an edit."""
        if self.use_project is not None and self.use_project(self.draft):
            self.applied = True
        self.changed.emit()

    def accept(self):
        """OK: the draft is what new projects start in."""
        self.new = self.draft
        if self.settings is not None:
            self.settings.setValue(KEY, json.dumps(self.new.to_json()))
        self.changed.emit()

    def cancel(self):
        """Cancel: drop the draft, and put the project's units back if the page changed them."""
        if (self.applied and self.opened is not None and self.use_project is not None
                and self.project is not None and self.project()[1] != self.opened):
            self.use_project(self.opened)
        self.draft, self.applied = self.new, False
        self.changed.emit()
