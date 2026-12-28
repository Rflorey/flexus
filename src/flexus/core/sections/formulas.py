"""The torsion and warping constants, shear centres and shear areas of the standard shapes,
by the formulas the steel tables use. Each function takes a shape's checked params (metres)
and its area, and returns a dict: It, Iw, the shear centre (ys, zs) from the shape's reference
corner, and the shear areas Avy and Avz along its own y and z axes.

Sources:

- I and H, tee: the torsion constant of AISC Design Guide 9, Torsional Analysis of Structural
  Steel Members (Seaburg and Carter, 1997), eq. 3.4, from El Darwish and Johnston, Torsion of
  Structural Shapes (ASCE J. Struct. Div., 1965): each flange as a plate with its free edges,
  b t³ [1/3 - 0.21 t/b (1 - t⁴ / 12 b⁴)], the web between the flanges, h_w tw³ / 3, and for
  each web-to-flange junction α D⁴, D = ((tf + r)² + tw (r + tw / 4)) / (2 r + tf) the
  diameter of the circle inscribed in it. The two standards' tables take α differently, and
  each catalogue size follows its own: EN 10365's (ArcelorMittal's) tables α = (t / t1)(0.15 +
  0.10 r / t1), t the thinner and t1 the thicker of tw and tf, which they match to 0.5 %; AISC's
  Shapes Database El Darwish and Johnston's fitted α = -0.042 + 0.2204 tw/tf + 0.1355 r/tf -
  0.0865 r tw/tf² - 0.0725 tw²/tf², which it matches to 0.5 %. A section typed in, not from a
  catalogue, takes EN's. A custom outline's exact value (flexus.core.sections.numerical) is
  about 1 % below AISC's α and 2 % below EN's for IPE 300. The warping constant is thin-walled
  theory's, hs² I1 I2 / (I1 + I2), I1 and I2 the flanges' second moments about the web and hs
  the distance between their middles (Iz (h - tf)² / 4 for a doubly symmetric I, as EN 10365
  and AISC's Cw = Iy ho² / 4 give it), a sloped flange's I worked out along its taper; a
  tee's is Design Guide 9's tf³ b³ / 144 + tw³ (h - tf / 2)³ / 36.
- Channel: the same plates with El Darwish and Johnston's L junction, α = (t / t1)(0.07 +
  0.076 r / t1) and D = 2 [(3r + tw + t1) - √(2 (2r + tw)(2r + t1))], a sloped flange's plate
  term integrated along its taper. The warping constant and the shear centre are Vlasov's
  thin-walled theory's along the middle lines, the web's at tw / 2 from the back and each
  flange's halfway through its thickness, sloping with it, as thick as the flange is there:
  the sectorial coordinate's pole and constant that leave ∫ ω² t ds least are the shear
  centre and Iw. With parallel flanges these are AISC's eo + tw / 2 and Cw, e = 3 b'² tf /
  (6 b' tf + h' tw) and Iw = tf b'³ h'² / 12 × (3 b' tf + 2 h' tw) / (6 b' tf + h' tw), b' =
  b - tw / 2 and h' = h - tf; with sloped flanges, EN 10365's UPN tables' values (UPN 200,
  9.07 × 10³ cm⁶ against the parallel flanges' 9.56).
- Angle: It = (h + b - t) t³ / 3, thin-walled theory without the fillets, and Design Guide 9's
  Iw = t³ (b'³ + h'³) / 36 with b' = b - t / 2 and h' = h - t / 2; the shear centre is where
  the legs' middles meet.
- Box (RHS, SHS): EN 10210-2 and EN 10219-2's torsion constant, Bredt's with the corners:
  It = t³ p / 3 + 2 K Ah, p = 2 [(b - t) + (h - t)] - 2 Rc (4 - π), Ah = (b - t)(h - t) - Rc²
  (4 - π), K = 2 Ah t / p and Rc = (ro + ri) / 2; AISC's J for HSS is the same. The warping
  constant is the thin-walled closed section's, t b'² h'² (b' - h')² / (24 (b' + h')), with
  b' = b - t and h' = h - t (0 for a square box; the tables give none).

Shear areas, for shear deformation: EN 1993-1-1 6.2.6(3): along the web of a rolled I, A - 2
b tf + (tw + 2r) tf (at least the web's h_w tw), of a channel A - 2 b tf + (tw + r) tf and of a
tee A - b tf + (tw + 2r) tf / 2; of a welded one (no root radius), the web's h_w tw; across
the web, the flanges' share, A - h_w tw; for a box
A h / (b + h) along h and A b / (b + h) along b; for an angle, the leg along each axis, b t
and h t, as AISC's G3 takes them.
"""

from __future__ import annotations

import math

import numpy as np

from .shapes import box_radii

__all__ = ["FORMULAS"]


def _plate(b, t):
    """A plate b wide and t thick with two free edges (Roark, El Darwish and Johnston)."""
    return b * t ** 3 * (1 / 3 - 0.21 * (t / b) * (1 - t ** 4 / (12 * b ** 4)))


def _tee_junction(tf, tw, r, standard="EN"):
    """α D⁴ of a T junction of a web tw thick and a flange tf thick, with root fillets r."""
    if standard == "AISC":
        alpha = (-0.042 + 0.2204 * tw / tf + 0.1355 * r / tf - 0.0865 * r * tw / tf ** 2
                 - 0.0725 * tw ** 2 / tf ** 2)
    else:
        thin, thick = min(tf, tw), max(tf, tw)
        alpha = (thin / thick) * (0.15 + 0.10 * r / thick)
    d = ((tf + r) ** 2 + tw * (r + tw / 4)) / (2 * r + tf)
    return alpha * d ** 4


def _l_junction(t_web, t_flange, r):
    thin, thick = min(t_web, t_flange), max(t_web, t_flange)
    alpha = (thin / thick) * (0.07 + 0.076 * r / thick)
    d = 2 * ((3 * r + t_web + t_flange) - math.sqrt(2 * (2 * r + t_web) * (2 * r + t_flange)))
    return alpha * d ** 4


def _taper(t0, t1, x0, x1, power):
    """∫ t(x) x^power dx from x0 to x1, t going straight from t0 to t1: exact (Gauss)."""
    half, mid = (x1 - x0) / 2, (x1 + x0) / 2
    total = 0.0
    for g, w in zip(_GAUSS_X, _GAUSS_W, strict=True):
        x = mid + half * g
        total += w * (t0 + (t1 - t0) * (g + 1) / 2) * x ** power
    return total * half


_GAUSS_X = (-math.sqrt(3 / 5), 0.0, math.sqrt(3 / 5))
_GAUSS_W = (5 / 9, 8 / 9, 5 / 9)


def _flange_inertia(b, tf, tw, s):
    """A flange's second moment about the web's middle line: tf b³ / 12, or for a flange
    sloped by s, its taper's: tf halfway along each outstand, thicker towards the web."""
    if not s:
        return tf * b ** 3 / 12
    out = (b - tw) / 2
    root, tip = tf + s * out / 2, tf - s * out / 2
    return 2 * (root * (tw / 2) ** 3 / 3 + _taper(root, tip, tw / 2, b / 2, 2))


def _i(p, area, standard="EN"):
    h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
    b2, tf2 = p.get("b2", b), p.get("tf2", tf)
    r, s = p.get("r", 0.0), p.get("slope", 0.0) / 100
    hw = h - tf - tf2
    it = (_plate(b, tf) + _plate(b2, tf2) + hw * tw ** 3 / 3
          + _tee_junction(tf, tw, r, standard) + _tee_junction(tf2, tw, r, standard))
    top, bottom = _flange_inertia(b, tf, tw, s), _flange_inertia(b2, tf2, tw, s)
    hs = h - tf / 2 - tf2 / 2
    iw = hs * hs * top * bottom / (top + bottom)
    zs = tf2 / 2 + hs * top / (top + bottom)
    avz = max(area - b * tf - b2 * tf2 + (tw + 2 * r) * (tf + tf2) / 2, hw * tw) if r else hw * tw
    return {"It": it, "Iw": iw, "ys": max(b, b2) / 2, "zs": zs, "Avy": area - hw * tw,
            "Avz": avz}


def _channel(p, area, standard="EN"):
    h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
    r, s = p.get("r", 0.0), p.get("slope", 0.0) / 100

    def t(y):
        return tf + s * (b / 2 - y)

    back, tip, root = t(0.0), t(b), t(tw)
    if s > 0:
        flange = (back ** 4 - tip ** 4) / (12 * s)
    else:
        flange = b * tf ** 3 / 3
    flange -= 0.105 * (back ** 4 + tip ** 4)
    hw = h - 2 * root
    it = 2 * flange + hw * tw ** 3 / 3 + 2 * _l_junction(tw, root, r)
    # thin-walled theory along the middle lines: the web's at tw / 2 from the back, and each
    # flange's halfway through its thickness, sloping with it, as thick as the flange there
    root_mid, tip_mid = t(tw / 2) / 2, t(b) / 2
    iw, ys, zs = _warping([((b, tip_mid), (tw / 2, root_mid), t(b), t(tw / 2)),
                           ((tw / 2, root_mid), (tw / 2, h - root_mid), tw, tw),
                           ((tw / 2, h - root_mid), (b, h - tip_mid), t(tw / 2), t(b))])
    avz = max(area - 2 * b * tf + (tw + r) * tf, hw * tw) if r else hw * tw
    return {"It": it, "Iw": iw, "ys": ys, "zs": zs, "Avy": area - hw * tw,
            "Avz": avz}


def _warping(segments):
    """(Iw, ys, zs) of a thin-walled open section, given its middle line as a chain of straight
    ``segments``, each ((y0, z0), (y1, z1), t0, t1), its thickness going straight from t0 to
    t1: the sectorial coordinate ω about the origin (its increase along a segment is twice
    the area it sweeps), then the pole (the shear centre) and constant that leave ∫ ω² t ds
    least, as Vlasov's theory has them: Iw is that least value."""
    rows, omega = [], 0.0
    for (y0, z0), (y1, z1), t0, t1 in segments:
        step = y0 * z1 - y1 * z0
        length = math.hypot(y1 - y0, z1 - z0)
        for g, w in zip(_GAUSS_X, _GAUSS_W, strict=True):
            f = (g + 1) / 2
            rows.append((w * length / 2 * (t0 + (t1 - t0) * f), y0 + (y1 - y0) * f,
                         z0 + (z1 - z0) * f, omega + step * f))
        omega += step
    weight, y, z, om = (np.array(v) for v in zip(*rows, strict=True))
    basis = np.column_stack([np.ones_like(y), y, z])
    gram = basis.T @ (basis * weight[:, None])
    a, b, c = np.linalg.solve(gram, basis.T @ (om * weight))
    rest = om - a - b * y - c * z
    # ω about a pole (ys, zs) is ω - ys z + zs y + a constant: the fit's b is -zs and c is ys
    return float(rest @ (rest * weight)), float(c), float(-b)


def _tee(p, area, standard="EN"):
    h, b, tw, tf, r = p["h"], p["b"], p["tw"], p["tf"], p.get("r", 0.0)
    stem = h - tf
    it = _plate(b, tf) + stem * tw ** 3 / 3 - 0.105 * tw ** 4 + _tee_junction(tf, tw, r, standard)
    iw = tf ** 3 * b ** 3 / 144 + tw ** 3 * (h - tf / 2) ** 3 / 36
    return {"It": it, "Iw": iw, "ys": b / 2, "zs": h - tf / 2, "Avy": area - stem * tw,
            "Avz": area - b * tf + (tw + 2 * r) * tf / 2 if r else stem * tw}


def _angle(p, area, standard="EN"):
    h, b, t = p["h"], p["b"], p["t"]
    it = (h + b - t) * t ** 3 / 3
    iw = t ** 3 * ((b - t / 2) ** 3 + (h - t / 2) ** 3) / 36
    return {"It": it, "Iw": iw, "ys": t / 2, "zs": t / 2, "Avy": b * t, "Avz": h * t}


def _box(p, area, standard="EN"):
    h, b, t = p["h"], p["b"], p["t"]
    ro, ri = box_radii(p)
    rc = (ro + ri) / 2
    perimeter = 2 * ((b - t) + (h - t)) - 2 * rc * (4 - math.pi)
    enclosed = (b - t) * (h - t) - rc * rc * (4 - math.pi)
    k = 2 * enclosed * t / perimeter
    it = t ** 3 * perimeter / 3 + 2 * k * enclosed
    bb, hh = b - t, h - t
    iw = t * bb * bb * hh * hh * (bb - hh) ** 2 / (24 * (bb + hh))
    return {"It": it, "Iw": iw, "ys": b / 2, "zs": h / 2, "Avy": area * b / (b + h),
            "Avz": area * h / (b + h)}


#: shape -> its function.
FORMULAS = {"i": _i, "channel": _channel, "tee": _tee, "angle": _angle, "box": _box}
