# Verification

Every number below comes from `python examples/verification_report.py`, which builds each
model with the public API and compares it to a closed-form result, and the checks of steel
members to worked examples in books. The same checks run as automated tests in `tests/`
(`pytest`).

Test member: E = 200 GPa, nu = 0.3, density 7850 kg/m^3, 0.1 m x 0.2 m rectangle,
length 3 m. Iz = weak axis, Iy = strong axis.

### Static benchmarks

| Case | Flexus | Closed form | Relative error |
|---|---|---|---|
| Cantilever tip deflection, P L^3 / 3EI (m) | 0.027 | 0.027 | -3.3e-16 |
| Cantilever tip rotation, P L^2 / 2EI (rad) | 0.0135 | 0.0135 | -3.3e-16 |
| Simply supported, midspan 5wL^4/384EI (m) | 0.0015820312 | 0.0015820312 | -4.4e-16 |
| Fixed-fixed, end moment wL^2/12 (N m) | 1500 | 1500 | -7.8e-16 |
| Torsion, T L / G J (rad) | 0.00042598703 | 0.00042598703 | +0.0e+00 |

### Member forces and stress

| Case | Flexus | Closed form | Relative error |
|---|---|---|---|
| Cantilever root moment, P L (N m) | 30000 | 30000 | -3.2e-15 |
| Cantilever root shear, P (N) | 10000 | 10000 | +1.3e-14 |
| Root extreme-fiber stress, N/A + M c / I (Pa) | 90100000 | 90100000 | -3.1e-15 |
| Simply supported, midspan moment wL^2/8 (N m) | 5625 | 5625 | -7.8e-16 |

### End release and shear deformation

| Case | Flexus | Closed form | Relative error |
|---|---|---|---|
| Fixed-pinned, prop reaction 3wL/8 (N) | 4500 | 4500 | -5.6e-16 |
| Fixed-pinned, fixed-end moment wL^2/8 (N m) | 4500 | 4500 | -1.8e-15 |
| Timoshenko cantilever tip, PL^3/3EI + PL/GAs (m) | 0.00677295 | 0.00677295 | -2.0e-15 |
| Timoshenko deep cantilever, L = 0.6 m (m) | 5.859e-05 | 5.859e-05 | -1.1e-16 |

### Euler buckling load, pinned-pinned and other ends (weak axis)

| Case | Flexus (N) | Closed form (N) | Relative error |
|---|---|---|---|
| Pinned-pinned, pi^2 EI / L^2 | 3655410.5 | 3655409 | +4.1e-07 |
| Fixed-free, pi^2 EI / 4 L^2 | 913852.28 | 913852.26 | +2.5e-08 |
| Fixed-pinned, x^2 EI / L^2 with tan x = x | 7478060.3 | 7478047.6 | +1.7e-06 |
| Fixed-fixed, 4 pi^2 EI / L^2 | 14621731 | 14621636 | +6.5e-06 |

### Cantilever first bending frequency (weak axis) versus mesh

| Elements | f1 (Hz) | Exact (Hz) | Relative error |
|---|---|---|---|
| 1 | 9.102859 | 9.059786 | +4.8e-03 |
| 2 | 9.064165 | 9.059786 | +4.8e-04 |
| 4 | 9.060082 | 9.059786 | +3.3e-05 |
| 8 | 9.059804 | 9.059786 | +2.1e-06 |
| 16 | 9.059787 | 9.059786 | +1.3e-07 |

### Cantilever weak-axis bending frequencies, 24 elements

| Mode | Flexus (Hz) | Exact (Hz) | Relative error |
|---|---|---|---|
| 1 | 9.05979 | 9.05979 | +1.6e-08 |
| 2 | 56.77676 | 56.77671 | +1.0e-06 |
| 3 | 158.97768 | 158.97642 | +7.9e-06 |

### Steel members to EN 1993-1-1, against published worked examples

| Example | Member | Check | Flexus | Published |
|---|---|---|---|---|
| P364, 3 | UKB 457x191x67, S275: a 9 m beam, its ends fixed | Bending about y | 0.64 | 0.64 |
|  |  | Shear along z | 0.21 | 0.21 |
|  |  | Lateral-torsional buckling | 0.89 | 0.89 |
| P364, 4 | UKB 457x191x82, S275: a 9 m beam, held sideways at its thirds | Bending about y | 0.76 | 0.76 |
|  |  | Shear along z | 0.17 | 0.18 |
|  |  | Lateral-torsional buckling | 0.84 | 0.83 |
| P364, 5 | UKC 305x305x97, S355: a 9 m beam of class 3, its ends fixed | Lateral-torsional buckling | 0.82 | 0.81 |
| P364, 9 | UKC 356x368x129, S355: a 6 m column | Compression | 0.62 | 0.62 |
|  |  | Buckling about z | 0.95 | 0.95 |
|  |  | Torsional buckling | 0.87 | 0.87 |
| P364, 10 | UKC 305x305x97, S275: a 6 m column, held at mid-height about z | Compression | 0.84 | 0.84 |
|  |  | Buckling about y | 0.96 | 0.97 |
|  |  | Torsional buckling | 0.95 | 0.96 |
| P364, 11 | UKC 203x203x46, S275: a 5 m column, bent both ways | Bending and compression about y | 0.62 | 0.62 |
|  |  | Bending and compression about z | 0.96 | 0.97 |
| P364, 12 | UKB 457x191x67, S355: a 6 m beam under compression, held at midspan | Bending and compression about y | 0.70 | 0.70 |
|  |  | Bending and compression about z | 0.87 | 0.88 |
| P374, 2 | SHS 200x200x6.3, S355: a 6 m column | Compression | 0.54 | 0.54 |
|  |  | Buckling about y | 0.80 | 0.80 |
| P374, 5 | SHS 150x150x6.3, S355: a 3.5 m column, bent both ways | Bending and compression about y | 0.86 | 0.86 |
|  |  | Bending and compression about z | 0.79 | 0.79 |
| JRC, 5 | IPE 450, S275: a 10 m beam, its loads on the top flange | Lateral-torsional buckling | 0.94 | 0.93 |
| JRC, 6 | IPE 360, S355: a 6 m column, held at mid-height about z | Bending and compression about y | 0.56 | 0.56 |
|  |  | Bending and compression about z | 0.88 | 0.88 |
| JRC, 8, Annex A | RHS 200x150x8, S355: a 4.2 m column | Bending and compression about y | 0.99 | 0.99 |
|  |  | Bending and compression about z | 0.93 | 0.93 |
| JRC, 8, Annex B | RHS 200x150x8, S355: a 4.2 m column | Bending and compression about y | 0.90 | 0.90 |
| ECCS 119, 5 | IPE 500, S235: a 3.75 m column, loaded across and bent both ways | Bending and compression about y | 0.751 | 0.752 |
|  |  | Bending and compression about z | 0.973 | 0.974 |

Each example is built as a project and checked as `flexus design` checks one: from its loads, by
way of the static analysis, the lengths that it buckles over and the moments along them, to how
much of what it carries is used ([design-checks.md](design-checks.md)). P364 and P374 are the
worked examples of the Steel Construction Institute, for open and for hollow sections, JRC those
of the European Commission's Joint Research Centre, and ECCS 119 one from the guide to the rules
for stability, as SCIA's benchmark has it. The number is the example's.

The books round their numbers on the way, so the last figure may differ. Four of the examples need
a word more:

- **P364, 3 and 4** go by the UK's National Annex, which takes kc from C1. So C1 is typed here as
  the book has it, 2.65 and 1.18. By Table 6.6, which Flexus goes by if none is typed,
  lateral-torsional buckling comes to 1.01 and 0.87. The book also finds the slenderness of the
  second by a short cut, with tables.
- **P364, 5** has the moments that go with its loads, which are up to 337 kN m. The book rounds
  its shears, and has 330 kN m at the most.
- **P364, 11** is worked out twice in the book. These are its ratios with SCI's tables. By hand,
  with a simplified slenderness, it has 0.64 and 0.98.

A few ratios of these books aren't in the table, as the books work them out in another way:

- **P364, 5**, bending about y: 0.66 here and 0.64 there, by the moments above.
- **P374, 5**, the section under the compression and both moments: 0.42 here and 0.16 there. The
  book has the sum of (6.41), whose powers make it smaller than the ratio of either moment alone.
  Flexus has the largest of the three. A member passes by both or by neither.
- **JRC, 4**, lateral-torsional buckling of a 6 m beam with its load on the top flange: 0.82 here
  and 0.88 there. The book takes Mcr from an approximate formula, 165 kN m against 176.
- **ECCS 119, 5**, by Annex A: 0.99 and 0.88 here, 0.96 and 0.87 there. The book divides the general
  case's χLT by f, which the code has for rolled sections alone. The factors of Annex A agree.

### Steel members to AISC 360-22, against published worked examples

| Example | Member | Check | LRFD | Published | ASD | Published |
|---|---|---|---|---|---|---|
| D.1 | W8x21, A992: 25 ft in tension | Tension (kips) | 277 | 277 | 185 | 184 |
| D.4 | HSS6x4x3/8, Fy 46 ksi: 30 ft in tension | Tension (kips) | 256 | 256 | 170 | 170 |
| D.5 | HSS6x0.500, Fy 42 ksi: 30 ft in tension | Tension (kips) | 306 | 306 | 203 | 203 |
| E.1A | W14x120, Fy 65 ksi: a 30 ft column | Compression, weak axis (kips) | 863 | 865 | 574 | 569 |
| E.1C | W14x132, Fy 50 ksi: a 30 ft column | Compression, weak axis (kips) | 890 | 892 | 592 | 594 |
| E.1D | W14x90, Fy 50 ksi: a 30 ft column, held at mid-height about its weak axis | Compression, strong axis (kips) | 925 | 927 | 615 | 617 |
| E.2 | Plates, flanges 8x1 and web 15x1/4, Fy 50 ksi: a 15 ft column | Compression, weak axis (kips) | 498 | 500 | 331 | 332 |
| E.9 | HSS12x10x3/8, Fy 50 ksi: a 20 ft column with K = 0.8 | Compression, weak axis (kips) | 554 | 556 | 369 | 370 |
| E.9 of 2011 | HSS12x10x3/8, Fy 46 ksi: a 20 ft column with K = 0.8 | Compression, weak axis (kips) | 517 | 518 | 344 | 344 |
| F.1-1 | W18x50, A992: a 35 ft beam, held all along | Bending, strong axis (kip-ft) | 378.4 | 378.8 | 251.7 | 252.0 |
| F.1-2 | the same, held at its ends and thirds | Lateral-torsional buckling (kip-ft) | 306.6 | 304.7 | 204.0 | 202.7 |
| F.1-3 | the same, held at its ends and midspan | Lateral-torsional buckling (kip-ft) | 288 | 289 | 192 | 191 |
| F.3 | W21x48, A992: a 40 ft beam of noncompact flanges, held all along | Bending, strong axis (kip-ft) | 397.2 | 397.7 | 264.3 | 264.6 |
| F.4 | W24x55, A992: a 30 ft beam, held all along | Bending, strong axis (kip-ft) | 504.7 | 502.5 | 335.8 | 334.3 |
| F.5 | W12x58, A992: a 15 ft beam on its side | Bending, weak axis (kip-ft) | 121.7 | 121.9 | 81.0 | 81.2 |
| F.6 | HSS3.5x3.5x1/8, Fy 50 ksi: a 7.5 ft beam of noncompact flanges | Bending, strong axis (kip-ft) | 7.22 | 7.22 | 4.80 | 4.80 |
| F.7 | HSS10x6x3/16, Fy 50 ksi: a 21 ft beam of noncompact flanges | Bending, strong axis (kip-ft) | 60.0 | 59.8 | 39.9 | 39.8 |
| F.8 | HSS8x8x3/16, Fy 50 ksi: a 21 ft beam of slender flanges | Bending, strong axis (kip-ft) | 46.42 | 46.28 | 30.88 | 30.79 |
| F.9 | Pipe 8 XS, Fy 35 ksi: a 16 ft beam | Bending, strong axis (kip-ft) | 81.36 | 81.38 | 54.13 | 54.14 |
| G.1 | W24x62, A992: a beam | Shear, strong axis (kips) | 306 | 306 | 204 | 204 |
| G.4 | HSS6x4x3/8, Fy 46 ksi: a beam | Shear, strong axis (kips) | 85.8 | 86.0 | 57.1 | 57.2 |
| G.5 | HSS16x0.375, Fy 42 ksi: a 32 ft beam | Shear, strong axis (kips) | 194 | 195 | 129 | 130 |
| G.6 | W21x48, A992: a beam on its side | Shear, weak axis (kips) | 189 | 189 | 126 | 126 |
| H.1B | W14x99, A992: a 14 ft column, bent both ways | Compression, weak axis (kips) | 1133 | 1130 | 754 | 751 |
|  |  | Lateral-torsional buckling (kip-ft) | 647 | 642 | 430 | 428 |
|  |  | Bending, weak axis (kip-ft) | 313 | 311 | 208 | 207 |
|  |  | Bending with axial force | 0.924 | 0.928 | 0.927 | 0.931 |
| H.3 | W14x82, A992: a 30 ft beam in tension, bent both ways | Bending with axial force | 0.879 | 0.874 | 0.881 | 0.876 |

These examples are built and checked in the same way, with their loads as they combine them by LRFD
and by ASD. The numbers are the strengths that may be used, φRn and Rn/Ω, each beside the
example's. Those of "Bending with axial force" are how much of what a member carries is used, by
H1-1. The examples are from AISC's *Design Examples*, whose numbers they keep here, and are read
from the verification manual of STAAD.Pro, which quotes them. They go by the editions of the code
from 2005 to 2016, whose rules for these members the edition of 2022 keeps.

All of them agree within 1%. The books look the properties of a section up in tables, which round
them, and Flexus works them out from its sizes. Some of the examples need a word more:

- **E.9** has a column with a fixed base and a pinned top, and takes K = 0.8 for it, which is typed
  here. "E.9 of 2011" is the same column in an earlier version of the examples.
- **H.1B** gives the forces with the second-order effects in them, and Cb = 1. So Cb is typed here,
  and the moments have a shape that the compression doesn't make larger.
- **H.3** has Cb = 1.41, which is typed here: 1.14 for its loads, and more for the tension in it
  (H1.2), which Flexus leaves out.

Three more aren't in the table:

- **E.1B**, a 30 ft column of W14x90 with a yield strength of 65 ksi, held at mid-height about its
  weak axis: 1,115 and 742 kips here, 1,080 and 719 there. The example has the strength for 19 ft
  from a table of the Manual, where the 30 ft about the strong axis are worth 18.1.
- **E.11**, a column of Pipe 10 Std: 215 and 143 kips here, 221 and 147 there. The Manual has an
  area of 11.5 in² for this pipe, and its sizes give 11.1.
- **E.3** goes by a rule for slender flanges that the code has had no more since 2016.

There is no published example here of a girder with a noncompact or a slender web (F4 and F5). The
tests work those out by hand.

## What the tests also check

- **Orientation independence.** The same cantilever laid along several directions, with a
  roll angle, gives the same frequencies (1e-7 relative) and the same buckling load.
- **Roll angle.** A 90 degree roll swaps which second moment of area governs a given
  load direction.
- **Portal frame.** Sway of a fixed-base portal under a lateral load matches
  delta = H h^3 (4 + 6k) / (24 E Ic (1 + 6k)), with k = (Ib/Lb) / (Ic/h), to 0.2%. The
  residual comes from using a large but finite axial area in place of rigid axial members.
- **Equilibrium.** On a skew three-member frame with point loads, a point moment, and a
  distributed load, reactions plus applied loads sum to zero in force and moment.
- **Diagram consistency.** Internal moment and shear satisfy dMz/dx = -Vy and
  dMy/dx = +Vz along a member under distributed load.
- **End releases.** A released end carries zero moment, and a hinged span turns into a
  cantilever with the closed-form tip deflection. In buckling, a column whose own ends are
  released between nodes that can't turn has the Euler loads of a pinned and of a
  fixed–pinned column, and the same modes as a column on pinned supports. A frame with ends
  released about one axis, or in torsion, has the eigenvalues of a model that has an unknown
  for every released end and takes none of them out (1e-9 relative).
- **Shear deformation.** Timoshenko beams add P L / (G As) to cantilever tip deflection,
  and the effect grows as members get shorter.
- **Rigid-body modes.** An unsupported model has exactly six zero-frequency modes.
- **Symmetry.** Global stiffness and mass matrices are symmetric.
- **Bad input.** Non-positive properties, duplicate or missing nodes, zero-length beams,
  mechanisms from releases, models with no supports, and tension-only buckling cases all
  raise a `ValueError` instead of returning a number.
- **Steel sections and members.** Besides the ratios above, the numbers on the way to them in these
  and other examples of the same books: classes, resistances, slendernesses, reduction factors,
  critical moments and interaction factors. A beam worked out by hand, step by step. For sections
  and members with forces at random: as all the forces grow together, no ratio goes down unless the
  section gets a better class; no ratio jumps as a shear starts to count; a section on its side is
  checked as the same section; and the numbers that `flexus design --member` prints lead to the
  ratio that it gives. The class of rectangular tubes under a tension or a compression with moments
  about both axes, against the exact line where they yield.
- **Steel sections and members to AISC 360-22.** Besides the strengths above, the numbers on the way
  to them in these examples and in the *Beginner's Guide to the Steel Construction Manual*, and by
  hand for what they don't have. A beam and a portal frame worked out by hand from their loads to
  their ratios, the frame with the stability functions of its columns. The numbers that `flexus
  design --member` prints lead to the ratio that it gives.
- **Second-order effects.** A post under a load that leans on it, against H tan(kL) / k. Posts that
  lean on another one, by statics. Frames in two and three directions against the same ones cut into
  eight pieces a member, within 0.2% of their largest moment. Posts and frames with loads at their
  joints and spread along their columns stand up to about the load that buckles them, and no
  further. Two bars that make a flat arch, and arches of several pieces, against a solver of the
  tests' own for frames that move far, which finds the load at which they snap through.
- **Critical moments.** Those that the program LTBeam gives for beams with their loads on the axis
  and on either flange, the factors C1 of SN003b for moments at the ends, the formula for a uniform
  moment, and the cantilevers of the *Theory of Elastic Stability*.
- **The lengths and moments of a check.** Frames drawn in one way and in another, whole or in pieces
  and from either end, are checked the same. Only where you type a length that isn't the one Flexus
  finds does each piece go by the forces in it alone.
- **Slender sections.** What still acts of 25 rolled sections of class 4, against the areas that
  ArcelorMittal's [Orange Book](https://orangebook.arcelormittal.com/node/163) has for them, and of
  plate girders and boxes, against sections put together from the strips that are left.
- **Sway.** αcr of posts, and of a jib that a tie holds up, worked out by hand, and what buckles a
  member by itself with loads along it, against the *Theory of Elastic Stability*. αcr of frames,
  frames with hinges, an arch, the top chords of a bridge, a roof that goes on past its columns,
  halls with weights on thin rods and a platform on stays, against their own buckling analysis with
  every member in pieces: within 0.5 %. Against that analysis too: the level girders of halls, which
  go sideways together with the beams across them, with and without ends that go on past the
  columns, within 0.01 %. For portal frames at random, some of whose members would buckle by
  themselves long before the frame sways, αcr against a plain reckoning of the same two factors,
  with every member in pieces: within 0.2 %. How many ways to buckle the search counts under some
  loads, against every eigenvalue of frames with their members in pieces. And a girder that goes
  sideways in a way that is nearly half that of one of its pieces alone, which those counts can't
  show, against its buckling analysis, by itself and among other combinations.
- **README.** The code in the README runs and prints the values it claims.

## Limits

Details are in the README. In short: supports fix dofs to zero, mass has no shear or
rotary inertia terms, buckling uses first-order axial forces, and stresses are normal
stresses only.

## References

- J. S. Przemieniecki, *Theory of Matrix Structural Analysis*, McGraw-Hill, 1968.
- R. D. Cook, D. S. Malkus, M. E. Plesha, R. J. Witt, *Concepts and Applications of Finite Element Analysis*, 4th ed., Wiley, 2002.
- R. D. Blevins, *Formulas for Natural Frequency and Mode Shape*, Van Nostrand Reinhold, 1979.
- S. P. Timoshenko and J. M. Gere, *Theory of Elastic Stability*, 2nd ed., McGraw-Hill, 1961.
- G. R. Cowper, "The shear coefficient in Timoshenko's beam theory," *Journal of Applied Mechanics* 33 (1966).
- M. E. Brettle, *Steel Building Design: Worked Examples – Open Sections*, [SCI P364](https://steelconstruction.info/upload/Wiki-Files/5/50/Sci_p364.pdf), 2009, and *Hollow Sections*, [SCI P374](https://steelconstruction.info/upload/Wiki-Files/6/6b/SCI_P374.pdf), 2008.
- L. Simões da Silva and R. Simões, "Design of steel structures," in *Eurocodes: Background & Applications. Design of Steel Buildings*, [JRC96658](https://orbi.uliege.be/bitstream/2268/194798/1/Eurocodes%20Background%26applications%20design%20of%20steel%20buildings.pdf), European Commission, 2015.
- N. Boissonnade, R. Greiner, J. P. Jaspart, J. Lindner, *Rules for Member Stability in EN 1993-1-1*, ECCS publication 119, 2006: worked example 5, by way of [SCIA's benchmark 21](https://help.scia.net/24.0/en/steel/code_checks_inc_fire_resistance/tb_steel_uls/en/benchmarks_en_1993/benchmark__ec_en_1993__21.htm).
- American Institute of Steel Construction, *Design Examples*, versions 13.0 (2005), 14.0 (2011) and 15.0 (2017), as the [verification examples of STAAD.Pro](https://docs.bentley.com/LiveContent/web/STAAD.Pro%20Help-v2024/en/topics/Verification/09%20Steel%20Design/v-stpst_AISC_360-10_W_E.1D.html) have them.
- T. B. Quimby, *A Beginner's Guide to the Steel Construction Manual*, 16th ed., [bgstructuralengineering.com](https://www.bgstructuralengineering.com/BGSCM16/Contents.htm).
- M. Ahnlén and J. Westlund, *Lateral Torsional Buckling of I-beams*, [Master's thesis 2013:59](https://publications.lib.chalmers.se/records/fulltext/182546/182546.pdf), Chalmers University of Technology, 2013: the critical moments of LTBeam, appendix E.
- A. Bureau, *Elastic critical moment for lateral torsional buckling*, [NCCI SN003b](https://steelconstruction.info/upload/Wiki-Files/0/0f/SN003b.pdf), CTICM.
