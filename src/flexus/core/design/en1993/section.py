"""What a steel cross-section carries, to EN 1993-1-1: its class (5.5) and its resistance to the
forces on it (6.2).

A Steel holds the numbers of many sections of one kind at once, in arrays with a value for each,
and the functions take the forces on them in arrays too, in N and N m: a value for each section,
or with Steel.over one for each point along each member in each combination. The y axis is the
one that the section is stronger about. Tension is positive; which way the moments and the shears
act doesn't matter, as every section that is covered is the same about both its axes.

The kinds are I and H sections with equal flanges, round tubes and rectangular ones.

A section of class 4 has a part so slender that it buckles before any of the steel yields. It is
taken as made of a weaker steel, just weak enough to put it in class 3 (lowered()), as 5.5.2(9)
allows. What it carries of a moment goes by the parts that this moment compresses
(lowered_alone()): an axial force that is next to nothing takes little off it, though it can put a
slender web in class 4. For a length that buckles, 5.5.2(10) doesn't allow that. The steel keeps
its strength there, and only what still acts of the section counts (effective(), EN 1993-1-5).
Torsion isn't covered, nor are the holes of bolts.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import NamedTuple

import numpy as np

from ...sections import properties
from ...sections.shapes import box_radii
from ..curves import ALPHA, as_made, buckling_curves, how_made

__all__ = ["BOX", "I", "KINDS", "TUBE", "Effective", "Part", "Steel", "class_of", "effective",
           "lowered", "lowered_alone", "over", "parts", "resistance", "slender_webs", "torsion"]

#: The kinds of section: I and H, round tube, and rectangular tube; and that of each shape.
I, TUBE, BOX = "i", "tube", "box"
KINDS = {"i": I, "pipe": TUBE, "box": BOX}
#: η of 6.2.6: 1.0, which the code calls conservative. EN 1993-1-5 recommends up to 1.2.
ETA = 1.0
#: The slenderness h_w / t_w of a web, over ε, up to which it yields in shear before it buckles
#: (6.2.6(6)).
STOCKY = 72 / ETA


class Steel:
    """The sections of one ``kind`` (I, TUBE or BOX) that are checked: each of FIELDS an array with
    a value for each section, in SI units.

    ``h`` and ``b`` are the depth and width (both the diameter of a round tube), ``tw`` and ``tf``
    the thickness of the web and of the flanges (of a tube, its wall's), and ``web`` and
    ``flange`` the flat widths c of Table 5.2: of the web, and of a box's flange, or of the part
    of an I's that stands out on each side. ``hw`` is the depth of the web between the flanges
    and ``bw`` a box's width between its webs. ``Avz`` and ``Avy`` are the shear areas for shear
    along z and along y (6.2.6(3)). ``A``, ``Iy``, ``Iz``, ``It``, ``Iw``, ``Wel_y``, ``Wel_z``,
    ``Wpl_y`` and ``Wpl_z`` are the section's properties.

    ``fy``, ``E`` and ``G`` are the steel's and ``eps`` is ε. ``alpha_y`` and ``alpha_z`` are the
    imperfection factors of the buckling curves (Table 6.1), ``plain_y`` and ``plain_z`` those of
    the same section in a steel weaker than S460, and ``alpha_lt`` and ``alpha_ltr`` those for
    lateral-torsional buckling: in the general case (Table 6.4), and as a rolled section or a
    welded one like it (Table 6.5), NaN for a box, which isn't in it. ``curves`` are the letters
    of alpha_y, alpha_z, alpha_lt and alpha_ltr, "" for none. ``welded`` is whether it is made of
    plates, and ``turned`` that it is a box wider than it is deep: what is called y here is its
    z."""

    FIELDS = ("h", "b", "tw", "tf", "web", "flange", "hw", "bw", "Avz", "Avy", "A", "Iy", "Iz",
              "It", "Iw", "Wel_y", "Wel_z", "Wpl_y", "Wpl_z", "fy", "E", "G", "eps", "alpha_y",
              "alpha_z", "plain_y", "plain_z", "alpha_lt", "alpha_ltr", "welded", "turned")

    def __init__(self, kind, curves, **arrays):
        self.kind, self.curves = kind, curves
        for name in self.FIELDS:
            setattr(self, name, arrays[name])

    @classmethod
    def of(cls, kind, rows):
        """The Steel of ``rows``, each (SectionDef, fy, the fy that its grade is called by, E, ν)
        of a section of ``kind``: that of the grade's thinnest parts says whether it is S460,
        which has buckling curves of its own."""
        found = [_MEASURES[kind](*row) for row in rows]
        return cls(kind, [row["curves"] for row in found],
                   **{name: np.array([row[name] for row in found]) for name in cls.FIELDS})

    def take(self, rows):
        """The Steel of the sections in ``rows`` (their places here), each as often as it is in
        them."""
        return Steel(self.kind, [self.curves[row] for row in rows],
                     **{name: getattr(self, name)[rows] for name in self.FIELDS})

    def over(self, axes):
        """The same, for forces with ``axes`` more dimensions after the sections'."""
        return Steel(self.kind, self.curves, **{
            name: getattr(self, name).reshape(getattr(self, name).shape + (1,) * axes)
            for name in self.FIELDS})


def _common(section, fy, called, E, nu):
    section = as_made(section)
    worked = properties(section, nu)
    row = {name: getattr(worked, name) for name in ("A", "Iy", "Iz", "It", "Wel_y", "Wel_z",
                                                    "Wpl_y", "Wpl_z")}
    plain_y, plain_z = (ALPHA[letter] for letter in buckling_curves(section, 235e6))
    row.update(Iw=worked.Iw or 0.0, fy=fy, E=E, G=E / (2 * (1 + nu)),
               eps=math.sqrt(235e6 / fy), plain_y=plain_y, plain_z=plain_z,
               welded=how_made(section) == "welded", turned=False)
    return row, section.params, buckling_curves(section, called)


def _curved(row, *letters):
    """``row`` with the ``letters`` of its four buckling curves, and their factors."""
    alphas = [ALPHA.get(letter, math.nan) for letter in letters]
    row.update(zip(("alpha_y", "alpha_z", "alpha_lt", "alpha_ltr"), alphas, strict=True),
               curves=letters)
    return row


def _measure_i(section, *steel):
    row, p, curves = _common(section, *steel)
    h, b, tw, tf, r = p["h"], p["b"], p["tw"], p["tf"], p.get("r") or 0.0
    hw, slim = h - 2 * tf, h / b <= 2 * (1 + 1e-9)
    shear = ETA * hw * tw
    if not row["welded"]:
        shear = max(row["A"] - 2 * b * tf + (tw + 2 * r) * tf, shear)
    row.update(h=h, b=b, tw=tw, tf=tf, web=hw - 2 * r, flange=(b - tw) / 2 - r, hw=hw, bw=b,
               Avz=shear, Avy=2 * b * tf)
    if row["welded"]:
        return _curved(row, *curves, *(("c", "c") if slim else ("d", "d")))
    return _curved(row, *curves, *(("a", "b") if slim else ("b", "c")))


def _measure_tube(section, *steel):
    row, p, curves = _common(section, *steel)
    d, t = p["d"], p["t"]
    shear = 2 * row["A"] / math.pi
    row.update(h=d, b=d, tw=t, tf=t, web=d, flange=0.0, hw=d - 2 * t, bw=d - 2 * t, Avz=shear,
               Avy=shear, Iw=0.0)
    return _curved(row, *curves, "", "")


def _measure_box(section, *steel):
    row, p, curves = _common(section, *steel)
    h, b, t, area = p["h"], p["b"], p["t"], row["A"]
    corner = max(t, min(box_radii(p)[0], 1.5 * t))  # flat between the corners, up to b - 3 t
    hw, bw = h - 2 * t, b - 2 * t
    shear = ((ETA * 2 * hw * t, 2 * bw * t) if row["welded"] else
             (area * h / (b + h), area * b / (b + h)))
    row.update(h=h, b=b, tw=t, tf=t, web=h - 2 * corner, flange=b - 2 * corner, hw=hw, bw=bw,
               Avz=shear[0], Avy=shear[1])
    if row["Iz"] > row["Iy"] * (1 + 1e-9):
        for one, other in (("h", "b"), ("web", "flange"), ("hw", "bw"), ("Avz", "Avy"),
                           ("Iy", "Iz"), ("Wel_y", "Wel_z"), ("Wpl_y", "Wpl_z"),
                           ("plain_y", "plain_z")):
            row[one], row[other] = row[other], row[one]
        row["turned"], curves = True, curves[::-1]
    return _curved(row, *curves, "d", "")


_MEASURES = {I: _measure_i, TUBE: _measure_tube, BOX: _measure_box}


def over(top, bottom):
    """``top`` / ``bottom``, neither negative: 0 where there is nothing on top, and inf where
    there is and nothing is below. What isn't a number stays so, and passes no check."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(top <= 0, 0.0, top / np.maximum(bottom, 0.0))


# ---- the class ----------------------------------------------------------------------------

class Part(NamedTuple):
    """One of the flat parts of a section, or the wall of a round tube, under the forces on it:
    its ``slenderness`` c/t (d/t), the ``limits`` of it for classes 1, 2 and 3, and the largest
    ``stress`` that compresses it while all is elastic (Pa; 0 or less for one in tension, which
    has no limits). ``second`` is the limit for class 2 that it has as soon as any of it is
    compressed. ``wall`` says it is a round tube's, whose limits go by ε²."""

    name: str
    slenderness: np.ndarray
    limits: tuple
    stress: np.ndarray
    second: np.ndarray
    wall: bool = False


def parts(steel, N, My, Mz, strength):
    """The Parts of the sections of ``steel`` under the forces ``N`` (tension positive), ``My``
    and ``Mz`` (not negative). ``strength`` is fy / γM0."""
    push, bend_y, bend_z = -N / steel.A, My / steel.Wel_y, Mz / steel.Wel_z
    if steel.kind == TUBE:
        stress, square = push + np.hypot(bend_y, bend_z), steel.eps**2
        return [_part("wall", steel.h / steel.tw, (50 * square, 70 * square, 90 * square), stress,
                      True)]
    if steel.kind == I:
        stress, eps = push + bend_y + bend_z, steel.eps
        flange = _part("flange", steel.flange / steel.tf, (9 * eps, 10 * eps, 14 * eps), stress)
        tilt = My / steel.Iy * steel.web / 2
        return [_internal("web", steel, steel.web, steel.tw, push, tilt, 0.0,
                          (1 - N / (steel.web * steel.tw * strength)) / 2), flange]
    wide, deep = steel.b - steel.tw, steel.h - steel.tf
    web = _pressed(N / strength, My, Mz, steel.web, steel.tw, wide, deep, steel.Wpl_y)
    flat = _pressed(N / strength, Mz, My, steel.flange, steel.tf, deep, wide, steel.Wpl_z)
    return [_internal("web", steel, steel.web, steel.tw, push, My / steel.Iy * steel.web / 2,
                      bend_z, web),
            _internal("flange", steel, steel.flange, steel.tf, push,
                      Mz / steel.Iz * steel.flange / 2, bend_y, flat)]


def _part(name, slenderness, limits, stress, wall=False):
    masked = tuple(np.where(stress > 0, limit, np.inf) for limit in limits)
    return Part(name, slenderness, masked, stress, limits[1], wall)


def _pressed(N, own, other, wide, thick, lever, deep, modulus):
    """α of the more compressed one of a box's two webs, each ``wide`` and ``thick``, once the box
    is plastic: under the axial force ``N``, tension positive, with the moments ``own``, in the
    webs' plane, and ``other``, across it, grown in proportion. N is over the strength of the
    steel, ``lever`` is the distance between the webs, ``deep`` that between the flanges, and
    ``modulus`` the plastic one for ``own``. Of a box's two flanges it says the same, with the
    moments changed about.

    The line at which the stress changes over crosses one web ``skew`` lower than the other. Their
    difference carries the other moment, t skew lever; the axial force moves both crossings by
    N / (4 t); and each takes t times its distance from the middle, squared, off the moment in
    the webs' plane. Where the line crosses the flanges instead, all of the web is compressed, and
    this comes to 1 or more. A tension can move the line past the end of the other web:
    _cornered() is for that.

    That is where the line crosses the middle of the web's thickness. It is at a slope, so more
    of the web's outer face is compressed than that, and α is the outer face's. So it is no
    less than the middle's of the real box, whose corners are round and walls thick."""
    both = (own > 0) & (other > 0)
    push = -N / (2 * thick)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(both, other / own, 0.0)
    room = np.maximum(modulus / thick - push**2 / 2, 0.0)
    skew = 2 * ratio * room / (lever + np.sqrt(lever**2 + 2 * ratio**2 * room))
    past = both & (N > 0) & (skew - push > deep)
    crossed = (1 + (push + skew * (1 + thick / lever)) / wide) / 2
    if not np.any(past):
        return crossed
    return np.where(past, _cornered(-push, ratio, wide, thick, lever, deep), crossed)


def _cornered(pull, ratio, wide, thick, lever, deep):
    """The same where a tension leaves only one corner of the box compressed: some of a web and
    some of the flange that it meets. ``pull`` is N / (2 t), and ``ratio`` the moment across the
    webs' plane over the one in it.

    The lengths of the two that are compressed come to deep + lever - pull. With z for how far
    over the middle the line crosses the web, the two moments of those lengths are in the
    ``ratio`` for one z, by a quadratic equation. All of the web is compressed where the line
    crosses both flanges, and where it is so nearly along the web that nothing is left for the
    flange: then it goes down inside the web's thickness, and presses all of its outer face."""
    rest = deep / 2 + lever - pull
    a, b = ratio - 1, 2 * rest + ratio * deep
    c = lever * (deep / 2 + rest) - rest**2 - ratio * deep * (deep / 4 + rest)
    root = np.sqrt(np.maximum(b**2 - 4 * a * c, 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(b >= 0, 2 * c / (b + root), (b - root) / (2 * a))
        web, flange = deep / 2 - z, rest + z
        face = web * thick / (2 * flange)  # how much further it is compressed on its outer face
    left = lever - pull
    whole = (left > 0) & (ratio * deep * left >= lever * deep + pull * left)
    return np.where(whole | ~(flange > 0), 1.0, 0.5 + (face - z) / wide)


def _internal(name, steel, wide, thick, push, tilt, side, pressed):
    """The Part of ``wide`` flat between two others (Table 5.2, sheet 1), ``thick``. While all is
    elastic, the axial force stresses it by ``push``, the moment in its own plane by up to
    ``tilt`` at its edges, one way at each, and the other moment by ``side`` all over: the most
    compressed one of two is meant.

    ``pressed`` is α, how much of it is compressed once the section is plastic, for the axial force
    as it is and moments that have grown until then: what 6.2.9.1 compares the moments with (SCI
    P362 and ECCS publication 119 take it so). ψ is for the stresses that the forces cause as
    they are, and a part has to be of class 3 by that to be of any class below it: a moment that
    is next to nothing doesn't make a column's web any better."""
    most, least = push + tilt + side, push - tilt + side
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(most > 0, np.clip(least / most, -1e6, 1.0), 1.0)
        part = np.where(tilt > 0, np.clip(pressed, 1e-6, 1.0), 1.0)
        one = np.where(part > 0.5, 396 / (13 * part - 1), 36 / part)
        two = np.where(part > 0.5, 456 / (13 * part - 1), 41.5 / part)
        three = np.where(ratio > -1, 42 / (0.67 + 0.33 * ratio),
                         62 * (1 - ratio) * np.sqrt(np.maximum(-ratio, 0.0)))
    limits = [np.minimum(limit, three) * steel.eps for limit in (one, two, three)]
    return _part(name, wide / thick, limits, most)


def class_of(found):
    """The class of the sections whose Parts are ``found``: that of the worst part, 1 to 4."""
    worst = 1
    for part in found:
        slender = part.slenderness * (1 - 1e-9)
        one, two, three = part.limits
        worst = np.maximum(worst, np.where(slender <= one, 1, np.where(
            slender <= two, 2, np.where(slender <= three, 3, 4))))
    return worst


def lowered(found):
    """How much of the steel's strength sections with the Parts ``found`` may use: all of it, 1, in
    classes 1 to 3, and in class 4 as much as would put their most slender part in class 3, which
    a part is in up to a slenderness that goes by 1 / √fy, or 1 / fy for the wall of a round
    tube."""
    least = 1.0
    for part in found:
        least = np.minimum(least, _spare(part))
    return least


def lowered_alone(steel, least, strength):
    """The same for what sections of class 4 carry of a moment about y, and of one about z: all that
    puts them in class 3 under that moment alone, as the code has the effective modulus of one
    (6.2.9.3(2)); or ``least``, what does so under all the forces on them, if that is more.
    ``strength`` is fy / γM0."""
    none = np.zeros_like(steel.A)
    return (np.maximum(least, lowered(parts(steel, none, steel.Wel_y * strength, none, strength))),
            np.maximum(least, lowered(parts(steel, none, none, steel.Wel_z * strength, strength))))


def _spare(part):
    spare = part.limits[2] / np.maximum(part.slenderness * (1 - 1e-9), 1e-9)
    return spare if part.wall else spare**2


# ---- what acts of a slender section -------------------------------------------------------

class Effective(NamedTuple):
    """What still acts of sections of class 4 in lengths that buckle, each a part of the whole, up
    to 1: how much of the ``strength`` of the steel, of the area ``A`` under a compression alone,
    and of the elastic moduli ``Wel_y`` and ``Wel_z``, each under its own moment alone. ``web``
    and ``flange`` are ρ of these parts under the compression."""

    strength: np.ndarray
    A: np.ndarray
    Wel_y: np.ndarray
    Wel_z: np.ndarray
    web: np.ndarray
    flange: np.ndarray


def effective(steel):
    """The Effective of the sections of ``steel``, by the effective widths of EN 1993-1-5, 4.4. They
    go by all the strength of the steel, so they are the same under any forces.

    Every part loses what doesn't act of it by that, even one that is of class 3 by itself. The
    wall of a round tube isn't flat, and EN 1993-1-5 isn't for it: such a tube is taken as made of
    a weaker steel here too (lowered())."""
    one = np.ones_like(steel.A)
    if steel.kind == TUBE:
        weaker = lowered(parts(steel, -one, 0 * one, 0 * one, steel.fy))
        return Effective(weaker, one, one, one, one, one)
    slim_web, slim_flange = steel.web / steel.tw, steel.flange / steel.tf
    web = _between(slim_web, steel.eps, 1.0)
    flange = (_standing(slim_flange, steel.eps, 0.43) if steel.kind == I else
              _between(slim_flange, steel.eps, 1.0))
    # What one web and one flat part of a flange lose of their areas.
    of_web, of_flange = (1 - web) * steel.web * steel.tw, (1 - flange) * steel.flange * steel.tf
    if steel.kind == I:
        lost = of_web + 4 * of_flange
        about_y = _bent(steel, 2 * of_flange, 1, steel.h, steel.tf, steel.web, steel.tw, steel.Iy)
        about_z = _tips(steel)
    else:
        lost = 2 * of_web + 2 * of_flange
        about_y = _bent(steel, of_flange, 2, steel.h, steel.tf, steel.web, steel.tw, steel.Iy)
        about_z = _bent(steel, of_web, 2, steel.b, steel.tw, steel.flange, steel.tf, steel.Iz)
    return Effective(one, 1 - lost / steel.A, about_y, about_z, web, flange)


def _bent(steel, lost, webs, deep, flange, wide, web, inertia):
    """How much acts of an elastic modulus under its moment alone. The compressed flange, which is
    ``flange`` thick, loses the area ``lost``, and that moves the axis that the section bends
    about away from it. Then the ``webs``, each ``wide`` and ``web`` thick, lose what doesn't act
    of them with the stresses that go with that axis (4.4(3)). ``deep`` is the section's depth
    and ``inertia`` the whole one's."""
    wide, arm = np.maximum(wide, 0.0), (deep - flange) / 2
    low = lost * arm / (steel.A - lost)  # how far the axis moves
    edge = np.maximum(wide / 2 + low, 1e-9)
    ratio = np.clip((low - wide / 2) / edge, -1.0, 1.0)
    acts, pressed = _between(wide / web, steel.eps, ratio), np.where(ratio < 0, edge, wide)
    hole = (1 - acts) * pressed
    # Some of what acts is at the compressed edge, and the rest beyond the hole (Table 4.1).
    first = np.where(ratio < 0, 0.4, 2 / (5 - ratio)) * acts * pressed
    middle, gone = (wide - hole) / 2 - first, webs * web * hole
    left = steel.A - lost - gone
    low = (lost * arm + gone * middle) / left
    stiff = (inertia - lost * (arm**2 + flange**2 / 12) - gone * (middle**2 + hole**2 / 12)
             - left * low**2)
    return np.minimum(stiff / inertia / (1 + 2 * low / deep), 1.0)


def _tips(steel):
    """The same of an I or H section about z. That compresses two of the four parts that stand out,
    the most at their tips, and there they lose what doesn't act of them (Table 4.2). The stress
    is still the one where the tips are."""
    ratio = 1 - 2 * steel.flange / steel.b
    acts = _standing(steel.flange / steel.tf, steel.eps, 0.57 - 0.21 * ratio + 0.07 * ratio**2)
    hole = (1 - acts) * steel.flange
    middle, gone = (steel.b - hole) / 2, 2 * steel.tf * hole
    left = steel.A - gone
    low = gone * middle / left
    stiff = steel.Iz - gone * (middle**2 + hole**2 / 12) - left * low**2
    return np.minimum(stiff / steel.Iz / (1 + 2 * low / steel.b), 1.0)


def _between(slender, eps, ratio):
    """ρ of a part between two others, as ``slender`` as its width over its thickness, for the
    ``ratio`` ψ of the stresses at its edges, -1 to 1 (Table 4.1)."""
    k = np.where(ratio > 0, 8.2 / (1.05 + ratio), 7.81 - 6.29 * ratio + 9.78 * ratio**2)
    return _acts(slender, eps, k, 0.055 * (3 + ratio), 0.5 + np.sqrt(0.085 - 0.055 * ratio))


def _standing(slender, eps, k):
    """ρ of a part that stands out, for its buckling factor ``k`` (Table 4.2)."""
    return _acts(slender, eps, k, 0.188, 0.748)


def _acts(slender, eps, k, less, whole):
    """ρ of 4.4(2): how much acts of the compressed width of a flat part. All of it does up to the
    slenderness λ̄p that ``whole`` is, and past it (λ̄p - ``less``) / λ̄p²."""
    slim = np.maximum(slender / (28.4 * eps * np.sqrt(k)), whole)
    return np.minimum((slim - less) / slim**2, 1.0)


# ---- the resistance ------------------------------------------------------------------------

def resistance(steel, N, Vy, Vz, My, Mz, gammas):
    """The checks of 6.2 of the sections of ``steel`` under the forces on them: ``N``, tension
    positive, and the shears and moments, whichever way. ``gammas`` are γM0 and γM1, which the
    shear in a web that buckles goes by.

    Returns a namespace of what each force is of what the section carries of it: ``tension`` and
    ``compression`` (6.2.3, 6.2.4), ``bending_y`` and ``bending_z`` (6.2.5), ``shear_z`` and
    ``shear_y`` (6.2.6), and ``combined``, of the moments with the axial force and the shears
    (6.2.8 to 6.2.10). A round tube's moments, and its shears, are taken together: in bending_y
    and shear_z, with 0 for the others. ``used`` is the largest of them but for the shears alone,
    with all the strength of the steel in class 4 too: it is there to compare one place along a
    member with another.

    The rest of it says how they were found: the ``parts`` and the ``cls`` of the section, how
    much of the steel's strength it may use (``least``, lowered(), and for the moments ``least_y``
    and ``least_z``, lowered_alone()), and what it carries."""
    f = steel.fy / gammas[0]
    r = SimpleNamespace(N=N, strength=f)
    Vy, Vz, My, Mz = r.each_Vy, r.each_Vz, r.each_My, r.each_Mz = (
        np.abs(Vy), np.abs(Vz), np.abs(My), np.abs(Mz))
    if steel.kind == TUBE:
        My, Vz = np.hypot(My, Mz), np.hypot(Vy, Vz)
        Mz, Vy = np.zeros_like(My), np.zeros_like(Vz)
    r.Vy, r.Vz, r.My, r.Mz = Vy, Vz, My, Mz
    r.parts = parts(steel, N, My, Mz, f)
    r.cls, r.least = class_of(r.parts), lowered(r.parts)
    r.least_y, r.least_z = lowered_alone(steel, r.least, f)
    plastic = r.cls <= 2
    r.Npl = steel.A * f
    r.Nc = r.Npl * r.least
    r.tension, r.compression = over(N, r.Npl), over(-N, r.Nc)
    r.Mcy = np.where(plastic, steel.Wpl_y, steel.Wel_y) * f * r.least_y
    r.Mcz = np.where(plastic, steel.Wpl_z, steel.Wel_z) * f * r.least_z
    r.bending_y, r.bending_z = over(My, r.Mcy), over(Mz, r.Mcz)
    webs = 2 if steel.kind == BOX else 1
    deep = steel.hw if steel.kind != TUBE else 0.0
    wide = steel.bw if steel.kind == BOX else 0.0
    r.Vplz, r.chi_wz, r.slender_wz = _sheared(steel, steel.Avz, deep, steel.tw, webs, gammas)
    r.Vply, r.chi_wy, r.slender_wy = _sheared(steel, steel.Avy, wide, steel.tf, webs, gammas)
    r.shear_z, r.shear_y = over(Vz, r.Vplz), over(Vy, r.Vply)
    r.rho_z, r.rho_y = _weakened(Vz, r.Vplz), _weakened(Vy, r.Vply)
    sheared = (r.rho_z > 0) | (r.rho_y > 0)
    vars(r).update(vars(_left(steel, r.strength, np.abs(N), r.rho_z, r.rho_y)))
    _interact(steel, r, sheared)
    # The forces added up, each as a part of what the section carries of it alone. 6.2.1(7) allows
    # that sum for any section, and it is never below 1 where the forces are too much together.
    # Then it says better by how much: a moment over what next to nothing is left for has no end.
    # In class 4 all of them go by the strength that the section has under them together.
    r.sum = (r.tension + r.compression + r.bending_y * (r.least_y / r.least)
             + r.bending_z * (r.least_z / r.least) + np.where(sheared, r.shear_z + r.shear_y, 0.0))
    r.combined = np.minimum(np.where(plastic, r.by_plastic, r.by_stress), r.sum)
    r.used = np.where(r.cls == 4, np.minimum(r.total, r.sum), np.maximum.reduce(
        [r.tension, r.compression, r.bending_y, r.bending_z, r.combined]))
    return r


def torsion(steel, T, gamma):
    """The largest shear stress of the torsion ``T`` in the sections of ``steel``, as a part of the
    one at which they yield, fy / √3 / γM0: that of uniform (St. Venant) torsion alone. No check
    has it: it is there to tell where torsion is more than next to nothing."""
    if steel.kind == BOX:
        stress = np.abs(T) / (2 * (steel.h - steel.tw) * (steel.b - steel.tf) * steel.tw)
    else:
        deep = steel.h / 2 if steel.kind == TUBE else np.maximum(steel.tw, steel.tf)
        stress = np.abs(T) * deep / steel.It
    return stress * math.sqrt(3) * gamma / steel.fy


def _sheared(steel, area, deep, thick, webs, gammas):
    """What ``webs`` webs, ``deep`` between the flanges and ``thick``, carry in shear; how much of
    the strength of a web that buckles that is, χw; and its slenderness, λ̄w.

    It is the plastic resistance of the shear ``area`` (6.2.6(2)). A web more slender than 72 ε / η
    buckles first (6.2.6(6)), and carries what EN 1993-1-5 says (5.2 and 5.3), with stiffeners at
    its supports alone, whose ends aren't rigid, and nothing from the flanges."""
    plastic = area * steel.fy / math.sqrt(3) / gammas[0]
    slender = deep / (86.4 * thick * steel.eps)
    chi = np.minimum(0.83 / np.maximum(slender, 1e-9), ETA)
    buckled = chi * webs * deep * thick * steel.fy / math.sqrt(3) / gammas[1]
    # With factors of one's own the web can carry more after it buckles than its area does before.
    buckles = _slender(steel, deep, thick) & (buckled < plastic)
    return np.where(buckles, buckled, plastic), np.where(buckles, chi, 1.0), slender


def _slender(steel, deep, thick):
    """Whether webs ``deep`` between the flanges and ``thick`` can buckle in shear before they
    yield."""
    return deep / thick > STOCKY * steel.eps * (1 + 1e-9)


def slender_webs(steel):
    """Whether a web of each of the sections of ``steel`` can buckle in shear before it yields: it
    then takes stiffeners at its supports (EN 1993-1-5, 5.1(2))."""
    if steel.kind == TUBE:
        return np.zeros(np.shape(steel.h), dtype=bool)
    webs = _slender(steel, steel.hw, steel.tw)
    return webs | _slender(steel, steel.bw, steel.tf) if steel.kind == BOX else webs


def _weakened(V, plastic):
    """ρ of 6.2.8: what a shear above half the plastic resistance to it takes off the strength of
    the shear area."""
    part = over(V, plastic)
    return np.where(part > 0.5, np.minimum(2 * part - 1, 1.0)**2, 0.0)


def _left(steel, f, size, rho_z, rho_y):
    """What large shears and the axial force ``size`` leave of the sections, whose steel has the
    strength ``f``: a namespace of

    - the area and the moduli less what the shears take, ``AV``, ``WplyV``, ``WelyV``, ``WplzV``
      and ``WelzV`` (6.2.8, 6.2.10). ``rho_z`` and ``rho_y`` are ρ of the shears along z and along
      y: the shear area less ρ for the axial force, and for the moments the web, or webs, less ρ
      for the shear along z, and the flanges for that along y (6.2.8(5));
    - ``n``, the axial force over what that area carries;
    - ``MNy`` and ``MNz``, the plastic moments that it leaves (6.2.9.1), and what they go by: ``a``
      and ``af``, a_w and a_f of a box, and ``alpha`` and ``beta`` of 6.41."""
    keep_z, keep_y, s = 1 - rho_z, 1 - rho_y, SimpleNamespace()
    if steel.kind == TUBE:
        s.AV, s.WplyV, s.WelyV = steel.A * keep_z, steel.Wpl_y * keep_z, steel.Wel_y * keep_z
        s.WplzV, s.WelzV = s.WplyV, s.WelyV
    else:
        web = (1 if steel.kind == I else 2) * steel.tw * steel.hw
        s.AV = np.maximum(steel.A - rho_z * steel.Avz - rho_y * steel.Avy, 0.0)
        own, spring = web * steel.hw / 4, web * steel.hw**2 / (6 * steel.h)
        s.WplyV = keep_y * (steel.Wpl_y - own) + keep_z * own
        s.WelyV = keep_y * (steel.Wel_y - spring) + keep_z * spring
        if steel.kind == I:
            s.WplzV, s.WelzV = keep_y * steel.Wpl_z, keep_y * steel.Wel_z
        else:
            walls = 2 * steel.tf * steel.bw
            own, spring = walls * steel.bw / 4, walls * steel.bw**2 / (6 * steel.b)
            s.WplzV = keep_z * (steel.Wpl_z - own) + keep_y * own
            s.WelzV = keep_z * (steel.Wel_z - spring) + keep_y * spring
    n = s.n = over(size, s.AV * f)
    s.a = s.af = None
    whole = np.maximum(s.AV, 1e-9 * steel.A)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        left = np.maximum(1 - n, 0.0)
        if steel.kind == TUBE:
            part_y = part_z = np.where(n < 1, 1 - np.minimum(n, 1.0)**1.7, 0.0)
            s.alpha = s.beta = 2.0
        elif steel.kind == I:
            s.a = np.clip(1 - keep_y * 2 * steel.b * steel.tf / whole, 0.0, 0.5)
            part_y = np.minimum(left / (1 - s.a / 2), 1.0)
            part_z = np.where(n > s.a, 1 - (np.minimum(n - s.a, 1 - s.a) / (1 - s.a))**2, 1.0)
            s.alpha, s.beta = 2.0, np.maximum(5 * n, 1.0)
        else:
            s.a = np.clip(1 - keep_y * 2 * steel.b * steel.tf / whole, 0.0, 0.5)
            s.af = np.clip(1 - keep_z * 2 * steel.h * steel.tw / whole, 0.0, 0.5)
            part_y = np.minimum(left / (1 - s.a / 2), 1.0)
            part_z = np.minimum(left / (1 - s.af / 2), 1.0)
            spread = 1 - 1.13 * n**2
            s.alpha = s.beta = np.where(spread > 0, np.minimum(1.66 / spread, 6.0), 6.0)
        s.MNy, s.MNz = part_y * s.WplyV * f, part_z * s.WplzV * f
    return s


def _with_slender_webs(steel, r, axis):
    """Lower the plastic moment about ``axis`` that the axial force and the shears leave, MNy or
    MNz, to what EN 1993-1-5, 7.1 allows where that is less: with webs that can buckle in shear,
    under more than half of the shear that they carry.

    The flanges alone carry the moment Mf, less what the axial force takes of it (5.4(2)). The
    shear takes nothing off that, and ρ of the rest of MN0, the moment that there would be without
    it. What a shear in the flanges takes off, it takes off them in both. ``r.web_y`` and
    ``r.web_z`` say where the moment goes by this."""
    if axis == "y":
        deep, wide, web, flange, clear = steel.h, steel.b, steel.tw, steel.tf, steel.hw
        rho, across, others = r.rho_z, r.rho_y, (0.0, r.rho_y)
    else:
        deep, wide, web, flange, clear = steel.b, steel.h, steel.tf, steel.tw, steel.bw
        rho, across, others = r.rho_y, r.rho_z, (r.rho_z, 0.0)
    some = _slender(steel, clear, web) & (rho > 0)
    if not np.any(some):
        return
    size = np.abs(r.N)
    without = _left(steel, r.strength, size, *others)
    alone, before = getattr(without, f"MN{axis}"), getattr(r, f"MN{axis}")
    area = wide * flange if steel.kind == I else (steel.A - 2 * clear * web) / 2
    flanges = np.maximum((1 - across) * area * r.strength - size / 2, 0.0) * (deep - flange)
    left = alone - rho * (alone - flanges)
    for name, value in (("MN", np.where(some, np.minimum(before, left), before)),
                        ("web_", some & (left < before)), ("MN0", alone), ("A0", without.AV),
                        ("W0", getattr(without, f"Wpl{axis}V")), ("Af", area),
                        ("a0", without.a if axis == "y" else without.af),
                        ("lever", deep - flange), ("Mf", flanges)):
        setattr(r, name + axis, value)


def _interact(steel, r, sheared):
    """The moments with the axial force: 6.2.9.1 for classes 1 and 2 (by_plastic), and the stresses
    added up, 6.2.9.2, for class 3 (by_stress), which are never less strict than that. Slender
    webs in shear may leave less of a moment, in any class (_with_slender_webs): ``by_webs``
    says that this is more than the stresses come to. In class 4 what compresses each slender
    part may use only some of the strength too. ``sheared`` is where a shear leaves less for
    them: the stresses are those in what is left of the section."""
    f, found = r.strength, r.parts
    r.total = r.by_stress = r.n + over(r.My, r.WelyV * f) + over(r.Mz, r.WelzV * f)
    if np.any(sheared & (r.cls == 4)):
        N, My, Mz = (force * whole / np.maximum(left, 1e-9 * whole) for force, whole, left in (
            (r.N, steel.A, r.AV), (r.My, steel.Wel_y, r.WelyV), (r.Mz, steel.Wel_z, r.WelzV)))
        found = parts(steel, N, My, Mz, f)
    for part, there in zip(r.parts, found, strict=True):
        pressed = over(there.stress, f * np.minimum(_spare(part), 1.0))
        r.by_stress = np.maximum(r.by_stress, np.where(r.cls == 4, pressed, 0.0))
    r.web_y = r.web_z = False
    if steel.kind != TUBE:
        _with_slender_webs(steel, r, "y")
    if steel.kind == BOX:
        _with_slender_webs(steel, r, "z")
    r.one_y, r.one_z = over(r.My, r.MNy), over(r.Mz, r.MNz)
    webs = np.maximum(np.where(r.web_y, r.one_y, 0.0), np.where(r.web_z, r.one_z, 0.0))
    r.by_webs = webs > r.by_stress
    r.by_stress = np.maximum(r.by_stress, webs)
    with np.errstate(over="ignore"):
        r.both = np.where((r.one_y > 0) & (r.one_z > 0), np.minimum(r.one_y, 1e30)**r.alpha
                          + np.minimum(r.one_z, 1e30)**r.beta, 0.0)
    # 6.41, or a moment over what is left of it, which says more of one that acts alone; or the
    # axial force by itself, where the shears leave less for it than 6.2.3 and 6.2.4 suppose.
    r.by_plastic = np.max(np.broadcast_arrays(r.one_y, r.one_z, r.both,
                                              np.where(sheared, r.n, 0.0)), axis=0)
