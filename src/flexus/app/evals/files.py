"""The input files of the folder tasks, written fresh into a task's folder. ezdxf and
openpyxl (the files extra) are imported only when one is written."""

from __future__ import annotations

import csv
from pathlib import Path

__all__ = ["BEAMS", "COLUMNS", "LOADS", "NODES", "dxf_portal", "spreadsheet_frame"]

# The spreadsheet's frame: plan 6 m (X) x 4 m (Y), levels 0, 3.5 and 6.5 m.
_PLAN = ((0, 0), (6, 0), (6, 4), (0, 4))
#: Node number -> (x, y, z) in m.
NODES = {4 * level + i + 1: (x, y, z) for level, z in enumerate((0.0, 3.5, 6.5))
         for i, (x, y) in enumerate(_PLAN)}
#: Members 1 to 8, type C, and 9 to 16, type B, as (from, to).
COLUMNS = ((1, 5), (2, 6), (3, 7), (4, 8), (5, 9), (6, 10), (7, 11), (8, 12))
BEAMS = ((5, 6), (6, 7), (7, 8), (8, 5), (9, 10), (10, 11), (11, 12), (12, 9))
#: Node number -> (Fx, Fy, Fz) in kN.
LOADS = {**{n: (0, 0, -20) for n in (5, 6, 7, 8)},
         9: (5, 0, -15), **{n: (0, 0, -15) for n in (10, 11, 12)}}

_SCHEDULE = (("Layer", "Shape", "Width (mm)", "Depth (mm)"),
             ("COLUMNS", "rectangle", 250, 500),
             ("RAFTERS", "rectangle", 200, 450))


def _write_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerows(rows)


def dxf_portal(folder):
    """An elevation of a portal frame in millimetres, and its section schedule."""
    import ezdxf

    folder = Path(folder)
    drawing = ezdxf.new()
    drawing.header["$INSUNITS"] = 4  # millimetres
    for layer in ("COLUMNS", "RAFTERS", "GRID"):
        drawing.layers.add(layer)
    space = drawing.modelspace()
    for layer, lines in (
            ("COLUMNS", (((0, 0), (0, 6000)), ((12000, 0), (12000, 6000)))),
            ("RAFTERS", (((0, 6000), (6000, 7500)), ((6000, 7500), (12000, 6000)))),
            ("GRID", (((-1000, 0), (13000, 0)),))):
        for start, end in lines:
            space.add_line(start, end, dxfattribs={"layer": layer})
    space.add_text("ELEVATION A", dxfattribs={"layer": "GRID", "height": 250}
                   ).set_placement((0, -1000))
    drawing.saveas(folder / "elevation.dxf")
    _write_csv(folder / "sections.csv", _SCHEDULE)


def spreadsheet_frame(folder):
    """model.xlsx, with its Nodes, Members and Supports sheets, and loads.csv."""
    import openpyxl

    folder = Path(folder)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Nodes"
    sheet.append(["Node", "X (m)", "Y (m)", "Z (m)"])
    for number, xyz in NODES.items():
        sheet.append([number, *xyz])
    sheet = book.create_sheet("Members")
    sheet.append(["Member", "From", "To", "Type"])
    typed = [(*ends, "C") for ends in COLUMNS] + [(*ends, "B") for ends in BEAMS]
    for number, (start, end, kind) in enumerate(typed, 1):
        sheet.append([number, start, end, kind])
    sheet = book.create_sheet("Supports")
    sheet.append(["Node", "Restraint"])
    for number in (1, 2, 3, 4):
        sheet.append([number, "fixed"])
    book.save(folder / "model.xlsx")
    _write_csv(folder / "loads.csv",
               [("Node", "Fx (kN)", "Fy (kN)", "Fz (kN)"),
                *((n, *forces) for n, forces in LOADS.items())])
