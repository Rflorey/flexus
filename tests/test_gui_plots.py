"""The desktop app's drawings render for every example, view and kind of result."""

import io

import numpy as np
import pytest

pytest.importorskip("matplotlib")

from matplotlib.figure import Figure  # noqa: E402

from flexus.app import reports, templates  # noqa: E402
from flexus.gui import plots  # noqa: E402


def render(draw, *args):
    """Draw onto a new figure and render it to PNG, so every artist really gets drawn."""
    fig = Figure(figsize=(6, 5), dpi=80)
    out = draw(fig, *args)
    fig.savefig(io.BytesIO(), format="png")
    return out


@pytest.mark.parametrize("name", list(templates.FIRST_EXAMPLES))
def test_every_drawing_renders(name):
    plots.apply_style()
    project = templates.EXAMPLES[name]()
    r = reports.analyze(project)
    for view in plots.VIEWS.values():
        render(plots.draw_model, project, view, True, ("member", 1))
        render(plots.draw_shape, project, r.mesh, r.static.displacements, view, "Deflected",
               10.0, "Movement (mm)", 1e3)
        render(plots.draw_stress, project, r.mesh, r.static, view)
    if r.modal is not None:
        render(plots.draw_shape, project, r.mesh, r.modal.shapes[0], plots.VIEWS["3D"], "Mode",
               1.0, "Relative movement", 1.0)
    for mid in project.members:
        assert len(render(plots.draw_diagrams, r.static.diagrams[mid], "Member", "x (m)")) == 6


def test_empty_project_and_highlights():
    project = templates.blank()
    render(plots.draw_model, project, plots.VIEWS["3D"])
    project = templates.portal_frame()
    for highlight in (("node", 2), ("members", (1, 3)), ("member", 99)):
        render(plots.draw_model, project, plots.VIEWS["Front"], False, highlight)
    render(plots.draw_message, "Nothing to show")


def test_diagram_readouts_are_in_display_units():
    project = templates.cantilever()
    r = reports.analyze(project)
    readouts = list(render(plots.draw_diagrams, r.static.diagrams[1], "Member 1", "x").values())
    moment = readouts[4]
    assert moment.unit == "kN·m"
    assert np.abs(moment.y).max() == pytest.approx(30.0, rel=1e-9)
    assert moment.x[0] == 0.0 and moment.x[-1] == pytest.approx(3.0)
