"""What the tests of worked calculations share: whether a person could follow one, each formula
from the numbers above it. (flexus.core.design.checks.Term is what they are made of.)"""

import math
import re

import numpy as np
import pytest

from flexus.core import units
from flexus.core.design.checks import UTILISATION

#: What is said in words, which nothing can be worked out from.
WORDS = re.compile("^6.[0-9]+ with α|^1 as |^twice its length|, lowered to|^lowered to|^for |"
                   "^of the |^what acts of")
SIGNS = (("²", "**2"), ("π", "pi"), ("√", "sqrt"), (" MPa", "e6"))


def worked_out(formula, values):
    """The number that ``formula`` comes to, with the ``values`` {symbol: number} in it."""
    formula, _, said = formula.partition(", ")
    said = said.replace("at least", "≥").replace("up to", "≤")
    # The longest symbols first, in case one is a part of another.
    there = [symbol for symbol in values if symbol in formula or symbol in said]
    for symbol in sorted(there, key=len, reverse=True):
        formula, said = (part.replace(symbol, f"({values[symbol]!r})") for part in (formula, said))
    if nu := re.fullmatch("ν = ([0-9.]+)", said):
        formula = formula.replace("ν", nu.group(1))
    bounds = [number(part) for part in said[1:].split(" and ")] if said[:1] in ("≤", "≥") else []
    value = number(formula)
    return min(value, *bounds) if said[:1] == "≤" else max([value, *bounds])


def number(text):
    text = re.sub(r"\^\{(.*?)\}", r"**(\1)", text).replace("^(", "**(")
    text = re.sub(r"√([0-9.]+)", r"sqrt(\1)", text)
    for sign, meant in SIGNS:
        text = text.replace(sign, meant)
    # Two numbers side by side are multiplied.
    text = re.sub(r"(?<=[0-9i)]) (?=[0-9(sp])", " * ", text.strip())
    assert re.fullmatch(r"([-+*/() 0-9.]|e(?=[-+0-9])|sqrt|pi)+", text), text
    return eval(text, dict(sqrt=math.sqrt, pi=math.pi))


def leads_to(terms, ratio, given=()):
    """Check that ``terms`` end with ``ratio``, and that every formula comes to its number with
    those above it, and those ``given``. Returns the formulas, {(symbol, formula)}."""
    assert terms[-1].symbol == UTILISATION
    assert terms[-1].value == pytest.approx(ratio, rel=1e-9)
    assert len({term.symbol for term in terms}) == len(terms)  # nothing twice
    values, followed = {}, set()
    for term in (*given, *terms):
        assert np.isfinite(term.value), term
        if term.quantity:
            units.unit(term.quantity)  # it is one that there is a unit for
        # With no moment, what is left for one can be none, and nothing is 0 / 0.
        if term.formula and not WORDS.search(term.formula) and term.value:
            near = 1e-4 if "ν = " in term.formula else 1e-6  # it is printed with four digits
            assert worked_out(term.formula, values) == pytest.approx(term.value, rel=near), term
            followed.add((term.symbol, term.formula))
        values[term.symbol] = term.value
    return followed
