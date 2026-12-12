"""Natural frequencies against the Euler-Bernoulli closed-form roots."""

import numpy as np
import pytest

from conftest import E, MAT, RHO, SEC, straight_beam

L = 3.0
# Roots of 1 + cos(bL) cosh(bL) = 0 (cantilever)
BETA_CANT = [1.875104069, 4.694091133, 7.854757438, 10.995540735]


def cantilever_freq(beta_l, EI, rho_a):
    return beta_l**2 / (2 * np.pi) * np.sqrt(EI / (rho_a * L**4))


@pytest.mark.parametrize("plane,inertia,dof", [("y", SEC.Iz, "uy"), ("z", SEC.Iy, "uz")])
def test_cantilever_bending_frequencies(plane, inertia, dof):
    m = straight_beam((0, 0, 0), (L, 0, 0), 24)
    m.fix(0)
    modal = m.solve_modal(24)
    expected = [cantilever_freq(b, E * inertia, RHO * SEC.A) for b in BETA_CANT[:3]]
    # pick the modes whose motion is in the chosen plane
    found = []
    for k in range(modal.frequencies.size):
        tip = modal.shape_at(k, 24)
        i = 1 if dof == "uy" else 2
        other = abs(tip[2 if i == 1 else 1])
        if abs(tip[i]) > 10 * max(other, 1e-30) and abs(tip[i]) > 1e-12:
            found.append(modal.frequencies[k])
    assert found[:3] == pytest.approx(expected, rel=1e-4)


def test_simply_supported_frequencies():
    n = 20
    m = straight_beam((0, 0, 0), (L, 0, 0), n)
    m.fix(0, ("ux", "uy", "uz", "rx"))
    m.fix(n, ("uy", "uz"))
    modal = m.solve_modal(10)
    scale = np.sqrt(E * SEC.Iz / (RHO * SEC.A * L**4))
    weak = [(k * np.pi) ** 2 / (2 * np.pi) * scale for k in (1, 2, 3)]
    cand = modal.frequencies
    for target in weak:
        assert np.min(np.abs(cand - target) / target) < 1e-4


def test_axial_and_torsional_frequencies():
    n = 60
    m = straight_beam((0, 0, 0), (L, 0, 0), n)
    m.fix(0)
    modal = m.solve_modal(40)
    f_axial = 1 / (4 * L) * np.sqrt(E / RHO)
    G = MAT.G
    f_tors = 1 / (4 * L) * np.sqrt(G * SEC.J / (RHO * SEC.J))  # rho*J per length cancels J
    for target in (f_axial, f_tors):
        assert np.min(np.abs(modal.frequencies - target) / target) < 1e-4


def test_frequencies_converge_from_above():
    errors = []
    exact = cantilever_freq(BETA_CANT[0], E * SEC.Iz, RHO * SEC.A)  # weak axis is lowest
    for n in (1, 2, 4, 8, 16):
        m = straight_beam((0, 0, 0), (L, 0, 0), n)
        m.fix(0)
        f1 = m.solve_modal(1).frequencies[0]
        errors.append(f1 / exact - 1)
    # Consistent mass overestimates, and the error shrinks with refinement.
    assert all(e >= -1e-12 for e in errors)
    assert errors == sorted(errors, reverse=True)
    assert errors[-1] < 1e-6  # fourth-order convergence: about 1e-7 at 16 elements
