"""frame3d: a small 3D beam finite element solver, checked against closed-form results."""

from .model import Material, Model, ModalResult, Section, StaticResult

__all__ = ["Material", "Model", "ModalResult", "Section", "StaticResult"]
__version__ = "0.1.0"
