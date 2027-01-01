"""The numbers behind each check (flexus.core.design.en1993.explain): that they lead to its
ratio, whatever decides it, and that each formula can be followed from the numbers above it."""

import math
import re

import numpy as np
import pytest
from steel_books import at, box, i, line, member, one, steel, tube

from flexus.core import units
from flexus.core.design import en1993
from flexus.core.design.en1993.explain import UTILISATION
from flexus.core.model.design import Design

IPE_300, IPE_500 = i(300, 150, 7.1, 10.7, 15), i(500, 200, 10.2, 16, 21)
#: Ones whose webs are only slender enough to buckle in shear.
SLIM, SLIM_BOX = i(1000, 300, 15.5, 20, 0, made="welded"), box(600, 300, 9.5, made="welded")
SECTIONS = [IPE_300, i(340, 300, 12, 21.5, 27), i(1000, 300, 6, 14, 0, made="welded"),
            box(200, 100, 8), box(300, 200, 5), tube(219.1, 8), tube(500, 6), SLIM, SLIM_BOX]
#: γM0 and γM1, for each to show where the formulas have the other.
GAMMAS = 1.05, 1.1
WHOLE = [check.key for check in en1993.CHECKS if check.whole]
PLACE = [check.key for check in en1993.CHECKS if not check.whole]


#: What is said in words, which nothing can be worked out from.
WORDS = re.compile("^6.[0-9]+ with α|^1 as |^twice its length|, lowered to|^lowered to|"
                   "^what acts of")


def worked_out(formula, values):
    """The number that ``formula`` comes to, with the ``values`` {symbol: number} in it."""
    formula, _, said = formula.partition(", ")
    # The longest symbols first, in case one is a part of another.
    for symbol in sorted(values, key=len, reverse=True):
        formula, said = (part.replace(symbol, f"({values[symbol]!r})")
                         for part in (formula, said.replace("at least", "≥").replace("up to", "≤")))
    if nu := re.fullmatch("ν = ([0-9.]+)", said):
        formula = formula.replace("ν", nu.group(1))
    bounds = [number(part) for part in said[1:].split(" and ")] if said[:1] in ("≤", "≥") else []
    value = number(formula)
    return min(value, *bounds) if said[:1] == "≤" else max([value, *bounds])


def number(text):
    text = re.sub(r"\^\{(.*?)\}", r"**(\1)", text)
    text = re.sub(r"√([0-9.]+)", r"sqrt(\1)", text)
    for sign, meant in (("²", "**2"), ("π", "pi"), ("√", "sqrt"), (" MPa", "e6")):
        text = text.replace(sign, meant)
    # Two numbers side by side are multiplied.
    text = re.sub(r"(?<=[0-9i)]) (?=[0-9(sp])", " * ", text.strip())
    assert re.fullmatch(r"([-+*/() 0-9.]|e(?=[-+0-9])|sqrt|pi)+", text), text
    return eval(text, dict(sqrt=math.sqrt, pi=math.pi))


def leads_to(terms, ratio, given=()):
    """Check that ``terms`` end with ``ratio``, and that every formula comes to its number with
    those above it, and those ``given``. Returns the formulas."""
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


def test_the_numbers_of_a_section_lead_to_each_ratio():
    rng = np.random.default_rng(21)
    decided, followed = set(), set()
    design = Design("en-1993", GAMMAS[0], GAMMAS[1])
    for section in SECTIONS:
        whole, kind = at(section, 355), steel(section, 355)
        most = [one(getattr(whole, name)) / 1e3 for name in ("Npl", "Vply", "Vplz", "Mcy", "Mcz")]
        given = en1993.given(kind, design)
        for _ in range(60):
            part = rng.normal(size=5) * rng.choice([0, 0.2, 0.6, 1.0], 5)
            found = at(section, 355, *(float(v) for v in part * most), gamma_m0=GAMMAS[0],
                       gamma_m1=GAMMAS[1])
            for key in PLACE:
                terms = en1993.explain(key, kind, found)
                if section.shape == "pipe" and key in ("bending_z", "shear_y"):
                    assert not terms and one(getattr(found, key)) == 0  # they are with the others
                    continue
                followed |= leads_to(terms, one(getattr(found, key)), given)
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
    assert {"n", "α", "β", "ρ", "ρ_{y}", "ρ_{z}", "χ_{w}", "V_{bw,z,Rd}", "M_{N,z,Rd}",
            "M_{N,Rd}", "M_{Ed}", "V_{Ed}", "σ_{x,Ed}", "G", "i_{0}", "M_{N0,y}",
            "M_{f,y}"} <= {symbol for symbol, _ in followed}


@pytest.mark.parametrize("interaction", "AB")
@pytest.mark.parametrize("lateral_by", ["general", "rolled"])
def test_the_numbers_of_a_member_lead_to_each_ratio(lateral_by, interaction):
    rng = np.random.default_rng(22)
    design, followed = Design("en-1993", *GAMMAS), set()
    for section in SECTIONS:
        whole, kind = at(section, 355), steel(section, 355)
        most = [one(getattr(whole, name)) / 1e3 for name in ("Nc", "Mcy", "Mcz")]
        given = en1993.given(kind, design)
        for free in (False, True) * 6:
            N, My, Mz = (float(v) for v in rng.choice([0, 0.1, 0.5], 3) * most)
            Lt = float(rng.choice([1.0, 3.0]))  # a short one, where f and χ have their limits
            found = member(section, 355, lateral_by, interaction, gammas=GAMMAS, N=N,
                           y=line(My, -My / 3), z=line(Mz, Mz / 2), Ly=6, Lz=3, Lt=Lt, top=1.0,
                           free=free)
            for key in WHOLE:
                terms = en1993.explain(key, kind, found)
                if terms:
                    followed |= leads_to(terms, one(getattr(found, key)), given)
                else:  # a tube can't fail so
                    assert key in ("torsional", "lateral") and section.shape != "i"
                    assert one(getattr(found, key)) == 0
    assert {"N_{cr,y}", "λ̄_{z}", "N_{cr,T}", "λ̄_{T}", "λ̄_{LT}", "M_{b,Rd}", "N_{b,z,Rd}"} <= {
        symbol for symbol, _ in followed}
    assert (lateral_by == "rolled") == ("χ_{LT,mod}" in {symbol for symbol, _ in followed})


def test_a_slender_section_says_what_strength_it_is_taken_to_have():
    found = at(IPE_300, 355, N=-500)
    terms = {term.symbol: term for term in
             en1993.explain("compression", steel(IPE_300, 355), found)}
    assert terms["f_{y}"].value == pytest.approx(355e6 * one(found.least))
    assert 300e6 < terms["f_{y}"].value < 355e6 and "class 3" in terms["f_{y}"].formula
    strong = at(IPE_300, 355, N=500)
    assert [term.symbol for term in en1993.explain("tension", steel(IPE_300, 355), strong)] == [
        "N_{Ed}", "N_{pl,Rd}", UTILISATION]


@pytest.mark.parametrize("section, more", [
    (i(1000, 300, 6, 14, 0, made="welded"), ""), (box(600, 300, 7, made="welded"), "2 ")])
def test_a_web_that_buckles_in_shear_has_the_numbers_of_en_1993_1_5(section, more):
    kind, V = steel(section, 355), 300
    found = at(section, 355, Vz=V, N=-10, gamma_m0=1.0, gamma_m1=1.1)
    terms = {term.symbol: term for term in en1993.explain("shear_z", kind, found)}
    assert list(terms) == ["V_{z,Ed}", "h_{w}", "t_{w}", "ε", "λ̄_{w}", "χ_{w}", "V_{bw,z,Rd}",
                           UTILISATION]
    deep, thick, chi = (terms[symbol].value for symbol in ("h_{w}", "t_{w}", "χ_{w}"))
    assert terms["λ̄_{w}"].value == pytest.approx(deep / (86.4 * thick * (235 / 355)**0.5))
    assert chi == pytest.approx(0.83 / terms["λ̄_{w}"].value)
    carried = terms["V_{bw,z,Rd}"]
    assert carried.value == pytest.approx(
        (2 if more else 1) * chi * deep * thick * 355e6 / (3**0.5 * 1.1))
    assert carried.formula == more + ("χ_{w} h_{w} t_{w} f_{y} / (√3 γ_{M1}), EN 1993-1-5, 5.2")
    # Where the shear leaves less for the other forces, that is what it is compared with.
    most = 0.9 * carried.value / 1e3
    found = at(section, 355, Vz=most, My=20, N=-10, gamma_m0=1.0, gamma_m1=1.1)
    terms = {term.symbol: term for term in en1993.explain("combined", kind, found)}
    assert terms["ρ_{z}"].formula == "(2 V_{z,Ed} / V_{bw,z,Rd} - 1)², up to 1"
    assert terms["ρ_{z}"].value == pytest.approx(0.64)


def test_a_slender_web_in_shear_and_an_axial_force_have_the_numbers_of_en_1993_1_5():
    kind, V = steel(SLIM, 355), 0.8 * one(at(SLIM, 355, Vz=1).Vplz) / 1e3
    found = at(SLIM, 355, N=1500, Vz=V, My=2000)
    terms = {term.symbol: term for term in en1993.explain("combined", kind, found)}
    # Neither A_V nor n, by which 6.2.10 goes, has a part in it.
    assert list(terms) == [
        "N_{Ed}", "M_{y,Ed}", "M_{z,Ed}", "V_{z,Ed}", "V_{bw,z,Rd}", "ρ_{z}", "N_{pl,Rd}",
        "M_{pl,y,Rd}", "a_{0,y}", "M_{N0,y}", "A_{f,y}", "h_{f,y}", "M_{f,y}", "M_{N,y,Rd}",
        UTILISATION]
    assert terms["A_{f,y}"].value == pytest.approx(6e-3) and terms["h_{f,y}"].value == 0.98
    assert terms["M_{N,y,Rd}"].formula == "M_{N0,y} - ρ_{z} (M_{N0,y} - M_{f,y}), EN 1993-1-5, 7.1"
    # With a moment about z too, 6.41 goes by both, and its β by n.
    found = at(SLIM, 355, N=1500, Vz=V, My=1500, Mz=100)
    terms = {term.symbol: term for term in en1993.explain("combined", kind, found)}
    assert {"A_{V}", "n", "M_{N,y,Rd}", "M_{f,y}", "M_{N,z,Rd}", "β"} <= set(terms)
    assert terms[UTILISATION].formula.startswith("(M_{y,Ed} / M_{N,y,Rd})^{α} + ")


def test_a_slender_box_in_shear_has_them_about_either_axis():
    # The first is held in class 1 by a tension that leaves nothing of it pressed.
    for section, forces, axis in (
            (box(500, 500, 6, made="welded"), dict(N=1000, Vy=0.97, Mz=160), "z"),
            (SLIM_BOX, dict(N=300, Vz=0.9, My=900), "y")):
        kind = steel(section, 355)
        for name in {"Vy", "Vz"} & set(forces):
            forces[name] *= one(getattr(at(section, 355, **{name: 1}), f"Vpl{name[1]}")) / 1e3
        found = at(section, 355, **forces)
        followed = leads_to(en1993.explain("combined", kind, found), one(found.combined),
                            en1993.given(kind, Design("en-1993")))
        assert {f"M_{{N0,{axis}}}", f"M_{{f,{axis}}}"} <= {symbol for symbol, _ in followed}


def test_a_large_shear_in_the_flanges_too_takes_its_part_of_them_first():
    square, given = box(500, 500, 6, made="welded"), en1993.given(
        steel(box(500, 500, 6, made="welded"), 355), Design("en-1993"))
    most = one(at(square, 355, Vz=1).Vplz) / 1e3
    found = at(square, 355, N=1500, Vz=0.7 * most, Vy=0.6 * most, My=240)
    assert one(found.cls) == 1
    terms = en1993.explain("combined", steel(square, 355), found)
    leads_to(terms, one(found.combined), given)
    terms = {term.symbol: term for term in terms}
    assert terms["ρ_{z}"].value == pytest.approx(0.16)
    assert terms["ρ_{y}"].value == pytest.approx(0.04)
    assert terms["A_{V0,y}"].value == pytest.approx(0.5**2 - 0.488**2 - 0.04 * 2 * 0.488 * 0.006)
    assert terms["N_{V0,y,Rd}"].formula == "A_{V0,y} f_{y} / γ_{M0}"
    assert terms["M_{f,y}"].formula == (
        "((1 - ρ_{y}) A_{f,y} f_{y} / γ_{M0} - N_{Ed} / 2) h_{f,y}, at least 0")
    assert terms["M_{N,y,Rd}"].formula == "M_{N0,y} - ρ_{z} (M_{N0,y} - M_{f,y}), EN 1993-1-5, 7.1"


def test_a_slender_web_in_shear_has_them_in_class_3_too():
    """Where that leaves less of the moment than the stresses add up to."""
    deep = box(500, 100, 5)
    given, most = en1993.given(steel(deep, 355), Design("en-1993")), one(
        at(deep, 355, Vz=1).Vplz) / 1e3
    for part, last in ((0.9723, "M_{y,Ed} / M_{N,y,Rd}"), (0.9, "σ_{x,Ed} / f_{yd}")):
        found = at(deep, 355, N=325, Vz=part * most, My=36)
        assert one(found.cls) == 3
        terms = en1993.explain("combined", steel(deep, 355), found)
        leads_to(terms, one(found.combined), given)
        assert terms[-1].formula == last
        assert ("M_{f,y}" in {term.symbol for term in terms}) == (part > 0.95)


def test_a_cantilever_says_that_its_length_counts_twice_as_it_twists():
    found = member(IPE_500, 355, N=500, y=line(100, 0), Ly=6, Lz=6, Lt=3, free=True)
    terms = {term.symbol: term for term in
             en1993.explain("torsional", steel(IPE_500, 355), found)}
    assert terms["L_{T}"].value == 6
    assert terms["L_{T}"].formula == "twice its length, as one end is free"


@pytest.mark.parametrize("length, formula", [
    (5, "1 as λ̄_{LT} is no more than 0.4, 6.3.2.2(4)"), (12, "6.56 with α_{LT} = 0.76")])
def test_a_box_that_hardly_turns_over_says_so(length, formula):
    """By 6.56 the first would lose a seventh of its strength."""
    deep = box(400, 100, 8)
    kind = steel(deep, 355)
    critical = math.pi / length * one(kind.E * kind.Iz * kind.G * kind.It)**0.5
    slender = (one(kind.Wpl_y) * 355e6 / critical)**0.5
    phi = 0.5 * (1 + 0.76 * (slender - 0.2) + slender**2)
    chi = 1 / (phi + (phi**2 - slender**2)**0.5)
    assert chi < 0.86 and (slender <= 0.4) == (length == 5)
    found = member(deep, 355, y=line(100, 100), Ly=length, Lz=length, Lt=length)
    terms = {term.symbol: term for term in en1993.explain("lateral", kind, found)}
    assert terms["λ̄_{LT}"].value == pytest.approx(slender, rel=1e-3)
    assert terms["χ_{LT}"].formula == formula
    assert terms["χ_{LT}"].value == pytest.approx(1 if length == 5 else chi, rel=1e-3)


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
