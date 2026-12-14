"""Flexus: a small 3D beam finite element solver, checked against closed-form results.

It was called frame3d up to version 0.2. ``import frame3d`` still works, with a
FlexusDeprecationWarning.
"""

from .model import BucklingResult, ModalResult, Model, StaticResult
from ._compat import FlexusDeprecationWarning  # noqa: F401  (to filter or catch it)
from .properties import Material, Section

__all__ = [
    "BucklingResult", "Material", "Model", "ModalResult", "Section", "StaticResult",
]
__version__ = "0.2.0"
