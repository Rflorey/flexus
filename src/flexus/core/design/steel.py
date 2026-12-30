"""What the checks of every design code take from a steel section: which kinds of section there are
checks for, and Sections, the numbers of many of one kind at once. Each code works out its own
(en1993.section.Steel and aisc360.section.Steel), by its own letters.
"""

from __future__ import annotations

import numpy as np

__all__ = ["BOX", "I", "KINDS", "TUBE", "Sections", "over", "twisting"]

#: The kinds of section: I and H, round tube, and rectangular tube; and that of each shape.
I, TUBE, BOX = "i", "tube", "box"
KINDS = {"i": I, "pipe": TUBE, "box": BOX}


class Sections:
    """The sections of one ``kind`` (I, TUBE or BOX) that are checked: each of FIELDS an array with
    a value for each section, in SI units."""

    FIELDS = ()

    def __init__(self, kind, **arrays):
        self.kind = kind
        for name in self.FIELDS:
            setattr(self, name, arrays[name])

    @classmethod
    def of(cls, kind, rows):
        """Those of ``rows``, each (SectionDef, fy, the fy that its grade is called by, E, ν, fu) of
        a section of ``kind``: how strong the steel is in parts as thick as its, how strong in
        the thinnest, and fu None where nobody knows it."""
        found = [cls.measure(kind, *row) for row in rows]
        return cls(kind, **{name: np.array([row[name] for row in found]) for name in cls.FIELDS})

    @staticmethod
    def measure(kind, section, fy, called, E, nu, fu=None):
        """The value of each of FIELDS, by name, of one of the rows of of()."""
        raise NotImplementedError

    def take(self, rows):
        """The sections in ``rows`` (their places here), each as often as it is in them."""
        return self._each(lambda array: array[rows])

    def over(self, axes):
        """The same, for forces with ``axes`` more dimensions after the sections'."""
        return self._each(lambda array: array.reshape(array.shape + (1,) * axes))

    def _each(self, change):
        return type(self)(self.kind, **{name: change(getattr(self, name))
                                        for name in self.FIELDS})


def over(top, bottom):
    """``top`` / ``bottom``, neither negative: 0 where there is nothing on top, and inf where
    there is and nothing is below. What isn't a number stays so, and passes no check."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(top <= 0, 0.0, top / np.maximum(bottom, 0.0))


def twisting(kind, T, deep, wide, thick, turning):
    """The largest shear stress of the torsion ``T`` in sections of a ``kind``: that of uniform (St.
    Venant) torsion alone. They are ``deep`` and ``wide`` outside, ``thick`` in their thickest
    part, and ``turning`` is their torsion constant."""
    if kind == BOX:
        return np.abs(T) / (2 * (deep - thick) * (wide - thick) * thick)
    return np.abs(T) * (deep / 2 if kind == TUBE else thick) / turning
