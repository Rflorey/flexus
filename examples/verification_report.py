"""Print the benchmark comparisons that back docs/verification.md.

Run from the repository root:  python examples/verification_report.py
"""

import numpy as np

from flexus import Material, Model, Section
from flexus.app import checks
from flexus.core.model.design import Design, MemberDesign
from flexus.core.model.loads import MemberLoad, NodeLoad
from flexus.core.model.project import MaterialDef, MemberDef, Project, SectionDef

E, NU, RHO = 200e9, 0.3, 7850.0
MAT = Material.isotropic(E, NU, RHO)
G = MAT.G
SEC = Section.rectangle(0.1, 0.2)  # width 0.1 m along local y, depth 0.2 m along local z
L = 3.0


def beam(n, shear=False):
    m = Model()
    for i in range(n + 1):
        m.add_node(i, (L * i / n, 0, 0))
    for i in range(n):
        m.add_beam(i, i, i + 1, MAT, SEC, shear=shear)
    return m


def row(name, got, exact):
    print(f"| {name} | {got:.8g} | {exact:.8g} | {got / exact - 1:+.1e} |")


def header(title, cols):
    print(f"\n### {title}\n")
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))


print("Test member: E = 200 GPa, nu = 0.3, density 7850 kg/m^3, 0.1 m x 0.2 m rectangle,")
print("length 3 m. Iz = weak axis, Iy = strong axis.")

header("Static benchmarks", ["Case", "Flexus", "Closed form", "Relative error"])
P, w = 10e3, 5e3

m = beam(1)
m.fix(0)
m.add_load(1, fy=P)
res = m.solve_static()
row("Cantilever tip deflection, P L^3 / 3EI (m)", res.u(1, "uy"), P * L**3 / (3 * E * SEC.Iz))
row("Cantilever tip rotation, P L^2 / 2EI (rad)", res.u(1, "rz"), P * L**2 / (2 * E * SEC.Iz))

m = beam(2)
m.fix(0, ("ux", "uy", "uz", "rx"))
m.fix(2, ("uy", "uz"))
for b in range(2):
    m.add_uniform_load(b, wy=w)
row("Simply supported, midspan 5wL^4/384EI (m)", m.solve_static().u(1, "uy"),
    5 * w * L**4 / (384 * E * SEC.Iz))

m = beam(4)
m.fix(0)
m.fix(4)
for b in range(4):
    m.add_uniform_load(b, wy=2e3)
row("Fixed-fixed, end moment wL^2/12 (N m)", -m.solve_static().reaction(0, "rz"), 2e3 * L**2 / 12)

m = beam(3)
m.fix(0)
m.add_load(3, mx=500.0)
row("Torsion, T L / G J (rad)", m.solve_static().u(3, "rx"), 500.0 * L / (G * SEC.J))

header("Member forces and stress", ["Case", "Flexus", "Closed form", "Relative error"])
m = beam(4)
m.fix(0)
m.add_load(4, fy=P, fx=2e3)
res = m.solve_static()
f = res.internal_forces(0, n=2)
row("Cantilever root moment, P L (N m)", abs(f["Mz"][0]), P * L)
row("Cantilever root shear, P (N)", f["Vy"][0], P)
row("Root extreme-fiber stress, N/A + M c / I (Pa)", res.stresses(0, n=2)["sigma_max"][0],
    2e3 / SEC.A + P * L * SEC.cy / SEC.Iz)

m = beam(2)
m.fix(0, ("ux", "uy", "uz", "rx"))
m.fix(2, ("uy", "uz"))
for b in range(2):
    m.add_uniform_load(b, wy=w)
row("Simply supported, midspan moment wL^2/8 (N m)",
    abs(m.solve_static().internal_forces(1, n=2)["Mz"][0]), w * L**2 / 8)

header("End release and shear deformation", ["Case", "Flexus", "Closed form", "Relative error"])
m = Model()
for i in range(5):
    m.add_node(i, (L * i / 4, 0, 0))
for i in range(4):
    m.add_beam(i, i, i + 1, MAT, SEC, releases=("rz2",) if i == 3 else ())
    m.add_uniform_load(i, wy=4e3)
m.fix(0)
m.fix(4)
res = m.solve_static()
row("Fixed-pinned, prop reaction 3wL/8 (N)", -res.reaction(4, "uy"), 3 * 4e3 * L / 8)
row("Fixed-pinned, fixed-end moment wL^2/8 (N m)", -res.reaction(0, "rz"), 4e3 * L**2 / 8)

m = beam(2, shear=True)
m.fix(0)
m.add_load(2, fz=P)
row("Timoshenko cantilever tip, PL^3/3EI + PL/GAs (m)", m.solve_static().u(2, "uz"),
    P * L**3 / (3 * E * SEC.Iy) + P * L / (G * SEC.Asz))

short = Model()
short.add_node(0, (0, 0, 0))
short.add_node(1, (0.6, 0, 0))
short.add_beam(0, 0, 1, MAT, SEC, shear=True)
short.fix(0)
short.add_load(1, fz=P)
row("Timoshenko deep cantilever, L = 0.6 m (m)", short.solve_static().u(1, "uz"),
    P * 0.6**3 / (3 * E * SEC.Iy) + P * 0.6 / (G * SEC.Asz))

header("Euler buckling load, pinned-pinned and other ends (weak axis)",
       ["Case", "Flexus (N)", "Closed form (N)", "Relative error"])
EI = E * SEC.Iz
Pref = 1e3


def column(n, left, right):
    m = Model()
    for i in range(n + 1):
        m.add_node(i, (L * i / n, 0, 0))
    for i in range(n):
        m.add_beam(i, i, i + 1, MAT, SEC)
    if left == "f":
        m.fix(0)
    else:
        m.fix(0, ("ux", "uy", "uz", "rx"))
    if right == "p":
        m.fix(n, ("uy", "uz"))
    elif right == "f":
        m.fix(n, ("uy", "uz", "rx", "ry", "rz"))
    m.add_load(n, fx=-Pref)
    return m.solve_buckling(1).load_factors[0] * Pref


root = 4.493409457909064  # tan(x) = x
row("Pinned-pinned, pi^2 EI / L^2", column(24, "p", "p"), np.pi**2 * EI / L**2)
row("Fixed-free, pi^2 EI / 4 L^2", column(24, "f", "free"), np.pi**2 * EI / (4 * L**2))
row("Fixed-pinned, x^2 EI / L^2 with tan x = x", column(24, "f", "p"), root**2 * EI / L**2)
row("Fixed-fixed, 4 pi^2 EI / L^2", column(24, "f", "f"), 4 * np.pi**2 * EI / L**2)

header("Cantilever first bending frequency (weak axis) versus mesh",
       ["Elements", "f1 (Hz)", "Exact (Hz)", "Relative error"])
exact = 1.875104069**2 / (2 * np.pi) * np.sqrt(E * SEC.Iz / (RHO * SEC.A * L**4))
for n in (1, 2, 4, 8, 16):
    m = beam(n)
    m.fix(0)
    f1 = m.solve_modal(1).frequencies[0]
    print(f"| {n} | {f1:.6f} | {exact:.6f} | {f1 / exact - 1:+.1e} |")

header("Cantilever weak-axis bending frequencies, 24 elements",
       ["Mode", "Flexus (Hz)", "Exact (Hz)", "Relative error"])
m = beam(24)
m.fix(0)
modal = m.solve_modal(30)
weak = [f for k, f in enumerate(modal.frequencies)
        if abs(modal.shape_at(k, 24)[1]) > 10 * abs(modal.shape_at(k, 24)[2])]
for i, b in enumerate([1.875104069, 4.694091133, 7.854757438]):
    ex = b**2 / (2 * np.pi) * np.sqrt(E * SEC.Iz / (RHO * SEC.A * L**4))
    print(f"| {i + 1} | {weak[i]:.5f} | {ex:.5f} | {weak[i] / ex - 1:+.1e} |")

header("Steel members to EN 1993-1-1, against published worked examples",
       ["Example", "Member", "Check", "Flexus", "Published"])
ENDS, SIDEWAYS = ("uy", "uz", "rx"), ("uy",)
CHECKS = {check.key: check.name for check in checks.en1993.CHECKS}


def rolled(h, b, tw, tf, r):
    """A rolled I or H section, its sizes in mm."""
    return SectionDef("i", dict(h=h / 1e3, b=b / 1e3, tw=tw / 1e3, tf=tf / 1e3, r=r / 1e3))


def tube(h, b, t):
    """A hot finished rectangular tube, its sizes in mm."""
    return SectionDef("box", dict(h=h / 1e3, b=b / 1e3, t=t / 1e3), made="hot")


def straight(section, fy, length, N=0.0, start=(0.0, 0.0), end=(0.0, 0.0), points=(), load=0.0,
             held=(), typed=None, **design):
    """The project of a member of a steel with the yield strength ``fy`` (MPa), ``length`` m long,
    whose ends can't move aside or twist, held sideways at the places ``held`` too. ``N`` (kN)
    presses it, ``start`` and ``end`` are the moments about y and z at its ends (kN m, positive
    if they sag), ``points`` its forces, (kN, how far along), and ``load`` is in kN/m.
    ``typed`` is what a person typed of its buckling, and ``design`` the choices of the code."""
    project = Project()
    project.set_design(Design("en-1993", **design))
    project.add_material("Steel", MaterialDef(210e9, 210 / 162 - 1,  # G = 81 GPa, as in the books
                                              strengths=((None, fy * 1e6, None),)))
    project.add_section("Size", section)
    places = sorted({0.0, float(length), *held, *(x for _, x in points)})
    last = len(places)
    for node, x in enumerate(places, 1):
        project.add_node(node, (x, 0, 0))
    for mid in range(1, last):
        project.add_member(mid, MemberDef(mid, mid + 1, "Size", "Steel"))
        project.set_member_design(mid, MemberDesign(**{"loads_at": "centre", **(typed or {})}))
        if load:
            project.add_member_load(mid, MemberLoad(wz=-load * 1e3))
    project.add_support(1, ("ux", *ENDS))
    project.add_support(last, ENDS)
    for x in held:
        project.add_support(places.index(x) + 1, SIDEWAYS)
    for force, x in points:
        project.add_node_load(places.index(x) + 1, NodeLoad(fz=-force * 1e3))
    if any(start):
        project.add_node_load(1, NodeLoad(my=start[0] * 1e3, mz=start[1] * 1e3))
    if N or any(end):
        project.add_node_load(last, NodeLoad(fx=-N * 1e3, my=-end[0] * 1e3, mz=-end[1] * 1e3))
    return project


def compare(example, member, project, **published):
    """Print how much of what the member carries is used, by Flexus and by the example, whose
    numbers are given as it prints them. Its first row says which it is."""
    checked = checks.check(project)
    for key, wanted in published.items():
        got = checked.ratios[:, checked.columns[key]].max()
        print(f"| {example} | {member} | {CHECKS[key]} | {got:.{len(wanted) - 2}f} | {wanted} |")
        example = member = ""


UKB_67, UKC_97 = rolled(453.4, 189.9, 8.5, 12.7, 10.2), rolled(307.9, 305.3, 9.9, 15.4, 15.2)
THIRDS = [(140, 3), (70, 6)]
compare("P364, 3", "UKB 457x191x67, S275: a 9 m beam, its ends fixed",
        straight(UKB_67, 275, 9, start=(-260, 0), end=(-223, 0), points=THIRDS, load=3.7,
                 typed=dict(length_z=9, moment_factor=2.65), lateral="rolled"),
        bending_y="0.64", shear_z="0.21", lateral="0.89")
compare("P364, 4", "UKB 457x191x82, S275: a 9 m beam, held sideways at its thirds",
        straight(rolled(460, 191.3, 9.9, 16, 10.2), 275, 9, points=THIRDS, load=3.7, held=(3, 6),
                 typed=dict(moment_factor=1.18), lateral="rolled"),
        bending_y="0.76", shear_z="0.18", lateral="0.83")
compare("P364, 5", "UKC 305x305x97, S355: a 9 m beam of class 3, its ends fixed",
        straight(UKC_97, 355, 9, start=(-330, 0), end=(-280, 0), points=[(240, 3), (120, 6)],
                 load=5.6, lateral="rolled"), lateral="0.81")
compare("P364, 9", "UKC 356x368x129, S355: a 6 m column",
        straight(rolled(355.6, 368.6, 10.4, 17.5, 15.2), 345, 6, N=3500),
        compression="0.62", buckling_z="0.95", torsional="0.87")
compare("P364, 10", "UKC 305x305x97, S275: a 6 m column, held at mid-height about z",
        straight(UKC_97, 275, 6, N=2850, held=(3,)),
        compression="0.84", buckling_y="0.97", torsional="0.96")
compare("P364, 11", "UKC 203x203x46, S275: a 5 m column, bent both ways",
        straight(rolled(203.2, 203.6, 7.2, 11, 10.2), 275, 5, N=590, start=(30, 1),
                 lateral="rolled"), both_y="0.62", both_z="0.97")
compare("P364, 12", "UKB 457x191x67, S355: a 6 m beam under compression, held at midspan",
        straight(UKB_67, 355, 6, N=1100, points=[(92, 3)], load=1.8, held=(3,), lateral="rolled"),
        both_y="0.70", both_z="0.88")
compare("P374, 2", "SHS 200x200x6.3, S355: a 6 m column", straight(tube(200, 200, 6.3), 355, 6,
                                                                  N=920),
        compression="0.54", buckling_y="0.80")
compare("P374, 5", "SHS 150x150x6.3, S355: a 3.5 m column, bent both ways",
        straight(tube(150, 150, 6.3), 355, 3.5, N=600, start=(20, 5)),
        both_y="0.86", both_z="0.79")
compare("JRC, 5", "IPE 450, S275: a 10 m beam, its loads on the top flange",
        straight(rolled(450, 190, 9.4, 14.6, 21), 275, 10, start=(-100, 0), load=12,
                 typed=dict(loads_at="top")), lateral="0.93")
compare("JRC, 6", "IPE 360, S355: a 6 m column, held at mid-height about z",
        straight(rolled(360, 170, 8, 12.7, 18), 355, 6, N=280, end=(220, 0), held=(3,),
                 lateral="rolled"), both_y="0.56", both_z="0.88")
for annex, published in (("A", dict(both_y="0.99", both_z="0.93")), ("B", dict(both_y="0.90"))):
    compare(f"JRC, 8, Annex {annex}", "RHS 200x150x8, S355: a 4.2 m column",
            straight(tube(200, 150, 8), 355, 4.2, N=965, start=(67.5, 0), end=(-33.8, 0),
                     interaction=annex), **published)
compare("ECCS 119, 5", "IPE 500, S235: a 3.75 m column, loaded across and bent both ways",
        straight(rolled(500, 200, 10.2, 16, 21), 235, 3.75, N=500, start=(-100, 25),
                 end=(-100, 0), load=170, lateral="rolled"), both_y="0.752", both_z="0.974")
