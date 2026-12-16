"""The member diagrams' readout: the value under the pointer, as any window shows it."""

import pytest

pytest.importorskip("matplotlib")

from matplotlib.figure import Figure  # noqa: E402

from flexus.app import reports, templates  # noqa: E402
from flexus.gui import diagrams  # noqa: E402


@pytest.fixture
def cantilever():
    """The readouts of the cantilever's diagrams, and its panels: N, Vy, Vz, T, My and Mz."""
    r = reports.analyze(templates.cantilever())  # 3 m long, 10 kN down at its free end
    readouts = diagrams.draw_diagrams(Figure(), r.static.diagrams[1], "Member 1", "x (m)")
    return readouts, list(readouts)


def test_hover_reads_the_panel_under_the_pointer_and_hides_the_rest(cantilever):
    readouts, panels = cantilever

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


def test_hover_interpolates_between_stations_and_rounds_the_readout(cantilever):
    readouts, panels = cantilever
    # 1.23456 m lies between two of the 33 stations, which are 3/32 m apart, and the nearer
    # one reads 17.81. The moment there is 10 kN × 1.76544 m. x shows to 3 significant
    # figures, and the value to 4.
    assert diagrams.hover(readouts, 1.23456, panels[4])
    assert readouts[panels[4]].text.get_text() == "x = 1.23 m\n17.65 kN·m"
    assert list(readouts[panels[4]].line.get_xdata()) == [1.23456, 1.23456]


def test_a_panel_without_a_position_hides_the_readout(cantilever):
    """matplotlib gives the axes under the pointer but no position in them when it can't
    invert their transform."""
    readouts, panels = cantilever
    diagrams.hover(readouts, 1.5, panels[4])
    assert diagrams.hover(readouts, None, panels[4])
    assert not any(ro.text.get_visible() or ro.line.get_visible() for ro in readouts.values())
