"""What the checks of a design code are, for whatever lists them: the same few things of each,
whichever code they are of."""

from __future__ import annotations

from typing import NamedTuple

__all__ = ["Check", "Term"]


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
