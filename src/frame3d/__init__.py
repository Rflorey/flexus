"""frame3d is now Flexus: change ``import frame3d`` to ``import flexus``.

This package keeps scripts written for frame3d 0.1 and 0.2 working. ``frame3d``,
``frame3d.model``, ``frame3d.elements`` and ``frame3d.properties`` are the
Flexus modules under their old names: the same module objects, so anything set
on one is set on the other. Importing it warns, and it goes in a later release.
"""

import sys
import warnings

from flexus import *  # noqa: F403
from flexus import __all__, __version__, elements, model, properties  # noqa: F401
from flexus._compat import FlexusDeprecationWarning

for _name, _module in (("model", model), ("elements", elements), ("properties", properties)):
    sys.modules[f"{__name__}.{_name}"] = _module

warnings.warn("frame3d is now called flexus: change 'import frame3d' to 'import flexus'. "
              "The frame3d name will be removed in a later release.",
              FlexusDeprecationWarning, stacklevel=2)
