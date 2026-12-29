# Load cases, combinations and envelopes

A project's loads are in load cases. A combination adds some of them up, each times a factor. A
study applies all the load cases together, one of them, one combination, or an envelope: each
combination of a set in turn, for the largest and the smallest of every result. This page says
what each of these is, which combinations Flexus makes from your load cases for each design
code, and what it leaves to you.

The factors are the recommended ones of EN 1990:2002+A1:2005 (tables A1.1 and A1.2(B)), and
those of ASCE/SEI 7-22 and 7-16 (clauses 2.3.1, 2.3.6, 2.4.1 and 2.4.5). **A National Annex, or
the building code in force where you build, may change them. A qualified engineer must check
that the combinations are the right ones for the structure, and that none is missing.**

## From loads to an envelope, in five steps

1. **Make the load cases.** Loads ▸ New case: type its name, choose its type and press Add. The
   Browser then lists it under Loads, with the one that every project starts with: click that one
   to name it and choose its type too.
2. **Put the loads in them.** Click a node or a member, then Loads ▸ Point load or Member load.
   The load goes into the load case that you clicked last, which has a dot in the Browser, unless
   you choose another in the form.
3. **Generate the combinations.** Loads ▸ Generate: choose the design code, look through the types
   and the combinations, and press Add.
4. **Have a study run their envelope.** Studies ▸ Settings: choose An envelope of, and the
   combinations for strength.
5. **Press Run (F5).** The 3D view, the plot, the tables and Properties give the largest and the
   smallest of each result, and the combination that each comes from.

Home ▸ Examples ▸ Footbridge 36 m has all but the last done. Its own weight, a crowd and a wind
are three load cases, with 15 combinations to EN 1990, and its static and buckling studies run
the envelope of the ten for strength.

## Load cases

A load case holds loads that act together: point loads at nodes, loads along members and, if you
say so, the members' own weight. A node or a member can have one load in each load case. A new
project has one load case, and one that needs no more than that works as it did before Flexus had
them.

Put loads that can act without each other in load cases of their own: the own weight, each
floor's live load, the snow, the wind from each side. Each has a type, which the codes'
combinations go by. A load case of the type Other goes in none of those that Flexus makes.

EN 1990 also goes by three factors of each variable load: ψ₀, how much of it acts beside another
at its full value; ψ₁, its frequent value; and ψ₂, its quasi-permanent one. Flexus takes those
that table A1.1 recommends, unless you type others:

| Type | Category | ψ₀ | ψ₁ | ψ₂ |
| --- | --- | --- | --- | --- |
| Live | A: homes; B: offices; G: vehicles of 30 to 160 kN | 0.7 | 0.5 | 0.3 |
| Live | C: where people gather; D: shops; F: vehicles up to 30 kN | 0.7 | 0.7 | 0.6 |
| Live | E: storage | 1.0 | 0.9 | 0.8 |
| Roof live | H: roofs | 0 | 0 | 0 |
| Snow | Up to 1000 m above sea level | 0.5 | 0.2 | 0 |
| Snow | Above 1000 m, or in Finland, Iceland, Norway or Sweden | 0.7 | 0.5 | 0.2 |
| Wind | | 0.6 | 0.2 | 0 |
| Temperature | | 0.6 | 0.5 | 0 |
| Rain | | none | none | none |

Click a load case in the Browser to change its name, its type, its own weight and its ψ factors
in Properties, or open Model ▸ Tables ▸ Load cases for all of them. Right-click it to add a load
to it, to add a study of it or to delete it. To put a load in another load case, right-click the
load and choose Move to, or choose its load case in Properties. Where there are several load
cases, Loads ▸ Self-weight puts the members' own weight in the first dead one, or in a new one if
none is dead, and takes it out again.

Properties gives the total force of a load case, or of a combination, before anything is solved:
compare it with the load you meant to put on. Problems warns if the own weight is in two load
cases, as what applies both counts it twice.

## Combinations

A combination is for strength (ULS) or for service (SLS), and has a factor for each load case in
it. Type one, or generate those of a design code. A generated one says where its factors come
from: "EN 1990, 6.10. Crowd leads, so Wind is × ψ₀: 1.5 × 0.6 = 0.9."

Loads ▸ New combination starts one with every load case times 1, for you to change: a load case
whose factor is empty is left out. Loads ▸ Generate adds those of a code that you leave ticked.
Loads ▸ Table has all of them, to type in or to paste rows into from a spreadsheet. A right click
on Combinations in the Browser has the same three.

- Generating again replaces the combinations generated before and keeps the typed ones. A
  generated one is a typed one from when you change a factor of it, or what it is for.
- If a load case is added, or its type or ψ factors change, after the combinations were
  generated, one that matters may be missing. Problems says so, and so do the results of a study
  of generated combinations: generate them again.
- Deleting a load case deletes its loads and the generated combinations that include it, and
  takes its factor out of the typed ones: look at those again.
- A load case or a combination that a study runs can't be deleted until the study runs something
  else.

## Seeing the loads on the model

In a project with several load cases, or any combination, a card at the top left of the 3D view
says which loads the model is drawn with: those of every load case when a project opens.

- **Choose others** from the card's list, which has the load cases and the combinations, or click
  one in the Browser. The bar under the view steps through the load cases, or while a combination
  is shown, through the combinations: Previous, Next, the track, or Play for one after another.
- **This case | All cases** draws the loads of the one load case or of every one. Under it the card
  says which load case new loads go into.
- **A combination** is drawn as its loads times its factors, and the card gives the sum: "1.35 G +
  1.5 Q + 0.9 W".
- **The tables of point and member loads** hold the loads of the one load case while it is shown,
  and otherwise every load.

The members' own weight has no arrows: Properties gives its total. Looking at other loads changes
nothing in the project, and results stay up to date.

## What a study applies

- **All loads**, as the studies of a new project do: every load case together, each times 1. It is
  no design combination. It has no partial factors, and it puts the wind from both sides on at
  once if there is a load case for each.
- **One load case**, times 1.
- **One combination**.
- **An envelope** of the combinations for strength, of those for service, or of every one.

Studies ▸ Settings chooses which. A static or a buckling study that you add runs the envelope for
strength, if there are combinations for strength and no study of its kind runs it yet, and all
loads if not. "Add a study of it", in Properties of a combination and on the right-click menus of
a load case and of a combination, adds a static study of that one. A study is named after its
loads until you rename it: "All loads" becomes "Strength envelope" when you choose that.

An envelope of a static study gives the largest and the smallest movement, reaction, force and
stress at each place, and the combination that each comes from. The analysis is linear, so Flexus
solves each load case once and works every combination out from those. The stresses are those of
each combination's own forces: the largest axial force and the largest moment can come from
different combinations, and a stress worked out from the two would be of none.

An envelope of a buckling study solves each combination by itself, as load factors don't add up,
and the lowest governs. A modal study applies no loads.

## Reading an envelope

Once a study of an envelope has run, the card over the 3D view has a list of its own: Envelope, and
each combination in it. The bar under the view steps through the same. While Envelope is chosen:

- **A force's diagram** (Results ▸ Forces) has two curves, the largest and the smallest. Select a
  member, and its peaks are labelled with their values and the combinations they come from.
- **The plot** has the same two curves along the member, the smallest dashed.
- **Properties** lists the largest and the smallest of each result. The combination that each comes
  from is under it: click it to see that combination's own results.
- **The stress** is the largest at each place, whichever combination it comes from.
- **The deflected shape** is that of the combination that moves the most, a buckling shape that of
  the one that governs, and the stress on members drawn as solids that of the one with the largest
  stress. The card says which.
- **The tables**, and what Results ▸ CSV writes, have a column beside each result for the
  combination that it comes from.

With a combination chosen, everything shows the results of that one alone.

## The combinations of EN 1990

| Expression | For | Dead loads | The variable load that leads | The other variable loads |
| --- | --- | --- | --- | --- |
| 6.10 | Strength | 1.35 | 1.5 | 1.5 ψ₀ |
| 6.10a | Strength | 1.35 | none leads | 1.5 ψ₀ |
| 6.10b | Strength | 0.85 × 1.35 = 1.1475 | 1.5 | 1.5 ψ₀ |
| 6.12b | Strength, with an earthquake | 1 | the earthquake, 1 | ψ₂ |
| 6.14b | Service, characteristic | 1 | 1 | ψ₀ |
| 6.15b | Service, frequent | 1 | ψ₁ | ψ₂ |
| 6.16b | Service, quasi-permanent | 1 | none leads | ψ₂ |

For strength they are those of 6.10, or of 6.10a and 6.10b together: the National Annex says
which. Each variable load leads in turn. The frequent and the quasi-permanent ones are made only
if you ask for them.

Unless you say not to, there are some for where a dead load helps, with it at 1.0 in place of 1.35
or 1.1475. Each dead load case is taken so by itself, or if you say that all of them are loads of
one source, which take the same factor (table A1.2(B), note 3), all together.

## The combinations of ASCE 7

D is the dead load, L live, Lr roof live, S snow, R rain, W wind and E the earthquake, whose
vertical part, 0.2 S_DS D, is in the dead load's factor. "or" is one of them at a time. ASCE 7-22
numbers those of 2.3.1 and 2.4.1 (1a), (2a) and so on.

AISC LRFD, by 2.3.1 (1 to 5) and 2.3.6 (6 and 7):

| | ASCE 7-22 | Snow in ASCE 7-16 |
| --- | --- | --- |
| 1 | 1.4 D | |
| 2 | 1.2 D + 1.6 L + (0.5 Lr or 0.3 S or 0.5 R) | 0.5 S |
| 3 | 1.2 D + (1.6 Lr or 1.0 S or 1.6 R) + (L or 0.5 W) | 1.6 S |
| 4 | 1.2 D + 1.0 W + L + (0.5 Lr or 0.3 S or 0.5 R) | 0.5 S |
| 5 | 0.9 D + 1.0 W | |
| 6 | (1.2 + 0.2 S_DS) D + 1.0 E + L + 0.15 S | 0.2 S |
| 7 | (0.9 − 0.2 S_DS) D + 1.0 E | |

L can be taken at 0.5 in 3, 4 and 6 if it is 100 psf (4.79 kN/m²) or less, but not in garages or
where people gather.

AISC ASD, by 2.4.1 (1 to 7) and 2.4.5 (8 to 10):

| | ASCE 7-22 | Snow in ASCE 7-16 |
| --- | --- | --- |
| 1 | D | |
| 2 | D + L | |
| 3 | D + (Lr or 0.7 S or R) | S |
| 4 | D + 0.75 L + (0.75 Lr or 0.525 S or 0.75 R) | 0.75 S |
| 5 | D + 0.6 W | |
| 6 | D + 0.75 L + 0.45 W + (0.75 Lr or 0.525 S or 0.75 R) | 0.75 S |
| 7 | 0.6 D + 0.6 W | |
| 8 | (1 + 0.14 S_DS) D + 0.7 E | |
| 9 | (1 + 0.105 S_DS) D + 0.525 E + 0.75 L + 0.1 S | 0.75 S |
| 10 | (0.6 − 0.14 S_DS) D + 0.7 E | |

For service, with either, there is D + L.

## How the load cases act together

- The dead ones always act, all of them.
- The live ones act together, as one load, and so do the roof's live ones, and the rain's.
- The wind ones act one at a time, and so do the snow ones, the earthquakes and the temperature
  ones, as each is of another direction or arrangement. An earthquake acts both ways, + and −.
- Unless you say not to, there are some without the loads that can help: without the wind, say,
  or without some of the live load cases. So to have the live load on some of the bays only, put
  each bay in a load case of its own.

A combination is left off if it is the same as another, or if it can't govern: if two others
differ from it in one load's factor alone, one with more of it and one with less. Flexus makes
1,000 combinations at most. Where there would be more, it makes none and says what to change.

These go in none, and Flexus says why:

- a load case of the type Other: choose its type;
- rain, to EN 1990, which recommends no ψ factors for it: type those of the National Annex;
- temperature, to ASCE 7, which gives no factors to take it by: type its combinations;
- an earthquake, to ASCE 7, until you give S_DS.

## What generating doesn't cover

Think of these yourself, and type the combinations or add the load cases that they need.

- **Loss of equilibrium.** There are none for a structure that could tip, slide or lift off as a
  whole (EQU, EN 1990 table A1.2(A), where the dead load that holds it down takes 0.9).
- **The wind's other directions.** Flexus doesn't turn a wind load round. Make a load case for
  each direction it can blow from, the opposite ones too.
- **Earthquakes in two directions at once.** Each acts by itself: there is no 100 % of one with
  30 % of the other.
- **Snow on two roofs.** The snow load cases act one at a time, so snow that lies on both belongs
  in one load case, and drifted snow in another.
- **More of the American service combinations.** They are D + L only, without snow, roof live
  load or wind.
- **A roof's live load beside others, to EN 1990.** It is a load of its own, not part of the
  floors' live load, and its ψ₀ is 0: it acts where it leads, and not beside another that does.
  Type a ψ₀ for it if your National Annex gives one.
- **What else a load has in it.** An earthquake is taken as you give it, at 1.0 in LRFD and in EN
  1990: its importance factor, or ASCE 7's ρ, must be in its loads already.
- **Other design situations.** There are none for accidents (6.11b), for the ground (set C), for
  fatigue, or for ASCE 7's fluids, earth pressure, floods, ice, tornadoes and overstrength (Ω₀).

## Where all the load cases are solved together

`flexus run`, and `flexus evals`, which checks the agent, solve every load case together, each
times 1, as "All loads" does, whatever combinations the project has. So does the classic app, and
its tables show and change the loads of one load case alone: the first, in a file that it opens.

An agent can do all that this page describes: see `generate_combinations`, `add_study` and
`get_results` in [`agent-tools.md`](agent-tools.md).

## In a project file

Load cases and combinations came with version 5 of the project file. An earlier file opens with
its loads and its own weight in one load case, "Load case 1", and gives the results it always
did. An older Flexus refuses a version 5 file, saying why. A load case, combination or study of a
version 5 file with a key that Flexus doesn't know is refused too, as a misspelt one would change
the loads without a word.
