"""What a 3D view shows of a project's results, and what it says about it, for any front end:
the rules of the Tk app's 3D view tab, which the new desktop app's view bar follows.

A view shows the model, or once the project is solved, a result: the deflected shape, the
stress in the members, or a mode or buckling shape, as the analyses that ran give them
(available). A mode or buckling shape is chosen by its label (mode_labels). Shapes are
drawn with their movements exaggerated: "Auto" by default, which draws the largest
movement at 12% of the size of the members analysed (flexus.app.viz.auto_scale), or a
number typed in, with anything else taken as Auto (exaggeration). Each result has its title
(title), and its colour bar is marked at round values (ticks).

Nothing here draws: sequence() gives the frames a view draws, as a viz.FrameSequence, and the
front end draws them.
"""

from __future__ import annotations

import math

from ..core import units
from . import diagrams, viz

__all__ = ["AUTO", "BUCKLING", "DEFLECTED", "EXAGGERATIONS", "FORCES", "LOAD_CASE", "MODEL",
           "MODES",
           "MOST_TIMES_AUTO", "SHAPES", "STRESS", "available", "exaggeration", "mode_labels",
           "sequence", "stepping", "ticks", "title"]
#: What the one load case of a static study is called: loads are applied together, so there
#: is no other to tell it from.
LOAD_CASE = "All loads"

#: The views a project can show, in their order (the Tk app's Show box has them so).
MODEL, DEFLECTED, STRESS, MODES, BUCKLING = (
    "Model", "Deflected shape", "Stress", "Mode shapes", "Buckling shapes")
#: The member forces drawn as diagrams on every member (flexus.app.diagrams), each a view of a
#: static study's results, named as the ribbon, the study card and the diagram key name it.
FORCES = tuple(force.name for force in diagrams.FORCES)
#: The results drawn as a shape that moves, whose movements are exaggerated.
SHAPES = (DEFLECTED, MODES, BUCKLING)
#: The exaggerations the Tk app's box offers: Auto first, then factors to type over (the
#: Qt app's menus have their own list, flexus.gui.qt.views.SCALES).
AUTO = "Auto"
EXAGGERATIONS = (AUTO, "1", "10", "100", "1000")
#: The most an exaggeration typed in counts for, as a multiple of Auto's. A million times
#: Auto draws a shape's largest movement over 100,000 times the size of the model, which is
#: then a dot beside it. Far more overflows the float32 points that VTK draws, which then
#: draws nothing at all.
MOST_TIMES_AUTO = 1e6
#: The kind of shape viz.mode_sequence draws for each view of mode shapes.
_MODE_KINDS = {MODES: "mode", BUCKLING: "buckling"}


def available(results):
    """The views there are of a project with ``results``, or with None, of one not solved,
    in their order: always the model; with a static analysis, the deflected shape,
    the stress and the six member forces; then the mode shapes and the buckling shapes, for
    those analyses that ran."""
    views = [MODEL]
    if results is not None:
        if results.static is not None:
            views += [DEFLECTED, STRESS, *FORCES]
        if results.modal is not None:
            views.append(MODES)
        if results.buckling is not None:
            views.append(BUCKLING)
    return views


def mode_labels(results, view):
    """The modes there are in ``view``, numbered from 1: each natural mode as "k: f Hz"
    in Mode shapes, each buckling mode as "k: factor f" in Buckling shapes, and nothing in
    the other views, nor where ``results`` have no such analysis."""
    if results is None:
        return []
    if view == MODES and results.modal is not None:
        return [f"{k}: {units.fmt(f)} Hz" for k, f in enumerate(results.modal.frequencies, 1)]
    if view == BUCKLING and results.buckling is not None:
        return [f"{k}: factor {units.fmt(f)}" for k, f in enumerate(results.buckling.factors, 1)]
    return []


def stepping(results, view, mode=0):
    """What a stepper over a study's results steps through, as (noun, count, index, detail):
    for the study whose result is ``view``, with ``mode``, from 0, shown. Modal and
    buckling studies step through their modes, each with its frequency or load factor as
    its detail; any other study has its one load case, which has nothing to step to.
    A modal or buckling study with no results has no modes, so 0 of them."""
    if view not in _MODE_KINDS:
        return "load case", 1, 0, LOAD_CASE
    noun = "mode" if view == MODES else "buckling mode"
    labels = mode_labels(results, view)
    if not labels:
        return noun, 0, 0, ""
    mode = min(max(mode, 0), len(labels) - 1)
    return noun, len(labels), mode, labels[mode].partition(": ")[2]


def sequence(results, geometry, view, mode=0, shapes=None):
    """The frames of ``view`` of ``results``, drawn on ``geometry``, the viz.ResultGeometry of
    their mesh: for Mode shapes and Buckling shapes, of mode ``mode``, counted from 0. The
    model is no result, so it has none: ValueError, as for a view the results don't have.

    With ``shapes``, the results' own (flexus.app.solids.solved_shapes), they are drawn on the
    members' solids, as in a view's Solid mode: the shapes as the lines' are, and the Stress as
    the normal stress at each point of the solids' surface (viz.normal_stress_sequence), drawn
    deformed."""
    if view == STRESS and shapes is not None:
        return viz.normal_stress_sequence(results, geometry, shapes)
    if view == DEFLECTED:
        found = viz.static_sequence(results, geometry)
    elif view == STRESS:
        return viz.stress_sequence(results, geometry)
    elif view in _MODE_KINDS:
        found = viz.mode_sequence(results, _MODE_KINDS[view], mode, geometry)
    else:
        found = None
    if found is not None:
        return found if shapes is None else viz.with_solid(found, shapes)
    raise ValueError(f"{view!r} shows no result: a result is shown in "
                     f"{', '.join(map(repr, (DEFLECTED, STRESS, MODES, BUCKLING)))}")


def exaggeration(text, auto):
    """The exaggeration that ``text``, typed in as the Scale, asks for, with the text
    the Scale should then say: (scale, text). Auto, or nothing, gives ``auto``, the automatic
    one. A number greater than 0, and no more than MOST_TIMES_AUTO times ``auto``, gives
    itself, as it was typed. Anything else gives ``auto`` too, and the Scale goes back to
    Auto, as in the Tk app: a scale of 0, less, none at all or one that large would draw
    nothing sensible."""
    typed = text.strip()
    if typed.lower() not in ("", AUTO.lower()):
        try:
            value = float(typed)
        except ValueError:
            value = math.nan
        if math.isfinite(value) and 0 < value <= MOST_TIMES_AUTO * auto:
            return value, typed
    return auto, AUTO


def title(sequence, scale=1.0):
    """What a view says over ``sequence``, a line at a time, as the Tk app's titles say it:
    the deflected shape with its exaggeration, ``scale``, and the other results by their
    own titles, such as a mode's with its frequency; then the sequence's note, if it has
    one, such as that a mode only twists the members; and for a shape that moves, that the
    grey lines are where the members stand."""
    if sequence.kind == "static":
        lines = [f"Deflected shape, movements drawn {units.fmt(scale)}× actual size"]
    elif sequence.kind == "normal_stress":
        lines = [f"Normal stress, on the shape drawn {units.fmt(scale)}× actual size"]
    else:
        lines = [sequence.title]
    if sequence.note:
        lines.append(sequence.note)
    if sequence.displacement is not None and sequence.peak > 0:
        lines.append("Grey lines: original position")
    return "\n".join(lines)


def ticks(low, high, most=6):
    """Round values from ``low`` to ``high`` to mark on a colour bar, as a chart's axis marks
    them: 0, 2, 4, 6 and the like, steps of 1, 2, 2.5 or 5 times a power of ten, no more
    than ``most`` of them and as many as that allows. With no range between them, just
    ``low``."""
    if not high > low:
        return [low]
    # The smallest round step that leaves no more than ``most`` marks in the range.
    power = 10.0 ** math.floor(math.log10((high - low) / most))
    for factor in (1.0, 2.0, 2.5, 5.0, 10.0, 20.0, 25.0, 50.0):
        step = power * factor
        first = math.ceil(low / step - 1e-9)
        count = math.floor(high / step + 1e-9) - first + 1
        if count <= most:
            break
    # Round off what the steps added, so 0.30000000000000004 is marked as 0.3.
    digits = 12 - math.floor(math.log10(step))
    return [round((first + i) * step, digits) for i in range(count)]
