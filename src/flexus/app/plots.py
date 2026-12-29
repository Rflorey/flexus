"""What the bottom panel's Plot tab shows, for any front end: the force along one member of a
static study in two stacked panels sharing x, or a modal or buckling study's frequencies or load
factors against their mode numbers, as plain numbers with their words, axes and the value read at
a place along them. Nothing here draws, and nothing imports Qt or matplotlib.

Every number of a member's force goes through diagrams.shown, the one function that gives the
screen its signs (sagging positive for a moment, drawn on the tension side), so the plot and the
3D view's diagrams never differ.

An envelope of load combinations has two curves in each panel, the largest and the smallest value
at each point, and the combination that each comes from is said with it: of the largest and the
smallest along the member, which the top panel marks, and of both at a place read.
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, replace

import numpy as np

from ..core import units
from . import diagrams
from . import studies as runs
from . import views as rules
from .results import Extremes

__all__ = ["COMPANION", "MemberPlot", "ModePlot", "Nothing", "Panel", "NO_MEMBER", "NO_RESULTS",
           "LABELS", "axis_limit", "csv_text", "force_for", "member_plot", "mode_plot", "plot_for",
           "tick_step"]

#: What the plot says where there is nothing to plot, and what to do about it.
NO_MEMBER = "Select a member to plot the forces along it."
NO_RESULTS = "Run the study to plot its results."
#: The force a member plot shows when the 3D view isn't showing one.
DEFAULT_FORCE = "My"
#: The force whose strip stands under each force's panel: a moment with the shear that is its
#: slope, and the other way round. N and T have none.
COMPANION = {"My": "Vz", "Vz": "My", "Mz": "Vy", "Vy": "Mz"}
#: A value this small next to the member's largest of its panel is round-off: 0.
ROUND_OFF = 1e-8
#: The steps an axis' ticks go in, as multiples of a power of ten, smallest first.
STEPS = (1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0)
#: The head room over its largest value a panel's axis keeps: its end is at least this far on. An
#: envelope's largest is labelled beside it where there is no room over it, so it keeps less.
HEADROOM, ENVELOPE_HEADROOM = 1.1, 1.05


#: How a panel names its force at its corner: the letter or words, then the letter set below
#: the line, as the Diagrams mockup's "M_y (kN·m)" and "Shear V_z (kN)".
LABELS = {"N": ("N", ""), "Vy": ("Shear V", "y"), "Vz": ("Shear V", "z"), "T": ("T", ""),
          "My": ("M", "y"), "Mz": ("M", "z")}


#: What the title line of a plot of results that are out of date says in place of its span, as
#: Properties says it of the results it lists.
STALE_NOTE = runs.STALE_NOTE


@dataclass(frozen=True)
class Nothing:
    """A plot with nothing to show, and ``text``, the line that says what to do."""

    text: str
    kind: str = "nothing"
    identity = None


@dataclass(frozen=True, eq=False)
class Panel:
    """One panel of a member plot: ``force`` (a diagrams.Force), its ``values`` as shown, in
    display units, at the plot's stations, and the axis: ``limit``, the value at either end
    (the panel runs from -limit to +limit), ``fill`` for the top panel's filled area, ``side``
    the way a positive value is drawn, -1 down (a moment, on its tension side) or +1 up. Of an
    envelope ``extremes`` are the largest and the smallest at the stations, as shown, and
    ``values`` the largest."""

    force: diagrams.Force
    values: np.ndarray
    limit: float
    fill: bool
    side: int
    extremes: Extremes | None = None

    @property
    def unit(self):
        return self.force.unit

    @property
    def curves(self):
        """The values of each of its curves: one, or an envelope's largest and smallest."""
        return (self.values,) if self.extremes is None else (self.extremes.high,
                                                             self.extremes.low)

    @property
    def zero(self):
        """Whether the force is nothing at every station: its axis has no numbers then."""
        return not any(np.any(values) for values in self.curves)

    @property
    def name(self):
        """What a screen reader and the CSV call it: "Bending moment My"."""
        return self.force.name

    @property
    def label(self):
        """(base, sub, unit) of how the panel names its force at its corner."""
        base, sub = LABELS[self.force.key]
        return base, sub, self.force.unit

    def at(self, x, stations):
        """The value at ``x`` (the length unit shown) along the member, between stations as
        the diagram is straight."""
        return float(np.interp(x, stations, self.values))

    def both_at(self, x, stations):
        """An envelope's largest and smallest value at ``x``, each with the place of the
        combination that gives it at the station nearest: ((value, place), (value, place))."""
        found, nearest = self.extremes, int(np.abs(stations - x).argmin())
        return tuple((float(np.interp(x, stations, values)), int(by[nearest])) for values, by in (
            (found.high, found.high_by), (found.low, found.low_by)))


@dataclass(frozen=True, eq=False)
class MemberPlot:
    """The forces along one member: ``member``, its ``length`` and ``x`` stations (in the
    length unit shown, ``length_unit``), and the
    ``top`` panel and, for a force with a companion, the ``strip`` under it. ``peak`` is the
    station the playhead starts at; under an envelope, whose ``combinations`` are named, there
    is no playhead until it is moved there, and the ``marks`` stand on the top panel instead.
    ``loads`` is the name of the loads they are of, or "" for all of the project's together."""

    member: object
    length: float
    x: np.ndarray
    top: Panel
    strip: Panel | None
    kind: str = "member"
    length_unit: str = "m"
    #: Whether the numbers are of results that an edit made out of date (drawn greyed, with
    #: STALE_NOTE in the title line).
    stale: bool = False
    loads: str = ""
    combinations: tuple = ()

    @property
    def identity(self):
        """What makes this plot the same as another, so a window that works it out again after
        every change can leave the one it shows alone: the member, the force, the loads and the
        numbers, with the combinations that give an envelope's."""
        arrays = [values for panel in self.panels for values in panel.curves]
        for panel in self.panels if self.combinations else ():
            arrays += [panel.extremes.high_by, panel.extremes.low_by]
        return ("member", self.member, self.top.force.key, self.length_unit, self.x.tobytes(),
                self.stale, self.loads, self.combinations, *(a.tobytes() for a in arrays))

    @property
    def peak(self):
        """The index of the station the playhead starts at: where the top panel turns between
        its ends, if it does (the sag between hogging ends, the Diagrams mockup's), else its
        largest value."""
        inner = diagrams.interior_peak(self.top.values)
        return inner if inner is not None else int(np.argmax(np.abs(self.top.values)))

    @property
    def marks(self):
        """The largest and the smallest value of the top panel over an envelope's combinations,
        to mark: [("largest", x, value, the combination that gives it), ...], less one that
        is 0."""
        if not self.combinations:
            return []
        found = self.top.extremes
        top, bottom = diagrams.extreme_places(found)
        return [(word, float(self.x[i]), float(values[i]), self.combinations[by[i]])
                for word, i, values, by in (("largest", top, found.high, found.high_by),
                                            ("smallest", bottom, found.low, found.low_by))
                if values[i] != 0.0]

    @property
    def title(self):
        return f"{self.top.force.name} along {self.member}"

    @property
    def subtitle(self):
        span = f"x = 0–{self.length:.2f} {self.length_unit}"
        # A moment is drawn on the side of the member that is in tension.
        if self.top.force.quantity == "moment" and self.top.force.key in ("My", "Mz"):
            span += ", drawn on the tension side"
        # An envelope is known by its two curves, and one combination by its name.
        return f"{span} · {self.loads}" if self.loads and not self.combinations else span

    @property
    def caption(self):
        """The line under the title of a saved picture, which has no key to the curves."""
        if not self.combinations:
            return self.subtitle
        return f"{self.subtitle} · {self.loads}: largest solid, smallest dashed"

    @property
    def axis_label(self):
        return f"Distance x along member {self.member} ({self.length_unit})"

    @property
    def panels(self):
        return (self.top,) if self.strip is None else (self.top, self.strip)

    def readings(self, x):
        """The value of each panel at ``x``, in the length unit shown: [(panel, value)]."""
        return [(panel, panel.at(x, self.x)) for panel in self.panels]

    def both_readings(self, x):
        """Under an envelope, the largest and the smallest value of each panel at ``x``, with
        the combinations that give them: [(panel, ((value, name), (value, name)))]."""
        return [(panel, tuple((value, self.combinations[k])
                              for value, k in panel.both_at(x, self.x))) for panel in self.panels]


@dataclass(frozen=True, eq=False)
class ModePlot:
    """A modal or buckling study's modes: ``values`` of each, from mode 1, in ``unit``, with
    ``current``, the index of the mode the stepper shows, and ``view`` the 3D view's name.
    ``loads`` says which loads buckling factors are for, "ULS-3", or under an envelope whose
    they are, "ULS-2 governs", or nothing for all of the project's loads together."""

    view: str
    values: np.ndarray
    unit: str
    current: int
    kind: str = "modes"
    stale: bool = False
    loads: str = ""

    @property
    def title(self):
        return "Natural frequencies" if self.view == rules.MODES else "Buckling load factors"

    @property
    def subtitle(self):
        n = len(self.values)
        return f"{n} mode{'s' if n != 1 else ''}" + (f" · {self.loads}" if self.loads else "")

    @property
    def caption(self):
        return self.subtitle

    @property
    def axis_label(self):
        return "Mode number"

    @property
    def quantity(self):
        return "Frequency" if self.view == rules.MODES else "Load factor"

    @property
    def peak(self):
        return self.current

    @property
    def identity(self):
        return ("modes", self.view, self.stale, self.values.tobytes(), self.current, self.loads)


def force_for(view_name):
    """The force a plot of the 3D view's result ``view_name`` shows on top: the one the view
    shows, or My where it shows none."""
    return diagrams.forces_by_view().get(view_name) or diagrams.force_named(DEFAULT_FORCE)


def tick_step(span, most=6.5):
    """A round step to put ticks along ``span`` with, giving no more than ``most`` intervals:
    1, 2, 2.5 or 5 times a power of ten (0.5, 1, 2...)."""
    if not span > 0 or not math.isfinite(span):
        return 1.0
    power = 10.0 ** math.floor(math.log10(span / most))
    for factor in (1.0, 2.0, 2.5, 5.0, 10.0, 20.0):
        if span / (power * factor) <= most + 1e-9:
            return power * factor
    return power * 50.0


def axis_limit(largest, intervals=2, headroom=HEADROOM):
    """How far a panel's axis runs each side of 0 for values up to ``largest``: ``intervals``
    round steps, with ``headroom`` to spare, so a panel of -6 to 6 is ticked every 3."""
    if not largest > 0 or not math.isfinite(largest):
        return float(intervals)
    target = largest * headroom / intervals
    power = 10.0 ** math.floor(math.log10(target))
    # A strip is ticked at its ends only, so its end may be a round 1.2 times a power of ten too,
    # as the Diagrams mockup's 12.
    for factor in (STEPS + (10.0,) if intervals > 1 else (1.0, 1.2, *STEPS[1:], 10.0)):
        if power * factor >= target * (1 - 1e-9):
            return intervals * power * factor
    return intervals * power * 10.0


def _panel(force, raw, top):
    """The Panel of the engine's values ``raw`` of ``force``: an array, or an envelope's
    Extremes."""
    extremes = diagrams.shown_extremes(force, raw) if isinstance(raw, Extremes) else None
    curves = [diagrams.shown(force, raw)] if extremes is None else [extremes.high, extremes.low]
    largest = max(float(np.abs(values).max()) if len(values) else 0.0 for values in curves)
    curves = [np.where(np.abs(values) < ROUND_OFF * largest, 0.0, values) for values in curves]
    headroom = HEADROOM
    if extremes is not None:
        extremes = replace(extremes, high=curves[0], low=curves[1])
        headroom = ENVELOPE_HEADROOM
    # The top panel has two ticked intervals each side of 0, a strip only its ends.
    limit = axis_limit(largest, 2 if top else 1, headroom if top else 1.0)
    return Panel(force, curves[0], limit, top, force.side, extremes)


def member_plot(project, results, member, force, loads=None):
    """The MemberPlot of ``member`` in the static ``results`` with ``force`` (a
    diagrams.Force) on top, or None if the results hold no diagram of that member. ``loads``
    (flexus.app.views.Loads) names the loads they are of."""
    envelope = None if results is None else results.envelope
    if envelope is not None:
        row = envelope.members.get(member)
        diagram = None if row is None else {
            "x": envelope.x[row], **{key: e.at(row) for key, e in envelope.forces.items()}}
    else:
        static = None if results is None else results.static
        diagram = None if static is None else static.diagrams.get(member)
    if diagram is None:
        return None
    x = units.to_display("length", np.asarray(diagram["x"], dtype=float))
    length = float(x[-1]) if len(x) else 0.0
    companion = COMPANION.get(force.key)
    strip = None
    if companion is not None:
        strip = _panel(diagrams.force_named(companion), diagram[companion], top=False)
    names = () if envelope is None else tuple(each.name for each in results.loads)
    return MemberPlot(member, length, x, _panel(force, diagram[force.key], top=True), strip,
                      length_unit=units.unit("length"), loads=_named(loads), combinations=names)


def _named(loads):
    """The name of ``loads``, or "" where they are all of the project's together, which goes
    without saying."""
    return "" if loads is None or loads.name == rules.LOAD_CASE else loads.shown


def mode_plot(results, view, mode, loads=None):
    """The ModePlot of a study's modes (``view`` is the 3D view's MODES or BUCKLING), with
    ``mode``, from 0, current; None where the study has no modes. ``loads`` as for
    member_plot."""
    if results is None:
        return None
    if view == rules.MODES:
        values, said = () if results.modal is None else results.modal.frequencies, ""
    else:
        values, governs = rules.buckling_factors(results), rules.governing(results, view)
        said = _named(loads) if governs is None else governs[1]
    if not len(values):
        return None
    unit = "Hz" if view == rules.MODES else ""
    return ModePlot(view, np.asarray(values, dtype=float), unit,
                    min(max(mode, 0), len(values) - 1), loads=said)


def _skipped(results, study):
    """What the plot says of a study the run passed over, from its note ("Buckling skipped: no
    member is in compression") as a sentence ("Buckling was skipped: no member is in
    compression."), or "" if it wasn't."""
    note = "" if results is None else runs.skip_note(results, study)
    if not note:
        return ""
    head, _, reason = note.partition(" skipped: ")
    text = f"{head} {'were' if head.endswith('s') else 'was'} skipped: {reason}"
    return text if text.endswith(".") else text + "."


def plot_for(project, results, selection, view_name, study, modes, stale=False, loads=None):
    """What the Plot tab shows for the current ``study`` (a studies kind) of ``results``, with
    the member ``selection`` (("member", id), or None) and the 3D view showing ``view_name``,
    ``modes`` being its mode by view: a MemberPlot, ModePlot, or Nothing saying what to do. With
    ``stale``, the plot says that it is of results that an edit made out of date; ``loads``
    (flexus.app.views.Loads) names the loads that they are of."""
    plot = _plot_for(project, results, selection, view_name, study, modes, loads)
    return replace(plot, stale=True) if stale and not isinstance(plot, Nothing) else plot


def _plot_for(project, results, selection, view_name, study, modes, loads):
    if study in (runs.MODAL, runs.BUCKLING):
        view = rules.MODES if study == runs.MODAL else rules.BUCKLING
        plot = mode_plot(results, view, modes.get(view, 0), loads)
        return plot if plot is not None else Nothing(_skipped(results, study) or NO_RESULTS)
    if selection is None or selection[0] != "member" or selection[1] not in project.members:
        return Nothing(NO_MEMBER)
    if results is None or not results.has("static"):
        return Nothing(NO_RESULTS)
    plot = member_plot(project, results, selection[1], force_for(view_name), loads)
    if plot is None:
        return Nothing(NO_RESULTS)
    return plot


def csv_text(plot):
    """The plot's numbers as CSV text, a row for each station of a member plot (its x, then
    each panel's value in display units, or an envelope's largest and smallest, each with the
    combination it is from) or each mode of a mode plot."""
    if isinstance(plot, MemberPlot):
        head = [f"x ({plot.length_unit})"]
        columns = [[f"{x:.6g}" for x in plot.x]]
        for p in plot.panels:
            if not plot.combinations:
                head.append(f"{p.name} ({p.unit})")
                columns.append([f"{v:.6g}" for v in p.values])
                continue
            for word, values, by in (("largest", p.extremes.high, p.extremes.high_by),
                                     ("smallest", p.extremes.low, p.extremes.low_by)):
                head += [f"{p.name} {word} ({p.unit})", f"{p.name} {word} from"]
                columns += [[f"{v:.6g}" for v in values], [plot.combinations[k] for k in by]]
        rows = zip(*columns, strict=True)
    else:
        unit = f" ({plot.unit})" if plot.unit else ""
        head = ["Mode", plot.quantity + unit]
        rows = [[str(i + 1), f"{v:.6g}"] for i, v in enumerate(plot.values)]
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows([head, *rows])
    return out.getvalue()
