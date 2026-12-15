"""frame3d is now Flexus: change ``import frame3d`` to ``import flexus``.

This package keeps scripts written for frame3d 0.1 and 0.2 working. ``frame3d`` is
``flexus`` under its old name. ``frame3d.model``, ``frame3d.elements`` and
``frame3d.properties`` are the same module objects as ``flexus.model``,
``flexus.elements`` and ``flexus.properties``: old module paths that hand out each
name from its new home, with a warning. Importing frame3d warns too, and it goes in
a later release.
"""

import sys
import warnings

from flexus._compat import FlexusDeprecationWarning

# Warn before anything else, so an import that a warnings filter turns into an error
# leaves no half-registered old names behind.
warnings.warn("frame3d is now called flexus: change 'import frame3d' to 'import flexus'. "
              "The frame3d name will be removed in a later release, and pickles that name "
              "it will no longer load: load and save them again first.",
              FlexusDeprecationWarning, stacklevel=2)

from flexus import *  # noqa: E402, F403
from flexus import __all__, __version__, elements, model, properties  # noqa: E402, F401

# The old modules come only from these aliases, never from files an earlier version left
# in this folder (a stale gui/__pycache__, say, would otherwise import as a package).
__path__ = []
for _name, _module in (("model", model), ("elements", elements), ("properties", properties)):
    sys.modules[f"{__name__}.{_name}"] = _module
