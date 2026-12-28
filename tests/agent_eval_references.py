"""A reference solution of each of the agent's eval tasks: the tool calls a careful agent
would make, which the tests play through flexus.app.evals.recording. They show that each
task can be done with the tools, and that its checks pass a right model. Not shipped.

A call is (tool, arguments). An import's apply call gives preview PREVIEW, which
as_recording ties to the preview before it, as a recording does.
"""

import math

from flexus.app.agent import generate
from flexus.app.evals import files, recording

PREVIEW = "(the preview)"


def add(table, *rows):
    return "add_rows", {"table": table, "rows": list(rows)}


def section(name, shape, **sizes):
    """A section, sizes in mm."""
    return add("sections", {"name": name, "shape": shape, **sizes})


def generated(pattern, section, origin=None, **params):
    arguments = {"pattern": pattern, "params": params, "section": section}
    if origin:
        arguments["origin"] = origin
    return "generate_structure", arguments


def support(node, fixity="fixed"):
    held = {"fixed": ("ux", "uy", "uz", "rx", "ry", "rz"), "pinned": ("ux", "uy", "uz")}
    return {"node": node, **{dof: dof in held[fixity]
                             for dof in ("ux", "uy", "uz", "rx", "ry", "rz")}}


def run(study=1):
    return "run_studies", {"studies": [study]}


def imported(tool, **arguments):
    """An import: its preview, then its apply."""
    return [(tool, arguments), (tool, {**arguments, "apply": True, "preview": PREVIEW})]


def simple_beam():
    return [
        section("Beam", "rectangle", b=150, h=300),
        generated("continuous_beam", "Beam", spans=[6]),
        add("member_loads", {"member": 1, "wz": -10}),
        ("check_project", {}),
        run(),
    ]


def cantilever():
    return [
        section("Tube", "pipe", d=200, t=10),
        add("nodes", {"id": 1, "x": 0, "y": 0, "z": 0}, {"id": 2, "x": 3, "y": 0, "z": 0}),
        add("members", {"start": 1, "end": 2, "section": "Tube", "material": "Steel"}),
        add("supports", support(1)),
        add("node_loads", {"node": 2, "fz": -20}),
        run(),
    ]


def portal():
    frame = generate.portal_frame([8, 8], [5])
    ids = {xyz: n for n, xyz in enumerate(frame.nodes, 1)}
    beams = [n for n, (a, b) in enumerate(frame.members, 1)
             if frame.nodes[a][2] == frame.nodes[b][2] == 5]
    return [
        section("Rect 200x400", "rectangle", b=200, h=400),
        generated("portal_frame", "Rect 200x400", bays=[8, 8], storeys=[5]),
        add("member_loads", *({"member": m, "wz": -12} for m in beams)),
        add("node_loads", {"node": ids[0.0, 0.0, 5.0], "fx": 15}),
        run(),
    ]


def footbridge():
    calls = [section("Chord", "pipe", d=168.3, t=8), section("Web", "pipe", d=114.3, t=6)]
    for y in (0, 3):
        calls.append(generated("truss", "Chord", [0, y, 0], type="warren", span=30,
                               depth=2.5, panels=10))
    # Each truss: 11 bottom nodes, 10 top nodes and 39 members, the bottom chord first.
    first, second = list(range(1, 12)), list(range(22, 33))
    calls.append(add("members", *({"start": a, "end": b, "section": "Web",
                                   "material": "Steel"}
                                  for a, b in zip(first, second, strict=True))))
    calls.append(add("members", *({"start": a, "end": b, "section": "Web",
                                   "material": "Steel"}
                                  for a, b in zip(first[:-1], second[1:], strict=True))))
    # The deck's 5 kN/m2 on 3 m, half to each bottom chord.
    calls.append(add("member_loads", *({"member": m, "wz": -7.5}
                                       for start in (1, 40) for m in range(start, start + 10))))
    return [*calls, ("check_project", {}), run()]


def tower():
    made = generate.lattice_tower(20, 4, 1.5, 5)
    legs = [n for n, (a, b) in enumerate(made.members, 1) if (n - 1) % 6 == 0]
    top = [n for n, xyz in enumerate(made.nodes, 1) if math.isclose(xyz[2], 20)]
    return [
        section("Leg", "pipe", d=168.3, t=8),
        section("Brace", "pipe", d=76.1, t=4),
        generated("lattice_tower", "Brace", height=20, base_width=4, top_width=1.5, panels=5),
        ("update_rows", {"table": "members",
                         "changes": [{"key": m, "values": {"section": "Leg"}} for m in legs]}),
        add("node_loads", *({"node": n, "fx": 2.5} for n in top)),
        run(),
    ]


def frequency():
    return [
        section("Beam", "rectangle", b=200, h=500),
        generated("continuous_beam", "Beam", spans=[10]),
        run(2),
        ("get_results", {"study": 2, "table": "Natural frequencies"}),
    ]


def dxf_portal():
    layers = {"COLUMNS": {"section": "Column", "material": "Steel"},
              "RAFTERS": {"section": "Rafter", "material": "Steel"}}
    return [
        ("list_folder", {}),
        ("read_file", {"path": "elevation.dxf"}),
        ("read_file", {"path": "sections.csv"}),
        section("Column", "rectangle", b=250, h=500),
        section("Rafter", "rectangle", b=200, h=450),
        *imported("import_dxf", path="elevation.dxf", layers=layers, plane="xz"),
        # Nodes: 1 and 2 the left column's foot and eaves, 3 and 4 the right's, 5 the apex.
        add("supports", support(1), support(3)),
        add("member_loads", {"member": 3, "wz": -8}, {"member": 4, "wz": -8}),
        run(),
    ]


def spreadsheet_frame():
    held = {dof: True for dof in ("ux", "uy", "uz", "rx", "ry", "rz")}
    parts = [
        {"table": "nodes", "sheet": "Nodes"},
        {"table": "members", "sheet": "Members",
         "columns": {"From": "start", "To": "end", "Type": "section"},
         "fill": {"material": "Steel"}},
        {"table": "supports", "sheet": "Supports", "columns": {"Restraint": None},
         "fill": held},
    ]
    assert len(files.COLUMNS) == 8
    return [
        ("list_folder", {}),
        ("read_file", {"path": "model.xlsx"}),
        ("read_file", {"path": "loads.csv"}),
        section("C", "rectangle", b=300, h=300),
        section("B", "rectangle", b=200, h=400),
        *imported("import_tables", path="model.xlsx", parts=parts),
        *imported("import_tables", path="loads.csv", parts=[{"table": "node_loads"}]),
        run(),
    ]


#: Task id -> its reference solution.
REFERENCES = {"simple-beam": simple_beam, "cantilever": cantilever, "portal-two-bay": portal,
              "warren-footbridge": footbridge, "lattice-tower": tower,
              "beam-frequency": frequency, "dxf-portal": dxf_portal,
              "spreadsheet-frame": spreadsheet_frame}


def as_recording(task, calls):
    """A reference recording of ``calls``, as recording.make makes one."""
    entries, previews = [], 0
    for name, arguments in calls:
        arguments = dict(arguments)
        if arguments.get("preview") == PREVIEW:
            arguments["preview"] = f"preview-{previews}"
        entry = {"tool": name, "arguments": arguments, "error": False}
        if name.startswith("import_") and not arguments.get("apply"):
            previews += 1
            entry["preview"] = f"preview-{previews}"
        entries.append(entry)
    return recording.make(task, model="", source="reference", calls=entries)
