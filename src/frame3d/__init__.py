"""frame3d: a small 3D beam finite element solver, checked against closed-form results."""

from .model import BucklingResult, ModalResult, Model, StaticResult
from .properties import Material, Section

__all__ = [
    "BucklingResult", "Material", "Model", "ModalResult", "Section", "StaticResult",
]
__version__ = "0.2.0"
