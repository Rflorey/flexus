"""What the tests of the steel checks share: sections by their sizes in mm, moment diagrams by
their loads, and one member checked in one combination, as a worked example in a book has it."""

from types import SimpleNamespace

import numpy as np

from flexus.core.design import en1993
from flexus.core.design.runs import ALONG, Acting, Spans
from flexus.core.design.steel import KINDS
from flexus.core.model.design import Design
from flexus.core.model.project import SectionDef

MM = 1e-3
NOTHING = np.zeros(len(ALONG))
#: The stiffness that the books take: E = 210 GPa and G = 81 GPa.
E, NU = 210e9, 210 / (2 * 81) - 1


def i(h, b, tw, tf, r, **more):
    """An I or H section, in mm."""
    return SectionDef("i", dict(h=h * MM, b=b * MM, tw=tw * MM, tf=tf * MM, r=r * MM), **more)


def box(h, b, t, made="hot"):
    """A rectangular tube, in mm, hot finished unless it says otherwise."""
    return SectionDef("box", dict(h=h * MM, b=b * MM, t=t * MM), made=made)


def tube(d, t, made="hot"):
    """A round tube, in mm."""
    return SectionDef("pipe", dict(d=d * MM, t=t * MM), made=made)


def steel(section, fy, nominal=None, nu=NU):
    """The Steel of one section of the yield strength ``fy``, in MPa."""
    return en1993.Steel.of(KINDS[section.shape],
                           [(section, fy * 1e6, (nominal or fy) * 1e6, E, nu)])


def at(section, fy, N=0.0, Vy=0.0, Vz=0.0, My=0.0, Mz=0.0, T=0.0, strong=0, **design):
    """The checks of the section under forces in kN and kN m, N positive in tension."""
    forces = {name: np.full((1, 1, 1), value * 1e3) for name, value in
              (("N", N), ("Vy", Vy), ("Vz", Vz), ("T", T), ("My", My), ("Mz", Mz))}
    return en1993.sections(steel(section, fy), forces, np.array([strong]), Design(**design))


def line(start, end):
    """A moment diagram that goes straight from one end to the other."""
    return start + (end - start) * ALONG


def beam(length, start=0.0, end=0.0, points=(), load=0.0):
    """The moment diagram (kN m) of a beam ``length`` m long with the moments ``start`` and ``end``
    at its ends, forces ``points`` [(kN, m from the start)] and a uniform ``load`` (kN/m)."""
    x = ALONG * length
    moments = line(start, end) + load * x * (length - x) / 2
    for force, place in points:
        moments = moments + np.where(x < place, force * (length - place) / length * x,
                                     force * place / length * (length - x))
    return moments


def part(diagram, start, end):
    """The part of a diagram from ``start`` to ``end``, each a part of its length, as one."""
    return np.interp(start + (end - start) * ALONG, ALONG, diagram)


def acting(section, N=0.0, y=None, z=None, lateral=None, Ly=0.0, Lz=0.0, Lt=0.0, top=0.0,
           sways=(False, False), braced=None, tall=True, free=False, factor=np.nan,
           known=(True, True, True), load=0.0):
    """What acts along one member: ``N`` (kN, positive in compression), the diagrams (kN m) of the
    moments about y along the length that buckles about y, about z along that about z, and about y
    along the ``lateral`` one (that of ``y`` if None), which is taken as the one that buckles
    about z too, and the lengths (m), k included; ``braced`` are the first two for a k of no more
    than 1. ``top`` is where the loads act, 1 for the flange that positive moments compress.
    ``load`` is a uniform load in kN/m."""
    y, z = (NOTHING if part is None else np.asarray(part, float) * 1e3 for part in (y, z))
    lateral = y if lateral is None else np.asarray(lateral, float) * 1e3

    def largest(diagram):
        return np.abs(diagram).max()

    weak = steel(section, 355.0)
    here = Spans(
        strong=np.array([0]), length=np.array([[Ly, Lz]]), sways=np.array([sways]),
        braced=np.array([braced or (Ly, Lz)]), tall=np.array([tall]),
        turns=np.array([section.shape == "i" or weak.Iy[0] > weak.Iz[0] * (1 + 1e-6)]),
        lateral=np.array([Lt]), which=np.array([[0, 1, 1]]), known=np.array([known]),
        free=np.array([free]), flip=np.array([False]), run=np.array([1]), start=np.zeros(1),
        over=np.array([Lt]), beyond=np.array([False]), sides=np.array([[top, top]], dtype=float),
        factor=np.array([factor]))
    return Acting(
        here, N=np.full((1, 2, 1), max(N, 0.0) * 1e3),
        My=np.array([largest(y), largest(lateral), largest(lateral)]).reshape(1, 3, 1),
        Mz=np.full((1, 2, 1), largest(z)), pulled=np.full((1, 1), max(-N, 0.0) * 1e3),
        own=np.array([largest(y), largest(z)]).reshape(1, 2, 1),
        along_y=y[None, None], along_z=z[None, None],
        along_lateral=lateral[None, None], load=np.full((1, 1), load * 1e3))


def member(section, fy, lateral_by="general", interaction="B", nu=NU, gammas=(1.0, 1.0),
           nominal=None, **what):
    """The checks of a member against buckling, for what acting() makes of ``what``, and all the
    numbers that they go by: the same for buckling about y and about z, as the section has to be
    of one class in both."""
    design = Design("en-1993", *gammas, lateral=lateral_by, interaction=interaction)
    found = en1993.members(steel(section, fy, nominal, nu), acting(section, **what), design)
    assert found.about_y.cls == found.about_z.cls
    return SimpleNamespace(**vars(found.about_z), about_y=found.about_y, about_z=found.about_z)


def one(value):
    """The number in an array that has only one."""
    return float(np.ravel(value)[0])
