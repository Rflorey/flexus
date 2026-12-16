"""The member diagrams' readout: the value under the pointer, as any window shows it."""

import pytest

pytest.importorskip("matplotlib")

from matplotlib.figure import Figure  # noqa: E402

from flexus.app import reports, templates  # noqa: E402
from flexus.gui import diagrams  # noqa: E402


def test_hover_reads_the_panel_under_the_pointer_and_hides_the_rest():
    r = reports.analyze(templates.cantilever())  # 3 m long, 10 kN down at its free end
    readouts = diagrams.draw_diagrams(Figure(), r.static.diagrams[1], "Member 1", "x (m)")
    panels = list(readouts)  # N, Vy, Vz, T, My, Mz

    def shown():
        return [ax for ax in panels if readouts[ax].text.get_visible()]

    assert diagrams.hover(readouts, 1.5, panels[4])
    assert shown() == [panels[4]] and readouts[panels[4]].line.get_visible()
    assert readouts[panels[4]].text.get_text() == "x = 1.5 m\n15 kN·m"
    assert list(readouts[panels[4]].line.get_xdata()) == [1.5, 1.5]
    assert diagrams.hover(readouts, 1.0, panels[2])  # on to the shear: the moment's goes
    assert shown() == [panels[2]] and readouts[panels[2]].text.get_text() == "x = 1 m\n-10 kN"
    assert diagrams.hover(readouts, None, None)  # off the charts: hide it, and redraw
    assert shown() == [] and not any(ro.line.get_visible() for ro in readouts.values())
    assert not diagrams.hover(readouts, None, None)  # nothing was showing: no redraw
