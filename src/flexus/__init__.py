"""Flexus: a small 3D beam finite element solver, checked against closed-form results.

It was called frame3d up to version 0.2. ``import frame3d`` still works, with a
FlexusDeprecationWarning.

The code is in layers that import only downward: ``flexus.core`` holds what every
engine shares, ``flexus.fea`` is the beam finite element engine, ``flexus.io`` reads
and writes files, ``flexus.app`` serves the desktop app and the ``flexus`` command
(``flexus.cli``). Import the public names below from ``flexus`` itself.
"""

from typing import TYPE_CHECKING

from ._compat import FlexusDeprecationWarning  # noqa: F401  (to filter or catch it)
from .fea import BucklingResult, Material, ModalResult, Model, Section, StaticResult

__all__ = [
    "BucklingResult", "Material", "Model", "ModalResult", "Section", "StaticResult",
]
__version__ = "0.4.0"

# The old module paths, imported when first used, so that importing flexus loads none of
# them: before the split, `import flexus` then `flexus.model.Model` worked. Type checkers
# are shown just these three names, since given __getattr__ they'd accept any, typos too.
if TYPE_CHECKING:
    from types import ModuleType

    model: ModuleType
    elements: ModuleType
    properties: ModuleType
else:

    def __getattr__(name):
        if name in ("model", "elements", "properties"):
            import importlib

            return importlib.import_module(f"{__name__}.{name}")
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
