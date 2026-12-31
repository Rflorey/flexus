"""The numbers behind each check to EN 1993-1-1, with the formulas that give them, as Terms for a
page or a report to list.

A symbol's subscript is in braces, "N_{Ed}", as flexus.app.sectioncalc.runs reads it. The y axis
is the one that the section is the stronger about, as in the code. For a box that is wider than
it is deep, that is its own z, and ``turned`` changes the letters back.

A person can follow a formula by hand: the numbers in it are above it, or among those of given().
"""

from __future__ import annotations

import re

import numpy as np

from ..checks import Term
from .member import PLATEAU
from .section import BOX, I, TUBE

__all__ = ["UTILISATION", "explain", "given"]

#: The symbol of the last Term of a check.
UTILISATION = "Utilisation"


def explain(key, steel, found, turned=False):
    """The Terms of the check ``key`` of a member of ``steel`` (a Steel of one), from what it was
    ``found`` to be: what sections() gives at one place in one combination, or what members()
    gives in one combination. The first are what is asked of the member and the last, called
    UTILISATION, is how much that is of what the member carries. There are none for a check
    that isn't made of such a member."""
    if key in _BUCKLES:
        found = found.about_y if key.endswith("_y") else found.about_z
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
        nu = _first(steel.E) / (2 * _first(steel.G)) - 1
        terms += [Term("G", _first(steel.G), "modulus", f"E / (2 (1 + ν)), ν = {nu:.4g}"),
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


def _strength(r, steel, axis=""):
    """f_{y}, if the section is of class 4 and it is less than the steel's: for the axial force
    (section.lowered), or for the moment about ``axis`` (section.lowered_alone). In a length that
    buckles it is less for a round tube alone."""
    least = getattr(r, f"least_{axis}") if axis else r.least
    if least >= 1:
        return []
    alone = " by this moment alone" if least > r.least else ""
    return [Term("f_{y}", _first(steel.fy) * least, "stress",
                 f"lowered to that at which the section is of class 3{alone}")]


def _area(r, steel):
    """The symbol of the area that a compression acts on in a length that buckles, and the Terms
    that lead to it: only some of the section's in class 4 (section.effective)."""
    if r.cls < 4 or steel.kind == TUBE:
        return "A", []
    terms, area = [Term("ε", _first(steel.eps), "", "√(235 MPa / f_{y})")], "A"
    parts = [("w", steel.web, steel.tw, r.rho_web, "4", "0.22", "2 "),
             ("f", steel.flange, steel.tf, r.rho_flange, "4", "0.22", "2 ")]
    if steel.kind == I:
        parts = [(*parts[0][:-1], ""), (*parts[1][:-3], "0.43", "0.188", "4 ")]
    elif _first(steel.turned):  # what is called its web here are its own flanges
        parts = [(its, *part[1:]) for its, part in zip("fw", parts, strict=True)]
    for name, wide, thick, part, k, less, times in parts:
        if part == 1:
            continue
        c, t = f"c_{{{name}}}", f"t_{{{name}}}"
        slim, rho = f"λ̄_{{p,{name}}}", f"ρ_{{{name}}}"
        slender = _first(wide) / (28.4 * _first(steel.eps) * float(k)**0.5 * _first(thick))
        terms += [Term(c, _first(wide), "dim"), Term(t, _first(thick), "dim"),
                  Term(slim, slender, "", f"{c} / (28.4 ε √{k} {t})"),
                  Term(rho, part, "", f"({slim} - {less}) / {slim}², EN 1993-1-5, 4.4")]
        area += f" - {times}(1 - {rho}) {c} {t}"
    return "A_{eff}", [*terms, Term("A_{eff}", r.A, "area", area)]


def _tension(r, steel):
    asked = Term("N_{Ed}", max(r.N, 0.0), "force")
    carried = Term("N_{pl,Rd}", r.Npl, "force", "A f_{y} / γ_{M0}")
    return [asked, carried, _of(asked, carried)]


def _compression(r, steel):
    asked = Term("N_{Ed}", max(-r.N, 0.0), "force")
    carried = Term("N_{c,Rd}", r.Nc, "force", "A f_{y} / γ_{M0}")
    return [asked, *_strength(r, steel), carried, _of(asked, carried)]


def _acting(r, steel, what, axis, quantity):
    """The Terms of the shear or the moment (``what``, "V" or "M") along or about ``axis``: the
    two of a round tube, which are taken together, and what they come to, or just the one."""
    if steel.kind != TUBE:
        return [Term(f"{what}_{{{axis},Ed}}", getattr(r, what + axis), quantity)]
    return [*(Term(f"{what}_{{{its},Ed}}", getattr(r, f"each_{what}{its}"), quantity)
              for its in "yz"),
            Term(f"{what}_{{Ed}}", getattr(r, what + ("y" if what == "M" else "z")), quantity,
                 f"√({what}_{{y,Ed}}² + {what}_{{z,Ed}}²)")]


def _bending(axis):
    def terms(r, steel):
        whose = "" if steel.kind == TUBE else f"{axis},"
        if axis == "z" and not whose:
            return []  # a round tube's is with the other
        kind = "pl" if r.cls <= 2 else "el"
        W = f"W_{{{kind}{',' + axis if whose else ''}}}"
        asks = _acting(r, steel, "M", axis, "moment")
        carried = Term(f"M_{{c,{whose}Rd}}", getattr(r, f"Mc{axis}"), "moment",
                       f"{W} f_{{y}} / γ_{{M0}}")
        return [*asks, *_strength(r, steel, axis),
                Term(W, _first(getattr(steel, f"W{kind}_{axis}")), "section_modulus"), carried,
                _of(asks[-1], carried)]
    return terms


def _shear(axis):
    def terms(r, steel):
        if axis == "y" and steel.kind == TUBE:
            return []  # it is with the other
        asks = _acting(r, steel, "V", axis, "force")
        carried = _carried(r, steel, axis)
        return [*asks, *carried, _of(asks[-1], carried[-1])]
    return terms


def _carried(r, steel, axis):
    """The Terms that lead to what the section carries of a shear along ``axis``, the last."""
    whose = "" if steel.kind == TUBE else f"{axis},"
    most, chi = getattr(r, f"Vpl{axis}"), getattr(r, f"chi_w{axis}")
    if chi == 1:
        area = f"A_{{v,{axis}}}" if whose else "A_{v}"
        return [Term(area, _first(getattr(steel, f"Av{axis}")), "area"),
                Term(f"V_{{pl,{whose}Rd}}", most, "force", f"{area} f_{{y}} / (√3 γ_{{M0}})")]
    # The web buckles before it yields: EN 1993-1-5, 5.2 and 5.3.
    deep, thick = ("hw", "tw") if axis == "z" else ("bw", "tf")
    webs = "2 " if steel.kind == BOX else ""
    return [Term("h_{w}", _first(getattr(steel, deep)), "dim"),
            Term("t_{w}", _first(getattr(steel, thick)), "dim"),
            Term("ε", _first(steel.eps), "", "√(235 MPa / f_{y})"),
            Term("λ̄_{w}", getattr(r, f"slender_w{axis}"), "", "h_{w} / (86.4 t_{w} ε)"),
            Term("χ_{w}", chi, "", "0.83 / λ̄_{w}"),
            Term(f"V_{{bw,{whose}Rd}}", most, "force",
                 f"{webs}χ_{{w}} h_{{w}} t_{{w}} f_{{y}} / (√3 γ_{{M1}}), EN 1993-1-5, 5.2")]


def _combined(r, steel):
    tube = steel.kind == TUBE
    terms = [Term("N_{Ed}", abs(r.N), "force"), *_acting(r, steel, "M", "y", "moment")]
    if not tube:
        terms += _acting(r, steel, "M", "z", "moment")
    # The shears take ρ off the strength of the parts that carry them (6.2.10).
    sheared = r.rho_z > 0 or r.rho_y > 0
    for axis in "zy" if sheared else "":
        if getattr(r, f"V{axis}") > 0:
            shear = _acting(r, steel, "V", axis, "force")[-1]._replace(formula="")
            most = _carried(r, steel, axis)[-1]._replace(formula="")
            terms += [shear, most]
            if getattr(r, f"rho_{axis}") > 0:
                terms.append(Term("ρ" if tube else f"ρ_{{{axis}}}", getattr(r, f"rho_{axis}"), "",
                                  f"(2 {shear.symbol} / {most.symbol} - 1)², up to 1"))
    if r.sum <= r.combined:
        return terms + _added_up(r, tube, sheared)
    if r.cls > 2 and not r.by_webs:
        return terms + _stresses(r, tube, sheared)
    return terms + _plastic(r, steel, sheared)


def _plastic(r, steel, sheared):
    """The last of the Terms of 6.2.9.1, for a section of class 1 or 2: the moments, by what the
    axial force leaves of the plastic ones. In the other classes that is only for a moment that
    slender webs in shear leave the least of."""
    kind, f = "V" if sheared else "pl", r.strength
    N = f"N_{{{kind},Rd}}"
    first = [*([Term("A_{V}", r.AV, "area")] if sheared else []),
             Term(N, r.AV * f, "force", f"A{'_{V}' if sheared else ''} f_{{y}} / γ_{{M0}}"),
             Term("n", r.n, "", f"N_{{Ed}} / {N}")]
    if steel.kind == TUBE:
        whole = f"M_{{{kind},Rd}}"
        left = [Term(whole, r.WplyV * f, "moment"),
                Term("M_{N,Rd}", r.MNy, "moment",
                     f"{whole} (1 - n^{{1.7}}){'' if r.n <= 1 else ', at least 0'}")]
        parts = [(r.one_y, "M_{Ed} / M_{N,Rd}", left)]
    else:
        about = {axis: _by_webs(r, steel, axis) if getattr(r, f"web_{axis}") else
                 [Term(f"M_{{{kind},{axis},Rd}}", getattr(r, f"Wpl{axis}V") * f, "moment"),
                  *_left(r, steel, axis, f"M_{{{kind},{axis},Rd}}")] for axis in "yz"}
        if steel.kind == I:
            powers = [Term("α", r.alpha), Term("β", r.beta, "", "5 n, at least 1")]
        else:
            powers = [Term(symbol, r.alpha, "", "1.66 / (1 - 1.13 n²), up to 6")
                      for symbol in "αβ"]
        before = {term.symbol for term in about["y"]}
        both = [*about["y"], *(term for term in about["z"] if term.symbol not in before), *powers]
        parts = [(r.one_y, "M_{y,Ed} / M_{N,y,Rd}", about["y"]),
                 (r.one_z, "M_{z,Ed} / M_{N,z,Rd}", about["z"]),
                 (r.both, "(M_{y,Ed} / M_{N,y,Rd})^{α} + (M_{z,Ed} / M_{N,z,Rd})^{β}", both)]
    parts.append((r.n if sheared else 0.0, "n", []))
    if r.cls > 2:
        parts = [part for axis, part in zip("yz", parts, strict=False) if getattr(r, f"web_{axis}")]
    value, formula, more = max(parts, key=lambda part: part[0])
    # What EN 1993-1-5 leaves of one moment doesn't go by n.
    alone = any(getattr(r, f"web_{axis}") and formula == f"M_{{{axis},Ed}} / M_{{N,{axis},Rd}}"
                for axis in "yz")
    return [*([] if alone else first), *more, Term(UTILISATION, value, "", formula)]


def _by_webs(r, steel, axis):
    """The Terms of the plastic moment about ``axis`` that the axial force and the shears leave of
    a section whose webs can buckle in shear, where EN 1993-1-5 leaves the least."""
    other, alone, flanges = "zy"["yz".index(axis)], f"M_{{N0,{axis}}}", f"M_{{f,{axis}}}"
    area, axial, whole, part = "A", "N_{pl,Rd}", f"M_{{pl,{axis},Rd}}", f"A_{{f,{axis}}}"
    weaker = getattr(r, f"rho_{axis}") > 0  # a large shear in the flanges takes its part of them
    if weaker:
        area, axial, whole = f"A_{{V0,{axis}}}", f"N_{{V0,{axis},Rd}}", f"M_{{V0,{axis},Rd}}"
        part = f"(1 - ρ_{{{axis}}}) {part}"
    carried = getattr(r, f"A0{axis}") * r.strength
    bound = f"up to {whole}" if abs(r.N) <= carried else "at least 0"
    return [*([Term(area, getattr(r, f"A0{axis}"), "area")] if weaker else []),
            Term(axial, carried, "force", f"{area} f_{{y}} / γ_{{M0}}"),
            Term(whole, getattr(r, f"W0{axis}") * r.strength, "moment"),
            Term(f"a_{{0,{axis}}}", getattr(r, f"a0{axis}")),
            Term(alone, getattr(r, f"MN0{axis}"), "moment",
                 f"{whole} (1 - N_{{Ed}} / {axial}) / (1 - 0.5 a_{{0,{axis}}}), {bound}"),
            Term(f"A_{{f,{axis}}}", getattr(r, f"Af{axis}"), "area"),
            Term(f"h_{{f,{axis}}}", getattr(r, f"lever{axis}"), "dim"),
            Term(flanges, getattr(r, f"Mf{axis}"), "moment",
                 f"({part} f_{{y}} / γ_{{M0}} - N_{{Ed}} / 2) h_{{f,{axis}}}, at least 0"),
            Term(f"M_{{N,{axis},Rd}}", getattr(r, f"MN{axis}"), "moment",
                 f"{alone} - ρ_{{{other}}} ({alone} - {flanges}), EN 1993-1-5, 7.1")]


def _left(r, steel, axis, whole):
    """The Terms of the plastic moment about ``axis`` that the axial force leaves, of the
    ``whole`` one."""
    carried, none = f"M_{{N,{axis},Rd}}", r.n > 1
    if steel.kind == I and axis == "z":
        formula = whole if r.n <= r.a else f"{whole} (1 - ((n - a) / (1 - a))²)"
        return [Term("a", r.a),
                Term(carried, r.MNz, "moment", formula + (", at least 0" if none else ""))]
    part, value = (("a", r.a) if steel.kind == I else ("a_{w}", r.a) if axis == "y" else
                   ("a_{f}", r.af))
    return [Term(part, value), Term(carried, getattr(r, f"MN{axis}"), "moment",
                                    f"{whole} (1 - n) / (1 - 0.5 {part}), "
                                    f"{'at least 0' if none else f'up to {whole}'}")]


def _added_up(r, tube, sheared):
    """The last of the Terms where each force is taken as a part of what the section carries of it
    alone, and these are added up (6.2.1(7))."""
    axial = (("N_{Ed}", "N_{pl,Rd}", r.Npl, "force") if r.N > 0 else
             ("N_{Ed}", "N_{c,Rd}", r.Nc, "force"))
    y, z = r.Mcy * r.least / r.least_y, r.Mcz * r.least / r.least_z  # in class 4 as for N
    if tube:
        each, shears = [axial, ("M_{Ed}", "M_{c,Rd}", y, "moment")], ["V_{Ed} / V_{pl,Rd}"]
    else:
        each = [axial, ("M_{y,Ed}", "M_{c,y,Rd}", y, "moment"),
                ("M_{z,Ed}", "M_{c,z,Rd}", z, "moment")]
        shears = [f"V_{{{axis},Ed}} / "
                  f"V_{{{'pl' if getattr(r, f'chi_w{axis}') == 1 else 'bw'},{axis},Rd}}"
                  for axis in "zy" if getattr(r, f"V{axis}") > 0]
    total = [f"{asked} / {carried}" for asked, carried, _, _ in each] + (shears if sheared else [])
    return [*(Term(carried, value, quantity) for _, carried, value, quantity in each),
            Term(UTILISATION, r.sum, "", " + ".join(total))]


def _stresses(r, tube, sheared):
    """The last of the Terms of 6.2.9.2, for a section of class 3 or 4: the stresses, added up."""
    V, stress = "V," if sheared else "", r.total * r.strength
    terms, total = [Term("A_{V}", r.AV, "area")] if sheared else [], "N_{Ed} / A"
    total += "_{V}" if sheared else ""
    for axis in "y" if tube else "yz":
        about = "" if tube else f",{axis}"
        terms.append(Term(f"W_{{{V}el{about}}}", getattr(r, f"Wel{axis}V"), "section_modulus"))
        total += f" + M_{{{about[1:] + ',' if about else ''}Ed}} / {terms[-1].symbol}"
    lowered = r.combined > r.total * (1 + 1e-9)
    return [*terms, Term("σ_{x,Ed}", stress, "stress", total),
            Term("f_{yd}", stress / r.combined if lowered else r.strength, "stress",
                 "f_{y} / γ_{M0}, lowered to that at which the section is of class 3" if lowered
                 else "f_{y} / γ_{M0}"),
            Term(UTILISATION, r.combined, "", "σ_{x,Ed} / f_{yd}")]


def _buckling(axis):
    def terms(r, steel):
        place = "yz".index(axis)
        letter = "" if r.least < 1 else f", curve {steel.curves[0][place]}"
        asked = Term("N_{Ed}", getattr(r, f"N{axis}"), "force")
        area, acts = _area(r, steel)
        carried = Term(f"N_{{b,{axis},Rd}}", getattr(r, f"Nb{axis}"), "force",
                       f"χ_{{{axis}}} {area} f_{{y}} / γ_{{M1}}")
        return [asked, *_strength(r, steel), *acts,
                Term(f"L_{{cr,{axis}}}", getattr(r, f"L{axis}"), "length"),
                Term(f"N_{{cr,{axis}}}", getattr(r, f"Ncr{axis}"), "force",
                     f"π² E I_{{{axis}}} / L_{{cr,{axis}}}²"),
                Term(f"λ̄_{{{axis}}}", getattr(r, f"slender_{axis}"), "",
                     f"√({area} f_{{y}} / N_{{cr,{axis}}})"),
                Term(f"χ_{{{axis}}}", getattr(r, f"chi_{axis}"), "",
                     f"6.49 with α = {getattr(r, f'alpha_{axis}'):g}{letter}"),
                carried, _of(asked, carried)]
    return terms


def _torsional(r, steel):
    if steel.kind != I:
        return []
    asked, (area, acts) = Term("N_{Ed}", r.Nz, "force"), _area(r, steel)
    carried = Term("N_{b,T,Rd}", r.NbT, "force", f"χ_{{T}} {area} f_{{y}} / γ_{{M1}}")
    return [asked, *acts,
            Term("L_{T}", r.Ltwist, "length", "twice its length, as one end is free" if r.free else
                 ""),
            Term("N_{cr,T}", r.NcrT, "force", "(G I_{t} + π² E I_{w} / L_{T}²) / i_{0}²"),
            Term("λ̄_{T}", r.slender_t, "", f"√({area} f_{{y}} / N_{{cr,T}})"),
            Term("χ_{T}", r.chi_t, "", f"6.49 with α = {r.alpha_z:g}"), carried,
            _of(asked, carried)]


def _lateral(r, steel):
    if not (r.Lt > 0 and r.turns):
        return []
    kind, chi = ("", "pl", "pl", "el", "eff")[int(r.cls)], "χ_{LT,mod}" if r.rolled else "χ_{LT}"
    W = f"W_{{{kind},y}}"
    asked = Term("M_{y,Ed}", r.Mlt, "moment")
    carried = Term("M_{b,Rd}", r.MbRd, "moment", f"{chi} {W} f_{{y}} / γ_{{M1}}")
    acts = "what acts of W_{el,y} under this moment alone, EN 1993-1-5, 4.4"
    terms = [asked, Term("L_{LT}", r.Lt, "length"), Term("C_{1}", r.C1),
             Term("M_{cr}", r.Mcr, "moment"),
             Term(W, r.Wy, "section_modulus", acts if r.cls == 4 else ""),
             Term("λ̄_{LT}", r.slender_lt, "", f"√({W} f_{{y}} / M_{{cr}})")]
    if r.rolled:
        terms += [Term("χ_{LT}", r.chi_table, "",
                       f"6.57 with α_{{LT}} = {_first(steel.alpha_ltr):g}"),
                  Term("k_{c}", r.kc),
                  Term("f", r.f, "", "1 - 0.5 (1 - k_{c}) (1 - 2 (λ̄_{LT} - 0.8)²), up to 1"),
                  Term("χ_{LT,mod}", r.chi_lt, "", "χ_{LT} / f, up to 1 and 1 / λ̄_{LT}²")]
    else:
        slight = steel.kind != I and r.slender_lt <= PLATEAU
        terms.append(Term("χ_{LT}", r.chi_lt, "",
                          f"1 as λ̄_{{LT}} is no more than {PLATEAU:g}, 6.3.2.2(4)" if slight else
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
#: Those that members() gives, of a length that buckles.
_BUCKLES = {"buckling_y", "buckling_z", "torsional", "lateral", "both_y", "both_z"}
