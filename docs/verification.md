# Verification

Every number below comes from `python examples/verification_report.py`, which builds
each model with the public API and compares it to a closed-form result. The same checks
run as automated tests in `tests/` (`pytest`).

Test member: steel-like E = 200 GPa, nu = 0.3, density 7850 kg/m^3, a 0.1 m x 0.2 m
rectangular section (so Iy is four times Iz), length 3 m. Any consistent units give the
same relative errors.

### Static benchmarks

| Case | frame3d | Closed form | Relative error |
|---|---|---|---|
| Cantilever tip deflection, P L^3 / 3EI (m) | 0.027 | 0.027 | -3.3e-16 |
| Cantilever tip rotation, P L^2 / 2EI (rad) | 0.0135 | 0.0135 | -3.3e-16 |
| Simply supported, midspan 5wL^4/384EI (m) | 0.0015820312 | 0.0015820312 | -4.4e-16 |
| Fixed-fixed, end moment wL^2/12 (N m) | 1500 | 1500 | -7.8e-16 |
| Torsion, T L / G J (rad) | 0.00042576419 | 0.00042576419 | -3.3e-16 |

### Cantilever first bending frequency (weak axis) versus mesh

| Elements | f1 (Hz) | Exact (Hz) | Relative error |
|---|---|---|---|
| 1 | 9.102859 | 9.059786 | +4.8e-03 |
| 2 | 9.064165 | 9.059786 | +4.8e-04 |
| 4 | 9.060082 | 9.059786 | +3.3e-05 |
| 8 | 9.059804 | 9.059786 | +2.1e-06 |
| 16 | 9.059787 | 9.059786 | +1.3e-07 |

### Cantilever bending frequencies, 24 elements (weak axis)

| Mode | frame3d (Hz) | Exact (Hz) | Relative error |
|---|---|---|---|
| 1 | 9.05979 | 9.05979 | +1.0e-08 |
| 2 | 56.77676 | 56.77671 | +1.0e-06 |
| 3 | 158.97768 | 158.97642 | +7.9e-06 |

## What the tests also check

- **Orientation independence.** The same cantilever laid along six different directions,
  with a roll angle, gives the same frequencies to 1e-7 relative.
- **Roll angle.** A 90 degree roll swaps which second moment of area governs a given
  load direction, and the deflections match PL^3/3EI for Iz and Iy respectively.
- **Portal frame.** Sway of a fixed-base portal under a lateral load matches
  delta = H h^3 (4 + 6k) / (24 E Ic (1 + 6k)), with k = (Ib/Lb) / (Ic/h), to 0.2%. The
  residual comes from using a large but finite axial area in place of rigid axial members.
- **Equilibrium.** On a skew three-member frame with point loads, a point moment, and a
  distributed load, reactions plus applied loads sum to zero in force and moment.
- **Rigid-body modes.** An unsupported model has exactly six zero-frequency modes.
- **Symmetry.** Global stiffness and mass matrices are symmetric.
- **Bad models.** A model with no supports, or with a mechanism, raises a `ValueError`
  instead of returning a number.

## Limits

Euler-Bernoulli beams only: no shear deformation, no rotary inertia, no warping torsion,
no member end releases, no nonlinear behavior, and only zero-displacement supports.
Results for short, deep members will be stiffer than a Timoshenko model would give.

## References

- J. S. Przemieniecki, *Theory of Matrix Structural Analysis*, McGraw-Hill, 1968.
- R. D. Cook, D. S. Malkus, M. E. Plesha, R. J. Witt, *Concepts and Applications of Finite Element Analysis*, 4th ed., Wiley, 2002.
- R. D. Blevins, *Formulas for Natural Frequency and Mode Shape*, Van Nostrand Reinhold, 1979.
