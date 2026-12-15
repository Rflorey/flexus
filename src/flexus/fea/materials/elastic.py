"""Linear-elastic, isotropic material, with checks."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .._validate import positive as _positive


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
