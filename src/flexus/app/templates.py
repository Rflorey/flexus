"""Starting points for new projects: a blank project, material presets, and worked examples."""

from __future__ import annotations

from dataclasses import replace

from ..core.dofs import DOF_NAMES
from ..core.model.project import MaterialDef, MemberDef, MemberLoad, NodeLoad, Project, SectionDef

#: Typical values for common materials (E in Pa, density in kg/m³).
MATERIALS = {
    "Structural steel": MaterialDef(E=200e9, nu=0.3, rho=7850.0),
    "Stainless steel": MaterialDef(E=193e9, nu=0.29, rho=8000.0),
    "Aluminum 6061-T6": MaterialDef(E=68.9e9, nu=0.33, rho=2700.0),
    "Concrete": MaterialDef(E=30e9, nu=0.2, rho=2400.0),
    "Softwood timber": MaterialDef(E=11e9, nu=0.3, rho=500.0),
}

# Published properties of two common European rolled sections (SI units).
IPE_300 = SectionDef("general", {"A": 53.81e-4, "Iy": 8356e-8, "Iz": 603.8e-8, "J": 20.12e-8,
                                 "cy": 0.075, "cz": 0.150})
HEB_200 = SectionDef("general", {"A": 78.08e-4, "Iy": 5696e-8, "Iz": 2003e-8, "J": 59.28e-8,
                                 "cy": 0.100, "cz": 0.100})

FIXED = DOF_NAMES


def _base(title, planar=False, self_weight=False):
    project = Project(title=title)
    project.settings.planar = planar
    project.settings.self_weight = self_weight
    project.add_material("Steel", replace(MATERIALS["Structural steel"]))
    return project


def _section(project, name, section):
    project.add_section(name, SectionDef(section.shape, dict(section.params)))


def blank():
    """A new project with steel and one rectangular section, ready for nodes and members."""
    project = _base("Untitled")
    _section(project, "Rect 100x200", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    return project


def cantilever():
    """A 3 m steel cantilever with 10 kN pushing down on its tip."""
    project = _base("Cantilever beam", planar=True)
    _section(project, "Rect 100x200", SectionDef("rectangle", {"b": 0.1, "h": 0.2}))
    project.add_node(1, (0.0, 0.0, 0.0))
    project.add_node(2, (3.0, 0.0, 0.0))
    project.add_member(1, MemberDef(1, 2, "Rect 100x200", "Steel"))
    project.add_support(1, FIXED)
    project.add_node_load(2, NodeLoad(fz=-10e3))
    return project


def simply_supported():
    """A 6 m beam on a pin and a roller, carrying 10 kN/m."""
    project = _base("Simply supported beam", planar=True)
    _section(project, "Rect 100x300", SectionDef("rectangle", {"b": 0.1, "h": 0.3}))
    for nid, x in ((1, 0.0), (2, 3.0), (3, 6.0)):
        project.add_node(nid, (x, 0.0, 0.0))
    for mid in (1, 2):
        project.add_member(mid, MemberDef(mid, mid + 1, "Rect 100x300", "Steel"))
        project.add_member_load(mid, MemberLoad(wz=-10e3))
    project.add_support(1, ("ux", "uz"))
    project.add_support(3, ("uz",))
    return project


def portal_frame():
    """A fixed-base steel portal frame with roof load, wind, and self-weight."""
    project = _base("Portal frame", planar=True, self_weight=True)
    _section(project, "HEB 200", HEB_200)
    _section(project, "IPE 300", IPE_300)
    for nid, (x, z) in enumerate(((0.0, 0.0), (0.0, 4.0), (6.0, 4.0), (6.0, 0.0)), 1):
        project.add_node(nid, (x, 0.0, z))
    project.add_member(1, MemberDef(1, 2, "HEB 200", "Steel"))
    project.add_member(2, MemberDef(2, 3, "IPE 300", "Steel"))
    project.add_member(3, MemberDef(4, 3, "HEB 200", "Steel"))
    project.add_support(1, FIXED)
    project.add_support(4, FIXED)
    project.add_node_load(2, NodeLoad(fx=10e3))
    project.add_member_load(2, MemberLoad(wz=-15e3))
    return project


def column():
    """A 5 m pinned-pinned steel pipe column under 100 kN, for buckling."""
    project = _base("Column buckling")
    _section(project, "Pipe 168.3x7.1", SectionDef("pipe", {"d": 0.1683, "t": 0.0071}))
    project.add_node(1, (0.0, 0.0, 0.0))
    project.add_node(2, (0.0, 0.0, 5.0))
    project.add_member(1, MemberDef(1, 2, "Pipe 168.3x7.1", "Steel"))
    project.add_support(1, ("ux", "uy", "uz", "rz"))
    project.add_support(2, ("ux", "uy"))
    project.add_node_load(2, NodeLoad(fz=-100e3))
    return project


def space_frame():
    """A one-bay, one-storey 3D steel frame with floor loads and wind."""
    project = _base("3D frame", self_weight=True)
    _section(project, "HEB 200", HEB_200)
    _section(project, "IPE 300", IPE_300)
    corners = ((0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0))
    for i, (x, y) in enumerate(corners):
        project.add_node(i + 1, (x, y, 0.0))
        project.add_node(i + 5, (x, y, 3.5))
    for i in range(4):
        project.add_member(i + 1, MemberDef(i + 1, i + 5, "HEB 200", "Steel"))
        project.add_member(i + 5, MemberDef(i + 5, (i + 1) % 4 + 5, "IPE 300", "Steel"))
        project.add_support(i + 1, FIXED)
    for mid in (5, 7):
        project.add_member_load(mid, MemberLoad(wz=-12e3))
    project.add_node_load(5, NodeLoad(fx=8e3, fy=4e3))
    return project


#: Menu name -> function that builds the example.
EXAMPLES = {
    "Cantilever beam": cantilever,
    "Simply supported beam": simply_supported,
    "Portal frame (2D)": portal_frame,
    "Column buckling": column,
    "3D frame": space_frame,
}
