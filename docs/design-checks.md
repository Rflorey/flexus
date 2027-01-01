# Member checks: can the steel members carry the loads?

Flexus checks steel members to Eurocode 3, EN 1993-1-1:2005, or to AISC 360-22. For each member, in
every combination of the loads for strength, it works out how much is asked of the member as a part
of what it can carry. The largest such part is its **utilisation**: up to 1.00, the member passes.

This page says how to run the checks to either code. Then it says what those to Eurocode 3 cover,
how each is worked out and what they leave out. [design-checks-aisc.md](design-checks-aisc.md) says
that of those to AISC 360-22.

**A qualified engineer has to look at the results.** They are only as good as the model, the loads
and the buckling lengths that they go by. The window has no place for the checks yet.

## Checking a project

1. **Give the project its design data**: the code, the steel grades and the buckling lengths
   ([design-data.md](design-data.md)). Design ▸ Design code says how many members are ready.
2. **Give it its combinations.** Loads ▸ Generate has those of EN 1990 for Eurocode 3, and those of
   ASCE 7 for AISC 360 ([load-cases.md](load-cases.md)). With none, all the loads are checked
   together as they are, without load factors, and a note says so.
3. **Save it, and check it** in a terminal:

```bash
uv run flexus design bridge.json
```

For Home ▸ Examples ▸ Footbridge 36 m, that prints:

```text
Footbridge 36 m: 109 of 131 members checked to EN 1993-1-1:2005.
Loads: 10 strength combinations, ULS-1, ULS-2, ULS-3 and 7 more.

MEMBER CHECKS
All 109 pass. 22 members weren't checked.
The highest utilisation of each section:
CHS 114.3x6: 0.67 in member 71, from bending and compression about y (6.3.3) in ULS-1.
CHS 168.3x8: 0.45 in member 19, from tension (6.2.3) in ULS-1, at its start.
IPE 300: 0.20 in member 101, from bending and compression about z (6.3.3) in ULS-1.
```

Below it come how near the frame, or a part of it, is to swaying over, a warning if nothing in the
model holds level beams sideways, and notes. Here, the 22 members of the top chords need a buckling
length first, and those chords would go sideways at 1.71 times the loads ([Sway](#sway)). Most of
the cross-beams count as class 4, only just. The numbers in brackets are the clauses of the code.

- **`--member 71`** adds each check of that member, and the numbers behind the one that governs, to
  follow by hand. Separate several members with commas.
- **`--csv checks.csv`** writes a row for each member to a file for Excel, with the ratio of every
  check.
- **`--code en-1993`** checks a project that is designed to another code, or to none, without
  changing it. The others are `aisc-lrfd` and `aisc-asd`.

For member 71 the numbers end like this:

```text
N_Ed         249.3 kN
M_y,Ed       2.487 kN·m
M_z,Ed       0.07098 kN·m
N_b,y,Rd     410.1 kN
M_b,Rd       25.01 kN·m
M_z,Rd       25.01 kN·m
C_my         0.4
C_mz         0.8682
C_mLT        1
k_yy         0.5945
k_yz         0.7743
Utilisation  0.6693          N_Ed / N_b,y,Rd + k_yy M_y,Ed / M_b,Rd + k_yz M_z,Ed / M_z,Rd
```

An agent that is connected to Flexus has the same checks in its tool `check_members`
([agent-tools.md](agent-tools.md)), for the project that is open in the window too.

## What is checked to Eurocode 3

**Sections:** I and H sections with two equal flanges, and round and rectangular tubes. Members with
other sections are left out, and so are those whose design data isn't complete. The results say
which and why. They also name those that are squeezed by more than what buckles them, as the checks
of the other members count on them.

| Check | Clause | Utilisation |
| --- | --- | --- |
| Tension | 6.2.3 | N / Npl,Rd |
| Compression | 6.2.4 | N / Nc,Rd |
| Bending about y, and about z | 6.2.5 | M / Mc,Rd |
| Shear along z, and along y | 6.2.6 | V / Vpl,Rd |
| Bending, shear and axial force | 6.2.8 to 6.2.10 | all together, as below |
| Buckling about y, and about z | 6.3.1 | N / Nb,Rd |
| Torsional buckling, of I and H sections | 6.3.1.4 | N / Nb,T,Rd |
| Lateral-torsional buckling | 6.3.2 | M / Mb,Rd |
| Bending and compression about y, and about z | 6.3.3 | (6.61), and (6.62) |

The first five are of a cross-section. They are made in 41 places evenly spaced along each member,
and where its moments are largest. A section that can be of class 3 or 4 is checked where a moment
goes from bending it one way to the other too, and where its class changes, as its utilisation jumps
there, even if it is of the worse class for a few centimetres only. The other checks are of a whole
buckling length. Where that goes over several members, they go by the largest forces anywhere along
it.

y is the axis that the section is stronger about, as in the code. The forces are those of a linear
static analysis of the frame as it is drawn.

## How they are worked out

### What a cross-section carries

- **Its class** (5.5, Table 5.2) is that of its most slender part. Classes 1 and 2 go by the
  stresses of the section as it yields all through: with the axial force that it has, and both
  moments grown together until it can carry no more. How much of a rectangular tube's wall they
  compress is measured on the wall's outer face, where it is the most, so that no tube gets too good
  a class. Class 3 goes by the elastic stresses. Classes 1 and 2 count with their plastic strength,
  class 3 with its elastic one.
- **Where a moment goes through zero**, or starts from zero at a pin, the section has the class that
  it has right beside that place. By the letter of the table all of a web is compressed there, which
  can be a class or two worse. But a place without any length can't buckle. If a compression acts
  too, the web is all compressed beside that place as well, and counts as that, however small the
  compression is. For an I that is bent mostly about its weak axis that can be strict.
- **Class 4** has a part so slender that it buckles before the steel yields. Its cross-sections are
  checked as if the steel were weaker, just weak enough for the section to be in class 3, which the
  code allows (5.5.2(9)). For most of them that is stricter than the code's other way, the effective
  widths of EN 1993-1-5: an IPE 500 of S355 in compression alone counts as one of 238 MPa, 67 % of
  its full strength, where about 94 % of its area still acts. A section that is only just in class 4
  can carry a little more by it than by those widths: up to 5 % more of one force alone, and up to a
  fifth more of several together. What the section carries of a moment goes by the parts that this
  moment presses: a web that is slender only for the axial force takes nothing off a moment about z.
  The results name the members.
- **Class 4 that buckles** goes by what still acts of the section (5.5.2(10)). Each slender part has
  the effective width of EN 1993-1-5, 4.4, under the axial force alone and under each moment alone.
  The code has no such widths for round tubes, and sends them to EN 1993-1-6. Flexus checks them with
  the weaker steel here too.
- **Shear** goes by the shear areas of 6.2.6(3), with η = 1.0. A web with hw / tw over 72 ε buckles
  before it yields in shear, so it goes by EN 1993-1-5 (5.2 and 5.3), with γM1. What its flanges
  add isn't counted. Such a web needs stiffeners where the member is supported (5.1), and the
  results say which members have one.
- **Bending, shear and axial force together.** A shear of more than half of Vpl,Rd takes strength
  from the bending (6.2.8), and from what the section carries along its length (6.2.10). In
  classes 1 and 2, what the axial force leaves of the plastic moments is that of 6.2.9.1, and
  bending about both axes is by (6.41). That raises the two ratios to powers, so its sum can be
  smaller than either of them: the largest of the three counts. In class 3 the stresses add up
  (6.2.9.2). With a web that buckles in shear, EN 1993-1-5, 7.1 limits the moment too, in any class,
  and the smaller one counts. The sum of the plain ratios, which the code allows for any section
  (6.2.1(7)), counts instead where it is lower.
- **A round tube** is the same about any axis, so its two moments count as one, under Bending about
  y, and its two shears as one, under Shear along z.
- **The corners of a rectangular tube** take a little steel off it. Where you haven't typed their
  radii, the checks go by how the tube is made: a cold formed one, which is what a typed tube is
  unless you say otherwise, has those of EN 10219-2, from 2 to 3 times as large as its wall is
  thick. The analysis takes smaller ones, as a hot finished tube has. Type the radii, and both have
  the same. A size of EN 10210 that you say is cold formed gets those of EN 10219-2 in the checks
  too.

### Buckling

- **The class** can change along a member, and the code doesn't say which one counts when it
  buckles. Flexus takes the worse of two: that of the section under the largest forces anywhere
  along the length, all together, and that at the place where the axial force and the moments use it
  the most, or the worst of them where several places are used about as much. The second is what the
  European Commission's book of worked examples goes by. As the loads grow, another place can become
  the one that is used the most. If the section is of a better class there, the ratio goes down.
- **Each buckling length has its own class.** A column that is held sideways part of the way up
  buckles about y over all its length, and about z over each part of it. So one part can be of one
  class in the checks about y, and of another in those about z.
- **In compression** (6.3.1), by the buckling lengths and curves of the design data. The code lets
  buckling be left out where N is less than 4 % of the critical force. Flexus always counts it.
- **Lateral-torsional buckling** (6.3.2) takes the critical moment Mcr, for which the code has no
  formula. Flexus finds it for each combination by the energy method, from the moments along the
  length and the height at which the loads act: on the top flange, unless you choose otherwise. The
  ends of the length are held sideways and against twisting, and free to turn and to warp. If you
  type a moment factor, it is C1 and takes the place of the shape of the moments.
- **A cantilever** is held at one end only. Its Mcr is that of a cantilever, and so is the one under
  an even moment that Annex A compares it with. What holds it there keeps it from twisting and from
  turning sideways, but leaves it free to warp, as where a beam runs on past its last support. A
  short cantilever whose flanges are welded to something stiff can carry much more than that. It
  buckles by twisting (6.3.1.4) as a member twice as long would, and its CmLT is at least 0.9 in
  Annex B. A length that you type doesn't make a cantilever a beam that is held at both ends
  ([design-data.md](design-data.md)).
- **The reduction χLT** is that of the general case (6.3.2.2), or of rolled sections (6.3.2.3), as
  the design data says. The second starts at a slenderness of 0.4 with β = 0.75, and counts the
  shape of the moments by f, with the kc of Table 6.6. Round and square tubes don't buckle this way.
- **Bending and compression** (6.3.3) takes its factors k from Annex B or Annex A, as the design
  data says. Their factors Cm are for the moments as they are along the length: a shape between two
  of the tables' has a value between theirs. Where a buckling length has a k over 1, its ends are
  taken to sway, and Cm is at least 0.9 in Annex B and 1.0 in Annex A. Annex A's own table is for
  ends that stay where they are, so there Cm is the table's or one for how far the moments push the
  ends sideways, whichever is larger.
- **The code has one axial force** for both (6.61) and (6.62). Where it changes along a member whose
  two buckling lengths differ, the largest along the length about y goes with Nb,y,Rd and Ncr,y, and
  the largest along the length about z with Nb,z,Rd and Ncr,z.

### Sway

A frame without bracing leans under its loads, and the loads push it further. The checks don't have
the moments that this adds, so the results say how much it matters. αcr is how many times the loads
it would take to sway the frame over (5.2.1), or a part of it that can go by itself, such as one soft
storey, an arch or the top chords of a bridge. The results name the node that moves the most.

- **10 or more**: the code lets the added moments be left out.
- **3 to 10**: they count. The results say by about how much the moments grow that come from loads
  that move the frame sideways, 1 / (1 - 1 / αcr) (5.2.2). The code has that for one storey, or for
  storeys with much the same loads and stiffness. In other frames, some members can get more. Brace
  or stiffen the frame, or allow for it.
- **Under 3**: the frame needs an analysis of the second order, which Flexus doesn't have yet. For a
  simple frame the code has another way: check each member that sways as if it stood alone, with the
  buckling length that it has as the whole frame buckles (5.2.2(3)). A buckling study gives those
  lengths ([design-data.md](design-data.md)).

The example footbridge has 1.71, as nothing but the posts and the cross-beams keeps its top chords
from going sideways. The example Office frame has 7.7 to EN 1993-1-1. Most frames that are braced
have 10 and more. But where two diagonals cross at a node, the one that is squeezed can push that
node out of their plane. If the results name such a node, it takes stiffer diagonals.

A member that buckles by itself, between two joints that stay where they are, is no sway: the checks
of that member see it. So αcr is the least of two factors:

- **What the frame bears while no member buckles by itself.** Each of them bends out between its
  joints as the frame leans, but by no more than it does under 0.9 times what buckles it with pinned
  ends.
- **The first of the ways in which the frame buckles, with nothing held, that is a sway**: at least
  half of its energy goes into moving the joints. It comes sooner where a column is near to buckling
  by itself: that holds the frame by much less than as it was drawn, or even pushes it further.

If the frame, with nothing held, would still stand at the first of these, and the second comes soon
after, that counts instead. In nearly all frames, αcr is what a buckling analysis with every member
in many pieces has for the first way that is a sway, within 1 %. Where slender members would buckle
by themselves before the frame sways, it can be less than that, which is on the safe side.

**Z has to be up.** Where the loads press a frame, or a part of it, sideways onto its supports, as in
one that is drawn lying down, the results say so. To Flexus the columns of such a frame are level
beams, and a sway of it can be told of as the next paragraph has it. If it stands, draw it along Z.
With **Planar frame (X–Z)** on, only what moves in that plane counts.

**Level beams are taken to be held sideways** by a floor, a roof or bracing, whether that is in the
model or not. So neither αcr nor the buckling lengths count that they can go sideways all together.
In a flat roof with no deck and no bracing they do: each beam holds the next, and nothing holds them
all. The results warn of it if that would come at less than 10 times the loads, and before the frame
sways. The example Office frame gets that warning to EN 1993-1-1, at 3.2 times the loads, as its
slabs aren't in the model. If nothing holds your beams, brace them, and put the bracing in the model:
the warning goes once it is stiff enough. Beams that rise by more than 1 in 1,000 get no warning, as
αcr counts how they go sideways. It does so for level beams too where nothing rises at all, as in a
grid of beams that is modelled by itself.

## What the checks leave out

- **Joints**: bolts, welds and the holes for bolts. γM2 is kept for them, and isn't used yet.
- **Torsion.** The results name the member where it takes the most, if that is over 5 % of what the
  section carries in shear.
- **Loads and supports that crush a web** (EN 1993-1-5, 6).
- **The frame's own lean** from building it (5.3.2), up to 1 in 200. Put it in as a load case: at
  each floor, up to 1/200 of what it carries down, sideways.
- **Deflections, vibration, fatigue, fire and brittle fracture.**
- **What EN 1993-1-1 isn't for**: parts thinner than 3 mm (1.1.2) and steel stronger than S460
  (3.2.1). They are checked all the same, and the results name them.
- **What the buckling lengths can't show**: [design-data.md](design-data.md) says which to look at.

## Where other calculations can differ

- **National Annexes** change some of the choices. Type their partial factors with the design code.
  The United Kingdom's takes kc as 1 / √C1: type C1 as a member's moment factor, and Flexus does the
  same.
- **Mcr.** Books often take it from tables of C1 for the nearest shape of the moments, or from a
  short cut such as λLT = 0.9 λz. Flexus's own value can be some percent higher or lower.
- **The class.** Some programs class a section for compression alone, which is on the safe side.

## How they are tested

**Against books.** The checks were compared with 14 worked examples that the Steel Construction
Institute, the European Commission's Joint Research Centre and others have published, each built as
a Flexus project. The 29 ratios in [verification.md](verification.md) come out within 0.01 of the
published ones. The page also has the few that a book works out in another way, with both values,
and what else the tests compare.

**Against a second program.** Another program was written for this from the text of the code, apart
from Flexus's own. Both checked members at random: I and H sections, rectangular and round tubes, of
all four classes, in one piece or in several, with one buckling length or with two. What differed
was looked up in the code, and Flexus was put right where it was wrong. In the last full round, the
ratios of 13,700 members agreed to 2 in 100,000 or better, but for (6.62) by Annex A in members that
have one length about y and another about z. Which moments its factors C go by there can be read in
two ways. In the parts of such members that are used less, Flexus gave mostly more than the other
program, and at the most 5 % less. No member passed because of that. The numbers that `--member`
prints were worked out again from the formulas beside them, 170,000 of them, and αcr was compared
with the buckling analysis of thousands of frames.

That comparison didn't cover the National Annexes, or round tubes of class 4 by EN 1993-1-6. It is
one of two programs, and no review by an engineer.

## Where the rules are from

- **EN 1993-1-1:2005**, with its corrigendum of 2009, read in its
  [Czech edition](https://www.technickenormy.cz/publicdoc/85905.pdf). That prints the factor npl
  twice in the formula for Czz of Table A.1. Flexus has it once, which gives the value of the
  published worked example, and the exact strength of a member too short to buckle.
- **The tables of Annexes A and B** were compared, term by term, with those of Spain's code for
  steel structures, the [EAE](https://www.boe.es/boe/dias/2011/06/23/pdfs/BOE-A-2011-10879.pdf)
  (Tables 35.3.b and 35.3.c), which has the same ones.
- **The books of the worked examples** are listed at the end of [verification.md](verification.md).

Compare them with your own copy of the code before you rely on them.
