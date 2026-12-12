"""Material and section properties, with checks and common cross sections."""

from __future__ import annotations

import math
from dataclasses import dataclass


def _positive(name, value):
    if not (value > 0 and math.isfinite(value)):
        raise ValueError(f"{name} must be a positive number, got {value!r}")


@dataclass(frozen=True)
class Material:
    E: float            # Young's modulus
    G: float            # shear modulus
    rho: float = 0.0    # mass density

    def __post_init__(self):
        _positive("E", self.E)
        _positive("G", self.G)
        if not (self.rho >= 0 and math.isfinite(self.rho)):
            raise ValueError(f"rho must be zero or positive, got {self.rho!r}")

    @classmethod
    def isotropic(cls, E, nu, rho=0.0):
        """Build a material from Young's modulus and Poisson's ratio."""
        if not -1.0 < nu < 0.5:
            raise ValueError(f"nu must be between -1 and 0.5, got {nu!r}")
        return cls(E=E, G=E / (2.0 * (1.0 + nu)), rho=rho)


@dataclass(frozen=True)
class Section:
    """Beam cross section in the member's local axes.

    ``Iy`` bends the member in the local x-z plane and ``Iz`` bends it in the
    x-y plane. The optional fields are only needed for some features:

    - ``cy``, ``cz``: distance from the centroid to the extreme fiber along
      local y and z, for bending stress.
    - ``Asy``, ``Asz``: shear areas along local y and z, for shear deformation.
    """

    A: float
    Iy: float
    Iz: float
    J: float
    cy: float | None = None
    cz: float | None = None
    Asy: float | None = None
    Asz: float | None = None

    def __post_init__(self):
        for name in ("A", "Iy", "Iz", "J"):
            _positive(name, getattr(self, name))
        for name in ("cy", "cz", "Asy", "Asz"):
            v = getattr(self, name)
            if v is not None:
                _positive(name, v)

    @classmethod
    def rectangle(cls, b, h, nu=0.3):
        """Solid rectangle, width ``b`` along local y and depth ``h`` along local z.

        J uses Roark's approximation (within 0.1% of the series solution for
        squares and slender bars). Shear areas use Cowper's shear coefficient.
        """
        _positive("b", b)
        _positive("h", h)
        a_half, b_half = max(b, h) / 2.0, min(b, h) / 2.0
        J = a_half * b_half**3 * (
            16.0 / 3.0 - 3.36 * (b_half / a_half) * (1.0 - b_half**4 / (12.0 * a_half**4))
        )
        kappa = 10.0 * (1.0 + nu) / (12.0 + 11.0 * nu)
        A = b * h
        return cls(A=A, Iy=b * h**3 / 12.0, Iz=h * b**3 / 12.0, J=J,
                   cy=b / 2.0, cz=h / 2.0, Asy=kappa * A, Asz=kappa * A)

    @classmethod
    def circle(cls, d, nu=0.3):
        """Solid circle of diameter ``d``."""
        _positive("d", d)
        A = math.pi * d**2 / 4.0
        I = math.pi * d**4 / 64.0
        kappa = 6.0 * (1.0 + nu) / (7.0 + 6.0 * nu)
        return cls(A=A, Iy=I, Iz=I, J=2.0 * I, cy=d / 2.0, cz=d / 2.0,
                   Asy=kappa * A, Asz=kappa * A)

    @classmethod
    def pipe(cls, d_out, t, nu=0.3):
        """Circular tube with outer diameter ``d_out`` and wall thickness ``t``."""
        _positive("d_out", d_out)
        _positive("t", t)
        if t >= d_out / 2.0:
            raise ValueError("wall thickness must be less than the outer radius")
        d_in = d_out - 2.0 * t
        A = math.pi * (d_out**2 - d_in**2) / 4.0
        I = math.pi * (d_out**4 - d_in**4) / 64.0
        # Thin-wall shear coefficient; fine for t / d_out up to about 0.1.
        kappa = 2.0 * (1.0 + nu) / (4.0 + 3.0 * nu)
        return cls(A=A, Iy=I, Iz=I, J=2.0 * I, cy=d_out / 2.0, cz=d_out / 2.0,
                   Asy=kappa * A, Asz=kappa * A)
