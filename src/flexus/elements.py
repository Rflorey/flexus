"""The old home of the beam element matrices, kept so old imports still work, with a warning.

The matrices are now in flexus.fea.elements.beam, DOF_NAMES in flexus.core.dofs and
local_axes in flexus.core.geometry. Getting a name from here warns with a
FlexusDeprecationWarning, and this module goes in a later release.
"""

from ._compat import moved_names

__all__ = ["DOF_NAMES", "condense", "geometric_stiffness", "local_axes", "local_mass",
           "local_stiffness", "release_indices", "transformation", "uniform_load_vector"]
__getattr__, __dir__ = moved_names(globals(), {
    **dict.fromkeys(__all__, "flexus.fea.elements.beam"),
    "DOF_NAMES": "flexus.core.dofs",
    "local_axes": "flexus.core.geometry",
}, was="frame3d.elements")
del moved_names
