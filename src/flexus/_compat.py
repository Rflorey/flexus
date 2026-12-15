"""Support for old names while scripts move to the new ones."""

import importlib
import warnings


class FlexusDeprecationWarning(DeprecationWarning):
    """Something of Flexus's own is going away; the message says what to use instead.

    Its own class, so a test suite can turn these into errors without also failing on
    deprecation warnings from other packages.
    """


def moved_names(namespace, homes, was=None):
    """``__getattr__`` and ``__dir__`` for an old module whose names have moved.

    ``namespace`` is the old module's ``globals()``, and ``homes`` maps each old name to
    the module to import it from now. ``was`` is the module's name in frame3d 0.2, if it
    had one. Getting a name from the old module warns with the import to use instead,
    then returns the same object the new home holds.
    """
    old = namespace["__name__"]
    before = f" ({was} in frame3d 0.2)" if was else ""

    def __getattr__(name):
        try:
            home = homes[name]
        except KeyError:
            raise AttributeError(f"module {old!r} has no attribute {name!r}") from None
        warnings.warn(f"{name} has moved: use 'from {home} import {name}'. The old module "
                      f"{old}{before} will be removed in a later release, and pickles "
                      "that name it will no longer load: load and save them again first.",
                      FlexusDeprecationWarning, stacklevel=2)
        return getattr(importlib.import_module(home), name)

    def __dir__():
        return sorted(set(namespace) | set(homes))

    return __getattr__, __dir__
