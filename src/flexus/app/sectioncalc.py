"""The section calculator, for any front end: what the Section dialog and Properties' SECTION
block show of a section (docs/design/mockups/Section.dc.html, SectionShape.dc.html and
Solid.dc.html), and the edit the dialog makes.

- SHAPES is the dialog's list; FIELDS the sizes each shape is typed with, STARTS what a
  shape's fields first hold.
- families(), catalogue_entries(), row_text() and search() are the catalogue page.
- property_rows() and notes() are the dialog's PROPERTIES; block_rows() Properties' own.
- parse_outline(), outline_text() and read_outline() are a custom outline's corners.
- edit() adds or updates the section, a tables.Edit, so that it is one step Undo takes back,
  refused as a typed edit is.

A label's subscripts are written in braces: "I_{y}" is I with y below (runs()).
"""

from __future__ import annotations

import functools
import math
import re
from dataclasses import replace

from ..core import units
from ..core.model.project import SHAPE_PARAMS
from ..core.sections import catalogues, properties
from ..io.dxf import library_refusal, read_outlines
from . import tables

__all__ = ["ADD", "CATALOGUE", "FIELDS", "SHAPES", "STANDARDS", "STARTS", "STEEL", "UPDATE",
           "block_rows", "catalogue_entries", "catalogue_entry", "dxf_refusal", "edit",
           "families", "figures", "name_for", "notes", "outline_text", "parse_outline", "plain",
           "property_rows", "read_outline", "required", "row_text", "runs", "search",
           "shape_note", "standard_name", "unit_label"]

#: The density a catalogue's mass per length is worked out with, kg/m³: steel's, as the
#: standards' tables take it.
STEEL = 7850.0
CATALOGUE = "catalogue"
#: The dialog's list: (key, name, icon); the catalogue, then the shapes.
SHAPES = ((CATALOGUE, "From catalogue", "secCatalogue"), ("i", "I or H", "section"),
          ("channel", "Channel", "secChannel"), ("tee", "Tee", "secTee"),
          ("angle", "Angle", "secAngle"), ("box", "Box", "secBox"), ("pipe", "Tube", "chs"),
          ("rectangle", "Rectangle", "secRect"), ("circle", "Circle", "secCircle"),
          ("outline", "Custom outline", "secCustom"))
STANDARDS = catalogues.STANDARDS
#: What the dialog is for, and its primary button.
ADD, UPDATE = ("New section", "Add section"), ("Edit section", "Update section")

#: Each shape's fields: (param, label).
FIELDS = {
    "i": (("h", "Depth h"), ("b", "Flange width b"), ("tw", "Web thickness t_{w}"),
          ("tf", "Flange thickness t_{f}"), ("r", "Root radius r"),
          ("b2", "Bottom width b_{2}"), ("tf2", "Bottom t_{f2}"), ("slope", "Flange slope"),
          ("r2", "Toe radius r_{2}")),
    "channel": (("h", "Depth h"), ("b", "Flange width b"), ("tw", "Web thickness t_{w}"),
                ("tf", "Flange thickness t_{f}"), ("r", "Root radius r"),
                ("r2", "Toe radius r_{2}"), ("slope", "Flange slope")),
    "tee": (("h", "Depth h"), ("b", "Flange width b"), ("tw", "Stem thickness t_{w}"),
            ("tf", "Flange thickness t_{f}"), ("r", "Root radius r")),
    "angle": (("h", "Leg h"), ("b", "Leg b"), ("t", "Thickness t"),
              ("r1", "Root radius r_{1}"), ("r2", "Toe radius r_{2}")),
    "box": (("h", "Depth h"), ("b", "Width b"), ("t", "Wall thickness t"),
            ("ro", "Outer radius r_{o}"), ("ri", "Inner radius r_{i}")),
    "pipe": (("d", "Diameter D"), ("t", "Wall thickness t")),
    "rectangle": (("b", "Width b"), ("h", "Depth h")),
    "circle": (("d", "Diameter d"),),
}

_MM = 1e-3
#: What each shape's fields hold first, in metres (a slope in percent): a usual size.
STARTS = {shape: {k: v if k == "slope" else v * _MM for k, v in sizes.items()}
          for shape, sizes in {
              "i": dict(h=300, b=150, tw=7.1, tf=10.7, r=15),
              "channel": dict(h=200, b=75, tw=8.5, tf=11.5, r=11.5),
              "tee": dict(h=100, b=100, tw=11, tf=11, r=11),
              "angle": dict(h=100, b=100, t=10, r1=12, r2=6),
              "box": dict(h=200, b=100, t=8),
              "pipe": dict(d=168.3, t=8),
              "rectangle": dict(b=100, h=200),
              "circle": dict(d=100),
          }.items()}
STARTS["outline"] = {"rings": (((0.0, 0.0), (0.1, 0.0), (0.1, 0.02), (0.02, 0.02),
                                (0.02, 0.15), (0.0, 0.15)),)}


def required(shape, key):
    """Whether the size ``key`` of ``shape`` must be given."""
    return next(needed for k, _l, _q, needed in SHAPE_PARAMS[shape] if k == key)


def unit_label(shape, key):
    """The unit a field is typed in."""
    return "%" if key == "slope" else units.unit("dim")


def runs(label):
    """``label`` as pieces (text, subscript): "I_{y} = I_{z}" is I, y (below), " = I", z. Braces
    that no _ comes before, "Factors {φ}", are around a symbol that keeps its case in a heading,
    and aren't said."""
    out = []
    for index, piece in enumerate(re.split(r"_\{([^}]*)\}", label)):
        below = index % 2 == 1
        piece = piece if below else re.sub(r"[{}]", "", piece)
        if piece:
            out.append((piece, below))
    return out


def plain(label):
    """``label`` without its subscripts' marks."""
    return "".join(text for text, _ in runs(label))


# ---- the catalogue -------------------------------------------------------------------------

@functools.cache
def families(standard):
    """The families of ``standard``, in table order."""
    return tuple(dict.fromkeys(e.family for e in catalogues.entries()
                               if e.standard == standard))


@functools.cache
def catalogue_entries(standard, family):
    return tuple(e for e in catalogues.entries()
                 if e.standard == standard and e.family == family)


def _figure(value, places):
    return f"{value:.{places}f}"


@functools.cache
def _mass(designation):
    return properties(catalogues.lookup(designation), rho=STEEL).mass


def row_text(entry):
    """A size's row: (designation, "300 × 150 · 42.2 kg/m"), its depth and width in mm, or
    in inches as AISC writes them, then its mass per length, kg/m or lb/ft."""
    sizes = entry.sizes
    aisc = entry.standard == "AISC"
    scale = catalogues.INCH if aisc else catalogues.MM

    def number(value):
        return f"{round(value / scale, 2):g}"

    if "d" in sizes:
        across = number(sizes["d"])
    else:
        across = f"{number(sizes['h'])} × {number(sizes['b'])}"
    mass = _mass(entry.designation)
    unit = "lb/ft" if aisc else "kg/m"
    mass = mass / units.factor("mass_length", unit)
    return entry.designation, f"{across} · {_figure(mass, 1)} {unit}"


def search(standard, family, text):
    """The size ``text`` finds as a person types it: the first of ``family`` whose
    designation starts with it, or else of the standard's, ``text`` read with the family's
    name before it too ("300" in IPE is IPE 300). None if it finds none."""
    if not text.strip():
        return None
    found = catalogues.find(text, standard)
    mine = [e for e in found if e.family == family]
    if mine:
        return mine[0]
    if found:
        return found[0]
    wanted = catalogues.find(family + text, standard)
    return next((e for e in wanted if e.family == family), None)


def catalogue_entry(definition):
    """The catalogue size that ``definition`` is, by its designation or else its shape and
    sizes (EN's first), or None."""
    if definition.size:
        return catalogues.entry(definition.size)
    for entry in catalogues.entries():
        if entry.shape != definition.shape:
            continue
        sizes = entry.sizes
        if set(sizes) == set(definition.params) and all(
                math.isclose(definition.params[k], v, rel_tol=1e-9) for k, v in sizes.items()):
            return entry
    return None


_STANDARD = {"IPE": "EN 10365", "HEA": "EN 10365", "HEB": "EN 10365", "HEM": "EN 10365",
             "UPN": "EN 10365", "UPE": "EN 10365", "L": "EN 10056-1", "CHS": "EN 10210-2",
             "RHS": "EN 10210-2", "SHS": "EN 10210-2"}


def standard_name(entry):
    """The table a catalogue size is checked against."""
    return "AISC" if entry.standard == "AISC" else _STANDARD[entry.family]


# ---- names ---------------------------------------------------------------------------------

def name_for(definition):
    """The name a new section of these sizes is given: its catalogue designation, or else
    its sizes as the standards write them ("L 100 × 100 × 10"), in the dimension unit."""
    if definition.size:
        return definition.size
    p = definition.params

    def n(*keys):
        return " × ".join(units.fmt(units.to_display("dim", p[k]), 5) for k in keys)

    shape = definition.shape
    if shape == "i":
        name = f"I {n('h', 'b', 'tw', 'tf')}"
    elif shape == "channel":
        name = f"U {n('h', 'b', 'tw', 'tf')}"
    elif shape == "tee":
        name = f"T {n('h', 'b', 'tw', 'tf')}"
    elif shape == "angle":
        name = f"L {n('h', 'b', 't')}"
    elif shape == "box":
        name = f"{'SHS' if p['h'] == p['b'] else 'RHS'} {n('h', 'b', 't')}"
    elif shape == "pipe":
        name = f"CHS {n('d', 't')}"
    elif shape == "rectangle":
        name = f"Rectangle {n('b', 'h')}"
    elif shape == "circle":
        name = f"Circle {n('d')}"
    else:
        name = "Custom outline"
    return name[:40]


# ---- what is shown of a section --------------------------------------------------------------

def figures(value, digits):
    """``value`` to ``digits`` significant figures, the zeros kept: 80.50, 73.0, 8356."""
    if value is None or not math.isfinite(value):
        return "—"
    size = abs(value)
    if size == 0:
        return "0"
    if not 1e-3 <= size < 1e7:
        return units.fmt(value, digits)
    places = max(0, digits - 1 - math.floor(math.log10(float(f"{size:.{digits - 1}e}"))))
    text = f"{value:.{places}f}"
    return text.replace("-", "−")


#: The unit radii of gyration are shown in, by the areas' unit: cm beside cm², as the tables
#: write them.
_RADIUS = {"mm²": "mm", "cm²": "cm", "m²": "m", "in²": "in"}


def _shown_unit(quantity):
    label = units.unit(quantity)
    return label.replace("×10³", "× 10³")


class _Values:
    """A section's values as rows (label, text, unit)."""

    def __init__(self, digits):
        self.digits = digits

    def of(self, label, quantity, value):
        shown = None if value is None else units.to_display(quantity, value)
        return label, figures(shown, self.digits), _shown_unit(quantity)

    def radius(self, label, value):
        unit = _RADIUS[units.unit("area")]
        return label, f"{value / units.factor('length', unit):.2f}", unit

    def mass(self, value):
        return "Mass", f"{units.to_display('mass_length', value):.1f}", units.unit("mass_length")

    def distance(self, label, value):
        return label, f"{units.to_display('dim', value):.1f}", units.unit("dim")


def _digits(definition):
    """As the tables give them: angles' to 3 figures (EN 10056-1), others' to 4."""
    return 3 if definition.shape == "angle" else 4


def _found(definition):
    return properties(definition, rho=None if definition.shape == "general" else STEEL)


def property_rows(definition):
    """The dialog's PROPERTIES of ``definition``, a checked SectionDef: two columns of rows
    (label, value, unit)."""
    p = _found(definition)
    v = _Values(_digits(definition))
    area = v.of("A", "area", p.A)
    if p.alpha:
        equal = math.isclose(p.Iy, p.Iz, rel_tol=1e-9) and math.isclose(p.yc, p.zc,
                                                                        rel_tol=1e-9)
        iuv = [v.of("I_{u}", "inertia", p.Iu), v.of("I_{v}", "inertia", p.Iv)]
        torsion = v.of("I_{t}", "inertia", p.It)
        if equal:
            left = [area, v.of("I_{y} = I_{z}", "inertia", p.Iy), *iuv, torsion, v.mass(p.mass)]
            right = [v.distance("c_{y} = c_{z}", p.yc), v.radius("i_{y} = i_{z}", p.iy),
                     v.radius("i_{u}", p.iu), v.radius("i_{v}", p.iv),
                     v.of("W_{el,y} = W_{el,z}", "section_modulus", p.Wel_y)]
        else:
            left = [area, v.of("I_{y}", "inertia", p.Iy), v.of("I_{z}", "inertia", p.Iz), *iuv,
                    torsion, v.mass(p.mass)]
            right = [v.distance("c_{y}", p.yc), v.distance("c_{z}", p.zc),
                     v.radius("i_{u}", p.iu), v.radius("i_{v}", p.iv),
                     v.of("W_{el,y}", "section_modulus", p.Wel_y),
                     v.of("W_{el,z}", "section_modulus", p.Wel_z)]
        return left, right
    left = [area, v.of("I_{y}", "inertia", p.Iy), v.of("I_{z}", "inertia", p.Iz),
            v.of("I_{t}", "inertia", p.It)]
    if p.Iw is not None:
        left.append(v.of("I_{w}", "warping", p.Iw))
    left += [v.radius("i_{y}", p.iy), v.radius("i_{z}", p.iz)]
    right = [v.of("W_{el,y}", "section_modulus", p.Wel_y),
             v.of("W_{el,z}", "section_modulus", p.Wel_z),
             v.of("W_{pl,y}", "section_modulus", p.Wpl_y),
             v.of("W_{pl,z}", "section_modulus", p.Wpl_z),
             v.of("A_{vz}", "area", p.Avz), v.mass(p.mass)]
    return left, right


def block_rows(definition):
    """Properties' SECTION block of ``definition``: A and Iy, Iz, or Iu, Iv where its
    principal axes are at an angle, as rows (label, value, unit)."""
    p = _found(definition)
    v = _Values(_digits(definition))
    second = (("I_{u}", p.Iu), ("I_{v}", p.Iv)) if p.alpha else (("I_{y}", p.Iy),
                                                                 ("I_{z}", p.Iz))
    return [v.of("A", "area", p.A), *(v.of(label, "inertia", value)
                                      for label, value in second)]


def shape_note(definition):
    """The muted line under an angle's or an outline's fields, or None."""
    if definition.shape not in ("angle", "outline"):
        return None
    alpha = properties(definition).alpha
    if not alpha:
        return None
    turn = f"{abs(alpha):.1f}".removesuffix(".0")
    if definition.shape == "angle":
        kind = "Equal" if math.isclose(definition.params["h"],
                                       definition.params["b"], rel_tol=1e-9) else "Unequal"
        return f"{kind} angle: the principal axes are at {turn}°."
    return f"The principal axes are at {turn}°."


def notes(definition):
    """The muted lines under the dialog's PROPERTIES."""
    shape, p = definition.shape, definition.params
    entry = catalogue_entry(definition)
    first = "Worked out from the dimensions."
    if entry is not None:
        first = ("Worked out from the dimensions; checked against the "
                 f"{standard_name(entry)} table.")
    dim = units.unit("dim")

    def size(key):
        return f"{units.fmt(units.to_display('dim', p[key]))} {dim}"

    if shape == "angle":
        return [first, "I_{t} by thin-walled theory, (h + b − t) t³ / 3, without the fillets.",
                "c is the centroid’s distance from each outer face; S is the shear centre."]
    if shape == "outline":
        return [first, "I_{t}, I_{w} and the shear centre are worked out on a mesh."]
    if shape == "rectangle":
        return [first, "I_{t} is the torsion constant."]
    second = "I_{t} is the torsion constant, I_{w} the warping constant."
    if p.get("r"):
        second += f" Root radius {size('r')}."
    return [first, second]


# ---- a custom outline ------------------------------------------------------------------------

def outline_text(rings):
    """The corners of a custom outline's ``rings`` (metres) as the dialog writes them: one
    "y, z" pair to a line in the dimension unit, a blank line before each hole."""
    return "\n\n".join(
        "\n".join(f"{units.field_text(units.to_display('dim', y))}, "
                  f"{units.field_text(units.to_display('dim', z))}" for y, z in ring)
        for ring in rings)


def parse_outline(text):
    """The rings (metres) that outline_text's ``text`` gives. Raises ValueError, naming the
    line, for one that isn't a pair of numbers."""
    rings, ring = [], []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            if ring:
                rings.append(tuple(ring))
                ring = []
            continue
        pair = [part for part in re.split(r"[,;\s]+", line.strip()) if part]
        try:
            y, z = (units.parse(part, "a corner") for part in pair)
        except ValueError:
            raise ValueError(f"Line {number} of the outline: give two numbers, y and z, such "
                             "as 100, 50.") from None
        ring.append((units.to_si("dim", y), units.to_si("dim", z)))
    if ring:
        rings.append(tuple(ring))
    if not rings:
        raise ValueError("Type the outline's corners, one y, z pair to a line.")
    return tuple(rings)


def dxf_refusal():
    """Why a DXF can't be read here, or None: ezdxf comes with the files extra."""
    return library_refusal()


def read_outline(path):
    """The rings (metres) of the closed polylines of the DXF at ``path``: the largest the
    outer boundary, the rest holes, in the drawing's unit, or else the dimension unit."""
    unit, found = read_outlines(path)
    found = [ring for ring in found if len(ring) >= 3]
    if not found:
        raise ValueError("The drawing has no closed polyline to take an outline from.")
    scale = units.factor("length", unit) if unit else units.factor("dim", units.unit("dim"))

    def area(ring):
        return abs(sum(a[0] * b[1] - b[0] * a[1]
                       for a, b in zip(ring, ring[1:] + ring[:1], strict=True)))

    found.sort(key=area, reverse=True)
    left = min(x for x, _ in found[0])
    bottom = min(y for _, y in found[0])
    return tuple(tuple(((x - left) * scale, (y - bottom) * scale) for x, y in ring)
                 for ring in found)


# ---- the edit --------------------------------------------------------------------------------

def edit(project, old, name, definition):
    """The tables.Edit that adds the section ``definition`` as ``name``, or, with ``old``,
    updates the section of that name to it, renamed if ``name`` differs; or None if that
    changes nothing. The project refuses it, as it does a typed edit, as it is made.

    How it is made isn't among a shape's sizes, so a section keeps that with other sizes of its
    shape; but one that was typed and is now from a catalogue is made as its standard says."""
    spec = next(spec for spec in tables.SPECS if spec.name == "sections")
    name = str(name).strip()
    if old is None:
        named = spec.named([name])
        return tables.Edit(f"Add {named}",
                           lambda p: p.add_section(name, definition), f"Added {named}.")
    kept = project.sections.get(old)
    if kept is not None and definition.made is None and kept.shape == definition.shape and (
            kept.size or not definition.size):
        definition = replace(definition, made=kept.made)
    if kept is not None and name == old and (
            kept.shape, kept.params, kept.size, kept.made) == (
            definition.shape, definition.params, definition.size, definition.made):
        return None
    return tables.Edit(f"Change {spec.named([old])}",
                       lambda p: p.update_section(old, name, definition),
                       f"Updated {spec.named([name])}.")
