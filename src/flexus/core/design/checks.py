"""What the checks of a design code are, for whatever lists them: the same few things of each,
whichever code they are of. And what every code's explain() makes its Terms with."""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

__all__ = ["UTILISATION", "Check", "Numbers", "Term", "compared", "first"]

#: The symbol of the last Term of a check: how much of what a member carries is asked of it.
UTILISATION = "Utilisation"


class Check(NamedTuple):
    """A check of a design code: its ``key``, what it is called (``name``) and the ``clause`` of
    the code that has it.

    ``whole`` says that it is of a length that buckles, rather than of the section at one place
    along the member. ``other`` is the key of the same check about the other axis, "" if there is
    none: the two change places for a member that is the stronger about its own z."""

    key: str
    name: str
    clause: str
    whole: bool = False
    other: str = ""


class Term(NamedTuple):
    """A number that a check goes by: its ``symbol``, its ``value`` in SI units, the ``quantity``
    that it is of, for its unit ("" for a plain number), and the ``formula`` that gives it, "" for
    one that is given."""

    symbol: str
    value: float
    quantity: str = ""
    formula: str = ""


def first(array):
    """The first value of an array, or the only one, as a float."""
    return float(np.ravel(array)[0])


class Numbers:
    """The numbers in a namespace that a code's checks gave for one member in one combination, whose
    arrays have a single value each: these as floats, and what isn't an array as it is. What
    isn't in the namespace is looked for among its ``actions``."""

    def __init__(self, found):
        self._found = found

    def __getattr__(self, name):
        found = self._found
        value = getattr(found, name) if hasattr(found, name) else getattr(found.actions, name)
        if isinstance(value, tuple):
            return type(value)(*map(first, value))
        return first(value) if isinstance(value, (np.ndarray, np.generic, float, int)) else value


def compared(asked, carried):
    """The last Term of a check of one force: ``asked``, a Term, over ``carried``, another. It is
    inf where there is a force and nothing carries any of it."""
    value = 0.0
    if asked.value > 0:
        value = asked.value / carried.value if carried.value > 0 else math.inf
    return Term(UTILISATION, value, "", f"{asked.symbol} / {carried.symbol}")
