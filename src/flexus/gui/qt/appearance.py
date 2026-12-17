"""Which look the app is in, and the choice behind it: one look the person picked, or Match
Windows, which shows one look while Windows is in light mode and another while it is in dark
mode (Daylight and Graphite at first), and changes as Windows does; and the 3D view's colour
scale for results and its background, each the look's own unless another is chosen.

Appearance keeps the choice in the app's QSettings, under appearance/, from one run to the
next, and says when the look changes (lookChanged), as the person chooses one or Windows
changes mode, and when the 3D view's colours do (viewChanged). A new install matches Windows.
Picking a look, on the View tab or in Settings ▸ Appearance, turns Match Windows off; turning
it on goes back to Windows' mode. Settings shows each change at once, as a preview, which
keeps nothing until OK; Cancel puts back the whole choice as it was. Windows' mode comes from
Qt (QStyleHints.colorScheme), which reads it from Windows and says when it changes; where Qt
can't tell, as under the tests' offscreen platform, it counts as light.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication

from .. import themes
from .look import Look

#: What the choice is kept under, in the app's settings.
KEYS = {"match": "appearance/match", "look": "appearance/look", "light": "appearance/light",
        "dark": "appearance/dark", "scale": "appearance/scale",
        "background": "appearance/background"}


@dataclass(frozen=True)
class Choice:
    """Everything Settings ▸ Appearance sets, as it stands: what Cancel puts back."""

    match: bool
    chosen: str | None  # the look picked; None while matching, when it shows nothing
    light: str  # the look Match Windows shows in light mode
    dark: str  # ... and in dark mode
    scale: str  # themes.THEME_DEFAULT or a key of themes.SCALES
    background: str  # themes.THEME_DEFAULT or a key of themes.BACKGROUNDS


def _flag(value, default):
    """A flag as QSettings gives it back: a bool, or from an ini file, "true" or "false"."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in ("true", "false"):
        return value.lower() == "true"
    return default


def _option(value, options):
    """A choice of the 3D view's kept in the settings, if it is one of ``options`` or the
    look's own; else the look's own. The settings may hold anything, if someone edited
    them."""
    return value if isinstance(value, str) and value in options else themes.THEME_DEFAULT


class Appearance(QObject):
    """The look the app shows, and the choice that gives it, kept in ``settings`` (a QSettings,
    or None to keep nothing). ``hints`` tells Windows' mode, QGuiApplication's style hints by
    default; the tests give a stand-in, with colorScheme() and colorSchemeChanged."""

    lookChanged = Signal(object)  # the Look now shown
    viewChanged = Signal()  # the 3D view's colour scale or background changed
    choiceChanged = Signal()  # the choice changed, whether or not what shows did

    def __init__(self, settings=None, hints=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.hints = QGuiApplication.styleHints() if hints is None else hints
        self.match = _flag(self._read("match"), True)
        self.chosen = self._name(self._read("look"), None, None)
        self.light = self._name(self._read("light"), themes.LIGHT, "light")
        self.dark = self._name(self._read("dark"), themes.DARK, "dark")
        self.scale = _option(self._read("scale"), themes.SCALES)
        self.background = _option(self._read("background"), themes.BACKGROUNDS)
        self._before = None  # the choice as a preview began, while one runs
        self._shown = self.look
        self._view = (self.scale, self.background)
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

    def choice(self):
        """The whole choice, as a Choice: no look picked while matching."""
        return Choice(self.match, None if self.match else self.chosen, self.light, self.dark,
                      self.scale, self.background)

    def view_colors(self):
        """The colours the 3D view draws in now, by the renderer's names
        (themes.view_colors)."""
        return themes.view_colors(themes.theme(self.name), self.scale, self.background)

    # ---- changing the choice ---------------------------------------------------------------
    def choose(self, name):
        """Show the look ``name``, whatever Windows' mode, so turning Match Windows off."""
        if name not in themes.NAMES:
            raise ValueError(f"no look {name!r}")
        self.match, self.chosen = False, name
        self._changed()

    def set_match(self, on, light=None, dark=None):
        """Turn Match Windows on or off, with the looks for light and dark mode if given. Off,
        the app keeps the look it shows, whatever looks are given for matching later. On, it
        shows Windows' mode's look (D4)."""
        if not on and self.match:
            self.chosen = self.name  # what shows stays: first, before the looks change
        if light is not None:
            self.light = self._name(light, self.light, "light")
        if dark is not None:
            self.dark = self._name(dark, self.dark, "dark")
        self.match = bool(on)
        self._changed()

    def set_scale(self, name):
        """Draw results in the colour scale ``name``: themes.THEME_DEFAULT, the look's own,
        or one of themes.SCALES."""
        if name != themes.THEME_DEFAULT and name not in themes.SCALES:
            raise ValueError(f"no colour scale {name!r}")
        self.scale = name
        self._changed()

    def set_background(self, name):
        """Draw the 3D view on the background ``name``: themes.THEME_DEFAULT, the look's own,
        or one of themes.BACKGROUNDS."""
        if name != themes.THEME_DEFAULT and name not in themes.BACKGROUNDS:
            raise ValueError(f"no background {name!r}")
        self.background = name
        self._changed()

    def reset(self):
        """Back to how a new install starts: matching Windows, with Daylight and Graphite,
        and the look's own colour scale and background."""
        self.match, self.chosen = True, None
        self.light, self.dark = themes.LIGHT, themes.DARK
        self.scale = self.background = themes.THEME_DEFAULT
        self._changed()

    def restore(self, choice):
        """Make ``choice``, a Choice, the choice, showing what it gives in Windows' mode now."""
        looks = {"light": choice.light, "dark": choice.dark}
        if choice.chosen is not None and choice.chosen not in themes.NAMES:
            raise ValueError(f"no look {choice.chosen!r}")
        for scheme, name in looks.items():
            if name not in themes.NAMES or themes.theme(name).scheme != scheme:
                raise ValueError(f"no {scheme} look {name!r}")
        if _option(choice.scale, themes.SCALES) != choice.scale:
            raise ValueError(f"no colour scale {choice.scale!r}")
        if _option(choice.background, themes.BACKGROUNDS) != choice.background:
            raise ValueError(f"no background {choice.background!r}")
        self.match, self.chosen = bool(choice.match), choice.chosen
        self.light, self.dark = choice.light, choice.dark
        self.scale, self.background = choice.scale, choice.background
        self._changed()

    # ---- the preview ----------------------------------------------------------------------
    @property
    def previewing(self):
        """Whether a preview runs: changes show, but are kept only once it ends, kept."""
        return self._before is not None

    def begin_preview(self):
        """Show each change from now on, as ever, but keep none in the settings until
        end_preview."""
        if self.previewing:
            raise RuntimeError("a preview of the appearance runs already")
        self._before = self.choice()

    def end_preview(self, keep):
        """End the preview: ``keep`` it, writing the choice to the settings if it differs from
        the one the preview began with; or not, putting that one back, which writes nothing."""
        if not self.previewing:
            raise RuntimeError("no preview of the appearance runs")
        before = self._before
        if keep:
            self._before = None
            if self.choice() != before and self.settings is not None:
                self._write()
            return
        try:
            self.restore(before)  # while the preview still runs, so nothing is written
        finally:
            self._before = None

    # ---- what follows a change ------------------------------------------------------------
    def _scheme_changed(self, *_):
        if self.match:
            self._changed(keep=False)

    def _write(self):
        choice = self.choice()
        for key in ("match", "light", "dark", "scale", "background"):
            self.settings.setValue(KEYS[key], getattr(choice, key))
        if choice.chosen is None:
            self.settings.remove(KEYS["look"])
        else:
            self.settings.setValue(KEYS["look"], choice.chosen)

    def _changed(self, keep=True):
        """Keep the choice, unless told not to, there are no settings, or a preview runs; then
        say what changed: the look shown, the 3D view's colours, and the choice, in that
        order."""
        if keep and self.settings is not None and not self.previewing:
            self._write()
        shown, view = self.look, (self.scale, self.background)
        if shown != self._shown:
            self._shown = shown
            self.lookChanged.emit(shown)
        if view != self._view:
            self._view = view
            self.viewChanged.emit()
        self.choiceChanged.emit()
