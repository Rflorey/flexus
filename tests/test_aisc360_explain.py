"""The numbers behind each check (flexus.core.design.aisc360.explain): that they lead to its ratio,
whatever decides it, and that each formula can be followed from the numbers above it."""

import math

import numpy as np
import pytest
from aisc_books import (
    ASD,
    FT,
    IN,
    KIP,
    KIP_FT,
    KSI,
    LRFD,
    at,
    box,
    member,
    plates,
    rounded,
    steel,
    tube,
    w,
)
from calculations import leads_to, worked_out
from steel_books import acting, line, one

from flexus.core.design import aisc360
from flexus.core.design.checks import UTILISATION

#: Sections that fail in every way that there is one for, with Fy = 50 ksi.
SECTIONS = {
    "compact": w("W18x50"), "noncompact flange": w("W14x90"), "slender web": w("W16x31"),
    "slim plates": plates(20, 14, 0.375, 0.375), "slimmer plates": plates(20, 24, 0.375, 0.375),
    "slimmest plates": plates(20, 30, 0.375, 0.375),
    "F4": plates(50, 14, 0.4, 1.0), "F4, F3.2(a)": plates(50, 18, 0.4, 0.75),
    "F4, F3.2(b)": plates(50, 22, 0.4, 0.5), "F5": plates(60, 16, 0.375, 1.0),
    "F5, noncompact": plates(60, 20, 0.375, 0.75), "F5, slender": plates(60, 24, 0.375, 0.5),
    "box": box(8, 6, 0.349), "box, noncompact": box(8, 8, 0.25), "box, slender": box(8, 8, 0.174),
    "box, web": box(20, 6, 0.291), "box, on its side": box(6, 10, 0.174),
    "box, corners typed": rounded(20, 9, 0.174, 0.6, 0.426),
    "welded box": box(24, 12, 0.375, made="welded"),
    "welded box, web": box(48, 8, 0.3, made="welded"),
    "welded box, web and flange": box(48, 12.6, 0.3, made="welded"),
    "welded box, slender": box(60, 40, 0.375, made="welded"),
    "welded box, thicker": box(50, 40, 0.6, made="welded"),
    "tube": tube(8.625, 0.465), "tube, noncompact": tube(12.75, 0.233),
    "tube, slender": tube(40, 0.2), "tube, too thin": tube(60, 0.2),
    "F5, narrow flanges": plates(60, 8, 0.375, 0.25)}
WHOLE = [check.key for check in aisc360.CHECKS if check.whole]
PLACE = [check.key for check in aisc360.CHECKS if not check.whole]


BOTH = pytest.mark.parametrize("design", [LRFD, ASD], ids=["LRFD", "ASD"])


def ways(followed, symbol):
    """The formulas there were for a ``symbol``, those of one subscript or axis like another's."""
    return {formula for its, formula in followed if its == symbol}


@BOTH
def test_the_numbers_of_a_section_lead_to_each_ratio(design):
    rng = np.random.default_rng(31)
    followed = {key: set() for key in PLACE}
    for section in SECTIONS.values():
        whole = at(section, 50, design)
        most = [one(getattr(whole, its)) / unit for its, unit in (
            ("Pct", KIP), ("Vcx", KIP), ("Vcy", KIP), ("Mcx", KIP_FT), ("Mcy", KIP_FT))]
        for fu in (65, 65, 55, 65):  # one of a steel that breaks before it yields all over
            N, Vx, Vy, Mx, My = (float(v) for v in
                                 rng.normal(size=5) * rng.choice([0, 0.3, 1.0], 5) * most)
            kind, found = steel(section, 50, fu), at(section, 50, design, N, Vx, Vy, Mx, My, fu=fu)
            given = aisc360.given(kind, design)
            for key in PLACE:
                terms = aisc360.explain(key, kind, found)
                if section.shape == "pipe" and key in ("bending_weak", "shear_weak"):
                    assert not terms and one(getattr(found, key)) == 0  # they are with the others
                    continue
                followed[key] |= leads_to(terms, one(getattr(found, key)), given)
    assert ways(followed["tension"], "P_{n}") == {
        "F_{y} A_{g}", "F_{u} A_{g}, as Flexus knows of no holes"}
    # Every way there is to fail in bending has come up: F2 to F5, F7 and F8.
    falls = "{0} - ({0} - {1}) (λ_{{f}} - λ_{{pf}}) / (λ_{{rf}} - λ_{{pf}})"
    box = falls.format("M_{p}", "F_{y} S_{x}")
    assert ways(followed["bending_strong"], "M_{n}") == {
        "M_{p}", falls.format("M_{p}", "0.7 F_{y} S_{x}"),
        "0.9 E k_{c} S_{x} / λ_{f}², up to M_{p}",
        "R_{pc} M_{yc}", falls.format("R_{pc} M_{yc}", "0.7 M_{yc}"),
        "0.9 E k_{c} S_{x} / λ_{f}², up to R_{pc} M_{yc}",
        "R_{pg} M_{yc}", falls.format("R_{pg} M_{yc}", "0.7 R_{pg} M_{yc}"),
        "0.9 E k_{c} S_{x} R_{pg} / λ_{f}², up to R_{pg} M_{yc}",
        box, box.replace("f}", "w}"), "F_{y} S_{e}", "R_{pg} F_{y} S_{x}", "R_{pg} F_{y} S_{e}",
        "3.6 R_{pg} E S_{x} / λ_{f}²",
        "(0.021 E / λ + F_{y}) S_{x}, up to M_{p}", "0.33 E / λ S_{x}, up to M_{p}"}
    # The web may count as no more than 10 times as large as a flange there, but not in r_t.
    assert ways(followed["bending_strong"], "a") == {"a_{w}, up to 10"}
    assert ways(followed["bending_weak"], "M_{n}") >= {
        "M_{p}", falls.format("M_{p}", "0.7 F_{y} S_{y}"), "0.70 E S_{y} / λ_{f}², up to M_{p}",
        falls.format("M_{p}", "F_{y} S_{y}"), "F_{y} S_{e}"}
    assert ways(followed["shear_strong"], "h") == {"H - 3 t", "H - 2 t", "H - 2 t - 2 r_{i}"}
    assert ways(followed["shear_weak"], "b") == {"B - 3 t", "B - 2 t", "B - 2 t - 2 r_{i}"}
    assert ways(followed["shear_strong"], "C_{v1}") == {"1.10 √(5.34 E / F_{y}) / (h / t_{w})"}
    assert ways(followed["shear_strong"], "C_{v2}") == {
        "1.10 √(5 E / F_{y}) / (h / t)", "1.51 (5 E / F_{y}) / (h / t)²"}
    assert ways(followed["shear_strong"], "V_{n}") == {
        "0.6 F_{y} A_{w}", "0.6 F_{y} A_{w} C_{v1}", "0.6 F_{y} A_{w} C_{v2}", "F_{cr} A_{g} / 2"}
    assert ways(followed["shear_weak"], "C_{v2}") == {
        "1.10 √(1.2 E / F_{y}) / (b_{f} / (2 t_{f}))",
        "1.51 (1.2 E / F_{y}) / (b_{f} / (2 t_{f}))²",
        "1.10 √(5 E / F_{y}) / (b / t)", "1.51 (5 E / F_{y}) / (b / t)²"}


@BOTH
def test_the_numbers_of_a_member_lead_to_each_ratio(design):
    rng = np.random.default_rng(32)
    followed = {key: set() for key in WHOLE}
    for section in SECTIONS.values():
        kind, whole = steel(section, 50, 65), at(section, 50, design)
        given = aisc360.given(kind, design)
        most = [one(getattr(whole, its)) / unit for its, unit in (
            ("Pct", KIP), ("Mcx", KIP_FT), ("Mcy", KIP_FT))]
        for turn in range(8):
            N, Mx, My = (float(v) for v in rng.choice([0, 0.1, 0.5], 3) * most)
            N = -N if turn % 4 == 3 else N  # a tension now and then
            # From a stub to a length over which it buckles while it is elastic.
            Lx, Ly, Lb = (float(v) for v in rng.choice([0, 3, 15, 60], 3))
            found = member(section, 50, design, N, line(Mx, -Mx / 3), line(My, My / 2),
                           Lx=Lx, Ly=Ly, Lb=Lb, free=turn % 5 == 4, fu=65)
            # What acts and what is carried are told apart by their names.
            assert not set(vars(found)) & set(vars(found.actions))
            for key in WHOLE:
                terms = aisc360.explain(key, kind, found)
                if terms:
                    followed[key] |= leads_to(terms, one(getattr(found, key)), given)
                else:  # it can't fail so
                    assert key in ("torsional", "lateral") and one(getattr(found, key)) == 0
    columns = {"0.658^(F_{y} / F_{e}) F_{y}", "0.877 F_{e}"}
    for key in ("compression_strong", "compression_weak"):
        assert ways(followed[key], "F_{n}") == columns | {"F_{y}"}
    assert ways(followed["torsional"], "F_{n}") == columns
    areas = {formula for _, those in followed.items() for formula in ways(those, "A_{e}")}
    assert {"(0.038 E / (F_{y} D / t) + 2 / 3) A_{g}", "A_{g} - (h - h_{e}) t_{w}",
            "A_{g} - 4 (b - b_{e}) t_{f} - (h - h_{e}) t_{w}", "A_{g} - 2 (h - h_{e}) t",
            "A_{g} - 2 (b - b_{e}) t - 2 (h - h_{e}) t"} <= areas
    falls = "C_{{b}} ({0} - ({0} - {1}) (L_{{b}} - L_{{p}}) / (L_{{r}} - L_{{p}})), up to {0}"
    assert ways(followed["lateral"], "M_{n}") >= {
        falls.format("M_{p}", "0.7 F_{y} S_{x}"), falls.format("R_{pc} M_{yc}", "0.7 M_{yc}"),
        falls.format("R_{pg} M_{yc}", "0.7 R_{pg} M_{yc}"), "F_{cr} S_{x}, up to M_{p}",
        "F_{cr} S_{x}, up to R_{pc} M_{yc}", "R_{pg} F_{cr} S_{x}, up to R_{pg} M_{yc}"}
    both = {f"{formula}{bent}" for formula in ("P_{r} / P_{c} + 8/9 ", "P_{r} / (2 P_{c}) + ")
            for bent in ("M_{rx} / M_{cx}", "M_{ry} / M_{cy}",
                         "√((M_{rx} / M_{cx})² + (M_{ry} / M_{cy})²)")}
    assert ways(followed["combined"], UTILISATION) >= both | {
        "P_{r} / P_{c} + 8/9 (M_{rx} / M_{cx} + M_{ry} / M_{cy})",
        "P_{r} / (2 P_{c}) + M_{rx} / M_{cx} + M_{ry} / M_{cy}", "P_{r} / P_{c}",
        "M_{rx} / M_{cx}", "M_{rx} / M_{cx} + M_{ry} / M_{cy}"}
    assert any("τ_{bx}" in formula for formula in ways(followed["combined"], "P_{e1x}"))


@BOTH
def test_the_factors_say_which_method_they_are_of(design):
    found = member(w("W14x90"), 50, design, 200, x=line(100, 50), Lx=15, Ly=15, Lb=15)
    kind = steel(w("W14x90"), 50)
    terms = {term.symbol: term for term in aisc360.explain("compression_weak", kind, found)}
    if design is LRFD:
        assert terms["φ_{c}"].value == 0.9 and terms["P_{c}"].formula == "φ_{c} P_{n}"
    else:
        assert terms["Ω_{c}"].value == 1.67 and terms["P_{c}"].formula == "P_{n} / Ω_{c}"
    terms = {term.symbol: term for term in aisc360.explain("combined", kind, found)}
    more = "" if design is LRFD else "1.6 "
    assert terms["B_{1x}"].formula == f"C_{{mx}} / (1 - {more}P_{{r}} / P_{{e1x}}), at least 1"


def test_the_two_axes_can_have_compressions_of_their_own():
    """A length that buckles about x may go through other members, with another compression."""
    acts = acting(w("W14x90"), 500, line(100, 100), line(20, 20), Ly=6, Lz=3)
    acts.N[:, 0] *= 1.5
    found = aisc360.members(steel(w("W14x90"), 50), acts, LRFD)
    assert one(found.mode) in (0, 1)
    terms = aisc360.explain("combined", steel(w("W14x90"), 50), found)
    leads_to(terms, one(found.combined), aisc360.given(steel(w("W14x90"), 50), LRFD))
    symbols = [term.symbol for term in terms]
    assert ("P_{ry}" if one(found.mode) == 0 else "P_{rx}") in symbols


@pytest.mark.parametrize("section, formula", [
    (box(6, 2.5, 1.0), "B - 3 t, at least 0"),
    (rounded(4, 4, 0.5, 2, 1.5), "B - 2 t - 2 r_{i}")], ids=["thick walls", "all corners"])
def test_a_wall_that_carries_no_shear_has_numbers_too(section, formula):
    found = at(section, 50, Vy=1)
    terms = {term.symbol: term for term in aisc360.explain("shear_weak", steel(section, 50), found)}
    its = {name: terms[name].value / IN for name in ("B", "t", "r_{i}") if name in terms}
    assert terms["b"].formula == formula and terms["b"].value == 0
    assert worked_out(formula, its) == pytest.approx(0, abs=1e-12)
    assert terms["V_{c}"].value == 0 and terms[UTILISATION].value == math.inf


def test_one_with_a_free_end_twists_as_one_twice_as_long():
    found = member(w("W14x90"), 50, LRFD, 100, x=line(50, 0), Lx=10, Ly=10, Lb=10, free=True)
    terms = {term.symbol: term for term in
             aisc360.explain("torsional", steel(w("W14x90"), 50), found)}
    assert terms["L_{cz}"].value == pytest.approx(20 * FT)
    assert terms["L_{cz}"].formula == "twice its length, as one end is free"


def test_what_is_given_says_that_a_thin_tube_counts_as_weaker():
    given = {term.symbol: term for term in aisc360.given(steel(tube(60, 0.2), 50), LRFD)}
    assert given["F_{y}"].value < 50 * KSI and "0.45 E t / D" in given["F_{y}"].formula
    assert "G" not in given and "C_{w}" not in given
    given = {term.symbol: term for term in aisc360.given(steel(w("W14x90"), 50), LRFD)}
    assert "F_{u}" not in given and given["C_{w}"].quantity == "warping"
    assert not given["F_{y}"].formula
