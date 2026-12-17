#!/usr/bin/env python
"""Viewport renders for the Flexus UI mockups: 3 scenes x 4 themes.

Scenes: fea (footbridge, nonlinear static, utilisation), dyn (footbridge, walking,
|a_z|), mbd (luffing crane, boom bending stress).  Themes: daylight, drafting,
graphite, midnight (tokens from ../spec.md).

Usage:  python flexus_renders.py [scene ...] [theme ...]      (default: all 12)
Writes <scene>-<theme>.png next to this file.
"""
import math
import os
import sys

import matplotlib
import numpy as np
import pyvista as pv
from matplotlib.colors import ListedColormap
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1800, 1100
FONT_SEMI = 'C:/Windows/Fonts/seguisb.ttf'

SCENES = ('fea', 'dyn', 'mbd')
FEA_SCALE = 50.0      # visual deformation scale, fea
DYN_SCALE = 200.0     # visual deformation scale, dyn

# --------------------------------------------------------------------------- themes
THEMES = {
    'daylight': dict(
        light=True, bg=('#E4E9F0', '#FFFFFF'), grid=None,
        cmap=('viridis', 0.0, 1.0), ghost='#9AA5B4',
        accent='#2563EB', on_accent='#FFFFFF', text='#111827', muted='#4B5563',
        secondary='#E11D48', support='#5B6472', deck='#9AA5B4',
        axes=('#E5484D', '#2F9E5F', '#3B6FE0'),
        body=dict(ground='#D3D9E1', base='#8E98A5', deck='#A0A9B5', cw='#6E7783',
                  cab='#AEB6C1', glass='#27313D', barrel='#7E8896', rod='#E2E6EB',
                  hook='#5E6772', cable='#2F353D', sheave='#4A525D'),
        ghost_op=0.85, boom_ghost_op=0.22, outline_col='#3A4452', outline='sil',
    ),
    'drafting': dict(
        light=True, bg=('#F3F1EB', None), grid='#E2DED4',
        cmap=('cividis', 0.0, 1.0), ghost='#A39E91',
        accent='#0F766E', on_accent='#FFFFFF', text='#1C1B18', muted='#4A473F',
        secondary='#B4441E', support='#6E695F', deck='#A39E91',
        axes=('#C0432F', '#4F8A35', '#2F5E9E'),
        body=dict(ground='#DDD8CD', base='#9A958B', deck='#AAA59A', cw='#7B766C',
                  cab='#B3AEA4', glass='#33312D', barrel='#8C877D', rod='#E2DED6',
                  hook='#6A655C', cable='#36332E', sheave='#55514A'),
        ghost_op=0.85, boom_ghost_op=0.24, outline_col='#4A463E', outline='sil',
    ),
    'graphite': dict(
        light=False, bg=('#121316', '#2C2F35'), grid=None,
        cmap=('plasma', 0.12, 1.0), ghost='#5B616B',
        accent='#F59E0B', on_accent='#141518', text='#E8EAED', muted='#A9AFB8',
        secondary='#7DD3FC', support='#9AA1AB', deck='#8A919B',
        axes=('#F87171', '#4ADE80', '#60A5FA'),
        body=dict(ground='#2B2E34', base='#A5ABB4', deck='#B5BBC3', cw='#8B919A',
                  cab='#BEC3CA', glass='#15171B', barrel='#959BA4', rod='#E0E3E7',
                  hook='#868C95', cable='#C8CCD2', sheave='#6E747D'),
        ghost_op=0.95, boom_ghost_op=0.30, outline_col='#0B0C0E',
    ),
    'midnight': dict(
        light=False, bg=('#050913', '#17223D'), grid=None,
        cmap=('turbo', 0.08, 0.95), ghost='#3B4A68',
        accent='#22D3EE', on_accent='#04121A', text='#E2E8F0', muted='#94A3B8',
        secondary='#F472B6', support='#8A99B4', deck='#7D8CA3',
        axes=('#FB7185', '#34D399', '#60A5FA'),
        body=dict(ground='#111A2F', base='#A4B0C3', deck='#B4BECE', cw='#8794AB',
                  cab='#BDC7D5', glass='#0A1120', barrel='#96A3B8', rod='#DCE2EA',
                  hook='#8794AB', cable='#C3CDDB', sheave='#6B7A94'),
        ghost_op=1.0, boom_ghost_op=0.32, outline_col='#03060D',
    ),
}


def make_cmap(th):
    name, lo, hi = th['cmap']
    cm = matplotlib.colormaps[name]
    return ListedColormap(cm(np.linspace(lo, hi, 256)), name=f'{name}_{lo}_{hi}')


def mat(th, kind='member'):
    """Phong material per theme (dark themes get more ambient so shaded sides keep colour)."""
    if th['light']:
        m = dict(ambient=0.20, diffuse=0.85, specular=0.30, specular_power=26)
    else:
        m = dict(ambient=0.30, diffuse=0.80, specular=0.40, specular_power=30)
    if kind == 'accent':
        m.update(ambient=0.45 if not th['light'] else 0.30, specular=0.5, specular_power=40)
    if kind == 'chrome':
        m.update(specular=0.9, specular_power=60, diffuse=0.7)
    if kind == 'glass':
        m.update(specular=0.8, specular_power=80, diffuse=0.5)
    return m


# --------------------------------------------------------------------------- helpers
def polyline(pts, scalars=None, name='s'):
    pts = np.asarray(pts, float)
    poly = pv.PolyData(pts)
    poly.lines = np.hstack([[len(pts)], np.arange(len(pts))])
    if scalars is not None:
        poly.point_data[name] = np.asarray(scalars, float)
    return poly


def tube(pts, r, scalars=None, n_sides=28, capping=True):
    return polyline(pts, scalars).tube(radius=r, n_sides=n_sides, capping=capping)


def merge(parts):
    parts = [p for p in parts if p is not None and p.n_points]
    return pv.merge(parts, merge_points=False)


def sample(a, b, n):
    t = np.linspace(0.0, 1.0, n + 1)[:, None]
    return np.asarray(a, float)[None, :] * (1 - t) + np.asarray(b, float)[None, :] * t


def frame_matrix(origin, ex, ey, ez):
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = ex, ey, ez, origin
    return M


def dir_from(az_deg, el_deg):
    """Unit vector from the focal point to the camera. az=0: camera on -y (front);
    positive az swings the camera towards -x."""
    az, el = math.radians(az_deg), math.radians(el_deg)
    return np.array([-math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)])


def ring(center, normal, radius, r_tube, n=120):
    normal = np.asarray(normal, float)
    normal /= np.linalg.norm(normal)
    a = np.cross(normal, [0, 0, 1.0])
    if np.linalg.norm(a) < 1e-6:
        a = np.cross(normal, [0, 1.0, 0])
    a /= np.linalg.norm(a)
    b = np.cross(normal, a)
    t = np.linspace(0, 2 * np.pi, n + 1)
    pts = center + radius * (np.cos(t)[:, None] * a + np.sin(t)[:, None] * b)
    return tube(pts, r_tube, capping=False, n_sides=20)


# --------------------------------------------------------------------------- bridge model
L, NPAN, PAN, HT = 36.0, 12, 3.0, 3.0
YF, YR = -1.5, 1.5
R_CH, R_DI, R_CR, R_BR, R_SEL = 0.12, 0.09, 0.085, 0.055, 0.21


def bridge_members():
    m = []
    for tag, y in (('F', YF), ('R', YR)):
        bot = [np.array([PAN * i, y, 0.0]) for i in range(NPAN + 1)]
        top = [np.array([PAN * i + PAN / 2, y, HT]) for i in range(NPAN)]
        for i in range(NPAN):
            m.append(dict(id=f'B{i + 1}{tag}', kind='bottom', a=bot[i], b=bot[i + 1]))
        for i in range(NPAN - 1):
            m.append(dict(id=f'T{i + 1}{tag}', kind='top', a=top[i], b=top[i + 1]))
        for i in range(NPAN):
            m.append(dict(id=f'D{2 * i + 1}{tag}', kind='diag', a=bot[i], b=top[i], rising=True))
            m.append(dict(id=f'D{2 * i + 2}{tag}', kind='diag', a=top[i], b=bot[i + 1], rising=False))
    for i in range(NPAN + 1):
        m.append(dict(id=f'C{i + 1}', kind='cross', a=np.array([PAN * i, YF, 0.0]),
                      b=np.array([PAN * i, YR, 0.0])))
    for i in range(NPAN):
        x0, x1 = PAN * i, PAN * (i + 1)
        m.append(dict(id=f'X{2 * i + 1}', kind='brace', a=np.array([x0, YF, 0.0]), b=np.array([x1, YR, 0.0])))
        m.append(dict(id=f'X{2 * i + 2}', kind='brace', a=np.array([x0, YR, 0.0]), b=np.array([x1, YF, 0.0])))
    return m


def fmom(x):
    return x * (L - x) / (L * L / 4)


def utilisation(mm):
    """Plausible N+M utilisation at lambda = 0.90 (simply supported Warren truss, UDL)."""
    xm = 0.5 * (mm['a'][0] + mm['b'][0])
    k = mm['kind']
    if mm['id'] == 'B7F':
        return 0.86
    if k == 'bottom':
        return 0.10 + 0.76 * fmom(xm)
    if k == 'top':
        return 0.07 + 0.79 * fmom(xm)
    if k == 'diag':
        s = abs(L / 2 - xm) / (L / 2 - 0.75)
        comp = (mm['rising'] and xm < L / 2) or ((not mm['rising']) and xm > L / 2)
        return 0.10 + 0.54 * s * (1.08 if comp else 0.95)
    if k == 'cross':
        return 0.30 if (xm < 0.1 or xm > L - 0.1) else 0.46 + 0.04 * fmom(xm)
    if k == 'brace':
        return 0.12 + 0.16 * fmom(xm)
    return 0.0


def disp_bridge(P, amp, scale):
    """Displaced (display) positions. amp = midspan sag in m (real). Sine sag plus the
    matching chord shortening/lengthening (plane sections), pinned at x=0 bottom."""
    P = np.asarray(P, float)
    x, z = P[:, 0], P[:, 2]
    w = -amp * np.sin(np.pi * x / L)
    th = -amp * (np.pi / L) * np.cos(np.pi * x / L)
    u = -(z - HT / 2) * th + (HT / 2) * amp * np.pi / L
    D = np.zeros_like(P)
    D[:, 0], D[:, 2] = u, w
    return P + scale * D


def wedge(apex, half_w=0.42, height=0.72, depth=0.56):
    ax, ay, az = apex
    d = depth / 2
    pts = np.array([[ax, ay - d, az], [ax - half_w, ay - d, az - height], [ax + half_w, ay - d, az - height],
                    [ax, ay + d, az], [ax - half_w, ay + d, az - height], [ax + half_w, ay + d, az - height]])
    faces = np.hstack([[3, 0, 2, 1], [3, 3, 4, 5], [4, 0, 1, 4, 3], [4, 0, 3, 5, 2], [4, 1, 2, 5, 4]])
    return pv.PolyData(pts, faces)


def support_glyph(node, roller):
    """Pinned (wedge + plate) or roller (wedge + plate + two rollers + plate). Apex at node."""
    ax, ay, az = node
    h = 0.72
    parts = [wedge((ax, ay, az), height=h)]
    zb = az - h
    parts.append(pv.Box(bounds=(ax - 0.6, ax + 0.6, ay - 0.42, ay + 0.42, zb - 0.09, zb)))
    if roller:
        rr = 0.11
        for dx in (-0.28, 0.28):
            parts.append(pv.Cylinder(center=(ax + dx, ay, zb - 0.09 - rr), direction=(0, 1, 0),
                                     radius=rr, height=0.74, resolution=40))
        zb2 = zb - 0.09 - 2 * rr
        parts.append(pv.Box(bounds=(ax - 0.6, ax + 0.6, ay - 0.42, ay + 0.42, zb2 - 0.07, zb2)))
        bottom = zb2 - 0.07
    else:
        bottom = zb - 0.09
    return [p.triangulate() for p in parts], bottom


def ground_grid(th, x0, x1, y0, y1, z, step=1.0, r=0.022, fade=True, intensity=1.0):
    """Faint 1 m ground grid (drafting theme). Fades to the background at the edges."""
    col = np.array(pv.Color(th['grid']).float_rgb)
    bgc = np.array(pv.Color(th['bg'][0]).float_rgb)
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    hx, hy = 0.5 * (x1 - x0), 0.5 * (y1 - y0)
    lines = []
    for x in np.arange(math.ceil(x0), math.floor(x1) + 1e-9, step):
        lines.append(sample((x, y0, z), (x, y1, z), 40))
    for y in np.arange(math.ceil(y0), math.floor(y1) + 1e-9, step):
        lines.append(sample((x0, y, z), (x1, y, z), 120))
    parts = []
    for pts in lines:
        if fade:
            ex = np.abs(pts[:, 0] - cx) / hx
            ey = np.abs(pts[:, 1] - cy) / hy
            e = np.clip(np.maximum(ex, ey), 0, 1)
            k = np.clip((1 - e) / 0.35, 0, 1) ** 1.2
        else:
            k = np.ones(len(pts))
        k = k * intensity
        rgb = bgc[None, :] * (1 - k[:, None]) + col[None, :] * k[:, None]
        poly = polyline(pts)
        poly.point_data['rgb'] = (rgb * 255).astype(np.uint8)
        parts.append(poly.tube(radius=r, n_sides=8, capping=False))
    return merge(parts)


def scene_bridge(th, mode):
    cmap = make_cmap(th)
    fea = mode == 'fea'
    amp, scale = (0.0476, FEA_SCALE) if fea else (0.00393, DYN_SCALE)

    def deform(P):
        return disp_bridge(P, amp, scale)

    items, fit = [], []
    groups = {}
    sel = None
    ghost = []
    for m in bridge_members():
        n = 2 if m['kind'] == 'cross' else 16
        P0 = sample(m['a'], m['b'], n)
        P1 = deform(P0)
        fit.append(P1)
        fit.append(P0)
        ghost.append(polyline(np.array([m['a'], m['b']])))
        sc = (np.full(len(P1), utilisation(m)) if fea
              else 0.62 * np.abs(np.sin(np.pi * P0[:, 0] / L)))
        r = {'bottom': R_CH, 'top': R_CH, 'diag': R_DI, 'cross': R_CR, 'brace': R_BR}[m['kind']]
        if fea and m['id'] == 'B7F':
            sel = P1
            continue
        groups.setdefault(r, []).append(polyline(P1, sc))

    clim = (0.0, 1.0) if fea else (0.0, 0.8)
    members = merge([merge(v).tube(radius=r, n_sides=28, capping=True) for r, v in groups.items()])
    items.append((members, dict(scalars='s', cmap=cmap, clim=clim, show_scalar_bar=False,
                                smooth_shading=True, split_sharp_edges=True, **mat(th))))
    ol = os.environ.get('FLX_OUTLINE', th.get('outline', ''))
    if ol == 'hull':
        hull = merge([merge(v).tube(radius=r * float(os.environ.get('FLX_HULL', '1.25')), n_sides=28,
                                    capping=True) for r, v in groups.items()])
        items.append((hull, dict(color=th['outline_col'], culling='front', lighting=False)))
    elif ol == 'sil':
        S_sil = members
        items.append(('__silhouette__', dict(mesh=S_sil, color=th['outline_col'],
                                             line_width=float(os.environ.get('FLX_SILW', '3.0')))))

    # undeformed ghost (thin)
    g = merge(ghost).tube(radius=0.03 if fea else 0.028, n_sides=12, capping=True)
    items.append((g, dict(color=th['ghost'], opacity=th['ghost_op'], smooth_shading=True,
                          ambient=0.6, diffuse=0.4, specular=0.0)))

    # translucent deck slab following the deformation
    xs = np.linspace(0, L, 145)
    ys = np.array([YF + 0.02, YR - 0.02])
    XX, YY = np.meshgrid(xs, ys, indexing='ij')
    zdeck = R_CR + 0.03
    P0 = np.c_[XX.ravel(), YY.ravel(), np.full(XX.size, zdeck)]
    P1 = deform(P0)
    deck = pv.StructuredGrid(P1[:, 0].reshape(XX.shape), P1[:, 1].reshape(XX.shape),
                             P1[:, 2].reshape(XX.shape)).extract_surface()
    items.append((deck, dict(color=th['deck'], opacity=0.16 if th['light'] else 0.14,
                             smooth_shading=True, ambient=0.5, diffuse=0.5, specular=0.0)))

    # selected member B7 (accent, thicker) with a soft halo
    if sel is not None:
        # accent core + crisp outline in the theme text colour (inverted hull), so the
        # selection reads against any colormap (amber accent vs plasma oranges, etc.)
        items.append((tube(sel, R_SEL, n_sides=36), dict(color=th['accent'], smooth_shading=True,
                                                          split_sharp_edges=True, **mat(th, 'accent'))))
        items.append((tube(sel, R_SEL * 1.42, n_sides=36), dict(color=th['text'], culling='front',
                                                                 lighting=False)))
        if os.environ.get('FLX_GLOW', '1') == '1':
            items.append((tube(sel, R_SEL * 2.3, n_sides=36), dict(color=th['accent'], opacity=0.16,
                                                                    smooth_shading=True, ambient=1.0,
                                                                    diffuse=0.0, specular=0.0)))

    # supports at the four end bottom nodes (pinned at x=0, rollers at x=L)
    sup_parts = []
    bottoms = []
    for x, roller in ((0.0, False), (L, True)):
        for y in (YF, YR):
            nd = deform(np.array([[x, y, 0.0]]))[0]
            parts, bottom = support_glyph((nd[0], nd[1], nd[2] - R_CH * 0.95), roller)
            sup_parts += parts
            bottoms.append(bottom)
    sup = merge(sup_parts)
    fit.append(sup.points)
    items.append((sup, dict(color=th['support'], smooth_shading=True, split_sharp_edges=True,
                            **mat(th))))

    # distributed crowd load arrows (fea only)
    if fea:
        arrows, rails = [], []
        alen = 1.15
        for y in (-0.75, 0.75):
            tops = []
            for x in np.arange(1.5, L, 3.0):
                tipp = deform(np.array([[x, y, zdeck + 0.02]]))[0]
                start = tipp + np.array([0, 0, alen])
                arrows.append(pv.Arrow(start=start, direction=(0, 0, -1), tip_length=0.3,
                                       tip_radius=0.11, shaft_radius=0.035, scale=alen,
                                       tip_resolution=28, shaft_resolution=20))
                tops.append(start)
            xs_r = np.linspace(1.5, L - 1.5, 80)
            rp = deform(np.c_[xs_r, np.full(80, y), np.full(80, zdeck + 0.02)]) + np.array([0, 0, alen])
            rails.append(tube(rp, 0.035, n_sides=16))
        load = merge(arrows + rails)
        fit.append(load.points)
        items.append((load, dict(color=th['secondary'], smooth_shading=True, split_sharp_edges=True,
                                 **mat(th))))

    # drafting: faint ground grid below everything
    if th['grid']:
        zg = (min(bottoms) - 0.02) if not fea else -3.2
        gb = (-8, L + 8, -9, 9) if fea else (-6, L + 6, -6.5, 9)
        items.append((ground_grid(th, *gb, zg, r=0.022 if fea else 0.016, intensity=1.0 if fea else 0.75),
                       dict(scalars='rgb', rgb=True,
                                                                                lighting=False)))

    fitp = np.vstack(fit)
    extra = {}
    if not fea:
        n13 = deform(np.array([[18.0, YF, 0.0]]))[0]
        extra['probe'] = n13
    env = os.environ.get
    cam = (dict(az=float(env('FLX_AZ', '29')), el=float(env('FLX_EL', '30')), va=float(env('FLX_VA', '30')),
                fill_w=0.72, fill_h=0.74, cx=0.47, cy=0.52) if fea else
           dict(az=float(env('FLX_AZ', '50')), el=float(env('FLX_EL', '11')), va=float(env('FLX_VA', '50')),
                fill_w=0.74, fill_h=0.74, cx=0.47, cy=0.5))
    return dict(items=items, fit=fitp, cam=cam, extra=extra, fx=env('FLX_FX', ''))


# --------------------------------------------------------------------------- crane model
P_PIV = np.array([0.85, 0.0, 2.4])
BOOM_LEN = 14.0
S_LUG = 4.0
THETA_NOW = 38.6
GHOST_ANGLES = (15.0, 22.0, 29.0, 34.0)
R3 = np.array([2.0, 0.0, 1.35])
L_CABLE = 4.4
R_SHEAVE = 0.36


def boom_e_n(theta):
    t = math.radians(theta)
    return np.array([math.cos(t), 0.0, math.sin(t)]), np.array([-math.sin(t), 0.0, math.cos(t)])


def boom_hd(s):
    return 0.5 * (0.95 - 0.45 * np.clip(s, 0, BOOM_LEN) / BOOM_LEN)


def boom_hw(s):
    return 0.5 * (0.86 - 0.30 * np.clip(s, 0, BOOM_LEN) / BOOM_LEN)


def sigma_b(s):
    """Bending stress (MPa): 0 at the pin, peak 172 at the cylinder lug, 0 at the tip."""
    s = np.clip(np.asarray(s, float), 0, BOOM_LEN)
    M = np.where(s < S_LUG, s / S_LUG, (BOOM_LEN - s) / (BOOM_LEN - S_LUG))
    Wz = (boom_hd(s) / boom_hd(S_LUG)) ** 1.7
    return 172.0 * M / Wz


def tapered_box_local(s, hw, hd, sc):
    N = len(s)

    def strip(y0, z0, y1, z1):
        A = np.c_[s, y0 * hw, z0 * hd]
        B = np.c_[s, y1 * hw, z1 * hd]
        f = np.array([[4, i, i + 1, N + i + 1, N + i] for i in range(N - 1)]).ravel()
        m = pv.PolyData(np.vstack([A, B]), f)
        m.point_data['s'] = np.r_[sc, sc]
        return m

    parts = [strip(-1, 1, 1, 1), strip(1, -1, -1, -1), strip(1, 1, 1, -1), strip(-1, -1, -1, 1)]
    for idx in (0, N - 1):
        c = np.array([[s[idx], -hw[idx], -hd[idx]], [s[idx], hw[idx], -hd[idx]],
                      [s[idx], hw[idx], hd[idx]], [s[idx], -hw[idx], hd[idx]]])
        m = pv.PolyData(c, np.array([4, 0, 1, 2, 3]))
        m.point_data['s'] = np.full(4, sc[idx])
        parts.append(m)
    return merge(parts)


def box_local(s0, s1, y0, y1, z0, z1, sc):
    b = pv.Box(bounds=(s0, s1, y0, y1, z0, z1)).triangulate()
    b.point_data['s'] = np.full(b.n_points, float(sc))
    return b


def half_cyl_local(R, hw, sc, n=40):
    """Rounded boom foot around the pin (axis local y), facing backwards (-s)."""
    ang = np.linspace(np.pi / 2, 3 * np.pi / 2, n)
    ring_pts = np.c_[R * np.cos(ang), np.zeros(n), R * np.sin(ang)]
    A = ring_pts + [0, -hw, 0]
    B = ring_pts + [0, hw, 0]
    f = np.array([[4, i, i + 1, n + i + 1, n + i] for i in range(n - 1)]).ravel()
    side = pv.PolyData(np.vstack([A, B]), f)
    caps = []
    for C in (A, B):
        pts = np.vstack([[0, C[0, 1], 0], C])
        ff = np.array([[3, 0, i + 1, i + 2] for i in range(n - 1)]).ravel()
        caps.append(pv.PolyData(pts, ff))
    out = merge([side] + caps)
    out.point_data['s'] = np.full(out.n_points, float(sc))
    return out


def boom_local(with_lugs=True, ghost=False):
    if ghost:
        s = np.linspace(1.35, 13.55, 90)
        return tapered_box_local(s, boom_hw(s), boom_hd(s), s.copy())
    s = np.linspace(0.0, 13.55, 120)
    boss = pv.Cylinder(center=(0, 0, 0), direction=(0, 1, 0), radius=float(boom_hd(0.0)),
                       height=2 * float(boom_hw(0.0)), resolution=72, capping=True).triangulate()
    boss.point_data['s'] = np.full(boss.n_points, float(sigma_b(0.0)))
    parts = [tapered_box_local(s, boom_hw(s), boom_hd(s), sigma_b(s)), boss]
    hd_t = float(boom_hd(13.55))
    parts.append(box_local(13.5, 14.18, -0.17, 0.17, -hd_t, hd_t + 0.06, 0.0))   # boom head
    if with_lugs:
        hd_l = float(boom_hd(S_LUG))
        for y0, y1 in ((-0.29, -0.17), (0.17, 0.29)):
            parts.append(box_local(S_LUG - 0.3, S_LUG + 0.3, y0, y1, -hd_l - 0.24, -hd_l + 0.02,
                                   sigma_b(S_LUG)))
    return merge(parts)


def boom_world(theta, with_lugs=True, ghost=False):
    e, n = boom_e_n(theta)
    m = boom_local(with_lugs, ghost)
    m.transform(frame_matrix(P_PIV, e, np.array([0, 1.0, 0]), n), inplace=True)
    return m


def boom_point(theta, s, nn=0.0):
    e, n = boom_e_n(theta)
    return P_PIV + s * e + nn * n


def lug_pin(theta):
    return boom_point(theta, S_LUG, -(float(boom_hd(S_LUG)) + 0.13))


def sheave_center(theta):
    return boom_point(theta, 13.98, 0.1)


def theta_of_t(t):
    u = np.clip((t - 0.5) / 6.5, 0, 1)
    v = u + 0.3541 * u * (1 - u)
    return 15.0 + 47.0 * v * v * (3 - 2 * v)


def hook_history(t_end=3.2, dt=0.002):
    """Pendulum hook (block centre) driven by the sheave motion; returns times, positions, sway."""
    ts = np.arange(0.0, t_end + 1e-9, dt)
    T = np.array([sheave_center(theta_of_t(t)) + [R_SHEAVE - 0.11, 0, 0] for t in ts])
    acc = np.gradient(np.gradient(T, dt, axis=0), dt, axis=0)
    g, c = 9.81, 0.35
    phi, om = 0.0, 0.0
    phis = []
    for i in range(len(ts)):
        ax, az = acc[i, 0], acc[i, 2]
        al = -(g + az) / L_CABLE * math.sin(phi) - ax / L_CABLE * math.cos(phi) - c * om
        om += al * dt
        phi += om * dt
        phis.append(phi)
    phis = np.array(phis)
    Hc = T + L_CABLE * np.c_[np.sin(phis), np.zeros_like(phis), -np.cos(phis)]
    return ts, T, Hc, phis


def cyl_y(center, r, length, res=48):
    return pv.Cylinder(center=center, direction=(0, 1, 0), radius=r, height=length,
                       resolution=res, capping=True).triangulate()


def prism_xz(profile, y0, y1):
    pts = np.array([[x, y0, z] for x, z in profile], float)
    face = pv.PolyData(pts, np.hstack([[len(pts)], np.arange(len(pts))]))
    return face.extrude((0, y1 - y0, 0), capping=True).triangulate()


def prism_xy(profile, z0, z1):
    pts = np.array([[x, y, z0] for x, y in profile], float)
    face = pv.PolyData(pts, np.hstack([[len(pts)], np.arange(len(pts))]))
    return face.extrude((0, 0, z1 - z0), capping=True).triangulate()


def flat_poly_xz(profile, y):
    pts = np.array([[x, y, z] for x, z in profile], float)
    return pv.PolyData(pts, np.hstack([[len(pts)], np.arange(len(pts))])).triangulate()


def hook_assembly(top, ph):
    """Hook block hanging from point `top` (spherical joint S1), swayed by angle ph.
    Returns (block meshes, hook-bowl centre)."""
    down = np.array([math.sin(ph), 0.0, -math.cos(ph)])
    side = np.array([math.cos(ph), 0.0, math.sin(ph)])
    M = frame_matrix(top, side, np.array([0, 1.0, 0]), -down)      # local z = up
    sheave = cyl_y((0, 0, -0.34), 0.27, 0.36, 56)
    body = pv.Box(bounds=(-0.27, 0.27, -0.17, 0.17, -1.0, -0.34)).triangulate()
    cheek = cyl_y((0, 0, -0.34), 0.29, 0.26, 56)
    shank = tube(np.array([[0, 0, -1.0], [0, 0, -1.2]]), 0.065, n_sides=28)
    angs = np.radians(np.linspace(150, 392, 64))
    c = np.array([0.0, 0.0, -1.42])
    arc = np.c_[0.21 * np.cos(angs), np.zeros_like(angs), -1.42 + 0.21 * np.sin(angs)]
    arc = np.vstack([[0, 0, -1.18], arc])
    hook = tube(arc, 0.062, n_sides=28)
    tipb = pv.Sphere(radius=0.062, center=arc[-1], theta_resolution=24, phi_resolution=24)
    meshes = []
    for m in (sheave, body, cheek, shank, hook, tipb):
        m = m.copy()
        m.transform(M, inplace=True)
        meshes.append(m)
    bowl = top + down * 1.42
    return meshes, bowl



def blob_shadow(cx, cy, rx, ry, z, alpha, color='#000000', nr=24, nt=96):
    """Soft contact shadow: elliptical disc with a smooth radial alpha falloff."""
    rr = np.linspace(0, 1, nr)
    tt = np.linspace(0, 2 * np.pi, nt, endpoint=False)
    R, T = np.meshgrid(rr, tt, indexing='ij')
    pts = np.c_[cx + rx * (R * np.cos(T)).ravel(), cy + ry * (R * np.sin(T)).ravel(), np.full(R.size, z)]
    faces = []
    for i in range(nr - 1):
        for j in range(nt):
            a, b = i * nt + j, i * nt + (j + 1) % nt
            faces += [4, a, b, b + nt, a + nt]
    m = pv.PolyData(pts, np.array(faces))
    a_ = alpha * (1 - R.ravel() ** 2) ** 2
    rgb = np.array(pv.Color(color).int_rgb, float)
    m.point_data['rgba'] = np.c_[np.tile(rgb, (len(pts), 1)), 255 * a_].astype(np.uint8)
    return m


def scene_crane(th):
    cmap = make_cmap(th)
    B = th['body']
    items, fit = [], []
    mt = mat(th)

    edge_src = []

    def add(mesh, color, edges=True, **kw):
        k = dict(mt)
        k.update(kw)
        items.append((mesh, dict(color=color, smooth_shading=True, split_sharp_edges=True, **k)))
        fit.append(mesh.points)
        if edges:
            edge_src.append(mesh)

    # ground plate (Ground body)
    add(pv.Box(bounds=(-4.6, 5.2, -3.4, 3.4, -0.3, 0.0)), B['ground'],
        ambient=0.55 if th['light'] else 0.45, diffuse=0.55, specular=0.05)
    # slewing base + slew bearing
    add(pv.Cylinder(center=(0, 0, 0.42), direction=(0, 0, 1), radius=1.2, height=0.84,
                    resolution=120).triangulate(), B['base'])
    add(pv.Cylinder(center=(0, 0, 0.92), direction=(0, 0, 1), radius=1.1, height=0.16,
                    resolution=120).triangulate(), B['sheave'])
    # superstructure: turntable deck, nose for the cylinder lugs, machinery house
    add(pv.Box(bounds=(-2.4, 1.7, -1.15, 1.15, 1.0, 1.6)).triangulate(), B['deck'])
    add(pv.Box(bounds=(1.6, 2.45, -0.5, 0.5, 1.0, 1.24)).triangulate(), B['deck'])
    add(prism_xz([(-2.25, 1.6), (-0.45, 1.6), (-0.45, 2.05), (-0.75, 2.3), (-2.25, 2.3)],
                 -1.0, 1.0), B['base'])
    # counterweight with a rounded rear (plan view)
    t = np.linspace(-np.pi / 2, np.pi / 2, 40)
    cw = [(-2.25, -1.3)] + [(-3.0 - 0.5 * math.cos(a), 1.3 * math.sin(a)) for a in t] + [(-2.25, 1.3)]
    add(prism_xy(cw[::-1], 0.95, 2.45), B['cw'])
    # boom-foot side plates (box + disc around the pin)
    for y0 in (0.47, -0.57):
        add(pv.Box(bounds=(0.42, 1.28, y0, y0 + 0.1, 1.6, 2.4)).triangulate(), B['deck'])
        add(cyl_y((P_PIV[0], y0 + 0.05, P_PIV[2]), 0.43, 0.1, 72), B['deck'])
    # cylinder base lugs
    for y0 in (0.25, -0.33):
        add(pv.Box(bounds=(1.78, 2.22, y0, y0 + 0.08, 1.0, R3[2])).triangulate(), B['deck'])
        add(cyl_y((R3[0], y0 + 0.04, R3[2]), 0.22, 0.08, 56), B['deck'])
    # operator cab on the far side, sloped windscreen, side window facing the boom
    cab = [(0.05, 1.6), (1.75, 1.6), (1.75, 2.55), (1.4, 3.25), (0.05, 3.25)]
    add(prism_xz(cab, 0.74, 1.74), B['cab'])
    gl = dict(color=B['glass'], smooth_shading=False, **mat(th, 'glass'))
    items.append((flat_poly_xz([(0.25, 2.2), (1.58, 2.2), (1.58, 2.56), (1.32, 3.08), (0.25, 3.08)],
                               0.73), dict(gl)))

    # boom (flexible body) coloured by bending stress
    boom = boom_world(THETA_NOW)
    items.append((boom, dict(scalars='s', cmap=cmap, clim=(0, 180), show_scalar_bar=False,
                             smooth_shading=True, split_sharp_edges=True, **mt)))
    fit.append(boom.points)
    sc = sheave_center(THETA_NOW)
    add(cyl_y(sc, R_SHEAVE, 0.2, 72), B['sheave'])

    # ghost booms (earlier positions)
    gcol = np.array(pv.Color(th['ghost']).int_rgb, float)
    for a in GHOST_ANGLES:
        gb = boom_world(a, ghost=True)
        sl = gb.point_data['s']
        k = np.clip((sl - 3.2) / 4.0, 0, 1)
        k = k * k * (3 - 2 * k)
        rgba = np.c_[np.tile(gcol, (gb.n_points, 1)), 255 * th['boom_ghost_op'] * k]
        gb.point_data['rgba'] = rgba.astype(np.uint8)
        items.append((gb, dict(scalars='rgba', rgba=True, smooth_shading=True, split_sharp_edges=True,
                               ambient=0.55, diffuse=0.55, specular=0.1)))
        fit.append(gb.points)

    # hydraulic luff cylinder (barrel + rod)
    R4 = lug_pin(THETA_NOW)
    ax = (R4 - R3) / np.linalg.norm(R4 - R3)
    add(cyl_y(R3, 0.21, 0.46, 56), B['barrel'])
    add(tube(sample(R3 + 0.1 * ax, R3 + 2.3 * ax, 2), 0.23, n_sides=56), B['barrel'])
    add(tube(sample(R3 + 2.22 * ax, R3 + 2.36 * ax, 1), 0.25, n_sides=56), B['sheave'])
    add(tube(sample(R3 + 2.3 * ax, R4 - 0.12 * ax, 2), 0.105, n_sides=48), B['rod'],
        **{k: v for k, v in mat(th, 'chrome').items()})
    add(cyl_y(R4, 0.16, 0.32, 56), B['barrel'])

    # hoist cable (two falls) + hook block
    ts, T, Hc, phis = hook_history()
    top, ph = Hc[-1], phis[-1]
    side = np.array([math.cos(ph), 0.0, math.sin(ph)])
    for a, off in ((sc + [R_SHEAVE, 0, 0], 0.16), (sc + [R_SHEAVE - 0.36, 0, -0.12], -0.16)):
        add(tube(sample(a, top + side * off - np.array([0, 0, 0.3]), 1), 0.026, n_sides=16), B['cable'])
    meshes, bowl = hook_assembly(top, ph)
    for m in meshes:
        add(m, B['hook'])

    # joint markers (accent): pins along the pin axes, slew ring, spherical hook joint
    acc = dict(color=th['accent'], smooth_shading=True, split_sharp_edges=True, **mat(th, 'accent'))
    for c, r, ln in ((P_PIV, 0.12, 1.5), (R3, 0.1, 0.9), (R4, 0.1, 0.8)):
        items.append((cyl_y(c, r, ln, 48), dict(acc)))
    items.append((ring((0, 0, 1.01), (0, 0, 1), 1.16, 0.045), dict(acc)))
    items.append((pv.Sphere(radius=0.12, center=top, theta_resolution=40, phi_resolution=40),
                  dict(acc)))
    # selected joint R2: halo ring at the pin end on the camera side (-y)
    items.append((ring(P_PIV + [0, -0.8, 0], (0, 1, 0), 0.32, 0.035), dict(acc)))

    # hook trajectory (thin smooth curve through the hook bowl) + time ticks every 0.4 s
    traj = T + (L_CABLE + 1.42) * np.c_[np.sin(phis), np.zeros_like(phis), -np.cos(phis)]
    items.append((tube(traj[::4], 0.035, n_sides=16), dict(color=th['secondary'], smooth_shading=True,
                                                           **mat(th))))
    ticks = [pv.Sphere(radius=0.085, center=traj[int(round(tk / 0.002))], theta_resolution=20,
                       phi_resolution=20) for tk in np.arange(0.4, 3.0, 0.4)]
    items.append((merge(ticks), dict(color=th['secondary'], smooth_shading=True, **mat(th))))
    fit.append(traj)

    sh_a = 0.30 if th['light'] else 0.45
    for (cx_, cy_, rx_, ry_, a_) in ((0.0, 0.0, 2.0, 2.0, sh_a), (-1.0, 0.0, 3.4, 2.2, 0.5 * sh_a)):
        items.append((blob_shadow(cx_, cy_, rx_, ry_, 0.004, a_), dict(scalars='rgba', rgb=True,
                                                                      lighting=False)))
    edge_src.append(boom)
    if os.environ.get('FLX_EDGES', '1') == '1':
        ed = merge([m.extract_feature_edges(feature_angle=40, boundary_edges=True, non_manifold_edges=False,
                                            manifold_edges=False) for m in edge_src])
        ecol = '#2A3038' if th['light'] else '#0B0C0F'
        items.append((ed, dict(color=ecol, line_width=float(os.environ.get('FLX_EW', '2.2')),
                               opacity=0.55 if th['light'] else 0.7, lighting=False)))
    if th['grid']:
        items.append((ground_grid(th, -12, 22, -12, 12, -0.31), dict(scalars='rgb', rgb=True,
                                                                     lighting=False)))
    fitp = np.vstack([f for f in fit if len(f)])
    cam = dict(az=float(os.environ.get('FLX_AZ', '22')), el=float(os.environ.get('FLX_EL', '13')),
               va=30.0, fill_w=0.70, fill_h=0.74, cx=0.5, cy=0.5)
    return dict(items=items, fit=fitp, cam=cam, extra={}, fx=os.environ.get('FLX_FX', ''))


# --------------------------------------------------------------------------- camera + compositing
def comp_matrix(pl):
    M = pl.camera.GetCompositeProjectionTransformMatrix(W / H, -1, 1)
    return np.array([[M.GetElement(i, j) for j in range(4)] for i in range(4)])


def project(pl, pts, with_w=False):
    m = comp_matrix(pl)
    Ph = np.c_[np.asarray(pts, float), np.ones(len(pts))] @ m.T
    nd = Ph[:, :3] / Ph[:, 3:4]
    x, y = (nd[:, 0] + 1) / 2 * W, (1 - nd[:, 1]) / 2 * H
    if with_w:
        return x, y, Ph[:, 3]
    return x, y


def cam_basis(pos, fp, up):
    d = np.asarray(fp, float) - np.asarray(pos, float)
    d /= np.linalg.norm(d)
    r = np.cross(d, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, d)
    return d, r, u


def fit_camera(pl, pts, az, el, va, fill_w=0.7, fill_h=0.7, cx=0.5, cy=0.5, iters=60):
    """Dolly + pan along a fixed view direction until the projected bbox of `pts` is centred
    at (cx, cy) and fills fill_w of the width or fill_h of the height (whichever binds)."""
    up = np.array([0, 0, 1.0])
    vdir = dir_from(az, el)
    fp = 0.5 * (pts.min(0) + pts.max(0))
    dist = 1.6 * np.linalg.norm(pts.max(0) - pts.min(0)) / (2 * math.tan(math.radians(va) / 2))
    pl.camera.view_angle = va
    for _ in range(iters):
        pos = fp + vdir * dist
        pl.camera_position = [tuple(pos), tuple(fp), tuple(up)]
        x, y, w = project(pl, pts, with_w=True)
        if (w <= 0.05 * dist).any():          # something behind / too close to the camera
            dist *= 1.3
            continue
        bw, bh = x.max() - x.min(), y.max() - y.min()
        k = min(fill_w * W / bw, fill_h * H / bh)
        mx, my = 0.5 * (x.max() + x.min()), 0.5 * (y.max() + y.min())
        d, r, u = cam_basis(pos, fp, up)
        wpp = 2 * dist * math.tan(math.radians(va) / 2) / H
        fp = fp + 0.7 * (r * (mx - cx * W) * wpp - u * (my - cy * H) * wpp)
        dist = dist / float(np.clip(k, 0.8, 1.25)) ** 0.7
    pos = fp + vdir * dist
    pl.camera_position = [tuple(pos), tuple(fp), tuple(up)]
    x, y = project(pl, pts)
    return dict(pos=pos, fp=fp, up=up, bbox=(x.min(), y.min(), x.max(), y.max()))


def font(size):
    return ImageFont.truetype(FONT_SEMI, size)


def draw_triad(im, d, r, u, th, origin=(118, 972), length=60):
    SS, size = 4, 260
    patch = Image.new('RGBA', (size * SS, size * SS), (0, 0, 0, 0))
    dr = ImageDraw.Draw(patch)
    c = np.array([size / 2, size / 2]) * SS
    axes = [(np.array([1.0, 0, 0]), 'X', th['axes'][0]), (np.array([0, 1.0, 0]), 'Y', th['axes'][1]),
            (np.array([0, 0, 1.0]), 'Z', th['axes'][2])]
    axes.sort(key=lambda a: -float(np.dot(a[0], d)))
    f = font(23 * SS)
    lw = 5 * SS
    for vec, lab, col in axes:
        p = np.array([np.dot(vec, r), -np.dot(vec, u)])
        pl_ = np.linalg.norm(p)
        pn = p / pl_ if pl_ > 1e-6 else np.array([0.0, -1.0])
        tip = c + p * length * SS
        base = tip - pn * 15 * SS
        dr.line([tuple(c), tuple(base)], fill=col, width=lw)
        dr.ellipse([c[0] - lw / 2, c[1] - lw / 2, c[0] + lw / 2, c[1] + lw / 2], fill=col)
        perp = np.array([-pn[1], pn[0]])
        tri = [tuple(tip), tuple(base + perp * 7.5 * SS), tuple(base - perp * 7.5 * SS)]
        dr.polygon(tri, fill=col)
        lp = tip + pn * 17 * SS
        dr.text(tuple(lp), lab, font=f, fill=th['muted'], anchor='mm')
    rr = 5.5 * SS
    dr.ellipse([c[0] - rr, c[1] - rr, c[0] + rr, c[1] + rr], fill=th['muted'])
    patch = patch.resize((size, size), Image.LANCZOS)
    im.alpha_composite(patch, (int(origin[0] - size / 2), int(origin[1] - size / 2)))


def draw_probe_label(im, node_px, ring_px, text, th, direction=(-1.0, 1.0), leader=62):
    """Leader from the probe ring to a pill label (accent fill, on-accent text)."""
    SS = 4
    x0, y0 = node_px
    dvec = np.array(direction, float)
    dvec /= np.linalg.norm(dvec)
    start = np.array([x0, y0]) + dvec * ring_px
    end = start + dvec * leader
    f = font(25 * SS)
    bbox = f.getbbox(text)
    tw, tht = (bbox[2] - bbox[0]) / SS, (bbox[3] - bbox[1]) / SS
    padx, pady = 11, 6
    pw, ph = tw + 2 * padx, tht + 2 * pady + 2
    # pill anchored so the leader meets its nearest corner region
    if dvec[0] < 0:
        px1 = end[0] + 0.0
        px0 = px1 - pw
    else:
        px0 = end[0]
        px1 = px0 + pw
    py0 = end[1] - ph / 2 if abs(dvec[1]) < 0.3 else (end[1] if dvec[1] > 0 else end[1] - ph)
    py1 = py0 + ph
    X0 = int(min(start[0], px0) - 20)
    Y0 = int(min(start[1], py0) - 20)
    X1 = int(max(start[0], px1) + 20)
    Y1 = int(max(start[1], py1) + 20)
    pw_, ph_ = X1 - X0, Y1 - Y0
    patch = Image.new('RGBA', (pw_ * SS, ph_ * SS), (0, 0, 0, 0))
    dr = ImageDraw.Draw(patch)

    def P(x, y):
        return ((x - X0) * SS, (y - Y0) * SS)

    # end of leader joins the pill edge
    jx = px1 if dvec[0] < 0 else px0
    jy = py0 if dvec[1] > 0 else py1
    jx = jx - (12 if dvec[0] < 0 else -12)
    dr.line([P(*start), P(jx, jy)], fill=th['accent'], width=3 * SS)
    rad = ph / 2 * SS if th.get('pill', True) else 6 * SS
    dr.rounded_rectangle([P(px0, py0), P(px1, py1)], radius=min(rad, 9 * SS), fill=th['accent'])
    dr.text(P(0.5 * (px0 + px1), 0.5 * (py0 + py1) + 0.5), text, font=f, fill=th['on_accent'],
            anchor='mm')
    patch = patch.resize((pw_, ph_), Image.LANCZOS)
    im.alpha_composite(patch, (X0, Y0))


def set_background(pl, th):
    bottom, top = th['bg']
    if top:
        pl.set_background(bottom, top=top)
    else:
        pl.set_background(bottom)


def render(scene, theme, out_dir=HERE, verbose=True):
    th = THEMES[theme]
    S = scene_crane(th) if scene == 'mbd' else scene_bridge(th, scene)
    pl = pv.Plotter(off_screen=True, window_size=(W, H))
    set_background(pl, th)
    sil = []
    for mesh, kw in S['items']:
        if isinstance(mesh, str) and mesh == '__silhouette__':
            sil.append(kw)
            continue
        pl.add_mesh(mesh, **kw)
    info = fit_camera(pl, S['fit'], **S['cam'])
    d, r, u = cam_basis(info['pos'], info['fp'], info['up'])
    for kw in sil:
        pl.add_silhouette(kw['mesh'], color=kw['color'], line_width=kw['line_width'], feature_angle=False)
    labels = []
    if 'probe' in S['extra']:
        n13 = S['extra']['probe']
        vc = info['pos'] - n13
        vc /= np.linalg.norm(vc)
        ring_r = 0.42
        pl.add_mesh(ring(n13 + vc * 0.25, vc, ring_r, 0.05),
                    color=th['accent'], smooth_shading=True, **mat(th, 'accent'))
        pl.add_mesh(pv.Sphere(radius=0.2, center=n13, theta_resolution=40, phi_resolution=40),
                    color=th['accent'], smooth_shading=True, **mat(th, 'accent'))
        x, y = project(pl, np.array([n13, n13 + r * ring_r]))
        labels.append(((x[0], y[0]), abs(x[1] - x[0]), 'N13'))
    fx = S.get('fx', os.environ.get('FLX_FX', ''))
    if 'ssao' in fx:
        pl.enable_ssao(radius=float(os.environ.get('FLX_SSAO_R', '0.6')), bias=0.02, kernel_size=256, blur=True)
    if 'shadows' in fx:
        pl.enable_shadows()
    pl.enable_depth_peeling(number_of_peels=12, occlusion_ratio=0.0)
    pl.enable_anti_aliasing('ssaa')
    pl.renderer.ResetCameraClippingRange()
    img = pl.screenshot(return_img=True)
    pl.close()
    im = Image.fromarray(img).convert('RGBA')
    draw_triad(im, d, r, u, th)
    for (px, py), rp, txt in labels:
        draw_probe_label(im, (px, py), rp + 4, txt, th)
    out = os.path.join(out_dir, f'{scene}-{theme}{os.environ.get("FLX_SUFFIX", "")}.png')
    im.convert('RGB').save(out, optimize=True)
    if verbose:
        bb = info['bbox']
        print(f'{scene}-{theme}: bbox x {bb[0]:.0f}-{bb[2]:.0f} ({(bb[2] - bb[0]) / W:.0%}) '
              f'y {bb[1]:.0f}-{bb[3]:.0f} ({(bb[3] - bb[1]) / H:.0%}) -> {out}')
    return out


def main(argv):
    scenes = [a for a in argv if a in SCENES] or list(SCENES)
    themes = [a for a in argv if a in THEMES] or list(THEMES)
    for sc in scenes:
        for th in themes:
            render(sc, th)


if __name__ == '__main__':
    main(sys.argv[1:])
