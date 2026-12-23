"""The Footbridge 36 m example: the steel footbridge the design mockups draw, whose numbers they
quote from the analysis of this very project."""

from collections import Counter

import numpy as np
import pytest

from flexus.app import reports, templates, viz
from flexus.io import native_json


@pytest.fixture(scope="module")
def solved():
    project = templates.footbridge()
    return project, reports.analyze(project)


def test_it_is_the_bridge_the_mockups_draw():
    project = templates.footbridge()
    assert project.title == "Footbridge 36 m" == next(
        name for name, build in templates.EXAMPLES.items() if build is templates.footbridge)
    assert (len(project.nodes), len(project.members), len(project.supports)) == (50, 131, 4)
    assert list(project.materials) == ["S355"]
    assert project.settings.self_weight and not project.settings.planar
    # Chords in CHS 168.3x8; diagonals and plan bracing in CHS 114.3x6; cross beams in IPE 300.
    assert Counter(m.section for m in project.members.values()) == {
        "CHS 168.3x8": 46, "CHS 114.3x6": 72, "IPE 300": 13}
    # Member 7 is the front bottom chord's panel at mid-span, x = 18 to 21 m: the mockups' B7.
    member = project.members[7]
    assert project.nodes[member.start] == (18.0, -1.5, 0.0)
    assert project.nodes[member.end] == (21.0, -1.5, 0.0)
    # Pins at x = 0, rollers along the span at x = 36 m.
    assert {project.nodes[n]: dofs for n, dofs in project.supports.items()} == {
        (0.0, -1.5, 0.0): ("ux", "uy", "uz"), (0.0, 1.5, 0.0): ("ux", "uy", "uz"),
        (36.0, -1.5, 0.0): ("uy", "uz"), (36.0, 1.5, 0.0): ("uy", "uz")}
    # The deck's crowd of 5 kN/m² over 3 m, half on each bottom chord.
    assert sorted(project.member_loads) == list(range(1, 25))
    assert {load.wz for load in project.member_loads.values()} == {-7.5e3}


def test_member_7_carries_the_forces_the_mockups_quote(solved):
    """The Diagrams mockup: My −4.69 kN·m at end i, sagging to 4.02 kN·m at 1.50 m, −4.84 at end
    j, with sagging positive (Flexus's own My is negative for sagging); Vz from −11.7 to 11.8
    kN; N 416.3 kN, in tension."""
    _, results = solved
    forces = results.static.diagrams[7]
    x, my, vz, n = (np.asarray(forces[name]) / scale for name, scale in
                    (("x", 1.0), ("My", 1e3), ("Vz", 1e3), ("N", 1e3)))
    assert (x[0], x[-1]) == (0.0, 3.0)
    assert -my[0] == pytest.approx(-4.69, abs=0.005)
    assert -my[-1] == pytest.approx(-4.84, abs=0.005)
    peak = int(np.argmax(-my))
    assert -my[peak] == pytest.approx(4.02, abs=0.005) and x[peak] == pytest.approx(1.5)
    assert vz[0] == pytest.approx(-11.66, abs=0.005) and vz[-1] == pytest.approx(11.77, abs=0.005)
    assert n.mean() == pytest.approx(416.3, abs=0.05)


def test_it_stands_and_has_modes_and_buckling(solved):
    _, results = solved
    assert results.notes == []
    assert results.modal.frequencies[0] == pytest.approx(3.166, abs=0.001)
    assert results.buckling.factors[0] == pytest.approx(2.553, abs=0.001)


def test_its_model_shows_without_labels_as_too_many_to_read():
    """181 nodes and members: more than the view labels, so it opens with labels off."""
    scene = viz.model_scene(templates.footbridge())
    assert scene.label_count == 50 + 131 > viz.LABEL_LIMIT


def test_it_saves_and_opens_unchanged(tmp_path):
    project = templates.footbridge()
    path = tmp_path / "footbridge.json"
    native_json.save(project, path)
    assert native_json.to_dict(native_json.load(path)) == native_json.to_dict(project)
