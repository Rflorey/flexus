import numpy as np
import pytest

from frame3d import Material, Model, Section

# Steel-like values in SI units. Any consistent unit system gives the same ratios.
E, NU, RHO = 200e9, 0.3, 7850.0
G = E / (2 * (1 + NU))
MAT = Material(E=E, G=G, rho=RHO)

# Rectangular 0.1 x 0.2 m section (width B along local y, depth H along local z),
# deliberately unsymmetric: Iy (strong, about local y) is 4x Iz (weak, about local z).
B, H = 0.1, 0.2
SEC = Section(A=B * H, Iy=B * H**3 / 12, Iz=H * B**3 / 12, J=0.229 * H * B**3)


def straight_beam(p1, p2, n_elem, section=SEC, material=MAT, roll=0.0, up=None):
    """A straight member split into n_elem equal elements; nodes are 0..n_elem."""
    m = Model()
    p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
    for i in range(n_elem + 1):
        m.add_node(i, p1 + (p2 - p1) * i / n_elem)
    for i in range(n_elem):
        m.add_beam(i, i, i + 1, material, section, roll=roll, up=up)
    return m


@pytest.fixture
def mat():
    return MAT


@pytest.fixture
def sec():
    return SEC
