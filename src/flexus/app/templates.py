"""Starting points for new projects: a blank project, material presets, and worked examples."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from ..core import units
from ..core.combinations import Options, generate
from ..core.design import grades
from ..core.dofs import DOF_NAMES
from ..core.geometry import local_axes
from ..core.model.project import (Design, LoadCase, MaterialDef, MemberDef, MemberDesign,
                                  MemberLoad, NodeLoad, Project, SectionDef, StudyLoads)
from ..core.sections import catalogues

#: Typical values for common materials (E in Pa, density in kg/m³).
MATERIALS = {
    "Structural steel": MaterialDef(E=200e9, nu=0.3, rho=7850.0),
    "Stainless steel": MaterialDef(E=193e9, nu=0.29, rho=8000.0),
    "Aluminum 6061-T6": MaterialDef(E=68.9e9, nu=0.33, rho=2700.0),
    "Concrete": MaterialDef(E=30e9, nu=0.2, rho=2400.0),
    "Softwood timber": MaterialDef(E=11e9, nu=0.3, rho=500.0),
}

#: Two common European rolled sections, from the EN 10365 catalogue: their shapes and
#: dimensions, whose properties Flexus works out (flexus.core.sections).
IPE_300 = catalogues.lookup("IPE 300")
HEB_200 = catalogues.lookup("HEB 200")

#: Circular hollow sections, as EN 10210 lists them: outside diameter and wall, in m.
CHS_168 = catalogues.lookup("CHS 168.3x8")
CHS_114 = catalogues.lookup("CHS 114.3x6")

FIXED = DOF_NAMES
#: A foot and a kip, in m and N.
FOOT, KIP = 0.3048, 4448.2216152605


def _of_grade(name):
    """The MaterialDef of the steel grade ``name``, with its stiffness, density and strengths."""
    grade = grades.find(name)
    return MaterialDef(E=grade.E, nu=grade.nu, rho=grade.rho, grade=grade.name)


def _base(title, planar=False, self_weight=False):
    project = Project(title=title)
    project.settings.planar = planar
    project.self_weight = self_weight
    project.add_material("Steel", replace(MATERIALS["Structural steel"]))
    return project


def _section(project, name, section):
    project.add_section(name, SectionDef(section.shape, dict(section.params), section.size))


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


def office_frame():
    """The office frame that the design's board of AISC 360 draws, in US sizes and units: two
    storeys of 13 ft, two bays of 30 ft along X by one of 24 ft along Y. Along X, W18x35
    girders are rigid to the flanges of W10x49 columns. Every 10 ft they carry W14x22 floor
    beams, pinned at both ends, which the floor's slab keeps from buckling sideways: their
    lengths for that are typed as 0. Along Y, each storey of the three frames has a brace of
    HSS5x5x1/4, pinned too: the slabs, which would tie the frames to one another, aren't in the
    model. The feet are pinned, and kept from twisting.

    Each floor weighs 60 psf beside its steel and carries 50 psf of people; the wind along +x
    pushes the first floor by 3 kip on each side, and the second by 1.8 kip. Its combinations
    are those of ASCE 7-22 for LRFD, its design code is AISC 360-22, and its static study
    runs the envelope of the combinations for strength.

    Members: the columns, storey by storey (1 to 12); for each floor, the seven floor beams and
    then the two lines of six girder pieces (13 to 31, and 32 to 50); and the braces (51 to 56).
    Nodes: the feet and the columns' tops (1 to 18), and then where the floor beams meet the
    girders between columns (19 to 34)."""
    project = Project(title="Office frame")
    project.units = units.SYSTEMS["US · kip, ft"]
    for grade in ("A992", "A500 Gr. C"):
        project.add_material(grade, _of_grade(grade))
    for name in ("W10x49", "W14x22", "W18x35", "HSS5x5x1/4"):
        _section(project, name, catalogues.lookup(name))
    nodes = {}

    def member(start, end, section, material="A992", **more):
        for xyz in (start, end):
            if xyz not in nodes:
                nodes[xyz] = len(nodes) + 1
                project.add_node(nodes[xyz], tuple(v * FOOT for v in xyz))
        mid = len(project.members) + 1
        project.add_member(mid, MemberDef(nodes[start], nodes[end], section, material, **more))
        return mid

    columns = [(x, y) for y in (0, 24) for x in (0, 30, 60)]
    for foot in (0, 13):
        for x, y in columns:
            member((x, y, foot), (x, y, foot + 13), "W10x49")
    floor = {}  # how wide the strip of floor is that each beam carries
    for z in (13, 26):
        for x in range(0, 70, 10):
            mid = member((x, 0, z), (x, 24, z), "W14x22", releases="both")
            floor[mid] = 10 if 0 < x < 60 else 5
        for y in (0, 24):
            for x in range(0, 60, 10):
                member((x, y, z), (x + 10, y, z), "W18x35")
    for x in (0, 30, 60):
        for z in (0, 13):
            member((x, 0, z), (x, 24, z + 13), "HSS5x5x1/4", "A500 Gr. C", releases="both")
    for x, y in columns:
        project.add_support(nodes[x, y, 0], ("ux", "uy", "uz", "rz"))

    def spread(psf):
        return {mid: MemberLoad(wz=-psf * wide / 1000 * KIP / FOOT) for mid, wide in floor.items()}

    project.update_load_case(project.current_case, LoadCase("Dead", "dead", self_weight=True))
    for mid, load in spread(60).items():  # an update keeps the case's own loads
        project.add_member_load(mid, load)
    project.add_load_case(LoadCase("Live", "live", member_loads=spread(50)))
    push = {nodes[0, y, z]: NodeLoad(fx=kip * KIP) for y in (0, 24) for z, kip in
            ((13, 3.0), (26, 1.8))}
    project.add_load_case(LoadCase("Wind", "wind", node_loads=push))
    options = Options(code="lrfd-22")
    project.replace_generated(generate(project.load_cases, options).combinations, options)
    project.set_design(Design("aisc-lrfd"))
    for mid in floor:
        project.set_member_design(mid, MemberDesign(length_z=0.0, length_lt=0.0))
    project.settings.modes = 12
    project.add_study("static", loads=StudyLoads("envelope", "strength"))
    project.add_study("modal")
    return project


def footbridge():
    """The 36 m steel footbridge of the design mockups: two Warren trusses 3 m deep and 3 m
    apart in twelve 3 m panels, joined under the deck by cross beams and plan bracing, on pins
    at one end and rollers at the other. It carries its own weight and a crowd of 5 kN/m² on
    the 3 m deck, which spans between the bottom chords: 7.5 kN/m on each.

    Numbered as the mockups name them: the front bottom chord's panels are members 1 to 12, so
    member 7 is the mockups' B7, at mid-span; then the rear bottom chord (13 to 24), the top
    chords (25 to 35 and 36 to 46), the diagonals (47 to 70 and 71 to 94), the cross beams
    (95 to 107) and the plan bracing (108 to 131). Nodes: the bottom chords' 1 to 13 and 14 to
    26, the top chords' 27 to 38 and 39 to 50, from x = 0."""
    span, panels, depth, front, rear = 36.0, 12, 3.0, -1.5, 1.5
    panel = span / panels
    project = Project(title="Footbridge 36 m")
    project.self_weight = True
    project.add_material("S355", _of_grade("S355"))
    _section(project, "CHS 168.3x8", CHS_168)
    _section(project, "CHS 114.3x6", CHS_114)
    _section(project, "IPE 300", IPE_300)

    def bottom(side, i):
        return 1 + i + (panels + 1) * side

    def top(side, i):
        return 2 * (panels + 1) + 1 + i + panels * side

    for side, y in enumerate((front, rear)):
        for i in range(panels + 1):
            project.add_node(bottom(side, i), (panel * i, y, 0.0))
        for i in range(panels):
            project.add_node(top(side, i), (panel * i + panel / 2, y, depth))
    members = []
    for side in (0, 1):
        members += [(bottom(side, i), bottom(side, i + 1), "CHS 168.3x8") for i in range(panels)]
    for side in (0, 1):
        members += [(top(side, i), top(side, i + 1), "CHS 168.3x8") for i in range(panels - 1)]
    for side in (0, 1):
        for i in range(panels):
            members += [(bottom(side, i), top(side, i), "CHS 114.3x6"),
                        (top(side, i), bottom(side, i + 1), "CHS 114.3x6")]
    members += [(bottom(0, i), bottom(1, i), "IPE 300") for i in range(panels + 1)]
    for i in range(panels):
        members += [(bottom(0, i), bottom(1, i + 1), "CHS 114.3x6"),
                    (bottom(1, i), bottom(0, i + 1), "CHS 114.3x6")]
    for mid, (start, end, section) in enumerate(members, 1):
        project.add_member(mid, MemberDef(start, end, section, "S355"))
    for side in (0, 1):
        project.add_support(bottom(side, 0), ("ux", "uy", "uz"))
        project.add_support(bottom(side, panels), ("uy", "uz"))
    for mid in range(1, 2 * panels + 1):  # the deck's crowd, on the bottom chords
        project.add_member_load(mid, MemberLoad(wz=-7.5e3))
    return project


def footbridge_with_combinations():
    """The footbridge as the design's boards of load cases, combinations and envelopes draw it:
    its own weight, the crowd, where people gather, and a wind are each a load case, with the 15
    combinations that EN 1990, 6.10, makes of them, and its static and buckling studies run the
    envelope of those for strength. The wind blows along +y on the front truss, 0.6 kN/m on the
    bottom chord and 0.2 kN/m on the top one, and is the current load case. Its design code is EN
    1993-1-1, as the boards of the design data draw it: nothing holds its top chords sideways, so
    their buckling lengths are to look at."""
    project = footbridge()
    crowd, project.member_loads = project.member_loads, {}
    project.update_load_case(project.current_case, LoadCase("Self-weight", "dead",
                                                            self_weight=True))
    project.add_load_case(LoadCase("Crowd 5 kN/m²", "live", category="C", member_loads=crowd))
    wind = {**{mid: MemberLoad(wy=600.0) for mid in range(1, 13)},
            **{mid: MemberLoad(wy=200.0) for mid in range(25, 36)}}
    project.current_case = project.add_load_case(LoadCase("Wind", "wind", member_loads=wind))
    options = Options()
    project.replace_generated(generate(project.load_cases, options).combinations, options)
    project.set_design(Design("en-1993"))
    project.settings.modes = 12
    for kind in ("static", "buckling", "modal"):  # as the boards list them
        project.add_study(kind, loads=StudyLoads("envelope", "strength"))  # modal applies none
    return project


def _roll(project, mid, how, corner):
    """The roll (degrees, from 0 to 360, to 0.01) that sets member ``mid``'s equal angle as it
    sits in a tower, from the app's own axes of its section: the legs at 45° either side of
    the line u from the heel through the centroid, the angle's major principal axis, which the
    solver takes as local y (Project.member_turn adds the principal angle to the roll). ``how``:
    ("leg",), the legs in the two faces that meet at the corner, the heel outside it, so u is
    horizontal and points into the tower through the corner; ("face", panel, face), one leg
    flat in the face and the other pointing into the tower, so u is 45 degrees between the
    in-face direction square to the member and the inward normal; ("plan",), one leg
    horizontal and one down; ("arm",), as a face member in the arm's own side face, the
    outstanding leg pointing into the arm."""
    member = project.members[mid]
    a, b = np.array(project.nodes[member.start]), np.array(project.nodes[member.end])
    along = (b - a) / np.linalg.norm(b - a)
    up = np.array([0.0, 0.0, 1.0])
    if how[0] == "leg":
        low = a if a[2] < b[2] else b
        u = -np.array([low[0], low[1], 0.0])
    elif how[0] == "plan":
        u = np.cross(up, along) - up
    else:
        if how[0] == "face":
            _, k, i = how
            p, q, r = (np.array(project.nodes[n]) for n in
                       (corner(k, i), corner(k, (i + 1) % 4), corner(k + 1, i)))
            normal = np.cross(q - p, r - p)
            outward = (p + q) / 2
        else:
            end = np.array(project.nodes[next(n for n in (member.start, member.end)
                                              if n > 100)])
            near = np.array(project.nodes[next(n for n in (member.start, member.end) if n <= 100)])
            normal = np.cross(up, end - near)
            outward = np.array([0.0, near[1], 0.0])
        normal = normal / np.linalg.norm(normal)
        normal = normal if normal @ outward > 0 else -normal
        u = np.cross(normal, along) - normal
    axes, _ = local_axes(a, b, 0.0, project.member_up(member))  # the member's, unrolled
    toward_u = math.degrees(math.atan2(u @ axes[2], u @ axes[1]))
    alpha = project.sections[member.section].principal_angle
    return round((toward_u - alpha) % 360.0, 2) % 360.0


def transmission_tower():
    """A 132 kV double-circuit suspension tower, 34 m of lattice steel, the line running along
    Y so the cross-arms point along ±X. The body is a tapered square, 7.0 m at the ground to
    2.4 m at z = 18 m, in 3 m panels; the cage above is a straight 2.4 m square in 2 m panels
    to z = 30 m (the panel from 18 to 20 m is straight too); the four legs meet at an apex at
    34 m that carries the earth wire. Each panel face has an X of two diagonals joined where
    they cross; the square is braced in plan at z = 18, 20, 24, 28 and 30 m; three cross-arms
    each side, at z = 20, 24 and 28 m, are pyramids of two lower chords and two ties. Equal
    angles to EN 10056-1, set as a tower sets them (see _roll), on four feet, pinned. One case,
    unfactored: the everyday wind of a suspension tower on spans of 400 m (weight) and 350 m
    (wind), ACSR Zebra (1.62 kg/m, 28.6 mm) at the six arm tips and a 0.5 kg/m, 9.8 mm earth
    wire at the apex, 0.6 kPa towards +X: at each tip 7.0 kN down (conductor 6.4 kN and the
    insulator string) and 6.0 kN along +X; at the apex 2.0 kN down and 2.1 kN along +X. Wind
    on the tower's own members is left out.

    Nodes: the 13 levels (z = 0, 3 ... 18, 20, 22 ... 30 m), four corners each, anticlockwise
    from (+,+), so level k is nodes 4k + 1 to 4k + 4 (1 to 52); then the 48 crossing nodes of
    the faces, panel by panel, each panel's faces anticlockwise from the +X face (53 to 100);
    the centre nodes of the plan bracing (101 to 105, z = 18, 20, 24, 28, 30 m); the arm tips
    (106 to 111: z = 20, 24, 28, each +X then -X); the apex (112). Members: the legs, panel by
    panel and corner by corner (1 to 48); the horizontals at z = 3 ... 30 m (49 to 96); the
    face diagonals, panel by panel, face by face, four members a face: lower corner to crossing
    to upper corner on one diagonal, then the other (97 to 288); the plan bracing, four
    members a level (289 to 308); the arms, six of four members, two lower chords then two ties
    (309 to 332); the four peak legs (333 to 336)."""
    levels = [3.0 * i for i in range(7)] + [20.0 + 2.0 * i for i in range(6)]
    half = [(7.0 - 4.6 * z / 18 if z <= 18 else 2.4) / 2 for z in levels]
    signs = ((1, 1), (-1, 1), (-1, -1), (1, -1))
    project = Project(title="Transmission tower 34 m")
    project.self_weight = True
    project.add_material("S355", _of_grade("S355"))
    sizes = {"L120x10": "L 120x120x10", "L100x8": "L 100x100x8", "L80x8": "L 80x80x8",
             "L70x6": "L 70x70x6", "L60x6": "L 60x60x6"}
    for name, size in sizes.items():
        _section(project, name, catalogues.lookup(size))

    def put(nid, xyz):
        project.add_node(nid, tuple(round(v, 9) + 0.0 for v in xyz))

    def corner(k, i):
        return 4 * k + i + 1

    for k, z in enumerate(levels):
        for i, (sx, sy) in enumerate(signs):
            put(corner(k, i), (sx * half[k], sy * half[k], z))
    members = []  # (start, end, section, how it sits: see _roll)
    body = [k for k in range(len(levels) - 1) if levels[k + 1] <= 18]
    for k in range(len(levels) - 1):
        section = "L120x10" if k in body else "L100x8"
        members += [(corner(k, i), corner(k + 1, i), section, ("leg",)) for i in range(4)]
    for k in range(1, len(levels)):
        section = "L70x6" if levels[k] <= 18 else "L60x6"
        members += [(corner(k, i), corner(k, (i + 1) % 4), section, ("face", k - 1, i))
                    for i in range(4)]
    crossing = 53
    for k in range(len(levels) - 1):
        low, high = half[k], half[k + 1]
        t = low / (low + high)  # where the face's two diagonals cross, along each of them
        section = "L80x8" if k in body else "L60x6"
        for i in range(4):
            j = (i + 1) % 4
            a, b, c, d = corner(k, i), corner(k, j), corner(k + 1, j), corner(k + 1, i)
            start = project.nodes[a]
            end = project.nodes[c]
            put(crossing, tuple(p + t * (q - p) for p, q in zip(start, end, strict=True)))
            how = ("face", k, i)
            members += [(a, crossing, section, how), (crossing, c, section, how),
                        (b, crossing, section, how), (crossing, d, section, how)]
            crossing += 1
    centre = 101
    for z in (18.0, 20.0, 24.0, 28.0, 30.0):
        k = levels.index(z)
        put(centre, (0.0, 0.0, z))
        members += [(corner(k, 0), centre, "L60x6", ("plan",)),
                    (centre, corner(k, 2), "L60x6", ("plan",)),
                    (corner(k, 1), centre, "L60x6", ("plan",)),
                    (centre, corner(k, 3), "L60x6", ("plan",))]
        centre += 1
    tip = 106
    for z, reach in ((20.0, 4.7), (24.0, 5.2), (28.0, 4.7)):
        k = levels.index(z)
        for sign, face in ((1, (0, 3)), (-1, (1, 2))):
            put(tip, (sign * reach, 0.0, z))
            members += [(corner(k, i), tip, "L80x8", ("arm",)) for i in face]
            members += [(corner(k + 1, i), tip, "L60x6", ("arm",)) for i in face]
            project.add_node_load(tip, NodeLoad(fx=6e3, fz=-7e3))
            tip += 1
    put(112, (0.0, 0.0, 34.0))
    members += [(corner(len(levels) - 1, i), 112, "L80x8", ("leg",)) for i in range(4)]
    project.add_node_load(112, NodeLoad(fx=2.1e3, fz=-2e3))
    for mid, (start, end, section, _) in enumerate(members, 1):
        project.add_member(mid, MemberDef(start, end, section, "S355"))
    for mid, (*_, how) in enumerate(members, 1):
        project.members[mid].roll = _roll(project, mid, how, corner)
    for i in range(4):
        project.add_support(corner(0, i), ("ux", "uy", "uz"))
    return project


#: Menu name -> function that builds the example.
EXAMPLES = {
    "Cantilever beam": cantilever,
    "Simply supported beam": simply_supported,
    "Portal frame (2D)": portal_frame,
    "Column buckling": column,
    "3D frame": space_frame,
    "Office frame": office_frame,
    "Footbridge 36 m": footbridge_with_combinations,
    "Transmission tower 34 m": transmission_tower,
}

#: What each example is, as the tip of its name in the menu says.
ABOUT = {
    "Cantilever beam": "A steel beam fixed at one end, with a point load on the other",
    "Simply supported beam": "A steel beam on a pin and a roller, with a load along it",
    "Portal frame (2D)": "A steel frame with fixed bases, a load on its roof, wind and its own "
                         "weight",
    "Column buckling": "A steel pipe, pinned at both ends, with a load that pushes along it",
    "3D frame": "One bay and one storey of steel, with loads on the floor and wind",
    "Office frame": "Two storeys in US sizes and units, with pinned floor beams and braces, the "
                    "LRFD combinations of ASCE 7-22, and AISC 360-22 as its design code",
    "Footbridge 36 m": "Two steel trusses and the deck between them. The own weight, a crowd and "
                       "the wind are load cases, the studies run the envelope of their "
                       "combinations to EN 1990, and EN 1993-1-1 is its design code",
    "Transmission tower 34 m": "A lattice tower of steel angles for two circuits, with the "
                               "weight of the wires and the wind on them",
}

#: The examples frame3d 0.2.0 had, each a few members, saved as the golden v1 project files:
#: the ones tests solve and draw in every way, which a bridge of 131 members would make slow.
FIRST_EXAMPLES = ("Cantilever beam", "Simply supported beam", "Portal frame (2D)",
                  "Column buckling", "3D frame")
