# Member checks to AISC 360-22

Flexus checks steel members to AISC 360-22, the American specification for steel buildings, by LRFD
or by ASD. For each member, in every combination of the loads for strength, it works out how much is
asked of the member as a part of what it can carry. The largest such part is its **utilisation**: up
to 1.00, the member passes.

[design-checks.md](design-checks.md) says how to run the checks, and has those to Eurocode 3. This
page says what the checks to AISC 360-22 cover, how each is worked out and what they leave out. The
numbers in brackets are the sections and equations of the code.

**A qualified engineer has to look at the results.** They are only as good as the model, the loads
and the buckling lengths that they go by.

## An example

Home ▸ Examples ▸ Office frame is designed to AISC 360-22 by LRFD. Save it as `office.json`, and
check it in a terminal:

```bash
uv run flexus design office.json --member 16
```

That prints:

```text
Office frame: 56 members checked to AISC 360-22, LRFD.
Loads: 5 strength combinations, LRFD-1, LRFD-2, LRFD-3 and 2 more.

MEMBER CHECKS
All 56 pass.
The highest utilisation of each section:
W14x22: 0.90 in member 16, from bending with axial force (H1) in LRFD-2.
W18x35: 0.64 in member 41, from bending with axial force (H1) in LRFD-2.
W10x49: 0.38 in member 10, from bending with axial force (H1) in LRFD-2.
HSS5x5x1/4: 0.07 in member 53, from bending with axial force (H1) in LRFD-1.
```

Below it come how far the frame leans, a warning that nothing in the model holds its level beams
sideways, some notes, and the checks of member 16, with the numbers behind the one that governs.
They end like this:

```text
P_r          0.411 kip
P_c          218.9 kip     for buckling about x
L_1x         24 ft
P_e1x        545.8 kip     0.8 π² E I_x / L_1x²
C_mx         1
B_1x         1.001         C_mx / (1 - P_r / P_e1x), at least 1
M_x          111.3 kip·ft
M_rx         111.4 kip·ft  B_1x M_x
M_cx         123.9 kip·ft
Utilisation  0.9005        P_r / (2 P_c) + M_rx / M_cx
```

`--code aisc-asd` checks a project by ASD. The combinations have to go with it: Loads ▸ Generate has
those of ASCE 7 for LRFD and for ASD ([load-cases.md](load-cases.md)). The results say so if a
project has the others.

## What is checked

**Sections:** I and H sections with two equal flanges, and round and rectangular tubes: HSS, pipes
and boxes made of plates. Members with other sections are left out, and so are those whose design
data isn't complete. The results say which and why.

| Check | Sections of the code | Utilisation |
| --- | --- | --- |
| Tension | D2 | P / Pc |
| Compression, strong axis and weak axis | E3, E7 | P / Pc |
| Torsional buckling, of I and H sections | E4, E7 | P / Pc |
| Bending, strong axis | F2 to F5, F7, F8 | M / Mc |
| Bending, weak axis | F6 to F8 | M / Mc |
| Lateral-torsional buckling | F2 to F5, F7 | M / Mc |
| Shear, strong axis and weak axis | G2, G4 to G6 | V / Vc |
| Bending with axial force | H1 | H1-1a or H1-1b |

Pc, Mc and Vc are what may be used of the strength: φ times the nominal one by LRFD, and the nominal
one over Ω by ASD.

x is the axis that a section is stronger about, as in the code, and y the other. x is usually the
member's own y, as Flexus names its axes. The numbers behind a check say which it is.

Tension, bending and shear are checked in 41 places evenly spaced along each member, and where its
moments are largest. The other checks are of a whole buckling length. Where that goes over several
members, they go by the largest forces anywhere along it.

## The forces: the frame as it leans

A frame leans under its loads, and the loads then push it further. AISC 360 wants that in the forces,
and Flexus's studies don't have it. So these checks don't go by a study's results: they work out
forces of their own, by the direct analysis method of chapter C.

- **The frame is in balance as it leans.** What comes down through it pushes it further over (P-Δ),
  and what squeezes a member that bends bends it further (P-δ), wherever along it the loads come in.
  The axial forces are those that the frame ends with, and its members get shorter for being
  squeezed and for bending.
- **The frame has 0.8 of its stiffness** (C2.3), as some of its steel yields before all of it does.
- **What is squeezed hard is softer still.** A member under more than half of the compression that
  makes its section yield has less of its stiffness in bending: of the part p, it has 4 p (1 - p).
  That is the factor τb of C2.3(b). It goes for columns, and as well for arches and the chords of
  trusses. A member that isn't checked, such as an angle, is softer in the same way if its steel
  has a strength. If it has none, it keeps its stiffness.
- **Columns don't stand quite upright.** For that, 0.002 of the gravity loads pushes sideways as
  well, where they come in, at joints and along members that rise: the notional loads of C2.2b. The
  gravity loads of a combination are those of the load cases that press down on the frame as a whole
  in it. One that lifts it, as wind on a roof can, takes nothing off them. A load that goes straight
  into a support isn't one that the frame carries, and doesn't count.
- **Which way the notional loads push.** A combination without sideways loads is worked out once for
  each way that they may push, and the worst counts. A frame that is square in plan is pushed along
  the two lines that it is built along, to either side: four ways, however it is turned, and two in
  a planar frame. What says whether it is square is what keeps it from leaning: its braces, however
  little they rise, its beams, and its posts, which bend the more easily about their weak axes. A
  level strut with pins at both ends only ties the others together, and doesn't count, unless a
  support holds one of its ends: then it holds the frame as a brace does. Any other
  frame is pushed every 15 degrees all round, as none of its beams need go the way in which it is
  the weakest. In a combination with sideways loads the notional loads push the same way as those.
  C2.2b(d) would let a stiff frame go without notional loads there, and Flexus doesn't.
- **Between its two lines**, a frame that is square in plan can be the weakest too. Once it has
  been worked out as it leans with the notional loads along each line, those analyses say what a
  push any other way would do to a member, as the notional loads are small. Where a member would
  be squeezed or pulled over 0.5 % more some way between the lines, the frame is pushed that way
  as well: a strut that holds the frame at a slant gets the most along itself, a brace of a frame
  that twists somewhere between the lines, and a leg of a tower at 45 degrees. Both sides count
  for that: what the pushes add to the rest, and what they have over it the other way. Gravity may
  pull a strut, and only what the pushes have over that squeezes it. A column that is
  only bent more between the lines, about both of its axes, doesn't count for that: the User Note
  to C2.2b(b) has the two lines alone for most buildings, and most get no more.
- **A slack frame is pushed more ways.** A frame is slack under a combination if it leans over 1.7
  times as far there as a first-order analysis says, if a member is squeezed hard enough to be
  softer, or if a strut in it sags so much that it has little of its stiffness left. The notional
  loads then push each of the other ways beside that of the sideways loads. And a slack frame that
  is square in plan is pushed halfway between its two lines too: one that is braced on two sides
  that meet twists, and is the weakest there.
- **Z has to be up.** Gravity loads are those that press down along it. A frame that is drawn lying
  down, with Y up say, or upside down, has no notional loads in its forces, and the results say so.
  If it stands, draw it along Z.
- **By ASD**, the frame is worked out under 1.6 times its loads, and the forces are then divided by
  1.6 (C2.1(d)).
- **Between its ends**, a member that is squeezed has larger moments than those at its ends and the
  loads on it give. The factor B1 of Appendix 8 is for that, in every member. If you draw a member
  in several pieces, the forces have some of it already, and B1 comes on top, which is on the safe
  side.
- **A strut that sags**, under its own weight or a load across it, gives way as it is squeezed, so
  what it braces leans further than with a straight one. The analysis has that. Squeezed by more
  than 0.9 of what buckles it, a strut whose ends can turn goes on giving way as steeply as it did
  there, which is less than in truth. A strut that is checked fails its own checks before that
  matters, and one that isn't is said to fail from there on.
- **A beam that sags between two joints that can't come closer** pulls on them like a rope, and that
  takes off some of its moments. Nobody counts on that, so it has the forces from before that pull
  comes about, which are those of the first step of the analysis, or the ones at its end, whichever
  ask for more. If neither do in every way, it is checked under both.
- **Shear** is what goes across a member as it is bent, so a member that bows under a compression
  has a little more of it.
- **Shear deformation** counts for the members that have it ticked. C2.1 asks you to consider it.

In return, a column whose joints sway with the frame has a K of 1 (C3), which is what Flexus starts
from.

The results say up to about how many times as far as in a first-order analysis the frame leans,
and which joint moves the most in that. Over 1.5 times is a lot: stiffen the frame or brace it. The
commentary to C1 advises to stay within 2.5, as a little more load makes a big difference beyond it.
From about 4 times on, the analysis may say of a frame that it falls, pushed some way, where it
would just stand: that is on the safe side.
That number goes by straight struts. Where one that the frame squeezes sags so much that the frame
leans further, the results say so, and the forces have it.

**Between the ways that it is pushed**, a frame can ask a little more of a member: up to 1 % in
nearly all frames. It can be some percent only in one that leans several times as far as a
first-order analysis says, far beyond the 2.5 times that the commentary advises to stay within.

If the frame can't stand under its loads at all, the project fails, whatever its members carry. A
flat arch that would snap through counts as one that can't, even if it would come to rest hanging
upside down. The notional loads, though, are for frames that stand on columns. Where an arch isn't
built quite as drawn, add loads of your own for that.

Some ways to buckle are left to the checks of the members, and don't count as a frame that can't
stand:

- **A member that is pinned at both ends**, such as a brace, can buckle without taking the frame
  with it. If one that can't be checked, such as an angle, is squeezed by more than the most that
  the code lets any strut so slender carry (E3), or by more than 0.9 of what buckles it in the
  analysis, the results say that it would fail. The checks of the other members count on it all
  the same.
- **A member that you typed a shorter buckling length for** is held on the way by something that
  isn't in the model. The analysis takes it as held there too, about that axis, so it bows less
  between its ends. The frame still leans with all of the member: typing the clear height of a
  column doesn't make its forces any smaller. The results name such members (C3). If only its ends
  hold one, type k instead of a length.
- **Twisting under a compression, and turning over in bending.** The analysis doesn't know how the
  flanges of an open section hold it against those.

**Level beams that only each other hold sideways** are another matter. Their buckling lengths take
it that a floor, a roof or bracing holds them, whether that is in the model or not
([design-data.md](design-data.md)). The forces don't: they are of the frame as it is drawn. So in a
flat roof with no deck and no bracing, each beam leans on the next, and if they would all go
sideways together under the loads, the frame is said not to stand. The results warn of such beams
if that would come at less than 10 times the loads, and before the frame sways. That factor is for
all of the frame's stiffness. Chapter C asks it to stand with 0.8 of that, and by ASD under 1.6
times the loads: so the beams have to hold up to 1.25 times the loads by LRFD and to 2 times by
ASD, which the results say beside it. The example Office frame gets that warning, at 3.2 times the
loads, as its slabs aren't in the model. If something holds your beams, put it in the model, as
bracing: the warning goes once that is stiff enough.

A column that you draw in two pieces is different. A length that you type doesn't hold the joint
between them, so the frame may be said not to stand because the whole column bows there. If
something that isn't in the model holds that joint, give it a support that keeps it from moving
sideways.

## How the strengths are worked out

- **How slender the parts are** (Table B4.1) says which of the formulas hold. The widths are the
  flat ones: a web between its fillets, and a tube's wall between its corners, or all of it but 3
  times its thickness where that is more. The results call a section compact, noncompact or slender
  in bending, and slender or nonslender in compression.
- **The walls of tubes** (B4.2). A tube is called by the nominal thickness of its wall, and most
  tubes count for 0.93 of that. AISC's sizes in the catalogue have it taken off already. A European
  size has its whole wall in the model, in its weight and in your studies. The checks take 0.93 of
  the wall, for what the tube carries and for the analysis that they go by, and the results name
  such tubes. A tube that you type counts as you type it, so type the design thickness.
- **The corners of rectangular tubes.** Where you haven't typed their radii, the checks take the
  outer one as twice the wall's thickness, as AISC's tables do.
- **Tension** (D2). A member yields all over, or breaks. It breaks where bolts have holes in it,
  which Flexus doesn't know of, so the check is of a member without any.
- **Compression** (E3) goes by the buckling lengths of the design data, k included. If a flange, a
  web or a wall is slender, less of the area acts (E7). An I can also buckle by twisting (E4). One
  made of plates is always checked for that, as thin plates may twist before they buckle. A rolled
  one is where it is held against twisting further apart than against buckling about y.
- **Bending.** An I bends about its strong axis by F2 to F5, by how slender its web and flanges are,
  and about its weak one by F6. Tubes go by F7 and F8. For a box with a slender web and a slender
  flange F7 has no formula, so what each of them leaves counts.
- **Lateral-torsional buckling** goes by the length between the points that hold the member sideways.
  Cb is worked out from the moments along it in each combination (F1-1), unless you type it. It is 1
  for a cantilever, and where you type a length that isn't the one Flexus found, as nobody then knows
  the moments along it. What a member's own bow adds to its moments isn't in Cb. For one that is
  squeezed hard as well, Cb could be a few per cent lower with that.
- **Loads above mid-depth.** The formulas suppose that loads act at mid-depth. A load on a top flange
  that nothing holds turns a beam over sooner. The results name the beams that pass, but might not
  under such loads. Type a lower Cb for those. The commentary to F1 calls it conservative to leave
  the square root out of F2-4 for them, so a safe value is the Cb for the shape of the moments, such
  as 1.14 under an even load, divided by that root.
- **Shear** (G2.1) is that of a web without stiffeners. Most rolled I shapes have φ = 1.00 and
  Ω = 1.50, and everything else 0.90 and 1.67. An I in shear along its flanges goes by G6, and a
  round tube by G5, with the formula that doesn't go by its length. In a rectangular tube the walls
  carry it between their corners (G4). Where nobody knows the radii of those, as of AISC's sizes,
  that is the depth less 3 times the wall's thickness.
- **Bending with axial force** (H1) is worked out for buckling about x, for buckling about y or by
  twisting, and for a tension, and the largest counts. The moment about x is compared with what the
  section carries and with what turns the member over, whichever is worse. A round tube is the same
  about any axis, so its two moments count as one, and so do its two shears.

## What the checks leave out

- **Joints**: bolts, welds, block shear, and what holes and shear lag take from a member in tension
  (D3).
- **Torsion** (H3). The results name the member where it takes the most, if that is over 5 % of what
  the section carries in shear, or 20 % for a tube.
- **Loads and supports that crush a web** (J10).
- **Stiffeners and tension field action**, which would give a slender web more strength in shear.
- **Bracing that holds one flange only.** What keeps a member from moving sideways is taken to keep
  it from twisting too. E4 has rules for bracing that acts away from the middle of the section, and
  Flexus doesn't.
- **What a tension does for a beam**: the higher Cb of H1.2. Leaving it out is on the safe side, and
  so is leaving out H1.3, which checks some rolled columns in a more favourable way.
- **Earthquakes** (AISC 341), **deflections, vibration, fatigue and fire.**
- **What AISC 360 isn't for**: a round tube with a wall too thin for its rules, a web too slender to
  go without stiffeners (F13.2), and steel stronger than 100 ksi (A3.1). They are checked all the
  same, and the results name them. So are members more slender than the code advises, over 200 in
  compression (E2) and 300 in tension (D1).
- **What the buckling lengths can't show**: [design-data.md](design-data.md) says which to look at.

## Where other calculations can differ

- **Properties.** Flexus works them out from the sizes of a section. AISC's Manual has rounded ones,
  so the last figure may differ.
- **Other ways to a frame's stability.** The effective length method (Appendix 7) takes K from charts
  and leaves the stiffness whole, and the approximate one (Appendix 8) multiplies moments by B2. Their
  forces and strengths differ from these, one by one. Compare utilisations.
- **A column that is free at its top.** Flexus finds K = 2 for it and keeps that, which is on the safe
  side: C3 allows 1, as the forces have the lean in them already. Type k = 1 for that. It still turns
  over as a cantilever.

## How they are tested

The checks were compared with AISC's own *Design Examples*, each built as a Flexus project. The 28
strengths and ratios by LRFD, and the 28 by ASD, in [verification.md](verification.md) come out
within 1 % of the published ones. The page also has three examples that come out otherwise, with
both values and why. No example of a beam with a noncompact or a slender web was at hand, so the
tests work those out by hand. They compare the forces of leaning frames with exact solutions and
with finer models.

## Where the rules are from

- **ANSI/AISC 360-16 and its commentary**: every formula here was compared with the text of that
  edition.
- **What the edition of 2022 changed** is from two summaries,
  [SDC Verifier's](https://sdcverifier.com/articles/differences-between-ansi-aisc-360-22-and-ansi-aisc-360-10-chapters-d-to-h/)
  and parts of [AISC's own](https://aisc.org/publications/steel-standards/aisc-360/comparison), as
  its text wasn't at hand. Of the formulas that Flexus has, they show three that are different. F6-4
  has 0.70 where it had 0.69. F7-2 and F7-6, for rectangular tubes and boxes with noncompact walls,
  now go in a straight line between the limits of Table B4.1b. For a tube that is what they did
  before. For a box made of plates, whose flanges have a higher limit, F7-2 now gives up to about
  9 % more than in 2016.
- **The books of the worked examples** are listed at the end of [verification.md](verification.md).

Compare them with your own copy of AISC 360-22 before you rely on them.
