"""Print the benchmark comparisons that back docs/verification.md.

Run from the repository root:  python examples/verification_report.py
"""

import numpy as np

from frame3d import Material, Model, Section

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

header("Static benchmarks", ["Case", "frame3d", "Closed form", "Relative error"])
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

header("Member forces and stress", ["Case", "frame3d", "Closed form", "Relative error"])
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

header("End release and shear deformation", ["Case", "frame3d", "Closed form", "Relative error"])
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
       ["Case", "frame3d (N)", "Closed form (N)", "Relative error"])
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
       ["Mode", "frame3d (Hz)", "Exact (Hz)", "Relative error"])
m = beam(24)
m.fix(0)
modal = m.solve_modal(30)
weak = [f for k, f in enumerate(modal.frequencies)
        if abs(modal.shape_at(k, 24)[1]) > 10 * abs(modal.shape_at(k, 24)[2])]
for i, b in enumerate([1.875104069, 4.694091133, 7.854757438]):
    ex = b**2 / (2 * np.pi) * np.sqrt(E * SEC.Iz / (RHO * SEC.A * L**4))
    print(f"| {i + 1} | {weak[i]:.5f} | {ex:.5f} | {weak[i] / ex - 1:+.1e} |")
