"""What the tests of the checks to AISC 360 share: one section or one member in the units of the
examples in its books, kips, inches and feet."""

import numpy as np
from steel_books import ALONG, acting

from flexus.core.design import aisc360
from flexus.core.design.steel import KINDS
from flexus.core.model.design import Design
from flexus.core.model.project import SectionDef
from flexus.core.sections import catalogues

IN, KIP, KSI = 0.0254, 4448.2216152605, 6894757.293168
FT, KIP_FT, KIP_IN = 12 * IN, 12 * IN * KIP, IN * KIP
#: The stiffness that the books take: E = 29,000 ksi, and G = 11,200 ksi or close to it.
E, NU = 29000 * KSI, 0.3
LRFD, ASD = Design("aisc-lrfd"), Design("aisc-asd")
#: The moments of a beam with a uniform load, as parts of the largest.
BOWED = 4 * ALONG * (1 - ALONG)


def w(name):
    """A section of the catalogue, "W14x90"."""
    found = catalogues.lookup(name)
    return SectionDef(found.shape, dict(found.params), found.size)


def plates(d, bf, tw, tf):
    """An I welded together from plates, in inches."""
    return SectionDef("i", dict(h=d * IN, b=bf * IN, tw=tw * IN, tf=tf * IN, r=0.0), made="welded")


def box(d, b, t, **more):
    """A rectangular tube with a wall ``t`` thick, in inches."""
    return SectionDef("box", dict(h=d * IN, b=b * IN, t=t * IN), **more)


def rounded(d, b, t, ro, ri):
    """A rectangular tube whose corners have the radii ``ro`` outside and ``ri`` inside, in
    inches."""
    return SectionDef("box", dict(h=d * IN, b=b * IN, t=t * IN, ro=ro * IN, ri=ri * IN))


def tube(d, t):
    """A round tube, in inches."""
    return SectionDef("pipe", dict(d=d * IN, t=t * IN))


def steel(section, fy, fu=None):
    """The Steel of one section, with its strengths in ksi."""
    fu = None if fu is None else fu * KSI
    return aisc360.Steel.of(KINDS[section.shape], [(section, fy * KSI, fy * KSI, E, NU, fu)])


def at(section, fy, design=LRFD, N=0.0, Vx=0.0, Vy=0.0, Mx=0.0, My=0.0, T=0.0, fu=None):
    """The checks of the section under forces in kips and kip ft, N positive in tension. The shear
    ``Vx`` goes with the moment ``Mx``, along the depth."""
    forces = {name: np.full((1, 1, 1), value) for name, value in
              (("N", N * KIP), ("Vz", Vx * KIP), ("Vy", Vy * KIP), ("My", Mx * KIP_FT),
               ("Mz", My * KIP_FT), ("T", T * KIP_FT))}
    return aisc360.sections(steel(section, fy, fu), forces, np.array([0]), design)


def member(section, fy, design=LRFD, N=0.0, x=None, y=None, lateral=None, Lx=0.0, Ly=0.0, Lb=0.0,
           fu=None, **more):
    """The checks of a member between the points that hold it: ``N`` in kips, positive in
    compression, the diagrams of the moments about ``x`` and ``y`` in kip ft (a number for one
    that is the same all along) and lengths in feet; see steel_books.acting for the rest."""
    def diagram(value):
        return None if value is None else np.broadcast_to(
            np.asarray(value, float) * KIP_FT / 1e3, ALONG.shape)

    acts = acting(section, N * KIP / 1e3, diagram(x), diagram(y), diagram(lateral), Lx * FT,
                  Ly * FT, Lb * FT, **more)
    return aisc360.members(steel(section, fy, fu), acts, design)
