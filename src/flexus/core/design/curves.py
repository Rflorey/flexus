"""The buckling curves of EN 1993-1-1:2005: which one a section takes when it buckles about its y
axis and about its z axis, by its shape and how it is made (Table 6.2), and the imperfection
factor of each (Table 6.1).
"""

from __future__ import annotations

from dataclasses import replace

__all__ = ["ALPHA", "MADE", "S460", "as_made", "buckling_curves", "cornerless", "how_made",
           "listed"]

#: The imperfection factor alpha of each buckling curve (Table 6.1).
ALPHA = {"a0": 0.13, "a": 0.21, "b": 0.34, "c": 0.49, "d": 0.76}

#: The ways a section of each shape can be made, as (value, words), in the order a list offers
#: them. The shapes that aren't here have one curve however they are made.
MADE = {
    "i": (("rolled", "Rolled"), ("welded", "Welded from plates")),
    "pipe": (("hot", "Hot finished, EN 10210"), ("cold", "Cold formed, EN 10219")),
    "box": (("hot", "Hot finished, EN 10210"), ("cold", "Cold formed, EN 10219"),
            ("welded", "Welded from plates")),
}
#: The yield strength (Pa) from which Table 6.2's column of S460 holds.
S460 = 460e6
#: The outer corner radius of a cold formed tube, over the thickness of its wall, up to each
#: thickness (m), which EN 10219-2 works its properties out with. The inner one is a wall less.
COLD_CORNERS = ((0.006, 2.0), (0.010, 2.5), (float("inf"), 3.0))


def listed(section):
    """The catalogue's entry for the size of ``section`` (a SectionDef), None if it has none."""
    from ..sections.catalogues import entry

    return entry(section.size) if section.size else None


def how_made(section):
    """How ``section`` (a SectionDef) is made: what was chosen (SectionDef.made), or else what
    its size and shape say. A catalogue size is made as its standard says: EN 10210's tubes are
    hot finished, and AISC's cold formed. Of the sizes that are typed, an I with a root radius is
    rolled and one without is welded, and a tube is cold formed, the more cautious of the two.
    None for a shape that has one curve however it is made."""
    if section.shape not in MADE:
        return None
    if section.made:
        return section.made
    found = listed(section)
    if section.shape == "i":
        return "rolled" if found is not None or section.params.get("r") else "welded"
    return "hot" if found is not None and found.standard == "EN" else "cold"


def cornerless(section):
    """Whether ``section`` (a SectionDef) is a rectangular tube that isn't hot finished, but whose
    own properties are those with a hot finished one's corners: its radii weren't typed, or it is
    said to be cold formed and has the radii of a size of EN 10210, which is for the others."""
    if section.shape != "box":
        return False
    made = how_made(section)
    if "ro" in section.params or "ri" in section.params:
        found = listed(section) if made == "cold" else None
        return found is not None and found.standard == "EN"
    return made != "hot"


def as_made(section, corners=COLD_CORNERS):
    """``section`` (a SectionDef) with the corners that the way it is made gives it, if it is
    cornerless(): a cold formed tube's are rounder than those of a hot finished one, so there is
    less of it, and a box welded from plates has sharp ones. ``corners`` are the outer radii of
    a cold formed one, as COLD_CORNERS has them."""
    if not cornerless(section):
        return section
    p, outer = section.params, 0.0
    if how_made(section) == "cold":
        times = next(times for most, times in corners if p["t"] <= most * (1 + 1e-9))
        outer = min(times * p["t"], min(p["h"], p["b"]) / 2)
    return replace(section, params={**p, "ro": outer, "ri": max(outer - p["t"], 0.0)}, size=None)


def buckling_curves(section, fy):
    """The buckling curves of ``section`` (a SectionDef) in steel of the yield strength ``fy``
    (Pa, the grade's own: that of its thinnest parts), about its y and its z axis: ("a", "b").
    None for typed-in properties, whose shape isn't known.

    A singly symmetric I goes by its wider and by its thicker flange. Of a welded box, the welds
    aren't known, so one that would take curve c with thick welds takes it."""
    shape, made, p = section.shape, how_made(section), section.params
    strong = fy >= S460 * (1 - 1e-9)
    if shape == "general":
        return None
    if shape == "i":
        thick, wide = max(p["tf"], p.get("tf2") or 0.0), max(p["b"], p.get("b2") or 0.0)
        if made == "welded":
            return ("b", "c") if thick <= 0.040 else ("c", "d")
        if thick > 0.100:
            return ("c", "c") if strong else ("d", "d")
        if thick > 0.040 or p["h"] / wide <= 1.2:
            return ("a", "a") if strong else ("b", "c")
        return ("a0", "a0") if strong else ("a", "b")
    if made == "hot":
        return ("a0", "a0") if strong else ("a", "a")
    if made == "welded":  # a box
        thin = max(p["b"], p["h"]) / p["t"] >= 30
        return ("b", "b") if thin else ("c", "c")
    if shape == "angle":
        return "b", "b"
    return "c", "c"  # cold formed tubes, channels, tees and solid sections
