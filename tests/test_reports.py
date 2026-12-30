"""The app's reports (flexus.app.reports), checked against hand calculations."""

import csv
import itertools
import math

import numpy as np
import pytest

from flexus.app import reports, templates
from flexus.app.reports import analyze
from flexus.core import linalg
from flexus.core.units import GRAVITY
from flexus.core.model.project import (MemberDef, MemberLoad, NodeLoad, ProjectError,
                                       SectionDef)
from flexus.fea.mesh import build_section

E, RHO = 200e9, 7850.0  # the examples' structural steel
B, H = 0.1, 0.2         # the cantilever's 100 x 200 rectangle
IY = B * H**3 / 12      # h is vertical on a horizontal member, so this is the strong axis


def test_cantilever_matches_beam_theory():
    p = templates.cantilever()  # 3 m, 10 kN down at the tip
    r = analyze(p)
    assert r.static.displacements[2][2] == pytest.approx(-10e3 * 3.0**3 / (3 * E * IY), rel=1e-9)
    root = r.static.reactions[1]
    assert root[2] == pytest.approx(10e3, rel=1e-9)
    assert abs(root[4]) == pytest.approx(30e3, rel=1e-9)
    assert r.static.peak_stress_member() == (1, pytest.approx(30e3 * (H / 2) / IY, rel=1e-9))


def test_simply_supported_beam_matches_beam_theory():
    p = templates.simply_supported()  # 6 m in two members, 10 kN/m down
    r = analyze(p)
    inertia = 0.1 * 0.3**3 / 12
    midspan = -5 * 10e3 * 6.0**4 / (384 * E * inertia)
    assert r.static.displacements[2][2] == pytest.approx(midspan, rel=1e-9)
    assert r.static.reaction_total[2] == pytest.approx(60e3, rel=1e-9)


def test_column_buckles_at_the_euler_load():
    p = templates.column()  # 5 m, pinned at both ends, 100 kN
    r = analyze(p)
    section = build_section(next(iter(p.sections.values())))
    euler = math.pi**2 * E * section.Iy / 5.0**2
    assert r.buckling.factors[0] * 100e3 == pytest.approx(euler, rel=1e-4)


def test_cantilever_first_natural_frequency():
    p = templates.cantilever()
    p.settings.elements_per_member = 20
    r = analyze(p)
    f1 = 1.875104**2 / (2 * math.pi * 3.0**2) * math.sqrt(E * IY / (RHO * B * H))
    assert r.modal.frequencies[0] == pytest.approx(f1, rel=1e-4)


def test_self_weight():
    p = templates.cantilever()
    p.delete_node_load(2)
    p.self_weight = True
    r = analyze(p)
    weight = RHO * B * H * 3.0 * GRAVITY
    assert r.static.applied == pytest.approx([0.0, 0.0, -weight])
    assert r.static.reaction_total == pytest.approx([0.0, 0.0, weight])


def test_splitting_members_leaves_static_results_unchanged():
    p = templates.portal_frame()
    p.settings.elements_per_member = 1
    coarse = analyze(p, modal=False, buckling=False).static
    p.settings.elements_per_member = 7
    fine = analyze(p, modal=False, buckling=False).static
    for n in p.nodes:
        np.testing.assert_allclose(fine.displacements[n], coarse.displacements[n],
                                   rtol=1e-9, atol=1e-15)


def test_mechanism_is_refused_and_located():
    p = templates.portal_frame()
    p.update_support(1, 1, ("ux", "uz"))
    p.update_support(4, 4, ("ux", "uz"))
    p.members[2].releases = "both"  # pinned bases and a pinned beam: the frame can sway
    with pytest.raises(ProjectError, match="unstable.*movement along X"):
        analyze(p)


def test_flat_frame_without_planar_mode_gets_a_hint():
    p = templates.simply_supported()
    p.settings.planar = False  # nothing now holds it sideways
    with pytest.raises(ProjectError, match="turning on Planar frame"):
        analyze(p)


def test_every_member_pinned_at_a_node():
    p = templates.simply_supported()
    p.members[1].releases = "end"
    p.members[2].releases = "start"
    with pytest.raises(ProjectError, match="Every member is pinned at node 2"):
        analyze(p)


def test_a_part_with_no_support():
    p = templates.cantilever()
    p.add_node(3, (0, 0, 2))
    p.add_node(4, (3, 0, 2))
    p.add_member(2, MemberDef(3, 4, "Rect 100x200", "Steel"))
    with pytest.raises(ProjectError, match="Member 2 is not connected to any support"):
        analyze(p)


def test_loose_nodes():
    p = templates.cantilever()
    p.add_node(9, (5, 0, 0))
    assert any("Left out node 9" in note for note in analyze(p).notes)
    p.add_node_load(9, NodeLoad(fz=-1.0))
    with pytest.raises(ProjectError, match="no member is connected"):
        analyze(p)


def test_planar_mode_needs_the_frame_in_the_xz_plane():
    p = templates.cantilever()
    p.update_node(2, 2, (3, 0.5, 0))
    with pytest.raises(ProjectError, match="Y = 0.5 m"):
        analyze(p)


def test_analyses_that_dont_apply_are_skipped_with_a_note():
    p = templates.cantilever()  # a tip load puts nothing in compression
    p.materials["Steel"].rho = 0.0
    r = analyze(p)
    assert r.static is not None and r.modal is None and r.buckling is None
    assert any(note.startswith("Natural frequencies skipped") for note in r.notes)
    assert any("nothing can buckle" in note for note in r.notes)
    with pytest.raises(ProjectError, match="density"):
        analyze(p, strict=True)


def test_a_frame_with_pinned_member_ends_buckles_too():
    p = templates.portal_frame()
    stiff = analyze(p).buckling.factors[0]
    p.members[2].releases = "both"  # fixed bases keep this one stable
    r = analyze(p)
    assert r.static is not None and r.notes == []
    assert 0 < r.buckling.factors[0] < stiff  # each column now stands by itself


def test_large_model_stability_check():
    """More than DENSE_LIMIT free movements takes the sparse path of the check."""
    p = templates.blank()
    count = 300
    for i in range(count + 1):
        p.add_node(i + 1, (float(i), 0.0, 0.0))
    for i in range(count):
        p.add_member(i + 1, MemberDef(i + 1, i + 2, "Rect 100x200", "Steel"))
    p.add_support(1, ("ux", "uy", "uz", "rx", "ry", "rz"))
    p.add_node_load(count + 1, NodeLoad(fz=-1.0))
    p.settings.elements_per_member = 1
    assert 6 * count > linalg.DENSE_LIMIT
    assert analyze(p, modal=False, buckling=False).static is not None
    p.members[150].releases = "both"
    with pytest.raises(ProjectError, match="unstable"):
        analyze(p, modal=False, buckling=False)


def lifted_frame():
    """A frame of three storeys and four bays whose columns the wind pulls up, while hardly any
    of its beams' load presses them down: nearly all of it is in tension."""
    p = templates.blank()
    p.add_section("Column", SectionDef("pipe", {"d": 0.15, "t": 0.006}))
    p.add_section("Beam", SectionDef("i", {"h": 0.3, "b": 0.15, "tw": 0.007, "tf": 0.011}))
    floors = itertools.product(range(4), range(3), range(3))
    at = {where: node for node, where in enumerate(floors, 1)}
    member = itertools.count(1)
    for (k, i, j), node in at.items():
        p.add_node(node, (6.0 * i, 5.0 * j, 3.5 * k))
        if k == 0:
            p.add_support(node, ("ux", "uy", "uz", "rx", "ry", "rz"))
            continue
        p.add_member(next(member), MemberDef(at[k - 1, i, j], node, "Column", "Steel"))
        for before in ((k, i - 1, j), (k, i, j - 1)):
            if before in at:
                p.add_member(beam := next(member), MemberDef(at[before], node, "Beam", "Steel"))
                p.add_member_load(beam, MemberLoad(wz=-160.0))
        if k == 3:
            p.add_node_load(node, NodeLoad(fz=150e3))
    p.settings.elements_per_member = 3
    return p


def test_a_large_structure_mostly_in_tension_buckles_as_a_dense_solve_has_it(monkeypatch):
    """ARPACK took minutes over this one, or gave it up."""
    p = lifted_frame()
    dense = analyze(p, static=False, modal=False, strict=True).buckling.factors
    monkeypatch.setattr(linalg, "DENSE_LIMIT", 500)
    sparse = analyze(p, static=False, modal=False, strict=True).buckling.factors
    assert len(sparse) == 3 and sparse == pytest.approx(dense, rel=1e-8)
    assert sparse[0] > 100  # there is hardly anything to buckle it


def test_reaction_table_total_balances_the_loads():
    p = templates.space_frame()
    r = analyze(p)
    reactions = next(t for t in reports.tables(r, p) if t.title == "Reactions")
    assert reactions.rows[-1][0] == "Total"
    np.testing.assert_allclose(reactions.rows[-1][1:4], -r.static.applied / 1e3, atol=1e-9)
    assert "The reactions balance the applied loads." in reports.summary(r, p)


def test_csv_export(tmp_path):
    p = templates.portal_frame()
    r = analyze(p)
    path = tmp_path / "results.csv"
    reports.write_csv(r, p, path)
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = [row for row in csv.reader(fh) if row]
    assert rows[0][0].startswith("Flexus")
    firsts = {row[0] for row in rows}
    for title in ("Displacements", "Reactions", "Member forces", "Natural frequencies",
                  "Buckling"):
        assert title in firsts
    total = next(row for row in rows if row[0] == "Total")
    assert float(total[3]) == pytest.approx(-r.static.applied[2] / 1e3, rel=1e-5)
