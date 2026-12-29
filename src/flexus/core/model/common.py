"""What the modules of a project's model share: the error they raise, and the checks of a
number, an id and a name."""

from __future__ import annotations

import math
import re


class ProjectError(ValueError):
    """A problem with the project, worded for the person using the app."""


def numbered(word, items):
    """Name items in a sentence: 'node 3', 'nodes 3 and 4', 'nodes 3, 4 and 7'."""
    items = [str(i) for i in items]
    if len(items) == 1:
        return f"{word} {items[0]}"
    return f"{word}s {', '.join(items[:-1])} and {items[-1]}"


def spanned(word, numbers, most=4):
    """Name many numbered items in a sentence, those that follow each other by their first and last:
    'member 5', 'members 3, 7 to 9 and 12', 'members 25 to 46'. If that takes more than ``most``
    parts, it counts them: '38 members'."""
    numbers = sorted(set(numbers))
    runs = []
    for number in numbers:
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    parts = []
    for first, last in runs:
        parts += [f"{first} to {last}"] if last > first + 1 else range(first, last + 1)
    if len(parts) > most:
        return f"{len(numbers)} {word}s"
    return f"{word}{'' if len(numbers) == 1 else 's'} {listed(parts)}"


def listed(items, last="and"):
    """Items in a sentence: 'Wind', 'Crowd and Wind', 'Crowd, Snow or Wind' (``last``)."""
    items = [str(i) for i in items]
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} {last} {items[-1]}"


def check_number(value, what):
    """``value`` as a finite float, or ProjectError naming ``what``."""
    try:
        if isinstance(value, bool):
            raise TypeError
        value = float(value)
    except (TypeError, ValueError):
        raise ProjectError(f"{what} must be a number.") from None
    if not math.isfinite(value):
        raise ProjectError(f"{what} must be a finite number.")
    return value


def check_id(value, what):
    """``value``, a whole number typed or given, as an int of 1 or more, or ProjectError."""
    try:
        if isinstance(value, bool):
            raise TypeError
        if isinstance(value, str):
            number = int(value.strip())
        elif isinstance(value, float) and value.is_integer():
            number = int(value)
        elif isinstance(value, int):
            number = value
        else:
            raise TypeError
    except (TypeError, ValueError):
        raise ProjectError(f"{what} must be a whole number.") from None
    if number < 1:
        raise ProjectError(f"{what} must be 1 or more.")
    return number


def check_name(value, what):
    """``value`` as a name: trimmed, 1 to 40 characters, or ProjectError naming ``what``."""
    name = str(value).strip()
    if not name:
        raise ProjectError(f"Give the {what} a name.")
    if len(name) > 40:
        raise ProjectError(f"Keep the {what} name to 40 characters or fewer.")
    return name


def rename_key(mapping, old, new):
    """``mapping``, in its order, with the key ``old`` called ``new``."""
    return {(new if k == old else k): v for k, v in mapping.items()}


def unnumbered(name):
    """``name`` without the " (2)" that unique_name puts after it."""
    return re.sub(r" \(\d+\)$", "", name)


def unique_name(name, taken, most):
    """``name``, or if it is in ``taken`` (names in any case), the name with " (2)", " (3)"...
    after it, whichever is the first free, the base cut short if it would be over ``most``
    characters. A " (n)" the name ends in is taken for an earlier such number."""
    taken = {t.casefold() for t in taken}
    if name.casefold() not in taken:
        return name
    base = unnumbered(name)
    number = 2
    while True:
        tail = f" ({number})"
        candidate = base[:most - len(tail)].rstrip() + tail  # still fits
        if candidate.casefold() not in taken:
            return candidate
        number += 1
