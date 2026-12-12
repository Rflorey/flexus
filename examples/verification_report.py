"""Print the benchmark comparisons that back docs/verification.md.

Run from the repository root:  python examples/verification_report.py
"""

import numpy as np

from frame3d import Material, Model, Section

E, NU, RHO = 200e9, 0.3, 7850.0
MAT = Material(E=E, G=E / (2 * (1 + NU)), rho=RHO)
B, H = 0.1, 0.2
SEC = Section(A=B * H, Iy=B * H**3 / 12, Iz=H * B**3 / 12, J=0.229 * H * B**3)
L = 3.0


def beam(n, p2=(L, 0, 0), roll=0.0):
    m = Model()
    p2 = np.asarray(p2, float)
    for i in range(n + 1):
        m.add_node(i, p2 * i / n)
    for i in range(n):
        m.add_beam(i, i, i + 1, MAT, SEC, roll=roll)
    return m


def row(name, got, exact, unit=""):
    err = got / exact - 1
    print(f"| {name} | {got:.8g}{unit} | {exact:.8g}{unit} | {err:+.1e} |")


print("### Static benchmarks\n")
print("| Case | frame3d | Closed form | Relative error |")
print("|---|---|---|---|")

P = 10e3
m = beam(1); m.fix(0); m.add_load(1, fy=P)
row("Cantilever tip deflection, P L^3 / 3EI (m)", m.solve_static().u(1, "uy"), P * L**3 / (3 * E * SEC.Iz))
m = beam(1); m.fix(0); m.add_load(1, fy=P)
row("Cantilever tip rotation, P L^2 / 2EI (rad)", m.solve_static().u(1, "rz"), P * L**2 / (2 * E * SEC.Iz))

w = 5e3
m = beam(2); m.fix(0, ("ux", "uy", "uz", "rx")); m.fix(2, ("uy", "uz"))
for b in range(2):
    m.add_uniform_load(b, wy=w)
row("Simply supported, midspan 5wL^4/384EI (m)", m.solve_static().u(1, "uy"), 5 * w * L**4 / (384 * E * SEC.Iz))

m = beam(4); m.fix(0); m.fix(4)
for b in range(4):
    m.add_uniform_load(b, wy=2e3)
row("Fixed-fixed, end moment wL^2/12 (N m)", -m.solve_static().reaction(0, "rz"), 2e3 * L**2 / 12)

m = beam(3); m.fix(0); m.add_load(3, mx=500.0)
G = MAT.G
row("Torsion, T L / G J (rad)", m.solve_static().u(3, "rx"), 500.0 * L / (G * SEC.J))

print("\n### Cantilever first bending frequency (weak axis) versus mesh\n")
print("| Elements | f1 (Hz) | Exact (Hz) | Relative error |")
print("|---|---|---|---|")
exact = 1.875104069**2 / (2 * np.pi) * np.sqrt(E * SEC.Iz / (RHO * SEC.A * L**4))
for n in (1, 2, 4, 8, 16):
    m = beam(n); m.fix(0)
    f1 = m.solve_modal(1).frequencies[0]
    print(f"| {n} | {f1:.6f} | {exact:.6f} | {f1 / exact - 1:+.1e} |")

print("\n### Cantilever bending frequencies, 24 elements (weak axis)\n")
print("| Mode | frame3d (Hz) | Exact (Hz) | Relative error |")
print("|---|---|---|---|")
m = beam(24); m.fix(0)
modal = m.solve_modal(30)
betas = [1.875104069, 4.694091133, 7.854757438]
weak = []
for k, f in enumerate(modal.frequencies):
    tip = modal.shape_at(k, 24)
    if abs(tip[1]) > 10 * abs(tip[2]):
        weak.append(f)
for i, b in enumerate(betas):
    ex = b**2 / (2 * np.pi) * np.sqrt(E * SEC.Iz / (RHO * SEC.A * L**4))
    print(f"| {i + 1} | {weak[i]:.5f} | {ex:.5f} | {weak[i] / ex - 1:+.1e} |")
