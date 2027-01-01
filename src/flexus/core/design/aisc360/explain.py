"""The numbers behind each check to AISC 360-22, with the formulas that give them, as Terms for a
page or a report to list.

A symbol's subscript is in braces, "P_{r}", as flexus.app.sectioncalc.runs reads it. As in the
code, r is for what is required of the member, n for a nominal strength, and c for what may be used
of that, by LRFD or by ASD. The x axis is the one that the section is the stronger about.

A person can follow a formula by hand: the numbers in it are above it, or among those of given().
"""

from __future__ import annotations

import math

from ...model.design import RESISTANCE
from ..checks import UTILISATION, Numbers, Term, compared, first
from ..steel import BOX, TUBE, I
from .member import NEAREST
from .section import NONCOMPACT, SLENDER

__all__ = ["explain", "given"]

ROOT = "√(E / F_{y})"
#: The kinds of strength that a check's own φ or Ω is for, by the letter that it has.
BENDS, SHEARS, STOCKY = "Compression and bending", "Shear", "Shear in most rolled I shapes"


def explain(key, steel, found):
    """The Terms of the check ``key`` of a member of ``steel`` (a Steel of one), from what it was
    ``found`` to be: what sections() gives at one place in one combination, or what members()
    gives in one combination. The first are what is asked of the member and the last, called
    UTILISATION, is how much that is of what the member carries. There are none for a check
    that isn't made of such a member."""
    return _TERMS[key](Numbers(found), steel)


def given(steel, design):
    """The Terms that the formulas of the checks start from, those that no check lists itself: the
    strength and the stiffness of the ``steel`` (a Steel of one) of a member, and the properties
    of its section. The ``design`` has no part in them."""
    Fu = first(steel.Fu)
    lowered = "lowered to 0.45 E t / D, the most that AISC 360 is for" if first(steel.thin) else ""
    terms = [Term("F_{y}", first(steel.Fy), "stress", lowered),
             *([] if math.isnan(Fu) else [Term("F_{u}", Fu, "stress")]),
             Term("E", first(steel.E), "modulus"), Term("A_{g}", first(steel.A), "area"),
             Term("I_{x}", first(steel.Ix), "inertia"), Term("I_{y}", first(steel.Iy), "inertia"),
             Term("r_{x}", first(steel.rx), "dim", "√(I_{x} / A_{g})"),
             Term("r_{y}", first(steel.ry), "dim", "√(I_{y} / A_{g})")]
    if steel.kind != TUBE:
        nu = first(steel.E) / (2 * first(steel.G)) - 1
        terms += [Term("G", first(steel.G), "modulus", f"E / (2 (1 + ν)), ν = {nu:.4g}"),
                  Term("J", first(steel.J), "inertia")]
    if steel.kind == I:
        terms.append(Term("C_{w}", first(steel.Cw), "warping"))
    return terms


# ---- parts of a calculation ----------------------------------------------------------------

def _usable(r, nominal, what, letter, symbol):
    """The Terms that turn a ``nominal`` strength, a Term, into what may be used of it: the factor
    of ``what`` (RESISTANCE), φ or Ω with the ``letter``, and the strength, the ``symbol``."""
    phi, omega = RESISTANCE[what]
    if r.design.code == "aisc-asd":
        factor, value = Term(f"Ω_{{{letter}}}", omega), nominal.value / omega
        formula = f"{nominal.symbol} / {factor.symbol}"
    else:
        factor, value = Term(f"φ_{{{letter}}}", phi), nominal.value * phi
        formula = f"{factor.symbol} {nominal.symbol}"
    return [factor, Term(symbol, value, nominal.quantity, formula)]


def _size(steel, **names):
    """The Terms of sizes of the section, {the Steel's name for one: its symbol}."""
    return [Term(symbol, first(getattr(steel, name)), "dim") for name, symbol in names.items()]


def _once(*terms):
    """``terms`` without those whose symbol an earlier one has."""
    found = {}
    for term in terms:
        found.setdefault(term.symbol, term)
    return list(found.values())


def _clipped(formula, value, least, most):
    """``formula`` with the limit that its ``value`` was kept to, if it was."""
    return (f"{formula}, at least {least:g}" if value <= least else
            f"{formula}, up to {most:g}" if value >= most else formula)


def _between(top, bottom, part):
    """The line of F3 and the like, from ``top`` to ``bottom``, for the ``part``, "f" or "w"."""
    return (f"{top} - ({top} - {bottom}) (λ_{{{part}}} - λ_{{p{part}}}) / "
            f"(λ_{{r{part}}} - λ_{{p{part}}})")


def _slenderness(part, letter, formula, compact, noncompact):
    """The Terms of how slender a ``part`` (section.Part) is and may be, by its ``letter``, "" for a
    round tube, which has only one."""
    return [Term(f"λ_{{{letter}}}" if letter else "λ", part.slender, "", formula),
            Term(f"λ_{{p{letter}}}", part.compact, "", compact),
            Term(f"λ_{{r{letter}}}", part.noncompact, "", noncompact)]


# ---- tension ---------------------------------------------------------------------------------

def _tension(r, steel):
    asked = Term("P_{r}", max(r.N, 0.0), "force")
    if r.breaks:
        nominal = Term("P_{n}", r.Pn_breaks, "force", "F_{u} A_{g}, as Flexus knows of no holes")
        what = "Tension, net section"
    else:
        nominal, what = Term("P_{n}", r.Pn_yields, "force", "F_{y} A_{g}"), "Tension, yielding"
    carried = _usable(r, nominal, what, "t", "P_{c}")
    return [asked, nominal, *carried, compared(asked, carried[-1])]


# ---- compression -------------------------------------------------------------------------------

def _compression(axis):
    def terms(r, steel):
        asked = Term("P_{r}", getattr(r, f"P{axis}"), "force")
        long = getattr(r, f"Lc{axis}")
        stress = [Term("F_{e}", getattr(r, f"Fe_{axis}"), "stress",
                       f"π² E / (L_{{c{axis}}} / r_{{{axis}}})²")] if long > 0 else []
        column = _column(r, steel, axis)
        return [asked, Term(f"L_{{c{axis}}}", long, "length"), *stress, *column,
                compared(asked, column[-1])]
    return terms


def _torsional(r, steel):
    if not r.twists:
        return []
    asked, column = Term("P_{r}", r.Py, "force"), _column(r, steel, "z")
    return [asked, Term("L_{cz}", r.Lcz, "length",
                        "twice its length, as one end is free" if r.free else ""),
            Term("F_{e}", r.Fe_z, "stress", "(π² E C_{w} / L_{cz}² + G J) / (I_{x} + I_{y})"),
            *column, compared(asked, column[-1])]


def _column(r, steel, axis):
    """The Terms from F_{e} to P_{c} of a column that buckles about ``axis``."""
    Fn, Fe = getattr(r, f"Fn_{axis}"), getattr(r, f"Fe_{axis}")
    ratio = first(steel.Fy) / Fe
    formula = ("F_{y}" if ratio == 0 else "0.658^(F_{y} / F_{e}) F_{y}" if ratio <= 2.25 else
               "0.877 F_{e}")
    acts = _acting(r, steel, axis)
    nominal = Term("P_{n}", getattr(r, f"Pn_{axis}"), "force",
                   f"F_{{n}} {'A_{e}' if acts else 'A_{g}'}")
    return [Term("F_{n}", Fn, "stress", formula), *acts, nominal,
            *_usable(r, nominal, BENDS, "c", "P_{c}")]


def _acting(r, steel, axis):
    """The Terms of the area that acts, if slender parts leave less than all of it (E7)."""
    Ae, A = getattr(r, f"Ae_{axis}"), first(steel.A)
    if Ae >= A * (1 - 1e-12):
        return []
    if steel.kind == TUBE:
        return [*_size(steel, d="D", tw="t"),
                Term("A_{e}", Ae, "area", "(0.038 E / (F_{y} D / t) + 2 / 3) A_{g}")]
    welded, terms, lost = bool(first(steel.welded)), [], ""
    if steel.kind == I:
        limit = "0.64 √(k_{c} E / F_{y})" if welded else f"0.56 {ROOT}"
        parts = (("b", "f", "t_{f}", "tf", r.limit_f, limit, 0.22, 1.49, "4 "),
                 ("h", "w", "t_{w}", "tw", r.limit_w, f"1.49 {ROOT}", 0.18, 1.31, ""))
    else:
        limit, c1, c2 = (1.49, 0.18, 1.31) if welded else (1.40, 0.20, 1.38)
        parts = tuple((wide, letter, "t", "tw", r.limit_f, f"{limit:.2f} {ROOT}", c1, c2, "2 ")
                      for wide, letter in (("b", "f"), ("h", "w")))
    for wide, letter, thick, name, most, formula, c1, c2, times in parts:
        acts, stress = getattr(r, f"{wide}e_{axis}"), f"F_{{el,{letter}}}"
        whole = first(getattr(steel, wide))
        if acts >= whole * (1 - 1e-12):
            continue
        root = f"√({stress} / F_{{n}})"
        t = first(getattr(steel, name))
        terms += [*(_kc(r, steel) if "k_{c}" in formula else ()),
                  *_size(steel, **{wide: wide, name: thick}),
                  Term(f"λ_{{r{letter}}}", most, "", formula),
                  Term(stress, (c2 * most * t / whole)**2 * first(steel.Fy), "stress",
                       f"({c2} λ_{{r{letter}}} {thick} / {wide})² F_{{y}}"),
                  Term(f"{wide}_{{e}}", acts, "dim", f"{wide} (1 - {c1:.2f} {root}) {root}")]
        lost += f" - {times}({wide} - {wide}_{{e}}) {thick}"
    return [*_once(*terms), Term("A_{e}", Ae, "area", f"A_{{g}}{lost}")]


def _kc(r, steel):
    return [*_size(steel, h="h", tw="t_{w}"),
            Term("k_{c}", r.kc, "", _clipped("4 / √(h / t_{w})", r.kc, 0.35, 0.76))]


# ---- bending -------------------------------------------------------------------------------------

def _bending(axis):
    def terms(r, steel):
        if steel.kind == TUBE and axis == "y":
            return []  # a round tube's is with the other
        asks = _asked(r, steel, "M", axis, "moment")
        *more, nominal = {I: _bent_i, TUBE: _bent_tube, BOX: _bent_box}[steel.kind](r, steel, axis)
        carried = _usable(r, nominal, BENDS, "b", "M_{c}")
        return [*asks, *_once(*more), nominal, *carried, compared(asks[-1], carried[-1])]
    return terms


def _asked(r, steel, what, axis, quantity):
    """The Terms of the shear or the moment (``what``, "V" or "M") that goes with bending about
    ``axis``: the two of a round tube, which are taken together, and what they come to, or just
    the one."""
    if steel.kind != TUBE:
        return [Term(f"{what}_{{r}}", getattr(r, what + axis), quantity)]
    return [*(Term(f"{what}_{{r{its}}}", getattr(r, f"each_{what}{its}"), quantity)
              for its in "xy"),
            Term(f"{what}_{{r}}", getattr(r, f"{what}x"), quantity,
                 f"√({what}_{{rx}}² + {what}_{{ry}}²)")]


def _moduli(steel, axis, *kinds):
    """The Terms of the plastic modulus Z and the elastic one S about ``axis``."""
    return [Term(f"{kind}_{{{axis}}}", first(getattr(steel, kind + axis)), "section_modulus")
            for kind in kinds]


def _top(r, steel):
    """What an I carries in bending about x as long as nothing but its web buckles, by how slender
    that is (F2-1, F4-1, F5-1): the Terms that lead to it, how it is written, and how 0.7 of the
    yield moment is, to which the lines of F2 to F5 go down."""
    web, Fy = r.web, first(steel.Fy)
    if web.slender <= web.compact * (1 + 1e-9):
        return ([*_moduli(steel, "x", "Z"), Term("M_{p}", r.Mpx, "moment", "F_{y} Z_{x}")],
                "M_{p}", "0.7 F_{y} S_{x}")
    My = Fy * first(steel.Sx)
    terms = [*_moduli(steel, "x", "S"), Term("M_{yc}", My, "moment", "F_{y} S_{x}"),
             *_size(steel, h="h", tw="t_{w}")]
    if web.slender <= web.noncompact * (1 + 1e-9):
        Mp = min(Fy * first(steel.Zx), 1.6 * My)
        return ([*_moduli(steel, "x", "Z"), *terms,
                 Term("M_{p}", Mp, "moment", "F_{y} Z_{x}, up to 1.6 M_{yc}"),
                 *_slenderness(web, "w", "h / t_{w}", f"3.76 {ROOT}", f"5.70 {ROOT}"),
                 Term("R_{pc}", r.Rpc, "", _between("M_{p} / M_{yc}", "1", "w"))],
                "R_{pc} M_{yc}", "0.7 M_{yc}")
    terms += [*_size(steel, bf="b_{f}", tf="t_{f}"),
              Term("a_{w}", r.aw, "", "h t_{w} / (b_{f} t_{f})")]
    a = "a_{w}"
    if r.aw > 10:  # which R_pg goes by no more than, and r_t by all of
        a = "a"
        terms.append(Term(a, 10.0, "", "a_{w}, up to 10"))
    return ([*terms, Term("R_{pg}", r.Rpg, "",
                          f"1 - {a} / (1200 + 300 {a}) (h / t_{{w}} - 5.70 {ROOT})")],
            "R_{pg} M_{yc}", "0.7 R_{pg} M_{yc}")


def _bent_i(r, steel, axis):
    flange = getattr(r, "flange" if axis == "x" else "flange_y")
    if axis == "x":
        terms, top, bottom = _top(r, steel)
        welded = bool(first(steel.welded))
        most = "0.95 √(k_{c} E / (0.7 F_{y}))" if welded else ROOT
        beyond = "0.9 E k_{c} S_{x} / λ_{f}²"
        if top.startswith("R_{pg}"):
            beyond = f"{beyond[:-len(' / λ_{f}²')]} R_{{pg}} / λ_{{f}}²"
    else:
        terms = [*_moduli(steel, "y", "Z", "S"),
                 Term("M_{p}", r.Mpy, "moment", "F_{y} Z_{y}, up to 1.6 F_{y} S_{y}")]
        top, bottom, most, beyond = "M_{p}", "0.7 F_{y} S_{y}", ROOT, "0.70 E S_{y} / λ_{f}²"
    formula = top
    if flange.slender > flange.compact * (1 + 1e-9):
        slender = flange.slender > flange.noncompact * (1 + 1e-9)
        terms += [*_moduli(steel, axis, "S"),
                  *(_kc(r, steel) if "k_{c}" in (beyond if slender else most) + most else ()),
                  *_size(steel, bf="b_{f}", tf="t_{f}"),
                  *_slenderness(flange, "f", "b_{f} / (2 t_{f})", f"0.38 {ROOT}", most)]
        formula = f"{beyond}, up to {top}" if slender else _between(top, bottom, "f")
    return [*terms, Term("M_{n}", getattr(r, f"Mn{axis}"), "moment", formula)]


def _bent_tube(r, steel, axis):
    flange = r.flange
    terms = [*_moduli(steel, "x", "Z"), Term("M_{p}", r.Mpx, "moment", "F_{y} Z_{x}")]
    formula = "M_{p}"
    if flange.slender > flange.compact * (1 + 1e-9):
        terms += [*_moduli(steel, "x", "S"), *_size(steel, d="D", tw="t"),
                  *_slenderness(flange, "", "D / t", "0.07 E / F_{y}", "0.31 E / F_{y}")]
        formula = ("(0.021 E / λ + F_{y}) S_{x}, up to M_{p}" if flange.cls == NONCOMPACT else
                   "0.33 E / λ S_{x}, up to M_{p}")
    return [*terms, Term("M_{n}", r.Mnx, "moment", formula)]


def _bent_box(r, steel, axis):
    """F7: of what its flanges and its webs leave it, the lower. About y, its flanges are what its
    webs were about x."""
    of = "" if axis == "x" else "_y"
    flange, web, wide, deep = getattr(r, "flange" + of), getattr(r, "web" + of), *(
        "bh" if axis == "x" else "hb")
    welded, S = bool(first(steel.welded)), f"S_{{{axis}}}"
    Mp, My = getattr(r, f"Mp{axis}"), first(steel.Fy) * first(getattr(steel, f"S{axis}"))
    terms = [*_moduli(steel, axis, "Z"), Term("M_{p}", Mp, "moment", f"F_{{y}} Z_{{{axis}}}")]
    sizes = [*_moduli(steel, axis, "S"), *_size(steel, **{wide: wide, deep: deep, "tw": "t"})]
    by_flange = _slenderness(flange, "f", f"{wide} / t", f"1.12 {ROOT}",
                             f"{'1.49' if welded else '1.40'} {ROOT}")
    by_web = _slenderness(web, "w", f"{deep} / t", f"2.42 {ROOT}", f"5.70 {ROOT}")
    acts = [Term(f"{wide}_{{e}}", getattr(r, f"be{axis}"), "dim",
                 f"1.92 t {ROOT} (1 - {'0.34' if welded else '0.38'} / λ_{{f}} {ROOT}), "
                 f"up to {wide}"),
            Term("S_{e}", getattr(r, f"Se{axis}"), "section_modulus",
                 f"of the section with {wide}_{{e}} of its flange in compression")]
    line = _between("M_{p}", f"F_{{y}} {S}", "f"), _between("M_{p}", f"F_{{y}} {S}", "w")
    Rpg, Se = getattr(r, f"Rpg{axis}"), acts[-1].value
    ways = [(Mp, [], "M_{p}")]
    if flange.cls == NONCOMPACT:
        ways.append((Mp - (Mp - My) * flange.way, by_flange, line[0]))
    elif flange.cls == SLENDER:
        ways.append((first(steel.Fy) * Se, [*by_flange, *acts], "F_{y} S_{e}"))
    if web.cls == NONCOMPACT:
        ways.append((Mp - (Mp - My) * web.way, by_web, line[1]))
    elif web.cls == SLENDER:
        ratio = 2 * first(getattr(steel, deep)) / first(getattr(steel, wide))
        more = [*by_web, Term("a_{w}", min(ratio, 10.0), "", f"2 {deep} / {wide}, up to 10"),
                Term("R_{pg}", Rpg, "",
                     f"1 - a_{{w}} / (1200 + 300 a_{{w}}) (λ_{{w}} - 5.70 {ROOT})")]
        # Its flanges are slender or not: what they leave counts with it.
        if flange.cls == SLENDER:
            more = [*by_flange, *acts, *more]
            ways.append((Rpg * first(steel.Fy) * Se, more, "R_{pg} F_{y} S_{e}"))
        else:
            ways.append((Rpg * My, more, f"R_{{pg}} F_{{y}} {S}"))
        ways.append((Rpg * 3.6 * first(steel.E) * My / first(steel.Fy) / flange.slender**2,
                     [*by_flange, *more], f"3.6 R_{{pg}} E {S} / λ_{{f}}²"))
    _, more, formula = min(ways, key=lambda way: way[0])
    return [*terms, *(sizes if more else ()), *more,
            Term("M_{n}", getattr(r, f"Mn{axis}"), "moment", formula)]


def _lateral(r, steel):
    if r.held:
        return []
    asked, S = Term("M_{r}", r.Mlt, "moment"), "S_{x}"
    if steel.kind == I:
        terms, top, bottom = _top(r, steel)
        compact, slender = top == "M_{p}", top.startswith("R_{pg}")
        ry = "r_{ts}" if compact else "r_{t}"
        if compact:
            radius = [*_moduli(steel, "x", "S"),
                      Term(ry, r.rts, "dim", "√(√(I_{y} C_{w}) / S_{x})")]
            Lp = f"1.76 r_{{y}} {ROOT}"
        else:
            radius = [*_size(steel, bf="b_{f}", tf="t_{f}"),
                      Term("a_{w}", r.aw, "", "h t_{w} / (b_{f} t_{f})"),
                      Term(ry, r.rt, "dim", "b_{f} / √(12 (1 + a_{w} / 6))")]
            Lp = f"1.1 {ry} {ROOT}"
        twist = f"J / ({S} h_{{o}})"
        Lr = (f"π {ry} √(E / (0.7 F_{{y}}))" if slender else
              f"1.95 {ry} E / (0.7 F_{{y}}) √({twist} + √(({twist})² + 6.76 (0.7 F_{{y}} / E)²))")
        more = [] if slender else [*_size(steel, d="d", tf="t_{f}"),
                                   Term("h_{o}", r.ho, "dim", "d - t_{f}")]
        Fcr = f"C_{{b}} π² E / (L_{{b}} / {ry})²"
        if not slender:
            Fcr += f" √(1 + 0.078 {twist} (L_{{b}} / {ry})²)"
    else:
        terms, top, bottom = ([*_moduli(steel, "x", "Z"),
                               Term("M_{p}", r.Mpx, "moment", "F_{y} Z_{x}")], "M_{p}",
                              f"0.7 F_{{y}} {S}")
        radius, more, twist = [], _moduli(steel, "x", "S"), "√(J A_{g})"
        Lp, Lr = f"0.13 E r_{{y}} {twist} / M_{{p}}", f"2 E r_{{y}} {twist} / ({bottom})"
        Fcr = f"2 E C_{{b}} {twist} / (L_{{b}} / r_{{y}})"
    reach = [Term("L_{b}", r.Lb, "length"), Term("L_{p}", r.Lp, "length", Lp)]
    if r.Lb <= r.Lp:
        nominal = Term("M_{n}", r.Mnlt, "moment", top)
        return _concluded(r, asked, [*terms, *(radius if "r_{t" in Lp else ()), *reach], nominal)
    reach += [Term("L_{r}", r.Lr, "length", Lr), Term("C_{b}", r.Cb)]
    if r.Lb <= r.Lr:
        formula = (f"C_{{b}} ({top} - ({top} - {bottom}) (L_{{b}} - L_{{p}}) / "
                   f"(L_{{r}} - L_{{p}})), up to {top}")
    elif steel.kind == I:
        within = first(steel.Sx) * (r.Rpg if slender else 1.0)
        reach.append(Term("F_{cr}", _critical(r, steel), "stress", Fcr))
        formula = f"F_{{cr}} {S}, up to {top}" if within == first(steel.Sx) else (
            f"R_{{pg}} F_{{cr}} {S}, up to {top}")
    else:
        formula = f"{Fcr}, up to {top}"
    nominal = Term("M_{n}", r.Mnlt, "moment", formula)
    return _concluded(r, asked, [*terms, *radius, *more, *reach], nominal)


def _critical(r, steel):
    """The stress at which an I turns over while it is elastic (F2-4, F4-5, F5-4)."""
    slender = (r.Lb / r.radius)**2
    return (r.Cb * math.pi**2 * first(steel.E) / slender
            * math.sqrt(1 + 0.078 * r.twist * slender))


def _concluded(r, asked, terms, nominal):
    carried = _usable(r, nominal, BENDS, "b", "M_{c}")
    return [asked, *_once(*terms), nominal, *carried, compared(asked, carried[-1])]


# ---- shear --------------------------------------------------------------------------------------

def _shear(axis):
    def terms(r, steel):
        if steel.kind == TUBE and axis == "y":
            return []  # it is with the other
        asks, V = _asked(r, steel, "V", axis, "force"), getattr(r, f"Vn{axis}")
        if steel.kind == TUBE:
            more = [*_size(steel, d="D", tw="t"),
                    Term("F_{cr}", r.Fcr, "stress", "0.78 E / (D / t)^{1.5}, up to 0.6 F_{y}")]
            nominal = Term("V_{n}", V, "force", "F_{cr} A_{g} / 2")
        else:
            more, left = _webs(r, steel, axis)
            nominal = Term("V_{n}", V, "force", f"0.6 F_{{y}} A_{{w}}{left}")
        stocky = axis == "x" and r.stocky
        carried = _usable(r, nominal, STOCKY if stocky else SHEARS, "v", "V_{c}")
        return [*asks, *more, nominal, *carried, compared(asks[-1], carried[-1])]
    return terms


def _webs(r, steel, axis):
    """The Terms of the area that carries a shear, and of how much its slenderness leaves of what
    it carries, if not all, with how that is written."""
    if steel.kind == BOX:
        deep, sizes = _between_corners(r, steel, axis)
        area, slender, kv, symbol = f"2 {deep} t", f"({deep} / t)", "5", "C_{v2}"
    elif axis == "x":
        sizes, area = _size(steel, d="d", tw="t_{w}"), "d t_{w}"
        slender, kv, symbol = "(h / t_{w})", "5.34", "C_{v1}"
    else:
        sizes, area = _size(steel, bf="b_{f}", tf="t_{f}"), "2 b_{f} t_{f}"
        slender, kv, symbol = "(b_{f} / (2 t_{f}))", "1.2", "C_{v2}"
    left = getattr(r, f"Cv{axis}")
    terms = [*sizes, Term("A_{w}", getattr(r, f"Aw{axis}"), "area", area)]
    if left >= 1:
        return terms, ""
    if symbol == "C_{v1}":
        terms.insert(1, *_size(steel, h="h"))
    formula = f"1.10 √({kv} E / F_{{y}}) / {slender}"
    if symbol == "C_{v2}":
        its = r.flange.slender if steel.kind == I else sizes[-1].value / first(steel.tw)
        if its > 1.37 * math.sqrt(float(kv) * first(steel.E) / first(steel.Fy)):
            formula = f"1.51 ({kv} E / F_{{y}}) / {slender}²"
    return [*terms, Term(symbol, left, "", formula)], f" {symbol}"


def _between_corners(r, steel, axis):
    """The width of a box's walls that carries a shear, without the corners: its symbol, and the
    Terms of the sizes that it comes from and of itself."""
    deep, whole, side = ("h", "H", "d") if axis == "x" else ("b", "B", "bf")
    sizes, t = _size(steel, **{side: whole, "tw": "t"}), first(steel.tw)
    inner, formula = first(steel.ends) / 2 - t, f"{whole} - 3 t"
    if abs(inner - t / 2) > 1e-9 * t:  # not the one that is taken for corners nobody knows
        formula = f"{whole} - 2 t"
        if inner > 1e-9 * t:
            sizes.append(Term("r_{i}", inner, "dim"))
            formula += " - 2 r_{i}"
    if first(getattr(steel, side)) < first(steel.ends):
        formula += ", at least 0"
    return deep, [*sizes, Term(deep, getattr(r, f"h{axis}"), "dim", formula)]


# ---- both ---------------------------------------------------------------------------------------

def _combined(r, steel):
    """H1, for the way that the member fails in."""
    mode = int(r.mode)
    pushed = (r.Px, r.Py, r.Pt)[mode]
    if mode == 2:
        carried, why = r.Pct, "for tension"
    elif mode == 1 and r.Pc_z < r.Pc_y:
        carried, why = r.Pc_z, "for torsional buckling"
    else:
        carried, why = (r.Pc_x, r.Pc_y)[mode], f"for buckling about {'xy'[mode]}"
    asked = Term("P_{r}", pushed, "force")
    terms = [asked, Term("P_{c}", carried, "force", why)] if pushed > 0 else []
    turned = min(r.Mclt, r.Mcx)
    by_length = not r.held and r.Mlt / turned > getattr(r, f"Mx{mode + 1}") / r.Mcx * (1 + 1e-12)
    parts = []
    for axis, moment, carries, reason in (
            ("x", r.Mlt if by_length else getattr(r, f"Mx{mode + 1}"),
             turned if by_length else r.Mcx, "for lateral-torsional buckling" if by_length else ""),
            ("y", getattr(r, f"My{mode + 1}"), r.Mcy, "")):
        if not moment > 0:
            continue
        found = _amplified(r, steel, axis, moment, asked) if mode < 2 else [
            Term(f"M_{{r{axis}}}", moment, "moment")]
        terms += [*found, Term(f"M_{{c{axis}}}", carries, "moment", reason)]
        parts.append(f"M_{{r{axis}}} / M_{{c{axis}}}")
    return [*_once(*terms), Term(UTILISATION, r.combined, "", _interaction(
        steel, parts, pushed, pushed / carried))]


def _interaction(steel, parts, pushed, share):
    """How H1-1a or H1-1b is written for the ``parts`` that the moments are of what is carried."""
    if len(parts) == 2 and steel.kind == TUBE:
        bent = f"√(({parts[0]})² + ({parts[1]})²)"
    else:
        bent = " + ".join(parts)
    if not pushed > 0:
        return bent or "0"
    if share >= 0.2:
        both = f"({bent})" if len(parts) == 2 and steel.kind != TUBE else bent
        return f"P_{{r}} / P_{{c}} + 8/9 {both}" if parts else "P_{r} / P_{c}"
    return f"P_{{r}} / (2 P_{{c}}){' + ' if parts else ''}{bent}"


def _amplified(r, steel, axis, moment, asked):
    """The Terms of the moment about ``axis`` once the compression has bent the member more between
    its ends: B1 times what the analysis has (A-8-3 to A-8-5)."""
    P, length, last = getattr(r, f"P{axis}"), getattr(r, f"L1{axis}"), f"M_{{r{axis}}}"
    if not (P > 0 and length > 0):
        return [Term(last, moment, "moment")]
    push = asked if P == asked.value else Term(f"P_{{r{axis}}}", P, "force")
    times = push.symbol if r.alpha == 1 else f"{r.alpha:g} {push.symbol}"
    tau, Pe1, B1, Cm = (getattr(r, name + axis) for name in ("tau", "Pe1", "B1", "Cm"))
    terms, soft = [push, Term(f"L_{{1{axis}}}", length, "length")], ""
    if tau < 1:
        soft, part = f" τ_{{b{axis}}}", f"{times} / P_{{ns}}"
        terms += [Term("P_{ns}", r.Pns, "force"),
                  Term(soft[1:], tau, "", f"4 ({part}) (1 - {part})" if tau > 0 else "0")]
    terms += [Term(f"P_{{e1{axis}}}", Pe1, "force",
                   f"0.8{soft} π² E I_{{{axis}}} / L_{{1{axis}}}²"),
              Term(f"C_{{m{axis}}}", Cm)]
    # Past the load at which it buckles, there is no such moment: see NEAREST.
    reached = not r.alpha * P < NEAREST * Pe1
    formula = (f"C_{{m{axis}}} / {1 - NEAREST:.2g}, as {push.symbol} reaches P_{{e1{axis}}}"
               if reached else
               f"C_{{m{axis}}} / (1 - {times} / P_{{e1{axis}}}), at least 1")
    return [*terms, Term(f"B_{{1{axis}}}", B1, "", formula),
            Term(f"M_{{{axis}}}", moment, "moment"),
            Term(last, B1 * moment, "moment", f"B_{{1{axis}}} M_{{{axis}}}")]


_TERMS = {"tension": _tension, "compression_strong": _compression("x"),
          "compression_weak": _compression("y"), "torsional": _torsional,
          "bending_strong": _bending("x"), "bending_weak": _bending("y"), "lateral": _lateral,
          "shear_strong": _shear("x"), "shear_weak": _shear("y"), "combined": _combined}
