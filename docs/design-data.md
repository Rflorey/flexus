# Design data: the code, the steel and the buckling lengths

To check members against a design code takes more than their forces. It takes the code, how
strong the steel is, how each section is made, and how long each member is when it buckles. This
page says what Flexus keeps of each, how it works out what you don't type, and what it leaves to
you.

The checks go by it: those to EN 1993-1-1 ([design-checks.md](design-checks.md)) and those to AISC
360-22 ([design-checks-aisc.md](design-checks-aisc.md)). **A qualified engineer must check it, the
buckling lengths above all: they decide how much a member can carry, and Flexus goes by the model
alone.**

None of it changes an analysis, and changing it leaves the results as they are.

## In five steps

The **Design** tab has it all.

1. **Choose the design code.** Design ▸ Design code opens it in Properties. Once one is chosen,
   Ready to check says how many members have what a check needs. Click what is missing to go to it.
2. **Give the steel its grade.** Design ▸ Steel grades opens the Materials table, which has a
   column for it. Or click a material in the Browser and choose its grade in Properties, which
   lists its strengths too.
3. **Say how the sections are made**, if they aren't made as Flexus takes it: click a section in
   the Browser, and choose under Made.
4. **Look at the buckling lengths.** Design ▸ Buckling lengths shows them on the model. Click a
   member, or step through those to look at with the bar under the view.
5. **Type the ones that aren't right**, in Properties or in the table (Design ▸ Table). Or run the
   buckling study, and take the lengths that it found.

Try it on Home ▸ Examples ▸ Footbridge 36 m, which has a code and a grade, and 22 members with a
buckling length to look at. When all are ready, `flexus design` checks the members
([design-checks.md](design-checks.md)).

## The design code

A project is designed to one code, or to none:

- **EN 1993-1-1:2005**, Eurocode 3. Its partial factors are γM0 1.00, γM1 1.00 and γM2 1.25, the
  values that the code recommends: type others if your National Annex has them. Two choices of
  method are left open too: lateral-torsional buckling by the general case (6.3.2.2), or by the
  one for rolled sections (6.3.2.3); and compression with bending by Annex B or by Annex A.
- **AISC 360-22, LRFD**, or **ASD**. Its factors φ and Ω are the code's own, and can't be changed.

Flexus goes by EN 1993-1-1:2005. The edition of 2022 will replace it: in the United Kingdom the
one of 2005 stays in force until March 2028.

The combinations have to go with the code: those of EN 1990 with Eurocode 3, those of ASCE 7 for
LRFD with LRFD, and for ASD with ASD ([load-cases.md](load-cases.md)). Problems says so if they
don't.

## How strong the steel is

A material can have a steel grade. The grade's strengths, the yield strength fy and the ultimate
strength fu, depend on how thick the steel is, so each section takes those of its thickest part.
A new material that is given a grade gets its stiffness and density too.

| Grade | Standard | Up to 40 mm: fy / fu | Over 40, up to 80 mm: fy / fu |
| --- | --- | --- | --- |
| S235 | EN 10025-2 | 235 / 360 MPa | 215 / 360 MPa |
| S275 | EN 10025-2 | 275 / 430 MPa | 255 / 410 MPa |
| S355 | EN 10025-2 | 355 / 490 MPa | 335 / 470 MPa |
| S450 | EN 10025-2 | 440 / 550 MPa | 410 / 550 MPa |
| S235H | EN 10210-1 | 235 / 360 MPa | 215 / 340 MPa |
| S275H | EN 10210-1 | 275 / 430 MPa | 255 / 410 MPa |
| S355H | EN 10210-1 | 355 / 510 MPa | 335 / 490 MPa |
| S420NH | EN 10210-1 | 420 / 540 MPa | 390 / 520 MPa |
| S460NH | EN 10210-1 | 460 / 560 MPa | 430 / 550 MPa |

| Grade | Standard | fy / fu |
| --- | --- | --- |
| A992 | ASTM | 50 / 65 ksi |
| A572 Gr. 50 | ASTM | 50 / 65 ksi |
| A500 Gr. C | ASTM | 50 / 62 ksi |
| A36 | ASTM | 36 / 58 ksi |

The strengths of the EN grades are those of EN 1993-1-1, Table 3.1, and those of the ASTM grades
the smallest that their standards guarantee. For anything else, type the strengths: one fy and fu
for parts of any thickness, or a pair for each range of thickness. Do so for:

- **a National Annex that sends you to the steel's own standard**, as the United Kingdom's does.
  Its steps are finer: S355 to EN 10025-2 has 345 MPa from 16 mm and 335 MPa from 40 mm;
- **an EN steel in a design to AISC 360**, which goes by the least yield strength that the steel's
  own standard guarantees;
- **parts over 80 mm thick**, for which Table 3.1 has no strengths;
- **a grade that isn't here**, or one bought with other guarantees.

A strength that is typed takes the place of the grade's, for all thicknesses, until it is cleared.
In Properties of a material, "Type my own strengths" fills in the grade's for you to change, and
"Go back to the strengths of S355", say, brings the grade's back.

## How a section is made

EN 1993-1-1 has five buckling curves, a₀, a, b, c and d. Which one a section takes depends on its
shape, on how it is made and on which axis it buckles about (Table 6.2). AISC 360 has one curve
for all.

| Section | About y | About z |
| --- | --- | --- |
| I or H, rolled, deeper than 1.2 × its width, flanges up to 40 mm | a | b |
| I or H, rolled, deeper than 1.2 × its width, flanges of 40 to 100 mm | b | c |
| I or H, rolled, up to 1.2 × its width deep, flanges up to 100 mm | b | c |
| I or H, rolled, flanges over 100 mm | d | d |
| I or H, welded, flanges up to 40 mm | b | c |
| I or H, welded, flanges over 40 mm | c | d |
| Tube, hot finished | a | a |
| Tube, cold formed | c | c |
| Square tube, welded from plates at least 30 × as wide as thick | b | b |
| Square tube, welded from thicker plates | c | c |
| Angle | b | b |
| Channel, tee, solid | c | c |

Rolled and hot finished sections of S460 take better ones: a₀ for those of the first row and for hot
finished tubes, a for those of the second and third rows, and c for those of the fourth. The welds
of a square tube made from plates aren't known, so they are taken as thick ones.

A section from a catalogue is made as its standard says: the tubes of EN 10210 are hot finished and
those of AISC cold formed. Of the sections that you type, an I with a root radius is taken as rolled
and one without as welded, and a tube as cold formed, which carries less. Say how yours is made if
it is otherwise. The checks also go by it for the corners of a rectangular tube that you type
without their radii, and of a size of EN 10210 that you say is cold formed
([design-checks.md](design-checks.md)).

## Buckling lengths

A member that is pressed along its length buckles sideways between the points that hold it. It can
do so about either axis of its section, and the points needn't be the same: a girder drawn in three
pieces between two columns buckles up and down over all three, but sideways only between the floor
beams that join it.

Flexus works out both lengths of every member from the model. Buckling about y moves a member along
its local z, which is up and down for a level one, and buckling about z along its local y, sideways.
For each of the two ways:

1. **A joint holds the member** if a support there stops it from moving that way, or if another
   member there runs that way: more than 15° out of square to it. One that leads only to a free tip
   holds nothing.
2. **Where nothing holds it, it goes on** into the next member in line, within 10°. The two count
   as one, and so on until something holds them. A column drawn in four pieces, with nothing joined
   between them, is as long as all four.
3. **At the last joint, where nothing goes on in line**, it is taken as held if other members are
   joined there, even if none of them runs that way. If nothing is joined, the end is free.

The length, times a factor k, is what the code's formulas take. k is 1 if both ends are held, and 2
if one is free. For lateral-torsional buckling, in which a beam twists and moves sideways, Flexus
takes the length between the points that hold the member sideways. Round and square tubes, and
solid bars, don't buckle that way.

A member with a free end turns over as a cantilever does, and a length that you type doesn't change
that. If something holds the tip that isn't in the model, put a support there. If you type k as 1
or less with the length for buckling sideways, the length counts as that of a strut with pinned
ends, which is how a buckling study gives it. It doesn't say how far the member sticks out, so for
turning over the length that Flexus found stays in use.

### Which ones to look at

Flexus can't always tell what holds a member. It lists it among those with a buckling length to look
at when:

- nothing holds it at either end; or
- it is part of a run of several members with a slenderness, k times the length over the radius of
  gyration, of more than 200. What joins them may well hold them, in a way that Flexus can't see.

The top chords of a footbridge with no bracing between them are an example: nothing keeps them from
moving sideways but the stiffness of the frames that the verticals and the cross-beams make. Type
such lengths, or take them from a buckling study.

### Where the length found is not the one to use

Flexus looks at the model, joint by joint. Look at these yourself, and type the length or k:

- **Joints that sway.** k = 1 supposes that the ends of a member can't move sideways apart. In a
  frame with no bracing they can. To AISC 360-22 that is right all the same, as those checks go by
  the forces in the frame as it leans. To EN 1993-1-1 its columns then need a larger k, or an
  analysis of the second order, which those checks don't have yet. They say how near a frame, or a
  part of it, is to swaying over ([design-checks.md](design-checks.md)).
- **What holds what.** A member that runs sideways from a joint is taken to hold it. Whether what
  that member leads to is itself held isn't looked at: two girders tied to each other and to nothing
  else can buckle together. The checks warn of it where that would come at less than 10 times the
  loads ([design-checks.md](design-checks.md#sway)).
- **A hinge between two pieces in line.** The length runs on past it, from one end to the other. A
  hinge that can move sideways gives way sooner than that. The checks count it as a joint that can
  sway.
- **What isn't in the model.** A floor slab keeps the beams under it from moving sideways. Type 0 for
  a length that is held all along, as the example Office frame has it for its floor beams.
- **A cantilever that goes on past its support into a span that isn't stiff.** Its k can be more
  than 2.
- **A beam whose bottom flange is pressed**, near a support that it runs over. What holds the top
  flange doesn't hold the bottom one.
- **The loads on a beam.** To EN 1993-1-1 they count as acting on the top flange, the cautious choice
  for loads that push down. To AISC 360 they count as acting at mid-depth, as its formulas suppose,
  and the results say which beams that might be wrong for. The factor for the shape of the moments,
  C1 in the one and Cb in the other, is worked out for each combination, unless you type it.

### Lengths from a buckling study

A buckling study says when the whole structure buckles, and how. The length of a member that takes
part in it is that of a strut with pinned ends that would buckle at the same force:

L = π √(E I / (α N))

N is the compression in the member and α the load factor of the first mode that moves it that way.
Of an envelope's combinations, it is the one with the lowest α among those that press the member.

- The study offers a length only for the members that are to look at. For any other, what holds it was
  found.
- A member that is hardly pressed, or that only follows the others, gets a longer length than it
  would buckle over by itself, which is on the safe side. It is never longer than the length that
  Flexus found, unless the ends move apart.
- If a study has too few modes to show how a member buckles, its last mode counts, which is again on
  the safe side.
- It needs 2 elements or more in each member, as one element can't show how a member bends between
  its ends.
- For a member with a free end it comes with a k of 1, as it is already that of a strut with pinned
  ends. The member still turns over as a cantilever, over the length that Flexus found.
- The lengths are typed as they are taken. If the model or its loads change, take them again.

## Seeing and changing them in the window

**On the model**, Design ▸ Buckling lengths draws the shape that the selected member takes as it
buckles: a whole line about y and a dashed one about z, each from one point that holds the member to
the next. A label on each says how long it is. A shape in the warning colour, and "nothing holds
it" on the card over the view, are of a length to look at. With no member selected, the card counts
such members and the model has them in that colour, as it does while the design code is selected.

**The bar under the view** steps through the members to look at: Previous, Next, the track, or Play
for one after another. With none left, it says that all are ready to check.

**Properties** of a member has both lengths under Design, each with its k, what holds the member
there, and its slenderness. A grey value is one that Flexus works out. Type over it to change it, and
clear it to go back. With several members selected, a value that you type goes to each of them.
Where a buckling study has a length for a member to look at, a link offers it: "Use 4.72 m, from the
buckling study".

**The Member design table** (Design ▸ Table) has a row for each member. To look at shows only those
members. From the buckling study types the study's lengths for the rows that are selected, and Back
to automatic, or the Delete key, clears what was typed in them. Paste rows into it from a
spreadsheet with Ctrl+V.

**Problems** has the members to look at too, and the status bar how many there are. Undo takes back
any of these changes.

## In the examples

**Office frame** is designed to AISC 360-22, LRFD, in US units. All of its 56 members have the
lengths they need. Members 20 to 22 are one girder in three pieces: 30 ft up and down between the
columns, 10 ft sideways between the floor beams.

**Footbridge 36 m** has the top chords described above, members 25 to 46. Each counts as part of a
33 m strut until its length is typed or taken from the study, which gives 4.67 to 8.50 m.

## For an agent, and in a project file

An agent chooses the code with `set_design_code`, takes lengths from a study with
`take_study_lengths`, and reads and changes the rest as rows of the tables `materials`, `sections`
and `member_design` ([agent-tools.md](agent-tools.md)). `import_tables` reads grades and strengths
from a spreadsheet's columns Grade, fy and fu. `check_members` checks the members.

Design data came with version 6 of the project file. An earlier file opens with no design code, no
grades and nothing typed. An older Flexus refuses a newer file, saying why. The file keeps only what
was typed: the lengths that Flexus finds are worked out again from the model.

## Where the values are from

- **EN 1993-1-1:2005**: the strengths, Table 3.1; the buckling curves, Tables 6.1 and 6.2; the
  partial factors, 6.1. The strengths were compared with
  [Bentley's copy of the table](https://docs.bentley.com/LiveContent/web/STAAD.Pro%20Help-v20/ja/GUID-977421E0-6039-4A98-B068-D91E10FFFBA0.html).
  Those of tubes over 40 mm thick are only from summaries of it.
- **The finer steps of EN 10025-2**:
  [SteelConstruction.info](https://steelconstruction.info/topics/design/steel-material-properties/).
- **The ASTM grades**: [A992](https://en.wikipedia.org/wiki/ASTM_A992),
  [A36](https://en.wikipedia.org/wiki/A36_steel) and
  [A500](https://steeltubeinstitute.org/resources/understanding-hss-material-specifications-which-astm-should-i-specify-for-hss/).
  A572 is only from summaries of its standard.
- **AISC 360-22**: the advice that a slenderness be no more than 200, E2.
- **Until when the edition of 2005 is in force**:
  [BSI](https://webstore.ansi.org/preview-pages/BSI/preview_30414382.pdf), for the United Kingdom,
  March 2028.

Compare them with your own copy of the codes before you rely on them.
