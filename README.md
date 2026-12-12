# frame3d-fea

A small 3D beam finite element solver in Python. It builds frame models from nodes and
beam elements, solves them for static loads, and finds natural frequencies and mode
shapes. Every result is checked against a closed-form solution in the test suite.

I wrote it to keep the fundamentals of structural FEA in one readable place: element
matrices, coordinate transformation, sparse assembly, boundary conditions, and a modal
solver, with nothing hidden behind a framework. It is built from textbook theory only.

## Install

```bash
git clone https://github.com/Rflorey/frame3d-fea.git
cd frame3d-fea
pip install -e ".[test]"
pytest
```

Needs Python 3.9 or newer, NumPy, and SciPy.

## Example

A 3 m steel cantilever, 0.1 m by 0.2 m section, with a 10 kN tip load and then a
modal analysis:

```python
from frame3d import Material, Model, Section

E, nu = 200e9, 0.3
steel = Material(E=E, G=E / (2 * (1 + nu)), rho=7850.0)
b, h = 0.1, 0.2
section = Section(A=b * h, Iy=b * h**3 / 12, Iz=h * b**3 / 12, J=0.229 * h * b**3)

m = Model()
for i in range(9):
    m.add_node(i, (3.0 * i / 8, 0, 0))
for i in range(8):
    m.add_beam(i, i, i + 1, steel, section)

m.fix(0)                    # clamp the root
m.add_load(8, fy=10e3)      # 10 kN at the tip, global Y

res = m.solve_static()
print(res.u(8, "uy"))       # 0.027 m, which is P L^3 / 3 E Iz

modal = m.solve_modal(n_modes=3)
print(modal.frequencies)    # Hz
```

## What is in it

- 12-dof Euler-Bernoulli beam with axial, torsion, and biaxial bending
- Section roll about the member axis, and an optional "up" vector for orientation
- Consistent mass matrix
- Nodal loads and uniform line loads, in local or global axes
- Sparse assembly and solve, with reactions at supports
- Generalized eigenvalue solution for natural frequencies and mass-normalised shapes

## Verification

[docs/verification.md](docs/verification.md) lists each benchmark, the closed-form result,
and the error. Static results match to machine precision. Modal frequencies converge at
fourth order with mesh refinement, from above, which is what a consistent mass matrix
should do.

## Limits

Euler-Bernoulli theory only. No shear deformation, rotary inertia, warping torsion, member
releases, or nonlinear analysis, and supports fix a dof to zero. Details are in the
verification notes.

## Possible next steps

Timoshenko shear deformation, member end releases, linear buckling, and transient response
by modal superposition. Issues and pull requests are welcome.

## Citing

If this is useful in your work, see `CITATION.cff`.

## License

MIT. See `LICENSE`.
