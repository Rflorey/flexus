"""Parts of the sentences on the checks of members, whichever design code they are to."""

from __future__ import annotations

import numpy as np

from ...core import units
from ...core.model.common import spanned

__all__ = ["LEAST", "count", "members", "moves", "not_steel", "the_loads"]

#: A check that asks for less than this part of what a member carries isn't worth a word.
LEAST = 0.005
#: A joint moves along an axis if more than this part of how far it goes is along that.
MOSTLY = 0.9
#: What steel is, to any of the codes: how stiff.
STIFFNESS = (190e9, 215e9)


def count(n, word):
    """How many of something there are: "1 member", "3 members"."""
    return f"{n} {word}{'' if n == 1 else 's'}"


def members(mids):
    """``mids`` at the start of a sentence, "Members 4, 5 and 6", and whether they are one."""
    text = spanned("member", mids)
    return text[:1].upper() + text[1:], len(mids) == 1


def moves(node, move):
    """Which ``node`` moves the most, and which way its ``move`` (3,) goes: "node 45 moves the most,
    along Y", or without the last part if that is along no axis."""
    axis = int(np.abs(move).argmax())
    along = f", along {'XYZ'[axis]}" if abs(move[axis]) > MOSTLY else ""
    return f"node {node} moves the most{along}"


def the_loads(checked, k):
    """The loads of the ``k``-th combination of a Checked: "the loads in ULS-1", or "the loads" if
    they are simply all of them."""
    return "the loads" if checked.typed_loads else f"the loads in {checked.loads[k].name}"


def not_steel(name, material):
    """A line on a ``material`` that isn't as stiff as steel is, or none, in a list."""
    least, most = STIFFNESS
    if least <= material.E <= most:
        return []
    return [f"{name} isn't as stiff as steel is: its E is "
            f"{units.fmt_display('modulus', material.E)} {units.unit('modulus')}. The checks are "
            "for steel alone."]
