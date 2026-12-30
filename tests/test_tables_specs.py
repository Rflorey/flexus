"""The input tables and their forms, without a UI toolkit (flexus.app.tables): what each
shows, reads and refuses, and the edits it makes through a project session.

They need only NumPy and SciPy, so they run in the core-only CI job too. Where Tk is
installed, the tables are also checked against the Tk app's own input tabs, whose methods
run here on a stand-in for their widgets (TkForm): the same projects show the same text,
and the same typing makes the same edit, or the same refusal, in the same words.
"""

import re
from dataclasses import asdict, replace
from types import SimpleNamespace

import pytest

from flexus.app import tables, templates
from flexus.app.session import Event, ProjectSession, copy_project
from flexus.app.tables import CellError, Question, Selection
from flexus.core.dofs import DOF_NAMES
from flexus.core.model.project import (SHAPE_PARAMS, Combination, LoadCase, MaterialDef,
                                       MemberDef, MemberLoad, NodeLoad, Project, ProjectError,
                                       SectionDef)
from test_load_cases import frame, with_combinations

NODES, MEMBERS, SECTIONS, MATERIALS, SUPPORTS, NODE_LOADS, MEMBER_LOADS = tables.SPECS


def says(error, message):
    """pytest.raises for ``error`` with exactly ``message``."""
    return pytest.raises(error, match=f"^{re.escape(message)}$")


def varied(planar=True):
    """The portal frame example, with a little of everything else a table shows: each
    section shape, a section no member uses, end releases, rolled members with shear,
    supports of each type, coordinates to many figures and to less than a millimetre, and
    loads in both axes."""
    p = templates.portal_frame()
    p.settings.planar = planar
    p.add_section("Rect 100x200", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    p.add_section("Bar 50", SectionDef("circle", {"d": 0.05}))
    p.add_section("Pipe 168.3x7.1", SectionDef("pipe", {"d": 0.1683, "t": 0.0071}))
    p.add_section("Spare", SectionDef("general", {"A": 1e-3, "Iy": 2e-6, "Iz": 1e-6,
                                                  "J": 5e-7, "cy": 0.05, "cz": 0.1}))
    p.add_material("Timber", MaterialDef(E=11e9, nu=0.3, rho=500.0))
    p.add_node(5, (3.0, 0.0, 6.12345678))
    p.add_node(6, (1 / 3, 2.5, -0.00025))
    p.add_member(4, MemberDef(3, 5, "Rect 100x200", "Timber", roll=30.0, releases="both",
                              shear=True))
    p.add_member(5, MemberDef(5, 6, "Pipe 168.3x7.1", "Steel", releases="start"))
    p.add_member(6, MemberDef(2, 5, "Rect 100x200", "Steel", roll=-12.5, releases="end",
                              shear=True))
    p.add_member(7, MemberDef(1, 6, "Bar 50", "Steel"))
    p.add_support(5, ("uz",))
    p.add_support(6, ("ux", "uy", "uz"))
    p.add_support(3, ("ux", "rz"))
    p.add_node_load(5, NodeLoad(fy=-1.5e3, mz=2.25e3))
    p.add_member_load(4, MemberLoad(wx=0.5e3, wz=-2e3, axes="local"))
    return p


#: Projects to show: each example, varied() planar and in 3D, a new project and an empty one. The
#: Tk app's tables show the loads of one load case, so the footbridge is the one with all in one,
#: and the office frame, which has no such twin, isn't here.
PROJECTS = {**templates.EXAMPLES, "Footbridge 36 m": templates.footbridge, "varied": varied,
            "varied in 3D": lambda: varied(False), "new": templates.blank, "empty": Project}
del PROJECTS["Office frame"]


# ---- what the tables show -----------------------------------------------------------------

def test_the_tables_are_the_tk_apps_input_tabs_in_order():
    assert [spec.title for spec in tables.SPECS] == [
        "Nodes", "Members", "Sections", "Materials", "Supports", "Point loads", "Member loads"]
    # A row's key is its first column, and renaming a node renames the rows keyed by it.
    assert all(spec.key_column == spec.columns[0].key for spec in tables.SPECS)
    assert [spec.keyed_by for spec in tables.SPECS] == [
        "nodes", "members", "sections", "materials", "nodes", "nodes", "members"]
    # The tables whose keys those are; a key changed anywhere else moves just its row.
    assert [spec.title for spec in tables.SPECS if spec.name == spec.keyed_by] == [
        "Nodes", "Members", "Sections", "Materials"]


def test_each_table_has_its_titles_hint_and_columns():
    """The Tk app's input tabs' own, written out so that they stay pinned once the Tk app,
    which a test below compares them with, is gone."""
    assert [(spec.title, spec.form_title, spec.noun, spec.plural) for spec in tables.SPECS] == [
        ("Nodes", "Node", "node", "nodes"), ("Members", "Member", "member", "members"),
        ("Sections", "Section", "section", "sections"),
        ("Materials", "Material", "material", "materials"),
        ("Supports", "Support", "support", "supports"),
        ("Point loads", "Point load at a node", "point load at node", "point loads at nodes"),
        ("Member loads", "Uniform load along a member", "uniform load on member",
         "uniform loads on members")]
    assert [spec.hint for spec in tables.SPECS] == [
        "Nodes are the joints of the frame. Coordinates are in metres, and Z points up.",
        "Members are straight beams between two nodes. Each one's local x axis runs from its "
        "start node to its end node.",
        "b (width) runs along a member's local y axis and h (depth) along local z. On "
        "horizontal and sloping members h is vertical; on vertical members it runs along X. "
        "Iy resists bending in the h direction.",
        "Materials are linear-elastic and the same in every direction. Density is needed for "
        "self-weight and for natural frequencies. The strengths fy and fu are for design "
        "checks: a steel grade has its own, by how thick the parts are.",
        "Tick what each support holds: u is movement along an axis and r is rotation about "
        "it. Fixed holds everything. Pinned holds movement but lets the node turn.",
        "Forces in kN and moments in kN·m, applied at nodes in the global directions. Z points "
        "up, so a downward load has a negative Fz. Self-weight is switched on in the toolbar.",
        "Loads spread evenly along whole members, in kN per metre. In global directions a "
        "downward load has a negative wz. Member directions use the member's own x, y and z "
        "axes, so the load turns with the member."]
    centre, left, right = "center", "left", "right"
    assert {spec.title: [(c.header, c.width, c.align) for c in spec.columns]
            for spec in tables.SPECS} == {
        "Nodes": [("Node", 64, right), ("X (m)", 96, right), ("Y (m)", 96, right),
                  ("Z (m)", 96, right)],
        "Members": [("Member", 58, right), ("Start", 46, right), ("End", 46, right),
                    ("Length (m)", 72, right), ("Section", 100, left), ("Material", 100, left),
                    ("Pinned ends", 80, left), ("Roll (°)", 54, right), ("Shear", 46, centre)],
        "Sections": [("Name", 100, left), ("Shape", 70, left), ("Size", 112, left),
                     ("A (mm²)", 64, right), ("Iy (10⁶ mm⁴)", 82, right),
                     ("Iz (10⁶ mm⁴)", 82, right), ("J (10⁶ mm⁴)", 82, right)],
        "Materials": [("Name", 140, left), ("E (GPa)", 84, right), ("Poisson ν", 84, right),
                      ("Density (kg/m³)", 120, right), ("Grade", 100, left),
                      ("fy (MPa)", 76, right), ("fu (MPa)", 76, right)],
        "Supports": [("Node", 64, right), ("Type", 80, left),
                     *((dof, 44, centre) for dof in ("ux", "uy", "uz", "rx", "ry", "rz"))],
        "Point loads": [("Node", 60, right), ("Fx (kN)", 72, right), ("Fy (kN)", 72, right),
                        ("Fz (kN)", 72, right), ("Mx (kN·m)", 82, right),
                        ("My (kN·m)", 82, right), ("Mz (kN·m)", 82, right)],
        "Member loads": [("Member", 64, right), ("wx (kN/m)", 80, right),
                         ("wy (kN/m)", 80, right), ("wz (kN/m)", 80, right),
                         ("Axes", 120, left)],
    }


def test_every_kind_of_cell_shows_as_in_the_tk_tables():
    p = varied()
    shown = {spec.title: [c.show(spec.row(p, key)[c.key]) for c in spec.columns]
             for spec, key in ((NODES, 6), (MEMBERS, 4), (SECTIONS, "Rect 100x200"),
                               (MATERIALS, "Timber"), (SUPPORTS, 3), (NODE_LOADS, (1, 5)),
                               (MEMBER_LOADS, (1, 4)))}
    assert shown == {
        "Nodes": ["6", "0.333333", "2.5", "-2.50000e-04"],  # metres, to 6 figures
        "Members": ["4", "3", "5", "3.6755", "Rect 100x200", "Timber", "Both", "30", "Yes"],
        "Sections": ["Rect 100x200", "Rectangle", "100 × 200 mm", "20000", "66.67", "16.67",
                     "45.78"],
        "Materials": ["Timber", "11", "0.3", "500", "", "", ""],  # no grade, no strengths
        "Supports": ["3", "Roller", "✓", "", "", "", "", "✓"],  # planar: uy, rx and rz held too
        "Point loads": ["5", "0", "-1.5", "0", "0", "0", "2.25"],
        "Member loads": ["4", "0.5", "0", "-2", "Member (x, y, z)"],
    }
    in_3d = SUPPORTS.row(varied(planar=False), 3)  # holding ux and rz alone
    assert SUPPORTS.column("type").show(in_3d["type"]) == "Custom"
    # An editor starts with the number in full, to 10 figures, as the Tk form shows it, and
    # so does a worked-out one, copied.
    assert NODES.column("x").edit_text(1 / 3) == "0.3333333333"
    assert NODES.column("z").edit_text(-0.00025) == "-0.00025"
    assert NODE_LOADS.column("fy").edit_text(-1.5e3) == "-1.5"
    rect = SECTIONS.row(p, "Rect 100x200")
    assert SECTIONS.column("inertia_y").edit_text(rect["inertia_y"]) == "66.66666667"
    assert MEMBERS.column("length").edit_text(MEMBERS.row(p, 4)["length"]) == "3.6754685"


def test_text_typed_reads_as_in_the_tk_forms():
    fx = NODE_LOADS.column("fx")
    assert fx.parse(" 12.5 ") == 12500.0 and fx.parse("") == 0.0  # kN; blank is no load
    assert MATERIALS.column("E").parse("200") == 200e9 and MATERIALS.column("rho").parse("") == 0
    with says(ValueError, "Fx must be a number, not 'abc'."):
        fx.parse("abc")
    with says(ValueError, "X is required."):
        NODES.column("x").parse(" ")
    # Node and member numbers read as numbers; anything else is left for the project to
    # refuse in its own words.
    assert NODES.column("id").parse(" 7 ") == 7 and NODES.column("id").parse("7.5") == "7.5"
    assert MEMBERS.column("start").parse("3") == 3
    assert MEMBERS.column("section").parse(" IPE 300 ") == "IPE 300"
    releases = MEMBERS.column("releases")
    assert [releases.parse(t) for t in ("Both", "start", "NONE")] == ["both", "start", "none"]
    # The table's cell and the form's box each read the other's names too.
    assert [releases.parse(t) for t in ("Pin at start", "none (rigid)")] == ["start", "none"]
    assert [MEMBERS.form_releases.parse(t) for t in ("pin at both ends", "Both", "End")] == [
        "both", "both", "end"]
    # Text that names no choice is refused, with the choices.
    with says(ValueError, "End releases must be None, Start, End or Both, not 'hinged'."):
        releases.parse("hinged")
    axes = MEMBER_LOADS.column("axes")
    assert [axes.parse(t) for t in ("Member (x, y, z)", "member", "GLOBAL", "local")] == [
        "local", "local", "global", "local"]  # in full, as far as the brackets, or as kept
    with says(ValueError, "Load axes must be Global (X, Y, Z) or Member (x, y, z), not ''."):
        axes.parse("")
    assert SECTIONS.form_shape.parse("Pipe") == "pipe"
    shear = MEMBERS.column("shear")
    assert [shear.parse(t) for t in ("Yes", "✓", "x", "Y", "TRUE", "1", True)] == [True] * 7
    assert [shear.parse(t) for t in ("", "no", "N", "False", "0", False)] == [False] * 6
    with says(ValueError, "Shear deformation must be yes or no, not 'maybe'."):
        shear.parse("maybe")
    with says(ValueError, "Length (m) is worked out from the rest of the row, so it can't be "
                          "typed in."):
        MEMBERS.column("length").parse("3")
    cy = SECTIONS.params["general"][4]
    assert (cy.header, cy.parse(""), cy.parse("50")) == ("Half-width cy (optional)", None, 0.05)


def test_drop_downs_offer_the_projects_nodes_sections_and_materials():
    p = varied()
    assert MEMBERS.column("start").choices(p) == ["1", "2", "3", "4", "5", "6"]
    assert MEMBERS.column("section").choices(p) == [
        "HEB 200", "IPE 300", "Rect 100x200", "Bar 50", "Pipe 168.3x7.1", "Spare"]
    assert MEMBERS.column("material").choices(p) == ["Steel", "Timber"]
    assert MEMBERS.form_releases.choices(p) == [
        "None (rigid)", "Pin at start", "Pin at end", "Pin at both ends"]
    assert MEMBER_LOADS.column("member").choices(p) == ["1", "2", "3", "4", "5", "6", "7"]
    assert MEMBER_LOADS.column("axes").choices(p) == ["Global (X, Y, Z)", "Member (x, y, z)"]
    # Node and member numbers may be typed, as in the Tk forms' boxes; names are chosen.
    assert [c.key for c in MEMBERS.columns if c.numeric] == ["start", "end"]


def test_a_new_row_starts_as_the_tk_forms_start_one():
    p = templates.portal_frame()
    assert {spec.title: tables.form_texts(spec, spec.defaults(p)) for spec in tables.SPECS} == {
        "Nodes": {"id": "5", "x": "0", "y": "0", "z": "0"},
        "Members": {"id": "4", "start": "1", "end": "2", "section": "HEB 200",
                    "material": "Steel", "releases": "None (rigid)", "roll": "0",
                    "shear": False},
        "Sections": {"name": "", "shape": "Rectangle (solid)", "b": "", "h": ""},
        "Materials": {"name": "", "grade": "", "E": "", "nu": "0.3", "rho": "", "fy": "",
                      "fu": ""},
        "Supports": {"node": "2", **dict.fromkeys(DOF_NAMES, True)},  # its first free node
        "Point loads": {"node": "4", **dict.fromkeys(["fx", "mx", "fy", "my", "fz", "mz"], "")},
        "Member loads": {"member": "1", "wx": "", "wy": "", "wz": "", "axes": "Global (X, Y, Z)"},
    }
    empty = Project()
    assert [tables.form_texts(spec, spec.defaults(empty))[spec.key_column]
            for spec in tables.SPECS] == ["1", "1", "", "", "", "", ""]
    assert {k: v for k, v in tables.form_texts(MEMBERS, MEMBERS.defaults(empty)).items()
            if k in ("start", "end", "section", "material")} == dict.fromkeys(
                ["start", "end", "section", "material"], "")


def test_a_form_shows_a_sections_own_sizes():
    assert [[c.key for c in SECTIONS.form_columns({"shape": shape})] for shape in SHAPE_PARAMS] == [
        ["name", "shape", "b", "h"], ["name", "shape", "d"],
        ["name", "shape", "d", "t", "made"],
        ["name", "shape", "A", "Iy", "Iz", "J", "cy", "cz"],
        ["name", "shape", "h", "b", "tw", "tf", "r", "b2", "tf2", "slope", "r2", "made"],
        ["name", "shape", "h", "b", "tw", "tf", "r", "r2", "slope"],
        ["name", "shape", "h", "b", "tw", "tf", "r"], ["name", "shape", "h", "b", "t", "r1", "r2"],
        ["name", "shape", "h", "b", "t", "ro", "ri", "made"], ["name", "shape", "rings"]]
    slope = SECTIONS.params["i"][7]
    assert (slope.field_label, slope.field_unit) == ("Flange slope (optional)", "%")
    assert tables.form_texts(SECTIONS, SECTIONS.row(varied(), "Pipe 168.3x7.1")) == {
        "name": "Pipe 168.3x7.1", "shape": "Pipe (round tube)", "d": "168.3", "t": "7.1",
        "made": ""}  # blank: taken as its shape and size say


def test_each_form_lays_its_fields_out_as_the_tk_forms_do():
    """Line by line, with each field's label and unit, as the Tk tabs' build_form lays them
    out, written out so that they stay pinned once the Tk app is gone."""
    p = templates.portal_frame()
    assert {spec.title: [[(c.field_label, c.field_unit) for c in line]
                         for line in spec.form_lines(spec.defaults(p))]
            for spec in tables.SPECS} == {
        "Nodes": [[("Node number", "")], [("X", "m")], [("Y", "m")], [("Z", "m")]],
        "Members": [[("Member number", "")], [("Start node", ""), ("End node", "")],
                    [("Section", "")], [("Material", "")], [("End releases", "")],
                    [("Roll angle", "°")], [("Shear deformation", "")]],
        "Sections": [[("Name", "")], [("Shape", "")], [("Width b", "mm")], [("Depth h", "mm")]],
        "Materials": [[("Name", "")], [("Grade (optional)", "")], [("Young's modulus E", "GPa")],
                      [("Poisson's ratio ν", "")], [("Density", "kg/m³")], [("fy", "MPa")],
                      [("fu", "MPa")]],
        "Supports": [[("Node", "")], [(dof, "") for dof in DOF_NAMES]],
        "Point loads": [[("Node", "")], [("Fx", "kN"), ("Mx", "kN·m")],
                        [("Fy", "kN"), ("My", "kN·m")], [("Fz", "kN"), ("Mz", "kN·m")]],
        "Member loads": [[("Member", "")], [("wx", "kN/m"), ("Directions", "")],
                         [("wy", "kN/m")], [("wz", "kN/m")]],
    }
    # The six ticks share a line, named after their group, as the Tk form's "Holds".
    assert [{c.group for c in line} for line in SUPPORTS.form_lines(SUPPORTS.defaults(p))] == [
        {""}, {"Holds"}]
    # A section's sizes follow its shape, the optional ones marked so, as in the Tk form.
    assert [[(c.field_label, c.field_unit) for c in line]
            for line in SECTIONS.form_lines({"shape": "general"})][2:] == [
        [("Area A", "mm²")], [("Second moment Iy", "×10⁶ mm⁴")],
        [("Second moment Iz", "×10⁶ mm⁴")], [("Torsion constant J", "×10⁶ mm⁴")],
        [("Half-width cy (optional)", "mm")], [("Half-depth cz (optional)", "mm")]]
    # The fields are those the form reads (form_columns), each once, whatever line it is on.
    for spec in tables.SPECS:
        values = spec.defaults(p)
        assert sorted(c.key for line in spec.form_lines(values) for c in line) == sorted(
            c.key for c in spec.form_columns(values)), spec.title


def test_supports_quick_sets_tick_what_each_kind_of_support_holds():
    """As the Tk Supports form's Quick set buttons tick them: every tick, each time."""
    assert [(text, [dof for dof in DOF_NAMES if values[dof]])
            for text, values in SUPPORTS.quick_sets] == [
        ("Fixed", list(DOF_NAMES)), ("Pinned", ["ux", "uy", "uz"]), ("Roller (Z)", ["uz"]),
        ("None", [])]
    assert all(list(values) == list(DOF_NAMES) for _, values in SUPPORTS.quick_sets)
    assert [spec.title for spec in tables.SPECS if spec.quick_sets] == ["Supports"]
    assert (SUPPORTS.quick_set_label, MATERIALS.preset_label) == ("Quick set", "Fill in from")


def test_the_materials_form_fills_in_from_the_usual_materials():
    p = varied()
    presets = MATERIALS.presets(p)
    assert list(presets) == list(templates.MATERIALS)
    assert all(values == {"name": name, "E": material.E, "nu": material.nu, "rho": material.rho}
               for (name, values), material in zip(presets.items(),
                                                   templates.MATERIALS.values(), strict=True))
    assert [spec.title for spec in tables.SPECS if spec.presets(p)] == ["Materials"]
    # What the form shows of one, as the Tk form fills it in.
    assert {key: MATERIALS.column(key).field_text(value)
            for key, value in presets["Concrete"].items()} == {
        "name": "Concrete", "E": "30", "nu": "0.2", "rho": "2400"}


def test_the_supports_hint_says_what_a_planar_frame_holds():
    assert SUPPORTS.hint_for(varied(planar=False)) == SUPPORTS.hint
    assert SUPPORTS.hint_for(varied()) == (SUPPORTS.hint + " Planar frame mode already holds uy, "
                                           "rx and rz at every node.")
    others = [spec for spec in tables.SPECS if spec is not SUPPORTS]
    assert all(spec.hint_for(varied()) == spec.hint for spec in others)


def test_selecting_rows_marks_what_the_tk_tabs_mark():
    p = varied()
    chosen = ((NODES, [2]), (MEMBERS, [1, 3]), (SECTIONS, ["Rect 100x200"]),
              (MATERIALS, ["Timber", "Steel"]), (SUPPORTS, [5]), (NODE_LOADS, [(1, 2)]),
              (MEMBER_LOADS, [(1, 4)]))
    assert [spec.selection(p, keys) for spec, keys in chosen] == [
        Selection("node", (2,)), Selection("member", (1, 3)), Selection("members", (4, 6)),
        Selection("members", (1, 2, 3, 4, 5, 6, 7)), Selection("node", (5,)),
        Selection("node", (2,)), Selection("member", (4,))]
    # As the 3D view's highlight(kind, key) takes them: one node or member by its number,
    # several members by theirs. The view marks one node at a time: of several, the first.
    assert [spec.selection(p, keys).highlight for spec, keys in chosen] == [
        ("node", 2), ("members", (1, 3)), ("members", (4, 6)),
        ("members", (1, 2, 3, 4, 5, 6, 7)), ("node", 5), ("node", 2), ("member", 4)]
    assert NODES.selection(p, [3, 2]).highlight == ("node", 3)
    # A row once, however many of its cells are selected.
    assert MEMBERS.selection(p, [3, 3, 1, 3]) == Selection("member", (3, 1))
    # Nothing selected, or a section that no member uses, marks nothing.
    assert NODES.selection(p, []) == SECTIONS.selection(p, ["Spare"]) == tables.NOTHING
    assert MATERIALS.selection(p, []) == tables.NOTHING and not tables.NOTHING
    assert tables.NOTHING.highlight == (None, None)


# ---- what the forms say -------------------------------------------------------------------
#: (table, row changed or None to add one, fields typed over the form's, what the Tk app says).
#: Run on varied(), whose next node is 7 and next member 8, whose only unsupported node is 2,
#: and whose last node, 6, and first member, 1, have no loads. Its loads are in load case 1.
FORM_CASES = [
    (NODES, None, {"id": "7", "x": "1.5", "z": "-2"}, "Added node 7."),
    (NODES, None, {"id": "twenty"}, "The node number must be a whole number."),
    (NODES, None, {"id": "0"}, "The node number must be 1 or more."),
    (NODES, None, {"id": "2"}, "Node 2 already exists."),
    (NODES, None, {}, "Node 1 is already at that position."),
    (NODES, None, {"x": "abc"}, "X must be a number, not 'abc'."),
    (NODES, None, {"y": ""}, "Y is required."),
    (NODES, 2, {"id": "20"}, "Updated node 20."),
    (NODES, 2, {"x": "6"}, "Node 3 is already at that position."),
    (MEMBERS, None, {"end": "3"}, "Added member 8."),
    (MEMBERS, None, {"id": "x", "end": "3"}, "The member number must be a whole number."),
    (MEMBERS, None, {"id": "1", "end": "3"}, "Member 1 already exists."),
    (MEMBERS, None, {}, "Member 1 already joins nodes 1 and 2."),
    (MEMBERS, None, {"end": "1"}, "A member needs two different nodes."),
    (MEMBERS, None, {"end": "9"}, "Node 9 doesn't exist."),
    (MEMBERS, None, {"start": "one"}, "The start node must be a whole number."),
    (MEMBERS, None, {"end": "3", "section": "HEB 999"}, "There is no section called 'HEB 999'."),
    (MEMBERS, None, {"end": "3", "section": ""}, "Choose a section for the member."),
    (MEMBERS, None, {"end": "3", "material": "Oak"}, "There is no material called 'Oak'."),
    (MEMBERS, None, {"end": "3", "material": ""}, "Choose a material for the member."),
    (MEMBERS, None, {"end": "3", "section": "Spare", "shear": True},
     "Shear deformation needs a section with a shape. A general section's typed-in properties "
     "have no shear areas."),
    (MEMBERS, None, {"end": "3", "roll": "a lot"}, "The roll angle must be a number, not "
                                                   "'a lot'."),
    (MEMBERS, 2, {"releases": "Pin at both ends", "roll": "90"}, "Updated member 2."),
    (SECTIONS, None, {"name": "Rect", "b": "100", "h": "200"}, "Added section Rect."),
    (SECTIONS, None, {"b": "100", "h": "200"}, "Give the section a name."),
    (SECTIONS, None, {"name": "x" * 41, "b": "100", "h": "200"},
     "Keep the section name to 40 characters or fewer."),
    (SECTIONS, None, {"name": "IPE 300", "b": "100", "h": "200"},
     "There is already a section called 'IPE 300'."),
    (SECTIONS, None, {"name": "Rect", "h": "200"}, "Width b is required."),
    (SECTIONS, None, {"name": "Rect", "b": "wide", "h": "200"},
     "Width b must be a number, not 'wide'."),
    (SECTIONS, None, {"name": "Rect", "b": "0", "h": "200"}, "Width b must be greater than zero."),
    (SECTIONS, None, {"name": "Tube", "shape": "Pipe (round tube)", "d": "100", "t": "50"},
     "The wall thickness must be less than half the outer diameter."),
    (SECTIONS, None, {"name": "Typed", "shape": "General (type in properties)", "A": "1000",
                      "Iy": "1", "Iz": "1", "J": "1", "cy": "50"},
     "Give both cy and cz, or neither. They are only needed for stresses."),
    (SECTIONS, "IPE 300", {"name": "IPE 330"}, "Updated section IPE 330."),
    (SECTIONS, "Rect 100x200", {"b": "120"}, "Updated section Rect 100x200."),
    (SECTIONS, "Spare", {"cy": "", "cz": ""}, "Updated section Spare."),
    (SECTIONS, "Pipe 168.3x7.1", {"shape": "Circle (solid)", "d": "150"},
     "Updated section Pipe 168.3x7.1."),
    (SECTIONS, "Pipe 168.3x7.1", {"shape": "Circle (solid)", "d": ""}, "Diameter d is required."),
    (SECTIONS, "Rect 100x200", {"shape": "General (type in properties)", "A": "1000",
                                "Iy": "1", "Iz": "1", "J": "1"},
     "Members 4 and 6 use shear deformation, which needs a section with a shape, not typed-in "
     "properties."),
    (MATERIALS, None, {"name": "Oak", "E": "11", "rho": "700"}, "Added material Oak."),
    (MATERIALS, None, {"name": "Oak"}, "Young's modulus E is required."),
    (MATERIALS, None, {"name": "Oak", "E": "11", "nu": ""}, "Poisson's ratio is required."),
    (MATERIALS, None, {"name": "Oak", "E": "0"}, "Young's modulus E must be greater than zero."),
    (MATERIALS, None, {"name": "Oak", "E": "11", "nu": "0.5"},
     "Poisson's ratio must be between -1 and 0.5 (steel is about 0.3)."),
    (MATERIALS, None, {"name": "Oak", "E": "11", "rho": "-1"}, "Density can't be negative."),
    (MATERIALS, None, {"E": "11"}, "Give the material a name."),
    (MATERIALS, None, {"name": "Steel", "E": "11"}, "There is already a material called 'Steel'."),
    (MATERIALS, "Steel", {"name": "S355"}, "Updated material S355."),
    (SUPPORTS, None, {}, "Added support 2."),
    (SUPPORTS, None, {"node": "1"},
     "Node 1 already has a support. Select it in the table to change it."),
    (SUPPORTS, None, {"node": "9"}, "Node 9 doesn't exist."),
    (SUPPORTS, None, {"node": "x"}, "The node number must be a whole number."),
    (SUPPORTS, None, dict.fromkeys(DOF_NAMES, False),
     "Tick at least one direction for the support to hold."),
    (SUPPORTS, 1, {"node": "4"}, "Node 4 already has a support."),
    (SUPPORTS, 1, {"rz": False}, "Updated support 1."),
    (NODE_LOADS, None, {"fz": "-5"}, "Added point load at node 6."),
    (NODE_LOADS, None, {}, "Enter at least one load value that isn't zero."),
    (NODE_LOADS, None, {"node": "2", "fz": "-5"},
     "Node 2 already has a load. Select it in the table to change it."),
    (NODE_LOADS, None, {"fx": "abc"}, "Fx must be a number, not 'abc'."),
    # The Tk form reads each force before the moment beside it: Mx comes before Fy.
    (NODE_LOADS, None, {"fy": "a", "mx": "b"}, "Mx must be a number, not 'b'."),
    (NODE_LOADS, (1, 2), {"fx": "", "fz": "-7"}, "Updated point load at node 2."),
    (MEMBER_LOADS, None, {"wz": "-3"}, "Added uniform load on member 1."),
    (MEMBER_LOADS, None, {"member": "2", "wz": "-3"},
     "Member 2 already has a load. Select it in the table to change it."),
    (MEMBER_LOADS, None, {"member": "9", "wz": "-3"}, "Member 9 doesn't exist."),
    (MEMBER_LOADS, None, {}, "Enter at least one load value that isn't zero."),
    (MEMBER_LOADS, None, {"wx": "east"}, "wx must be a number, not 'east'."),
    (MEMBER_LOADS, (1, 2), {"axes": "Member (x, y, z)"}, "Updated uniform load on member 2."),
]
#: Typing that the Tk forms' drop-downs, which can't be typed into, never pass on: the field
#: refuses it, naming what it offers.
TYPED_ONLY_HERE = [
    (MEMBERS, None, {"end": "3", "releases": "hinged"},
     "End releases must be None (rigid), Pin at start, Pin at end or Pin at both ends, not "
     "'hinged'."),
    (SECTIONS, None, {"name": "Hex", "shape": "Hexagon"},
     "Shape must be Rectangle (solid), Circle (solid), Pipe (round tube), General (type in "
     "properties), I or H (rolled or welded), Channel (U), Tee (T), Angle (L), Box (RHS or SHS) "
     "or Custom outline (corners), not 'Hexagon'."),
    (MEMBER_LOADS, None, {"wz": "-3", "axes": "sideways"},
     "Load axes must be Global (X, Y, Z) or Member (x, y, z), not 'sideways'."),
]


def case_ids(cases):
    return [f"{spec.title}: {said}" for spec, _, _, said in cases]


def typed(spec, project, key, fields):
    """The form of row ``key``, or of a new row for None, with ``fields`` typed over it."""
    start = spec.defaults(project) if key is None else spec.row(project, key)
    return {**tables.form_texts(spec, start), **fields}


def form_says(spec, project, key, texts):
    """What the form says when Add (``key`` None) or Update is pressed with ``texts``: the
    message of the edit, made to ``project``, or why it can't be made."""
    try:
        if key is None:
            edit = tables.add_row(spec, project, texts)
        else:
            edit = tables.update_row(spec, project, key, texts)
        edit.change(project)
    except ValueError as exc:  # ProjectError is one
        return str(exc)
    return edit.message


@pytest.mark.parametrize("spec, key, fields, said", FORM_CASES + TYPED_ONLY_HERE,
                         ids=case_ids(FORM_CASES + TYPED_ONLY_HERE))
def test_forms_say_what_the_tk_app_says(spec, key, fields, said):
    project = varied()
    assert form_says(spec, project, key, typed(spec, project, key, fields)) == said


@pytest.mark.parametrize("spec", tables.SPECS, ids=lambda spec: spec.title)
def test_without_a_row_update_and_delete_say_to_select_one(spec):
    with says(ValueError, f"Select a row in the table to change it, or press Add for a new "
                          f"{spec.noun}."):
        tables.update_row(spec, varied(), None, {})
    with says(ValueError, "Select a row in the table to delete it."):
        tables.delete_rows(spec, [])


def test_a_form_left_as_it_was_is_no_edit():
    """Even where a value has more figures than the form shows, as node 6's X has."""
    p = varied()
    for spec in tables.SPECS:
        for key in spec.keys(p):
            shown = tables.form_texts(spec, spec.row(p, key))
            assert tables.update_row(spec, p, key, shown) is None, (spec.title, key)


def test_a_section_form_writes_the_sizes_it_shows():
    p = varied()
    tables.update_row(SECTIONS, p, "Rect 100x200", {"b": "120"}).change(p)
    assert p.sections["Rect 100x200"].params == {"b": 0.12, "h": 0.2}
    # Optional properties cleared are left out, as the Tk form leaves them out.
    tables.update_row(SECTIONS, p, "Spare", {"cy": "", "cz": ""}).change(p)
    assert p.sections["Spare"].params == {"A": 1e-3, "Iy": 2e-6, "Iz": 1e-6, "J": 5e-7}
    # A new shape's sizes start blank, as the Tk form clears them when the shape changes: a
    # pipe's outer diameter doesn't become a circle's diameter, though both are kept as d.
    with says(ValueError, "Diameter d is required."):
        tables.update_row(SECTIONS, p, "Pipe 168.3x7.1", {"shape": "Circle (solid)"})
    tables.update_row(SECTIONS, p, "Pipe 168.3x7.1", {"shape": "Circle", "d": "150"}).change(p)
    assert p.sections["Pipe 168.3x7.1"] == SectionDef("circle", {"d": 0.15})


#: The cases of FORM_CASES that add a row.
ADDED = [case for case in FORM_CASES if case[1] is None and case[3].startswith("Added")]


def add_through_the_form(spec, project, fields):
    """Add a row to ``project`` from ``spec``'s form, with ``fields`` typed over a new row's,
    and return its key."""
    return tables.add_row(spec, project, typed(spec, project, None, fields)).change(project)


def test_after_adding_a_row_the_form_goes_on_as_the_tk_forms_do():
    """To the next node at the same place, and to the next member from the end of the one
    added, as the Tk forms go on; to a new row of the others."""
    p = varied()
    key = add_through_the_form(NODES, p, {"id": "7", "x": "1.5", "z": "-2"})
    assert tables.form_texts(NODES, NODES.after_add(p, key)) == {
        "id": "8", "x": "1.5", "y": "0", "z": "-2"}
    key = add_through_the_form(MEMBERS, p, {"end": "3", "section": "Rect 100x200", "roll": "15",
                                            "releases": "Pin at end", "shear": True})
    assert tables.form_texts(MEMBERS, MEMBERS.after_add(p, key)) == {
        "id": "9", "start": "3", "end": "4", "section": "Rect 100x200", "material": "Steel",
        "releases": "Pin at end", "roll": "15", "shear": True}
    # From the last node there is no node after it: the end is left blank, as in Tk.
    key = add_through_the_form(MEMBERS, p, {"start": "6", "end": "7"})
    assert {k: text for k, text in tables.form_texts(MEMBERS, MEMBERS.after_add(p, key)).items()
            if k in ("id", "start", "end")} == {"id": "10", "start": "7", "end": ""}
    for spec, _, fields, _ in ADDED[2:]:
        key = add_through_the_form(spec, p, fields)
        assert spec.after_add(p, key) == spec.defaults(p), spec.title


# ---- deleting -----------------------------------------------------------------------------
#: (table, row deleted, what the Tk app asks first, what it then says). On varied().
DELETE_CASES = [
    (NODES, 2, Question("Delete node", "Deleting node 2 also deletes:\n\n  • members 1, 2 and "
                                       "6\n  • its load\n\nContinue?"), "Deleted node 2."),
    (NODES, 4, Question("Delete node", "Deleting node 4 also deletes:\n\n  • member 3\n  • its "
                                       "support\n\nContinue?"), "Deleted node 4."),
    (MEMBERS, 2, Question("Delete member", "Member 2 has a load, which will be deleted too. "
                                           "Continue?"), "Deleted member 2."),
    (MEMBERS, 1, None, "Deleted member 1."),
    (SECTIONS, "Spare", None, "Deleted section Spare."),
    (SECTIONS, "HEB 200", None, "Members 1 and 3 use 'HEB 200'. Give them another section first."),
    (SECTIONS, "Bar 50", None, "Member 7 uses 'Bar 50'. Give it another section first."),
    (MATERIALS, "Timber", None, "Member 4 uses 'Timber'. Give it another material first."),
    (SUPPORTS, 1, None, "Deleted support 1."),
    (NODE_LOADS, (1, 2), None, "Deleted point load at node 2."),
    (MEMBER_LOADS, (1, 2), None, "Deleted uniform load on member 2."),
]


def delete_says(spec, project, key):
    """What the table asks before deleting row ``key``, and then says, deleting it from
    ``project`` or saying why it can't."""
    question = spec.delete_question(project, [key])
    edit = tables.delete_rows(spec, [key])
    try:
        edit.change(project)
    except ProjectError as exc:
        return question, str(exc)
    return question, edit.message


@pytest.mark.parametrize("spec, key, question, said", DELETE_CASES, ids=case_ids(DELETE_CASES))
def test_deleting_asks_and_says_what_the_tk_app_does(spec, key, question, said):
    assert delete_says(spec, varied(), key) == (question, said)


def test_deleting_several_rows_asks_once_and_is_one_edit():
    p = varied()
    assert NODES.delete_question(p, [5, 6]) == Question(
        "Delete nodes", "Deleting nodes 5 and 6 also deletes:\n\n  • members 4, 5, 6 and 7\n"
                        "  • the supports at nodes 5 and 6\n  • the load at node 5\n\nContinue?")
    assert NODES.delete_question(p, [2, 3]) == Question(
        "Delete nodes", "Deleting nodes 2 and 3 also deletes:\n\n  • members 1, 2, 3, 4 and 6\n"
                        "  • the support at node 3\n  • the load at node 2\n\nContinue?")
    assert MEMBERS.delete_question(p, [1, 2]) == Question(
        "Delete members", "Member 2 has a load, which will be deleted too. Continue?")
    assert MEMBERS.delete_question(p, [2, 4]) == Question(
        "Delete members", "Members 2 and 4 have loads, which will be deleted too. Continue?")
    assert SUPPORTS.delete_question(p, [1, 3]) is None
    assert NODES.delete_question(p, [4, 5, 6]) == Question(
        "Delete nodes", "Deleting nodes 4, 5 and 6 also deletes:\n\n  • members 3, 4, 5, 6 and "
                        "7\n  • the supports at nodes 4, 5 and 6\n  • the load at node 5\n\n"
                        "Continue?")
    edit = tables.delete_rows(NODES, [4, 5, 6])
    assert (edit.label, edit.message) == ("Delete nodes 4, 5 and 6", "Deleted nodes 4, 5 and 6.")
    # A row once, however many of its cells are selected.
    assert NODES.delete_question(p, [5, 6, 5]) == NODES.delete_question(p, [5, 6])
    assert MEMBERS.delete_question(p, [2, 2]) == MEMBERS.delete_question(p, [2])
    edit = tables.delete_rows(NODES, [5, 6, 5])
    assert (edit.label, edit.message) == ("Delete nodes 5 and 6", "Deleted nodes 5 and 6.")
    session = ProjectSession(p)
    session.edit(edit.label, edit.change)
    p = session.project
    assert [list(getattr(p, spec.name)) for spec in tables.SPECS] == [
        [1, 2, 3, 4], [1, 2, 3], ["HEB 200", "IPE 300", "Rect 100x200", "Bar 50",
                                  "Pipe 168.3x7.1", "Spare"], ["Steel", "Timber"], [1, 4, 3],
        [2], [2]]
    assert tables.delete_rows(NODE_LOADS, [(1, 2), (1, 5)]).message == (
        "Deleted point loads at nodes 2 and 5.")
    # Rows are deleted in the order given, all or nothing: the first the project refuses
    # says why, and the one before it stays.
    session = ProjectSession(varied())
    edit = tables.delete_rows(SECTIONS, ["Spare", "Bar 50", "HEB 200"])
    with says(ProjectError, "Member 7 uses 'Bar 50'. Give it another section first."):
        session.edit(edit.label, edit.change)
    assert "Spare" in session.project.sections


def chain(count):
    """``count`` nodes in a line along X, each joined to the next by a member."""
    p = Project()
    p.add_section("Rect", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    p.add_material("Steel", MaterialDef(E=210e9, nu=0.3, rho=7850.0))
    for n in range(1, count + 1):
        p.add_node(n, (float(n), 0.0, 0.0))
    for n in range(1, count):
        p.add_member(n, MemberDef(n, n + 1, "Rect", "Steel"))
    return p


def test_more_than_five_rows_are_counted_rather_than_named():
    """So that a whole table deleted at once is still asked about, and named, in a line."""
    p = chain(10)
    for n in range(1, 7):
        p.add_support(n, ("uz",))
        p.add_member_load(n, MemberLoad(wz=-1e3))
    p.add_node_load(3, NodeLoad(fz=-1e3))
    assert NODES.delete_question(p, range(1, 9)) == Question(
        "Delete nodes", "Deleting 8 nodes also deletes:\n\n  • 8 members\n  • the supports at "
                        "6 nodes\n  • the load at node 3\n\nContinue?")
    assert MEMBERS.delete_question(p, range(1, 10)) == Question(
        "Delete members", "6 members have loads, which will be deleted too. Continue?")
    edit = tables.delete_rows(NODES, range(1, 9))
    assert (edit.label, edit.message) == ("Delete 8 nodes", "Deleted 8 nodes.")
    assert tables.delete_rows(MEMBER_LOADS, [(1, n) for n in range(1, 7)]).message == (
        "Deleted 6 uniform loads on members.")
    assert tables.delete_rows(NODES, range(1, 6)).message == "Deleted nodes 1, 2, 3, 4 and 5."
    session = ProjectSession(p)
    session.edit(edit.label, edit.change)
    assert (list(session.project.nodes), list(session.project.members)) == ([9, 10], [9])


# ---- cells --------------------------------------------------------------------------------

def test_a_cell_left_as_it_was_is_no_edit():
    p = varied()
    x = NODES.column("x")
    # The text its editor started with, though 1/3 has more figures than that.
    assert tables.set_cell(NODES, p, 6, x, "0.3333333333") is None
    assert tables.set_cell(NODES, p, 2, x, " 0.0 ") is None  # the value it holds
    assert tables.set_cell(NODES, p, 2, NODES.column("id"), "02") is None
    assert tables.set_cell(MEMBERS, p, 4, MEMBERS.column("releases"), "both") is None
    assert tables.set_cell(MEMBERS, p, 1, MEMBERS.column("shear"), "") is None
    assert tables.set_cell(SUPPORTS, p, 1, SUPPORTS.column("rz"), True) is None


def test_a_cell_is_written_through_the_project_which_may_refuse_it():
    p = varied()
    edit = tables.set_cell(NODES, p, 2, NODES.column("x"), "0.5")
    assert (edit.label, edit.message) == ("Change node 2", "Updated node 2.")
    assert p.nodes[2] == (0.0, 0.0, 4.0)  # nothing changes before the edit is made
    assert edit.change(p) == 2 and p.nodes[2] == (0.5, 0.0, 4.0)
    with says(ValueError, "X must be a number, not 'abc'."):  # read before any edit
        tables.set_cell(NODES, p, 2, NODES.column("x"), "abc")
    with says(ProjectError, "Node 3 is already at that position."):
        tables.set_cell(NODES, p, 2, NODES.column("x"), "6").change(p)
    tables.set_cell(SUPPORTS, p, 1, SUPPORTS.column("rz"), False).change(p)
    assert p.supports[1] == ("ux", "uy", "uz", "rx", "ry")
    tables.set_cell(MEMBERS, p, 1, MEMBERS.column("releases"), "Start").change(p)
    tables.set_cell(MEMBERS, p, 1, MEMBERS.column("end"), "4").change(p)
    assert (p.members[1].releases, p.members[1].end) == ("start", 4)
    with says(ProjectError, "Member 1 already joins nodes 1 and 4."):
        tables.set_cell(MEMBERS, p, 7, MEMBERS.column("end"), "4").change(p)
    with says(ProjectError, "There is no section called 'IPE 999'."):
        tables.set_cell(MEMBERS, p, 1, MEMBERS.column("section"), "IPE 999").change(p)


@pytest.mark.parametrize("spec", tables.SPECS, ids=lambda spec: spec.title)
def test_a_row_the_project_no_longer_has_is_refused_in_its_words(spec):
    """As when a front end's table is a step behind the project: the project's own words,
    as deleting the row says them ("Node 99 doesn't exist.")."""
    p = varied()
    gone = "Gone" if spec.key_column == "name" else 99
    key = (1, gone) if spec in (NODE_LOADS, MEMBER_LOADS) else gone
    with pytest.raises(ProjectError) as deleting:
        spec.delete(p, key)
    said = str(deleting.value)
    assert said.endswith(f" {gone} doesn't exist.")
    with says(ProjectError, said):
        tables.set_cell(spec, p, key, spec.columns[0], "1")
    with says(ProjectError, said):
        tables.update_row(spec, p, key, {})
    with says(ProjectError, said):
        tables.plan_paste(spec, p, [key], [(0, 0, "1")])


def test_renames_follow_into_every_table_keyed_by_them():
    session = ProjectSession(varied())

    def type_into(spec, key, column, text):
        edit = tables.set_cell(spec, session.project, key, spec.column(column), text)
        return session.edit(edit.label, edit.change), edit.label, edit.message

    assert type_into(NODES, 5, "id", "50") == (50, "Change node 5", "Updated node 50.")
    p = session.project
    assert [spec.keys(p) for spec in tables.SPECS if spec.keyed_by == "nodes"] == [
        [1, 2, 3, 4, 50, 6], [1, 4, 50, 6, 3], [(1, 2), (1, 50)]]
    assert [(m.start, m.end) for m in p.members.values()] == [
        (1, 2), (2, 3), (4, 3), (3, 50), (50, 6), (2, 50), (1, 6)]
    assert type_into(MEMBERS, 4, "id", "40") == (40, "Change member 4", "Updated member 40.")
    assert MEMBER_LOADS.keys(session.project) == [(1, 2), (1, 40)]
    assert type_into(SECTIONS, "Rect 100x200", "name", "R") == (
        "R", "Change section Rect 100x200", "Updated section R.")
    assert type_into(MATERIALS, "Steel", "name", "S355") == (
        "S355", "Change material Steel", "Updated material S355.")
    p = session.project
    assert {k: (m.section, m.material) for k, m in p.members.items() if k in (40, 6, 7)} == {
        40: ("R", "Timber"), 6: ("R", "S355"), 7: ("Bar 50", "S355")}


def test_a_key_changed_outside_its_own_table_moves_just_that_row():
    """Supports, Point loads and Member loads are keyed by nodes and members, which their
    tables don't have: a new key there moves the row, and renames nothing."""
    session = ProjectSession(varied())

    def type_into(spec, key, column, text):
        edit = tables.set_cell(spec, session.project, key, spec.column(column), text)
        return session.edit(edit.label, edit.change), edit.label, edit.message

    assert type_into(SUPPORTS, 1, "node", "2") == (2, "Change support 1", "Updated support 2.")
    assert type_into(NODE_LOADS, (1, 5), "node", "6") == (
        (1, 6), "Change point load at node 5", "Updated point load at node 6.")
    assert type_into(MEMBER_LOADS, (1, 4), "member", "7")[0] == (1, 7)
    p = session.project
    assert [spec.keys(p) for spec in tables.SPECS] == [
        [1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6, 7], SECTIONS.keys(varied()), ["Steel", "Timber"],
        [2, 4, 5, 6, 3], [(1, 2), (1, 6)], [(1, 2), (1, 7)]]
    assert [(m.start, m.end) for m in p.members.values()] == [
        (1, 2), (2, 3), (4, 3), (3, 5), (5, 6), (2, 5), (1, 6)]


# ---- through a session --------------------------------------------------------------------

def test_a_tables_edits_go_through_the_session_all_or_nothing():
    session = ProjectSession(templates.portal_frame())
    session.set_results("results")
    heard = []
    session.subscribe(heard.append)
    x = NODES.column("x")
    assert tables.set_cell(NODES, session.project, 2, x, "0") is None  # nothing to edit
    edit = tables.set_cell(NODES, session.project, 2, x, "0.5")
    before = session.project
    assert session.edit(edit.label, edit.change) == 2
    assert session.project.nodes[2] == (0.5, 0.0, 4.0) and before.nodes[2] == (0.0, 0.0, 4.0)
    assert heard == [Event("edited", dropped_results=True, label="Change node 2")]
    # An edit the project refuses changes nothing, and no one hears of it.
    edit = tables.add_row(NODES, session.project, {"x": "6", "z": "4"})
    kept, revision = session.project, session.revision
    with says(ProjectError, "Node 3 is already at that position."):
        session.edit(edit.label, edit.change)
    assert session.project is kept and session.revision == revision and len(heard) == 1
    edit = tables.add_row(NODES, session.project, {"x": "3", "z": "6"})
    assert session.edit(edit.label, edit.change) == 5 and edit.message == "Added node 5."
    edit = tables.update_row(NODES, session.project, 5, {"id": "6", "y": "1"})
    assert session.edit(edit.label, edit.change) == 6 and edit.message == "Updated node 6."
    assert NODES.delete_question(session.project, [2]) is not None  # it takes members 1 and 2
    edit = tables.delete_rows(NODES, [2])
    session.edit(edit.label, edit.change)
    assert list(session.project.members) == [3] and kept.members.keys() == {1, 2, 3}
    assert [event.label for event in heard] == [
        "Change node 2", "Add node 5", "Change node 5", "Delete node 2"]


def test_pasted_cells_are_all_read_before_anything_changes():
    p = templates.portal_frame()
    keys = NODES.keys(p)
    with says(CellError, "Row 2, Z (m): Z must be a number, not 'x'."):
        tables.plan_paste(NODES, p, keys, [(0, 3, "1"), (1, 3, "x")])
    with says(CellError, "The pasted cells run past the last column, Z (m)."):
        tables.plan_paste(NODES, p, keys, [(0, 3, "1"), (0, 4, "2")])
    with pytest.raises(ValueError, match=r"^cells are counted from row 0 and column 0"):
        tables.plan_paste(NODES, p, keys, [(-1, 1, "9")])  # not the last row
    with says(CellError, "Nothing was pasted: Length (m) is worked out from the rest of the "
                         "row."):
        tables.plan_paste(MEMBERS, p, MEMBERS.keys(p), [(0, 3, "9")])
    assert tables.plan_paste(NODES, p, keys, [(1, 3, "4"), (1, 1, "0.0")]) is None  # as it was
    edit = tables.plan_paste(MEMBERS, p, MEMBERS.keys(p), [(0, 3, "9"), (0, 7, "15")])
    assert (edit.label, edit.message) == (
        "Paste into 1 row of Members", "Pasted into 1 row of Members. Length (m) is worked out "
                                       "from the rest of the row, so it was left out.")
    assert edit.change(p) == [(0, 1)] and p.members[1].roll == 15.0
    # Several worked-out columns, in two rows, are each named once.
    cells = [(r, c, "x") for r in (0, 1) for c in (1, 2, 3)] + [(1, 0, "HEB 220")]
    edit = tables.plan_paste(SECTIONS, p, SECTIONS.keys(p), cells)
    assert edit.message == ("Pasted into 1 row of Sections. Shape, Size and A (mm²) are worked "
                            "out from the rest of the row, so they were left out.")
    # A new row starts as a new row's form does: a point load's other parts blank, so 0, and a
    # material's Young's modulus required.
    edit = tables.plan_paste(NODE_LOADS, p, NODE_LOADS.keys(p), [(1, 0, "3"), (1, 3, "-5")])
    assert edit.change(p) == [(1, (1, 3))] and p.node_loads[3] == NodeLoad(fz=-5e3)
    edit = tables.plan_paste(MATERIALS, p, MATERIALS.keys(p), [(1, 0, "Oak")])
    with says(CellError, "Row 2: Young's modulus E is required."):
        edit.change(p)
    # Each new row takes the number after the one before it, as the Tk form's next number.
    edit = tables.plan_paste(NODES, p, keys, [(4, 1, "10"), (5, 1, "11")])
    assert edit.change(p) == [(4, 5), (5, 6)] and (p.nodes[5], p.nodes[6]) == (
        (10.0, 0.0, 0.0), (11.0, 0.0, 0.0))


def test_a_paste_is_one_edit_all_or_nothing():
    session = ProjectSession(templates.portal_frame())
    heard = []
    session.subscribe(heard.append)
    before, keys = session.project, NODES.keys(session.project)
    # X = 1 for every node: the third row is refused, as it would be if typed in after the
    # first two.
    edit = tables.plan_paste(NODES, session.project, keys, [(r, 1, "1") for r in range(4)])
    with says(CellError, "Row 3: Node 2 is already at that position."):
        session.edit(edit.label, edit.change)
    assert session.project is before and heard == []
    cells = [(0, 1, "1"), (1, 1, "1"), (2, 1, "7"), (3, 1, "7"), (4, 1, "3"), (4, 3, "6")]
    edit = tables.plan_paste(NODES, session.project, keys, cells)
    assert session.edit(edit.label, edit.change) == [  # each row, and its key: the fifth is new
        (0, 1), (1, 2), (2, 3), (3, 4), (4, 5)]
    assert session.project.nodes == {1: (1.0, 0.0, 0.0), 2: (1.0, 0.0, 4.0), 3: (7.0, 0.0, 4.0),
                                     4: (7.0, 0.0, 0.0), 5: (3.0, 0.0, 6.0)}
    assert heard == [Event("edited", label="Paste into 5 rows of Nodes")]
    assert edit.message == "Pasted into 5 rows of Nodes."
    # Rows given new keys are named by their row, so a front end can follow them; a row left
    # as it was isn't written, and keeps its key.
    cells = [(0, 0, "10"), (1, 1, "1"), (2, 0, "30")]
    edit = tables.plan_paste(NODES, session.project, NODES.keys(session.project), cells)
    assert session.edit(edit.label, edit.change) == [(0, 10), (2, 30)]
    assert list(session.project.nodes) == [10, 2, 30, 4, 5]


# ---- several load cases -------------------------------------------------------------------
# frame()'s: 1 Self-weight, 2 Floor 5 kN/m², with a load on member 2, and 3 Wind, at node 2.

LOAD_CASES, COMBINATIONS = tables.LOAD_SPECS


def shown(spec, project, key):
    """What the table shows of a row, by its headings."""
    row = spec.row(project, key)
    return {c.heading: c.show(row[c.key]) for c in spec.shown_columns(project)}


def made(project, edit):
    """What ``edit``, made to a copy of ``project``, returns, with its message, and the copy."""
    session = ProjectSession(copy_project(project))
    return session.edit(edit.label, edit.change), edit.message, session.project


def into(spec, project, key, column, text):
    """``text`` typed into a cell: what ``made`` gives of it."""
    return made(project, tables.set_cell(spec, project, key, spec.column(column, project), text))


def test_a_load_says_its_load_case_first_only_where_there_are_several():
    one = varied()
    assert NODE_LOADS.keys(one) == [(1, 2), (1, 5)]
    assert all(spec.shown_columns(one) is spec.columns for spec in tables.SPECS)
    assert "case" not in tables.form_texts(NODE_LOADS, NODE_LOADS.defaults(one), one)
    project = frame()
    project.add_node_load(3, NodeLoad(fz=-5e3), case=2)
    assert NODE_LOADS.keys(project) == [(2, 3), (3, 2)] and NODE_LOADS.keys(project, 3) == [(3, 2)]
    assert NODE_LOADS.has(project, (3, 2)) and not NODE_LOADS.has(project, (2, 2))
    headings, rows = tables.export_texts(NODE_LOADS, project, NODE_LOADS.keys(project))
    assert headings[:3] == ["Case", "Node", "Fx (kN)"]
    assert [row[:3] for row in rows] == [["Floor 5 kN/m²", "3", "0"], ["Wind", "2", "10"]]
    assert [spec.shown_columns(project)[1:] for spec in (NODE_LOADS, MEMBER_LOADS)] == [
        NODE_LOADS.columns, MEMBER_LOADS.columns]
    assert next(iter(tables.form_texts(NODE_LOADS, NODE_LOADS.defaults(project), project).items(
        ))) == ("case", "Self-weight")  # the current one


@pytest.mark.parametrize("text", ["Floor 5 kN/m²", "floor 5 kn/m²", "2"])
def test_a_load_moves_to_the_load_case_typed_by_its_name_or_number(text):
    project = frame()
    load = project.load_cases[3].node_loads[2]
    key, message, after = into(NODE_LOADS, project, (3, 2), "case", text)
    assert (key, message) == ((2, 2), "Updated point load at node 2 in Floor 5 kN/m².")
    assert after.loads_on("node", 2) == {2: load}


def test_a_load_moves_from_its_form_and_by_a_paste_too():
    project = frame()
    edit = tables.update_row(MEMBER_LOADS, project, (2, 2), {"case": "Wind", "wz": "-3"})
    assert edit.label == "Change uniform load on member 2 in Floor 5 kN/m²"
    key, message, after = made(project, edit)
    assert (key, message) == ((3, 2), "Updated uniform load on member 2 in Wind.")
    assert after.loads_on("member", 2) == {3: MemberLoad(wz=-3e3)}
    paste = tables.plan_paste(NODE_LOADS, project, [(3, 2)], [
        (0, 0, "Floor 5 kN/m²"), (1, 0, "Wind"), (1, 1, "3"), (1, 2, "4")])
    written, _message, after = made(project, paste)
    assert written == [(0, (2, 2)), (1, (3, 3))]
    assert after.loads_on("node", 3) == {3: NodeLoad(fx=4e3)}


def test_a_load_case_that_isnt_there_or_has_a_load_there_refuses_the_load():
    project = frame()
    there = "the project has Self-weight, Floor 5 kN/m² and Wind."
    with says(ProjectError, f"There is no load case called 'Snow': {there}"):
        into(NODE_LOADS, project, (3, 2), "case", "Snow")
    with says(ProjectError, f"Say which load case: {there}"):
        into(NODE_LOADS, project, (3, 2), "case", "")
    with says(ProjectError, "The load at node 4 in Wind doesn't exist."):
        into(NODE_LOADS, project, (3, 4), "fx", "1")
    project.add_node_load(2, NodeLoad(fz=-1e3), case=2)
    with says(ProjectError, "Node 2 already has a load in Floor 5 kN/m²."):
        into(NODE_LOADS, project, (3, 2), "case", "Floor 5 kN/m²")
    # in a project with one, which shows no such field, a file or an agent may still say it
    with says(ProjectError, "There is no load case called 'Snow': the project has Load case 1."):
        tables.add_row(NODE_LOADS, varied(), {"case": "Snow", "node": "6", "fz": "-1"})
    assert tables.add_row(NODE_LOADS, varied(), {
        "case": "load case 1", "node": "6", "fz": "-1"}).message == "Added point load at node 6."


def test_a_new_load_goes_into_the_current_load_case_unless_it_says_another():
    project = frame()
    project.current_case = 3
    texts = {"node": "4", "fz": "-1"}
    assert made(project, tables.add_row(NODE_LOADS, project, texts))[:2] == (
        (3, 4), "Added point load at node 4 in Wind.")
    assert made(project, tables.add_row(NODE_LOADS, project, {**texts, "case": "Self-weight"}))[
        :2] == ((1, 4), "Added point load at node 4 in Self-weight.")


def test_a_sentence_names_the_load_cases_of_the_loads_it_names():
    project = frame()
    for node in (1, 3, 4):
        project.add_node_load(node, NodeLoad(fz=-1e3), case=3)
    assert [NODE_LOADS.named(keys, project) for keys in (
        [(3, 2)], [(3, 1), (3, 2)], [(2, 2), (3, 2)], [(3, n) for n in range(1, 7)],
        [(2, 2), *((3, n) for n in range(1, 6))])] == [
        "point load at node 2 in Wind", "point loads at nodes 1 and 2 in Wind",
        "point loads at node 2 in Floor 5 kN/m² and node 2 in Wind",
        "6 point loads at nodes in Wind", "6 point loads at nodes"]


def test_deleting_nodes_and_members_counts_their_loads_in_every_load_case():
    project = frame()
    project.add_node_load(2, NodeLoad(fz=-5e3), case=2)
    project.add_member_load(2, MemberLoad(wy=1e3), case=3)
    assert "\n  • its loads\n" in NODES.delete_question(project, [2]).text
    assert "the loads at node 2\n" in NODES.delete_question(project, [2, 4]).text
    assert MEMBERS.delete_question(project, [2]).text == (
        "Member 2 has loads, which will be deleted too. Continue?")


def test_the_load_cases_table_shows_what_each_is():
    project = frame()
    assert [shown(LOAD_CASES, project, key) for key in LOAD_CASES.keys(project)] == [
        {"Name": "Self-weight", "Type": "Dead", "Own weight": "Yes", "Category": "", "ψ0": "",
         "ψ1": "", "ψ2": "", "Loads": "0"},
        {"Name": "Floor 5 kN/m²", "Type": "Live", "Own weight": "",
         "Category": "C: where people gather", "ψ0": "0.7", "ψ1": "0.7", "ψ2": "0.6",
         "Loads": "1"},
        {"Name": "Wind", "Type": "Wind", "Own weight": "", "Category": "", "ψ0": "0.6",
         "ψ1": "0.2", "ψ2": "0", "Loads": "1"}]
    column = LOAD_CASES.column("category")
    assert [len(LOAD_CASES.choices(project, column, LOAD_CASES.row(project, key)))
            for key in (1, 2, 3)] == [0, 7, 0]
    assert LOAD_CASES.choices(project, column, {"type": "snow"})[0].startswith("Up to 1000 m")


def test_a_psi_typed_keeps_the_others_and_cleared_is_the_recommended_one_again():
    project = frame()
    key, message, project = into(LOAD_CASES, project, 2, "psi0", "0.5")
    assert message == "Updated load case Floor 5 kN/m²."
    assert project.load_cases[2].psi == (0.5, 0.7, 0.6)
    _, _, project = into(LOAD_CASES, project, 2, "psi2", "0.3")
    assert project.load_cases[2].psi == (0.5, 0.7, 0.3)
    _, _, project = into(LOAD_CASES, project, 2, "psi0", "")
    assert project.load_cases[2].psi == (0.7, 0.7, 0.3)
    _, _, project = into(LOAD_CASES, project, 2, "psi2", " ")
    assert project.load_cases[2].psi is None  # all as recommended: none typed
    # EN 1990 recommends none for these: what is typed is all there is, until it is cleared
    _, _, project = into(LOAD_CASES, project, 3, "type", "Other")
    assert project.load_cases[3].psi_factors is None
    _, _, project = into(LOAD_CASES, project, 3, "psi0", "0.8")
    assert project.load_cases[3].psi == (0.8, 0.0, 0.0)
    _, _, project = into(LOAD_CASES, project, 3, "psi0", "")
    assert project.load_cases[3].psi is None


def test_another_type_or_category_has_its_own_psi_factors():
    project = frame()
    _, _, project = into(LOAD_CASES, project, 2, "psi0", "0.5")
    _, _, other = into(LOAD_CASES, project, 2, "category", "E: storage")
    assert other.load_cases[2].psi_factors == (1.0, 0.9, 0.8)
    _, _, other = into(LOAD_CASES, project, 2, "type", "Wind")
    assert other.load_cases[2].psi_factors == (0.6, 0.2, 0.0) and not other.load_cases[2].category
    assert other.load_cases[2].member_loads == project.load_cases[2].member_loads


def test_a_new_load_case_and_combination_have_the_next_name():
    project = frame()
    assert tables.add_row(LOAD_CASES, project, {}).message == "Added Load case 1."
    project.add_load_case(LoadCase("load case 1"))
    assert tables.add_row(LOAD_CASES, project, {}).label == "Add Load case 2"
    assert tables.add_row(LOAD_CASES, project, {"name": "Snow", "type": "snow"}).message == (
        "Added load case Snow.")
    assert tables.add_row(COMBINATIONS, project, {}).message == "Added Combination 1."
    with says(ProjectError, "There is already a load case called 'wind'."):
        made(project, tables.add_row(LOAD_CASES, project, {"name": "wind"}))


def test_deleting_a_load_case_says_what_goes_with_it():
    project = with_combinations()
    project.add_combination(Combination("Mine", "strength", {1: 1.2, 3: 1.5}))
    project.add_load_case(LoadCase("Empty"))
    question = LOAD_CASES.delete_question(project, [3])
    assert question == Question("Delete load case", (
        "Deleting load case Wind also deletes:\n\n  • its load\n"
        "  • the 9 generated combinations that include it\n"
        "  • its factor in combination Mine\n\nContinue?"))
    assert "  • the members' own weight\n" in LOAD_CASES.delete_question(project, [1]).text
    both = LOAD_CASES.delete_question(project, [2, 3]).text
    assert "load cases Floor 5 kN/m² and Wind" in both and "their 2 loads" in both
    assert LOAD_CASES.delete_question(project, [4]) is None
    _, message, after = made(project, tables.delete_rows(LOAD_CASES, [3], project))
    assert message == "Deleted load case Wind."
    assert [c.name for c in after.combinations.values() if not c.generated] == ["Mine"]
    assert len(after.combinations) == 15 + 1 - 9


def test_the_combinations_table_has_a_column_for_each_load_case():
    project = with_combinations()
    assert shown(COMBINATIONS, project, 1) == {
        "Name": "ULS-1", "For": "Strength (ULS)", "Self-weight (G)": "1.35",
        "Floor 5 kN/m² (Q)": "1.5", "Wind (W)": "0.9", "From": "6.10 · Floor leads"}
    assert shown(COMBINATIONS, project, 5)["Wind (W)"] == "–"
    # the same columns while the load cases are the same, however often they are asked for
    before = COMBINATIONS.shown_columns(project)
    assert COMBINATIONS.shown_columns(copy_project(project)) == before
    project.update_load_case(3, replace(project.load_cases[3], name="Wind X"))
    after = COMBINATIONS.shown_columns(project)
    assert [c.key for c in after] == [c.key for c in before] and after[4].heading == "Wind X (W)"
    assert after != before and after[:4] == before[:4]


def test_a_factor_typed_makes_a_generated_combination_a_typed_one():
    project = with_combinations()
    _, message, after = into(COMBINATIONS, project, 1, "factor3", "0.5")
    assert message == "Updated combination ULS-1."
    assert after.combinations[1].factors == {1: 1.35, 2: 1.5, 3: 0.5}
    assert shown(COMBINATIONS, after, 1)["From"] == "Typed"
    for text in ("", "0", "–"):
        _, _, after = into(COMBINATIONS, project, 1, "factor3", text)
        assert after.combinations[1].factors == {1: 1.35, 2: 1.5}
    with says(ValueError, "The factor of Wind must be a number, not 'x'."):
        into(COMBINATIONS, project, 1, "factor3", "x")
    _, _, after = into(COMBINATIONS, project, 1, "name", "Crowd first")
    assert after.combinations[1].generated  # another name is no other combination


def test_pasted_rows_of_names_and_factors_are_new_combinations():
    project = with_combinations()
    keys = COMBINATIONS.keys(project)
    rows = "Mine\tULS\t1.2\t–\t1.6\nNo name\t\t1\t0.5\t0\n\tsls\t1\t\t1"
    paste = tables.plan_paste(COMBINATIONS, project, keys, [
        (len(keys) + r, c, cell) for r, line in enumerate(rows.split("\n"))
        for c, cell in enumerate(line.split("\t")) if cell])
    written, message, after = made(project, paste)
    assert [row for row, _ in written] == [15, 16, 17]
    assert message == "Pasted into 3 rows of Combinations."
    assert [(c.name, c.purpose, c.factors) for c in list(after.combinations.values())[15:]] == [
        ("Mine", "strength", {1: 1.2, 3: 1.6}), ("No name", "strength", {1: 1.0, 2: 0.5}),
        ("Combination 1", "service", {1: 1.0, 3: 1.0})]


# ---- the same in the Tk app ---------------------------------------------------------------

@pytest.fixture(scope="module")
def editors():
    """The Tk app's input tabs (flexus.gui.editors), or a skip where Tk isn't installed."""
    return pytest.importorskip("flexus.gui.editors")


def tk_tab(editors, spec):
    return editors.TABS[tables.SPECS.index(spec)]


def tk_key(key):
    """A row's key as the Tk tabs have it: a load's is its node or member alone, as they show
    the loads of the current load case."""
    return key[1] if isinstance(key, tuple) else key


def entered(project):
    """What a project's forms show of each row of each table. The Tk forms read again every
    field left as it was, from its 10 figures of text, which can move a value by a bit (IPE
    300's area becomes 0.0053809999999999995 m²), where a TableSpec keeps the value as it
    was. So the projects are compared as the forms show them."""
    return [(spec.title, key, tables.form_texts(spec, spec.row(project, key)))
            for spec in tables.SPECS for key in spec.keys(project)]


class TkField:
    """The Tk variable of a field of a TkForm."""

    def __init__(self, fields, name):
        self.fields, self.name = fields, name

    def get(self):
        return self.fields.get(self.name, "")

    def set(self, value):
        self.fields[self.name] = value


class TkFields(dict):
    """A TkForm's Tk variables by field name, each one reading and writing its field."""

    def __init__(self, fields):
        super().__init__()
        self.fields = fields

    def __missing__(self, name):
        return TkField(self.fields, name)


class TkForm:
    """A Tk input tab without its widgets, on which the tab's own methods run: the text or
    tick in each field of its form, by name, with a section's sizes in its numbered boxes
    ("size 0" on); the row selected; and what it says, shows in red and asks."""

    def __init__(self, tab, project):
        self.tab, self.fields, self.selected = tab, {}, None
        self.said, self.errors = [], []
        self.app = SimpleNamespace(project=project, project_changed=self.said.append)
        self.message = SimpleNamespace(configure=lambda **_: None)
        self.vars = TkFields(self.fields)
        self.params = [(None, None, None, self.vars[f"size {i}"]) for i in range(6)]

    def __getattr__(self, name):  # the rest is the tab's own, run on this form
        value = getattr(self.tab, name)
        return value.__get__(self) if callable(value) else value

    def show_error(self, error):  # the tab's shows it in red, and beeps
        self.errors.append(str(error))

    def _show_params(self, values=None, other=False):  # SectionsTab's, without its boxes
        sizes = () if other else SHAPE_PARAMS[self._shape()]
        for i, (*_, var) in enumerate(self.params):
            var.set((values or {}).get(sizes[i][0], "") if i < len(sizes) else "")

    def fill(self, spec, texts):
        """Type ``texts``, the fields as form_texts gives them, into the form."""
        boxes = {}
        if spec is SECTIONS:
            shape = SECTIONS.form_shape.parse(texts["shape"])
            boxes = {key: f"size {i}" for i, (key, *_) in enumerate(SHAPE_PARAMS[shape])}
        for name, text in texts.items():
            self.fields[boxes.get(name, name)] = text

    def texts(self, spec):
        """The fields, as form_texts gives them: what the Tk form calls the Fill in from box
        of Materials, which fills in the rest, left out."""
        texts = {name: value if isinstance(value, bool) else str(value)
                 for name, value in self.fields.items()
                 if name != "preset" and not name.startswith("size ")}
        if spec is SECTIONS and not self._other():
            for i, (key, *_) in enumerate(SHAPE_PARAMS[self._shape()]):
                texts[key] = self.fields.get(f"size {i}", "")
        return texts


#: What a table and its form have that the Tk app has no fields for: the design data of S2.
DESIGN_FIELDS = {MATERIALS: ("grade", "fy", "fu"), SECTIONS: ("made",)}


def shared(spec, columns):
    """The ``columns`` that the Tk app's table has too."""
    return [c for c in columns if c.key not in DESIGN_FIELDS.get(spec, ())]


def shared_texts(spec, values):
    """form_texts, of the fields that the Tk form has too."""
    texts = tables.form_texts(spec, values)
    return {c.key: texts[c.key] for c in shared(spec, spec.form_columns(values))}


def test_each_table_has_the_tk_tabs_titles_hint_and_columns(editors):
    anchors = {"center": "center", "e": "right", "w": "left"}
    for spec in tables.SPECS:
        tab = tk_tab(editors, spec)
        assert (spec.title, spec.form_title, spec.noun) == (tab.title, tab.form_title, tab.noun)
        # A material's hint goes on to say what its strengths are for.
        assert spec.hint.startswith(tab.hint) and (spec is MATERIALS or spec.hint == tab.hint)
        columns = shared(spec, spec.columns)
        assert tuple(columns) == spec.columns[:len(columns)]
        # The new app right-aligns the ids and node numbers that the Tk tables centre (U9);
        # a tick box stays in the middle.
        assert [(c.header, c.width, c.align) for c in columns] == [
            (header, width, "right" if anchors[anchor] == "center" and c.kind != "check"
             else anchors[anchor])
            for c, (header, width, anchor) in zip(columns, tab.columns, strict=True)]


@pytest.mark.parametrize("name", list(PROJECTS))
def test_tables_and_forms_show_what_the_tk_tabs_show(editors, name):
    """Every cell of every table, the form a new row starts with, and each row's form."""
    project = PROJECTS[name]()
    for spec in tables.SPECS:
        form = TkForm(tk_tab(editors, spec), project)
        assert [(tk_key(key), [c.show(spec.row(project, key)[c.key])
                              for c in shared(spec, spec.columns)])
                for key in spec.keys(project)] == [
            (key, [str(text) for text in row]) for key, row in form.rows()], spec.title
        form.clear_form()
        assert shared_texts(spec, spec.defaults(project)) == form.texts(spec), spec.title
        for key in spec.keys(project):
            form.load_form(tk_key(key))
            if spec is SECTIONS and project.sections[key].shape in editors.OTHER_SHAPES:
                # The Tk tab shows the new app's shapes, an I or an angle, but not their sizes
                assert form.texts(spec) == {"name": key, "shape": editors.OTHER_SHAPES[
                    project.sections[key].shape]}, key
            else:
                assert shared_texts(spec, spec.row(project, key)) == form.texts(spec), key
            # And the 3D view marks the same. For a section or material that no member uses,
            # the Tk tab passes ("members", ()), which marks nothing.
            form.selected = tk_key(key)
            kind, marked = form.current_highlight()
            assert spec.selection(project, [key]).highlight == (
                (kind, marked) if marked != () else (None, None)), key


@pytest.mark.parametrize("spec, key, fields, said", FORM_CASES, ids=case_ids(FORM_CASES))
def test_the_tk_forms_say_the_same_and_make_the_same_edit(editors, spec, key, fields, said):
    project, tk_project = varied(), varied()
    texts = typed(spec, project, key, fields)
    assert form_says(spec, project, key, texts) == said
    form = TkForm(tk_tab(editors, spec), tk_project)
    form.fill(spec, texts)
    form.selected = tk_key(key)
    if key is None:
        form.on_add()
    else:
        form.on_update()
    assert form.said + form.errors == [said]
    assert entered(project) == entered(tk_project)
    assert project.settings == tk_project.settings and project.title == tk_project.title


@pytest.mark.parametrize("spec, key, question, said", DELETE_CASES, ids=case_ids(DELETE_CASES))
def test_the_tk_tabs_ask_and_say_the_same_on_deleting(editors, monkeypatch, spec, key, question,
                                                      said):
    asked = []
    monkeypatch.setattr(editors.messagebox, "askyesno",
                        lambda title, text, **_: asked.append(Question(title, text)) or True)
    project, tk_project = varied(), varied()
    assert delete_says(spec, project, key) == (question, said)
    form = TkForm(tk_tab(editors, spec), tk_project)
    form.selected = tk_key(key)
    form.on_delete()
    assert (asked, form.said + form.errors) == ([question] if question else [], [said])
    assert asdict(project) == asdict(tk_project)


@pytest.mark.parametrize("spec, key, fields, said", ADDED, ids=case_ids(ADDED))
def test_the_tk_forms_go_on_the_same_after_adding(editors, spec, key, fields, said):
    project, tk_project = varied(), varied()
    added = add_through_the_form(spec, project, fields)
    form = TkForm(tk_tab(editors, spec), tk_project)
    form.fill(spec, typed(spec, tk_project, None, fields))
    form.on_add()  # which goes on with the tab's own after_add
    assert form.said == [said]
    assert tables.form_texts(spec, spec.after_add(project, added)) == form.texts(spec)


def test_the_tk_form_fills_in_the_same_from_each_material(editors):
    project = varied()
    form = TkForm(tk_tab(editors, MATERIALS), project)
    for name, values in MATERIALS.presets(project).items():
        form.clear_form()
        form.set("preset", name)
        form._use_preset()
        assert form.texts(MATERIALS) == {key: MATERIALS.column(key).field_text(value)
                                         for key, value in values.items()}, name


@pytest.mark.parametrize("spec", tables.SPECS, ids=lambda spec: spec.title)
def test_the_tk_tabs_say_the_same_without_a_row(editors, spec):
    form = TkForm(tk_tab(editors, spec), varied())
    form.on_update()
    form.on_delete()
    assert form.errors == [
        f"Select a row in the table to change it, or press Add for a new {spec.noun}.",
        "Select a row in the table to delete it."]
