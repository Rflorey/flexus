"""What a steel cross-section carries, to AISC 360-22: how slender its parts are (B4.1), and its
strength in tension (D2), bending (F2 to F8) and shear (G2 to G6).

A Steel holds the numbers of many sections of one kind at once, in arrays with a value for each.
The x axis is the one that the section is stronger about, and y the other. Unlike in Eurocode 3,
none of the strengths depends on what else acts on the section: strengths() works them all out, but
for what buckling takes from them along a member (flexus.core.design.aisc360.member). They are
nominal ones, and usable() says how much of one may be used, by LRFD or by ASD.

The kinds are I and H sections with equal flanges, round tubes and rectangular ones. Not covered are
torsion (H3), the holes of bolts and shear lag (D3), and loads that crush a web (J10).
"""

from __future__ import annotations

import math
from dataclasses import replace
from types import SimpleNamespace
from typing import NamedTuple

import numpy as np

from ...model.design import RESISTANCE
from ...sections import properties
from ...sections.shapes import box_radii
from ..curves import as_made, cornerless, how_made, listed
from ..steel import BOX, TUBE, I, Sections, over, twisting

__all__ = ["COMPACT", "NONCOMPACT", "NONSLENDER", "SLENDER", "Part", "Steel", "classes",
           "designed", "effective", "resistance", "strengths", "torsion", "usable"]

#: How a section counts by its most slender part (B4.1): in bending as one of the first three, and
#: in compression as slender or not. 0 is for what it doesn't matter to.
COMPACT, NONCOMPACT, SLENDER, NONSLENDER = 1, 2, 3, 4
#: The outer corner radius of a rectangular tube over the thickness of its wall, up to any
#: thickness, that AISC works its properties out with; and the most that a flat loses to a corner.
CORNERS, FLAT = ((math.inf, 2.0),), 1.5
#: How much of its nominal thickness the wall of a tube counts for (B4.2), but for one made to ASTM
#: A1065 or A1085.
WALL = 0.93
#: How far a round tube's D / t may go, times E / Fy (E7.2, F8).
THINNEST = 0.45
#: The part of Fy that is left for the bending stress once residual stresses are taken off.
LEFT = 0.7


def designed(section):
    """``section`` (a SectionDef) with the design thickness of its wall (B4.2), if that isn't what
    it has: a size of a European tube is called by its nominal one, and counts for WALL times
    that. AISC's own sizes have that taken off already, and what is typed is taken as it is."""
    found = listed(section)
    if (found is None or found.standard != "EN" or section.shape not in ("pipe", "box")
            or how_made(section) == "welded"):
        return section
    return replace(section, params={**section.params, "t": WALL * section.params["t"]})


class Steel(Sections):
    """The sections of one kind that are checked, by the letters of AISC 360.

    ``d`` and ``bf`` are the depth and the width (both D of a round tube), ``tw`` and ``tf`` the
    thickness of the web and of the flanges (of a tube, its wall's). ``h`` and ``b`` are the flat
    widths that Table B4.1 goes by: that of the web, less its fillets or corners, and half of an
    I's flange, or a box's between its corners. ``ends`` is how much shorter than ``d`` and ``bf``
    the parts of a box's walls are that carry a shear (G4). ``A``, ``Ix``, ``Iy``, ``J``, ``Cw``,
    ``Sx``, ``Sy``, ``Zx`` and ``Zy`` are the section's properties.

    ``Fy``, ``Fu``, ``E`` and ``G`` are the steel's, and Fu is NaN where nobody knows it.
    ``thin`` says that a round tube has so thin a wall that AISC 360 has no rules for it
    (THINNEST): it is taken as of a steel just weak enough to be within them, and Fy is that.
    ``welded`` is whether it is made of plates, and ``turned`` that it is a box wider than it is
    deep: what is called x here is its own z."""

    FIELDS = ("d", "bf", "tw", "tf", "h", "b", "ends", "A", "Ix", "Iy", "J", "Cw", "Sx", "Sy",
              "Zx", "Zy", "Fy", "Fu", "E", "G", "thin", "welded", "turned")

    @staticmethod
    def measure(kind, section, fy, called, E, nu, fu=None):
        known, made = _knows_corners(section), how_made(section)
        section = as_made(designed(section), CORNERS)
        p, worked = section.params, properties(section, nu)
        row = dict(ends=0.0, A=worked.A, Ix=worked.Iy, Iy=worked.Iz, J=worked.It,
                   Cw=worked.Iw or 0.0, Sx=worked.Wel_y, Sy=worked.Wel_z, Zx=worked.Wpl_y,
                   Zy=worked.Wpl_z, Fy=fy, Fu=math.nan if fu is None else fu, E=E,
                   G=E / (2 * (1 + nu)), thin=False, welded=made == "welded", turned=False)
        if kind == I:
            row.update(d=p["h"], bf=p["b"], tw=p["tw"], tf=p["tf"], b=p["b"] / 2,
                       h=p["h"] - 2 * p["tf"] - 2 * (p.get("r") or 0.0))
            return row
        t = p["t"]
        row.update(tw=t, tf=t)
        if kind == TUBE:
            weaker = THINNEST * E * t / p["d"]
            row.update(d=p["d"], bf=p["d"], h=p["d"], b=p["d"], thin=weaker < fy,
                       Fy=min(fy, weaker))
            return row
        outer, inner = box_radii(p)
        corner = max(t, min(outer, FLAT * t))
        row.update(d=p["h"], bf=p["b"], h=p["h"] - 2 * corner, b=p["b"] - 2 * corner,
                   ends=2 * (t + inner) if known or made == "welded" else 2 * FLAT * t)
        if row["Iy"] > row["Ix"] * (1 + 1e-9):
            for one, other in (("d", "bf"), ("h", "b"), ("Ix", "Iy"), ("Sx", "Sy"), ("Zx", "Zy")):
                row[one], row[other] = row[other], row[one]
            row["turned"] = True
        return row

    @property
    def rx(self):
        """The radius of gyration about x."""
        return np.sqrt(self.Ix / self.A)

    @property
    def ry(self):
        """The radius of gyration about y."""
        return np.sqrt(self.Iy / self.A)


def _knows_corners(section):
    """Whether anybody knows the corner radii of a rectangular tube, for G4: they were typed, or it
    is a European size. AISC doesn't count those of its own sizes as known."""
    if section.shape != "box" or cornerless(section):
        return False
    found = listed(section)
    return found.standard == "EN" if found is not None else (
        "ro" in section.params or "ri" in section.params)


def usable(design, what):
    """What the nominal strength of a kind, ``what`` of RESISTANCE, is multiplied by to give what
    may be used of it: φ for LRFD, and for ASD, which divides it by Ω, 1 / Ω."""
    phi, omega = RESISTANCE[what]
    return phi if design.code == "aisc-lrfd" else 1 / omega


# ---- how slender the parts are ---------------------------------------------------------------

class Part(NamedTuple):
    """How slender a part of a section is: its width over its thickness, λ (``slender``), the most
    for it to be ``compact``, λp, and the most for it to be ``noncompact``, λr (Table B4.1b)."""

    slender: np.ndarray
    compact: np.ndarray
    noncompact: np.ndarray

    @property
    def cls(self):
        """COMPACT, NONCOMPACT or SLENDER."""
        return (COMPACT + np.greater(self.slender, self.compact * (1 + 1e-9)).astype(int)
                + np.greater(self.slender, self.noncompact * (1 + 1e-9)))

    @property
    def way(self):
        """How far it is from the first limit to the second: 0 at one and 1 at the other."""
        return (self.slender - self.compact) / (self.noncompact - self.compact)


def _between(part, most, least, beyond):
    """A nominal moment that is ``most`` while the ``part`` is compact, falls in a straight line to
    ``least`` as it gets as slender as a noncompact one can be, and is ``beyond`` past that."""
    return np.select([part.cls == COMPACT, part.cls == NONCOMPACT],
                     [most, most - (most - least) * part.way], beyond)


# ---- the strengths -----------------------------------------------------------------------------

def strengths(steel, design):
    """What the sections of ``steel`` carry, to the project's ``design`` (LRFD or ASD): a namespace
    of nominal strengths, named as AISC names them, and of what may be used of each (``c``
    for ``n``).

    ``Pct`` is what may be used in tension (D2), whether the steel ``breaks`` before it yields all
    over or not. ``Mnx`` and ``Mny`` are those in bending without
    lateral-torsional buckling, and ``Mpx`` and ``Mpy`` those without buckling of any kind;
    ``flange`` and ``web`` say how slender the parts are in bending about x, and ``flange_y`` and
    ``web_y`` about y, where a box's web is what its flange was. ``Vnx`` is the strength in the
    shear that goes with bending about x, along the depth, and ``Vny`` in that along the width.
    ``limit_f`` and ``limit_w`` are how slender a flange and a web may be to be nonslender in
    compression (Table B4.1a), and ``slim`` says that one of them is more so.

    For lateral-torsional buckling it has ``Lp`` and ``Lr``, the lengths up to which the section
    has all of ``Mpx`` and beyond which it buckles while it is elastic, and ``Mr``, what it has
    at the second."""
    r = SimpleNamespace(design=design, root=np.sqrt(steel.E / steel.Fy))
    _pulled(steel, r)
    {I: _bent_i, TUBE: _bent_tube, BOX: _bent_box}[steel.kind](steel, r)
    {I: _sheared_i, TUBE: _sheared_tube, BOX: _sheared_box}[steel.kind](steel, r)
    bends = usable(design, "Compression and bending")
    r.Mcx, r.Mcy = bends * r.Mnx, bends * r.Mny
    return r


def _pulled(steel, r):
    """D2: the steel yields all over, or breaks. It breaks at the holes of bolts, which Flexus
    doesn't know of, so that is for a section without any."""
    r.Pn_yields, r.Pn_breaks = steel.Fy * steel.A, steel.Fu * steel.A
    yields = usable(r.design, "Tension, yielding") * r.Pn_yields
    breaks = usable(r.design, "Tension, net section") * r.Pn_breaks
    r.breaks = breaks < yields  # not if nobody knows Fu
    r.Pct = np.where(r.breaks, breaks, yields)


def _bent_i(steel, r):
    """F2 to F5 about x, by how slender the web and the flanges are, and F6 about y."""
    E, Fy, root = steel.E, steel.Fy, r.root
    slender = steel.h / steel.tw
    r.kc = np.clip(4 / np.sqrt(slender), 0.35, 0.76)
    r.flange = Part(steel.b / steel.tf, 0.38 * root,
                    np.where(steel.welded, 0.95 * np.sqrt(r.kc * E / (LEFT * Fy)), root))
    r.web = web = Part(slender, 3.76 * root, 5.70 * root)
    r.limit_f = np.where(steel.welded, 0.64 * np.sqrt(r.kc) * root, 0.56 * root)
    r.limit_w = 1.49 * root
    r.slim = (r.flange.slender > r.limit_f * (1 + 1e-9)) | (slender > r.limit_w * (1 + 1e-9))

    Mp, My = Fy * steel.Zx, Fy * steel.Sx
    r.aw = steel.h * steel.tw / (steel.bf * steel.tf)
    # F4: a noncompact web gives less than the plastic moment, by its slenderness.
    least = np.minimum(Mp, 1.6 * My)
    r.Rpc = least / My - (least / My - 1) * web.way
    # F5: a slender one bends out of the way, and leaves more to the compression flange.
    aw = np.minimum(r.aw, 10.0)
    r.Rpg = np.where(web.cls == SLENDER,
                     1 - aw / (1200 + 300 * aw) * (slender - 5.70 * root), 1.0)
    r.Mpx = np.select([web.cls == COMPACT, web.cls == NONCOMPACT], [Mp, r.Rpc * My], r.Rpg * My)
    r.Mr = LEFT * My * r.Rpg
    r.Mnx = np.minimum(r.Mpx, _between(r.flange, r.Mpx, r.Mr, r.Rpg * 0.9 * E * r.kc * steel.Sx
                                       / r.flange.slender**2))

    r.ho = steel.d - steel.tf
    r.rts = np.sqrt(np.sqrt(steel.Iy * steel.Cw) / steel.Sx)
    r.rt = steel.bf / np.sqrt(12 * (1 + r.aw / 6))
    r.radius = np.where(web.cls == COMPACT, r.rts, r.rt)
    r.twist = np.where(web.cls == SLENDER, 0.0, steel.J / (steel.Sx * r.ho))
    r.Lp = np.where(web.cls == COMPACT, 1.76 * steel.ry * root, 1.1 * r.rt * root)
    part = LEFT * Fy / E
    r.Lr = np.where(web.cls == SLENDER, math.pi * r.rt / np.sqrt(part), 1.95 * r.radius / part
                    * np.sqrt(r.twist + np.sqrt(r.twist**2 + 6.76 * part**2)))

    r.flange_y, r.web_y = Part(r.flange.slender, 0.38 * root, root), None
    My = Fy * steel.Sy
    r.Mpy = np.minimum(Fy * steel.Zy, 1.6 * My)
    # In F6-4 the edition of 2022 has 0.70 where those before it had 0.69.
    r.Mny = np.minimum(r.Mpy, _between(r.flange_y, r.Mpy, LEFT * My,
                                       0.70 * E * steel.Sy / r.flange.slender**2))


def _bent_tube(steel, r):
    """F8, the same about any axis."""
    slender, by = steel.d / steel.tw, steel.E / steel.Fy
    r.flange = r.flange_y = Part(slender, 0.07 * by, 0.31 * by)
    r.web = r.web_y = None
    r.limit_f = r.limit_w = 0.11 * by
    r.slim = slender > r.limit_f * (1 + 1e-9)
    r.Mpx = r.Mpy = steel.Fy * steel.Zx
    found = np.select([r.flange.cls == COMPACT, r.flange.cls == NONCOMPACT],
                      [r.Mpx, (0.021 * steel.E / slender + steel.Fy) * steel.Sx],
                      0.33 * steel.E / slender * steel.Sx)
    r.Mnx = r.Mny = np.minimum(r.Mpx, found)
    r.Mr, r.Lp, r.Lr = r.Mpx, np.inf + 0 * r.Mpx, np.inf + 0 * r.Mpx


def _bent_box(steel, r):
    """F7, about each axis."""
    root, E, Fy = r.root, steel.E, steel.Fy
    r.limit_f = r.limit_w = np.where(steel.welded, 1.49, 1.40) * root
    r.slim = np.maximum(steel.b, steel.h) / steel.tf > r.limit_f * (1 + 1e-9)
    with np.errstate(divide="ignore", invalid="ignore"):  # a wall may be nothing but its corners
        x = _bent_box_about(steel, root, steel.b, steel.h, steel.d, steel.Ix, steel.Sx, steel.Zx)
        y = _bent_box_about(steel, root, steel.h, steel.b, steel.bf, steel.Iy, steel.Sy, steel.Zy)
    r.Mpx, r.Mnx, r.flange, r.web, r.bex, r.Sex, r.Rpgx = x
    r.Mpy, r.Mny, r.flange_y, r.web_y, r.bey, r.Sey, r.Rpgy = y
    r.Mr = LEFT * Fy * steel.Sx
    r.stiff = E * np.sqrt(steel.J * steel.A) * steel.ry
    r.Lp, r.Lr = 0.13 * r.stiff / r.Mpx, 2 * r.stiff / r.Mr


def _bent_box_about(steel, root, b, h, deep, inertia, S, Z):
    """What F7 gives a box about the axis that its flanges, ``b`` flat, are the furthest from and
    its webs, ``h`` flat, go across, ``deep`` over all: Mp, Mn, the Parts, how much of the width
    of the flange in compression acts and what is left of S with that, and how much a slender web
    leaves, Rpg."""
    E, Fy, t, welded = steel.E, steel.Fy, steel.tf, steel.welded
    flange = Part(b / t, 1.12 * root, np.where(welded, 1.49, 1.40) * root)
    web = Part(h / t, 2.42 * root, 5.70 * root)
    Mp, My = Fy * Z, Fy * S
    # What a slender flange has of its width that doesn't buckle, and what that leaves of S.
    acts = 1.92 * t * root * (1 - np.where(welded, 0.34, 0.38) * root / flange.slender)
    be = np.where(flange.cls == SLENDER, np.minimum(acts, b), b)
    lost, arm = (b - be) * t, (deep - t) / 2
    shift = lost * arm / (steel.A - lost)
    left = inertia - lost * (arm**2 + t**2 / 12) - (steel.A - lost) * shift**2
    Se = np.where(lost > 0, left / (deep / 2 + shift), S)
    aw = np.minimum(2 * h / b, 10.0)
    Rpg = np.where(web.cls == SLENDER, 1 - aw / (1200 + 300 * aw) * (web.slender - 5.70 * root),
                   1.0)
    # F7 has nothing for a slender web with a slender flange: what both leave counts.
    slender = Rpg * np.minimum(Fy * Se, 0.9 * E * 4 / flange.slender**2 * S)
    Mn = np.minimum(_between(flange, Mp, My, Fy * Se), _between(web, Mp, My, slender))
    return Mp, np.minimum(Mn, Mp), flange, web, be, Se, Rpg


# ---- shear -------------------------------------------------------------------------------------

def _buckles(slender, stiff):
    """Cv2 of G2.2: how much of its strength in yielding a web has in shear, by how ``slender`` it
    is and √(kv E / Fy), ``stiff``."""
    with np.errstate(divide="ignore"):  # a wall that carries nothing
        return np.select([slender <= 1.10 * stiff, slender <= 1.37 * stiff],
                         [1.0, 1.10 * stiff / slender], 1.51 * stiff**2 / slender**2)


def _sheared_i(steel, r):
    """G2.1 for the web, without stiffeners, and G6 for the flanges."""
    slender, most = steel.h / steel.tw, 0.6 * steel.Fy
    r.kvx, r.kvy = 5.34, 1.2
    # Most rolled webs are so stocky that a higher φ holds (G2.1(a)).
    r.stocky = ~steel.welded & (slender <= 2.24 * r.root)
    r.Awx, r.Awy = steel.d * steel.tw, 2 * steel.bf * steel.tf
    r.Cvx = np.where(r.stocky, 1.0,
                     np.minimum(1.10 * math.sqrt(r.kvx) * r.root / slender, 1.0))
    r.Cvy = _buckles(r.flange.slender, math.sqrt(r.kvy) * r.root)
    r.Vnx, r.Vny = most * r.Awx * r.Cvx, most * r.Awy * r.Cvy
    shears = usable(r.design, "Shear")
    r.Vcx = np.where(r.stocky, usable(r.design, "Shear in most rolled I shapes"), shears) * r.Vnx
    r.Vcy = shears * r.Vny


def _sheared_box(steel, r):
    """G4, along either pair of walls. What carries the shear is the wall between the other two,
    less the inner radius of the corner at each end."""
    most, shears = 0.6 * steel.Fy, usable(r.design, "Shear")
    r.stocky = np.zeros(np.shape(steel.h), dtype=bool)
    r.kvx = r.kvy = 5.0
    stiff = math.sqrt(r.kvx) * r.root
    r.hx, r.hy = (np.maximum(side - steel.ends, 0.0) for side in (steel.d, steel.bf))
    r.Awx, r.Awy = 2 * r.hx * steel.tw, 2 * r.hy * steel.tf
    r.Cvx, r.Cvy = _buckles(r.hx / steel.tw, stiff), _buckles(r.hy / steel.tf, stiff)
    r.Vnx, r.Vny = most * r.Awx * r.Cvx, most * r.Awy * r.Cvy
    r.Vcx, r.Vcy = shears * r.Vnx, shears * r.Vny


def _sheared_tube(steel, r):
    """G5: of its two formulas for when the wall buckles, the one that doesn't go by the length,
    which is the lower one for all but short tubes."""
    r.stocky = np.zeros(np.shape(steel.h), dtype=bool)
    r.Fcr = np.minimum(0.78 * steel.E / (steel.d / steel.tw)**1.5, 0.6 * steel.Fy)
    r.Vnx = r.Vny = r.Fcr * steel.A / 2
    r.Vcx = r.Vcy = usable(r.design, "Shear") * r.Vnx


def resistance(steel, N, Vx, Vy, Mx, My, design):
    """The checks of the sections of ``steel`` under the forces on them: ``N``, tension positive,
    the moments ``Mx`` and ``My``, and the shears ``Vx`` and ``Vy`` that go with bending about x
    and about y, whichever way.

    Returns what strengths() gives, with what each force is of what may be used of the
    strength: ``tension`` (D2), ``bending_strong`` and ``bending_weak`` (F2 to F8), and
    ``shear_strong`` and ``shear_weak`` (G2 to G6). A round tube's moments, and its shears, are
    taken together: in those of the strong axis, with 0 for the others. ``cls`` has how the
    section counts in each of them, by the same names."""
    r = strengths(steel, design)
    Vx, Vy, Mx, My = r.each_Vx, r.each_Vy, r.each_Mx, r.each_My = (
        np.abs(Vx), np.abs(Vy), np.abs(Mx), np.abs(My))
    if steel.kind == TUBE:
        Mx, Vx = np.hypot(Mx, My), np.hypot(Vx, Vy)
        My, Vy = np.zeros_like(Mx), np.zeros_like(Vx)
    r.N, r.Vx, r.Vy, r.Mx, r.My = N, Vx, Vy, Mx, My
    r.tension = over(N, r.Pct)
    r.bending_strong, r.bending_weak = over(Mx, r.Mcx), over(My, r.Mcy)
    r.shear_strong, r.shear_weak = over(Vx, r.Vcx), over(Vy, r.Vcy)
    strong, weak = classes(steel, r)
    r.cls = dict(tension=0, bending_strong=strong, bending_weak=weak, shear_strong=0, shear_weak=0)
    return r


def torsion(steel, T, design):
    """The largest shear stress of the torsion ``T`` in the sections of ``steel``, as a part of what
    the ``design`` lets it be in shear, 0.6 Fy times φ or over Ω: that of uniform (St. Venant)
    torsion alone. No check has it: it is there to tell where torsion counts."""
    stress = twisting(steel.kind, T, steel.d, steel.bf, np.maximum(steel.tw, steel.tf), steel.J)
    return stress / (usable(design, "Shear") * 0.6 * steel.Fy)


# ---- compression ---------------------------------------------------------------------------------

def effective(steel, r, Fn):
    """Ae of E7: how much of the area of the sections of ``steel`` acts in compression at the
    stress ``Fn``, at which they buckle as a whole, with how much of the width ``b`` of each
    flange and of ``h`` of the web that has: (Ae, be, he). ``r`` is what strengths() gave."""
    if steel.kind == TUBE:
        part = np.where(r.slim, 0.038 * steel.E / (steel.Fy * steel.d / steel.tw) + 2 / 3, 1.0)
        return np.minimum(part, 1.0) * steel.A, steel.b, steel.h
    if steel.kind == I:
        flange, web, flanges, webs = (0.22, 1.49), (0.18, 1.31), 4, 1
    else:
        flange = web = (np.where(steel.welded, 0.18, 0.20), np.where(steel.welded, 1.31, 1.38))
        flanges = webs = 2
    be = _acts(steel.b, steel.tf, r.limit_f, *flange, steel.Fy, Fn)
    he = _acts(steel.h, steel.tw, r.limit_w, *web, steel.Fy, Fn)
    lost = flanges * (steel.b - be) * steel.tf + webs * (steel.h - he) * steel.tw
    return steel.A - lost, be, he


def _acts(wide, thick, limit, c1, c2, Fy, Fn):
    """How much of a part's width acts (E7-2 and E7-3): all of it, up to the slenderness ``limit``
    at Fy, and up to more at a lower stress."""
    slender = wide / thick
    with np.errstate(divide="ignore", invalid="ignore"):  # a wall may be nothing but its corners
        root = np.sqrt((c2 * limit / slender)**2 * Fy / Fn)  # √(Fel / Fn)
        return np.where(slender <= limit * np.sqrt(Fy / Fn) * (1 + 1e-9), wide,
                        np.minimum(wide * (1 - c1 * root) * root, wide))


def classes(steel, r):
    """What the section counts as in bending about x and about y: COMPACT, NONCOMPACT or SLENDER, by
    the most slender of its parts."""
    return tuple(part.cls if web is None else np.maximum(part.cls, web.cls)
                 for part, web in ((r.flange, r.web), (r.flange_y, r.web_y)))
