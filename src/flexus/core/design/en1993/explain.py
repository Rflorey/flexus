"""The numbers behind each check to EN 1993-1-1, with the formulas that give them, as Terms for a
page or a report to list.

A symbol's subscript is in braces, "N_{Ed}", as flexus.app.sectioncalc.runs reads it. The y axis
is the one that the section is the stronger about, as in the code. For a box that is wider than
it is deep, that is its own z, and ``turned`` changes the letters back.
"""

from __future__ import annotations

import re

import numpy as np

from ..checks import Term
from .section import I, TUBE

__all__ = ["UTILISATION", "explain", "given"]

#: The symbol of the last Term of a check.
UTILISATION = "Utilisation"


def explain(key, steel, found, turned=False):
    """The Terms of the check ``key`` of a member of ``steel`` (a Steel of one), from what it was
    ``found`` to be: what sections() gives at one place in one combination, or what members()
    gives in one combination. The first are what is asked of the member and the last, called
    UTILISATION, is how much that is of what the member carries. There are none for a check
    that isn't made of such a member."""
    terms = _TERMS[key](_Numbers(found), steel)
    return [term._replace(symbol=_swapped(term.symbol), formula=_swapped(term.formula))
            for term in terms] if turned else terms


def given(steel, design, turned=False):
    """The Terms that the formulas of the checks start from, those that no check lists itself: the
    strength and the stiffness of the ``steel`` (a Steel of one) of a member, the partial factors
    of the project's ``design``, and the properties of the section."""
    terms = [Term("f_{y}", _first(steel.fy), "stress"), Term("E", _first(steel.E), "modulus"),
             Term("γ_{M0}", design.gamma_m0), Term("γ_{M1}", design.gamma_m1),
             Term("A", _first(steel.A), "area"), Term("I_{y}", _first(steel.Iy), "inertia"),
             Term("I_{z}", _first(steel.Iz), "inertia")]
    if steel.kind != TUBE:  # a round tube doesn't twist as it buckles
        terms += [Term("G", _first(steel.G), "modulus", "E / (2 (1 + ν))"),
                  Term("I_{t}", _first(steel.It), "inertia")]
    if steel.kind == I:
        polar = (_first(steel.Iy) + _first(steel.Iz)) / _first(steel.A)
        terms += [Term("I_{w}", _first(steel.Iw), "warping"),
                  Term("i_{0}", polar**0.5, "dim", "√((I_{y} + I_{z}) / A)")]
    return [term._replace(symbol=_swapped(term.symbol)) for term in terms] if turned else terms


#: A subscript, but for that of f_{y}, whose y is no axis.
_SUBSCRIPT = re.compile(r"(?<!f_)\{[^}]*\}")
_OTHER = str.maketrans("yz", "zy")


def _swapped(text):
    """``text`` with the letters y and z of its subscripts changed for each other."""
    return _SUBSCRIPT.sub(lambda found: found.group().translate(_OTHER), text)


class _Numbers:
    """The numbers of a namespace whose arrays have a single value, as floats."""

    def __init__(self, found):
        self._found = found

    def __getattr__(self, name):
        found = self._found
        value = getattr(found, name) if hasattr(found, name) else getattr(found.actions, name)
        return float(np.ravel(value)[0])


def _first(array):
    return float(np.ravel(array)[0])


def _of(asked, carried):
    """The last Term of a check of one force: ``asked``, a Term, over ``carried``, another."""
    value = asked.value / carried.value if asked.value > 0 else 0.0
    return Term(UTILISATION, value, "", f"{asked.symbol} / {carried.symbol}")


def _strength(r, steel):
    """f_{y}, if the section is of class 4 and it is less than the steel's (section.lowered)."""
    return [Term("f_{y}", _first(steel.fy) * r.least, "stress",
                 "lowered to that at which the section is of class 3")] if r.least < 1 else []


def _tension(r, steel):
    asked = Term("N_{Ed}", max(r.N, 0.0), "force")
    carried = Term("N_{pl,Rd}", r.Npl, "force", "A f_{y} / γ_{M0}")
    return [asked, carried, _of(asked, carried)]


def _compression(r, steel):
    asked = Term("N_{Ed}", max(-r.N, 0.0), "force")
    carried = Term("N_{c,Rd}", r.Nc, "force", "A f_{y} / γ_{M0}")
    return [asked, *_strength(r, steel), carried, _of(asked, carried)]


def _bending(axis):
    def terms(r, steel):
        kind = "pl" if r.cls <= 2 else "el"
        # A round tube's moments are taken together, and both its axes are the same.
        whose = "" if steel.kind == TUBE else f"{axis},"
        W = f"W_{{{kind}{',' + axis if whose else ''}}}"
        asked = Term(f"M_{{{whose}Ed}}", getattr(r, f"M{axis}"), "moment",
                     "" if whose else "√(M_{y,Ed}² + M_{z,Ed}²)")
        carried = Term(f"M_{{c,{whose}Rd}}", getattr(r, f"Mc{axis}"), "moment",
                       f"{W} f_{{y}} / γ_{{M0}}")
        return [asked, *_strength(r, steel),
                Term(W, _first(getattr(steel, f"W{kind}_{axis}")), "section_modulus"), carried,
                _of(asked, carried)]
    return terms


def _shear(axis):
    def terms(r, steel):
        whose = "" if steel.kind == TUBE else f"{axis},"
        area = f"A_{{v,{whose[:-1]}}}" if whose else "A_{v}"
        most = getattr(r, f"Vpl{axis}")
        plain = _first(getattr(steel, f"Av{axis}")) * r.strength / 3**0.5
        slender = [] if most >= plain * (1 - 1e-9) else [
            Term("f_{y}", most / plain * _first(steel.fy), "stress",
                 "lowered to that at which h_{w} / t_{w} is 72 ε")]
        asked = Term(f"V_{{{whose}Ed}}", getattr(r, f"V{axis}"), "force",
                     "" if whose else "√(V_{y,Ed}² + V_{z,Ed}²)")
        carried = Term(f"V_{{pl,{whose}Rd}}", most, "force", f"{area} f_{{y}} / (√3 γ_{{M0}})")
        return [asked, *slender, Term(area, _first(getattr(steel, f"Av{axis}")), "area"), carried,
                _of(asked, carried)]
    return terms


def _combined(r, steel):
    tube = steel.kind == TUBE
    y, z = ("", "") if tube else ("y,", "z,")
    terms = [Term("N_{Ed}", abs(r.N), "force"), Term(f"M_{{{y}Ed}}", r.My, "moment")]
    if not tube:
        terms.append(Term("M_{z,Ed}", r.Mz, "moment"))
    # The shears take ρ off the strength of the parts that carry them (6.2.10).
    sheared = r.rho_z > 0 or r.rho_y > 0
    for axis, whose in ((z, "z"), (y, "y")):
        shear, rho = getattr(r, f"V{whose}"), getattr(r, f"rho_{whose}")
        if sheared and shear > 0:
            terms.append(Term(f"V_{{{axis}Ed}}", shear, "force"))
        if rho > 0:
            terms.append(Term("ρ" if tube else f"ρ_{{{whose}}}", rho, "",
                              f"(2 V_{{{axis}Ed}} / V_{{pl,{axis}Rd}} - 1)²"))
    if r.sum <= r.combined:
        return terms + _added_up(r, tube, sheared)
    if r.cls > 2:
        return terms + _stresses(r, tube, sheared)
    N = "N_{V,Rd}" if sheared else "N_{pl,Rd}"
    terms += [Term(N, r.AV * r.strength, "force"), Term("n", r.n, "", f"N_{{Ed}} / {N}")]
    left = [Term(f"M_{{N,{y}Rd}}", r.MNy, "moment",
                 f"M_{{{'V' if sheared else 'pl'},Rd}} (1 - n^{{1.7}})" if tube else "")]
    if not tube:
        left.append(Term("M_{N,z,Rd}", r.MNz, "moment"))
    parts = [(r.one_y, f"M_{{{y}Ed}} / M_{{N,{y}Rd}}", left[:1])]
    if not tube:
        parts += [(r.one_z, "M_{z,Ed} / M_{N,z,Rd}", left[1:]),
                  (r.both, "(M_{y,Ed} / M_{N,y,Rd})^{α} + (M_{z,Ed} / M_{N,z,Rd})^{β}",
                   [*left, Term("α", r.alpha), Term("β", r.beta)])]
    parts.append((r.n if sheared else 0.0, "n", []))
    value, formula, more = max(parts, key=lambda part: part[0])
    return [*terms, *more, Term(UTILISATION, value, "", formula)]


def _added_up(r, tube, sheared):
    """The last of the Terms where each force is taken as a part of what the section carries of it
    alone, and these are added up (6.2.1(7))."""
    axial = (("N_{Ed}", "N_{pl,Rd}", r.Npl, "force") if r.N > 0 else
             ("N_{Ed}", "N_{c,Rd}", r.Nc, "force"))
    if tube:
        each = [axial, ("M_{Ed}", "M_{c,Rd}", r.Mcy, "moment")]
        shears = [("V_{Ed}", "V_{pl,Rd}", r.Vplz, "force")]
    else:
        each = [axial, ("M_{y,Ed}", "M_{c,y,Rd}", r.Mcy, "moment"),
                ("M_{z,Ed}", "M_{c,z,Rd}", r.Mcz, "moment")]
        shears = [("V_{z,Ed}", "V_{pl,z,Rd}", r.Vplz, "force") if r.Vz > 0 else None,
                  ("V_{y,Ed}", "V_{pl,y,Rd}", r.Vply, "force") if r.Vy > 0 else None]
    each += filter(None, shears) if sheared else []
    return [*(Term(carried, value, quantity) for _, carried, value, quantity in each),
            Term(UTILISATION, r.sum, "", " + ".join(f"{asked} / {carried}"
                                                    for asked, carried, _, _ in each))]


def _stresses(r, tube, sheared):
    """The last of the Terms of 6.2.9.2, for a section of class 3 or 4: the stresses, added up."""
    V = "V," if sheared else ""
    total = f"N_{{Ed}} / A{'_{V}' if sheared else ''} + M_{{{'' if tube else 'y,'}Ed}} / " \
            f"W_{{{V}el{'' if tube else ',y'}}}" + ("" if tube else
                                                   f" + M_{{z,Ed}} / W_{{{V}el,z}}")
    stress = r.total * r.strength
    lowered = r.combined > r.total * (1 + 1e-9)
    return [Term("σ_{x,Ed}", stress, "stress", total),
            Term("f_{yd}", stress / r.combined if lowered else r.strength, "stress",
                 "f_{y} / γ_{M0}" + (", f_{y} lowered to that at which the section is of class 3"
                                     if lowered else "")),
            Term(UTILISATION, r.combined, "", "σ_{x,Ed} / f_{yd}")]


def _buckling(axis):
    def terms(r, steel):
        place = "yz".index(axis)
        letter = "" if r.least < 1 else f", curve {steel.curves[0][place]}"
        asked = Term("N_{Ed}", getattr(r, f"N{axis}"), "force")
        carried = Term(f"N_{{b,{axis},Rd}}", getattr(r, f"Nb{axis}"), "force",
                       f"χ_{{{axis}}} A f_{{y}} / γ_{{M1}}")
        return [asked, *_strength(r, steel),
                Term(f"L_{{cr,{axis}}}", getattr(r, f"L{axis}"), "length"),
                Term(f"N_{{cr,{axis}}}", getattr(r, f"Ncr{axis}"), "force",
                     f"π² E I_{{{axis}}} / L_{{cr,{axis}}}²"),
                Term(f"λ̄_{{{axis}}}", getattr(r, f"slender_{axis}"), "",
                     f"√(A f_{{y}} / N_{{cr,{axis}}})"),
                Term(f"χ_{{{axis}}}", getattr(r, f"chi_{axis}"), "",
                     f"6.49 with α = {getattr(r, f'alpha_{axis}'):g}{letter}"),
                carried, _of(asked, carried)]
    return terms


def _torsional(r, steel):
    if steel.kind != I:
        return []
    asked = Term("N_{Ed}", r.Nz, "force")
    carried = Term("N_{b,T,Rd}", r.NbT, "force", "χ_{T} A f_{y} / γ_{M1}")
    return [asked, *_strength(r, steel), Term("L_{T}", r.Lt, "length"),
            Term("N_{cr,T}", r.NcrT, "force", "(G I_{t} + π² E I_{w} / L_{T}²) / i_{0}²"),
            Term("λ̄_{T}", r.slender_t, "", "√(A f_{y} / N_{cr,T})"),
            Term("χ_{T}", r.chi_t, "", f"6.49 with α = {r.alpha_z:g}"), carried,
            _of(asked, carried)]


def _lateral(r, steel):
    if not (r.Lt > 0 and r.turns):
        return []
    W, chi = "W_{pl,y}" if r.cls <= 2 else "W_{el,y}", "χ_{LT,mod}" if r.rolled else "χ_{LT}"
    asked = Term("M_{y,Ed}", r.Mlt, "moment")
    carried = Term("M_{b,Rd}", r.MbRd, "moment", f"{chi} {W} f_{{y}} / γ_{{M1}}")
    terms = [asked, *_strength(r, steel), Term("L_{LT}", r.Lt, "length"), Term("C_{1}", r.C1),
             Term("M_{cr}", r.Mcr, "moment"),
             Term("λ̄_{LT}", r.slender_lt, "", f"√({W} f_{{y}} / M_{{cr}})")]
    if r.rolled:
        terms += [Term("χ_{LT}", r.chi_table, "",
                       f"6.57 with α_{{LT}} = {_first(steel.alpha_ltr):g}"),
                  Term("k_{c}", r.kc),
                  Term("f", r.f, "", "1 - 0.5 (1 - k_{c}) (1 - 2 (λ̄_{LT} - 0.8)²)"),
                  Term("χ_{LT,mod}", r.chi_lt, "", "χ_{LT} / f")]
    else:
        terms.append(Term("χ_{LT}", r.chi_lt, "",
                          f"6.56 with α_{{LT}} = {_first(steel.alpha_lt):g}"))
    return [*terms, carried, _of(asked, carried)]


def _both(axis):
    def terms(r, steel):
        run = 1 + "yz".index(axis)
        return [Term("N_{Ed}", getattr(r, f"N{axis}"), "force"),
                Term("M_{y,Ed}", getattr(r, f"My{run}"), "moment"),
                Term("M_{z,Ed}", getattr(r, f"Mz{run}"), "moment"),
                Term(f"N_{{b,{axis},Rd}}", getattr(r, f"Nb{axis}"), "force"),
                Term("M_{b,Rd}", r.MbRd, "moment"),
                Term("M_{z,Rd}", r.MzRd, "moment"),
                Term("C_{my}", r.Cmy), Term("C_{mz}", r.Cmz), Term("C_{mLT}", r.CmLT),
                Term(f"k_{{{axis}y}}", getattr(r, f"k{axis}y")),
                Term(f"k_{{{axis}z}}", getattr(r, f"k{axis}z")),
                Term(UTILISATION, getattr(r, f"both_{axis}"), "",
                     f"N_{{Ed}} / N_{{b,{axis},Rd}} + k_{{{axis}y}} M_{{y,Ed}} / M_{{b,Rd}} + "
                     f"k_{{{axis}z}} M_{{z,Ed}} / M_{{z,Rd}}")]
    return terms


_TERMS = {"tension": _tension, "compression": _compression, "bending_y": _bending("y"),
          "bending_z": _bending("z"), "shear_z": _shear("z"), "shear_y": _shear("y"),
          "combined": _combined, "buckling_y": _buckling("y"), "buckling_z": _buckling("z"),
          "torsional": _torsional, "lateral": _lateral, "both_y": _both("y"),
          "both_z": _both("z")}
