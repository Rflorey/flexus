"""Parts of the sentences on the checks of members, whichever design code they are to."""

from __future__ import annotations

from ...core import units
from ...core.model.common import spanned
from ...fea.analyses.sway import ALONG_X, ALONG_Y, ASKEW, TWISTING

__all__ = ["LEAST", "count", "members", "not_steel", "the_loads", "way"]

#: A check that asks for less than this part of what a member carries isn't worth a word.
LEAST = 0.005
#: Which way a frame sways over, in words.
SWAYS = {ALONG_X: "over along X", ALONG_Y: "over along Y", TWISTING: "round, twisting",
         ASKEW: "over"}
#: What steel is, to any of the codes: how stiff.
STIFFNESS = (190e9, 215e9)


def count(n, word):
    """How many of something there are: "1 member", "3 members"."""
    return f"{n} {word}{'' if n == 1 else 's'}"


def members(mids):
    """``mids`` at the start of a sentence, "Members 4, 5 and 6", and whether they are one."""
    text = spanned("member", mids)
    return text[:1].upper() + text[1:], len(mids) == 1


def way(checked, k):
    """Which way the ``k``-th combination of a Checked sways the frame: "over along X"."""
    return SWAYS[int(checked.sway.way[k])]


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
