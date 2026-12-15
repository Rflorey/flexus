"""The old home of Model and its results, kept so old imports still work, with a warning.

Use ``from flexus import Model`` (and the result classes likewise). The code now lives
in flexus.fea: the Model facade, assembly, results and the analyses. Getting a name
from here warns with a FlexusDeprecationWarning, and this module goes in a later release.
"""

from ._compat import moved_names

__all__ = ["BucklingResult", "Material", "Model", "ModalResult", "Section", "StaticResult"]
__getattr__, __dir__ = moved_names(globals(), {
    **dict.fromkeys(__all__, "flexus"),
    "Beam": "flexus.fea",
    "DOF_NAMES": "flexus.core.dofs",
}, was="frame3d.model")
del moved_names
