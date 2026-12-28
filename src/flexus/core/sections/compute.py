"""A section's properties, worked out from its shape and sizes: properties() and outline().

Exactly, from the outline (flexus.core.sections.geometry): the area, centroid, second moments
and product of inertia, the principal axes, the elastic moduli and the extreme fibres; from a
fine polyline of it, the plastic moduli. By the tables' formulas (flexus.core.sections
.formulas): the torsion and warping constants, shear centre and shear areas of the standard
shapes; numerically (flexus.core.sections.numerical) a custom outline's. The rectangle, circle
and pipe keep the formulas the solver's Section has always used for A, I, J and the shear
areas, so their results don't change.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache

from . import geometry, numerical
from .formulas import FORMULAS
from .shapes import box_radii, rings_of

__all__ = ["SectionProperties", "properties", "outline", "principal_angle", "params_key"]

#: A product of inertia this small next to Iy + Iz is round-off: the axes are principal.
_ROUND_OFF = 1e-10
#: The chords of a coarse outline (outline's ``coarse``), as the 3D view draws a member's solid:
#: an arc in chords of at most 30 degrees, a whole circle in 24.
COARSE_CHORD, COARSE_CIRCLE_CHORD = math.radians(30.0), math.radians(15.0)


@dataclass(frozen=True)
class SectionProperties:
    """A section's properties, in SI units (m, m², m⁴, m⁶, kg/m), in the section's own axes:
    y across, z up, from the centroid. ``yc`` and ``zc`` are the centroid's distances from the
    shape's reference corner (the bottom left of the box around it).

    The principal axes u and v: u at ``alpha`` degrees from y (anticlockwise, towards z), the
    major axis of a section whose product of inertia isn't 0, and y itself otherwise (alpha 0,
    u = y and v = z, whichever is the larger). Iu and Iv are about them; I1 and I2 are the
    larger and smaller.

    Elastic moduli: Wel_y = Iy / (the largest |z|) and Wel_z = Iz / (the largest |y|); Wel_u =
    Iu / cz and Wel_v = Iv / cy, about the principal axes: the solver's stresses use these.
    ``cy`` and ``cz`` are the largest distances of the outline from the v and u axes, along u
    and v: the extreme fibres the solver's stresses take. Plastic moduli Wpl_y, Wpl_z, Wpl_u
    and Wpl_v are about the equal-area axes parallel to y, z, u and v. Radii of gyration: iy,
    iz, iu, iv. ``ys``, ``zs``: the shear centre from the centroid. Shear areas Avy and Avz
    along y and z, and Avu and Avv along u and v (the solver's, for shear deformation).
    ``It`` is the torsion constant and ``Iw`` the warping constant (None where it isn't worked
    out: a solid rectangle's). ``mass`` is per length, when a density was given.

    A general section has only what was typed in: A, Iy (as Iu), Iz (as Iv), It and, if given,
    cy and cz; the rest is None.
    """

    shape: str
    A: float
    Iy: float
    Iz: float
    It: float
    Iyz: float = 0.0
    alpha: float = 0.0
    Iu: float | None = None
    Iv: float | None = None
    Iw: float | None = None
    yc: float | None = None
    zc: float | None = None
    Wel_y: float | None = None
    Wel_z: float | None = None
    Wel_u: float | None = None
    Wel_v: float | None = None
    Wpl_y: float | None = None
    Wpl_z: float | None = None
    Wpl_u: float | None = None
    Wpl_v: float | None = None
    ys: float | None = None
    zs: float | None = None
    Avy: float | None = None
    Avz: float | None = None
    Avu: float | None = None
    Avv: float | None = None
    cy: float | None = None
    cz: float | None = None
    mass: float | None = None

    @property
    def I1(self):
        return max(self.Iu, self.Iv)

    @property
    def I2(self):
        return min(self.Iu, self.Iv)

    @property
    def iy(self):
        return math.sqrt(self.Iy / self.A)

    @property
    def iz(self):
        return math.sqrt(self.Iz / self.A)

    @property
    def iu(self):
        return math.sqrt(self.Iu / self.A)

    @property
    def iv(self):
        return math.sqrt(self.Iv / self.A)


def _freeze(value):
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(v) for v in value)
    return value


def params_key(definition):
    """A hashable key of a SectionDef's shape and params, and the standard whose tables its
    formulas follow: AISC's for an AISC catalogue size, EN's for any other."""
    return (definition.shape, tuple(sorted((k, _freeze(v))
                                           for k, v in definition.params.items())),
            standard_of(getattr(definition, "size", None)))


def standard_of(size):
    """"AISC" if ``size`` is an AISC catalogue designation, else "EN"."""
    if size:
        from .catalogues import entry

        found = entry(size)
        if found is not None and found.standard == "AISC":
            return "AISC"
    return "EN"


def properties(definition, nu=0.3, rho=None):
    """The SectionProperties of ``definition``, a checked SectionDef (or anything with its
    ``shape`` and ``params``). ``nu``, Poisson's ratio, sets the rectangle's, circle's and
    pipe's shear areas (Cowper's coefficients); ``rho``, a density in kg/m³, the mass per
    length. Worked out once for each shape and sizes (and nu, where it matters), and kept."""
    key = params_key(definition)
    if key[0] not in ("rectangle", "circle", "pipe"):
        nu = 0.3  # Poisson's ratio changes no other shape's properties
    found = _properties(key, float(nu))
    return found if rho is None else replace(found, mass=float(rho) * found.A)


def outline(definition, coarse=False):
    """The outline of ``definition`` to draw it: a tuple of rings, each an array (n, 2) of its
    corners (y, z) in metres with the centroid at the origin, the first the outer boundary
    (anticlockwise) and the rest holes (clockwise). Arcs are chords fine enough that the
    polygons' area is within 0.01 % of the section's; with ``coarse``, as coarse as the 3D
    view's solids draw them (COARSE_CHORD and COARSE_CIRCLE_CHORD), the corners between
    them pushed out so that the area is still the section's. A general section has none: ()."""
    return _outline(params_key(definition), bool(coarse))


def principal_angle(definition):
    """The principal angle alpha (degrees) of ``definition``: 0 unless its product of inertia
    isn't, as for an angle; the solver turns the member's section by it."""
    if definition.shape not in ("angle", "outline"):
        return 0.0  # the others are symmetric about y or z
    return _properties(params_key(definition), 0.3).alpha


@lru_cache(maxsize=4096)
def _outline(key, coarse=False):
    shape, items, _ = key
    if shape == "general":
        return ()
    p = dict(items)
    rings = rings_of(shape, p)
    area, sy, sz, *_ = geometry.moments(geometry.prepare(rings))
    chords = (COARSE_CHORD, COARSE_CIRCLE_CHORD) if coarse else (geometry.CHORD,
                                                                 geometry.CIRCLE_CHORD)
    pts = geometry.polyline(rings, (-sy / area, -sz / area), *chords)
    for ring in pts:
        ring.setflags(write=False)
    return pts


@lru_cache(maxsize=4096)
def _properties(key, nu):
    shape, items, standard = key
    p = dict(items)
    if shape == "general":
        return _general(p)
    if shape in _SYMMETRIC:
        return _symmetric(shape, p, nu)
    rings = rings_of(shape, p)
    prepared = geometry.prepare(rings)
    area, sy, sz, syy, szz, syz = geometry.moments(prepared)
    yc, zc = sy / area, sz / area
    iz = syy - area * yc * yc   # ∫ y² dA about the centroid
    iy = szz - area * zc * zc   # ∫ z² dA
    iyz = syz - area * yc * zc
    if abs(iyz) <= _ROUND_OFF * (iy + iz):
        iyz, alpha, iu, iv = 0.0, 0.0, iy, iz
    else:
        alpha = 0.5 * math.atan2(-2 * iyz, iy - iz)
        mean, radius = (iy + iz) / 2, math.hypot((iy - iz) / 2, iyz)
        iu, iv = mean + radius, mean - radius
    centre = (yc, zc)
    lows, highs = geometry.extent(prepared, (0.0, math.pi / 2, alpha, alpha + math.pi / 2),
                                  centre)
    lo_y, lo_z, lo_u, lo_v = (float(v) for v in lows)
    hi_y, hi_z, hi_u, hi_v = (float(v) for v in highs)
    cy, cz = max(-lo_u, hi_u), max(-lo_v, hi_v)
    pts = geometry.polyline(rings, offset=(-yc, -zc))
    edges = geometry.edges(pts)
    if alpha:
        wpl_y, wpl_z, wpl_u, wpl_v = (float(w) for w in geometry.plastic_moduli(
            edges, (0.0, math.pi / 2, alpha, alpha + math.pi / 2))[0])
    else:
        wpl_y, wpl_z = (float(w) for w in geometry.plastic_moduli(edges, (0.0, math.pi / 2))[0])
        wpl_u, wpl_v = wpl_y, wpl_z
    values = dict(shape=shape, A=area, Iy=iy, Iz=iz, Iyz=iyz, alpha=math.degrees(alpha),
                  Iu=iu, Iv=iv, yc=yc, zc=zc,
                  Wel_y=iy / max(-lo_z, hi_z), Wel_z=iz / max(-lo_y, hi_y),
                  Wel_u=iu / cz, Wel_v=iv / cy, Wpl_y=wpl_y, Wpl_z=wpl_z, Wpl_u=wpl_u,
                  Wpl_v=wpl_v, cy=cy, cz=cz)
    if shape == "outline":
        found = numerical.solve(pts, (iy, iz, iyz), alpha)
        values.update(It=found.It, Iw=found.Iw, ys=found.ys, zs=found.zs, Avu=found.Avu,
                      Avv=found.Avv)
        values.update(_to_section_axes(found.Avu, found.Avv, alpha))
    else:
        f = FORMULAS[shape](p, area, standard)
        values.update(It=f["It"], Iw=f["Iw"], ys=f["ys"] - yc, zs=f["zs"] - zc,
                      Avy=f["Avy"], Avz=f["Avz"])
        values.update(_to_principal(f["Avy"], f["Avz"], alpha))
    return SectionProperties(**values)


def _to_principal(avy, avz, alpha):
    """Shear areas along u and v from those along y and z, as shear flexibilities turn."""
    if not alpha:
        return {"Avu": avy, "Avv": avz}
    c2, s2 = math.cos(alpha) ** 2, math.sin(alpha) ** 2
    return {"Avu": 1 / (c2 / avy + s2 / avz), "Avv": 1 / (s2 / avy + c2 / avz)}


def _to_section_axes(avu, avv, alpha):
    if not alpha:
        return {"Avy": avu, "Avz": avv}
    c2, s2 = math.cos(alpha) ** 2, math.sin(alpha) ** 2
    return {"Avy": 1 / (c2 / avu + s2 / avv), "Avz": 1 / (s2 / avu + c2 / avv)}


def _classic(shape, p, nu):
    """A, I, J and the shear areas of the rectangle, circle and pipe, by the very formulas
    of flexus.fea.sections.elastic.Section, so that their results stay as they were: J by
    Roark's approximation for the rectangle, shear areas by Cowper's coefficients."""
    if shape == "rectangle":
        b, h = p["b"], p["h"]
        a_half, b_half = max(b, h) / 2.0, min(b, h) / 2.0
        j = a_half * b_half**3 * (
            16.0 / 3.0 - 3.36 * (b_half / a_half) * (1.0 - b_half**4 / (12.0 * a_half**4)))
        kappa = 10.0 * (1.0 + nu) / (12.0 + 11.0 * nu)
        area = b * h
        return dict(A=area, Iy=b * h**3 / 12.0, Iz=h * b**3 / 12.0, Iu=b * h**3 / 12.0,
                    Iv=h * b**3 / 12.0, It=j, Iw=None, Avy=kappa * area, Avz=kappa * area,
                    Avu=kappa * area, Avv=kappa * area, cy=b / 2.0, cz=h / 2.0,
                    Wpl_y=b * h * h / 4, Wpl_z=h * b * b / 4, Wpl_u=b * h * h / 4,
                    Wpl_v=h * b * b / 4)
    if shape == "circle":
        d = p["d"]
        area = math.pi * d**2 / 4.0
        i = math.pi * d**4 / 64.0
        kappa = 6.0 * (1.0 + nu) / (7.0 + 6.0 * nu)
        return dict(A=area, Iy=i, Iz=i, Iu=i, Iv=i, It=2.0 * i, Iw=0.0, Avy=kappa * area,
                    Avz=kappa * area, Avu=kappa * area, Avv=kappa * area, cy=d / 2.0,
                    cz=d / 2.0, Wpl_y=d**3 / 6, Wpl_z=d**3 / 6, Wpl_u=d**3 / 6, Wpl_v=d**3 / 6)
    d_out, t = p["d"], p["t"]
    d_in = d_out - 2.0 * t
    area = math.pi * (d_out**2 - d_in**2) / 4.0
    i = math.pi * (d_out**4 - d_in**4) / 64.0
    kappa = 2.0 * (1.0 + nu) / (4.0 + 3.0 * nu)
    wpl = (d_out**3 - d_in**3) / 6
    return dict(A=area, Iy=i, Iz=i, Iu=i, Iv=i, It=2.0 * i, Iw=0.0, Avy=kappa * area,
                Avz=kappa * area, Avu=kappa * area, Avv=kappa * area, cy=d_out / 2.0,
                cz=d_out / 2.0, Wpl_y=wpl, Wpl_z=wpl, Wpl_u=wpl, Wpl_v=wpl)


#: The shapes symmetric about both axes, worked out by closed forms that are exact for their
#: outlines (tests check them against the outlines' integrals).
_SYMMETRIC = ("rectangle", "circle", "pipe", "box")


def _rounded(b, h, r):
    """(A, ∫z² dA, ∫|z| dA) of a b × h rectangle with corners rounded to r, about its middle:
    the rectangle's less its four corner pieces (a square r × r less a quarter circle), each of
    area (1 - π/4) r², centroid (10 - 3π) / (12 - 3π) r in from the corner's sides, and
    second moment (1 - 5π/16) r⁴ about a side through the corner."""
    piece = (1 - math.pi / 4) * r * r
    inset = (10 - 3 * math.pi) / (12 - 3 * math.pi) * r
    own = (1 - 5 * math.pi / 16) * r ** 4
    area = b * h - 4 * piece
    second = b * h ** 3 / 12 - 4 * ((h / 2) ** 2 * piece - h * piece * inset + own)
    first = b * h * h / 4 - 4 * (h / 2 * piece - piece * inset)
    return area, second, first


def _symmetric(shape, p, nu):
    """The rectangle, circle, pipe and box, symmetric about y and z: closed forms."""
    if shape == "box":
        b, h, t = p["b"], p["h"], p["t"]
        ro, ri = box_radii(p)
        a_out, iy_out, wy_out = _rounded(b, h, ro)
        a_in, iy_in, wy_in = _rounded(b - 2 * t, h - 2 * t, ri)
        _, iz_out, wz_out = _rounded(h, b, ro)
        _, iz_in, wz_in = _rounded(h - 2 * t, b - 2 * t, ri)
        area, iy, iz = a_out - a_in, iy_out - iy_in, iz_out - iz_in
        f = FORMULAS["box"](p, area)
        values = dict(A=area, Iy=iy, Iz=iz, Iu=iy, Iv=iz, It=f["It"], Iw=f["Iw"],
                      Avy=f["Avy"], Avz=f["Avz"], Avu=f["Avy"], Avv=f["Avz"], cy=b / 2,
                      cz=h / 2, Wpl_y=wy_out - wy_in, Wpl_z=wz_out - wz_in)
        values.update(Wpl_u=values["Wpl_y"], Wpl_v=values["Wpl_z"])
        yc, zc = b / 2, h / 2
    else:
        values = _classic(shape, p, nu)
        yc = zc = (p["d"] if shape != "rectangle" else 0.0) / 2
        if shape == "rectangle":
            yc, zc = p["b"] / 2, p["h"] / 2
    return SectionProperties(shape=shape, yc=yc, zc=zc, ys=0.0, zs=0.0,
                             Wel_y=values["Iy"] / values["cz"], Wel_z=values["Iz"] / values["cy"],
                             Wel_u=values["Iy"] / values["cz"], Wel_v=values["Iz"] / values["cy"],
                             **values)


def _general(p):
    cy, cz = p.get("cy"), p.get("cz")
    wel_y = p["Iy"] / cz if cz else None
    wel_z = p["Iz"] / cy if cy else None
    return SectionProperties(shape="general", A=p["A"], Iy=p["Iy"], Iz=p["Iz"], It=p["J"],
                             Iu=p["Iy"], Iv=p["Iz"], cy=cy, cz=cz, Wel_y=wel_y, Wel_z=wel_z,
                             Wel_u=wel_y, Wel_v=wel_z)

