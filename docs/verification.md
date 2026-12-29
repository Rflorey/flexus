# Verification

Every number below comes from `python examples/verification_report.py`, which builds each
model with the public API and compares it to a closed-form result. The same checks run as
automated tests in `tests/` (`pytest`).

Test member: E = 200 GPa, nu = 0.3, density 7850 kg/m^3, 0.1 m x 0.2 m rectangle,
length 3 m. Iz = weak axis, Iy = strong axis.

### Static benchmarks

| Case | Flexus | Closed form | Relative error |
|---|---|---|---|
| Cantilever tip deflection, P L^3 / 3EI (m) | 0.027 | 0.027 | -3.3e-16 |
| Cantilever tip rotation, P L^2 / 2EI (rad) | 0.0135 | 0.0135 | -3.3e-16 |
| Simply supported, midspan 5wL^4/384EI (m) | 0.0015820312 | 0.0015820312 | -4.4e-16 |
| Fixed-fixed, end moment wL^2/12 (N m) | 1500 | 1500 | -7.8e-16 |
| Torsion, T L / G J (rad) | 0.00042598703 | 0.00042598703 | +0.0e+00 |

### Member forces and stress

| Case | Flexus | Closed form | Relative error |
|---|---|---|---|
| Cantilever root moment, P L (N m) | 30000 | 30000 | -3.2e-15 |
| Cantilever root shear, P (N) | 10000 | 10000 | +1.3e-14 |
| Root extreme-fiber stress, N/A + M c / I (Pa) | 90100000 | 90100000 | -3.1e-15 |
| Simply supported, midspan moment wL^2/8 (N m) | 5625 | 5625 | -7.8e-16 |

### End release and shear deformation

| Case | Flexus | Closed form | Relative error |
|---|---|---|---|
| Fixed-pinned, prop reaction 3wL/8 (N) | 4500 | 4500 | -5.6e-16 |
| Fixed-pinned, fixed-end moment wL^2/8 (N m) | 4500 | 4500 | -1.8e-15 |
| Timoshenko cantilever tip, PL^3/3EI + PL/GAs (m) | 0.00677295 | 0.00677295 | -2.0e-15 |
| Timoshenko deep cantilever, L = 0.6 m (m) | 5.859e-05 | 5.859e-05 | -1.1e-16 |

### Euler buckling load, pinned-pinned and other ends (weak axis)

| Case | Flexus (N) | Closed form (N) | Relative error |
|---|---|---|---|
| Pinned-pinned, pi^2 EI / L^2 | 3655410.5 | 3655409 | +4.1e-07 |
| Fixed-free, pi^2 EI / 4 L^2 | 913852.28 | 913852.26 | +2.5e-08 |
| Fixed-pinned, x^2 EI / L^2 with tan x = x | 7478060.3 | 7478047.6 | +1.7e-06 |
| Fixed-fixed, 4 pi^2 EI / L^2 | 14621731 | 14621636 | +6.5e-06 |

### Cantilever first bending frequency (weak axis) versus mesh

| Elements | f1 (Hz) | Exact (Hz) | Relative error |
|---|---|---|---|
| 1 | 9.102859 | 9.059786 | +4.8e-03 |
| 2 | 9.064165 | 9.059786 | +4.8e-04 |
| 4 | 9.060082 | 9.059786 | +3.3e-05 |
| 8 | 9.059804 | 9.059786 | +2.1e-06 |
| 16 | 9.059787 | 9.059786 | +1.3e-07 |

### Cantilever weak-axis bending frequencies, 24 elements

| Mode | Flexus (Hz) | Exact (Hz) | Relative error |
|---|---|---|---|
| 1 | 9.05979 | 9.05979 | +1.6e-08 |
| 2 | 56.77676 | 56.77671 | +1.0e-06 |
| 3 | 158.97768 | 158.97642 | +7.9e-06 |

## What the tests also check

- **Orientation independence.** The same cantilever laid along several directions, with a
  roll angle, gives the same frequencies (1e-7 relative) and the same buckling load.
- **Roll angle.** A 90 degree roll swaps which second moment of area governs a given
  load direction.
- **Portal frame.** Sway of a fixed-base portal under a lateral load matches
  delta = H h^3 (4 + 6k) / (24 E Ic (1 + 6k)), with k = (Ib/Lb) / (Ic/h), to 0.2%. The
  residual comes from using a large but finite axial area in place of rigid axial members.
- **Equilibrium.** On a skew three-member frame with point loads, a point moment, and a
  distributed load, reactions plus applied loads sum to zero in force and moment.
- **Diagram consistency.** Internal moment and shear satisfy dMz/dx = -Vy and
  dMy/dx = +Vz along a member under distributed load.
- **End releases.** A released end carries zero moment, and a hinged span turns into a
  cantilever with the closed-form tip deflection. In buckling, a column whose own ends are
  released between nodes that can't turn has the Euler loads of a pinned and of a
  fixed–pinned column, and the same modes as a column on pinned supports. A frame with ends
  released about one axis, or in torsion, has the eigenvalues of a model that has an unknown
  for every released end and takes none of them out (1e-9 relative).
- **Shear deformation.** Timoshenko beams add P L / (G As) to cantilever tip deflection,
  and the effect grows as members get shorter.
- **Rigid-body modes.** An unsupported model has exactly six zero-frequency modes.
- **Symmetry.** Global stiffness and mass matrices are symmetric.
- **Bad input.** Non-positive properties, duplicate or missing nodes, zero-length beams,
  mechanisms from releases, models with no supports, and tension-only buckling cases all
  raise a `ValueError` instead of returning a number.
- **README.** The code in the README runs and prints the values it claims.

## Limits

Details are in the README. In short: supports fix dofs to zero, mass has no shear or
rotary inertia terms, buckling uses first-order axial forces, and stresses are normal
stresses only.

## References

- J. S. Przemieniecki, *Theory of Matrix Structural Analysis*, McGraw-Hill, 1968.
- R. D. Cook, D. S. Malkus, M. E. Plesha, R. J. Witt, *Concepts and Applications of Finite Element Analysis*, 4th ed., Wiley, 2002.
- R. D. Blevins, *Formulas for Natural Frequency and Mode Shape*, Van Nostrand Reinhold, 1979.
- S. P. Timoshenko and J. M. Gere, *Theory of Elastic Stability*, 2nd ed., McGraw-Hill, 1961.
- G. R. Cowper, "The shear coefficient in Timoshenko's beam theory," *Journal of Applied Mechanics* 33 (1966).
