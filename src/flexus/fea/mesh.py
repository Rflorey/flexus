"""The beam engine's objects, built from what a person entered in a project.

The project model (flexus.core.model.project) describes materials and sections the way
the desktop app's forms take them. These functions make the Material and Section that
the solver uses.
"""

from __future__ import annotations

from .materials.elastic import Material
from .sections.elastic import Section


def build_material(definition):
    """The Material for a project's MaterialDef."""
    return Material.isotropic(definition.E, definition.nu, definition.rho)


def build_section(definition, nu=0.3):
    """The Section for a project's SectionDef. ``nu``, the material's Poisson's ratio, sets
    the shear correction of the standard shapes; a general section takes none."""
    p = definition.params
    if definition.shape == "rectangle":
        return Section.rectangle(p["b"], p["h"], nu)
    if definition.shape == "circle":
        return Section.circle(p["d"], nu)
    if definition.shape == "pipe":
        return Section.pipe(p["d"], p["t"], nu)
    return Section(A=p["A"], Iy=p["Iy"], Iz=p["Iz"], J=p["J"], cy=p.get("cy"), cz=p.get("cz"))
