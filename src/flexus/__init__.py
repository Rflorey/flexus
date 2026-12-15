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


def __getattr__(name):
    # The old module paths, imported when first used, so that importing flexus loads none
    # of them: before the split, `import flexus` then `flexus.model.Model` worked.
    if name in ("model", "elements", "properties"):
        import importlib

        return importlib.import_module(f"{__name__}.{name}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
