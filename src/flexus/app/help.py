"""The help the desktop apps show: the quick start, the units and axes, and About.

Plain text, so that any window can show it. is_heading says which lines are headings,
which the window sets in bold. The Tk app and the new one show the same text, but keep
their commands in different places, the Tk app in menus and a toolbar, the new one on
its command bar's tabs: so the text names commands, never where they are.
"""

REPO_URL = "https://github.com/Rflorey/flexus"

QUICK_START = "\n".join((
    "1.  Nodes: add the joints of your frame. Coordinates are in metres, and Z points up.",
    "2.  Members: join pairs of nodes, and pick a section and a material for each.",
    "3.  Supports: choose the nodes that are held and what they hold. Fixed and Pinned are the "
    "usual choices.",
    "4.  Point loads and Member loads: add forces at nodes (kN) or loads spread along members "
    "(kN/m). Gravity loads are negative Z.",
    "5.  Press Run analysis (F5).",
    "",
    "Then look at:",
    "•  3D view: the deflected shape, stresses and mode shapes. Drag to rotate; the View "
    "buttons give straight-on views.",
    "•  Results: tables of movements, reactions, member forces and frequencies. Export them to "
    "CSV for Excel.",
    "•  Member diagrams: axial force, shear, torsion and bending along any member. Point at a "
    "chart to read values.",
    "",
    "Tips",
    "•  For a flat frame drawn in the X–Z plane, tick Planar frame. It holds the out-of-plane "
    "movement for you.",
    "•  Selecting a row in any table highlights that part of the model in the 3D view.",
    "•  The examples are ready-made models to explore.",
))

CONVENTIONS = """\
Units
Lengths in m, section sizes in mm, areas in mm², second moments of area in 10⁶ mm⁴ (so 8356 \
cm⁴ is 83.56), forces in kN, moments in kN·m, distributed loads in kN/m, Young's modulus in GPa, \
stresses in MPa. Project files store SI base units.

Global axes
X and Y are horizontal and Z points up. Gravity, including self-weight, acts in −Z.

Member axes
Local x runs from a member's start node to its end node. Local z is the depth direction of the \
section: it points up on horizontal and sloping members, and along −X on vertical members. Local y \
completes a right-handed set. The roll angle turns the section about local x.

Sections
b (width) is measured along local y and h (depth) along local z. Iy, the second moment of area \
about local y, resists bending in the local x–z plane, so it is the strong axis when h is larger \
than b. For a general section, \
cy and cz are the distances from the centroid to the outer fibres; they are needed for stresses.

Member results
N is the axial force, positive in tension. Vy and Vz are shear forces, T is torsion, and My and Mz \
are bending moments about local y and z. Stresses are normal stresses at the outer fibres; shear \
and torsional stresses are not included.

End releases
A pin frees both bending rotations at that end of a member. Torsion stays connected.

Analysis
Each member is split into the number of elements set by Elements per member. Static results \
are exact for these loads; natural frequencies and buckling loads get more accurate with more \
elements."""


def is_heading(line):
    """Whether ``line`` of QUICK_START or CONVENTIONS is a heading, which the window sets
    in bold: a line of 1 to 39 characters that starts with neither a digit nor a bullet
    (•)."""
    return bool(line) and len(line) < 40 and line[0] not in "0123456789•"


def about_text(version):
    """What Help ▸ About says about Flexus ``version``."""
    return (f"Flexus {version}\n\nA small 3D beam finite element solver, checked against "
            f"closed-form results, with this desktop app on top.\n\n{REPO_URL}\n\nMIT licence.")
