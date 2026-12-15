"""The old home of Material and Section, kept so old imports still work, with a warning.

Use ``from flexus import Material, Section``. They now live in flexus.fea.materials.elastic
and flexus.fea.sections.elastic. Getting a name from here warns with a
FlexusDeprecationWarning, and this module goes in a later release.
"""

from ._compat import moved_names

__all__ = ["Material", "Section"]
__getattr__, __dir__ = moved_names(globals(), dict.fromkeys(__all__, "flexus"),
                                   was="frame3d.properties")
del moved_names
