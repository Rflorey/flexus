"""Flexus: a small 3D beam finite element solver, checked against closed-form results.

It was called frame3d up to version 0.2. ``import frame3d`` still works, with a
FlexusDeprecationWarning.

The code is in layers that import only downward: ``flexus.core`` holds what every
engine shares, ``flexus.fea`` is the beam finite element engine, ``flexus.io`` reads
and writes files, and ``flexus.app`` serves the desktop app. Import the public names
below from ``flexus`` itself.
"""

from ._compat import FlexusDeprecationWarning  # noqa: F401  (to filter or catch it)
from .fea import BucklingResult, Material, ModalResult, Model, Section, StaticResult

__all__ = [
    "BucklingResult", "Material", "Model", "ModalResult", "Section", "StaticResult",
]
__version__ = "0.2.0"
