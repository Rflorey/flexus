"""What the Browser lists (flexus.app.browser): the model tree with every entity under its
parts, their counts, the studies and the current study's results, the filter, and the
selection the Browser shares with the 3D view, Properties and the status bar, as the U3
spec's R1, R3, R4, R5 and R6 have them.

They need only NumPy and SciPy, so they run in the core-only CI job too.
"""

import time
from dataclasses import replace

import pytest

from flexus.app import browser, reports, templates, views
from flexus.app.browser import (DEFAULT_OPEN, LazyRows, Row, description, exists, filtered,
                                find, head_of, highlight_of, model_rows, note_row,
                                opened_at_first, part_counts, path_of, result_rows,
                                row_selection, selected_text, study_rows, with_current_case)
from test_envelopes import bridge
from test_load_cases import frame, with_combinations
from together import Together
from flexus.core.model.project import (Combination, Design, LoadCase, MaterialDef, MemberDef,
                                       MemberLoad, NodeLoad, Project, SectionDef, StudyLoads)


def by_label(rows):
    return {row.label: row for row in rows}


def big(count):
    """A project of ``count`` nodes in a line and the members between them, built quickly."""
    project = Project(title="Long")
    project.add_material("Steel", MaterialDef(E=210e9, nu=0.3, rho=7850.0))
    project.add_section("Box", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    project.nodes = {n: (float(n), 0.0, 0.0) for n in range(1, count + 1)}
    project.members = {m: MemberDef(m, m + 1, "Box", "Steel") for m in range(1, count)}
    project.members[count] = MemberDef(count, 1, "Box", "Steel")
    project.supports = {1: ("ux", "uy", "uz", "rx", "ry", "rz")}
    return project


def test_the_parts_are_the_mockups_in_their_order_with_their_icons():
    """P1, R1.1: Geometry, Materials, Sections, Supports, Connections, Loads; no
    Combinations while there are none, nor several load cases to combine; and last, as the
    DesignCode board has it, the design code, which can be selected itself."""
    rows = model_rows(templates.portal_frame())
    assert [(row.key, row.label, row.icon) for row in rows] == [
        (("part", "Geometry"), "Geometry", "geometry"),
        (("part", "Materials"), "Materials", "material"),
        (("part", "Sections"), "Sections", "section"),
        (("part", "Supports"), "Supports", "support"),
        (("part", "Connections"), "Connections", "connection"),
        (("part", "Loads"), "Loads", "load"),
        (("part", "Design"), "Design", "design")]
    assert [row.kind for row in rows] == ["group"] * 4 + ["entity", "group", "entity"]
    assert all(row.selects is None and row.subtitle == "" for row in rows[:-1])
    assert (rows[-1].selects, rows[-1].subtitle, rows[-1].children) == (("design", None), "", ())


@pytest.mark.parametrize("code, short, tip, subtitle", [
    ("en-1993", "EN 1993-1-1", "EN 1993-1-1:2005", "EN 1993-1-1 · steel members"),
    ("aisc-lrfd", "AISC 360-22", "AISC 360-22, LRFD", "AISC 360-22 · steel members"),
    ("aisc-asd", "AISC 360-22", "AISC 360-22, ASD", "AISC 360-22 · steel members"),
    ("", "no code", "No design code chosen", "The code that steel members are checked to")])
def test_the_design_row_says_the_code_and_stands_for_it(code, short, tip, subtitle):
    project = templates.portal_frame()
    project.set_design(Design(code))
    row, design = model_rows(project)[-1], ("design", None)
    assert (row.label, row.count, row.selects) == ("Design", short, design)
    assert row.tip == f"{tip}. Double-click to open the Member design table."
    assert exists(design, project) and highlight_of(design, project) is None
    assert head_of(design, project) == ("design", "Design", subtitle)
    assert selected_text(design, project) == "Design selected"
    assert browser.TABLE_OF[row.key] == "member_design"
    # nothing is under it for the table's rows to be found in
    assert "member_design" not in browser.SOURCE_OF


def test_part_counts_say_one_and_many_and_count_self_weight():
    """P2, R1.2, D4: as U2's, but Loads counts Self-weight while it is on: the portal
    frame's "2 loads" are "3 loads"; a single material by name, two by number; releases
    per end."""
    portal = templates.portal_frame()
    assert part_counts(portal) == {"Geometry": "3 members · 4 nodes", "Materials": "Steel",
                                   "Sections": "2", "Supports": "2",
                                   "Connections": "0 releases", "Loads": "3 loads",
                                   "Design": "no code"}
    portal.self_weight = False
    assert part_counts(portal)["Loads"] == "2 loads"
    assert part_counts(templates.space_frame())["Loads"] == "4 loads"
    project = Project()
    project.nodes = {1: (0.0, 0.0, 0.0), 2: (3.0, 0.0, 0.0)}
    project.materials = {"S355 steel": MaterialDef(E=210e9, nu=0.3)}
    project.sections = {"Box": SectionDef(shape="rectangle", params={"b": 0.1, "h": 0.2})}

    def member(releases):
        return MemberDef(start=1, end=2, section="Box", material="S355 steel", releases=releases)

    project.members = {1: member("both")}
    counts = part_counts(project)
    assert counts["Geometry"] == "1 member · 2 nodes" and counts["Materials"] == "S355 steel"
    assert counts["Connections"] == "2 releases" and counts["Loads"] == "0 loads"
    project.members = {1: member("end")}
    assert part_counts(project)["Connections"] == "1 release"
    project.members = {1: member("start"), 2: member("end"), 3: member("both"),
                       4: member("none")}
    assert part_counts(project)["Connections"] == "4 releases"
    project.materials["Concrete"] = MaterialDef(E=30e9, nu=0.2)
    assert part_counts(project)["Materials"] == "2"
    project.node_loads = {1: NodeLoad(fz=-1.0)}
    assert part_counts(project)["Loads"] == "1 load"


def test_geometry_holds_every_node_and_member_by_number():
    """P3, R1.3: Nodes and Members, each with its count; their rows by number, whatever
    order the project holds them in, each saying where the node is or the member's
    section, and selecting it."""
    project = templates.portal_frame()
    project.nodes = {4: project.nodes[4], 2: project.nodes[2], 1: project.nodes[1],
                     3: (6.0, -1.5, 4.0)}
    geometry = model_rows(project)[0]
    nodes, members = geometry.children
    assert (nodes.key, nodes.label, nodes.icon, nodes.kind, nodes.count) == (
        ("group", "Nodes"), "Nodes", "pickNode", "group", "4")
    assert (members.key, members.label, members.icon, members.count) == (
        ("group", "Members"), "Members", "member", "3")
    assert [row.label for row in nodes.children] == ["Node 1", "Node 2", "Node 3", "Node 4"]
    node = nodes.children[2]
    assert (node.key, node.count, node.icon, node.selects, node.tip, node.kind) == (
        ("node", 3), "(6, −1.5, 4)", "pickNode", ("node", 3), "Node 3 at (6, −1.5, 4) m",
        "entity")
    member = members.children[1]
    assert (member.key, member.label, member.count, member.icon, member.selects) == (
        ("member", 2), "Member 2", "IPE 300", "member", ("member", 2))
    assert member.tip == "Member 2: node 2 to 3, 6.185 m, IPE 300, Steel"
    assert members.children[-1].label == "Member 3" and len(members.children) == 3
    assert all(not row.children for row in nodes.children)


def test_a_section_has_its_shapes_icon():
    """P4, R1.3: a pipe is the mockups' CHS, an I or typed-in section their IPE, a square tube
    their HSS (MemberDesignAisc), and any other shape as the section calculator lists it; no
    right text; each selects itself."""
    project = templates.blank()
    project.add_section("Pipe", SectionDef("pipe", {"d": 0.1683, "t": 0.0071}))
    project.add_section("Bar", SectionDef("circle", {"d": 0.05}))
    project.add_section("IPE 300", SectionDef(templates.IPE_300.shape,
                                              dict(templates.IPE_300.params)))
    project.add_section("Typed", SectionDef("general", {"A": 1e-3, "Iy": 2e-6, "Iz": 1e-6,
                                                        "J": 5e-7}))
    sections = model_rows(project)[2]
    assert [(row.label, row.icon, row.count) for row in sections.children] == [
        ("Rect 100x200", "secRect", ""), ("Pipe", "chs", ""), ("Bar", "secCircle", ""),
        ("IPE 300", "section", ""), ("Typed", "section", "")]
    office, tower = (model_rows(example())[2].children
                     for example in (templates.office_frame, templates.transmission_tower))
    icons = {row.label: row.icon for row in office}
    assert icons["HSS5x5x1/4"] == "secBox" and icons["W18x35"] == "section"
    assert {row.icon for row in tower} == {"secAngle"}
    assert sections.children[3].selects == ("section", "IPE 300")
    # IPE 300's sizes without its designation: the size in words
    assert sections.children[3].tip == "IPE 300: I 300 × 150 × 7.1 × 10.7 mm. Used by 0 members."
    assert sections.children[4].tip == "Typed: typed-in properties. Used by 0 members."
    assert sections.children[0].tip == "Rect 100x200: 100 × 200 mm. Used by 0 members."
    portal = model_rows(templates.portal_frame())
    # the catalogue's HEB 200, named after itself, isn't said twice
    assert by_label(portal[2].children)["HEB 200"].tip == "HEB 200. Used by 2 members."
    (steel,) = portal[1].children
    assert (steel.label, steel.icon, steel.count, steel.selects) == ("Steel", "material", "",
                                                                     ("material", "Steel"))
    assert steel.tip == "Steel: E 200 GPa, ν 0.3, ρ 7850 kg/m³. Used by 3 members."


def test_supports_connections_and_loads_stand_for_their_node_or_member():
    """P5, R1.3, R3.2: a support's type, planar too; a release's ends; each load's
    components, forces in kN and moments in kN·m, a member's in its axes; Self-weight
    first, only while on."""
    project = templates.portal_frame()
    project.add_node(5, (3.0, 0.0, 6.0))
    project.add_node(6, (3.0, 0.0, 8.0))
    project.add_node(7, (9.0, 0.0, 4.0))
    project.add_support(6, ("ux", "uz"))
    project.add_support(5, ("uz",))
    project.add_support(7, ("uz", "ry"))  # planar: Custom
    project.add_member(4, MemberDef(3, 5, "IPE 300", "Steel", releases="both"))
    project.add_member(5, MemberDef(5, 6, "IPE 300", "Steel", releases="start"))
    project.add_member(6, MemberDef(3, 7, "IPE 300", "Steel", releases="end"))
    project.add_node_load(5, NodeLoad(fx=5e3, fz=-10e3, my=2e3))
    project.add_member_load(4, MemberLoad(wz=-5e3, axes="local"))
    rows = by_label(model_rows(project))
    assert [(row.label, row.count, row.selects, row.icon) for row in rows["Supports"].children] == [
        ("Node 1", "Fixed", ("node", 1), "support"), ("Node 4", "Fixed", ("node", 4), "support"),
        ("Node 5", "Roller", ("node", 5), "support"), ("Node 6", "Pinned", ("node", 6), "support"),
        ("Node 7", "Custom", ("node", 7), "support")]
    assert rows["Supports"].children[3].tip == "Node 6: Pinned"
    assert [(row.label, row.count, row.selects) for row in rows["Connections"].children] == [
        ("Member 4", "both ends", ("member", 4)), ("Member 5", "start", ("member", 5)),
        ("Member 6", "end", ("member", 6))]
    assert rows["Connections"].count == "4 releases" and rows["Connections"].kind == "group"
    assert rows["Connections"].children[1].tip == "Member 5: released at the start"
    loads = rows["Loads"]
    assert [(row.label, row.count, row.icon, row.selects) for row in loads.children] == [
        ("Self-weight", "", "weight", ("self_weight", None)),
        ("Node 2", "Fx 10 kN", "load", ("node", 2)),
        ("Node 5", "Fx 5, Fz −10 kN · My 2 kN·m", "load", ("node", 5)),
        ("Member 2", "wz −15 kN/m", "crowd", ("member", 2)),
        ("Member 4", "local wz −5 kN/m", "crowd", ("member", 4))]
    assert loads.children[2].tip == "Node 5: Fx 5, Fz −10 kN · My 2 kN·m"
    assert loads.children[4].tip == ("Member 4: local wz −5 kN/m, along the whole member, in "
                                     "member axes")
    assert loads.children[3].tip.endswith("in global axes")
    project.self_weight = False
    assert by_label(model_rows(project))["Loads"].children[0].label == "Node 2"


def test_a_part_with_nothing_under_it_is_no_group():
    """P6, R1.5: Connections with "0 releases" has no chevron and can't open; a blank
    project's Geometry, Supports and Loads neither."""
    rows = by_label(model_rows(templates.portal_frame()))
    assert rows["Connections"].kind == "entity" and len(rows["Connections"].children) == 0
    assert rows["Connections"].count == "0 releases" and not rows["Connections"].acts
    blank = by_label(model_rows(templates.blank()))
    assert [blank[name].kind for name in ("Geometry", "Materials", "Sections", "Supports",
                                          "Connections", "Loads")] == [
        "entity", "group", "group", "entity", "entity", "entity"]
    assert rows["Sections"].acts and rows["Sections"].kind == "group"


def test_a_large_model_makes_its_rows_only_when_asked():
    """P7, R1.4: 20,000 nodes and members: the tree is made quickly, and no node or member
    row until one is asked for, which is found by bisection."""
    project = big(20_000)
    made = []
    took = []
    for _ in range(3):  # the fastest of three, so a busy machine's pause doesn't count
        start = time.perf_counter()
        rows = model_rows(project)
        took.append(time.perf_counter() - start)
    assert min(took) < 0.25, took  # 50 ms here; CI's machines are slower
    nodes, members = rows[0].children
    assert isinstance(members.children, LazyRows) and len(members.children) == 20_000
    lazy = LazyRows([("x", n) for n in range(5)], lambda key: made.append(key) or Row(key, "x"))
    assert made == [] and len(lazy) == 5
    assert lazy[3].key == ("x", 3) and made == [("x", 3)]
    assert lazy[3].key == ("x", 3) and made == [("x", 3)]  # kept, not made again
    assert lazy[-1].key == ("x", 4) and [row.key for row in lazy[1:3]] == [("x", 1), ("x", 2)]
    assert members.children.index_of(("member", 19_999)) == 19_998
    assert members.children.index_of(("member", 20_001)) is None
    assert members.children.find(("member", 7)) == 6 and nodes.children.find(("member", 7)) is None
    assert members.children[19_999].label == "Member 20000"
    assert path_of(rows, ("member", 12_345)) == (0, 1, 12_344)
    assert find(rows, ("node", 1)) == [(0, 0, 0), (3, 0)]


def test_sections_and_loads_open_at_first_when_short():
    """P8, R1.6, D9: Sections and Loads, each if it holds no more than 10 rows."""
    project = templates.portal_frame()
    assert DEFAULT_OPEN == 10
    assert opened_at_first(model_rows(project)) == {("part", "Sections"), ("part", "Loads")}
    for n in range(8):  # 2 sections, then 10
        project.add_section(f"S{n}", SectionDef("circle", {"d": 0.01 * (n + 1)}))
    assert opened_at_first(model_rows(project)) == {("part", "Sections"), ("part", "Loads")}
    project.add_section("S8", SectionDef("circle", {"d": 0.5}))  # 11
    assert opened_at_first(model_rows(project)) == {("part", "Loads")}
    assert opened_at_first(model_rows(templates.blank())) == {("part", "Sections")}


def test_each_studys_rows_its_mark_and_current_line():
    """R4.4: the current study spells its state on a second line, the others a mark; a
    study not run has none."""
    project = templates.portal_frame()
    results = reports.analyze(project)
    runs = Together()
    rows = study_rows(runs.studies(project, None), 2)
    assert [(row.key, row.label, row.icon, row.kind, row.mark, row.current, row.subtitle)
            for row in rows] == [
        (("study", 1), "Static — All loads", "sStatic", "study", "", False, ""),
        (("study", 2), "Modal — 6 modes", "sModal", "study", "", True,
         "Not run · press Run (F5)"),
        (("study", 3), "Buckling — All loads", "sBuckling", "study", "", False, "")]
    runs.started()
    runs.finished(results)
    rows = study_rows(runs.studies(project, results), 1)
    assert [row.mark for row in rows] == ["done", "done", "done"]  # the current: its dot
    assert rows[0].subtitle == "Finished · 24 elements" and rows[0].current
    assert rows[1].tip == "Modal — 6 modes: Finished · 6/6 modes"
    assert description(rows[0]) == "Finished · 24 elements, current study"
    assert description(rows[1]) == "Finished"
    assert description(study_rows(Together().studies(project, None), 1)[1]) == "Not run"


def test_each_studys_results():
    """P11, R5.2: static's five rows; the modes as a group saying the mode the 3D view
    shows, with a row for each; buckling's load factors; one mode "Mode 1"."""
    project = templates.portal_frame()
    results = reports.analyze(project)
    static = result_rows(1, "static", results, {})
    assert [(row.key, row.label, row.icon, row.kind) for row in static] == [
        (("result", 1, "deflected"), "Deflected shape", "deformed", "result"),
        (("result", 1, "stress"), "Stress", "stress", "result"),
        (("table", 1, "Displacements"), "Displacements", "disp", "result"),
        (("table", 1, "Member forces"), "Member forces", "forces", "result"),
        (("table", 1, "Reactions"), "Reactions", "reactions", "result")]
    assert static[4].tip == "Show the Reactions table in the bottom panel"
    assert static[0].tip == "Show the deflected shape in the 3D view"
    frequencies = [float(f) for f in results.modal.frequencies]
    modes, table = result_rows(2, "modal", results, {views.MODES: 1, views.BUCKLING: 0})
    assert (modes.key, modes.label, modes.icon, modes.kind) == (("modes", 2),
                                                                "Modes 1–6", "sModal", "group")
    assert modes.subtitle == f"current: 2, f = {browser.units.fmt(frequencies[1])} Hz"
    assert [(row.key, row.label, row.count, row.kind) for row in modes.children] == [
        (("mode", 2, k), f"Mode {k}", f"{browser.units.fmt(f)} Hz", "result")
        for k, f in enumerate(frequencies, 1)]
    assert modes.children[2].tip == "Show mode 3 in the 3D view"
    assert (table.key, table.label, table.icon) == (("table", 2, "Natural frequencies"),
                                                    "Natural frequencies", "csv")
    factors = [float(f) for f in results.buckling.factors]
    buckling, table = result_rows(3, "buckling", results, {views.BUCKLING: 2})
    assert buckling.label == "Buckling modes 1–3"
    assert buckling.subtitle == f"current: 3, λ = {browser.units.fmt(factors[2])}"
    assert buckling.children[0].count == f"λ = {browser.units.fmt(factors[0])}"
    assert (table.key, table.label) == (("table", 3, "Buckling"), "Load factors")
    project.settings.modes = 1
    one = reports.analyze(project)
    assert result_rows(2, "modal", one, {})[0].label == "Mode 1"
    assert result_rows(2, "modal", None, {}) == () == result_rows(1, "static", None, {})
    skipped = reports.analyze(templates.cantilever())
    assert result_rows(3, "buckling", skipped, {}) == ()


def test_member_forces_is_current_while_the_3d_view_draws_a_force():
    """The Diagrams, Undo and Envelope mockups: its row is lit while a diagram of any force is
    drawn, out of date too, and no result's is over another view."""
    results = reports.analyze(templates.portal_frame())
    plain = result_rows(1, "static", results, {})
    for view in views.FORCES:
        rows = result_rows(1, "static", results, {}, view=view)
        assert [row.label for row in rows if row.lit] == ["Member forces"], view
        assert [replace(row, current=False) for row in rows] == list(plain)
        assert description(rows[3]) == "in the 3D view" and description(rows[4]) == ""
    greyed = result_rows(1, "static", results, {}, True, views.FORCES[0])
    assert greyed[3].lit and greyed[3].muted
    for view in (None, views.MODEL, views.DEFLECTED, views.STRESS):
        assert result_rows(1, "static", results, {}, view=view) == plain, view


def test_the_tables_of_an_envelopes_results_are_listed():
    results = reports.analyze(with_combinations(), modal=False,
                              loads=StudyLoads("envelope", "strength"))
    labels = {kind: {row.label for row in result_rows(1, kind, results, {})}
              for kind in ("static", "buckling", "modal")}
    assert labels["static"] >= {"Displacements", "Member forces", "Reactions"}
    assert "Load factors" in labels["buckling"] and not labels["modal"]


def test_a_note_says_why_there_are_no_results():
    """R4.4: RESULTS' note row for the current study without results."""
    project = templates.portal_frame()
    study = Together().studies(project, None)[0]
    note = note_row(study)
    assert (note.key, note.label, note.kind, note.tip) == (
        ("note", "results"), "Press Run (F5) to see results.", "note",
        "Press Run (F5) to see results.")
    assert not note.acts


def test_the_filter_keeps_matches_their_groups_and_headings():
    """P13, R6.2: in any case; a match's groups, holding only it, opened; a matching group
    with its rows as they were; headings only over a section with a match; nothing, a note
    saying so."""
    project = templates.portal_frame()
    results = reports.analyze(project)
    runs = Together()
    runs.started()
    runs.finished(results)
    rows = (*model_rows(project), browser.heading("Studies"),
            *study_rows(runs.studies(project, results), 1),
            browser.heading("Results", "All loads"), *result_rows(1, "static", results, {}))
    shown, opened = filtered(rows, "IPE")
    assert [row.label for row in shown] == ["Sections"]
    assert [row.label for row in shown[0].children] == ["IPE 300"]
    assert opened == {("part", "Sections")}
    shown, opened = filtered(rows, "ipe")
    assert [row.label for row in shown] == ["Sections"]
    shown, opened = filtered(rows, "LOAD")
    assert [row.label for row in shown] == ["Loads", "Studies", "Static — All loads",
                                            "Buckling — All loads"]
    assert [row.label for row in shown[0].children] == ["Self-weight", "Node 2", "Member 2"]
    assert opened == set()  # the group matches itself: as it was
    shown, opened = filtered(rows, "member")
    assert [row.label for row in shown] == ["Geometry", "Loads", "Results", "Member forces"]
    assert [row.label for row in shown[0].children] == ["Members"]  # a group that matches
    assert opened == {("part", "Geometry"), ("part", "Loads")}
    assert [row.label for row in shown[1].children] == ["Member 2"]
    shown, opened = filtered(rows, "node 3")
    assert [row.label for row in shown] == ["Geometry"]
    assert [row.label for row in shown[0].children[0].children] == ["Node 3"]
    assert opened == {("part", "Geometry"), ("group", "Nodes")}
    assert find(shown, ("node", 3)) == [(0, 0, 0)]
    (note,), opened = filtered(rows, "zzz")
    assert (note.label, note.kind, opened) == ("Nothing matches “zzz”.", "note", set())
    assert filtered(rows, "studies")[0][0].label == "Nothing matches “studies”."


def test_the_filter_is_quick_over_a_large_model():
    """P13, R6.3: over 40,000 names."""
    rows = model_rows(big(20_000))
    start = time.perf_counter()
    shown, opened = filtered(rows, "member 1999")
    took = time.perf_counter() - start
    assert took < 0.3, took  # 60 ms allowed here; CI's machines are slower
    assert [row.label for row in shown[0].children[0].children] == [
        "Member 1999", *(f"Member 1999{n}" for n in range(10))]
    assert opened == {("part", "Geometry"), ("group", "Members")}


def test_no_selection_is_found_on_no_row():
    """P12: find() of None is nothing, though a row that stands for nothing has selects None
    too."""
    rows = model_rows(templates.portal_frame())
    assert any(row.selects is None for row in rows)
    assert find(rows, None) == []


def test_a_selection_highlights_heads_and_counts():
    """P12, R3.5, R3.6: what the 3D view marks, the status bar says and Properties heads,
    for each kind; and whether it is still there after an edit."""
    project = templates.portal_frame()
    assert highlight_of(("node", 3), project) == ("node", 3)
    assert highlight_of(("member", 2), project) == ("member", 2)
    assert highlight_of(("section", "HEB 200"), project) == ("members", (1, 3))
    assert highlight_of(("material", "Steel"), project) == ("members", (1, 2, 3))
    assert highlight_of(("self_weight", None), project) is None
    assert highlight_of(None, project) is None and highlight_of(("node", 99), project) is None
    assert [selected_text(s, project) for s in (
        ("node", 3), ("member", 2), ("section", "HEB 200"), ("section", "IPE 300"),
        ("material", "Steel"), ("self_weight", None), None)] == [
        "1 node selected", "1 member selected", "2 members selected", "1 member selected",
        "3 members selected", "", ""]
    assert head_of(("node", 3), project) == ("pickNode", "Node 3", "At (6, 0, 4) m")
    assert head_of(("member", 2), project) == ("member", "Member 2",
                                               "Node 2 to 3 · 6 m · IPE 300")
    assert head_of(("section", "IPE 300"), project) == (
        "section", "IPE 300", "Section · IPE 300 · 1 member")
    assert head_of(("material", "Steel"), project) == (
        "material", "Steel", "Material · E 200 GPa · 3 members")
    assert head_of(("self_weight", None), project) == (
        "weight", "Self-weight", "Gravity on every member, downwards (−Z)")
    assert head_of(None, project) is None
    project.add_section("Pipe", SectionDef("pipe", {"d": 0.2, "t": 0.01}))
    assert head_of(("section", "Pipe"), project)[0] == "chs"
    assert selected_text(("section", "Pipe"), project) == ""  # no member uses it
    assert highlight_of(("section", "Pipe"), project) == ("members", ())
    # After an edit: a section renamed, a member deleted, Self-weight turned off.
    project.update_section("IPE 300", "IPE 330", project.sections["IPE 300"])
    project.delete_member(2)
    project.self_weight = False
    assert [exists(s, project) for s in (("section", "IPE 300"), ("section", "IPE 330"),
                                         ("member", 2), ("member", 3), ("node", 2),
                                         ("material", "Steel"), ("self_weight", None),
                                         ("joint", "R2"), None)] == [
        False, True, False, True, True, True, False, False, False]


def test_screen_readers_hear_each_rows_right_text_second_line_and_state():
    """R10: a row's description."""
    rows = by_label(model_rows(templates.portal_frame()))
    assert description(rows["Geometry"]) == "3 members · 4 nodes"
    section = rows["Sections"].children[1]
    assert description(section, selected=True) == "selected"
    assert description(Row(("x",), "Boom", count="flexible", subtitle="12 modes")) == (
        "flexible, 12 modes")


@pytest.mark.parametrize("name", list(templates.EXAMPLES))
def test_every_example_lists_its_rows_whole(name):
    """Each row of each example made, as a screen shows them all."""
    project = templates.EXAMPLES[name]()

    def walk(rows):
        for row in rows:
            assert row.label and (row.kind != "group" or len(row.children))
            walk(row.children)

    walk(model_rows(project))
    assert [(row.label, row.count) for row in model_rows(project)] == list(
        part_counts(project).items())


# ---- several load cases, and combinations --------------------------------------------------------

def test_loads_lists_the_load_cases_and_combinations_comes_after_it():
    """The LoadCases and Combinations boards: a row for each load case, its icon by what it holds
    or its type, the current one with a dot; the combinations under what they are for, each
    with its sum, and in its tip where its factors come from."""
    project = bridge()
    project.current_case = 3
    rows = model_rows(project)
    assert [row.label for row in rows[-3:]] == ["Loads", "Combinations", "Design"]
    loads, combinations = rows[-3:-1]
    assert (loads.count, combinations.count) == ("3 load cases", "15 combinations")
    assert [(row.key, row.label, row.icon, row.count, row.selects, row.current, row.kind)
            for row in loads.children] == [
        (("case", 1), "Self-weight", "weight", "own weight", ("load_case", 1), False, "entity"),
        (("case", 2), "Crowd 5 kN/m²", "crowd", "24 loads", ("load_case", 2), False, "group"),
        (("case", 3), "Wind", "wind", "23 loads", ("load_case", 3), True, "group")]
    assert loads.children[1].tip == "Crowd 5 kN/m²: live load case, 24 loads."
    assert loads.children[2].tip == "Wind: wind load case, 23 loads. New loads go into it."
    first = loads.children[2].children[0]
    assert (first.label, first.count, first.icon) == ("Member 1", "wy 0.6 kN/m", "crowd")
    assert (combinations.icon, combinations.kind) == ("combo", "group")
    assert [(row.label, row.count, row.icon, row.kind) for row in combinations.children] == [
        ("Strength (ULS)", "10", "", "group"), ("Service (SLS)", "5", "", "group")]
    strength, service = (group.children for group in combinations.children)
    assert [(row.label, row.count) for row in strength[:3]] == [
        ("ULS-1", "1.35 G + 1.5 Q + 0.9 W"), ("ULS-2", "1.35 G + 1.05 Q + 1.5 W"),
        ("ULS-3", "1.35 G + 1.5 Q")]
    assert (strength[0].selects, strength[0].icon, strength[0].mono) == (("combination", 1), "",
                                                                         True)
    assert strength[0].tip == "ULS-1: 1.35 G + 1.5 Q + 0.9 W\n6.10 · Crowd leads"
    assert service[-1].tip == "SLS-5: 1 G\n6.14b · Dead load alone"


def test_a_load_case_lists_its_own_weight_first_if_it_has_loads_too():
    project = frame()
    wind = project.load_cases[3]
    project.update_load_case(3, LoadCase("Wind", "wind", self_weight=True,
                                         node_loads=wind.node_loads))
    project.add_load_case(LoadCase("Snow", "snow"))
    project.add_load_case(LoadCase("Roof", "roof_live"))
    rows = by_label(model_rows(project))["Loads"].children
    assert [(row.label, row.icon, row.count) for row in rows] == [
        ("Self-weight", "weight", "own weight"), ("Floor 5 kN/m²", "crowd", "1 load"),
        ("Wind", "wind", "own weight, 1 load"), ("Snow", "load", "no loads"),
        ("Roof", "crowd", "no loads")]
    assert [(row.label, row.count) for row in rows[2].children] == [("Self-weight", ""),
                                                                   ("Node 2", "Fx 10 kN")]


def test_a_purpose_with_no_combinations_is_not_listed():
    project = templates.portal_frame()
    project.add_combination(Combination("Lift", "service", {1: 1.1}))
    project.add_combination(Combination("Nothing", "service", {}))
    rows = by_label(model_rows(project))  # one load case, but a combination: both are listed
    assert (rows["Loads"].count, rows["Combinations"].count) == ("1 load case", "2 combinations")
    assert [row.label for row in rows["Loads"].children] == ["Load case 1"]
    (service,) = rows["Combinations"].children
    assert [(row.label, row.count) for row in service.children] == [("Lift", "1.1 F"),
                                                                    ("Nothing", "no loads")]
    project.combinations.clear()
    project.add_load_case(LoadCase("Wind", "wind"))
    combinations = by_label(model_rows(project))["Combinations"]
    assert (combinations.count, combinations.kind) == ("0 combinations", "entity")


def test_a_thousand_combinations_are_listed_quickly():
    project = frame()
    project.combinations = {n: Combination(f"ULS-{n}", "strength", {1: 1.35, 2: n / 100})
                            for n in range(1000, 0, -1)}
    took = []
    for _ in range(3):
        start = time.perf_counter()
        rows = model_rows(project)
        found = find(rows, ("combination", 7))
        took.append(time.perf_counter() - start)
    assert min(took) < 0.1, took  # 2 ms here; CI's machines are slower
    assert found == [(6, 0, 993)]  # in the project's order, not their numbers'
    assert rows[6].children[0].children[993].label == "ULS-7"


def test_another_current_load_case_changes_only_the_two_cases_rows():
    project = bridge()
    rows = model_rows(project)
    project.current_case = 2
    changed = with_current_case(rows, project)
    assert [row.current for row in changed[5].children] == [False, True, False]
    assert [row.tip.endswith("New loads go into it.") for row in changed[5].children] == [
        False, True, False]
    assert all(changed[n] is rows[n] for n in (0, 1, 2, 3, 4, 6))
    assert changed[5].children[0] is rows[5].children[0]
    assert changed[5].children[1].children is rows[5].children[1].children
    portal = templates.portal_frame()
    rows = model_rows(portal)
    assert all(a is b for a, b in zip(with_current_case(rows, portal), rows, strict=True))


def test_the_filter_finds_loads_in_closed_load_cases_and_combinations():
    project = bridge()
    rows = model_rows(project)
    shown, opened = filtered(rows, "member 12")
    assert [row.label for row in shown] == ["Geometry", "Loads"]
    assert [(row.label, [load.label for load in row.children]) for row in shown[1].children] == [
        ("Crowd 5 kN/m²", ["Member 12"]), ("Wind", ["Member 12"])]
    assert opened == {("part", "Geometry"), ("group", "Members"), ("part", "Loads"), ("case", 2),
                      ("case", 3)}
    shown, opened = filtered(rows, "wind")
    assert [row.label for row in shown] == ["Loads"] and opened == {("part", "Loads")}
    assert [row.label for row in shown[0].children] == ["Wind"]
    assert len(shown[0].children[0].children) == 23  # a group that matches: as it was
    shown, opened = filtered(rows, "uls-1")
    (strength,) = shown[0].children
    assert [row.label for row in strength.children] == ["ULS-1", "ULS-10"]
    assert opened == {("part", "Combinations"), ("combinations", "strength")}


def test_load_cases_combinations_and_their_loads_are_found_and_said():
    """What stands for each selection, what the status bar and a screen reader say of it, how
    Properties heads it, and what the 3D view marks: nothing."""
    project = bridge()
    rows = model_rows(project)
    case, combination = ("load_case", 3), ("combination", 12)
    assert (find(rows, case), find(rows, combination)) == ([(5, 2)], [(6, 1, 1)])
    assert path_of(rows, ("case", 2)) == (5, 1) and path_of(rows, ("combination", 12)) == (6, 1, 1)
    assert find(rows, ("member_load", (3, 1))) == [(5, 2, 0)]
    assert find(rows, ("member", 1)) == [(0, 1, 0), (5, 1, 0), (5, 2, 0)]
    assert row_selection(rows[5].children[2]) == case
    assert row_selection(rows[5].children[2].children[0]) == ("member_load", (3, 1))
    assert row_selection(rows[6].children[0]) is None
    assert [exists(s, project) for s in (case, ("load_case", 9), combination, ("combination", 99),
                                         ("member_load", (3, 1)), ("member_load", (1, 1)))] == [
        True, False, True, False, True, False]
    assert highlight_of(case, project) is None and highlight_of(combination, project) is None
    assert highlight_of(("member_load", (3, 1)), project) == ("member", 1)
    assert [selected_text(s, project) for s in (case, combination)] == ["Wind selected",
                                                                       "SLS-2 selected"]
    assert head_of(("load_case", 1), project) == ("load", "Self-weight", "Load case · own weight")
    assert head_of(case, project) == ("load", "Wind", "Load case · 23 loads")
    assert head_of(combination, project) == ("combo", "SLS-2", "Combination · service")
    assert description(rows[5].children[0]) == "own weight"
    assert description(rows[5].children[2], selected=True) == (
        "23 loads, current load case, selected")
    assert description(rows[6].children[1].children[1]) == "1 G + 0.7 Q + 1 W"
