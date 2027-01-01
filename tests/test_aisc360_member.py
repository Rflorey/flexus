"""Whether a member carries its forces between the points that hold it, to AISC 360-22
(flexus.core.design.aisc360.member): beside the published examples that docs/verification.md
lists, and by hand where there is none."""

import math

import numpy as np
import pytest
from aisc_books import (
    ASD,
    BOWED,
    FT,
    IN,
    KIP,
    KIP_FT,
    KSI,
    LRFD,
    E,
    at,
    box,
    member,
    plates,
    steel,
    tube,
    w,
)
from steel_books import ALONG, acting, line, one, part

from flexus.core.design import aisc360
from flexus.core.design.aisc360.member import BOWS, alpha, softened
from flexus.fea.analyses.bowing import MOST

BOTH = pytest.mark.parametrize("design", [LRFD, ASD], ids=["LRFD", "ASD"])


def carries(design, section, fy, Lx, Ly, Lb=None, **more):
    """How much compression (kips) a column can have."""
    r = member(section, fy, design, 100, Lx=Lx, Ly=Ly, Lb=Ly if Lb is None else Lb, **more)
    return 100 / max(one(r.compression_strong), one(r.compression_weak), one(r.torsional))


# ---- columns ------------------------------------------------------------------------------------

#: What each example finds for a column, by LRFD and by ASD (kips): its number, the section, Fy
#: (ksi), and the lengths for buckling about x and about y, K included (ft).
COLUMNS = [
    ("E.1A", w("W14x120"), 65, 30, 30, 865, 569),
    ("E.1B", w("W14x90"), 65, 30, 19, 1080, 719),
    ("E.1C", w("W14x132"), 50, 30, 30, 892, 594),
    ("E.1D", w("W14x90"), 50, 30, 15, 927, 617),
    ("E.2 of plates, slender web", plates(17, 8, 0.25, 1), 50, 15, 15, 500, 332),
    ("E.9", box(12, 10, 0.349), 50, 16, 16, 556, 370),
    ("E.9 of 46 ksi, slender walls", box(12, 10, 0.349), 46, 16, 16, 518, 344),
    ("H.1B", w("W14x99"), 50, 14, 14, 1130, 751),
]


@BOTH
@pytest.mark.parametrize("name, section, fy, Lx, Ly, lrfd, asd", COLUMNS,
                         ids=[its[0].split(" of")[0] + (" weaker" if "46" in its[0] else "")
                              for its in COLUMNS])
def test_the_columns_of_the_published_examples(design, name, section, fy, Lx, Ly, lrfd, asd):
    assert carries(design, section, fy, Lx, Ly) == pytest.approx(
        lrfd if design is LRFD else asd, rel=0.01)


def test_a_column_of_the_guide_to_the_manual():
    assert carries(LRFD, w("W10x19"), 50, 30, 6) / 0.9 == pytest.approx(161.7, rel=0.01)


def test_a_column_goes_by_e3():
    """Where the elastic stress takes over, at Fy / Fe = 2.25, and what is left of a very long
    one."""
    kind = steel(w("W14x132"), 50)
    r_y, area = one(kind.ry), one(kind.A)
    long = math.pi * math.sqrt(29000 * 2.25 / 50) * r_y / FT
    either = [carries(LRFD, w("W14x132"), 50, 1, L) / 0.9 * KIP / area / KSI
              for L in (0.999 * long, 1.001 * long)]
    assert either == pytest.approx([50 * 0.658**2.25] * 2, rel=0.004)
    assert carries(LRFD, w("W14x132"), 50, 1, 3 * long) == pytest.approx(
        0.9 * 0.877 * 50 / 2.25 / 9 * KSI * area / KIP)
    # and of one that is held all along
    assert carries(LRFD, w("W14x132"), 50, 0, 0) == pytest.approx(0.9 * 50 * KSI * area / KIP)


@BOTH
def test_the_most_that_any_strut_carries(design):
    """That of a column without slender parts, over the length that it buckles over: what the
    members that can't be checked are held against. A slender section carries less."""
    def compared(section, L):
        kind = steel(section, 50)
        r_y, A = one(kind.ry), one(kind.A)
        most = aisc360.most(L * FT / r_y, A, E, 50 * KSI, design) / KIP
        return carries(design, section, 50, 0, L) / most

    for L in (0.1, 5, 15):
        assert compared(w("W14x132"), L) == pytest.approx(1)
        assert compared(box(24, 12, 0.25), L) <= 1 + 1e-9
    assert compared(box(24, 12, 0.25), 15) < 0.8
    # A slender one carries no more than the analysis of chapter C has it carry as it is: 0.9 of
    # what buckles it there, with 0.8 of its stiffness, and by ASD under 1.6 times its loads.
    usable = 0.9 if design is LRFD else 1 / 1.67
    bows = BOWS * 0.8 / alpha(design)
    assert BOWS == MOST and bows < usable * 0.877
    assert 1 < compared(w("W14x132"), 30) < compared(w("W14x132"), 60)
    assert compared(w("W14x132"), 60) == pytest.approx(usable * 0.877 / bows)
    # Of a steel whose strength nobody knows it is Euler's load that counts.
    assert aisc360.most(150.0, 0.01, E, math.inf, design) == pytest.approx(
        bows * math.pi**2 * E / 150**2 * 0.01)
    assert aisc360.most(0.0, 0.01, E, 50 * KSI, design) == pytest.approx(usable * 50 * KSI * 0.01)


def test_a_column_that_is_held_from_turning_only_at_its_ends_twists():
    """E4: with its flanges held sideways halfway up, a column can still twist over all of its
    length. By hand."""
    section = w("W14x90")
    kind = steel(section, 50)
    G, Cw, J, A = (one(getattr(kind, name)) for name in ("G", "Cw", "J", "A"))
    polar = one(kind.Ix) + one(kind.Iy)
    Fe = (math.pi**2 * E * Cw / (30 * FT)**2 + G * J) / polar
    r = member(section, 50, N=500, Lx=30, Ly=15, Lb=30)
    assert one(r.Fe_z) == pytest.approx(Fe)
    assert one(r.torsional) == pytest.approx(
        500 * KIP / (0.9 * A * 0.658**(50 * KSI / Fe) * 50 * KSI))
    # Not one that is held against twisting as often as against buckling about y, nor a tube.
    assert one(member(section, 50, N=500, Lx=30, Ly=15, Lb=15).torsional) == 0
    assert one(member(box(8, 6, 0.349), 50, N=100, Lx=30, Ly=15, Lb=30).torsional) == 0
    # One end free: as half of one twice as long.
    free = member(section, 50, N=500, Lx=30, Ly=15, Lb=15, free=True)
    assert one(free.Fe_z) == pytest.approx(Fe)


def test_a_column_of_plates_can_twist_before_it_buckles():
    """E4 is for built-up columns however they are held. Wide thin flanges twist sooner than they
    bend: by hand, for flanges of 30 x 3/4 in on a web of 22.5 x 3/16 in."""
    section, L = plates(24, 30, 0.1875, 0.75), 41 * 12
    Iy, J = 2 * 0.75 * 30**3 / 12, (2 * 30 * 0.75**3 + 22.5 * 0.1875**3) / 3
    Ix = (30 * 24**3 - (30 - 0.1875) * 22.5**3) / 12
    Fez = (math.pi**2 * 29000 * Iy * 23.25**2 / 4 / L**2 + 29000 / 2.6 * J) / (Ix + Iy)
    Fey = math.pi**2 * 29000 * Iy / (45 + 22.5 * 0.1875) / L**2
    assert Fez < 0.85 * Fey
    r = member(section, 50, N=1000, Lx=41, Ly=41, Lb=41)
    assert one(r.Fe_z) / KSI == pytest.approx(Fez, rel=0.003)
    assert one(r.torsional) > 1.03 * one(r.compression_weak) > 0
    assert one(r.combined) == pytest.approx(one(r.torsional))
    # Not one that is held all along, nor a rolled one that is held from both alike.
    assert one(member(section, 50, N=1000, Lx=41, Ly=41, Lb=0).torsional) == 0
    assert one(member(w("W14x90"), 50, N=500, Lx=30, Ly=30, Lb=30).torsional) == 0


def test_slender_parts_leave_less_area_the_nearer_the_stress_is_to_yielding():
    """E7: at a low stress the parts of a long column don't buckle before it does."""
    short, long = (member(w("W16x31"), 50, N=100, Lx=L, Ly=L, Lb=L) for L in (2, 25))
    whole = one(steel(w("W16x31"), 50).A)
    assert one(short.Ae_y) < 0.93 * whole and one(long.Ae_y) == whole
    assert one(short.cls["compression_weak"]) == aisc360.CLASSES.index("slender")
    thin = member(tube(40, 0.2), 50, N=100, Lx=2, Ly=2)
    assert one(thin.Ae_y) / one(steel(tube(40, 0.2), 50).A) == pytest.approx(
        0.038 * 29000 / (50 * 200) + 2 / 3)


# ---- beams ---------------------------------------------------------------------------------------

def bends(design, section, fy, Lb, x, **more):
    """How large the largest moment (kip ft) of a diagram ``x`` can be, in a beam that is held only
    at its ends, with what the check found."""
    r = member(section, fy, design, x=100 * x, Lx=Lb, Ly=Lb, Lb=Lb, **more)
    return 100 / max(one(r.lateral), one(r.combined)), r


@BOTH
def test_the_beams_of_the_published_examples(design):
    lrfd = design is LRFD
    # F.1-2B: a W18x50 over 35 ft, braced at its thirds, the middle one.
    found, r = bends(design, w("W18x50"), 50, 35 / 3, part(BOWED, 1 / 3, 2 / 3))
    assert found == pytest.approx(304.7 if lrfd else 202.7, rel=0.01)
    assert one(r.actions.Cb) == pytest.approx(1.01, abs=0.005)
    assert one(r.Lp) / IN == pytest.approx(69.9, rel=0.004)  # with r_y = 1.65 in, rounded
    assert one(r.Lr) / FT == pytest.approx(16.9, rel=0.005)
    # F.1-3B: braced halfway.
    found, r = bends(design, w("W18x50"), 50, 17.5, part(BOWED, 0, 0.5))
    assert found == pytest.approx(289 if lrfd else 191, rel=0.01)
    assert one(r.actions.Cb) == pytest.approx(1.30, abs=0.005)
    # F.7: an HSS10x6x3/16 over 21 ft, for which its flange counts, not its length.
    found, r = bends(design, w("HSS10x6x3/16"), 50, 21, BOWED)
    assert found == pytest.approx(59.8 if lrfd else 39.8, rel=0.005)
    assert one(r.actions.Cb) == pytest.approx(1.14, abs=0.005)
    assert one(r.Lp) / IN == pytest.approx(210, rel=0.003)
    assert one(r.Lr) / IN == pytest.approx(5580, rel=0.003)


@pytest.mark.parametrize("Cb, nominal", [(1.0, 121.45), (1.2, 145.7)])
def test_a_beam_of_the_guide_to_the_manual(Cb, nominal):
    """A W18x35 over 15 ft, which buckles while it is elastic."""
    _, r = bends(LRFD, w("W18x35"), 50, 15, np.ones_like(ALONG), factor=Cb)
    assert one(r.Mnlt) / KIP_FT == pytest.approx(nominal, rel=0.003)


def test_cb_is_that_of_the_moments_between_the_points_that_hold_it():
    def Cb(diagram, **more):
        return one(member(w("W18x35"), 50, x=diagram, Lb=10, **more).actions.Cb)

    assert Cb(np.full_like(ALONG, 50)) == pytest.approx(1)
    assert Cb(line(100, 0)) == pytest.approx(1.67, abs=0.005)  # as in the Manual's Table 3-1
    assert Cb(line(100, -100)) == pytest.approx(2.27, abs=0.005)
    assert Cb(100 * BOWED) == pytest.approx(1.14, abs=0.005)
    assert Cb(100 * (1 - np.abs(2 * ALONG - 1))) == pytest.approx(1.32, abs=0.005)
    assert Cb(line(100, 0), free=True) == 1  # nothing holds the end of a cantilever (F1)
    assert Cb(line(100, 0), known=(True, True, False)) == 1  # nor does anybody know a typed one's
    assert Cb(line(100, 0), factor=1.3) == 1.3
    assert Cb(None) == 1  # no moment at all


def test_a_girder_with_a_slender_web_turns_over_by_its_flange():
    """F5: the elastic and the straight part, by hand."""
    section, root = plates(60, 16, 0.375, 1.0), math.sqrt(29000 / 50)
    h, S = 58, (16 * 60**3 - 15.625 * 58**3) / 12 / 30
    aw = h * 0.375 / 16
    Rpg = 1 - aw / (1200 + 300 * aw) * (h / 0.375 - 5.70 * root)
    rt = 16 / math.sqrt(12 * (1 + aw / 6))
    Lp, Lr = 1.1 * rt * root, math.pi * rt * math.sqrt(29000 / 35)
    even = np.ones_like(ALONG)
    for Lb, Fcr in ((0.9 * Lp, 50), ((Lp + Lr) / 2, 42.5), (1.5 * Lr, 35 / 2.25)):
        _, r = bends(LRFD, section, 50, Lb / 12, even)
        assert one(r.Mnlt) / KIP_FT == pytest.approx(Rpg * Fcr * S / 12, rel=1e-4)
    assert one(r.cls["lateral"]) == aisc360.CLASSES.index("slender")


def test_a_girder_with_a_noncompact_web_has_f4():
    section = plates(50, 14, 0.4, 1.0)
    h, S = 48, (14 * 50**3 - 13.6 * 48**3) / 12 / 25
    rt, J = 14 / math.sqrt(12 * (1 + h * 0.4 / 14 / 6)), (2 * 14 + h * 0.4**3) / 3
    long = 60 * 12
    twist = J / (S * 49)
    Fcr = math.pi**2 * 29000 / (long / rt)**2 * math.sqrt(1 + 0.078 * twist * (long / rt)**2)
    _, r = bends(LRFD, section, 50, 60, np.ones_like(ALONG))
    assert Fcr < 35  # elastic
    assert one(r.Mnlt) / KIP_FT == pytest.approx(Fcr * S / 12, rel=0.02)  # its J is a finer one


def test_loads_on_the_flange_in_compression_turn_a_beam_over_sooner():
    """The commentary to F1 leaves out the square root of F2-4 then. A W18x50 by hand, with the
    properties of the Manual's tables, in kips and inches."""
    def left(section, *feet):
        lengths = np.array(feet) * FT
        return aisc360.on_top(steel(section, 50).take(np.zeros(len(feet), int)), lengths, LRFD)

    J, Sx, Zx, ho, rts, Lp, Lr = 1.24, 88.9, 101, 17.4, 1.98, 5.83 * 12, 16.9 * 12
    elastic = 1 / math.sqrt(1 + 0.078 * J / (Sx * ho) * (30 * 12 / rts)**2)
    sooner = math.pi * rts * math.sqrt(29000 / 35)  # where it is elastic with such loads
    assert sooner == pytest.approx(14.9 * 12, rel=2e-3)
    on_top, middle = (50 * Zx - (50 * Zx - 35 * Sx) * (120 - Lp) / (its - Lp)
                      for its in (sooner, Lr))
    assert left(w("W18x50"), 5.8, 10, 30) == pytest.approx([1.0, on_top / middle, elastic],
                                                           rel=5e-3)
    # A slender web has none of it to lose (F5-4).
    assert left(plates(60, 12, 0.25, 1), 10, 20, 60) == pytest.approx([1.0, 1.0, 1.0])


@pytest.mark.parametrize("name", ["W18x50", "W30x90", "W12x14", "W14x90", "W8x31"])
def test_the_moment_factor_that_the_page_calls_safe_for_loads_on_top_is(name):
    """docs/design-checks-aisc.md divides Cb by the square root of F2-4: that leaves no more, but
    for a thousandth or two, than the formula without it."""
    whole = steel(w(name), 50)
    J, Sx, ho = whole.J[0], whole.Sx[0], whole.d[0] - whole.tf[0]
    rts = math.sqrt(math.sqrt(whole.Iy[0] * whole.Cw[0]) / Sx)
    for feet in (5, 10, 15, 20, 30, 45):
        root = math.sqrt(1 + 0.078 * J / (Sx * ho) * (feet * FT / rts)**2)
        even = dict(x=np.full_like(ALONG, 100), Lb=feet)
        typed = one(member(w(name), 50, **even, factor=1 / root).lateral)
        top = one(member(w(name), 50, **even).lateral) / one(
            aisc360.on_top(whole, np.array([feet * FT]), LRFD))
        assert typed >= top * 0.998 or typed == 0


def test_a_beam_that_is_held_all_along_cannot_turn_over():
    r = member(w("W18x35"), 50, x=np.full_like(ALONG, 100), Lb=0)
    assert one(r.lateral) == 0 and one(r.combined) == pytest.approx(
        100 / (one(r.Mcx) / KIP_FT))
    square = member(box(8, 8, 0.349), 50, x=np.full_like(ALONG, 100), Lb=1000)
    assert one(square.lateral) == 0


# ---- both ----------------------------------------------------------------------------------------

@BOTH
def test_the_published_example_of_compression_with_bending(design):
    """H.1B: a W14x99 over 14 ft. Its moments have the effect of the compression on them, so here
    they have a shape that it doesn't make larger."""
    P, Mx, My, ratio = ((400, 250, 80, 0.928) if design is LRFD else (267, 167, 53.3, 0.931))
    r = member(w("W14x99"), 50, design, P, line(Mx, -Mx / 2), line(My, -My / 2), Lx=14, Ly=14,
               Lb=14, factor=1.0)
    assert one(r.B1x) == one(r.B1y) == 1
    assert one(r.combined) == pytest.approx(ratio, rel=0.01)
    assert one(r.mode) == 1


@BOTH
def test_the_published_example_of_tension_with_bending(design):
    """H.3: a W14x82 over 30 ft, with a Cb of 1.41 for its load and the tension in it."""
    P, Mx, My, ratio = ((174, 192, 67.64, 0.874) if design is LRFD else (116, 128, 45.1, 0.876))
    r = member(w("W14x82"), 50, design, -P, np.full_like(ALONG, Mx), np.full_like(ALONG, My),
               Lx=30, Ly=30, Lb=30, factor=1.41)
    assert one(r.combined) == pytest.approx(ratio, rel=0.01)
    assert one(r.mode) == 2


def test_h1_changes_its_formula_at_a_fifth():
    """H1-1a and H1-1b say the same where they meet, whatever the moment."""
    r = member(w("W14x90"), 50, N=1, Ly=10, Lx=10, Lb=10)
    full = one(r.Pc_y) / KIP
    for Mx in (0, 100, 300):
        both = [one(member(w("W14x90"), 50, N=share * full, x=line(Mx, -Mx), Lx=10, Ly=10,
                           Lb=10).combined) for share in (0.19999, 0.20001)]
        x = Mx / (one(r.Mcx) / KIP_FT)
        assert both[0] == pytest.approx(0.1 + x, rel=1e-3)
        assert both[1] == pytest.approx(0.2 + 8 / 9 * x, rel=1e-3)


@BOTH
def test_a_compression_bends_a_member_more_between_its_ends(design):
    """B1 (Appendix 8), by hand: with 0.8 of the stiffness that the direct analysis method
    leaves."""
    more, inertia = alpha(design), one(steel(w("W14x90"), 50).Ix)
    assert more == (1 if design is LRFD else 1.6)
    Pe1 = 0.8 * math.pi**2 * E * inertia / (20 * FT)**2 / KIP
    r = member(w("W14x90"), 50, design, 300, x=100 * BOWED, Lx=20, Ly=5, Lb=5)
    assert one(r.taux) == 1 and one(r.actions.Cmx) == 1
    assert one(r.B1x) == pytest.approx(1 / (1 - more * 300 / Pe1))
    # The ends turned the same way, or opposite ways.
    for end, Cm in ((100, 1.0), (50, 0.8), (0, 0.6), (-100, 0.2)):
        r = member(w("W14x90"), 50, design, 300, x=line(100, end), Lx=20, Ly=5, Lb=5)
        assert one(r.actions.Cmx) == pytest.approx(Cm)
        assert one(r.B1x) == pytest.approx(max(Cm / (1 - more * 300 / Pe1), 1))
    # A tension doesn't.
    assert one(member(w("W14x90"), 50, design, -300, x=100 * BOWED, Lx=20).B1x) == 1


def test_steel_that_yields_in_part_is_softer():
    """τb (C2-2)."""
    assert softened(np.array([0.1, 0.5, 0.75, 1.0, 1.3])) == pytest.approx([1, 1, 0.75, 0, 0])
    area = one(steel(w("W14x90"), 50).A)
    P = 0.7 * 50 * KSI * area / KIP
    r = member(w("W14x90"), 50, N=P, x=100 * BOWED, Lx=10, Ly=5, Lb=5)
    assert one(r.taux) == pytest.approx(4 * 0.7 * 0.3)


def test_past_the_load_at_which_it_buckles_any_bending_fails_it():
    """Nor may such a member pass by a B1 that is negative."""
    for P in (1500, 3000):
        r = member(w("W14x90"), 50, N=P, x=np.full_like(ALONG, 1), Lx=60, Ly=5, Lb=5)
        assert one(r.B1x) == pytest.approx(100)
        assert one(r.combined) > one(r.compression_strong) > 1


def test_a_member_in_a_frame_that_moves_has_cm_of_its_own_length():
    """The analysis has what moving sideways does to a column, so B1 is for K = 1; for a level
    member with a longer length it is for all of that, whatever its moments' shape."""
    how = dict(N=300, y=line(100, -100), Ly=12, Lz=6, sways=(True, False), braced=(6, 6))
    section = w("W14x90")
    kind = steel(section, 50)
    column = aisc360.members(kind, acting(section, **how), LRFD)
    level = aisc360.members(kind, acting(section, tall=False, **how), LRFD)
    assert one(column.actions.L1x) == 6 and one(column.actions.Cmx) == pytest.approx(0.2)
    assert one(level.actions.L1x) == 12 and one(level.actions.Cmx) == 1
    assert one(column.compression_strong) == one(level.compression_strong)  # both by E3 with K


def test_a_round_tube_takes_its_moments_together():
    pipe = tube(8.625, 0.465)
    r = member(pipe, 50, N=50, x=np.full_like(ALONG, 30), y=np.full_like(ALONG, 40), Lx=0, Ly=0)
    same = member(pipe, 50, N=50, x=np.full_like(ALONG, 50), Lx=0, Ly=0)
    assert one(r.combined) == pytest.approx(one(same.combined))


def test_a_member_with_nothing_on_it_has_nothing_to_carry():
    for section in (w("W14x90"), box(8, 6, 0.349), tube(8.625, 0.465)):
        r = member(section, 50, Lx=20, Ly=20, Lb=20)
        for check in aisc360.CHECKS:
            if check.whole:
                assert one(getattr(r, check.key)) == 0
        assert one(r.combined) == 0


def test_many_members_at_once_are_each_as_they_are_alone():
    """Rows are members and columns combinations."""
    names = ("W14x90", "W16x31", "W18x35")
    kind = aisc360.Steel.of("i", [(w(name), 50 * KSI, 50 * KSI, E, 0.3, None) for name in names])
    one_each = [acting(w(name), 300 + 100 * row, line(50, 20), line(5, 5), Ly=5, Lz=3, Lt=3)
                for row, name in enumerate(names)]

    def joined(pick):
        return np.concatenate([pick(acts) for acts in one_each])

    first = one_each[0]
    spans = type(first.spans)(**{name: joined(lambda acts, name=name: getattr(acts.spans, name))
                                 for name in vars(first.spans)})
    acts = type(first)(spans, **{name: joined(lambda acts, name=name: getattr(acts, name))
                                 for name in vars(first) if name not in ("spans", "there", "cls")})
    found = aisc360.members(kind, acts, LRFD)
    for row, name in enumerate(names):
        alone = aisc360.members(steel(w(name), 50), one_each[row], LRFD)
        for check in aisc360.CHECKS:
            if check.whole:
                assert getattr(found, check.key)[row, 0] == pytest.approx(
                    one(getattr(alone, check.key)))
    assert at(w("W14x90"), 50, N=1).tension.shape == (1, 1, 1)
