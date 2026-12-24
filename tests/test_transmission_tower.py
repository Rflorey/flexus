"""The Transmission tower 34 m example: a 132 kV lattice suspension tower in angle sections."""

from collections import Counter

import numpy as np
import pytest

from flexus.app import problems, reports, templates, viz
from flexus.io import native_json


@pytest.fixture(scope="module")
def solved():
    project = templates.transmission_tower()
    return project, reports.analyze(project)


def at(project, nid):
    return np.array(project.nodes[nid])


def test_it_is_the_tower_in_the_examples_menu():
    project = templates.transmission_tower()
    assert project.title == "Transmission tower 34 m" == next(
        name for name, build in templates.EXAMPLES.items() if build is templates.transmission_tower)
    assert (len(project.nodes), len(project.members), len(project.supports)) == (112, 336, 4)
    assert list(project.materials) == ["S355"]
    assert project.materials["S355"].E == 210e9
    assert project.settings.self_weight and not project.settings.planar
    assert Counter(m.section for m in project.members.values()) == {
        "L120x10": 24, "L100x8": 24, "L80x8": 112, "L70x6": 24, "L60x6": 152}
    assert all(0.0 <= m.roll < 180.0 and m.roll == round(m.roll, 2)
               for m in project.members.values())


def test_the_geometry():
    project = templates.transmission_tower()
    corners = {z: sorted(p[:2] for p in project.nodes.values() if p[2] == z and p[1] != 0)
               for z in (0, 18, 20, 30)}
    assert corners[0] == [(-3.5, -3.5), (-3.5, 3.5), (3.5, -3.5), (3.5, 3.5)]  # 7.0 m at the ground
    assert corners[18] == corners[20] == corners[30] == [
        (-1.2, -1.2), (-1.2, 1.2), (1.2, -1.2), (1.2, 1.2)]  # 2.4 m at the waist
    assert project.nodes[1] == (3.5, 3.5, 0.0) and project.nodes[2] == (-3.5, 3.5, 0.0)
    for k in range(7):
        assert project.nodes[4 * k + 1][0] == pytest.approx((7.0 - 4.6 * 3.0 * k / 18) / 2)
    assert project.nodes[112] == (0.0, 0.0, 34.0)
    assert [project.nodes[n] for n in range(106, 112)] == [
        (4.7, 0.0, 20.0), (-4.7, 0.0, 20.0), (5.2, 0.0, 24.0), (-5.2, 0.0, 24.0),
        (4.7, 0.0, 28.0), (-4.7, 0.0, 28.0)]
    assert [project.nodes[n] for n in range(101, 106)] == [
        (0.0, 0.0, z) for z in (18.0, 20.0, 24.0, 28.0, 30.0)]
    assert max(p[2] for p in project.nodes.values()) == 34.0


def test_every_crossing_node_is_on_both_its_diagonals_and_in_its_face():
    project = templates.transmission_tower()
    ends = {}
    for m in project.members.values():
        for n in (m.start, m.end):
            if 53 <= n <= 100:
                ends.setdefault(n, []).append(m)
    assert sorted(ends) == list(range(53, 101))
    for n, around in ends.items():
        assert len(around) == 4
        x = at(project, n)
        # Its four members are two straight diagonals: each end has one opposite it, through x.
        pts = np.array([at(project, k.start if k.end == n else k.end) for k in around])
        for i, a in enumerate(pts):
            straight = [b for j, b in enumerate(pts) if j != i
                        and np.linalg.norm(np.cross(x - a, b - a)) < 1e-9 * np.linalg.norm(b - a)
                        and (x - a) @ (b - a) > 0 and (x - b) @ (a - b) > 0]
            assert len(straight) == 1
        # The four ends are a planar face and the crossing lies in it, between the levels.
        normal = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        normal /= np.linalg.norm(normal)
        assert abs((x - pts[0]) @ normal) < 1e-9
        assert pts[:, 2].min() < x[2] < pts[:, 2].max()


def test_it_stands_on_four_pins_and_hangs_its_wires():
    project = templates.transmission_tower()
    assert project.supports == {n: ("ux", "uy", "uz") for n in (1, 2, 3, 4)}
    assert all(project.nodes[n][2] == 0.0 for n in project.supports)
    assert sorted(project.node_loads) == list(range(106, 113))
    for n in range(106, 112):                      # conductors and their insulator strings
        load = project.node_loads[n]
        assert (load.fx, load.fy, load.fz) == (6e3, 0.0, -7e3)
    apex = project.node_loads[112]                 # the earth wire
    assert (apex.fx, apex.fy, apex.fz) == (2.1e3, 0.0, -2e3)
    assert not project.member_loads


def test_the_angle_helper_against_a_hand_calculation():
    """L60x6 in millimetres: a 60x6 leg and a 6x54 leg on top of it, about the centroid."""
    b, t = 60.0, 6.0
    a1, a2 = b * t, (b - t) * t
    area = a1 + a2                                    # 684
    e = (a1 * t / 2 + a2 * (t + (b - t) / 2)) / area  # centroid's height, 17.2105
    ixx = (b * t ** 3 / 12 + a1 * (t / 2 - e) ** 2
           + t * (b - t) ** 3 / 12 + a2 * (t + (b - t) / 2 - e) ** 2)
    ixz = a1 * (b / 2 - e) * (t / 2 - e) + a2 * (t / 2 - e) * (t + (b - t) / 2 - e)
    section = templates._angle(0.06, 0.006)
    p = section.params
    assert section.shape == "general"
    assert p["A"] == pytest.approx(684e-6)
    assert e == pytest.approx(17.2105, abs=1e-4)
    assert p["Iy"] == pytest.approx((ixx + abs(ixz)) * 1e-12, rel=1e-9)
    assert p["Iz"] == pytest.approx((ixx - abs(ixz)) * 1e-12, rel=1e-9)
    assert p["J"] == pytest.approx((2 * b - t) * t ** 3 / 3 * 1e-12)
    # The heel is the corner farthest from the v axis (along the line of symmetry, 2^0.5 e from
    # the centroid); a toe is farthest from the u axis, b / 2^0.5 across it.
    assert p["cy"] == pytest.approx(2 ** 0.5 * e * 1e-3, rel=1e-9)
    assert p["cz"] == pytest.approx(b / 2 ** 0.5 * 1e-3, rel=1e-9)


def local_y(project, mid):
    return project.member_axes(mid)[1]


def lies_along(axis, wanted):
    """Whether two directions are the same line, within 0.1 degree."""
    wanted = np.asarray(wanted, dtype=float)
    cosine = abs(axis @ wanted) / np.linalg.norm(wanted)
    return np.degrees(np.arccos(min(cosine, 1.0))) < 0.1


def test_the_angles_sit_as_a_tower_sets_them():
    """Local y, the major axis u, runs along the bisector of each angle's two legs."""
    project = templates.transmission_tower()
    # Leg 1 (the (+,+) corner, ground panel): u is horizontal and outward through the corner,
    # made square to the member.
    along = at(project, 5) - at(project, 1)
    along /= np.linalg.norm(along)
    out = np.array([1.0, 1.0, 0.0])
    assert lies_along(local_y(project, 1), out - (out @ along) * along)
    # Member 209: a diagonal of the cage's +Y face (z = 20 to 22 m), from (1.2, 1.2, 20) towards
    # the crossing at (0, 1.2, 21). One leg in the face square to it, (0.64, 0, 0.768), the other
    # pointing in, (0, -1, 0): u is between them.
    assert project.members[209].start == 29 and project.nodes[29] == (1.2, 1.2, 20.0)
    along = np.array([-1.2, 0.0, 1.0]) / np.hypot(1.2, 1.0)
    in_face = np.cross([0.0, 1.0, 0.0], along)
    assert in_face @ [0.0, 0.0, 1.0] > 0 and abs(in_face[1]) < 1e-12
    assert lies_along(local_y(project, 209), in_face - np.array([0.0, 1.0, 0.0]))
    # Member 289: the first plan brace at z = 18 m, from (1.2, 1.2) to the centre: one leg
    # horizontal and square to it, (0.707, -0.707, 0), the other down.
    assert lies_along(local_y(project, 289), [np.sqrt(0.5), -np.sqrt(0.5), -1.0])
    # Member 309: the first lower chord of the z = 20 m arm on +X, (1.2, 1.2, 20) to the tip
    # (4.7, 0, 20), in the arm's +Y side face: one leg square to it in the face (straight
    # down), the other pointing into the arm, (-0.324, -0.946, 0).
    assert project.nodes[project.members[309].end] == (4.7, 0.0, 20.0)
    assert lies_along(local_y(project, 309), [-1.2 / 3.7, -3.5 / 3.7, -1.0])
    # The roll is the angle that does it: the members' own axes, not a hand calculation.
    assert project.members[1].roll != 0.0 and project.members[289].roll != 0.0


def test_it_stands_and_balances(solved):
    project, results = solved
    assert results.notes == []
    assert problems.collect(project, results) == []
    # Self-weight is the members' volumes at 7850 kg/m³, g = 9.80665.
    weight = sum(
        np.linalg.norm(at(project, m.start) - at(project, m.end))
        * project.sections[m.section].params["A"] * 7850.0 * 9.80665
        for m in project.members.values())
    total = results.static.reaction_total
    assert total[0] == pytest.approx(-(6 * 6.0e3 + 2.1e3), rel=1e-6)
    assert total[2] == pytest.approx(6 * 7.0e3 + 2.0e3 + weight, rel=1e-6)
    assert abs(total[1]) < 1e-3
    # The top moves less than H/100, and mostly along the wind.
    nid, movement = results.static.peak_movement()
    assert nid == 112 and movement < 0.34
    assert results.static.displacements[112][0] == pytest.approx(0.03296, abs=0.00001)


def test_it_has_modes_and_buckling(solved):
    _, results = solved
    assert results.modal.frequencies[0] == pytest.approx(3.944, abs=0.001)
    assert results.buckling.factors[0] == pytest.approx(5.309, abs=0.001)


def test_its_model_shows_without_labels_as_too_many_to_read():
    scene = viz.model_scene(templates.transmission_tower())
    assert scene.label_count == 112 + 336 > viz.LABEL_LIMIT


def test_it_saves_and_opens_unchanged(tmp_path):
    project = templates.transmission_tower()
    path = tmp_path / "tower.json"
    native_json.save(project, path)
    assert native_json.to_dict(native_json.load(path)) == native_json.to_dict(project)
