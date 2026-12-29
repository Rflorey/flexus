"""Force diagrams for the 3D view (flexus.app.diagrams): the sign convention the screen shows,
checked against hand calculations on a simply supported beam and a cantilever and against the
portal frame; the diagrams' arrays, the scales, and where labels stand so as not to lie over
one another. No Qt: these run in the core-only job too."""

import math

import numpy as np
import pytest

from flexus.app import diagrams, reports, templates
from flexus.core.model.project import MemberDef, MemberLoad, NodeLoad, SectionDef
from flexus.core.units import fmt
from together import Together, build

MY, MZ, N_, VZ = (diagrams.force_named(key) for key in ("My", "Mz", "N", "Vz"))


def solved(project):
    return reports.analyze(project, modal=False, buckling=False)


def stacked(project):
    results = solved(project)
    return diagrams.stack(results.mesh, results.static)


def beam(nodes, supports, loads=(), member_load=None, planar=False):
    """A steel member of 100 × 200 mm from the first node to the last of ``nodes``."""
    project = templates.blank()
    project.settings.planar = planar
    for nid, point in enumerate(nodes, 1):
        project.add_node(nid, point)
    project.add_member(1, MemberDef(1, len(nodes), "Rect 100x200", "Steel"))
    for nid, dofs in supports.items():
        project.add_support(nid, dofs)
    for nid, load in loads:
        project.add_node_load(nid, load)
    if member_load is not None:
        project.add_member_load(1, member_load)
    return project


def peak_of(stack, force, member=1):
    """The largest peak of ``force`` on ``member``, by value."""
    found = [p for p in diagrams.peaks(stack, force, 1.0) if p.member == member]
    return max(found, key=lambda p: abs(p.value))


# ---- the sign convention ----------------------------------------------------------------

def test_a_simply_supported_beam_sags_positive_and_is_drawn_below_it():
    """10 kN/m on 6 m: M = wL²/8 = 45 kN·m at the middle, the fibres at the bottom in tension.
    The engine says My = -45 there, the screen +45, and the diagram hangs under the beam."""
    project = beam([(0.0, 0.0, 0.0), (6.0, 0.0, 0.0)], {1: ("ux", "uy", "uz", "rx"),
                                                         2: ("uy", "uz")},
                   member_load=MemberLoad(wz=-10e3))
    results = solved(project)
    engine = results.static.diagrams[1]["My"]
    assert engine.min() == pytest.approx(-45e3, rel=1e-6)
    stack = diagrams.stack(results.mesh, results.static)
    peak = peak_of(stack, MY)
    assert peak.value == pytest.approx(45.0, rel=1e-6) and peak.x == pytest.approx(3.0)
    assert fmt(peak.value) == "45" and diagrams.signed(peak.value) == "+45"
    assert peak.point[2] < peak.base[2] - 0.1       # below the beam (z is up)
    assert peak.outward[2] == pytest.approx(-1.0)  # and drawn that way
    diagram = diagrams.build(stack, MY, 10.0)
    drawn = next(p for p in diagram.peaks if p.member == 1)
    assert drawn.base[2] - drawn.point[2] == pytest.approx(4.5)  # 45 kN·m at 10 to the metre
    # Every ordinate of the whole diagram hangs below the beam, and none stands above.
    n = len(diagram.points) // 2
    assert (diagram.points[n:, 2] <= diagram.points[:n, 2] + 1e-12).all()
    assert (diagram.value[:n] >= 0).all()          # shown positive all along: sagging


def test_a_cantilever_hogs_negative_at_the_root_and_is_drawn_above_it():
    """10 kN down on the tip of a 3 m cantilever: M = PL = 30 kN·m at the root, the fibres at
    the top in tension. The engine says My = +30, the screen -30, drawn above."""
    project = beam([(0.0, 0.0, 0.0), (3.0, 0.0, 0.0)], {1: ("ux", "uy", "uz", "rx", "ry", "rz")},
                   [(2, NodeLoad(fz=-10e3))])
    results = solved(project)
    assert results.static.diagrams[1]["My"][0] == pytest.approx(30e3, rel=1e-6)
    stack = diagrams.stack(results.mesh, results.static)
    peak = peak_of(stack, MY)
    assert peak.value == pytest.approx(-30.0, rel=1e-6) and peak.x == pytest.approx(0.0)
    assert diagrams.signed(peak.value) == "−30"
    assert peak.point[2] > peak.base[2] + 0.1 and peak.outward[2] == pytest.approx(1.0)
    diagram = diagrams.build(stack, MY, 10.0)
    n = len(diagram.points) // 2
    assert (diagram.points[n:, 2] >= diagram.points[:n, 2] - 1e-12).all()
    assert (diagram.value[:n] <= 0).all()


def test_mz_is_positive_where_the_fibres_at_local_minus_y_are_in_tension():
    """A load pushing the tip of a cantilever along +y puts the fibres at -y in tension at the
    root: the engine's Mz is +30 there, the screen's +30, drawn on the -y side."""
    project = beam([(0.0, 0.0, 0.0), (3.0, 0.0, 0.0)], {1: ("ux", "uy", "uz", "rx", "ry", "rz")},
                   [(2, NodeLoad(fy=10e3))])
    results = solved(project)
    assert results.static.diagrams[1]["Mz"][0] == pytest.approx(30e3, rel=1e-6)
    peak = peak_of(diagrams.stack(results.mesh, results.static), MZ)
    assert peak.value == pytest.approx(30.0, rel=1e-6)
    assert peak.point[1] < peak.base[1] - 0.1 and peak.outward[1] == pytest.approx(-1.0)


def test_axial_force_is_positive_in_tension_and_drawn_on_the_local_z_side():
    project = beam([(0.0, 0.0, 0.0), (3.0, 0.0, 0.0)], {1: ("ux", "uy", "uz", "rx", "ry", "rz")},
                   [(2, NodeLoad(fx=10e3))])
    peak = peak_of(stacked(project), N_)
    assert peak.value == pytest.approx(10.0, rel=1e-6)
    assert peak.outward[2] == pytest.approx(1.0)


def test_shear_and_torsion_keep_the_engines_sign_and_are_drawn_on_the_positive_side():
    project = beam([(0.0, 0.0, 0.0), (3.0, 0.0, 0.0)], {1: ("ux", "uy", "uz", "rx", "ry", "rz")},
                   [(2, NodeLoad(fz=10e3))])
    results = solved(project)
    engine = results.static.diagrams[1]["Vz"][0]
    peak = peak_of(diagrams.stack(results.mesh, results.static), VZ)
    assert engine == pytest.approx(10e3, rel=1e-6) and peak.value == pytest.approx(10.0, rel=1e-6)
    assert peak.outward[2] == pytest.approx(1.0)
    for force in diagrams.FORCES:
        flips = force.key == "My"
        assert force.sign == (-1 if flips else 1), force.key
        assert diagrams.shown(force, np.array([2000.0]))[0] == pytest.approx(
            (-1 if flips else 1) * 2.0), force.key


def test_the_portal_frames_beam_reads_plus_38_64_at_2_81_m_in_properties_and_the_label():
    """The engine's My of the beam (member 2) is -38.64 kN·m at 2.81 m, where it sags: the
    screen reads +38.64 in Properties, in the label of that peak, and draws it below."""
    project = templates.portal_frame()
    results = solved(project)
    diagram = results.static.diagrams[2]
    at = int(np.argmin(diagram["My"]))
    assert diagram["My"][at] / 1e3 == pytest.approx(-38.635, abs=1e-3)
    assert diagram["x"][at] == pytest.approx(2.8125)
    stack = diagrams.stack(results.mesh, results.static)
    sag = next(p for p in diagrams.peaks(stack, MY, 1.0) if p.member == 2 and p.value > 0)
    assert diagrams.signed(sag.value) == "+38.64" and f"{sag.x:.2f}" == "2.81"
    assert sag.point[2] < sag.base[2]
    # Properties, with a study's results as the window passes them.
    doc = build(("member", 2), project, results, _studies(project, results),
                          "static")
    rows = {line.label: line for section in doc.sections if section.key == "results"
            for line in section.lines}
    assert rows["My peak"].values == ("+38.64",) and rows["My peak"].note == "x 2.81 m"
    assert rows["My end i"].values == ("−22.45",) and rows["My end j"].values == ("−39.53",)
    assert rows["Vz end i"].values == ("−43.4",) and rows["Vz end j"].values == ("+49.09",)
    # The hogging at the joint is a peak too, drawn above the beam.
    hog = next(p for p in diagrams.peaks(stack, MY, 1.0) if p.member == 2 and p.value < 0)
    assert diagrams.signed(hog.value) == "−39.53" and hog.point[2] > hog.base[2]


def _studies(project, results):
    return Together().studies(project, results)


def test_properties_and_the_labels_never_show_two_conventions_on_any_member():
    """For every member of the portal frame and each moment, Properties' end and peak rows are
    the diagrams' own shown values."""
    project = templates.portal_frame()
    results = solved(project)
    stack = diagrams.stack(results.mesh, results.static)
    for mid in project.members:
        doc = build(("member", mid), project, results, _studies(project, results),
                              "static")
        rows = {line.label: line.values[0] for section in doc.sections
                if section.key == "results" for line in section.lines}
        shown = diagrams.shown(MY, results.static.diagrams[mid]["My"])
        assert rows["My end i"] == diagrams.signed(shown[0]), mid
        assert rows["My end j"] == diagrams.signed(shown[-1]), mid
        labelled = {diagrams.signed(p.value) for p in diagrams.peaks(stack, MY, 1.0)
                    if p.member == mid}
        assert diagrams.signed(shown[np.argmax(np.abs(shown))]) in labelled, mid


# ---- member axes, all at once ------------------------------------------------------------

def test_axes_worked_out_for_every_member_at_once_are_the_projects_own():
    rng = np.random.default_rng(3)
    project = templates.blank()
    project.settings.planar = False
    nodes = {}
    for nid in range(1, 41):
        nodes[nid] = tuple(float(v) for v in rng.uniform(-5, 5, 3))
        project.add_node(nid, nodes[nid])
    project.add_node(41, (nodes[1][0], nodes[1][1], nodes[1][2] + 4.0))  # straight up from 1
    project.add_node(42, (nodes[2][0], nodes[2][1], nodes[2][2] - 4.0))  # straight down from 2
    for mid in range(1, 41):
        project.add_member(mid, MemberDef(mid, mid + 1 if mid < 40 else 1, "Rect 100x200",
                                          "Steel", roll=float(rng.uniform(-180, 180))))
    project.add_member(41, MemberDef(1, 41, "Rect 100x200", "Steel", roll=30.0))
    project.add_member(42, MemberDef(2, 42, "Rect 100x200", "Steel"))
    ids = list(project.members)
    start, axes, length = diagrams.member_axes(project, ids)
    for k, mid in enumerate(ids):
        assert np.allclose(axes[k], project.member_axes(mid)), mid
        assert length[k] == pytest.approx(project.member_length(mid))
        assert np.allclose(start[k], project.nodes[project.members[mid].start])


def test_the_diagrams_stand_on_the_members_as_they_were_solved_whatever_is_edited_since():
    """On the solver's own axes, which for an angle are its principal ones, at the places the
    nodes had: a node moved after, a member turned, one given another section and one deleted
    leave them where they are, as they leave the deflected shape."""
    project = templates.blank()
    project.settings.planar = False
    project.add_section("Leg", SectionDef("angle", {"h": 0.1, "b": 0.1, "t": 0.01}))
    for nid, point in enumerate([(0.0, 0.0, 0.0), (0.0, 0.0, 4.0), (6.0, 0.0, 4.0),
                                 (6.0, 3.0, 5.0)], 1):
        project.add_node(nid, point)
    project.add_member(1, MemberDef(1, 2, "Rect 100x200", "Steel", roll=20.0))
    project.add_member(2, MemberDef(2, 3, "Leg", "Steel", roll=-35.0))
    project.add_member(3, MemberDef(3, 4, "Rect 100x200", "Steel"))
    project.add_support(1, ("ux", "uy", "uz", "rx", "ry", "rz"))
    project.add_node_load(4, NodeLoad(fz=-1e3))
    results = solved(project)
    before = diagrams.stack(results.mesh, results.static)
    start, axes, _ = diagrams.member_axes(project, before.ids)
    np.testing.assert_allclose(before.start, start)
    np.testing.assert_allclose(before.axes, axes, atol=1e-12)
    for k, mid in enumerate(before.ids):
        np.testing.assert_allclose(before.axes[k], results.mesh.model.beam_axes(("e", mid, 0))[0],
                                   atol=1e-12)

    project.nodes[2] = (1.0, 0.0, 9.0)
    project.members[1].roll = 0.0
    project.members[2].section = "Rect 100x200"
    del project.members[3]
    after = diagrams.stack(results.mesh, results.static)
    assert after.ids == before.ids == [1, 2, 3] and after.size == before.size
    for name in ("start", "axes", "x", "offset"):
        np.testing.assert_array_equal(getattr(after, name), getattr(before, name), name)


# ---- the arrays -------------------------------------------------------------------------

def test_a_diagram_is_one_set_of_arrays_whose_triangles_and_lines_index_its_points():
    project = templates.portal_frame()
    stack = stacked(project)
    diagram = diagrams.build(stack, MY)
    n = len(diagram.points) // 2
    assert n == int(stack.offset[-1]) and len(diagram.value) == 2 * n
    for cells in (diagram.fill, diagram.outline, diagram.hatch):
        assert cells.size and cells.min() >= 0 and cells.max() < 2 * n
    assert diagram.fill.shape[1] == 3 and diagram.outline.shape[1] == diagram.hatch.shape[1] == 2
    assert diagram.value.min() == pytest.approx(-1.0) or diagram.value.max() == pytest.approx(1.0)
    assert np.abs(diagram.value).max() <= 1.0 + 1e-12
    assert diagram.peak == pytest.approx(39.53, abs=0.01)
    # The base points are the stations on the members, the tips moved out by value / scale.
    moved = np.linalg.norm(diagram.points[n:] - diagram.points[:n], axis=1)
    assert moved.max() == pytest.approx(diagram.peak / diagram.per_metre, rel=1e-9)
    # Auto draws the largest ordinate at a sensible share of the model's size: a tenth of it,
    # more or less (the portal frame is 6 m across).
    assert 0.05 * stack.size <= moved.max() <= 0.2 * stack.size
    assert 0.05 <= diagrams.FRACTION <= 0.2


def test_a_force_that_is_nowhere_has_no_diagram_and_no_peaks():
    project = templates.portal_frame()  # planar: no out-of-plane shear, no torsion, no Mz
    stack = stacked(project)
    for key in ("Vy", "T", "Mz"):
        diagram = diagrams.build(stack, diagrams.force_named(key))
        assert not len(diagram.fill) and not len(diagram.outline) and not len(diagram.hatch), key
        assert diagram.peak == 0.0 and diagram.peaks == [], key


def test_a_diagram_changes_colour_where_the_value_changes_sign():
    """Both signs on one member: a value of each sign at the stations either side of the zero."""
    project = templates.portal_frame()
    stack = stacked(project)
    diagram = diagrams.build(stack, MY)
    n = len(diagram.points) // 2
    beam_stations = slice(int(stack.offset[1]), int(stack.offset[2]))  # member 2
    signs = np.sign(diagram.value[:n][beam_stations])
    assert (signs < 0).any() and (signs > 0).any()  # hogging at the ends, sagging between


def test_a_large_model_is_drawn_through_a_bounded_number_of_stations():
    members, stations = 20_000, 33
    ids = list(range(1, members + 1))
    offset = np.arange(0, (members + 1) * stations, stations, dtype=np.int64)
    x = np.tile(np.linspace(0.0, 1.0, stations), members)
    rng = np.random.default_rng(1)
    big = diagrams.Stack(
        ids, offset, x, {f.key: rng.normal(size=members * stations) * 1e3 for f in diagrams.FORCES},
        rng.uniform(0, 100, (members, 3)), np.tile(np.eye(3), (members, 1, 1)),
        {"force": 1e4, "moment": 1e4}, 2.0)
    diagram = diagrams.build(big, MY)
    assert len(diagram.points) <= 2 * (150_000 + 2 * members)  # not all 660,000 stations
    assert diagrams.STATION_BUDGET == 150_000
    # The ends of every member are always there, so no diagram is cut short.
    assert len(diagram.points) // 2 >= members * 2


# ---- scales -----------------------------------------------------------------------------

def test_round_numbers_and_the_scale_auto_chooses():
    assert [diagrams.nice(v) for v in (0.9, 1.0, 1.1, 2.2, 3.0, 5.1, 9.0)] == [
        1.0, 1.0, 2.0, 2.5, 5.0, 10.0, 10.0]
    assert [diagrams.nice(v, up=False) for v in (0.9, 1.0, 1.9, 4.9, 9.0)] == [
        0.5, 1.0, 1.0, 2.5, 5.0]
    assert diagrams.nice(0) == 1.0 and diagrams.nice(float("nan")) == 1.0
    # The largest ordinate is at most the fraction of the model's size, and at least a third of it.
    for peak, size in ((6.85, 7.5), (39.53, 6.0), (0.012, 3.0), (3.4e5, 100.0)):
        per_metre = diagrams.auto_per_metre(peak, size)
        drawn = peak / per_metre
        assert drawn <= diagrams.FRACTION * size * (1 + 1e-9)
        assert drawn >= diagrams.FRACTION * size / 2.5 - 1e-9
    assert diagrams.auto_per_metre(0.0, 5.0) == 1.0
    scales = diagrams.presets(5.0)
    assert scales == sorted(scales) and 5.0 in scales and len(scales) >= 4


def test_the_key_and_the_names_say_what_the_mockup_says():
    my = diagrams.key_texts(MY, 4.5)
    assert my[:6] == ("Bending moment M", "y", "kN·m", "Sagging +", "Hogging −",
                      "1 m = 4.5 kN·m")
    assert my[6] == ("Diagram key: Bending moment My in kN·m. Sagging is positive, hogging is "
                     "negative. Scale: 1 m = 4.5 kN·m")
    assert diagrams.key_texts(N_, 50.0)[3:5] == ("Tension +", "Compression −")
    assert diagrams.per_metre_text(MY, 50.0) == "1 m = 50 kN·m"  # as the app writes numbers
    assert diagrams.per_metre_text(N_, 0.25) == "1 m = 0.25 kN"
    assert diagrams.key_texts(VZ, 1.0)[2] == "kN"
    assert [force.name for force in diagrams.FORCES] == [
        "Axial force N", "Shear Vy", "Shear Vz", "Torsion T", "Bending moment My",
        "Bending moment Mz"]
    assert diagrams.signed(4.016) == "+4.016" and diagrams.signed(-6.85) == "−6.85"
    assert diagrams.signed(0.0) == "0" and diagrams.signed(float("nan")) == "—"


# ---- labels ----------------------------------------------------------------------------

def overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def test_labels_stand_on_the_side_the_diagram_points_to_without_lying_over_each_other():
    sizes = [(110.0, 22.0)] * 4
    placed = diagrams.place([(200, 200), (700, 200), (450, 300), (450, 100)],
                            [(0, -1), (1, 0), (0, 1), (0, -1)], sizes, (1000, 600))
    assert [side for side, _ in placed] == ["up", "right", "down", "up"]
    for (side, (x, y, w, h)), (px, py) in zip(placed, [(200, 200), (700, 200), (450, 300),
                                                         (450, 100)], strict=True):
        assert (w, h) == (110.0, 22.0)
        if side == "up":
            assert (x + w / 2, y + h + diagrams.STEM) == (px, py)
        elif side == "right":
            assert (x, y + h / 2) == (px + diagrams.STEM, py)
    rects = [rect for _, rect in placed]
    assert not any(overlap(a, b) for i, a in enumerate(rects) for b in rects[i + 1:])


def test_a_label_that_would_lie_over_another_goes_to_another_side_or_is_left_out():
    sizes = [(110.0, 22.0)] * 3
    anchors = [(500, 300), (505, 300), (510, 300)]
    placed = diagrams.place(anchors, [(0, -1)] * 3, sizes, (1000, 600))
    chosen = [p for p in placed if p is not None]
    assert placed[0][0] == "up" and len(chosen) < 3 or placed[1] is not None
    rects = [rect for _, rect in chosen]
    assert not any(overlap(a, b) for i, a in enumerate(rects) for b in rects[i + 1:])
    # None is for the labels that have no room: more important ones come first.
    assert placed[0] is not None


def test_labels_keep_to_the_view_clear_of_the_cards_and_to_their_limit():
    box = (1000, 600)
    off = diagrams.place([(500, 10)], [(0, -1)], [(110.0, 22.0)], box)  # no room above it
    assert off[0][0] == "down"
    foot = diagrams.place([(500, 590)], [(0, 1)], [(110.0, 22.0)], box)  # none below it
    assert foot[0][0] == "up" and foot[0][1][1] + 22 <= 600
    nowhere = diagrams.place([(500, 300)], [(0, 1)], [(110.0, 22.0)], box,
                             avoid=[(0, 0, 1000, 600)])
    assert nowhere == [None]
    outside = diagrams.place([(1500, 300)], [(0, 1)], [(110.0, 22.0)], box)
    assert outside == [None]
    many = diagrams.place([(100 + 200 * i, 300) for i in range(5)], [(0, -1)] * 5,
                          [(110.0, 22.0)] * 5, box, limit=2)
    assert [c is not None for c in many] == [True, True, False, False, False]


def test_peaks_are_the_largest_first_and_one_point_has_one_label():
    project = templates.portal_frame()
    stack = stacked(project)
    found = diagrams.peaks(stack, MY, 1.0)
    # Largest first, to nine figures of the largest: equal values (the beam and the column at
    # their joint) keep member order, whatever their last digits.
    values = [round(abs(p.value) / abs(found[0].value), 9) for p in found]
    assert values == sorted(values, reverse=True)
    places = [(tuple(np.round(p.base, 6)), round(p.value, 6)) for p in found]
    assert len(set(places)) == len(places)
    assert all(np.isclose(np.linalg.norm(p.outward), 1.0) for p in found)
    assert math.isclose(abs(found[0].value), 39.53, abs_tol=0.01)


def test_members_that_meet_where_they_have_the_same_value_give_one_peak_there():
    """The simply supported beam of two members: each has 45 kN·m (w L²/8) at the middle joint."""
    project = templates.simply_supported()
    stack = stacked(project)
    joint = np.array(project.nodes[2])
    found = [p for p in diagrams.peaks(stack, MY, 1.0) if np.allclose(p.base, joint)]
    assert len(found) == 1 and found[0].value == pytest.approx(45.0, rel=1e-6)
    assert len(diagrams.peaks(stack, MY, 1.0)) == 1  # nothing else turns


def test_the_fill_covers_the_area_between_the_member_and_its_diagram():
    """The triangles of the fill, summed, are the trapezoids under the diagram: for each pair of
    neighbouring stations, half the distance between them times the two ordinates."""
    project = templates.portal_frame()
    stack = stacked(project)
    diagram = diagrams.build(stack, MY)
    corner = diagram.points[diagram.fill]
    area = 0.5 * np.linalg.norm(np.cross(corner[:, 1] - corner[:, 0],
                                         corner[:, 2] - corner[:, 0]), axis=1).sum()
    n = len(diagram.points) // 2
    height = np.linalg.norm(diagram.points[n:] - diagram.points[:n], axis=1)
    wanted = 0.0
    for k in range(len(stack.ids)):
        part = stack.member(k)
        wanted += (0.5 * np.diff(stack.x[part]) * (height[part][:-1] + height[part][1:])).sum()
    assert area == pytest.approx(wanted, rel=1e-9) and area > 1.0


def test_values_that_are_round_off_next_to_the_largest_are_nothing_and_smaller_ones_are_not():
    ids = [1, 2]
    offset = np.array([0, 3, 6])
    values = {f.key: np.zeros(6) for f in diagrams.FORCES}
    values["My"] = np.array([0.0, 1e3, 0.0, 0.0, 1e-3, 1e-7])  # N·m: the second member's tiny
    stack = diagrams.Stack(ids, offset, np.tile([0.0, 0.5, 1.0], 2), values,
                           np.zeros((2, 3)), np.tile(np.eye(3), (2, 1, 1)),
                           {"force": 0.0, "moment": 1e3}, 1.0)
    shown = diagrams.cleaned(stack, MY)
    assert shown[1] == pytest.approx(-1.0) and shown[4] == pytest.approx(-1e-6)  # kept
    assert shown[5] == 0.0                                                     # round-off


def test_the_scales_are_round_numbers_to_the_length_unit_shown():
    from flexus.core import units

    my = diagrams.force_named("My")
    for name in units.SYSTEMS:
        units.use(name)
        unit = units.factor("length", units.unit("length"))
        auto = diagrams.auto_per_metre(54.0, 6.0)
        for value in (auto, *diagrams.presets(auto)):
            per_unit = value * unit
            assert diagrams.nice(per_unit) == pytest.approx(per_unit, rel=1e-9), (name, value)
            assert diagrams.nice(per_unit, up=False) == pytest.approx(per_unit, rel=1e-9)
    units.use("US · kip, ft")
    texts = [diagrams.per_metre_text(my, v) for v in diagrams.presets(diagrams.auto_per_metre(
        54.0, 6.0))]
    assert all(t.startswith("1 ft = ") for t in texts) and "1 ft = 3.048 kip·ft" not in texts
