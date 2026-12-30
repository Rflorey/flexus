"""The numbers behind each check (flexus.core.design.en1993.explain): that they lead to its
ratio, whatever decides it."""

import re

import numpy as np
import pytest
from steel_books import at, box, i, line, member, one, steel, tube

from flexus.core import units
from flexus.core.design import en1993
from flexus.core.design.en1993.explain import UTILISATION

IPE_300, IPE_500 = i(300, 150, 7.1, 10.7, 15), i(500, 200, 10.2, 16, 21)
SECTIONS = [IPE_300, i(340, 300, 12, 21.5, 27), i(1000, 300, 6, 14, 0, made="welded"),
            box(200, 100, 8), box(300, 200, 5), tube(219.1, 8), tube(500, 6)]
WHOLE = [check.key for check in en1993.CHECKS if check.whole]
PLACE = [check.key for check in en1993.CHECKS if not check.whole]


def leads_to(terms, ratio):
    """Check that ``terms`` end with ``ratio``, and that the others' numbers give it by the
    formula of the last."""
    last = terms[-1]
    assert last.symbol == UTILISATION and last.value == pytest.approx(ratio, rel=1e-9)
    values = {term.symbol: term.value for term in terms[:-1]}
    assert len(values) == len(terms) - 1  # nothing twice
    formula = last.formula
    # The longest symbols first, in case one is a part of another.
    for symbol in sorted(values, key=len, reverse=True):
        formula = formula.replace(symbol, f"({values[symbol]!r})")
    # (…)^{α} has become (…)^{(2.0)}, and two numbers side by side are multiplied
    formula = re.sub(r"\^\{(.*?)\}", r"**\1", formula)
    formula = re.sub(r"\) \(", ") * (", formula)
    assert not re.search(r"[A-Za-zαβγλχσ]_|\{", formula), last.formula
    if ratio:  # with no moment, what is left for one can be none
        assert eval(formula) == pytest.approx(ratio, rel=1e-6), last.formula
    for term in terms:
        assert np.isfinite(term.value), term
        if term.quantity:
            units.unit(term.quantity)  # it is one that there is a unit for


def test_the_numbers_of_a_section_lead_to_each_ratio():
    rng = np.random.default_rng(21)
    decided = set()
    for section in SECTIONS:
        whole, kind = at(section, 355), steel(section, 355)
        most = [one(getattr(whole, name)) / 1e3 for name in ("Npl", "Vply", "Vplz", "Mcy", "Mcz")]
        for _ in range(60):
            part = rng.normal(size=5) * rng.choice([0, 0.2, 0.6, 1.0], 5)
            found = at(section, 355, *(float(v) for v in part * most))
            for key in PLACE:
                terms = en1993.explain(key, kind, found)
                leads_to(terms, one(getattr(found, key)))
                if key == "combined" and terms[-1].value:
                    decided.add((section.shape, one(found.cls) > 2, terms[-1].formula))
    # Every way that 6.2.9 can be decided has come up.
    of = {shape: {formula for its, _, formula in decided if its == shape} for shape in
          ("i", "box", "pipe")}
    for shape in ("i", "box"):
        assert {"M_{y,Ed} / M_{N,y,Rd}", "M_{z,Ed} / M_{N,z,Rd}", "σ_{x,Ed} / f_{yd}",
                "(M_{y,Ed} / M_{N,y,Rd})^{α} + (M_{z,Ed} / M_{N,z,Rd})^{β}"} <= of[shape]
        assert any(formula.startswith("N_{Ed} / N_{") for formula in of[shape])
    assert {"M_{Ed} / M_{N,Rd}", "σ_{x,Ed} / f_{yd}"} <= of["pipe"]


@pytest.mark.parametrize("interaction", "AB")
@pytest.mark.parametrize("lateral_by", ["general", "rolled"])
def test_the_numbers_of_a_member_lead_to_each_ratio(lateral_by, interaction):
    rng = np.random.default_rng(22)
    for section in SECTIONS:
        whole, kind = at(section, 355), steel(section, 355)
        most = [one(getattr(whole, name)) / 1e3 for name in ("Nc", "Mcy", "Mcz")]
        for _ in range(12):
            N, My, Mz = (float(v) for v in rng.choice([0, 0.1, 0.5], 3) * most)
            found = member(section, 355, lateral_by, interaction, N=N, y=line(My, -My / 3),
                           z=line(Mz, Mz / 2), Ly=6, Lz=3, Lt=3, top=1.0)
            for key in WHOLE:
                terms = en1993.explain(key, kind, found)
                if terms:
                    leads_to(terms, one(getattr(found, key)))
                else:  # a tube can't fail so
                    assert key in ("torsional", "lateral") and section.shape != "i"
                    assert one(getattr(found, key)) == 0


def test_a_slender_section_says_what_strength_it_is_taken_to_have():
    found = at(IPE_300, 355, N=-500)
    terms = {term.symbol: term for term in
             en1993.explain("compression", steel(IPE_300, 355), found)}
    assert terms["f_{y}"].value == pytest.approx(355e6 * one(found.least))
    assert 300e6 < terms["f_{y}"].value < 355e6 and "class 3" in terms["f_{y}"].formula
    strong = at(IPE_300, 355, N=500)
    assert [term.symbol for term in en1993.explain("tension", steel(IPE_300, 355), strong)] == [
        "N_{Ed}", "N_{pl,Rd}", UTILISATION]


def test_a_box_on_its_side_has_its_own_letters():
    """What is y to the checks is the box's own z: the one axis's letters stand for the other's."""
    lying = steel(box(100, 200, 8), 355)
    found = member(box(200, 100, 8), 355, N=300, Ly=6, Lz=3)
    own = en1993.explain("buckling_y", lying, found, turned=True)
    assert [term.symbol for term in own] == ["N_{Ed}", "L_{cr,z}", "N_{cr,z}", "λ̄_{z}", "χ_{z}",
                                             "N_{b,z,Rd}", UTILISATION]
    assert own[1].value == 6 and own[2].formula == "π² E I_{z} / L_{cr,z}²"
    # the y of f_{y} is no axis
    assert own[3].formula == "√(A f_{y} / N_{cr,z})"
    assert own[-1].formula == "N_{Ed} / N_{b,z,Rd}"


def test_the_formulas_name_the_buckling_curve():
    found = member(IPE_500, 355, N=500, Ly=6, Lz=3, Lt=3, y=line(100, 0), lateral_by="rolled")
    kind = steel(IPE_500, 355)
    by = {key: {term.symbol: term for term in en1993.explain(key, kind, found)} for key in WHOLE}
    assert by["buckling_y"]["χ_{y}"].formula == "6.49 with α = 0.21, curve a"
    assert by["buckling_z"]["χ_{z}"].formula == "6.49 with α = 0.34, curve b"
    assert by["lateral"]["χ_{LT}"].formula == "6.57 with α_{LT} = 0.49"
    assert by["lateral"]["M_{b,Rd}"].formula == "χ_{LT,mod} W_{pl,y} f_{y} / γ_{M1}"
