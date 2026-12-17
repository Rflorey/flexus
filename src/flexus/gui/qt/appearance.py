"""Which look the app is in, and the choice behind it: one look the person picked, or Match
Windows, which shows one look while Windows is in light mode and another while it is in dark
mode (Daylight and Graphite at first), and changes as Windows does.

Appearance keeps the choice in the app's QSettings, under appearance/, from one run to the
next, and says when the look changes (lookChanged), as the person chooses one or Windows
changes mode. A new install matches Windows. Picking a look on the View tab turns Match
Windows off; turning it on goes back to Windows' mode. Windows' mode comes from
Qt (QStyleHints.colorScheme), which reads it from Windows and says when it changes; where Qt
can't tell, as under the tests' offscreen platform, it counts as light.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication

from .. import themes
from .look import Look

#: What the choice is kept under, in the app's settings.
KEYS = {"match": "appearance/match", "look": "appearance/look",
        "light": "appearance/light", "dark": "appearance/dark"}


def _flag(value, default):
    """A flag as QSettings gives it back: a bool, or from an ini file, "true" or "false"."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ("true", "false"):
        return value.lower() == "true"
    return default


class Appearance(QObject):
    """The look the app shows, and the choice that gives it, kept in ``settings`` (a QSettings,
    or None to keep nothing). ``hints`` tells Windows' mode, QGuiApplication's style hints by
    default; the tests give a stand-in, with colorScheme() and colorSchemeChanged."""

    lookChanged = Signal(object)  # the Look now shown
    choiceChanged = Signal()  # the choice changed, whether or not the look shown did

    def __init__(self, settings=None, hints=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.hints = QGuiApplication.styleHints() if hints is None else hints
        self.match = _flag(self._read("match"), True)
        self.chosen = self._name(self._read("look"), themes.LIGHT, None)
        self.light = self._name(self._read("light"), themes.LIGHT, "light")
        self.dark = self._name(self._read("dark"), themes.DARK, "dark")
        self._shown = self.look
        self.hints.colorSchemeChanged.connect(self._scheme_changed)

    def _read(self, key):
        return None if self.settings is None else self.settings.value(KEYS[key])

    def _name(self, value, default, scheme):
        """A look's name kept in the settings, if it is one, of ``scheme`` if given; else
        ``default``. The settings may hold anything, if someone edited them."""
        if isinstance(value, str) and value in themes.NAMES:
            if scheme is None or themes.theme(value).scheme == scheme:
                return value
        return default

    def scheme(self):
        """Windows' mode, "light" or "dark", as Qt tells it: light where it can't."""
        return "dark" if self.hints.colorScheme() == Qt.ColorScheme.Dark else "light"

    @property
    def name(self):
        """The name of the look shown."""
        if self.match:
            return themes.for_scheme(self.scheme(), self.light, self.dark).name
        return self.chosen or themes.LIGHT

    @property
    def look(self):
        """The Look shown."""
        return Look(self.name)

    def choose(self, name):
        """Show the look ``name``, whatever Windows' mode, so turning Match Windows off."""
        if name not in themes.NAMES:
            raise ValueError(f"no look {name!r}")
        self.match, self.chosen = False, name
        self._changed()

    def set_match(self, on, light=None, dark=None):
        """Turn Match Windows on or off, with the looks for light and dark mode if given. Off,
        the app keeps the look it shows, whatever looks are given for matching later."""
        if not on and self.match:
            self.chosen = self.name  # what shows stays: first, before the looks change
        if light is not None:
            self.light = self._name(light, self.light, "light")
        if dark is not None:
            self.dark = self._name(dark, self.dark, "dark")
        self.match = bool(on)
        self._changed()

    def reset(self):
        """Back to how a new install starts: matching Windows, with Daylight and Graphite."""
        self.match, self.chosen = True, None
        self.light, self.dark = themes.LIGHT, themes.DARK
        self._changed()

    def _scheme_changed(self, *_):
        if self.match:
            self._changed(keep=False)

    def _changed(self, keep=True):
        if keep and self.settings is not None:
            self.settings.setValue(KEYS["match"], self.match)
            self.settings.setValue(KEYS["light"], self.light)
            self.settings.setValue(KEYS["dark"], self.dark)
            if self.chosen is None:
                self.settings.remove(KEYS["look"])
            else:
                self.settings.setValue(KEYS["look"], self.chosen)
        shown = self.look
        if shown != self._shown:
            self._shown = shown
            self.lookChanged.emit(shown)
        self.choiceChanged.emit()
