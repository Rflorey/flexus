"""The torsion and warping constants, shear centres and shear areas of the standard shapes,
by the formulas the steel tables use. Each function takes a shape's checked params (metres)
and its area, and returns a dict: It, Iw, the shear centre (ys, zs) from the shape's reference
corner, and the shear areas Avy and Avz along its own y and z axes.

Sources:

- I and H, tee: the torsion constant of AISC Design Guide 9, Torsional Analysis of Structural
  Steel Members (Seaburg and Carter, 1997), eq. 3.4 and its Appendix A, from El Darwish and
  Johnston, Torsion of Structural Shapes (ASCE J. Struct. Div., 1965): each flange as a plate
  with its free edges, b t³ [1/3 - 0.21 t/b (1 - t⁴ / 12 b⁴)], the web between the flanges,
  h_w tw³ / 3, and for each web-to-flange junction α D⁴, with α = (t / t1)(0.15 + 0.10 r / t1)
  (t the thinner and t1 the thicker of tw and tf) and D = ((tf + r)² + tw (r + tw / 4)) /
  (2 r + tf), the diameter of the circle inscribed in the junction. Checked against EN 10365's
  IPE and HE tables and AISC's W shapes to within 2 %. The warping constant is thin-walled
  theory's, hs² I1 I2 / (I1 + I2), I1 and I2 the flanges' second moments about the web and hs
  the distance between their middles (Iz (h - tf)² / 4 for a doubly symmetric I, as EN 10365
  and AISC's Cw = Iy ho² / 4 give it), a sloped flange's I worked out along its taper; a
  tee's is Design Guide 9's tf³ b³ / 144 + tw³ (h - tf / 2)³ / 36.
- Channel: the same plates with El Darwish and Johnston's L junction, α = (t / t1)(0.07 +
  0.076 r / t1) and D = 2 [(3r + tw + t1) - √(2 (2r + tw)(2r + t1))], a sloped flange's plate
  term integrated along its taper. The warping constant and the shear centre are thin-walled
  theory's along the middle lines, the web h' = h - tf long and the flanges b' = b - tw / 2,
  each as thick as the flange is there: the shear centre e = h'² ∫ t η dη / (2 Iy) behind the
  web's middle and Iw = tw e² h'³ / 12 + h'² / 2 ∫ t (e - η)² dη, the integrals along a flange
  from the web. With parallel flanges these are AISC's eo + tw / 2 and Cw, e = 3 b'² tf /
  (6 b' tf + h' tw) and Iw = tf b'³ h'² / 12 × (3 b' tf + 2 h' tw) / (6 b' tf + h' tw); with
  a sloped flange its thinner tip warps less, as EN 10365's UPN tables have it (AISC's C and
  MC tables take the flanges as parallel at their mean thickness).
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

from .shapes import box_radii

__all__ = ["FORMULAS"]


def _plate(b, t):
    """A plate b wide and t thick with two free edges (Roark, El Darwish and Johnston)."""
    return b * t ** 3 * (1 / 3 - 0.21 * (t / b) * (1 - t ** 4 / (12 * b ** 4)))


def _tee_junction(tf, tw, r):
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


def _i(p, area):
    h, b, tw, tf = p["h"], p["b"], p["tw"], p["tf"]
    b2, tf2 = p.get("b2", b), p.get("tf2", tf)
    r, s = p.get("r", 0.0), p.get("slope", 0.0) / 100
    hw = h - tf - tf2
    it = (_plate(b, tf) + _plate(b2, tf2) + hw * tw ** 3 / 3
          + _tee_junction(tf, tw, r) + _tee_junction(tf2, tw, r))
    top, bottom = _flange_inertia(b, tf, tw, s), _flange_inertia(b2, tf2, tw, s)
    hs = h - tf / 2 - tf2 / 2
    iw = hs * hs * top * bottom / (top + bottom)
    zs = tf2 / 2 + hs * top / (top + bottom)
    avz = max(area - b * tf - b2 * tf2 + (tw + 2 * r) * (tf + tf2) / 2, hw * tw) if r else hw * tw
    return {"It": it, "Iw": iw, "ys": max(b, b2) / 2, "zs": zs, "Avy": area - hw * tw,
            "Avz": avz}


def _channel(p, area):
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
    # thin-walled theory along the middle lines: the web's at tw / 2 from the back, h' = h - tf
    # long; the flanges' b' = b - tw / 2 long, as thick as the flange is at each point
    bb, hh = b - tw / 2, h - tf
    t0, t1 = t(tw / 2), t(b)
    inertia = tw * hh ** 3 / 12 + 2 * (hh / 2) ** 2 * _taper(t0, t1, 0.0, bb, 0)
    e = hh * hh / (2 * inertia) * _taper(t0, t1, 0.0, bb, 1)
    iw = (tw * e * e * hh ** 3 / 12
          + hh * hh / 2 * (e * e * _taper(t0, t1, 0.0, bb, 0) - 2 * e * _taper(t0, t1, 0.0, bb, 1)
                           + _taper(t0, t1, 0.0, bb, 2)))
    avz = max(area - 2 * b * tf + (tw + r) * tf, hw * tw) if r else hw * tw
    return {"It": it, "Iw": iw, "ys": tw / 2 - e, "zs": h / 2, "Avy": area - hw * tw,
            "Avz": avz}


def _tee(p, area):
    h, b, tw, tf, r = p["h"], p["b"], p["tw"], p["tf"], p.get("r", 0.0)
    stem = h - tf
    it = _plate(b, tf) + stem * tw ** 3 / 3 - 0.105 * tw ** 4 + _tee_junction(tf, tw, r)
    iw = tf ** 3 * b ** 3 / 144 + tw ** 3 * (h - tf / 2) ** 3 / 36
    return {"It": it, "Iw": iw, "ys": b / 2, "zs": h - tf / 2, "Avy": area - stem * tw,
            "Avz": area - b * tf + (tw + 2 * r) * tf / 2 if r else stem * tw}


def _angle(p, area):
    h, b, t = p["h"], p["b"], p["t"]
    it = (h + b - t) * t ** 3 / 3
    iw = t ** 3 * ((b - t / 2) ** 3 + (h - t / 2) ** 3) / 36
    return {"It": it, "Iw": iw, "ys": t / 2, "zs": t / 2, "Avy": b * t, "Avz": h * t}


def _box(p, area):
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
