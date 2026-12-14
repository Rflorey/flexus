"""Support for old names while scripts move to the new ones."""


class FlexusDeprecationWarning(DeprecationWarning):
    """Something of Flexus's own is going away; the message says what to use instead.

    Its own class, so a test suite can turn these into errors without also failing on
    deprecation warnings from other packages.
    """
